import copy

import pytest

from ads import predictive as PD, links as LK, project as P, recipes as RC
from ads import sequence as SQ, shotruns as SR, visual_refs as VR
from test_ads_desktop_refs import Local, with_still


@pytest.mark.parametrize("text,expected", [
    ("An open door and a closed navy umbrella", "closed"),
    ("She waits under the umbrella", "open"),
    ("A closed doorway, a navy umbrella on the floor", ""),
    ("The umbrella is not open", ""),
    ("An open umbrella and a folded umbrella", ""),
])
def test_state_belongs_to_the_prop(text, expected):
    assert PD.cue(text, "Navy umbrella") == expected


def test_carry_exit_through_cutaway_and_reset(tmp_path):
    _, p, _ = with_still(tmp_path)
    sh = p["shots"]["S01"]
    sh["opens"] = "Mili holds the unlit paper lantern"
    sh["cuts"][0]["action"] = "Mili lights the paper lantern"
    state = PD.flow(p)
    assert state["S01"]["OB_LANTERN"]["entry"] == "unlit"
    assert state["S03"]["OB_LANTERN"]["entry"] == "lit"
    assert VR.match_frame(p, "S03") is None
    p["shots"]["S03"]["opens"] = "Mili holds the unlit paper lantern"
    assert any(r["code"] == "transition" for r in PD.report(p,"S03")["risks"])
    del p["shots"]["S03"]["opens"]
    p["shots"]["S03"]["continuity_intent"] = dict(transition="time jump")
    assert PD.flow(p)["S03"]["OB_LANTERN"]["entry"] == ""
    assert VR.match_frame(p, "S03") is None


def test_negated_action_does_not_change_the_exit():
    assert PD.action_state("He never opens the umbrella","Navy umbrella") == ""
    assert PD.action_state("They fold the umbrella and don't open it","Navy umbrella") == "closed"


def test_acknowledgment_expires_when_direction_changes(tmp_path):
    _, p, _ = with_still(tmp_path)
    sh = p["shots"]["S03"]
    sh["opens"] = "Mili holds the open paper lantern"
    sh["continuity_pins"] = {"OB_LANTERN": dict(sha256=LK.approved_sha(p,"OB_LANTERN"), state="closed")}
    card = PD.report(p,"S03",plan={})
    assert card["confirm"] and any(r["code"] == "state" for r in card["risks"])
    ack = dict(prediction_ack=card["key"])
    PD.guard(dict(prediction=card),ack)
    sh["cuts"][0]["action"] = "Tara flies to the left"
    with pytest.raises(ValueError,match="Predictive continuity"):
        PD.guard(dict(prediction=PD.report(p,"S03",plan={})),ack)
    assert PD.report(p,"S03",plan={},source="accepted")["guidance"] == ""


def test_spare_slots_never_displace_inputs_or_split_a_pair(tmp_path):
    _, p, _ = with_still(tmp_path)
    inputs = [dict(item=i,n=1,sha256=i,file=i,detail="hands_left") for i in ("CH_MILI","CH_TARA")]
    plan = dict(inputs=inputs,insert=True)
    PD.support(p,"S03",plan,3)
    assert len(SQ.slots(plan)) == 2
    PD.support(p,"S03",plan,4)
    assert RC.picture_count(plan) == len(SQ.slots(plan)) == 4
    assert [r["owner_of"] for r in SQ.slots(plan)[2:]] == [1,2]
    assert all("detail" not in r for r in SQ.slots(plan)[2:])


def test_ratio_guard_needs_comparable_standing_positions(tmp_path,monkeypatch):
    _, p, _ = with_still(tmp_path)
    info = PD.SP.plan(p,"S03")
    people = [s for s in info["subjects"] if s["kind"]=="person"]
    for s, cm in zip(people,(160,80)):
        s.update(cm=cm, measurable=True, guide=dict(y=.85,h=.6))
    info.update(level=True,depth=False,size="WS")
    monkeypatch.setattr(PD.SP,"plan",lambda *_:info)
    card = PD.report(p,"S03",plan={"blocking":True})
    assert card["confirm"] and card["ratios"][0]["target"] == .5
    assert PD.report(p,"S03",plan={})["ratios"][0]["measured"] is None
    assert PD.report(p,"S03")["ratios"][0]["measured"] is None
    info["depth"] = True
    assert PD.report(p,"S03",plan={"blocking":True})["ratios"][0]["measured"] is None


def test_film_matches_render_and_never_saves(tmp_path):
    root, p, _ = with_still(tmp_path)
    P.save(root,p)
    before = copy.deepcopy(P.load(root,p["name"]))
    body = {k:before[k] for k in ("name","created","rev")}
    runner = Local(tmp_path)
    film = PD.film(root,body,runner)
    assert P.load(root,p["name"]) == before
    row = next(r for r in film["shots"] if r["id"]=="S03")
    job, images = SR._still_job(root,p["name"],runner,dict(id="S03",seed=12,engine="ideogram_46_dev"),start=True)
    assert len(row["slots"]) == len(images) <= 4
    assert job["evidence"]["prediction"] == row["key"]
    with pytest.raises(P.Conflict):
        PD.film(root,dict(body,rev=-1),runner)
