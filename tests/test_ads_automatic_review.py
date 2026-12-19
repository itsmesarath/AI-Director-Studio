"""Production and manual collections share a read-only continuity check."""
import asyncio
import threading
import pytest
from ads import automatic_review as A, still_review as R, project as P, runs, shotruns as SR
from test_ads_scene_review import setup_review, vision, composition_matches
from test_ads_m4 import _film, Runner


def flagged(system, user, schema, images):
    if "camera" in schema["properties"]:
        return vision(system,user,schema,images)
    return dict(result="discrepancy",category="costume",subject=schema["properties"]["subject"]["enum"][0],
                visibility="visible",observation="Green stripe on the cuff",region="Left cuff",composition=composition_matches(schema),
                correction="Restore the blue cuff.",expected="Blue sleeve")


def test_render_collection_is_nonblocking_and_deduplicated(tmp_path):
    root=str(tmp_path/"projects")
    _film(root,tmp_path)
    runner=Runner(str(tmp_path/"out"))
    wait,started=threading.Event(),threading.Event()
    calls=[]
    def see(*args):
        calls.append(True)
        started.set()
        wait.wait(10)
        return flagged(*args)
    a=runner.still_reviews=A.Automatic(root,runner,see,lambda:"local")
    asyncio.run(SR.start_still(root,"lamp",runner,dict(id="S02",confirm="GENERATE",seed=3)))
    assert not runs.sync(root,"lamp",runner)["arrived"] and not calls
    runner.finish("p1")
    out=runs.sync(root,"lamp",runner)
    assert out["arrived"]==[dict(kind="still",shot="S02",n=1)]
    try:
        assert started.wait(5)
        p=P.load(root,"lamp")
        assert a.status(p,"S02",1)["state"]=="comparing"
        task=a.enqueue("lamp","S02",1)
        assert not runs.sync(root,"lamp",runner)["arrived"]
        assert task is a.enqueue("lamp","S02",1)
    finally:
        wait.set()
    task.result(10)
    assert len(calls)==2 and P.load(root,"lamp")==p
    assert a.status(p,"S02",1)["report"]["automatic"]
    assert runner.started==1
    runs.change(root,"lamp",lambda q:P.approve_still(q,"S02",1))
    p=P.load(root,"lamp")
    status=a.status(p,"S02",1)
    assert status["report"]["correction"]=="Restore the blue cuff."
    with pytest.raises(ValueError,match="suggested repair"):
        asyncio.run(SR.start_clip(root,"lamp",runner,dict(id="S02",confirm="QUEUE")))
    assert not a.before_clip(p,"S02",status["ack"])
    assert runner.started==1


def test_new_report_invalidates_ack_and_respects_decision(tmp_path):
    root,p,b=setup_review(tmp_path)
    a=A.Automatic(root,None,flagged,lambda:"local")
    a.enqueue(b["name"],"S01",1).result(10)
    old=a.status(p,"S01",1)
    assert a.before_clip(p,"S01")
    report=R.inspect(root,dict(b,refresh=True),flagged,"local")["report"]
    assert a.before_clip(p,"S01",old["ack"])
    R.inspect(root,dict(b,checked=report["checked"],decision="intentional"),None,"local")
    assert not a.before_clip(p,"S01")
    a.enqueue(b["name"],"S01",1).result(10)
    assert a.status(p,"S01",1)["report"]["decision"]=="intentional"
    assert P.load(root,b["name"])==p


def test_automatic_off_explicit_retry_and_no_replay(tmp_path):
    root,p,b=setup_review(tmp_path)
    a=A.Automatic(root,None,vision,lambda:"local")
    with pytest.raises(P.Conflict):
        a.configure(dict(b,enabled=False,rev=-1))
    a.configure(dict(b,enabled=False))
    assert a.enqueue(b["name"],"S01",1) is None
    assert not a.enabled(p)
    with pytest.raises(P.Conflict):
        a.retry(dict(b,key="stale"))
    a.retry(b)
    a.pool.shutdown(wait=True)
    state=a.status(p,"S01",1)
    assert state["report"]["result"]=="match" and not state["enabled"]
    assert P.load(root,b["name"])==p


def test_local_failure_is_manual_and_retryable(tmp_path):
    root,p,b=setup_review(tmp_path)
    a=A.Automatic(root,None,lambda *a:1/0,lambda:"local")
    assert a.enqueue(b["name"],"S01",1).result(10)
    assert a.status(p,"S01",1)["state"]=="manual"
    assert not R.LOCK.locked()
    a.visual=vision
    a.enqueue(b["name"],"S01",1).result(10)
    assert a.status(p,"S01",1)["report"]["result"]=="match"
    assert P.load(root,b["name"])==p


def test_direction_change_mid_check_discards_result(tmp_path):
    root,p,b=setup_review(tmp_path)
    def change(*args):
        p["shots"]["S01"]["opens"]="Unrelated action"
        P.save(root,p)
        return flagged(*args)
    a=A.Automatic(root,None,change,lambda:"local")
    a.enqueue(b["name"],"S01",1).result(10)
    assert a.status(p,"S01",1)["state"]=="changed"
    assert not R.read(root,p,dict(key=b["key"]))


def test_unrelated_save_retains_check(tmp_path):
    root,p,b=setup_review(tmp_path)
    def change(*args):
        p["title"]="Renamed"
        P.save(root,p)
        return vision(*args)
    a=A.Automatic(root,None,change,lambda:"local")
    a.enqueue(b["name"],"S01",1).result(10)
    assert a.status(p,"S01",1)["state"]=="complete"


def test_agreement_filters_weak_and_ambiguous_searches():
    def row(source,x=0,score=.8):
        return dict(source=source,score=score,box=[x,.1,.25,.3])
    assert not A.candidate([row("reference")])
    assert not A.candidate([row("grounding",score=.2),row("owl")])
    assert not A.candidate([row("grounding"),row("owl",.5)])
    assert not A.candidate([row("grounding"),row("owl"),row("grounding",.6),row("owl",.6)])
    assert A.candidate([row("grounding"),row("reference",.05)])["box"]==row("grounding")["box"]


def test_stale_pins_do_not_enter_the_comparison(tmp_path):
    root,p,b=setup_review(tmp_path)
    p["shots"]["S01"]["continuity_pins"]={"CH_MILI":dict(sha256="stale",state="Hood down")}
    c=R.context(p,"S01","local")
    assert not any(r["id"]=="CH_MILI" for r in c["refs"])
    assert any("Changed pin" in s for s in c["problems"])


def test_pin_only_reference_can_guide_a_targeted_edit(tmp_path):
    from test_ads_desktop_refs import Local
    from test_ads_m4 import _png
    root,p,b=setup_review(tmp_path)
    P.add_item(p,"OB_LAMP","object","Lamp")
    P.add_version(root,p,"OB_LAMP",_png(tmp_path/"lamp.png",(155,70,30)),source="upload")
    P.approve(p,"OB_LAMP",1)
    item=p["library"]["OB_LAMP"]
    pin=dict(state="Off",sha256=item["versions"][0]["sha256"])
    p["shots"]["S01"]["continuity_pins"]={"OB_LAMP":pin}
    P.save(root,p)
    c=R.context(p,"S01","local")
    assert c["refs"][0]["state"]=="Off"
    assert not any(row["item"]=="OB_LAMP" for row in c["evidence"])
    request=dict(b,rev=p["rev"],sha256=c["v"]["sha256"],refs=["OB_LAMP"],change="Restore the rim")
    job,images=SR.revision_job(root,p["name"],Local(tmp_path),request)
    assert len(images)==2 and job["revision"]["references"][0]["sha256"]==pin["sha256"]
    pin["sha256"]="stale"
    P.save(root,p)
    with pytest.raises(P.Conflict):
        SR.revision_job(root,p["name"],Local(tmp_path),dict(request,rev=p["rev"]))


def test_batch_waits_for_review_and_stops_before_clip(tmp_path,monkeypatch):
    from ads import production as D
    root,p,b=setup_review(tmp_path)
    runner=Runner(str(tmp_path/"out"))
    runner.still_reviews=A.Automatic(root,runner,flagged,lambda:"local")
    manager=D.Production(root,runner,flagged,reviewer=lambda:"local")
    calls=[]
    async def render(name,project,row,job):
        calls.append(row["kind"])
        return 1
    monkeypatch.setattr(manager,"_render",render)
    monkeypatch.setattr(D,"border_warning",lambda path:[])
    job=dict(b,status="running",mode="autonomous",visual=False,stopping=False,rows=[
        dict(kind=k,id="S01",state="missing") for k in ("still","clip")])
    asyncio.run(manager._run(b["name"],job))
    assert calls==["still"] and job["status"]=="review",job
    assert "Restore the blue cuff." in job["rows"][0]["notes"]
    assert P.load(root,b["name"])==p
