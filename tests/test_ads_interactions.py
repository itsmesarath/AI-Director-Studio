"""Frame-zero interaction plans for Studio prompts, forecasts and run evidence."""
import copy
import pytest

from ads import interactions as IX, predictive as PD, project as P, shotruns as SR, choreography as CH
from test_ads_desktop_refs import Local
from test_ads_blocking import _ready


def scene(tmp_path):
    root,p=_ready(tmp_path)
    sh=p["shots"]["S01"]
    p["library"]["CH_TARA"].update(name="Father",size_cm=172,sheet="")
    p["library"]["CH_MILI"]["size_cm"]=112
    p["library"]["OB_LANTERN"].update(name="Navy umbrella",size_cm=100)
    sh.update(opens="Mili and Father walk hand in hand toward the camera under the open navy umbrella.",
              sides={"CH_MILI":"left","CH_TARA":"right"})
    sh["cuts"][0]["action"]="They walk under the navy umbrella in Father's left hand, then Mili jumps."
    return root,p,sh


def test_cut_ownership_contact_scale_and_ideogram_job(tmp_path):
    root,p,sh=scene(tmp_path)
    P.save(root,p)
    runner=Local(tmp_path)
    card=SR.still_dry_run(root,p["name"],runner,"S01")
    interaction=card["prediction"]["interaction"]
    grip=interaction["grips"][0]
    assert (grip["owner"],grip["hand"],grip["origin"])==("CH_TARA","left","First cut")
    assert [r["hand"] for r in interaction["hands"]]==["left","right"]
    assert interaction["scale"][0]["ratio"]==.6512
    job,images=SR._still_job(root,p["name"],runner,dict(id="S01",seed=100))
    assert job["evidence"]["interaction"]==interaction
    assert interaction["guidance"] in job["ideogram_caption"]
    assert "Father's left hand grips" in job["ideogram_caption"]
    assert "Mili jumps" not in job["ideogram_caption"] and not runner.jobs
    assert len(images)==len(job["evidence"]["order"])


def test_separated_opening_preserved_and_no_future_action(tmp_path):
    _,p,sh=scene(tmp_path)
    sh.update(opens="Father holds his palm open. Mili's hand hangs at her side.",
              first=["CH_MILI","CH_TARA"])
    sh["cuts"][0]["action"]="Mili reaches over and takes Father's hand."
    r=PD.report(p,"S01",plan={})
    assert r["interaction"]["contact"]=="apart" and not r["interaction"]["grips"]
    assert "clear gap" in r["guidance"] and "umbrella" not in r["guidance"].lower()
    assert PD.report(p,"S01",plan={},source="typed")["guidance"]==""


def test_saved_grip_and_explicit_opening_disagree_and_invalidate_ack(tmp_path):
    _,p,sh=scene(tmp_path)
    sh["opens"]="Father holds the open navy umbrella in his right hand."
    cue=dict(lead="CH_TARA",partner="CH_MILI",grip="hold",touch="none",prop="OB_LANTERN",hand="left")
    sh["choreography"]={"0":dict(stamp=CH._stamp(p,sh,0),cue=cue)}
    r=PD.report(p,"S01",plan={})
    assert r["confirm"] and any(risk["code"]=="interaction" for risk in r["risks"])
    assert "grips" not in r["guidance"]
    PD.guard(dict(prediction=r),dict(prediction_ack=r["key"]))
    sh["opens"]="Father holds the open navy umbrella in his left hand."
    fresh=PD.report(p,"S01",plan={})
    assert fresh["key"]!=r["key"] and not fresh["interaction"]["problems"]


def test_collision_and_transfer_stay_separate(tmp_path):
    _,p,sh=scene(tmp_path)
    p["library"]["OB_LEAF"]["name"]="Small suitcase"
    sh["uses"].append(dict(item="OB_LEAF",role="object"))
    sh["opens"]="Father holds the navy umbrella in his right hand and the small suitcase in his right hand."
    r=PD.report(p,"S01",plan={})
    assert r["confirm"] and any("assigned to both" in risk["text"] for risk in r["risks"])
    sh["opens"]="Father holds the navy umbrella high over Mili in his right hand and the small suitcase in his left."
    sh["cuts"][0]["action"]="Mili reaches across with her left hand and takes the navy umbrella from Father's right hand."
    sh2=copy.deepcopy(sh)
    sh2.update(id="S03",opens="Mili and Father walk under the navy umbrella.")
    sh2["cuts"][0]["action"]="They walk together."
    p["shots"]["S03"]=sh2
    p["scenes"][0]["shots"].append("S03")
    states=PD.flow(p)
    assert states["S01"]["OB_LANTERN"]["owner"]=="CH_TARA"
    assert states["S01"]["OB_LEAF"]["grasp"]["hand"]=="left"
    assert states["S03"]["OB_LANTERN"]["grasp"]["owner"]=="CH_MILI"
    assert states["S03"]["OB_LANTERN"]["grasp"]["hand"]=="left"
    sh2["continuity_intent"]={"transition":"time jump"}
    assert "grasp" not in PD.flow(p)["S03"]["OB_LANTERN"]


def test_saved_pass_starts_with_giver_and_stale_choreography_drops_out(tmp_path):
    _,p,sh=scene(tmp_path)
    sh["opens"]="Father holds the open navy umbrella in his right hand."
    sh["cuts"][0]["action"]="They stand still."
    cue=dict(lead="CH_TARA",partner="CH_MILI",grip="pass",touch="none",prop="OB_LANTERN",hand="right",receive="left")
    sh["choreography"]={"0":dict(stamp=CH._stamp(p,sh,0),cue=cue)}
    row=PD.flow(p)["S01"]["OB_LANTERN"]
    assert row["owner"]=="CH_TARA" and row["end_owner"]=="CH_MILI"
    assert row["events"][0]["to_hand"]=="left"
    sh["cuts"][0]["action"]="They walk slowly."
    assert not PD.flow(p)["S01"]["OB_LANTERN"]["events"]


def test_named_hands_overrule_screen_position_and_later_join_is_not_early(tmp_path):
    _,p,sh=scene(tmp_path)
    sh["first"]=["CH_MILI","CH_TARA"]
    sh["opens"]="Mili's right hand holds Father's left hand."
    pair=PD.report(p,"S01",plan={})["interaction"]
    assert pair["contact"]=="joined" and [c["hand"] for c in pair["hands"]]==["right","left"]
    sh["opens"]="They are not holding hands, then they walk hand in hand."
    assert PD.report(p,"S01",plan={})["interaction"]["contact"]=="apart"


def test_design_geometry_belongs_to_the_correct_prop_and_review(tmp_path):
    from ads import composition,sequence
    _,p,sh=scene(tmp_path)
    p["library"]["OB_LANTERN"]["description"]="A straight shaft with a curved wooden handle."
    words=PD.report(p,"S01",plan={})["interaction"]["guidance"]
    assert "wooden J-shaped handle" in words and "below the little finger" in words
    report=composition.directions(p,"S01",sequence.facts(p,"S01"),[])
    assert words in report["prop"]
    p["library"]["OB_LANTERN"]["description"]="An aluminum shaft with a straight grip."
    assert "J-shaped" not in PD.report(p,"S01",plan={})["interaction"]["guidance"]


@pytest.mark.parametrize("line,expected",[
    ("Mili stands on the left holding a lantern.",("a","")),
    ("Mili carries the lantern in her left hand.",("a","left")),
    ("The lantern is on the floor. Mili then picks up the lantern.",None),
    ("Mili is not holding the lantern.",None),
    ("The lantern is in her lap.",None),
    ("Mili holds the lantern over Father in her right hand.",("a","right")),
    ("Mili holds the lantern in her right hand over Father, with the bag hanging from Father's left hand.",("a","right"))])
def test_local_hand_binding(line,expected):
    assert IX.binding(line,"Lantern",{"Mili":"a","Father":"b"},["Lantern","Bag"])==expected
