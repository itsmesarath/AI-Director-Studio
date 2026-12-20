"""Continuity planning with a synthetic model reply. Never render or call a provider."""
import pytest

from ads import aiplan, project as P, shotwords, links, compile as CP
from ads import visual_development as development

BRIEF = ("A 20-second film on a Japanese mountain road. Cockpit for six seconds, "
         "cut to high angle drift, continue into a four-second push, then let the car leave.")


def drive():
    shots = []
    for seconds, name, move, action, transition, exit_pose in [
        (6, "Approach", "locked", "The coupe approaches the chevrons", "cut", "Front reaches the sign"),
        (6, "Drift", "pan right", "The coupe slides round the apex", "cut", "Rear still sliding past the apex"),
        (4, "Push", "push in", "The coupe regains traction", "motion", "Rear aligned on the straight"),
        (4, "Exit", "static", "The coupe vanishes around the bend", "cut", "Empty road"),
    ]:
        shots.append(dict(title=name, opens="White coupe on the near lane", things=["Coupe"],
                          cuts=[dict(seconds=seconds, size="WS", camera=move, action=action,
                                     moments=[dict(at=seconds/2, action="The rear passes the red marker")])],
                          direction=dict(transition=transition, landmark="Cedar beside apex",
                                         exit=exit_pose, check="One continuous guardrail")))
    return dict(title="Pass", look="Ink and warm cel shadows", things=[dict(name="Coupe", description="White coupe")],
                scenes=[dict(title="Road", place="Pass", light="dusk", shots=shots)])


def test_plan_to_direct_and_reload(tmp_path):
    p = P.new("Road")
    p["text"]["style"] = "Painted cels"
    calls = []
    def infer(system, user, schema, **options):
        calls.append((system, user, schema))
        return drive()
    plan = development._plan(p, BRIEF, infer)
    assert len(calls) == 1
    assert plan["totals"]["seconds"] * 24 == 480
    assert not p["shots"]
    assert [sh["join"] for sh in plan["scenes"][0]["shots"]] == ["cut", "cut", "motion", "cut"]
    aiplan.apply(p, plan, BRIEF)
    P.save(tmp_path, p)
    p = P.load(tmp_path, "Road")
    assert p["text"]["style"] == "Painted cels"
    assert not links.still_needed(p, "S03")
    assert links.still_needed(p, "S02")
    assert p["shots"]["S03"]["cuts"][0]["moments"][0]["at"] == 2
    assert "red marker" in str(CP.clip_prompt(p, "S02"))
    system, user, _ = shotwords.request(p, "S03", shotwords.present(p, "S03"), "", "", step="direct")
    assert "Rear still sliding past the apex" in user and "Rear aligned on the straight" in user
    assert "Empty road" not in user
    assert "Cedar beside apex" in user
    assert "motion-choreographer" in system
    assert "physics-director" in calls[0][1]
    assert "duration" not in " ".join(plan["notes"]).lower()


def test_dialogue_new_angle_and_scene_reset():
    p = P.new("Bird")
    raw = drive()
    first, second, third = raw["scenes"][0]["shots"][:3]
    first["direction"]["transition"] = "motion"
    second["direction"]["transition"] = "cut"
    raw["scenes"] = [dict(place="Home", shots=[first, second]), dict(place="Station", shots=[third])]
    plan = aiplan.to_plan(p, raw, "12 second film")
    assert [s["join"] for sc in plan["scenes"] for s in sc["shots"]] == ["cut", "cut", "cut"]
    assert any("12" in x and "16" in x for x in plan["notes"])
    _, user, schema = aiplan.request(p, "A quiet conversation beside a window.", "")
    assert "physics-director" not in user
    assert "continuity-supervisor" in user
    shot = schema["properties"]["scenes"]["items"]["properties"]["shots"]["items"]
    assert "direction" in shot["properties"]


@pytest.mark.parametrize("bad", [True, float("nan"), -1, 0, 6, 9, {}, None, "two"])
def test_bad_internal_beat_never_enters_clip(bad):
    raw = drive()
    shot = raw["scenes"][0]["shots"][0]
    shot["cuts"][0]["moments"] = [dict(at=bad, action="Bad beat"), dict(at=2, action="Good beat")]
    shot["direction"] = dict(transition=["motion"], exit={"bogus": 1})
    plan = aiplan.to_plan(P.new("Test"), raw, BRIEF)
    out = plan["scenes"][0]["shots"][0]
    assert out["cuts"][0]["moments"] == [dict(at=2, action="Good beat")]
    assert out["join"] == "cut" and not out.get("direction", {}).get("exit")
    assert any("moment" in n for n in plan["notes"])


def test_cut_local_times_and_single_frame_mode():
    raw = drive()
    shot = raw["scenes"][0]["shots"][2]
    shot["direction"]["transition"] = "prev_refs"
    shot["cuts"].append(dict(seconds=3, action="The driver waves.",
                             moments=[dict(at=1.5, action="Fingers extend")]))
    p = P.new("Test")
    aiplan.apply(p, aiplan.to_plan(p, raw, BRIEF), BRIEF)
    assert links.opens_on_prev(p, "S03") and not links.carries(p, "S03")
    assert p["shots"]["S03"]["cuts"][1]["moments"] == [dict(at=5.5, action="Fingers extend")]


def test_numbered_timing_and_continuation_survive_wrong_ai_scene_splits():
    from ads import film_direction as FD
    text = ("A 20 second film. S01 6s inside. S02 6s cut to the bend. "
            "S03 4s continue the same motion and push closer. S04 4s cut to the rear.")
    raw = drive()
    shots = raw["scenes"][0]["shots"]
    shots[2]["cuts"][0]["seconds"] = 7
    shots[2]["direction"]["transition"] = "cut"
    raw["scenes"] = [dict(place="Pass", light="dusk", shots=[sh]) for sh in shots]
    p = P.new("Road")
    plan = aiplan.to_plan(p, raw, text)
    aiplan.apply(p, plan, text)
    assert plan["totals"]["seconds"] == 20
    assert links.carries(p, "S03")
    assert FD.handoff(p, "S03")["previous_exit"] == "Rear still sliding past the apex"
    raw["scenes"][2]["place"] = "Tunnel"
    changed = aiplan.to_plan(P.new("Test"), raw, text)
    assert changed["scenes"][2]["shots"][0]["join"] == "cut"
    assert FD.shot_marks("S02 5s carry motion") == []
    assert FD.shot_marks("S01 4s carry a bird. S02 4s do not cut.") == [FD.ShotMark(4, ""), FD.ShotMark(4, "")]


def test_carried_camera_angle_only_locked_on_explicit_instruction():
    raw = drive()
    shots = raw["scenes"][0]["shots"]
    shots[1]["cuts"][0]["angle"] = "high angle"
    shots[2]["cuts"][0].update(angle="eye level", size="MWS")
    text = "S01 6s inside. S02 6s cut to high. S03 4s carry motion. {} S04 4s cut to rear."
    for instruction, expected in [("Keep the angle and push in.", "high angle"),
                                  ("Do not keep the angle. Descend.", "eye level")]:
        plan = aiplan.to_plan(P.new("Test"), raw, text.format(instruction))
        out = plan["scenes"][0]["shots"]
        assert out[2]["cuts"][0]["framing"] == "MWS, " + expected
        assert out[3]["cuts"][0]["framing"] == "WS, eye level"
        assert any("S03" in note and "angle" in note for note in plan["notes"])


def test_explicit_cuts_override_previous_frame_default_even_without_model_notes():
    p = P.new("Road")
    p["settings"]["open_prev"] = True
    raw = drive()
    for shot in raw["scenes"][0]["shots"]:
        shot["direction"] = None
    brief = "S01 6s inside. S02 6s cut to high. S03 4s carry motion. S04 4s cut to rear."
    aiplan.apply(p, aiplan.to_plan(p, raw, brief), brief)
    assert links.still_needed(p, "S02") and links.still_needed(p, "S04")
    assert links.carries(p, "S03")


def test_edits_flow_to_next_shot_and_invalid_notes_preserve_plan():
    from ads import film_direction as FD
    p = P.new("Road")
    aiplan.apply(p, aiplan.to_plan(p, drive(), BRIEF), BRIEF)
    retained = p["shots"]["S02"]["direction"].copy()
    with pytest.raises(ValueError):
        P.edit_shot(p, "S02", {"direction": {"landmark": "New", "check": ["oops"]}})
    assert p["shots"]["S02"]["direction"] == retained
    P.edit_shot(p, "S02", {"direction": {"exit": "Crossing the  white line", "check": ""}})
    assert FD.handoff(p, "S03")["previous_exit"] == "Crossing the white line"
    assert p["shots"]["S02"]["direction"]["landmark"] == retained["landmark"]
    assert "check" not in p["shots"]["S02"]["direction"]


def test_local_reviewers_get_separate_task_and_writer_retains_original_schema():
    from ads import adaptive_director as ad
    calls = []
    def call(system, user, schema, images, limit):
        calls.append((user, schema, limit))
        if schema is ad.NOTE:
            return {"note": "Check the guardrail."}
        return {"shots": []}
    schema = {"properties": {"shots": {"type": "array"}}}
    ad.team(call, "Direct this shot.", "Write the entire answer now.", schema, None, 3600)
    assert len(calls) == 4
    for (prompt, fields, limit), role in zip(calls, ad.ROLES):
        assert prompt.index(role) > prompt.index("entire answer")
        assert fields["required"] == ["note"] and limit < 3600
    assert calls[-1][1] == schema and calls[-1][2] == 3600
    assert "Check the guardrail" in calls[-1][0]
