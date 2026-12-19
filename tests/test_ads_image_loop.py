import asyncio
import pytest
from ads import image_loop as I, project as P, still_review as R
from test_ads_scene_review import vision
from test_ads_quality_loop import setup,execute


def issue(axis):
    def see(*args):
        d=vision(*args)
        d["composition"][axis].update(result="discrepancy",evidence="Visible conflict",correction="Restore the intended view.")
        return d
    return see


def image_job(tmp_path,answers,mode="smart",sid="S01",limit=2):
    root,p,b,r,loop=setup(tmp_path,answers,limit)
    b.update(strategy=mode,id=sid)
    if sid=="S03":
        b.update(n=0,sha256="")
    b["key"]=loop.plan(b)["key"]
    async def check(name,job,images):
        assert images and (job.get("revision") or job.get("ideogram_caption"))
        return dict(valid=True)
    r.check=check
    return root,p,b,r,loop


def test_generate_first_frame_recheck_and_recommend_without_approving(tmp_path):
    root,p,b,r,loop=image_job(tmp_path,[issue("lighting"),vision],"generate","S03")
    result=execute(loop,b)
    assert result["status"]=="match",result
    assert result["attempts"]==2
    assert r.jobs["p1"]["job"]["ideogram_caption"]
    assert r.jobs["p2"]["job"]["revision"]["parent"]==1
    assert result["recommendation"]["n"]==2
    assert P.load(root,p["name"])["shots"]["S03"]["still"]["approved"] is None


def test_rebuild_for_bad_framing_keeps_approved_source(tmp_path):
    root,p,b,r,loop=image_job(tmp_path,[issue("camera"),vision])
    result=execute(loop,b)
    assert result["recommendation"]["n"]==2,result
    assert result["history"][0]["fix"]["method"]=="generate"
    assert result["attempts"]==1 and r.jobs["p1"]["job"]["ideogram_caption"]
    assert P.load(root,p["name"])["shots"]["S01"]["still"]["approved"]==1


def test_changed_issue_stops_and_does_not_displace_source(tmp_path):
    root,p,b,r,loop=image_job(tmp_path,[issue("lighting"),issue("camera")])
    result=execute(loop,b)
    assert result["attempts"]==1 and result["recommendation"]["n"]==1
    assert "changed" in result["message"]


def test_stale_first_frame_plan_never_queues(tmp_path):
    root,p,b,r,loop=image_job(tmp_path,[vision],"generate","S03")
    async def stop(*args):
        loop.stop(dict(b,token=loop.job["token"]))
        return dict(valid=True)
    r.check=stop
    assert execute(loop,b)["status"]=="stopped"
    assert not r.jobs


def test_known_good_version_retained_on_explicit_alternative(tmp_path):
    root,p,b,r,loop=image_job(tmp_path,[vision,issue("lighting")],"generate",limit=1)
    result=execute(loop,b)
    assert result["recommendation"]["n"]==1 and result["recommendation"]["complete"]
    assert r.started==1
    assert R.current(P.load(root,p["name"]),"S01")["n"]==1


def test_unconfirmed_generation_cannot_run(tmp_path):
    root,p,b,r,loop=image_job(tmp_path,[vision],"generate","S03")
    for change in (dict(limit=0,confirm="CHECK"),dict(confirm="GENERATE"),dict(strategy="delete")):
        with pytest.raises(ValueError):
            asyncio.run(loop.start(dict(b,**change)))
    assert not r.jobs


def test_uncertainty_or_incomplete_coverage_never_beats_source():
    row=dict(checks=dict(detail="match",gaze="discrepancy"),blocked=False,n=1,sha256="one")
    for changes in (dict(checks=dict(detail="match")),dict(checks=dict(detail="match",gaze="unclear")),
                    dict(checks=dict(detail="match",gaze="match"),blocked=True)):
        assert I.recommend([row,dict(row,n=2,**changes)])["n"]==1
