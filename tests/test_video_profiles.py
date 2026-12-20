"""Text-only prompt dispatch. All models and production callbacks are stand-ins."""
import json
from pathlib import Path

import pytest

from ads import aiplan, conversation, film_direction, project as P, video_profiles as profiles
from test_film_direction import drive, BRIEF


def never(*args, **kwargs):
    pytest.fail("A prompt draft must not call any Studio tools or production service")


def project(tmp_path, planned=True):
    p = P.new("Road")
    if planned:
        aiplan.apply(p, aiplan.to_plan(p, drive(), BRIEF), BRIEF)
    P.save(tmp_path, p)
    p = P.load(tmp_path, "Road")
    return p, dict(name="Road", created=p["created"], rev=p["rev"])


def test_complete_catalog_and_skill_links():
    catalog = profiles.catalog()
    assert len(catalog) == 7
    assert {p.stem for p in (Path(__file__).parents[1] / "engines").glob("*.json")} <= set(catalog)
    for key, profile in catalog.items():
        assert all(film_direction._cue(name) for name in profile["skills"])
        for label in [key, profile["name"], *profile["aliases"]]:
            assert profiles.match(label) == profile, label
        assert profile["check"] and profile["example"]
    assert profiles.match("LTX-2.3") is None
    assert profiles.match("LTX-2.50") is None
    assert profiles.match("LTX-2.5 vs H3") is None
    assert profiles.match("LTX-2.5 FLF2V") == catalog["ltx-2.5"]
    assert profiles.match("S03 and H30") is None
    assert profiles.match("pi-H3") == catalog["pi_h3"]


def test_native_ltx_prompt_uses_film_order_and_never_acts(tmp_path):
    p, body = project(tmp_path)
    calls = []
    def draft(guide, payload, schema, **options):
        calls.append(json.loads(payload))
        assert list(schema["properties"]) == ["reply"]
        assert "chronological paragraph" in guide and "integrated_multimodal_description" not in guide
        assert "continuity-supervisor" in guide and "sound-director" in guide
        assert options["expected_model"] == "local"
        return {"reply": "The white coupe turns. The camera pushes in."}, {}
    result = conversation.suggest(tmp_path, dict(body, message="Write an LTX 2.5 prompt for S01–S04."),
                                  [], draft, "local", runner=never, production=never, choose=never)
    assert result["action"] == "answer" and not result["director"] and result["video_profile"] == "LTX-2.5"
    assert len(calls) == 1
    shots = calls[0]["shots"]
    assert [s["length_s"] for s in shots] == [6, 6, 4, 4]
    assert [s["join"] for s in shots] == ["cut", "cut", "motion", "cut"]
    assert shots[2]["planned_direction"]["previous_exit"] == "Rear still sliding past the apex"
    assert shots[2]["cuts"][0]["camera"] == "push in"
    assert P.load(tmp_path, "Road") == p
    assert [s["id"] for s in profiles.context(p, "S03 and S02")] == ["S02", "S03"]
    assert len(profiles.context(p, "shot 1 to shot 3")) == 3
    with pytest.raises(ValueError):
        profiles.context(p, "S05")
    with pytest.raises(ValueError):
        profiles.context(p, "S04–S01")


def test_profiles_are_advice_only_and_can_be_listed_offline(tmp_path):
    _, body = project(tmp_path, False)
    def ask(message):
        return conversation.suggest(tmp_path, dict(body, message=message), [], never, "local", production=never)
    assert "Wan 2.2 StoryMem" in ask("List video profiles")["video_profiles"]
    assert "chronological paragraph" in ask("Show LTX-2.5 profile")["reply"]
    assert "Which video" in ask("Write a Wan prompt")["reply"]
    assert "Which video" in ask("Write a prompt for LTX 2.3")["reply"]
    assert profiles.request("Rewrite this H3 prompt for LTX-2.5", [])[1]["name"] == "LTX-2.5"
    assert profiles.request("Adapt an H3 prompt to LTX-2.5 for S01", [])[1]["name"] == "LTX-2.5"
    assert profiles.request("Rewrite that prompt", [{"message": "Show pi-H3 profile"}])[1]["name"] == "pi-H3"
    assert profiles.request("Write a prompt for a still", [])[0] is None
    assert profiles.request("Show Blender status", [])[0] is None
    assert "native sequence" in film_direction.guidance("plan", "An LTX-2.5 film")
    assert "native sequence" not in film_direction.guidance("plan", "A film")
    assert "native sequence" not in film_direction.guidance("direct", "An LTX-2.5 film")


@pytest.mark.parametrize("data", [{"action": "produce_film", "reply": "Go"}, {"reply": " "},
                                   {"reply": 5}, None, {"reply": "x"*4001}])
def test_bad_prompt_reply_never_becomes_an_action(tmp_path, data):
    p, body = project(tmp_path, False)
    with pytest.raises(ValueError):
        conversation.suggest(tmp_path, dict(body, message="LTX-2.5 prompt for a moonrise"), [],
                             lambda *args, **kw: data, "local", production=never)
    assert P.load(tmp_path, "Road") == p


def test_reject_stale_prompt(tmp_path):
    p, body = project(tmp_path)
    def late(*args, **kw):
        p["title"] = "Dawn"
        P.save(tmp_path, p)
        return {"reply": "The car arrives."}
    with pytest.raises(P.Conflict):
        conversation.suggest(tmp_path, dict(body, message="Draft an H3 prompt for S02"), [], late, "local")
