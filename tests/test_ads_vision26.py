"""Visual intelligence never selects a render or trusts media paths from the client."""
import asyncio
from pathlib import Path
import pytest
from ads import vision26 as VI, project as P, still_review as R
from test_ads_desktop_refs import with_still, Local


def setup(tmp_path):
    root, p, v = with_still(tmp_path)
    P.save(root, p)
    p = P.load(root, p["name"])
    return root, p, dict(name=p["name"], id="S01", created=p["created"], rev=p["rev"],
                         kind="still", n=v["n"], sha=v["sha256"], action="open")


def test_no_models_and_bounded_selection(tmp_path, monkeypatch):
    root, p, b = setup(tmp_path)
    monkeypatch.setenv("ADS_VISION_MODELS", str(tmp_path/"absent"))
    result = VI.inspect(root,b,None,None,"local")
    assert result["models"] == [] and result["reference"] and not result["reviewer"]
    for bad in ([0,0,2,1], [float("nan"),0,1,1], [0,0,True,1], [0,0,0,1], [.9,0,.2,1], None):
        with pytest.raises(ValueError):
            VI.inspect(root,dict(b,action="focus",rect=bad),None,None,"local")
    for fields in [dict(item="../other"),dict(action="detect",query="../foo"), dict(kind="movie")]:
        with pytest.raises(ValueError):
            VI.inspect(root,dict(b,**fields),None,None,"local")
    for fields in [dict(sha="wrong"),dict(n=123),dict(rev=-1)]:
        with pytest.raises(P.Conflict):
            VI.inspect(root,dict(b,**fields),None,None,"local")
    assert P.load(root,b["name"]) == p


def test_results_cache_tracks_crop_model_and_hash(tmp_path, monkeypatch):
    root, p, b = setup(tmp_path)
    calls = []
    def worker(job, runner):
        assert Path(job["files"][0]).is_file() and Path(job["reference"]).is_file()
        calls.append(job["rect"])
        return dict(samples=[dict(similarity=.8)],errors={})
    monkeypatch.setattr(VI,"invoke",worker)
    b.update(action="focus",item="CH_MILI",rect=[.1,.2,.3,.4],files=["wrong"],reference="wrong")
    assert VI.inspect(root,b,None,None,"local")["samples"]
    assert VI.inspect(root,b,None,None,"local")["cached"]
    VI.inspect(root,dict(b,rect=[.1,.3,.3,.4]),None,None,"local")
    VI.inspect(root,b,None,None,"other")
    assert len(calls) == 3
    assert P.load(root,b["name"]) == p
    (Path(P.folder(root,b["name"]))/R.current(p,"S01")["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError):
        VI.inspect(root,b,None,None,"local")


def test_review_does_not_invent_a_repair_for_occlusion(tmp_path):
    root, p, b = setup(tmp_path)
    def ai(system, user, schema, images):
        assert len(images)==3 and all(images)
        return dict(visible=False, result="discrepancy", observation="Hidden by a hand", correction="Redraw"), {}
    report = VI.inspect(root,dict(b,action="ai",item="CH_MILI",rect=[0,0,.5,.5]),None,ai,"qwen")["report"]
    assert report["result"]=="unclear" and not report["correction"]
    assert P.load(root,b["name"])==p


def test_approved_predecessor_and_time_jump(tmp_path):
    root,p,b=setup(tmp_path)
    def earlier():
        return next(x for x in VI.reference_choices(p,"S03") if x["id"]=="CH_MILI")["earlier"]
    assert earlier()=="S01"
    p["shots"]["S03"]["continuity_intent"]={"transition":"time jump"}
    assert earlier() is None


def test_trim_and_directed_cuts(monkeypatch):
    monkeypatch.setattr(VI.C,"span",lambda *a:dict(in_f=11,out_f=132))
    monkeypatch.setattr(VI.TC,"asked_cuts",lambda *a:[(2,34)])
    p={"shots":{"A":{}}}
    indices=VI.sample_indices(p,"A",{},0,True)
    assert len(indices)==8 and indices[0]==11 and indices[-1]==33
    assert VI.sample_indices(p,"A",{},34,True)[-1]==81
    assert VI.sample_indices(p,"A",{},131,True)==[131]
    assert VI.sample_indices(p,"A",{},200,False)==[131]


def test_busy_lane_and_failed_worker_release(tmp_path,monkeypatch):
    import gpu_lane as lane
    class Runner:
        def lane_dir(self):return str(tmp_path)
        def rain_gate(self):return dict(rendering=False)
    token=lane.acquire(str(tmp_path),"h3")
    with pytest.raises(ValueError,match="busy"):
        VI.invoke({},Runner())
    lane.release(str(tmp_path),token)
    monkeypatch.setenv("ADS_VISION_PYTHON",str(tmp_path/"missing"))
    with pytest.raises(ValueError,match="unavailable"):
        VI.invoke({},Runner())
    assert not lane.state(str(tmp_path)).get("holder")


def test_stale_results_and_lock_release(tmp_path,monkeypatch):
    root,p,b=setup(tmp_path)
    def change(job,runner):
        P.save(root,p)
        return {}
    monkeypatch.setattr(VI,"invoke",change)
    with pytest.raises(P.Conflict):
        VI.inspect(root,dict(b,action="detect",query="boot"),None,None,"local")
    assert not R.LOCK.locked()


def test_detail_http_route(tmp_path,monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    from ads import web_routes as WR
    root,p,b=setup(tmp_path)
    routes=web.RouteTableDef()
    WR.attach(routes,dict(root=root,old_dir=str(tmp_path/"old"),resolve=lambda t:None,runner=Local(tmp_path)))
    monkeypatch.setattr(VI,"invoke",lambda job, runner:dict(detections=[],errors={"owl":"unavailable"}))
    app=web.Application()
    app.add_routes(routes)
    async def api():
        async with TestClient(TestServer(app)) as cl:
            path="/ads/api/continuity/vision"
            res=await cl.post(path,json=b)
            assert res.status==200,await res.text()
            for _ in range(2):
                res=await cl.post(path,json=dict(b,action="detect",query="lantern"))
                assert res.status==200,await res.text()
                result=await res.json()
                assert result["errors"] and "cached" not in result
            assert (await cl.post(path,json=dict(b,rev=-1))).status==409
    asyncio.run(api())
