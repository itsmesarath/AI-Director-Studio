"""Scene continuity checks use throwaway films and a simulated local reviewer."""
import asyncio
from pathlib import Path
import pytest
from ads import project as P, still_review as R, production as D, sequence as SQ, visual_refs as VR
from test_ads_desktop_refs import with_still, Local

def setup_review(tmp_path):
    root,p,v=with_still(tmp_path)
    P.save(root,p)
    p=P.load(root,p["name"])
    c=R.context(p,"S01","local")
    body=dict(name=p["name"],id="S01",n=v["n"],created=p["created"],rev=p["rev"],key=c["key"],model="local")
    return root,p,body

def composition_matches(schema):
    return {k:dict(evidence="Visible as directed",result="match",correction="",standing_at_equal_depth=True)
            for k in schema["properties"]["composition"]["properties"]}

def vision(system,user,schema,images):
    if "camera" in schema["properties"]:
        assert len(images)==1
        return {key:"Visible" for key in schema["properties"]}
    assert len(images)>1
    return dict(result="match",category="consistent",subject="frame",visibility="visible",composition=composition_matches(schema),
                observation="Blue sleeves",region="lower left",correction="",expected="Blue sleeves")

def accept(root,b):
    report=R.inspect(root,b,vision,"local")["report"]
    R.inspect(root,dict(b,checked=report["checked"],decision="accepted"),None,"local")
    return report

def test_version_and_model_bound_decision(tmp_path):
    root,p,b=setup_review(tmp_path)
    with pytest.raises(ValueError):
        R.inspect(root,b,None,"local")
    with pytest.raises(ValueError):
        R.inspect(root,b,lambda *a: {}, "local")
    report=accept(root,b)
    assert R.panel(root,b["name"],"local")["shots"]["S01"]["report"]["decision"]=="accepted"
    assert R.panel(root,b["name"],"other")["shots"]["S01"]["report"] is None
    with pytest.raises(P.Conflict):
        R.inspect(root,dict(b,decision="repair",checked=0),None,"local")
    assert P.load(root,b["name"])==p
    SQ.edit(p,dict(b,op="intent",transition="flashback"))
    assert not VR.match_frame(p,"S03")
    assert R.context(p,"S01","local")["key"]!=report["key"]
    P.save(root,p)
    with pytest.raises(P.Conflict):
        R.inspect(root,b,None,"local")

def test_scene_master_and_region_follow_approved_hash(tmp_path):
    root,p,b=setup_review(tmp_path)
    sha=R.current(p,"S01")["sha256"]
    SQ.edit(p,dict(b,op="master",on=True,sha=sha))
    assert VR.match_frame(p,"S03")["master"]
    p["shots"]["S03"]["cuts"][0].update(action="Close on Mili's left shoulder",size="CU",framing="CU")
    item=p["library"]["CH_MILI"]
    sha=SQ.approved(item)["sha256"]
    data=dict(b,op="crop",id="S03",item="CH_MILI",sha=sha,rect=[.3,.15,.25,.3])
    SQ.edit(p,data)
    assert VR.connections(p)["S03"][0]["region"]==data["rect"]
    assert SQ.region(item,"shoulder_left","replaced") is None
    with pytest.raises(ValueError):
        SQ.edit(p,dict(data,rect=[.2,0,.9,.8]))
    with pytest.raises(P.Conflict):
        SQ.edit(p,dict(data,sha="old"))
    SQ.edit(p,dict(data,rect=None))
    assert not VR.connections(p)["S03"][0]["region"]

def test_no_queue_with_stale_or_unreviewed_still(tmp_path):
    root,p,b=setup_review(tmp_path)
    with pytest.raises(ValueError):
        D.reviewed_scene(root,p,["S01"],"local")
    accept(root,b)
    assert D.reviewed_scene(root,p,["S01"],"local",True)[0]["review"]==b["key"]
    for ids in ([],["S01","S01"],["S03","S01"]):
        with pytest.raises(ValueError):
            D.reviewed_scene(root,p,ids,"local")
    p["library"]["CH_MILI"]["approved"]=1
    with pytest.raises(ValueError):
        D.reviewed_scene(root,p,["S01"],"local")
    p=P.load(root,b["name"])
    Path(P.folder(root,p["name"]),R.current(p,"S01")["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError):
        D.reviewed_scene(root,p,["S01"],"local",True)

def test_reviewed_queue_pause_restart_and_no_replay(tmp_path,monkeypatch):
    root,p,b=setup_review(tmp_path)
    accept(root,b)
    name=p["name"]
    body=dict(b,mode="reviewed",shots=["S01"],confirm="START_REVIEWED")
    manager=D.Production(root,Local(tmp_path),reviewer=lambda:"local")
    calls=[]
    async def render(name,project,row,job):
        calls.append(row["id"])
        project["shots"]["S01"]["takes"].append(dict(n=1,file="draft.mp4",status="draft"))
        P.save(root,project)
        job["rev"]+=1
        return 1
    monkeypatch.setattr(manager,"_render",render)
    monkeypatch.setattr(D,"review",lambda *a:[])
    from ads import continuity_review as MR
    monkeypatch.setattr(MR,"motion",lambda *a:dict(marks=[]))
    async def exercise():
        await manager.start(body)
        with pytest.raises(ValueError):
            await manager.start(body)
        assert D.Production(root,manager.runner).status(name)["status"]=="paused"
        manager.stop(name)
        await manager.task
        assert not calls
        await manager.start(body)
        await manager.task
        assert manager.status(name)["status"]=="review",manager.status(name)
        assert manager.status(name)["rows"][0]["state"]=="draft"
        with pytest.raises(ValueError):
            await manager.start(dict(body,rev=P.load(root,name)["rev"]))
        assert calls==["S01"]
    asyncio.run(exercise())

def test_ownership_is_separate_from_screen_direction():
    f=dict(subjects={"A":dict(role="person",name="Father"),"B":dict(role="person",name="Daughter"),
                     "C":dict(role="object",name="Small Suitcase")},
           cuts=[dict(transfer=True,n=2,action="Father on the right takes the suitcase from Daughter's right hand into his left hand.")])
    p=dict(shots={"S":dict(cuts=[dict(start=3,end=7)])})
    event=SQ.handoffs(p,"S",f)[0]
    assert (event["giver"],event["receiver"],event["to_hand"],event["start"])==("B","A","left",3)


def test_review_api_rechecks_the_exact_version_and_invalidates_only_changes(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    from ads import web_routes as WR
    root,p,b=setup_review(tmp_path)
    routes=web.RouteTableDef()
    WR.attach(routes,dict(root=root,old_dir=str(tmp_path/"old"),resolve=lambda t:None,
                          runner=Local(tmp_path),visual_chat=vision))
    app=web.Application()
    app.add_routes(routes)
    async def api():
        async with TestClient(TestServer(app)) as cl:
            path="/ads/api/continuity/"
            async def panel():
                res=await cl.get(path+"stills",params=dict(name=p["name"],id="S01",n="1"))
                assert res.status==200
                return await res.json()
            data=await panel()
            q=dict(b,key=data["shots"]["S01"]["key"],model=data["model"])
            check=await cl.post(path+"still_check",json=q)
            assert check.status==200,await check.text()
            checked=(await check.json())["report"]["checked"]
            res=await cl.post(path+"still_check",json=dict(q,checked=checked,decision="intentional"))
            assert res.status==200
            assert (await panel())["shots"]["S01"]["report"]["decision"]=="intentional"
            res=await cl.post(path+"sequence",json=dict(b,op="intent",transition="flashback"))
            assert res.status==200,await res.text()
            assert (await panel())["shots"]["S01"]["report"] is None
            stale=await cl.post(path+"still_check",json=q)
            assert stale.status==409
    asyncio.run(api())


def test_time_jump_resets_carried_state_and_master(tmp_path):
    root,p,v=with_still(tmp_path)
    for sh in (p["shots"]["S01"],p["shots"]["S03"]):
        for u in sh["uses"]:
            if u["item"]=="OB_LANTERN":
                u["job"]="Lit" if sh["id"]=="S01" else ""
    assert SQ.state(p,"S03","OB_LANTERN")==("Lit","S01")
    p["shots"]["S03"]["continuity_intent"]={"transition":"time jump"}
    assert SQ.state(p,"S03","OB_LANTERN")==("","")
    assert not VR.match_frame(p,"S03")
