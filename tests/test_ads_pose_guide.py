"""Automatic poses must agree in the forecast, caption, collage and job evidence."""
import copy
import pytest
from PIL import Image, ImageChops

from ads import pose_guide as PG, predictive as PD, project as P, shotruns as SR
from test_ads_interactions import scene
from test_ads_desktop_refs import Local


@pytest.fixture
def shot(tmp_path):
    root, p, sh = scene(tmp_path)
    P.save(root, p)
    runner = Local(tmp_path)
    card = SR.still_dry_run(root, p["name"], runner, "S01")
    return root, p, runner, card["plan"], sh["opens"]


def test_projected_contact_and_render_inputs(shot):
    root, p, runner, plan, _ = shot
    pose = plan["pose"]
    small, adult = sorted(pose["actors"], key=lambda a:a["height"])
    assert small["height"]/adult["height"] == pytest.approx(112/172, abs=.001)
    joined, grip = adult["arms"]
    assert joined["hand"] == "right" and grip["hand"] == "left"
    assert small["arms"][0]["points"][-1] == joined["points"][-1]
    assert small["arms"][0]["points"][-2] != joined["points"][-2]
    assert grip["points"][-1] == pose["shaft"]["grip"]
    assert grip["points"][-1][1] < pose["shaft"]["base"][1] < joined["points"][-1][1]
    assert PD.film_cards(root,p,runner)[0]["pose"] == pose
    job, images = SR._still_job(root,p["name"],runner,dict(id="S01",seed=100))
    assert job["evidence"]["pose"] == pose
    assert "points of contact in image 1" in job["ideogram_caption"]
    assert len(images) == len(job["evidence"]["order"]) == 4
    SR.RUNS.change(root, p["name"], lambda q: SR.PM.accept(q,"still","S01","My own pose.",
                   built=plan["prompt"],meta={"source":"hand"}))
    plain, refs = SR._still_job(root,p["name"],runner,dict(id="S01",seed=100))
    assert plain["prompt"] == "My own pose."
    assert "pose" not in plain["evidence"]
    assert refs[0] != images[0] and refs[1:3] == images[1:3]
    with Image.open(refs[0]) as a, Image.open(images[0]) as b:
        diff = ImageChops.difference(a,b)
        assert diff.getbbox()
        assert diff.crop((0,0,a.width,a.height//3)).getbbox() is None


@pytest.mark.parametrize("reason",["manual","insert","layout","unknown","conflict","reach","edge","folded","rear"])
def test_unsolved_pose_does_not_change_framing(shot,reason):
    _, _, _, plan, opening = shot
    plan = copy.deepcopy(plan)
    ix = plan["interaction"]
    girl = next(i["box"] for i in plan["inputs"] if i["item"]=="CH_MILI")
    if reason=="manual":
        plan["automatic"]=False
    elif reason in ("insert","layout"):
        plan[reason]=True
    elif reason=="unknown":
        ix["hands"][0]["hand"]=""
    elif reason=="conflict":
        ix["grips"][0]["hand"]="right"
    elif reason=="reach":
        girl["x"]=.08
    elif reason=="edge":
        girl["y"]=.05
    elif reason=="folded":
        ix["grips"][0]["state"]="closed"
    else:
        opening="They walk away from the camera"
    before = copy.deepcopy(plan)
    assert PG.solve(plan,ix,opening) is None
    assert plan == before


def test_join_without_prop_and_manual_sources(shot):
    _,p,_,plan,opening = shot
    ix = copy.deepcopy(plan["interaction"])
    ix["grips"]=[]
    pose = PG.solve(plan,ix,opening)
    assert pose["shaft"] is None and len(pose["actors"])==2
    for engine, source in [("minimax_h3_image","built"),("ideogram_46_dev","typed"),("ideogram_46_dev","prompter")]:
        assert PD.report(p,"S01",plan=plan,engine=engine,source=source)["pose"] is None
