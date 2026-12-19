import asyncio
import subprocess
from pathlib import Path

import pytest

from ads import autofilm as F, production as A, project as P, links as L
from test_ads_pipeline import fixture
from test_ads_m5 import _png


def setup(tmp_path):
    service,body=fixture(tmp_path)
    return service,dict(body,mode="film",confirm="START_FILM",retry=True)


def drive(service,body):
    async def go():
        await service.start(body)
        await service.task
    asyncio.run(go())
    return service.status(body["name"])


def test_draft_selection_needs_local_review_and_preserves_choice(tmp_path):
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    st=p["shots"]["S01"]["still"]
    st["approved"]=None
    st["versions"][0]["status"]="draft"
    P.add_still(service.root,p,"S01",_png(tmp_path/"second.png",(80,10,15)),L.still_inputs(p,"S01"))
    P.save(service.root,p)
    assert F.prepare(p,A.steps(p))[0]["candidate"]==2
    with pytest.raises(ValueError,match="Local AI"):
        drive(service,dict(b,rev=p["rev"],use_drafts=True))
    with pytest.raises(ValueError,match="Review S01"):
        drive(service,dict(b,rev=p["rev"]))
    st["versions"][-1]["source"]="upload"
    assert not F.prepare(p,A.steps(p))[0].get("candidate")
    assert not service.task


def test_batch_opening_review_before_animation(tmp_path,monkeypatch):
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    for sh in p["shots"].values():
        sh["still"].update(approved=None)
        sh["still"]["versions"][0]["status"]="draft"
    P.save(service.root,p)
    service.visual=lambda *args:None
    async def check(service,p,sid,n,visual):
        assert visual
        return ([] if sid=="S02" else ["Check identity"]),True
    monkeypatch.setattr(F,"opening",check)
    job=drive(service,dict(b,rev=p["rev"],use_drafts=True,visual=True))
    assert job["status"]=="review" and "S01, S03" in job["message"]
    assert [s["still"]["approved"] for s in P.load(service.root,b["name"])["shots"].values()]==[None,1,None]
    assert not service.runner.started


@pytest.mark.parametrize("case",["recovered","limit","pause","edit","failed","scan","disabled","restart"])
def test_bounded_retries_and_checkpoints(tmp_path,monkeypatch,case):
    service,b=setup(tmp_path)
    calls=[]
    exports=[]
    if case=="disabled":
        b["retry"]=False
    async def render(name,p,row,job):
        sid=row["id"]
        calls.append(sid)
        if case=="failed":
            raise ValueError("Host unavailable")
        t=P.add_take(service.root,p,sid,_png(tmp_path/"clip.mp4",(10,20,len(calls))),L.clip_inputs(p,sid),seed=len(calls))
        t.update(frames=124,width=1080,height=1920,audio=True)
        P.save(service.root,p)
        job["rev"]+=1
        return t["n"]
    def check(manager,p,sid,n,job):
        if case=="pause":
            manager.stop(b["name"])
        if case=="edit":
            P.save(manager.root,p)
        return ["Check motion"] if sid=="S01" and (n==1 or case=="limit") else []
    def export(*args,**kwargs):
        exports.append(kwargs["expected_rev"])
        return dict(file="media/exports/test.mp4",**kwargs["size"])
    def scan(*args):
        if case=="restart" and len(exports)==1 and not getattr(scan,"seen",False):
            scan.seen=True
            raise ValueError("Interrupted scan")
        return {"report":dict(frames=360,verification={"ok":True},marks=[
            dict(key="a",text="Black frames",level=2)] if case=="scan" else [])}
    monkeypatch.setattr(service,"_render",render)
    monkeypatch.setattr(F,"clip",check)
    monkeypatch.setattr(F.CUT,"export_film",export)
    monkeypatch.setattr(F.film_qc,"run",scan)
    job=drive(service,b)
    p=P.load(service.root,b["name"])
    if case in ("recovered","scan","restart"):
        assert calls==["S01","S01","S02","S03"]
        assert p["shots"]["S01"]["kept"]==2 and len(p["shots"]["S01"]["takes"])==2
        assert next(r for r in job["rows"] if r.get("retry"))["retry"]["notes"]==["Check motion"]
        if case=="restart":
            assert job["status"]=="failed"
            job=drive(A.Production(service.root,service.runner),dict(b,rev=p["rev"]))
        assert job["status"]==("review" if case=="scan" else "done"),job
        assert job["scan"]["frames"]==360 and len(exports)==1
    else:
        assert not exports
        assert not p["shots"]["S01"].get("kept")
        assert len(calls)==(2 if case=="limit" else 1)
        assert job["status"]=={"failed":"failed","pause":"paused","edit":"failed"}.get(case,"review")


def test_real_assembly_and_scan_of_kept_takes(tmp_path):
    service,b=setup(tmp_path)
    ff=F.CUT.find_ffmpeg()
    if not ff:
        pytest.skip("No ffmpeg")
    p=P.load(service.root,b["name"])
    # Use small local test footage and actual ffmpeg to exercise the delivery path.
    src=tmp_path/"take.mp4"
    subprocess.run([ff,"-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=180x320:rate=24:duration=5",
        "-f","lavfi","-i","sine=frequency=250:duration=5","-c:v","libx264","-c:a","aac",str(src)],check=True)
    for sid in P.film_order(p):
        t=P.add_take(service.root,p,sid,str(src),L.clip_inputs(p,sid),seed=1)
        t.update(frames=120,width=180,height=320,audio=True)
        P.keep_take(p,sid,t["n"])
    P.save(service.root,p)
    job=drive(service,dict(b,rev=p["rev"]))
    assert job["status"] in ("review","done"),job["message"]
    assert job["scan"]["frames"]==360 and job["scan"]["verified"],job["scan"]
    assert (Path(P.folder(service.root,b["name"]))/job["export"]["file"]).is_file()
    assert not service.runner.started


@pytest.mark.parametrize("outcome",["match","unclear","discrepancy"])
def test_still_comparison_defects_and_uncertainty(tmp_path,outcome):
    from test_ads_scene_review import composition_matches, vision
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    def visual(system,context,schema,images):
        if "camera" in schema["properties"]:
            return vision(system,context,schema,images)
        assert len(images)>1
        return dict(subject="frame",region="figure",visibility="visible",observation="Checked outfit",composition=composition_matches(schema),
                    expected="Original coat",category="consistent" if outcome=="match" else "costume",
                    result=outcome,correction="Restore the original coat." if outcome=="discrepancy" else "")
    service.visual=visual
    notes,retryable=asyncio.run(F.opening(service,p,"S01",1,True))
    assert bool(notes)==(outcome!="match")
    assert retryable==(outcome=="discrepancy")


def test_single_take_candidate_and_ambiguous_alternatives(tmp_path):
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    for i in (1,2):
        P.add_take(service.root,p,"S01",_png(tmp_path/"take.mp4",(10,i,12)),L.clip_inputs(p,"S01"),seed=i)
        row=next(r for r in F.prepare(p,A.steps(p)) if r["kind"]=="clip")
        assert row.get("candidate")== (1 if i==1 else None)
