import asyncio
import json
import pytest
from ads import shot_optimizer as O, project as P, conversation,still_review as R
from test_ads_image_loop import image_job,issue,vision,execute


def setup(tmp_path,answers,sid="S01",limit=2):
    root,p,b,r,loop=image_job(tmp_path,answers,"optimize",sid,limit)
    b["confirm"]="OPTIMIZE_"+str(limit)
    return root,p,b,r,loop


def test_new_baseline_then_fixed_seed_light_trial(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[issue("lighting"),vision],"S03")
    result=execute(loop,b)
    assert result["status"]=="match",result
    assert result["recommendation"]["n"]==2
    assert result["history"][-1]["learned"]=="helped"
    a,z=[r.jobs["p"+str(i)]["job"] for i in [1,2]]
    assert a["seed"]==z["seed"] and a["optimization"]["inputs"]==z["optimization"]["inputs"]
    assert a["ideogram_caption"]!=z["ideogram_caption"]
    assert z["optimization"]["parent"]==1 and z["optimization"]["cues"][0]["axis"]=="lighting"
    assert O.CUES["lighting"][1] in json.loads(z["ideogram_caption"])["instruction_caption"]["style_change_instructions"][0]["desc"]
    assert a["evidence"]["caption_sha"]!=z["evidence"]["caption_sha"]
    after=P.load(root,p["name"])
    assert after["shots"]["S03"]["still"]["approved"] is None
    assert R.current(after,"S03",2)["provenance"]["optimization"]["caption"]==O.SQ.digest(z["ideogram_caption"])


def test_roll_back_regression_and_try_other_prompt(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[issue("camera"),issue("lighting"),vision],limit=4)
    j=execute(loop,b)
    assert j["attempts"]==2 and j["recommendation"]["n"]==3,j
    assert j["history"][1]["lost"]==["lighting"]
    assert not j["history"][1]["improved"]
    assert [row["parent"] for row in j["history"][1:]]==[1,1]
    assert [row["tested"]["variant"] for row in j["history"][1:]]==[0,1]
    assert P.load(root,p["name"])["shots"]["S01"]["still"]["approved"]==1


def test_exhausted_and_uncertain_stops(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[issue("camera")]*4,limit=4)
    j=execute(loop,b)
    assert j["attempts"]==2 and j["recommendation"]["n"]==1,j
    assert "Both prompt" in j["message"]
    a=dict(n=1,checks=dict(camera="discrepancy",lighting="match"),blocked=False)
    for checks in [dict(camera="unclear",lighting="match"),dict(camera="match",lighting="unclear"),dict(camera="match")]:
        assert not O.better(a,dict(a,checks=checks))


@pytest.mark.parametrize("kind",["pass","unclear","accepted"])
def test_unnecessary_generation_avoided(tmp_path,kind):
    def see(*args):
        d=vision(*args)
        if kind=="unclear":
            d["composition"]["camera"]["result"]="unclear"
        return d
    root,p,b,r,loop=setup(tmp_path,[see])
    if kind=="accepted":
        b["key"]=R.context(p,"S01","local",1)["key"]
        def detector(*args):
            return vision(*args) if len(args[-1])==1 else issue("camera")(*args)
        report=R.inspect(root,b,detector,"local")["report"]
        R.inspect(root,dict(b,checked=report["checked"],decision="accepted"),None,"local")
        b["key"]=loop.plan(b)["key"]
    j=execute(loop,b)
    assert j["attempts"]==0 and not r.jobs and len(j["history"])==1,j
    assert P.load(root,p["name"])==p


def test_confirmation_limits_abort_and_stale(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[issue("camera")])
    for change in (dict(limit=0),dict(limit=True),dict(limit=5,confirm="OPTIMIZE_5"),dict(limit=1),dict(confirm="DRAFT")):
        with pytest.raises(ValueError):
            asyncio.run(loop.start(dict(b,**change)))
    with pytest.raises(P.Conflict):
        asyncio.run(loop.start(dict(b,rev=0)))
    async def cancel(*args):
        loop.stop(dict(b,token=loop.job["token"]))
        return dict(valid=True)
    r.check=cancel
    j=execute(loop,b)
    assert j["status"]=="stopped" and not r.jobs


def test_manual_text_not_injected_and_inputs_verified(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[issue("lighting"),vision],limit=1)
    j=execute(loop,b)
    assert j["attempts"]==1
    job=r.jobs["p1"]["job"]
    assert "Restore the intended view" not in job["ideogram_caption"]
    assert not j["history"][-1].get("learned")
    with pytest.raises(P.Conflict):
        O.apply(job,dict(inputs="changed",base=None,cues=[]))
    with pytest.raises(P.Conflict):
        O.apply(job,dict(inputs=None,base="changed",cues=[]))


def test_agent_opens_budget_without_rendering(tmp_path):
    root,p,b,r,loop=setup(tmp_path,[])
    for text in ["Optimize S01","Optimise the still for shot 1","Run autonomous Ideogram optimization on S01"]:
        response=conversation.suggest(root,dict(b,message=text),[],None,"local",r)
        assert response["strategy"]=="optimize" and response["shot"]=="S01" and response["version"]==1
    assert not r.jobs


def test_memory_reorders_only_matching_alternatives(tmp_path):
    path=tmp_path/"trial.json"
    previous=dict(seed=52,caption="source",inputs="same",checks={"prop":"discrepancy"})
    candidate=dict(seed=52,inputs="same",blocked=False,checks={"prop":"discrepancy"},improved=False)
    trial=dict(parent_caption="source",inputs="same",cues=[dict(axis="prop",variant=0)])
    memory={}
    O.observe(path,memory,trial,previous,dict(candidate,seed=53))
    assert not memory
    O.observe(path,memory,trial,previous,candidate)
    assert O.choose("prop",set(),memory)==1
    O.observe(path,memory,trial,previous,candidate)
    assert memory["prop"]["0"]==-1
    assert O.choose("camera",set(),memory)==0


def test_tilt_reveal_respects_the_opening():
    from ads import hand_review,composition
    sh=dict(opens="Close on the shoulder.",cuts=[dict(size="CU",action="Tilt down to the fingers gripping the handle.")])
    assert not hand_review.detail(sh,opening=True)
    assert hand_review.detail(sh)
    for sight in ("Cuts at feet; eye-level view.","Cuts off at waist.", "Full-body portrait", "Waist visible."):
        assert composition.wide_insert("Tight shoulder insert.",sight)
    assert not composition.wide_insert("Tight footwear insert.","Cuts at feet.")
    assert not composition.wide_insert("Tight shoulder insert.","The waist is not visible.")


def test_missing_prop_in_independent_view():
    from ads import composition
    for reading,expected in [("None.","unclear"),("None visible.","unclear"),("No objects are visible.","unclear"),
                             ("Nothing held.","unclear"),("Navy canopy visible above shoulder.","match")]:
        row=dict(axis="prop",result="match",observation="Umbrella rim visible.",independent=reading,expected="Umbrella")
        report=dict(composition=[row],result="match",category="costume",subject="Father",expected="Blue",observation="Blue shirt")
        composition.check_prop_evidence(report, cached=True)
        assert row["result"]==report["result"]==expected
        row.update(result="match",independent="None.")
        report.update(result="discrepancy",axis="camera")
        composition.check_prop_evidence(report)
        assert row["result"]=="unclear" and report["axis"]=="camera" and report["result"]=="discrepancy"
