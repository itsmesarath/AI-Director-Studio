"""AI Director Studio: the chosen AI plans the film and directs every shot, and Make all makes the Library's pictures
one by one. No request in this file leaves the computer: the provider and the picture engine are stand-ins."""
import asyncio
import json
import re
import time

import pytest

from ads import aiplan as AP
from ads import compile as CP
from ads import craft as CR
from ads import directall as DA
from ads import links as LK
from ads import makeall as MA
from ads import project as PR
from ads import prompter as PM
from ads import providers as PV
from ads import story as ST
from ads import styles as STY
from test_ads_cloud import KEY, Wire, _cloud
from test_ads_fixes import _png
from test_ads_m4 import Runner
from test_ads_prompter import _folder, _talking_film

cut = lambda seconds, size, action, subject="", camera="static", angle="eye level": {"seconds": seconds, "size": size, "angle": angle, "camera": camera, "subject": subject, "action": action}
shot = lambda title, people, cuts, **more: dict({"title": title, "people": people, "things": [], "picture": "", "cuts": cuts, "speaker": "", "lines": [], "delivery": "", "narration": [], "sound": "", "music": ""}, **more)
LONG_LINE = "Someone is still awake at this hour of the night, and I will find out who it is before the dawn comes."
ANSWER = {
    "title": "The Lamp", "look": "A hand-painted 2D animation with clean dark line and soft watercolour light.",
    "lights": [{"light": "night", "words": "Cold moonlight falls from the upper left through mist."}, {"light": "dusk", "words": "Low amber light from the right."}],
    "places": [{"name": "Forest", "light": "night", "description": "A dense rainforest of great trees. Thick branches cross overhead."},
               {"name": "cave mouth", "light": "dusk", "description": "A wide cave mouth in a cliff."}],
    "people": [{"name": "KESARI", "sheet": "One vanara, full body, neutral standing pose, facing the viewer.", "description": "A noble vanara chief with golden fur and a red sash.", "voice": "a deep, calm voice"},
               {"name": "Anjana", "sheet": "", "description": "A graceful vanara woman in a green sari.", "voice": ""}],
    "things": [{"name": "lamp", "description": "A small clay oil lamp."}],
    "pictures": [{"of": "Kesari", "label": "traversing the forest", "place": "Forest", "light": "night", "doing": "in the middle distance, leaping from branch to branch"}],
    "scenes": [
        {"title": "The forest", "place": "Forest", "light": "night", "shots": [
            shot("Kesari crosses", ["Kesari"], [cut(5, "EWS", "Kesari leaps through the canopy in the middle distance.", camera="slow push in", angle="high angle"),
                                               cut(4, "MS", "Kesari lands on a thick branch", "Kesari", "tracking with Kesari"),
                                               cut(5, "huge", "He looks toward a far light", "Nobody", "", ""), cut(3, "CU", "A fourth cut")],
                 picture="traversing the forest", narration=["Long ago, a chief crossed the forest."], sound="Rain on leaves, far thunder.", music="A low drone."),
            # a composed picture is made only for an opening two shots share (The Red Kite, C2)
            shot("", ["Kesari"], [cut(2, "MCU", "Kesari, on the left of the frame, lifts the lamp", "Kesari")], things=["lamp"], speaker="KESARI", lines=[LONG_LINE], delivery="quietly",
                 picture="traversing the forest")]},
        {"title": "", "place": "Cave mouth", "light": "dusk", "shots": [
            shot("Anjana waits", ["Anjana", "Vayu"], [cut(6, "WS", "Anjana stands at the cave mouth on the right", "Anjana", angle="low angle")], speaker="Narrator", lines=["She waited."], sound="Wind."),
            shot("empty", [], [])]}],
}


def asked(body):
    """The answer's shape as the request gives it: Claude's enforced format, or the schema written out in the system text
    (the film's plan is asked for that way: it is too large to enforce). None when the request asks for no shape."""
    fmt = (body.get("output_config") or {}).get("format")
    if fmt:
        return fmt["schema"]
    mark = "It must follow this JSON Schema:"
    text = " ".join(b.get("text", "") for b in body.get("system") or [] if isinstance(b, dict))
    at = text.rfind(mark)
    return json.loads(text[at + len(mark):]) if at >= 0 else None


def answer(body):
    """What the stand-in provider writes: the film's plan, a still's description, or a clip's cuts, by what was asked for."""
    schema = asked(body)
    if schema is None:
        return {"ok": True}
    user = body["messages"][0]["content"]
    if "scenes" in schema["properties"]:
        return ANSWER
    if "shots" not in schema["properties"]:
        return {"description": "Mira sits on the doorstep at the left of the frame. Soft light falls from the right through thin rain."}
    n = int(re.search(r"(?:The clip has|The shot has) (\d+) (?:camera )?cut", user).group(1))  # a clip prompt, or a shot's words (Direct every shot, since step 6)
    return {"shots": [{"n": i + 1, "description": f"A wide view of the place, cut {i + 1}. Thin mist hangs in the air, lit from behind."} for i in range(n)],
            "overall_soundscape": "Steady rain on packed earth.", "non_diegetic_music": "N/A"}


class Auto(Runner):
    """A picture engine that finishes each picture the second time it is asked, and counts pictures in the making at once."""
    def __init__(self, out, fail=()):
        super().__init__(out)
        self.fail, self.asked, self.at_once = set(fail), {}, 0

    async def start(self, name, job, images):
        self.at_once = max(self.at_once, 1 + sum(1 for pid, j in self.jobs.items() if not j.get("file") and pid not in self.fail))
        return await super().start(name, job, images)

    def status(self, pid):
        self.asked[pid] = self.asked.get(pid, 0) + 1
        if pid in self.fail:
            return "error", [], None
        if self.asked[pid] >= 2 and not self.jobs[pid].get("file"):
            self.finish(pid)
        return super().status(pid)


def _planned(tmp_path):
    root = str(tmp_path / "films")
    p = PR.new("lamp")
    AP.apply(p, AP.to_plan(p, ANSWER, "the script", by="Claude Opus 5.5"), "the script")
    PR.save(root, p)
    return root, PR.load(root, "lamp")


# ---------------------------------------------------------------- the plan
def test_the_director_skill_is_carried_in_the_pack_and_sent_whole():
    text = AP.skill_text()
    assert text.startswith("THE DIRECTOR'S SKILL") and "===== SKILL.md =====" in text and "===== references/camera.md =====" in text and "===== references/lighting.md =====" in text
    assert "\n---\nname:" not in text and "description: Use when" not in text  # the front matter is for the tool that loads a skill
    assert 12000 < PV.tokens_about(text) < 30000 and AP.skill_text("no/such/folder") == ""
    p = PR.new("lamp")
    PR.add_item(p, "CH_KESARI", "person", "Kesari", descriptions={"FULL": "a noble vanara chief"})
    p["text"]["style"] = "Hand-painted 2D animation"
    system, user, schema = AP.request(p, "EXT. FOREST - NIGHT\nKesari leaps.")
    # the skill, then the plan digest D1 as one part (step 7a), so the digest is cached with it and counted on the card
    assert system[0] == CR.plan_skill(text) and system[0].startswith(text) and system[0].endswith(CR.digest("plan")) and system[1] == AP.RULES and "at most 12 seconds" in AP.RULES and "shown with dignity" in AP.RULES and "WHERE each person is in the frame" in AP.RULES
    assert "THE SCRIPT:\nEXT. FOREST - NIGHT\nKesari leaps." in user and "- Kesari (person): a noble vanara chief" in user and "THE FILM'S LOOK IS ALREADY SET" in user and "9:16" in user
    strict = PV.strict_schema(schema)
    assert strict["additionalProperties"] is False and strict["properties"]["scenes"]["items"]["properties"]["shots"]["items"]["properties"]["cuts"]["items"]["additionalProperties"] is False
    assert schema["properties"]["scenes"]["items"]["properties"]["shots"]["items"]["properties"]["cuts"]["items"]["properties"]["size"]["enum"] == list(AP.SIZES)
    with pytest.raises(ValueError, match="paste a script first"):
        AP.request(p, "  ")


def test_the_ais_plan_is_held_to_the_planners_limits(tmp_path):
    p = PR.new("lamp")
    plan = AP.to_plan(p, ANSWER, "the script", by="Claude Opus 5.5")
    ids = {i["id"]: i for i in plan["items_new"]}
    assert list(ids) == ["PL_FOREST_NIGHT", "PL_CAVE_MOUTH_DUSK", "CH_KESARI", "CH_ANJANA", "OB_LAMP", "CH_KESARI_TRAVERSING_THE_FOREST", "CH_VAYU"]
    assert ids["PL_FOREST_NIGHT"]["description"].startswith("A dense rainforest") and ids["CH_KESARI"]["descriptions"] == {"FULL": "A noble vanara chief with golden fur and a red sash."}
    pic = ids["CH_KESARI_TRAVERSING_THE_FOREST"]
    assert pic["base"] == "CH_KESARI" and pic["label"] == "traversing the forest" and pic["differs"] == "in the middle distance, leaping from branch to branch"
    assert pic["refs_plan"] == {"refs": ["PL_FOREST_NIGHT", "CH_KESARI"], "actions": {"CH_KESARI": "in the middle distance, leaping from branch to branch"}, "change": ""}
    s1, s2 = plan["scenes"][0]["shots"]
    # a shot holds three cuts and twelve seconds; a size the Studio does not have becomes a medium shot; a subject who is not in the shot is dropped
    assert [c["size"] for c in s1["cuts"]] == ["EWS", "MS", "MS"] and s1["length_s"] == 12.0 and [(c["start"], c["end"]) for c in s1["cuts"]] == [(0.0, 5.0), (5.0, 9.0), (9.0, 12.0)]
    assert s1["cuts"][0]["framing"] == "EWS, high angle" and s1["cuts"][0]["camera"] == "slow push in" and s1["cuts"][2]["camera"] == "static" and s1["cuts"][2]["subject"] == ""
    # the shot keeps Kesari's own picture, and notes the composed picture it opens like (The Red Kite, C2: it no longer takes his place)
    assert s1["uses"] == [{"item": "PL_FOREST_NIGHT", "role": "place", "job": ""}, {"item": "CH_KESARI", "role": "person", "job": ""}] and s1["from_picture"] == "CH_KESARI_TRAVERSING_THE_FOREST"
    assert s1["narration"] == ["Long ago, a chief crossed the forest."] and s1["sound"] == "Rain on leaves, far thunder." and s1["music"] == "A low drone." and s1["title"] == "Kesari crosses"
    # a shot is long enough to hear its words; the speaker's name is as the Library has it
    assert s2["lines"] == [{"speaker": "Kesari", "text": LONG_LINE, "delivery": "quietly"}] and 9.0 <= s2["length_s"] <= 12.0 and s2["cuts"][0]["end"] == s2["length_s"]
    assert [u["item"] for u in s2["uses"]] == ["PL_FOREST_NIGHT", "CH_KESARI", "OB_LAMP"] and s2["title"].startswith("Kesari, on the left of the frame")
    s3 = plan["scenes"][1]["shots"]
    assert len(s3) == 1 and s3[0]["id"] == "S03" and s3[0]["narration"] == ["She waited."] and s3[0]["lines"] == [] and [u["item"] for u in s3[0]["uses"]] == ["PL_CAVE_MOUTH_DUSK", "CH_ANJANA", "CH_VAYU"]
    assert plan["scenes"][1]["title"] == "Cave Mouth" and plan["scenes"][1]["place"] == "CAVE_MOUTH" and plan["scenes"][1]["light"] == "DUSK"
    notes = " | ".join(plan["notes"])
    for said in ("S01 came with 4 cuts: the first 3 are kept", "S01 was 14 s: it is shortened to 12 s", "S03 shows Vayu, who is not among the plan's people", "S04 came with no cut that says what happens"):
        assert said in notes
    assert plan["totals"] == {"scenes": 2, "shots": 3, "cuts": 5, "seconds": 12.0 + s2["length_s"] + 6.0, "lines": 1} and plan["by"] == "Claude Opus 5.5" and plan["blocked"] == ""
    assert plan["voices"] == {"Kesari": "a deep, calm voice"} and plan["place_words"]["FOREST"].startswith("A dense rainforest") and plan["light_words"]["NIGHT"].startswith("Cold moonlight")
    for bad in ({}, {"scenes": []}, {"scenes": [{"title": "x", "place": "Forest", "light": "night", "shots": []}]}, "words"):
        with pytest.raises(ValueError, match="Nothing was changed"):
            AP.to_plan(p, bad, "x")


def test_saving_the_plan_fills_the_library_and_keeps_what_is_yours(tmp_path):
    root, p = _planned(tmp_path)
    lib = p["library"]
    assert PR.full_text(p, "CH_KESARI") == "A noble vanara chief with golden fur and a red sash." and lib["PL_FOREST_NIGHT"]["place"] == "FOREST" and lib["OB_LAMP"]["name"] == "Lamp"
    f = lib["CH_KESARI_TRAVERSING_THE_FOREST"]
    assert f["base"] == "CH_KESARI" and LK._name(p, f["id"]) == "Kesari (traversing the forest)" and f["refs_plan"]["refs"] == ["PL_FOREST_NIGHT", "CH_KESARI"]
    assert PR.full_text(p, f["id"]) == "A noble vanara chief with golden fur and a red sash. In this version: in the middle distance, leaping from branch to branch."
    assert p["text"]["style"] == ANSWER["look"] and p["text"]["places"]["FOREST"].startswith("A dense rainforest") and p["text"]["lights"]["NIGHT"].startswith("Cold moonlight")
    assert PR.film_order(p) == ["S01", "S02", "S03"] and p["shots"]["S01"]["uses"][1]["item"] == "CH_KESARI" and p["shots"]["S01"]["from_picture"] == f["id"] and p["script"] == "the script" and p["title"] == "The Lamp"
    assert lib["VO_KESARI"]["description"] == "a deep, calm voice" and lib["VO_KESARI"]["kind"] == "voice"  # the voice the plan describes, on the speaker's card
    assert "Kesari" in CP.clip_prompt(p, "S02")["text"] and LONG_LINE in CP.clip_prompt(p, "S02")["text"] and ANSWER["look"] in CP.clip_prompt(p, "S01")["text"]
    # planning again over the same Library adds nothing twice, keeps a look that is there, and gives words only to an item that had none
    p["text"]["style"] = "My own look"
    lib["CH_ANJANA"]["descriptions"] = {}
    again = AP.to_plan(p, ANSWER, "the script")
    assert [i["id"] for i in again["items_new"]] == [] and again["describe"] == {"CH_ANJANA": "A graceful vanara woman in a green sari."}
    AP.apply(p, again, "the script")
    assert p["text"]["style"] == "My own look" and PR.full_text(p, "CH_ANJANA") == "A graceful vanara woman in a green sari." and len([i for i in lib if i.startswith("CH_KESARI")]) == 2
    # the rule planner saves through the same door, and a film with stills or clips is not re-planned
    q = PR.new("rules")
    ST.apply(q, "EXT. FOREST - NIGHT\n\nKesari walks through the rain.")
    assert list(q["shots"]) == ["S01"] and "PL_FOREST_NIGHT" in q["library"] and "description" in q["library"]["PL_FOREST_NIGHT"]
    PR.add_still(root, p, "S01", _png(tmp_path / "still.png", (9, 9, 9)), inputs={})
    with pytest.raises(ValueError, match="already has a still, a layout or a clip"):
        AP.apply(p, AP.to_plan(p, ANSWER, "x"), "x")


def test_the_plan_is_one_paid_request_with_the_skill_in_front(tmp_path):
    wire = Wire(answer)
    c = _cloud(tmp_path, wire)
    c.connect("claude", KEY)
    c.choose("cloud", "claude", "claude-opus-5-5")
    plan = AP.propose(c.chat_fn("plan the film", AP.PLAN_TOKENS), PR.new("lamp"), "EXT. FOREST - NIGHT\nKesari leaps.", by="Claude Opus 5.5")
    posts = [x for x in wire.calls if x["method"] == "POST"]
    assert len(posts) == 1 and plan["totals"]["shots"] == 3 and c.last["what"] == "plan the film" and c.spend()["calls"] == 1
    b = posts[0]["body"]
    # room for the plan and the thinking before it: the first real plan was cut off at 32,000
    assert b["max_tokens"] == 100000 and len(b["system"]) == 2 and b["system"][0]["text"] == CR.plan_skill(AP.skill_text()) and b["system"][1]["text"].startswith(AP.RULES)
    # the plan's shape is asked for in words, never as an enforced format: Claude refused it as one on 2026-11-19
    # ("The compiled grammar is too large") before anything was charged. The mark itself is not sent.
    assert all(x["cache_control"] == {"type": "ephemeral"} for x in b["system"]) and "format" not in b["output_config"] and b["output_config"]["effort"] == "high"
    assert "scenes" in asked(b)["properties"] and "x_in_words" not in b["system"][1]["text"] and AP.SCHEMA[PV.IN_WORDS] is True
    small = {"type": "object", "properties": {"description": {"type": "string"}}, "required": ["description"]}  # a small shape is still enforced
    wire2 = Wire(lambda body: {"description": "x"})
    PV.chat("claude", KEY, "claude-opus-5-5", "RULES", "u", small, info={"structured": True, "effort": True}, http=wire2)
    assert wire2.calls[-1]["body"]["output_config"]["format"]["schema"]["additionalProperties"] is False
    # an answer that is cut off was still charged: it is in the spend log, and the message says what it cost and why
    wire.reply = (200, {"model": "claude-opus-5-5", "stop_reason": "max_tokens", "content": [{"type": "text", "text": "{"}], "usage": {"input_tokens": 20000, "output_tokens": 32000}})
    with pytest.raises(PV.ProviderError) as e:
        AP.propose(c.chat_fn("plan the film", AP.PLAN_TOKENS), PR.new("lamp"), "EXT. FOREST - NIGHT\nKesari leaps.")
    assert str(e.value) == ("The answer was cut off before it was finished. Nothing was changed. It reached the limit of 100,000 tokens, and the model's thinking counts towards that. "
                            "This request was still charged (20,000 tokens in, 32,000 out: about $0.72).")
    rows = [r for r in (json.loads(x) for x in open(c.spend_path, encoding="utf-8")) if not r.get("sent")]  # the result lines (each request has a "sent" line before it)
    assert len(rows) == 2 and rows[1]["failed"].startswith("The answer was cut off") and rows[1]["cost"] == 0.72 and rows[1]["model"] == "claude-opus-5-5" and c.spend()["calls"] == 2
    wire.reply = None
    # a long answer is asked for as a stream when the request really goes out; the stream's events become one finished message
    sent = {}

    def stream(url, headers, body, timeout):
        sent.update(url=url, body=body)
        return 200, PV.read_sse([b'event: message_start', b'data: {"type":"message_start","message":{"model":"claude-opus-5-5","usage":{"input_tokens":50,"cache_read_input_tokens":900}}}',
                                 b'data: {"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"hm"}}', b'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"{\\"ok\\":"}}',
                                 b'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":" true}"}}', b'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":70}}', b'data: [DONE]'])
    out = PV.chat("claude", KEY, "claude-opus-5-5", ("SKILL", "RULES"), "u", None, max_tokens=32000, info={"structured": True, "effort": True}, http=wire, stream=stream)
    assert out == {"answer": {"ok": True}, "model": "claude-opus-5-5", "usage": {"in": 950, "out": 70, "cache_read": 900, "cache_write": 0}} and sent["url"].endswith("/v1/messages")
    n = len(wire.calls)
    PV.chat("claude", KEY, "claude-opus-5-5", "s", "u", None, max_tokens=16000, http=wire, stream=stream)
    assert len(wire.calls) == n + 1  # a short answer is one plain request
    with pytest.raises(PV.ProviderError, match="stopped before it was finished"):
        PV.read_sse([b'data: {"type":"message_start","message":{}}', b'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"{"}}'])
    with pytest.raises(PV.ProviderError, match="Claude stopped part of the way through. Claude said: Overloaded"):
        PV.read_sse([b'data: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}'])
    # OpenAI and Gemini get the two parts as one text
    PV.chat("openai", KEY, "gpt-9", ("SKILL", "RULES"), "u", None, http=wire)
    assert wire.calls[-1]["body"]["instructions"].startswith("SKILL\n\nRULES")


# ---------------------------------------------------------------- directing every shot
def test_every_shot_is_directed_and_left_as_drafts(tmp_path):
    """Since plan section 25, step 6 (decision 2): one request a shot, kept as a draft of the shot's words; nothing is
    accepted. tests/test_ads_phase2_drafts.py holds the rest."""
    root, p = _talking_film(tmp_path)
    styles = STY.load(None, _folder(tmp_path))
    lib = lambda: styles
    runner, wire = Runner(str(tmp_path / "out")), Wire(answer)
    c = _cloud(tmp_path, wire)
    with pytest.raises(PV.ProviderError, match="No cloud AI is chosen"):
        DA.card(root, "boat", runner, c, AP.skill_text())
    c.connect("claude", KEY)
    c.choose("cloud", "claude", "claude-opus-5-5")
    work, empty = DA.todo(root, "boat", runner)
    assert [w["shot"] for w in work] == ["S01", "S02", "S03"] and empty == []  # one a shot: the still reads the same fields
    card = DA.card(root, "boat", runner, c, AP.skill_text())
    assert card["shots"] == 3 and card["model"] == "Claude Opus 5.5" and card["skill"] is True
    book = PV.tokens_about(CR.direct_skill(AP.skill_text()))
    assert card["tokens_in"] > 3 * book and card["tokens_out"] == 3 * 2500 and 0.1 < card["cost"] < 0.6  # the skill is read from the cache after the first request
    job = DA.DirectAll()
    st = job.start(root, "boat", runner, c, lib, AP.skill_text(), wait=True)
    assert st["status"] == "done" and st["done"] == 3 and st["total"] == 3 and st["skipped"] == [] and st["cost"] > 0 and c.spend()["calls"] == 3
    posts = [x["body"] for x in wire.calls if x["method"] == "POST"]
    assert len(posts) == 3 and all(b["system"][0]["text"] == CR.direct_skill(AP.skill_text()) and len(b["system"]) == 2 for b in posts)
    p = PR.load(root, "boat")
    assert all(PM.accepted(p, k, s) is None for s in ("S01", "S02", "S03") for k in ("clip", "still"))
    d = p["word_drafts"]["S01"][0]
    assert d["state"] == "waiting" and "Thin mist hangs in the air, lit from behind." in d["words"]["cuts"][0]["action"]
    # what is directed is left alone the next time; nothing is asked twice
    assert DA.todo(root, "boat", runner) == ([], []) and DA.card(root, "boat", runner, c, AP.skill_text())["shots"] == 0
    with pytest.raises(ValueError, match="already has its words"):
        job.start(root, "boat", runner, c, lib, AP.skill_text(), wait=True)
    assert len(DA.todo(root, "boat", runner, redo=True)[0]) == 3 and len([x for x in wire.calls if x["method"] == "POST"]) == 3


def test_a_bad_answer_is_kept_and_a_provider_error_stops_the_line(tmp_path):
    root, p = _talking_film(tmp_path)
    styles = STY.load(None, _folder(tmp_path))
    lib = lambda: styles
    runner = Runner(str(tmp_path / "out"))
    n = {"shot": 0}

    def sometimes(body):
        out = answer(body)
        if "shots" in out:
            n["shot"] += 1
            if n["shot"] == 1:
                return {"shots": [], "overall_soundscape": ""}  # the first shot's answer does not hold the form
        return out
    wire = Wire(sometimes)
    c = _cloud(tmp_path, wire)
    c.connect("claude", KEY)
    c.choose("cloud", "claude", "claude-opus-5-5")
    job = DA.DirectAll()
    st = job.start(root, "boat", runner, c, lib, AP.skill_text(), wait=True)
    assert st["status"] == "done" and st["done"] == 2 and [s["shot"] for s in st["skipped"]] == ["S01"] and len([x for x in wire.calls if x["method"] == "POST"]) == 3
    q = PR.load(root, "boat")
    assert PM.accepted(q, "clip", "S01") is None and q["word_drafts"]["S01"][0]["state"] == "unusable"  # paid for: kept, with the reason
    assert DA.todo(root, "boat", runner)[0] == [{"shot": "S01", "built": CP.clip_prompt(p, "S01")["text"]}]
    # the provider says no: the line stops there, and nothing is tried again
    wire.reply = (429, {"error": {"message": "credit balance is too low"}})
    st = job.start(root, "boat", runner, c, lib, AP.skill_text(), redo=True, wait=True)
    assert st["status"] == "failed" and st["done"] == 0 and "no credit left" in st["error"] and st["error"].startswith("S01:") and len([x for x in wire.calls if x["method"] == "POST"]) == 4
    # a planned film: every shot can be directed at once (no still waits for its Library pictures any more)
    root2, p2 = _planned(tmp_path)
    work, empty = DA.todo(root2, "lamp", runner)
    assert empty == [] and [w["shot"] for w in work] == ["S01", "S02", "S03"]
    assert job.stop("nothing") is None and job.status("nothing") is None


# ---------------------------------------------------------------- Make all
def test_make_all_makes_the_missing_pictures_one_at_a_time(tmp_path):
    root, p = _planned(tmp_path)
    PR.set_sheets(p, False)  # three-view sheets on Make all's line: test_ads_sheets3
    PR.save(root, p)
    runner = Auto(str(tmp_path / "out"))
    rows = {r["id"]: r for r in MA.listing(root, "lamp", runner)}
    assert list(rows) == ["PL_FOREST_NIGHT", "CH_KESARI", "CH_KESARI_TRAVERSING_THE_FOREST", "OB_LAMP", "PL_CAVE_MOUTH_DUSK", "CH_ANJANA", "CH_VAYU"]  # film order, a base before its folder; no voice cards
    assert [i for i, r in rows.items() if r["ready"]] == ["PL_FOREST_NIGHT", "CH_KESARI", "OB_LAMP", "PL_CAVE_MOUTH_DUSK", "CH_ANJANA"] and rows["CH_KESARI"]["recipe"] == "design" and rows["CH_KESARI"]["label"] == "Design"
    assert rows["CH_KESARI_TRAVERSING_THE_FOREST"]["why"] == "Waits for an approved picture of Forest, night and of Kesari." and rows["CH_VAYU"]["why"] == "Vayu needs a description first."
    assert runner.started == 0  # the list only reads
    # a place whose words are the film's (Story, Look and places) and not the item's own can be designed all the same
    PR.add_item(p, "PL_SHORE_DUSK", "place", "Shore, dusk", place="SHORE", light="DUSK")
    p["text"]["places"]["SHORE"] = "A wild rocky seashore of dark wet basalt"
    PR.save(root, p)
    shore = next(r for r in MA.listing(root, "lamp", runner) if r["id"] == "PL_SHORE_DUSK")
    assert shore["ready"] is True and shore["recipe"] == "design"
    del p["library"]["PL_SHORE_DUSK"]
    PR.save(root, p)

    async def go(line, body):
        st = await line.start(root, "lamp", runner, body)
        await line.lines["lamp"]["task"]
        return st, line.status("lamp")
    line = MA.MakeAll(every=0.01)
    with pytest.raises(PermissionError, match="must carry GENERATE"):
        asyncio.run(go(line, {"confirm": "yes"}))
    with pytest.raises(ValueError, match="needs the list of pictures"):
        asyncio.run(go(line, {"confirm": "GENERATE"}))  # the press confirms the pictures the dialog listed: a request that names none starts none
    assert runner.started == 0
    first, st = asyncio.run(go(line, {"confirm": "GENERATE", "ids": list(rows)}))  # the whole list is sent; only what is ready is made
    assert first["status"] == "running" and [i["state"] for i in first["items"]] == ["waiting"] * 5
    assert st["status"] == "done" and [i["state"] for i in st["items"]] == ["made"] * 5 and runner.started == 5 and runner.at_once == 1  # never two at once
    p = PR.load(root, "lamp")
    v = p["library"]["CH_KESARI"]["versions"][0]
    assert v["status"] == "draft" and p["library"]["CH_KESARI"]["approved"] is None and v["provenance"]["recipe"] == "design" and LK.item_state(p, "CH_KESARI")["state"] == "draft"  # approving stays yours
    assert "A noble vanara chief with golden fur and a red sash" in runner.jobs["p2"]["job"]["prompt"] and isinstance(runner.jobs["p2"]["job"]["seed"], int)  # Make all no longer sends seed 1: each picture gets a new seed (The Red Kite, C1)
    assert [r["id"] for r in MA.listing(root, "lamp", runner)] == ["CH_KESARI_TRAVERSING_THE_FOREST", "CH_VAYU"]  # what has a picture is not made again
    with pytest.raises(ValueError, match="No picture can be made right now"):
        asyncio.run(go(line, {"confirm": "GENERATE", "ids": list(rows)}))
    # once the location and the character are approved, the composed picture is made from them, with what the character is doing
    PR.approve(p, "PL_FOREST_NIGHT", 1)
    PR.approve(p, "CH_KESARI", 1)
    PR.save(root, p)
    _, st = asyncio.run(go(line, {"confirm": "GENERATE", "ids": ["CH_KESARI_TRAVERSING_THE_FOREST"]}))
    job = runner.jobs["p6"]["job"]
    assert st["status"] == "done" and job["recipe"] == "refs" and [i["item"] for i in job["inputs"]] == ["PL_FOREST_NIGHT", "CH_KESARI"] and len(runner.jobs["p6"]["images"]) == 2
    assert "The frame is this: Kesari is in the middle distance, leaping from branch to branch." in job["prompt"]
    made = PR.load(root, "lamp")["library"]["CH_KESARI_TRAVERSING_THE_FOREST"]["versions"][0]
    assert made["provenance"]["actions"] == {"CH_KESARI": "in the middle distance, leaping from branch to branch"} and made["status"] == "draft"


def test_a_failed_picture_stops_the_line_and_stop_ends_it(tmp_path):
    root, p = _planned(tmp_path)
    PR.set_sheets(p, False)  # three-view sheets on Make all's line: test_ads_sheets3
    PR.save(root, p)
    runner = Auto(str(tmp_path / "out"), fail=("p2",))

    listed = [r["id"] for r in MA.listing(root, "lamp", runner)]  # a start names the pictures it was pressed for

    async def go(line, stop_first=False):
        await line.start(root, "lamp", runner, {"confirm": "GENERATE", "ids": listed})
        if stop_first:
            assert line.stop("lamp")["stopping"] is True
        with pytest.raises(ValueError, match="already running"):
            await line.start(root, "lamp", runner, {"confirm": "GENERATE", "ids": listed})
        await line.lines["lamp"]["task"]
        return line.status("lamp")
    line = MA.MakeAll(every=0.01)
    st = asyncio.run(go(line))
    assert st["status"] == "failed" and [i["state"] for i in st["items"]] == ["made", "failed", "waiting", "waiting", "waiting"] and runner.started == 2  # nothing after it was started, nothing retried
    assert st["error"].startswith("Kesari: The engine reported an error. Nothing was retried.") and "the pictures after it were not started" in st["error"]
    assert line.stop("lamp")["status"] == "failed" and line.status("other") is None
    stopped = asyncio.run(go(MA.MakeAll(every=0.01), stop_first=True))
    assert stopped["status"] == "stopped" and runner.started == 2 and all(i["state"] == "waiting" for i in stopped["items"])


# ---------------------------------------------------------------- through the routes
def test_the_routes_plan_save_direct_and_make_all(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    root = str(tmp_path / "films")
    PR.save(root, PR.new("lamp"))
    wire, runner = Wire(answer), Auto(str(tmp_path / "out"))
    cloud = _cloud(tmp_path, wire)

    async def go():
        routes = web.RouteTableDef()
        # make_all_every: how often the line looks at a run. The test does not wait on the wall clock for it.
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "cloud": cloud, "runner": runner, "styles_root": _folder(tmp_path), "make_all_every": 0.01})
        app = web.Application()
        app.add_routes(routes)

        async def until(read, what):
            """Ask until the job or the line is no longer running; fail with the last answer after 30 s."""
            end = time.monotonic() + 30
            while True:
                st = await read()
                if st["status"] != "running":
                    return st
                assert time.monotonic() < end, f"{what} was still running after 30 s: {st}"
                await asyncio.sleep(0.02)

        async with TestClient(TestServer(app)) as cl:
            post = lambda path, body: cl.post("/ads/api/" + path, json=dict(body, name="lamp"))
            no = await post("story/ai_card", {"text": "EXT. FOREST - NIGHT\nKesari leaps."})
            assert no.status == 400 and "No cloud AI is chosen. Open Settings" in (await no.json())["error"]
            await cl.post("/ads/api/settings/connect", json={"provider": "claude", "key": KEY})
            await cl.post("/ads/api/settings/ai", json={"use": "cloud", "provider": "claude", "model": "claude-opus-5-5"})
            shown = await (await post("story/ai_card", {"text": "EXT. FOREST - NIGHT\nKesari leaps."})).json()
            card = shown["card"]
            assert card["model"] == "claude-opus-5-5" and card["tokens_in"] > 12000 and card["cost"] > 0 and not [x for x in wire.calls if x["method"] == "POST"]  # the card sends nothing
            r = await (await post("story/propose_ai", {"text": "EXT. FOREST - NIGHT\nKesari leaps.", "card": shown["token"]})).json()  # the press brings its cost card back
            assert r["plan"]["totals"]["shots"] == 3 and r["plan"]["by"] == "Claude Opus 5.5" and r["ai"]["what"] == "plan the film" and PR.load(root, "lamp")["shots"] == {}  # proposing saves nothing
            for path in ("story/apply", "direct/card", "direct/start"):
                assert (await post(path, {})).status == 409
            stale = await post("story/apply_ai", {"token": "nope"})
            assert stale.status == 400 and "no longer held" in (await stale.json())["error"]
            done = await (await post("story/apply_ai", {"token": r["token"]})).json()
            assert done["totals"]["shots"] == 3 and list(PR.load(root, "lamp")["shots"]) == ["S01", "S02", "S03"]
            assert (await post("story/apply_ai", {"token": r["token"]})).status == 400  # a plan is used once
            view = await (await cl.get("/ads/api/project?name=lamp")).json()
            assert view["cloud"]["name"] == "Claude Opus 5.5" and view["making"] is None and view["directing"] is None
            dc = await (await post("direct/card", {})).json()
            assert dc["card"]["shots"] == 3 and dc["card"]["no_words"] == [] and dc["job"] is None
            started = await (await post("direct/start", {"card": dc["token"]})).json()
            assert started["job"]["total"] == 3

            async def job_now():
                return (await (await cl.get("/ads/api/direct/status?name=lamp")).json())["job"]
            job = await until(job_now, "Direct every shot")
            assert job["status"] == "done" and job["done"] == 3 and PR.load(root, "lamp")["word_drafts"]["S02"][0]["state"] == "waiting"  # a draft, not accepted (step 6)
            on = await (await cl.get("/ads/api/library/make_all?name=lamp")).json()  # three views for Kesari, the lamp and Anjana, each after its design
            assert sum(1 for x in on["list"] if x["ready"]) == 8 and [x["id"] for x in on["list"]][2] == "sheet:CH_KESARI"
            assert on["note"] == MA.SIX_PANEL_NOTE  # a three-view sheet is listed: the list says the six-panel sheet is not on the line
            assert (await (await post("project/sheets", {"on": False})).json())["sheets"] is False and PR.load(root, "lamp")["settings"]["sheets"] is False
            ma = await (await cl.get("/ads/api/library/make_all?name=lamp")).json()
            assert ma["confirm"] == "GENERATE" and ma["line"] is None and sum(1 for x in ma["list"] if x["ready"]) == 5 and "body" not in ma["list"][0]
            assert ma["note"] == ""  # no sheet on the list, no note about one
            assert (await post("library/make_all", {"confirm": ""})).status == 403 and runner.started == 0
            line = (await (await post("library/make_all", {"confirm": "GENERATE", "ids": ["CH_KESARI", "OB_LAMP"]})).json())["line"]
            assert [i["id"] for i in line["items"]] == ["CH_KESARI", "OB_LAMP"]
            stopping = (await (await post("library/make_all_stop", {})).json())["line"]
            assert stopping["stopping"] is True

            async def line_now():
                return (await (await cl.get("/ads/api/library/make_all?name=lamp")).json())["line"]
            st = await until(line_now, "Make all")
            assert st["status"] == "stopped" and runner.started <= 1  # Stop ends the line after the picture being made
            assert KEY not in json.dumps([view, dc, ma, r["ai"]])
    asyncio.run(go())
