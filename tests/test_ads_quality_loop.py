import asyncio
import copy
import pytest
from ads import automatic_review as AR, still_review as R, project as P, quality_loop as Q
from test_ads_desktop_refs import Local
from test_ads_scene_review import setup_review, vision
from test_ads_automatic_review import flagged


class Engine(Local):
    async def check(self,name,job,images):
        assert len(images)==2 and job["revision"]["references"][0]["key"]=="CH_MILI"
        return dict(valid=True)

    async def start(self,name,job,images):
        pid=await super().start(name,job,images)
        self.finish(pid,colour=(50*self.started,80,40))
        return pid


def setup(tmp_path,answers,limit=1):
    root,p,b=setup_review(tmp_path)
    runner=Engine(str(tmp_path/"out"))
    def see(*args):
        if "camera" in args[2]["properties"]:
            return vision(*args)
        return answers.pop(0)(*args)
    auto=runner.still_reviews=AR.Automatic(root,runner,see,lambda:"local")
    loop=Q.QualityLoop(root,runner,auto,every=.001)
    b.update(sha256=R.current(p,"S01",1)["sha256"],limit=limit,confirm="DRAFT" if limit else "CHECK")
    b["key"]=loop.plan(b)["key"]
    return root,p,b,runner,loop


def execute(loop,b):
    async def run():
        await loop.start(b)
        await asyncio.wait_for(loop.task,15)
        return loop.status(b["name"],b["created"])
    return asyncio.run(run())


def test_checked_draft_is_rechecked_and_original_stays_approved(tmp_path):
    def checked(system,user,*args):
        assert "recheck" in system and "Blue sleeve" in user
        return dict(vision(system,user,*args),subject="CH_MILI",category="costume")
    root,p,b,runner,loop=setup(tmp_path,[flagged,checked],2)
    j=execute(loop,b)
    assert j["status"]=="match" and j["attempts"]==1,j
    assert [r["result"] for r in j["history"]]==["discrepancy","match"]
    after=P.load(root,p["name"])["shots"]["S01"]["still"]
    assert after["approved"]==1 and after["versions"][1]["status"]=="draft"
    assert after["versions"][1]["provenance"]["revision"]["parent"]==1
    assert runner.started==1
    assert Q.QualityLoop(root,runner,loop.auto).status(p["name"],p["created"])==j


def test_generic_match_cannot_clear_a_specific_correction(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[flagged,vision],2)
    j=execute(loop,b)
    assert j["status"]=="review" and j["history"][1]["result"]=="unclear" and r.started==1


def test_match_can_be_categorised_as_construction(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[lambda *a:dict(vision(*a),category="construction")],0)
    assert execute(loop,b)["status"]=="match" and not r.jobs


@pytest.mark.parametrize("limit",[0,1,2])
def test_budget_is_exact_even_if_every_review_disagrees(tmp_path,limit):
    root,p,b,r,loop=setup(tmp_path,[flagged]*(limit+1),limit)
    j=execute(loop,b)
    assert j["status"]=="review" and r.started==j["attempts"]==limit,j
    assert len(j["history"])==limit+1
    assert j["history"][0]["fix"]["item"]=="CH_MILI"
    if not limit:
        assert P.load(root,p["name"])==p


def test_new_problem_does_not_expand_original_edit(tmp_path):
    def other(*args):
        return dict(flagged(*args),category="contact")
    root,p,b,r,loop=setup(tmp_path,[flagged,other],2)
    j=execute(loop,b)
    assert "finding changed" in j["message"] and r.started==1,j


@pytest.mark.parametrize("override",[dict(subject="frame"),dict(visibility="obscured"),dict(category="scale"),dict(correction="")])
def test_uncertain_reports_never_trigger_render(tmp_path,override):
    root,p,b,r,loop=setup(tmp_path,[lambda *args:dict(flagged(*args),**override)])
    j=execute(loop,b)
    assert j["status"]=="review" and not r.jobs


def test_invalid_limits_and_old_frames_are_rejected(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[vision])
    for change in (dict(limit=-1),dict(limit=3),dict(limit=True),dict(confirm="CHECK")):
        with pytest.raises(ValueError):
            asyncio.run(loop.start(dict(b,**change)))
    for change in (dict(key="x"),dict(sha256="y"),dict(rev=-1)):
        with pytest.raises(P.Conflict):
            asyncio.run(loop.start(dict(b,**change)))
    assert not r.jobs


def test_stop_and_changed_revision_during_graph_check_never_submit(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[flagged])
    async def stop(*args):
        with pytest.raises(P.Conflict):
            loop.stop(dict(b,token="different"))
        loop.stop(dict(b,token=loop.job["token"]))
        return dict(valid=True)
    r.check=stop
    assert execute(loop,b)["status"]=="stopped"
    b["key"]=loop.plan(b)["key"]
    async def changed(*args):
        q=copy.deepcopy(p)
        q["title"]="Changed"
        P.save(root,q)
        return dict(valid=True)
    r.check=changed
    assert execute(loop,b)["status"]=="review"
    assert not r.jobs


def test_no_repeat_on_restart_or_manual_resolution(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[flagged])
    saved=dict(name=p["name"],created=p["created"],status="running")
    loop._save(saved)
    assert loop.status(p["name"],p["created"])["status"]=="stopped"
    loop.auto.enqueue(b["name"],"S01",1).result(10)
    c=R.context(p,"S01","local",1)
    report=R.read(root,p,c)
    R.inspect(root,dict(b,key=c["key"],decision="intentional",checked=report["checked"]),None,"local")
    b["key"]=loop.plan(b)["key"]
    with pytest.raises(ValueError,match="resolved"):
        asyncio.run(loop.start(b))
    assert not r.jobs
