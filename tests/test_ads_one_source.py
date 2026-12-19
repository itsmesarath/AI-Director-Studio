"""One answer to "which words will H3 read" (Phase 1 of the Prompter and Edit the shot plan, approved by the filmmaker 2026-11-26).

The Prompter (a drawer beside the Make buttons) and Edit the shot both make a shot's words. Before this, the run cards,
Edit the shot's "What H3 will read" and the Prompter's "The prompt now" each worked out on their own which words were in
force, a Save the shot could drop an accepted prompt without a word, and a card could send words typed for an older
version of the shot. Here: one server function (shotruns.in_force) says which words are in force for a shot's clip or
still, with their source and a plain reason, and every place reads it; Save the shot asks before it drops words; a typed
start is held against the build its card was drawn from; Accept refuses an answer made for an older build.

On copies of fixtures and films made in the test's own folder. No AI (stand-ins only), no ComfyUI, no GPU, nothing queued
except by a test's own stand-in runner after the confirm word; the old app's projects and hanuman_ep01.json are not read."""
import asyncio
import copy
import hashlib
import os

import pytest

from ads import compile as CP
from ads import cut as CUT
from ads import directall as DA
from ads import links as LK
from ads import project as PR
from ads import prompter as PM
from ads import runlog as RL
from ads import runs as RUNS
from ads import shotcheck as SC
from ads import shotruns as SR
from test_ads_m4 import Runner, _film


def _h(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]




# ---------------------------------------------------------------- helpers: the Lamp, with S02's still approved
def _lamp(tmp_path, still=True):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    if still:
        import base64
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (72, 128), (5, 6, 7)).save(buf, "PNG")
        SR.upload_still(root, "lamp", "S02", "frame.png", base64.b64encode(buf.getvalue()).decode())
        RUNS.change(root, "lamp", lambda q: PR.approve_still(q, "S02", 1))
    return root, r


def _mine(built):
    """Wording of the Prompter's kind: the built prompt with one more sentence in its description."""
    return built.replace("integrated_multimodal_description: ", "integrated_multimodal_description: Rain hangs in the air like smoke. ", 1)


def _accept_clip(root, sid="S02", **meta):
    def go(p):
        built = PM.built_text(p, sid)
        return PM.accept(p, "clip", sid, _mine(built), built=built, meta=dict({"source": "refined", "style": "ink_wash"}, **meta))
    return RUNS.change(root, "lamp", go)


def _still_built(root, r, sid="S02"):
    return SR.still_dry_run(root, "lamp", r, sid)["plan"]["prompt"]


def _bytes(root):
    with open(os.path.join(PR.folder(root, "lamp"), "project.json"), "rb") as f:
        return f.read()


def _typed_before(root, name, kind, sid, text, built, **more):
    """Wording typed on a shot's run card before step 5b made the card read only: the run as the run log kept it."""
    return RL.start(root, name, kind="clip" if kind == "clip" else "image", target={"kind": kind, "id": sid}, engine="h3", prompt=text,
                    prompt_edited=True, prompt_source="edited", prompt_built_sha=PM._sha(built), **more)


# ---------------------------------------------------------------- P1 (F3): Accept refuses an answer made against an older build
def test_accept_refuses_wording_from_an_older_build(tmp_path):
    root, r = _lamp(tmp_path)
    p = PR.load(root, "lamp")
    old = PM.built_text(p, "S02")
    RUNS.change(root, "lamp", lambda q: PR.edit_shot(q, "S02", {"sound": "A crow calls once from the trees."}))
    before = _bytes(root)
    for meta, built in (({"built_sha": PM._sha(old)}, None), ({}, old)):  # a refine's built_sha, or the page's built prompt in the same form
        with pytest.raises(ValueError, match="earlier version of this shot") as e:
            RUNS.change(root, "lamp", lambda q: PM.accept(q, "clip", "S02", _mine(old), built=built, meta=dict({"source": "refined"}, **meta)))
        assert "Refine again" in str(e.value) and "Nothing was kept" in str(e.value)
    assert _bytes(root) == before  # nothing written
    assert PM.accepted(PR.load(root, "lamp"), "clip", "S02") is None


def test_accept_reports_the_real_state_and_direct_every_shot_keeps_a_draft(tmp_path):
    root, r = _lamp(tmp_path)
    out = _accept_clip(root)
    assert out["accepted"]["stale"] is False and PM.accepted(PR.load(root, "lamp"), "clip", "S02")["stale"] is False
    # Direct every shot's own path: an answer for the build as it stands is kept as a draft, never accepted (step 6)
    p = PR.load(root, "lamp")
    built = CP.clip_prompt(p, "S03", carry=CUT.carry_plan(p, "S03"))["text"]
    assert DA.DirectAll._keep(root, "lamp", "S03", DA.DirectAll._draft({"model": "Claude Sonnet"}, {"shot": "S03", "built": built}, "skill", 0.03,
                                r={"words": {"cuts": [{"action": "A crow lands.", "look": "", "camera": "static"}], "sound": "", "music": ""}, "before": {}, "warnings": []})) is True
    q = PR.load(root, "lamp")
    assert PM.accepted(q, "clip", "S03") is None and q["word_drafts"]["S03"][0]["state"] == "waiting"


# ---------------------------------------------------------------- P3 (D3, F11, F16): one function says which words are in force
def test_in_force_says_the_source_and_a_plain_reason(tmp_path):
    root, r = _lamp(tmp_path)
    p = PR.load(root, "lamp")
    built = CP.clip_prompt(p, "S02")["text"]
    f = SR.in_force(root, "lamp", p, "clip", "S02", built)
    assert f["source"] == "built" and f["text"] == built and f["sha"] == PM._sha(built) and f["why"] == ""
    _accept_clip(root, by="Claude Sonnet")
    p = PR.load(root, "lamp")
    f = SR.in_force(root, "lamp", p, "clip", "S02", built)
    assert f["source"] == "prompter" and f["text"] == _mine(built) and f["accepted"]["label"].startswith("Refined in Ink wash on ")
    # wording typed on a later run, for this build: it is the newest choice, so it is in force; the accepted prompt is said as not used
    RL.start(root, "lamp", kind="clip", target={"kind": "clip", "id": "S02"}, engine="h3", prompt="My own words.", prompt_edited=True,
             prompt_source="edited", prompt_built_sha=PM._sha(built))
    f = SR.in_force(root, "lamp", p, "clip", "S02", built)
    assert f["source"] == "typed" and f["text"] == "My own words." and f["typed"]["current"] is True
    assert "came before your wording" in f["why"] and f["base"]["source"] == "prompter"
    # the shot changes: both are for an earlier version, and the built prompt is in force, with the reason
    p2 = copy.deepcopy(p)
    PR.edit_shot(p2, "S02", {"sound": "A crow calls once from the trees."})
    b2 = CP.clip_prompt(p2, "S02")["text"]
    f = SR.in_force(root, "lamp", p2, "clip", "S02", b2)
    assert f["source"] == "built" and f["text"] == b2 and f["accepted"]["stale"] is True and f["typed"]["current"] is False
    assert "written for an earlier version of this shot" in f["why"] and "Your wording from the last run" in f["why"]


def test_a_typed_run_with_no_recorded_build_counts_as_out_of_date(tmp_path):
    root, r = _lamp(tmp_path)
    p = PR.load(root, "lamp")
    built = CP.clip_prompt(p, "S02")["text"]
    for kind in ("clip", "still"):
        RL.start(root, "lamp", kind="clip" if kind == "clip" else "image", target={"kind": kind, "id": "S02"}, engine="h3", prompt="Older words.", prompt_edited=True)
    assert SR.last_edit_stale(root, "lamp", "S02", built) is True
    assert SR.in_force(root, "lamp", p, "clip", "S02", built)["source"] == "built"
    card = SR.still_dry_run(root, "lamp", r, "S02")
    assert card["last_edit_stale"] is True and card["in_force"]["source"] != "typed"


def test_the_card_the_preview_and_the_prompter_give_one_answer(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    root, r = _lamp(tmp_path)
    _accept_clip(root)

    async def go():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "runner": r})
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            card = await (await cl.get("/ads/api/shot/clip_plan", params={"name": "lamp", "id": "S02"})).json()
            pv = await (await cl.post("/ads/api/shot/clip_preview", json={"name": "lamp", "id": "S02", "fields": {}})).json()
            info = await (await cl.post("/ads/api/prompter/open", json={"name": "lamp", "kind": "clip", "id": "S02", "built": card["prompt"]["text"]})).json()
            still = await (await cl.get("/ads/api/shot/still_plan", params={"name": "lamp", "id": "S02"})).json()
            sinfo = await (await cl.post("/ads/api/prompter/open", json={"name": "lamp", "kind": "still", "id": "S02", "built": still["plan"]["prompt"]})).json()
            return card, pv, info, still, sinfo

    card, pv, info, still, sinfo = asyncio.run(go())
    keys = ("source", "text", "why", "sha")
    assert {k: card["in_force"][k] for k in keys} == {k: pv["in_force"][k] for k in keys} == {k: info["in_force"][k] for k in keys}
    assert card["in_force"]["source"] == "prompter" and pv["text"] == card["in_force"]["text"]
    assert {k: still["in_force"][k] for k in keys} == {k: sinfo["in_force"][k] for k in keys} == {k: pv["still"]["in_force"][k] for k in keys}


# ---------------------------------------------------------------- P2 (F9, F17): What H3 will read has the clip and the still
def test_the_preview_has_the_still_and_the_opening_shows_only_there(tmp_path):
    root, r = _lamp(tmp_path)
    a = SR.clip_preview(root, "lamp", r, "S02", {})
    b = SR.clip_preview(root, "lamp", r, "S02", {"opens": "Kesari stands still at the edge of the dark path"})
    assert a["mode"] == "first_frame" and a["still"]["in_force"]["source"] == "built"
    assert a["text"] == b["text"]  # a first-frame clip never reads the opening
    assert "Kesari stands still at the edge of the dark path" in b["still"]["text"] and a["still"]["text"] != b["still"]["text"]
    assert PR.load(root, "lamp")["shots"]["S02"].get("opens") in (None, "")  # a preview saves nothing


# ---------------------------------------------------------------- P4 (F1, F9): Save the shot asks before it drops words
def test_save_the_shot_asks_before_it_drops_an_accepted_prompt(tmp_path):
    root, r = _lamp(tmp_path)
    _accept_clip(root, by="Claude Sonnet")
    sb = _still_built(root, r)
    RUNS.change(root, "lamp", lambda q: PM.accept(q, "still", "S02", sb + " The lamp light is soft.", built=sb, meta={"source": "edited"}))
    before = _bytes(root)
    change = {"sound": "A crow calls once from the trees.", "opens": "Kesari stands still at the edge of the dark path"}
    with pytest.raises(SR.NeedsChoice) as e:
        SR.save_shot(root, "lamp", r, "S02", change)
    assert _bytes(root) == before  # nothing written
    drops = e.value.drops
    assert {d["kind"] for d in drops} == {"clip", "still"}
    clip = next(d for d in drops if d["kind"] == "clip")
    assert clip["label"].startswith("Refined in Ink wash on ") and clip["from"] == "prompter"
    # the owner's choice: save, and use the words from the fields. The accepted prompts stay in their slots, out of date.
    SR.save_shot(root, "lamp", r, "S02", change, use="fields")
    p = PR.load(root, "lamp")
    assert p["shots"]["S02"]["sound"] == "A crow calls once from the trees."
    assert PM.accepted(p, "clip", "S02")["stale"] is True and PM.accepted(p, "clip", "S02")["text"]
    assert PM.accepted(p, "still", "S02", built=_still_built(root, r))["stale"] is True
    # a save that changes nothing H3 reads asks nothing
    SR.save_shot(root, "lamp", r, "S02", {"sound": "A crow calls once from the trees."})


def test_save_the_shot_asks_before_typed_wording_goes_out_of_date(tmp_path):
    root, r = _lamp(tmp_path)
    p = PR.load(root, "lamp")
    built = CP.clip_prompt(p, "S02")["text"]
    run = RL.start(root, "lamp", kind="clip", target={"kind": "clip", "id": "S02"}, engine="h3", prompt="My own words.", prompt_edited=True,
                   prompt_source="edited", prompt_built_sha=PM._sha(built))
    with pytest.raises(SR.NeedsChoice) as e:
        SR.save_shot(root, "lamp", r, "S02", {"sound": "A crow calls once from the trees."})
    assert [(d["kind"], d["label"], d["from"]) for d in e.value.drops] == [("clip", "Your wording from the last run", "typed")]
    assert run["id"]


def test_the_edit_route_refuses_with_what_would_stop_being_used(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    root, r = _lamp(tmp_path)
    _accept_clip(root)

    async def go():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "runner": r})
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            a = await cl.post("/ads/api/shot/edit", json={"name": "lamp", "id": "S02", "fields": {"sound": "A crow calls once."}})
            ja = await a.json()
            b = await cl.post("/ads/api/shot/edit", json={"name": "lamp", "id": "S02", "fields": {"sound": "A crow calls once."}, "use": "fields"})
            return a.status, ja, b.status

    sa, ja, sb = asyncio.run(go())
    assert sa == 409 and ja["drops"][0]["kind"] == "clip" and "stop being used" in ja["error"]
    assert sb == 200 and PR.load(root, "lamp")["shots"]["S02"]["sound"] == "A crow calls once."


# ---------------------------------------------------------------- P5 (F10): a still run records its build, and its card knows
def test_a_still_run_records_its_build_and_its_card_says_when_typed_words_are_old(tmp_path):
    root, r = _lamp(tmp_path)
    built = _still_built(root, r)
    _typed_before(root, "lamp", "still", "S02", "My own still words.", built)  # typed before the card was read only (step 5b), sent back while in force
    run = asyncio.run(SR.start_still(root, "lamp", r, {"id": "S02", "confirm": "GENERATE", "prompt": "My own still words.", "built_sha": PM._sha(built)}))
    assert run["prompt_built_sha"] == PM._sha(built) and run["prompt_source"] == "edited"
    card = SR.still_dry_run(root, "lamp", r, "S02")
    assert card["last_edit"] == "My own still words." and card["last_edit_stale"] is False and card["in_force"]["source"] == "typed"
    RUNS.change(root, "lamp", lambda q: PR.edit_shot(q, "S02", {"opens": "Kesari stands still at the edge of the dark path"}))
    card = SR.still_dry_run(root, "lamp", r, "S02")
    assert card["last_edit_stale"] is True and card["in_force"]["source"] == "built"
    assert "written for an earlier version of this shot" in card["in_force"]["why"]


# ---------------------------------------------------------------- P6 (F12): a typed start is held against the build its card showed
def test_a_typed_start_is_refused_when_the_shot_changed_since_the_card(tmp_path):
    root, r = _lamp(tmp_path)
    card = SR.clip_dry_run(root, "lamp", r, "S02")
    sha = card["in_force"]["sha"]
    RUNS.change(root, "lamp", lambda q: PR.edit_shot(q, "S02", {"sound": "A crow calls once from the trees."}))
    said = "This shot was changed after this card was opened. Open the card again to see the words H3 will read. Nothing was started."
    with pytest.raises(ValueError) as e:
        asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE", "prompt": "Typed on the old card.", "built_sha": sha}))
    assert str(e.value) == said and r.started == 0 and RL.read(root, "lamp") == []
    sb = SR.still_dry_run(root, "lamp", r, "S02")["in_force"]["sha"]
    RUNS.change(root, "lamp", lambda q: PR.edit_shot(q, "S02", {"opens": "Kesari stands still at the edge of the dark path"}))
    with pytest.raises(ValueError) as e:
        asyncio.run(SR.start_still(root, "lamp", r, {"id": "S02", "confirm": "GENERATE", "prompt": "Typed on the old card.", "built_sha": sb}))
    assert str(e.value) == said and r.started == 0
    # a start with no typed wording is as before; typed wording for the build as it is now starts only while it is the
    # words in force (step 5b: the card is read only; other typed wording is refused, test_ads_phase2_card.py)
    asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE"}))
    now = SR.clip_dry_run(root, "lamp", r, "S02")["in_force"]
    _typed_before(root, "lamp", "clip", "S02", "Typed on the new card.", now["built"])
    asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE", "prompt": "Typed on the new card.", "built_sha": now["sha"]}))
    assert r.started == 2


# ---------------------------------------------------------------- P7 (F4): the check compares with the style the prompt was accepted in
def test_the_card_check_compares_with_the_style_the_prompt_was_accepted_in(tmp_path):
    from ads import styles as STY
    root, r = _lamp(tmp_path)
    clay = STY.find(STY.load(), "clay_stop_motion")
    look = clay["medium_line"]
    p = PR.load(root, "lamp")
    film = p["text"]["style"]
    built = PM.built_text(p, "S02")
    styled = built.replace(film, look)
    assert styled != built and film not in styled
    for meta in ({"look": look}, {}):  # the look kept with the prompt, or (a prompt accepted before it was kept) the style's own
        RUNS.change(root, "lamp", lambda q: PM.accept(q, "clip", "S02", styled, built=built, meta=dict({"source": "refined", "style": "clay_stop_motion"}, **meta)))
        card = SR.clip_dry_run(root, "lamp", r, "S02")
        assert card["in_force"]["source"] == "prompter"
        assert not any("before the look changed" in c for c in card["checks"]), card["checks"]
    # a prompt that carries no look at all, accepted with no style: the note is still said
    RUNS.change(root, "lamp", lambda q: PM.accept(q, "clip", "S02", styled.replace(look, "Plain."), built=built, meta={"source": "edited"}))
    assert any("before the look changed" in c for c in SR.clip_dry_run(root, "lamp", r, "S02")["checks"])


def test_prompt_forms_from_synthetic_project(tmp_path):
    """Check still wording and both clip forms using the public five-shot test scene."""
    from ads import recipes as RC
    expected = {
        "S01": ["f09523c4f5f0ceb4", "ef0a3296a4d8200f", "ef0a3296a4d8200f", "76dbe2fc5faada89", "fb77896aae13ba12"],
        "S02": ["9485872c39d79139", "46bcba86bf913cec", "46bcba86bf913cec", "ee3f12c0e6a9fc88", "76e05515ee0671a5"],
        "S03": ["3e621c22319176d9", "cee728d5e5ac2d0c", "cee728d5e5ac2d0c", "546035885fcec0f6", "bb60f4cab726c17d"],
        "S04": ["b73b407895f44b9a", "f12f6758618da314", "f12f6758618da314", "b19a691b9b5036e5", "9e65bcf5ee56949e"],
        "S05": ["82be4127c9a756ad", "d028914f868217be", "d028914f868217be", "8676ac3d1e0cd4cd", "ba5c8d2e06f7012f"],
    }
    root, _ = _lamp(tmp_path)
    p = PR.load(root, "lamp")
    got = {}
    for sid in PR.film_order(p):
        values = [_h(RC.for_engine(CP.still_plan(p, sid)["prompt"], "minimax_h3_image"))]
        for mode in ("still", "references"):
            p["shots"][sid]["clip_from"] = mode
            for form in ("plain", "fields"):
                values.append(_h(PM.built_text(p, sid, form)))
        got[sid] = values
    assert got == expected


def _blocked(tmp_path):
    """The blocking test's film with S01 blocked: its still card offers Collage as Picture 1."""
    from ads import blocking as BL
    from test_ads_blocking import _ready
    root, p = _ready(tmp_path)
    BL.set_blocking(p, "S01", auto_it=True)
    PR.save(root, p)
    return root, p["name"], Runner(str(tmp_path / "out"))


def _bytes_of(root, name):
    with open(os.path.join(PR.folder(root, name), "project.json"), "rb") as f:
        return f.read()


def test_the_still_is_read_with_the_ticks_its_chosen_words_were_made_with(tmp_path):
    """Review 1 and 3, the first finding: a still prompt accepted from a card with the collage ticked was "in use" on that
    card, "out of date" in Edit the shot's still tab, and a Save that changed the opening dropped it with no band."""
    root, name, r = _blocked(tmp_path)
    card = SR.still_dry_run(root, name, r, "S01", collage=True)
    built = card["plan"]["prompt"]
    assert card["plan"].get("collage") is True and built != SR.still_dry_run(root, name, r, "S01")["plan"]["prompt"]
    RUNS.change(root, name, lambda q: PM.accept(q, "still", "S01", built + " The lantern glows warm.", built=built, meta={"source": "edited"}))
    card = SR.still_dry_run(root, name, r, "S01", collage=True)
    pv = SR.clip_preview(root, name, r, "S01", {})
    keys = ("source", "text", "why", "sha")
    assert card["in_force"]["source"] == "prompter"
    assert {k: pv["still"]["in_force"][k] for k in keys} == {k: card["in_force"][k] for k in keys}  # the card and the dialog agree
    assert "Collage as Picture 1" in pv["still"]["ticks_line"]
    before = _bytes_of(root, name)
    with pytest.raises(SR.NeedsChoice) as e:
        SR.save_shot(root, name, r, "S01", {"opens": "Mili lifts the lantern to her face"})
    assert [(d["kind"], d["from"]) for d in e.value.drops] == [("still", "prompter")] and _bytes_of(root, name) == before
    SR.save_shot(root, name, r, "S01", {"opens": "Mili lifts the lantern to her face"}, use="fields")
    acc = SR.still_dry_run(root, name, r, "S01", collage=True)["in_force"]["accepted"]
    assert acc["stale"] is True and acc["text"].endswith("The lantern glows warm.")  # kept in its slot, out of date


def test_typed_wording_from_a_collage_still_is_asked_about_too(tmp_path):
    root, name, r = _blocked(tmp_path)
    f = SR.still_dry_run(root, name, r, "S01", collage=True)["in_force"]
    _typed_before(root, name, "still", "S01", "My collage words.", f["built"], collage=True)  # made with the collage ticked, as the run kept it
    asyncio.run(SR.start_still(root, name, r, {"id": "S01", "confirm": "GENERATE", "collage": True, "prompt": "My collage words.", "built_sha": f["sha"]}))
    assert SR.clip_preview(root, name, r, "S01", {})["still"]["in_force"]["source"] == "typed"
    with pytest.raises(SR.NeedsChoice) as e:
        SR.save_shot(root, name, r, "S01", {"opens": "Mili lifts the lantern to her face"})
    assert [(d["kind"], d["from"], d["label"]) for d in e.value.drops] == [("still", "typed", "Your wording from the last run")]


def test_the_band_names_only_the_words_in_force(tmp_path):
    """Review 1, 5: typed wording older than a newer accepted prompt was not in use, and the band named it as stopping."""
    root, r = _lamp(tmp_path)
    built = CP.clip_prompt(PR.load(root, "lamp"), "S02")["text"]
    RL.start(root, "lamp", kind="clip", target={"kind": "clip", "id": "S02"}, engine="h3", prompt="Typed.", prompt_edited=True,
             prompt_source="edited", prompt_built_sha=PM._sha(built))
    import time
    time.sleep(1.1)  # the times are kept to the second
    _accept_clip(root)  # newer than the typed run: it is in force
    assert SR.clip_dry_run(root, "lamp", r, "S02")["in_force"]["source"] == "prompter"
    with pytest.raises(SR.NeedsChoice) as e:
        SR.save_shot(root, "lamp", r, "S02", {"sound": "A crow calls once."})
    assert [(d["kind"], d["from"]) for d in e.value.drops] == [("clip", "prompter")]


def test_a_save_that_leaves_the_words_in_force_as_they_are_asks_nothing(tmp_path):
    """Review 3, DR2: a fresh accepted prompt, then a save that does not change what H3 reads, must not ask."""
    root, r = _lamp(tmp_path)
    _accept_clip(root)
    sh = PR.load(root, "lamp")["shots"]["S02"]
    SR.save_shot(root, "lamp", r, "S02", {"sound": sh.get("sound") or ""})
    assert SR.clip_dry_run(root, "lamp", r, "S02")["in_force"]["source"] == "prompter"


def test_save_the_shot_works_when_the_engine_list_cannot_be_read(tmp_path):
    """Review 1, 8: Save the shot used to fail when the image engines could not be read (it builds the still to ask)."""
    root, r = _lamp(tmp_path)

    class Held(Runner):
        def engines(self):
            raise OSError("the registry is held")

    SR.save_shot(root, "lamp", Held(str(tmp_path / "o")), "S02", {"sound": "A crow calls once."})
    assert PR.load(root, "lamp")["shots"]["S02"]["sound"] == "A crow calls once."


def test_a_run_that_used_the_accepted_prompt_is_not_typed_wording(tmp_path):
    """Review 3, IF4: a run with prompt_source "prompter" is the accepted prompt, not "Your wording from take N"."""
    root, r = _lamp(tmp_path)
    _accept_clip(root)
    p = PR.load(root, "lamp")
    built = CP.clip_prompt(p, "S02")["text"]
    acc = PM.accepted(p, "clip", "S02")
    RL.start(root, "lamp", kind="clip", target={"kind": "clip", "id": "S02"}, engine="h3", prompt=acc["text"], prompt_edited=True,
             prompt_source="prompter", prompt_built_sha=PM._sha(built))
    f = SR.in_force(root, "lamp", p, "clip", "S02", built)
    assert f["typed"] is None and f["source"] == "prompter"
    assert SR.last_edit_stale(root, "lamp", "S02", built) is None  # one rule on both cards and in the function


def test_typed_wording_in_force_is_held_against_the_library_and_the_look(tmp_path):
    """Review 3, CK2: before Phase 1 the check ran on the last run's wording; it must still run on typed wording in force."""
    root, r = _lamp(tmp_path)
    built = CP.clip_prompt(PR.load(root, "lamp"), "S02")["text"]
    RL.start(root, "lamp", kind="clip", target={"kind": "clip", "id": "S02"}, engine="h3", prompt="A plain line with no look at all.", prompt_edited=True,
             prompt_source="edited", prompt_built_sha=PM._sha(built))
    card = SR.clip_dry_run(root, "lamp", r, "S02")
    assert card["in_force"]["source"] == "typed" and any("before the look changed" in c for c in card["checks"])


def test_typed_wording_is_named_by_its_take_or_its_version(tmp_path):
    root, r = _lamp(tmp_path)
    f0 = SR.clip_dry_run(root, "lamp", r, "S02")["in_force"]
    _typed_before(root, "lamp", "clip", "S02", "My clip words.", f0["built"])
    asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE", "prompt": "My clip words.", "built_sha": f0["sha"]}))
    r.finish("p1")
    RUNS.sync(root, "lamp", r)
    f = SR.clip_dry_run(root, "lamp", r, "S02")["in_force"]
    assert f["source"] == "typed" and f["typed"]["label"] == "take 1"
    s0 = SR.still_dry_run(root, "lamp", r, "S02")["in_force"]
    _typed_before(root, "lamp", "still", "S02", "My still words.", s0["built"])
    asyncio.run(SR.start_still(root, "lamp", r, {"id": "S02", "confirm": "GENERATE", "prompt": "My still words.", "built_sha": s0["sha"]}))
    r.finish("p2")
    RUNS.sync(root, "lamp", r)
    assert SR.still_dry_run(root, "lamp", r, "S02")["in_force"]["typed"]["label"] == "version 2"  # version 1 is the upload


def test_who_wrote_an_accepted_prompt_and_its_look_are_kept_and_named(tmp_path):
    """Review 3, 2: the chain from the page (by, the style's name and look) through the route to the source line, and
    the kept look is preferred to the style's look read now. Keep this wording on an old build: 409, its own sentence."""
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    from ads import styles as STY
    root, r = _lamp(tmp_path)
    clay = STY.find(STY.load(), "clay_stop_motion")

    async def go():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "runner": r})
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            p = PR.load(root, "lamp")
            built = PM.built_text(p, "S02")
            # the route keeps the style's name and look (WR._accept): read here through a Library-free path, prompter.accept
            # with the meta the route builds; the route itself takes a shot's prompt only as "hand" (step 5b)
            ja = RUNS.change(root, "lamp", lambda q: PM.accept(q, "clip", "S02", _mine(built), built=built, meta={"source": "refined", "form": "fields", "style": "clay_stop_motion",
                                                                                                                  "style_name": clay["name"], "look": clay["medium_line"]}))
            jd = RUNS.change(root, "lamp", lambda q: PM.accept(q, "clip", "S02", _mine(built).replace("smoke", "mist"), built=built, meta={"source": "directed", "form": "fields", "by": "Claude Sonnet"}))
            h = await cl.post("/ads/api/prompter/accept", json={"name": "lamp", "kind": "clip", "id": "S02", "text": _mine(built).replace("smoke", "haze"), "built": built,
                                                                 "source": "hand", "form": "fields"})
            jh = await h.json()
            # the shot changes after Edit the shot read it: Use this as the prompt is refused with its own sentence, 409, old_build
            RUNS.change(root, "lamp", lambda q: PR.edit_shot(q, "S02", {"sound": "A crow calls once."}))
            k = await cl.post("/ads/api/prompter/accept", json={"name": "lamp", "kind": "clip", "id": "S02", "text": "integrated_multimodal_description: My words.", "built": built,
                                                                 "source": "hand", "form": "fields"})
            return 200, ja, 200, jd, k.status, await k.json(), h.status, jh

    sa, ja, sd, jd, sk, jk, sh, jh = asyncio.run(go())
    assert sh == 200 and SR.accepted_label(jh["accepted"]).startswith("Your wording, written by hand on ")
    assert sa == 200 and ja["accepted"]["style_name"] == clay["name"] and ja["accepted"]["look"] == " ".join(clay["medium_line"].split())
    assert sd == 200 and jd["accepted"]["by"] == "Claude Sonnet"
    assert SR.accepted_label(jd["accepted"]).startswith("Directed by Claude Sonnet on ")
    assert SR.accepted_label(ja["accepted"]).startswith(f"Refined in {clay['name']} on ")
    assert sk == 409 and jk["old_build"] is True and jk["error"] == PM.OLD_BUILD_HAND, jk
    # the look kept with it wins over the style's look read now (a style edited later does not move the check)
    assert SR.accepted_look({"style": "clay_stop_motion", "look": "Kept look."}) == "Kept look."
    assert SR.accepted_look({"style": "clay_stop_motion"}) == clay["medium_line"] and SR.accepted_look({"style": ""}) is None
    # the labels say "Prompter" once, inside "the prompt accepted in the Prompter (...)"
    assert SR.accepted_label({"source": "directed", "at": "2026-11-23T10:00:00"}) == "Directed on 23 Nov"
    assert SR.accepted_label({"source": "edited", "at": "2026-11-23T10:00:00"}) == "your own wording, kept on 23 Nov"


def test_direct_every_shot_keeps_its_name_and_keeps_an_answer_for_a_changed_shot(tmp_path):
    """Review 1, 6 and review 3, DA1: the model's name is kept; an answer for a shot changed meanwhile is kept, out of
    date (a paid answer is never thrown away), and the line says it is not used, with a sentence that says to direct again."""
    root, r = _lamp(tmp_path)
    p = PR.load(root, "lamp")
    built = CP.clip_prompt(p, "S03", carry=CUT.carry_plan(p, "S03"))["text"]
    res = {"refined": _mine(built), "runs_as": PM.detect(p, "clip", "S03"), "style": "", "form": "fields", "built_sha": PM._sha(PM.built_text(p, "S03", "fields")), "by": "Claude Sonnet"}
    RUNS.change(root, "lamp", lambda q: PR.edit_shot(q, "S03", {"sound": "A crow calls once."}))
    # since step 6 the answer is a draft: kept, with the model's name, written for an earlier version, and not used
    assert DA.DirectAll._keep(root, "lamp", "S03", DA.DirectAll._draft({"model": "Claude Sonnet"}, {"shot": "S03", "built": built}, "skill", 0.03,
                                r={"words": {"cuts": [{"action": "A crow lands.", "look": "", "camera": "static"}], "sound": "", "music": ""}, "before": {}, "warnings": []})) is False
    q = PR.load(root, "lamp")
    (d,) = q["word_drafts"]["S03"]
    assert d["ai"] == "Claude Sonnet" and d["built_sha"] == PM._sha(built) and PM.accepted(q, "clip", "S03") is None
    assert SR.clip_preview(root, "lamp", Runner(str(tmp_path / "o")), "S03", {})["drafts"][0]["status"] == "earlier"
    assert "Direct the shot again" in DA.STALE_KEPT and "kept" in DA.STALE_KEPT and "Refine" not in DA.STALE_KEPT
    # the Prompter's own Accept still refuses it, with the sentence for the pass that wrote it
    with pytest.raises(PM.OldBuild) as e:
        RUNS.change(root, "lamp", lambda q: PM.accept(q, "clip", "S03", _mine(built), meta={"source": "directed", "built_sha": res["built_sha"]}))
    assert str(e.value) == PM.OLD_BUILD_DIRECTED


def test_a_reference_clip_has_no_still_tab_words_and_reads_the_opening_itself(tmp_path):
    """Review 2, 5: for a shot made from reference pictures, the still tab showed a still prompt "in use" and the help
    said the still is made from the opening; the clip reads it itself."""
    root, r = _lamp(tmp_path)
    RUNS.change(root, "lamp", lambda q: q["shots"]["S02"].update(clip_from="references"))
    pv = SR.clip_preview(root, "lamp", r, "S02", {"opens": "Kesari stands still at the edge of the dark path"})
    assert pv["still"]["in_force"] is None and "no still of its own" in pv["still"]["error"]
    assert pv["still_needed"] is False and pv["reads_opening"] is True and "Kesari stands still" in pv["text"]
    RUNS.change(root, "lamp", lambda q: q["shots"]["S02"].update(clip_from="still"))
    pv = SR.clip_preview(root, "lamp", r, "S02", {"opens": "Kesari stands still at the edge of the dark path"})
    assert pv["still_needed"] is True and pv["reads_opening"] is False and pv["still"]["in_force"]["source"] == "built"


def test_the_preview_says_what_a_save_would_do_not_what_is_so(tmp_path):
    """Review 2, 7: typing a new opening, unsaved, made the still tab say the accepted prompt "is not used" while the card
    and the Prompter still used it. The preview says it as what happens if the changes are saved."""
    root, r = _lamp(tmp_path)
    _accept_clip(root)
    sb = _still_built(root, r)
    RUNS.change(root, "lamp", lambda q: PM.accept(q, "still", "S02", sb + " The lamp light is soft.", built=sb, meta={"source": "edited"}))
    change = {"opens": "Kesari stands still at the edge of the dark path", "sound": "A crow calls once."}
    pv = SR.clip_preview(root, "lamp", r, "S02", change)
    for f in (pv["in_force"], pv["still"]["in_force"]):
        assert f["source"] == "built" and f["why"].startswith("If you save these changes, the prompt accepted in the Prompter (") and "is not used" not in f["why"]
    SR.save_shot(root, "lamp", r, "S02", change, use="fields")  # once saved, it is said as so
    assert "was written for an earlier version of this shot, so it is not used" in SR.clip_preview(root, "lamp", r, "S02", {})["in_force"]["why"]


def test_the_clip_card_says_an_out_of_date_accepted_prompt_once_and_never_against_typed_wording(tmp_path):
    """Review 2, 2 and review 3, 13: the card's own note said "the built prompt is used" while typed wording was in force."""
    root, r = _lamp(tmp_path)
    _accept_clip(root)
    RUNS.change(root, "lamp", lambda q: PR.edit_shot(q, "S02", {"sound": "A crow calls once."}))
    f0 = SR.clip_dry_run(root, "lamp", r, "S02")["in_force"]
    _typed_before(root, "lamp", "clip", "S02", "My clip words.", f0["built"])
    asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE", "prompt": "My clip words.", "built_sha": f0["sha"]}))
    card = SR.clip_dry_run(root, "lamp", r, "S02")
    assert card["in_force"]["source"] == "typed" and card["accepted"]["stale"]
    assert not any("built prompt is used" in n for n in card["notes"]) and card["last_edit_stale"] is False


def test_a_start_is_held_to_the_card_only_when_it_sends_typed_wording(tmp_path):
    """Review 3, HC2 and HC3: the accepted prompt sent back as it is (not typed) is not held to the card's build; typed
    wording is."""
    root, r = _lamp(tmp_path)
    _accept_clip(root)
    card = SR.clip_dry_run(root, "lamp", r, "S02")
    acc = card["accepted"]
    SR.held_to_card({"prompt": acc["text"], "built_sha": "0" * 64}, card["prompt"]["text"], acc)  # the accepted prompt: not typed, not refused
    SR.held_to_card({"built_sha": "0" * 64}, card["prompt"]["text"], acc)  # nothing typed
    with pytest.raises(ValueError, match="changed after this card was opened"):
        SR.held_to_card({"prompt": "Typed.", "built_sha": "0" * 64}, card["prompt"]["text"], acc)
    SR.held_to_card({"prompt": "Typed.", "built_sha": card["in_force"]["sha"]}, card["prompt"]["text"], acc)
