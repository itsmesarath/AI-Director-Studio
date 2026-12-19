"""Phase 2, step 2 (docs/AI_DIRECTOR_STUDIO_PLAN.md, section 25): ask before any change drops the words in force.

Phase 1 made Save the shot ask before it stops a fresh accepted prompt, or wording typed on the last run, from being used.
About twenty other routes changed what a prompt is built from and went straight through, and Save the shot itself could
change later shots (speaker ids are numbered across the film) without a word. Here every one of those routes asks first:
a 409 with `drops` naming each shot, and nothing written, until the page sends use: "fields" (the owner pressed Change it,
and use the words from the fields). There is no "keep my prompt" anywhere.

On films made in the test's own folder. No AI, no ComfyUI, no GPU, nothing queued; the old app's projects and
hanuman_ep01.json are not read."""
import asyncio
import json
import os

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from ads import compile as CP
from ads import project as PR
from ads import prompter as PM
from ads import runlog as RL
from ads import runs as RUNS
from ads import shotruns as SR
from ads import trash as BIN
from ads import web_routes as WR
from test_ads_m4 import Runner
from test_ads_one_source import _lamp, _mine

ANOTHER = "Title: Another\n\nEXT. FIELD - DAY\n\nA boy runs across the field.\n"
LINE = lambda who, words: [{"speaker": who, "text": words}]


def _accept(root, sid, name="lamp"):
    """A fresh accepted prompt on the shot's clip, as the Prompter keeps one."""
    def go(p):
        built = PM.built_text(p, sid)
        return PM.accept(p, "clip", sid, _mine(built), built=built, meta={"source": "directed"})
    return RUNS.change(root, name, go)


def _bytes(root, name="lamp"):
    with open(os.path.join(PR.folder(root, name), "project.json"), "rb") as f:
        return f.read()


def _calls(root, r, tmp_path, calls):
    """Each (path, body) posted in turn to the Studio's routes -> [(status, answer)]."""
    async def go():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "runner": r})
        app = web.Application()
        app.add_routes(routes)
        out = []
        async with TestClient(TestServer(app)) as cl:
            for path, body in calls:
                a = await cl.post("/ads/api/" + path, json=body)
                out.append((a.status, await a.json()))
        return out
    return asyncio.run(go())


def _refs(p):
    PR.set_clip_from(p, "S02", "references")


def _follower(p):
    PR.add_follower(p, "CH_KESARI", "wet", "fur soaked dark")


# route, what is done to the film before the prompt is accepted, the request
ROUTES = [
    ("shot/join", None, {"id": "S02", "join": "motion"}),
    ("shot/clip_from", None, {"id": "S02", "clip_from": "references"}),
    ("project/open_prev", None, {"on": True}),
    ("project/ref_rate", _refs, {"words": "24 frames a second"}),
    ("project/words", None, {"style": "An oil painting look with thick brush strokes"}),
    ("library/text", None, {"id": "CH_KESARI", "fields": {"descriptions": {"FULL": "a tall vanara with grey fur"}}}),
    ("shot/which", _follower, {"id": "S02", "old": "CH_KESARI", "new": "CH_KESARI_WET"}),
    ("shot/uses", None, {"id": "S02", "items": []}),
    ("shot/first", None, {"id": "S02", "items": []}),
    ("story/apply", None, {"text": ANOTHER}),
    ("shot/insert", None, {"after": "S01", "fields": {"action": "Anjana waits by the lamp.", "lines": LINE("Anjana", "Come home.")}}),
]


@pytest.mark.parametrize("path,setup,body", ROUTES, ids=[x[0] for x in ROUTES])
def test_a_route_that_would_drop_s02s_prompt_asks_first(tmp_path, path, setup, body):
    root, r = _lamp(tmp_path, still=False)
    if setup:
        RUNS.change(root, "lamp", lambda p: setup(p))
    _accept(root, "S02")
    before, rev = _bytes(root), PR.load(root, "lamp")["rev"]
    (sa, ja), = _calls(root, r, tmp_path, [(path, dict(body, name="lamp"))])
    assert sa == 409, ja
    assert any(d["shot"] == "S02" and d["kind"] == "clip" and d["from"] == "prompter" and d["label"].startswith("Directed on ") for d in ja["drops"]), ja["drops"]
    assert "stop being used" in ja["error"] and "S02" in ja["error"]
    assert _bytes(root) == before and PR.load(root, "lamp")["rev"] == rev  # nothing written
    (sb, jb), = _calls(root, r, tmp_path, [(path, dict(body, name="lamp", use="fields"))])
    assert sb == 200, jb
    assert PR.load(root, "lamp")["rev"] == rev + 1


def test_blocking_asks_before_it_drops_the_still_prompt(tmp_path):
    root, r = _lamp(tmp_path)
    sb = SR.still_dry_run(root, "lamp", r, "S02")["plan"]["prompt"]
    RUNS.change(root, "lamp", lambda q: PM.accept(q, "still", "S02", sb + " The lamp light is soft.", built=sb, meta={"source": "edited"}))
    before = _bytes(root)
    (sa, ja), = _calls(root, r, tmp_path, [("shot/blocking", {"name": "lamp", "id": "S02", "auto": True})])
    assert sa == 409 and [(d["shot"], d["kind"], d["from"]) for d in ja["drops"]] == [("S02", "still", "prompter")], ja
    assert _bytes(root) == before
    (sb2, jb), = _calls(root, r, tmp_path, [("shot/blocking", {"name": "lamp", "id": "S02", "auto": True, "use": "fields"})])
    assert sb2 == 200 and PR.load(root, "lamp")["shots"]["S02"].get("blocking"), jb


def test_save_the_shot_asks_about_the_later_shots_it_changes(tmp_path):
    # a new speaker in S01 takes the first speaker id, so every later line is numbered again: S04 (Anjana) is asked about
    root, r = _lamp(tmp_path, still=False)
    _accept(root, "S04")
    before = _bytes(root)
    with pytest.raises(SR.NeedsChoice) as e:
        SR.save_shot(root, "lamp", r, "S01", {"lines": LINE("Anjana", "Come home.")})
    assert [(d["shot"], d["kind"], d["from"]) for d in e.value.drops] == [("S04", "clip", "prompter")]
    assert "S04" in str(e.value) and _bytes(root) == before
    SR.save_shot(root, "lamp", r, "S01", {"lines": LINE("Anjana", "Come home.")}, use="fields")
    assert PR.load(root, "lamp")["shots"]["S01"]["lines"][0]["speaker"] == "Anjana"


def test_removing_a_shot_names_the_carried_shot_after_it_and_a_later_speaker(tmp_path):
    root, r = _lamp(tmp_path, still=False)
    RUNS.change(root, "lamp", lambda p: PR.set_join(p, "S03", "motion"))  # S03 carries on from S02
    for sid in ("S02", "S03", "S04"):
        _accept(root, sid)
    before = _bytes(root)
    (sa, ja), = _calls(root, r, tmp_path, [("shot/remove", {"name": "lamp", "id": "S02"})])
    assert sa == 409, ja
    by = {d["shot"]: d for d in ja["drops"]}
    assert set(by) == {"S02", "S03", "S04"}  # S03 becomes a cut, S04's Anjana is numbered again, S02's own prompt goes with it
    assert by["S02"].get("removed") is True and not by["S03"].get("removed") and not by["S04"].get("removed")
    assert _bytes(root) == before
    (sb, _jb), = _calls(root, r, tmp_path, [("shot/remove", {"name": "lamp", "id": "S02", "use": "fields"})])
    assert sb == 200 and "S02" not in PR.load(root, "lamp")["shots"]


def _bin_film(tmp_path):
    import test_ads_delete as DEL
    root = str(tmp_path / "pr")
    DEL._film(root, tmp_path)
    return root, Runner(str(tmp_path / "out"))


BIN_ROUTES = [
    ("bin/item", {"id": "CH_MIRA"}, False),
    ("bin/shot", {"id": "S01"}, False),  # S02 carried on from S01
    ("bin/scene", {"scene": "1"}, True),
]


@pytest.mark.parametrize("path,body,removed", BIN_ROUTES, ids=[x[0] for x in BIN_ROUTES])
def test_the_bin_asks_before_a_delete_drops_words(tmp_path, path, body, removed):
    root, r = _bin_film(tmp_path)
    _accept(root, "S02", name="bin")
    before = _bytes(root, "bin")
    (sa, ja), = _calls(root, r, tmp_path, [(path, dict(body, name="bin", confirm="BIN"))])
    assert sa == 409, ja
    d = next(d for d in ja["drops"] if d["shot"] == "S02")
    assert d["kind"] == "clip" and d["from"] == "prompter" and bool(d.get("removed")) is removed
    assert _bytes(root, "bin") == before and not BIN.list_bin(root, "bin")["entries"]  # nothing moved
    (sb, jb), = _calls(root, r, tmp_path, [(path, dict(body, name="bin", confirm="BIN", use="fields"))])
    assert sb == 200, jb
    assert len(BIN.list_bin(root, "bin")["entries"]) == 1


def test_restoring_from_the_bin_asks_too(tmp_path):
    root, r = _bin_film(tmp_path)
    (s0, j0), = _calls(root, r, tmp_path, [("bin/item", {"name": "bin", "id": "CH_MIRA", "confirm": "BIN"})])
    assert s0 == 200, j0
    _accept(root, "S02", name="bin")  # accepted for S02 without Mira: putting her back changes what S02 is built from
    entry = BIN.list_bin(root, "bin")["entries"][0]["entry"]
    before = _bytes(root, "bin")
    (sa, ja), = _calls(root, r, tmp_path, [("bin/restore", {"name": "bin", "entry": entry})])
    assert sa == 409 and [d["shot"] for d in ja["drops"]] == ["S02"], ja
    assert _bytes(root, "bin") == before and BIN.list_bin(root, "bin")["entries"]
    (sb, jb), = _calls(root, r, tmp_path, [("bin/restore", {"name": "bin", "entry": entry, "use": "fields"})])
    assert sb == 200, jb
    assert "CH_MIRA" in PR.load(root, "bin")["library"]


def test_a_still_prompt_for_an_older_build_is_refused(tmp_path):
    root, r = _lamp(tmp_path)
    old = SR.still_dry_run(root, "lamp", r, "S02")["plan"]["prompt"]
    SR.save_shot(root, "lamp", r, "S02", {"opens": "Kesari stands still at the edge of the dark path"}, use="fields")
    assert SR.still_dry_run(root, "lamp", r, "S02")["plan"]["prompt"] != old
    before = _bytes(root)
    (sa, ja), = _calls(root, r, tmp_path, [("prompter/accept", {"name": "lamp", "kind": "still", "id": "S02", "text": old + " The lamp light is soft.",
                                                                 "built": old, "source": "hand"})])  # a shot's prompt is accepted only as written by hand (step 5b)
    assert sa == 409 and ja.get("old_build") is True and "earlier version of" in ja["error"], ja
    assert _bytes(root) == before
    now = SR.still_dry_run(root, "lamp", r, "S02")["plan"]["prompt"]
    (sb, jb), = _calls(root, r, tmp_path, [("prompter/accept", {"name": "lamp", "kind": "still", "id": "S02", "text": now + " The lamp light is soft.",
                                                                 "built": now, "source": "hand"})])
    assert sb == 200 and jb["accepted"]["stale"] is False, jb


def test_the_prompter_keeps_every_earlier_prompt(tmp_path):
    root, r = _lamp(tmp_path, still=False)
    p = PR.load(root, "lamp")
    built = PM.built_text(p, "S02")
    for i in range(PM.HISTORY_MAX + 2):
        PM.accept(p, "clip", "S02", built + f"\n# {i}", built=built)
    hist = PM.slot(p, "clip", "S02")["history"]
    assert len(hist) == PM.HISTORY_MAX + 1 and hist[0]["text"].endswith("# 0")  # the 21st is kept: nothing is trimmed away


def test_a_film_with_no_chosen_words_builds_nothing_to_ask(tmp_path, monkeypatch):
    root, r = _lamp(tmp_path, still=False)
    seen = []
    real = SR.forces
    monkeypatch.setattr(SR, "forces", lambda *a, **k: (seen.append(a[4]), real(*a, **k))[1])
    (sa, ja), = _calls(root, r, tmp_path, [("shot/join", {"name": "lamp", "id": "S02", "join": "motion"})])
    assert sa == 200 and seen == [], ja  # no accepted prompt and no typed run: no shot is read
    # only wording typed on the last run of S03, written for the build as it is: the change to S03 asks
    p = PR.load(root, "lamp")
    RL.start(root, "lamp", kind="clip", target={"kind": "clip", "id": "S03"}, engine="h3", prompt="My own words.", prompt_edited=True,
             prompt_source="edited", prompt_built_sha=PM._sha(SR._clip_built(p, "S03")["text"]))
    (sb, jb), = _calls(root, r, tmp_path, [("shot/join", {"name": "lamp", "id": "S03", "join": "motion"})])
    assert sb == 409 and [(d["shot"], d["from"]) for d in jb["drops"]] == [("S03", "typed")], jb
    assert set(seen) == {"S03"}  # only the shot with typed wording is read


# ---------------------------------------------------------------- every route the plan lists goes through the guard
FAKE = [{"shot": "S02", "kind": "clip", "from": "prompter", "label": "Directed on 23 Nov"}]


def _partial(root, mp):
    """A delete that stopped part way, as in test_ads_delete: the files moved, the save never came."""
    mp.setattr(BIN, "_unmove", lambda done: None)
    mp.setattr(BIN, "_rmtree", lambda d, base: None)
    mp.setattr(PR, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("power")))
    with pytest.raises(OSError):
        BIN.delete_item(root, "bin", "CH_MIRA", "BIN")


def _held(root, name="lamp"):
    from test_ads_auto import ANSWER
    with open(os.path.join(PR.folder(root, name), "ai_plan_held.json"), "w", encoding="utf-8") as f:
        json.dump({"token": "tok123456789", "answer": ANSWER, "script": "x", "by": "Claude", "at": "2026-11-26T10:00:00"}, f)


# route -> (film, setup, request). Films: "lamp" (no still), "still" (S02's still approved), "bin" (stills, kept takes)
WIRED = {
    "shot/remove": ("lamp", None, {"id": "S02"}),
    "project/words": ("lamp", None, {"style": "An oil painting look"}),
    "story/apply": ("lamp", None, {"text": ANOTHER}),
    "shot/still_approve": ("still", None, {"id": "S02", "n": 1}),
    "shot/clip_from": ("lamp", None, {"id": "S02", "clip_from": "references"}),
    "project/open_prev": ("lamp", None, {"on": True}),
    "project/sheets": ("lamp", None, {"on": False}),
    "project/ref_rate": ("lamp", None, {"words": "24 frames a second"}),
    "project/ref_form": ("lamp", None, {"form": "sections"}),
    "shot/join": ("lamp", None, {"id": "S02", "join": "motion"}),
    "library/text": ("lamp", None, {"id": "CH_KESARI", "fields": {"descriptions": {"FULL": "a tall vanara"}}}),
    "library/approve": ("lamp", None, {"id": "CH_KESARI", "n": 1}),
    "library/lock": ("lamp", None, {"id": "CH_KESARI", "locked": True}),
    "shot/blocking": ("lamp", None, {"id": "S02", "auto": True}),
    "project/picture_size": ("lamp", None, {"size": "draft"}),
    "library/sizes_accept": ("lamp", None, {}),
    "library/folder": ("lamp", None, {"id": "CH_ANJANA", "base": "CH_KESARI"}),
    "library/leave_folder": ("lamp", lambda root, mp: RUNS.change(root, "lamp", _follower), {"id": "CH_KESARI_WET"}),
    "library/follower": ("lamp", None, {"base": "CH_KESARI", "label": "wet", "differs": "fur soaked"}),
    "shot/which": ("lamp", lambda root, mp: RUNS.change(root, "lamp", _follower), {"id": "S02", "old": "CH_KESARI", "new": "CH_KESARI_WET"}),
    "story/apply_ai": ("lamp", lambda root, mp: _held(root), {"token": "tok123456789"}),
    "shot/storyboard": ("lamp", None, {"id": "S01", "length_s": 9}),
    "shot/insert": ("lamp", None, {"after": "S01", "fields": {"action": "Anjana waits."}}),
    "shot/uses": ("lamp", None, {"id": "S02", "items": []}),
    "shot/first": ("lamp", None, {"id": "S02", "items": []}),
    "bin/item": ("bin", None, {"id": "CH_MIRA", "confirm": "BIN"}),
    "bin/version": ("bin", None, {"id": "CH_MIRA", "n": 1, "confirm": "BIN", "accept_none": True}),
    "bin/scene": ("bin", None, {"scene": "2", "confirm": "BIN"}),
    "bin/shot": ("bin", None, {"id": "S03", "confirm": "BIN"}),
    "bin/take": ("bin", None, {"id": "S01", "n": 1, "confirm": "BIN", "unkeep": True}),
    "bin/still": ("bin", None, {"id": "S03", "n": 1, "confirm": "BIN", "unapprove": True}),
    "bin/restore": ("bin", lambda root, mp: BIN.delete_item(root, "bin", "CH_MIRA", "BIN"), {"entry": None}),
    "bin/put_back": ("bin", _partial, {"entry": None}),
    "project/upgrade": ("lamp", None, {"choices": {"leave": True}}),
}


def test_the_guarded_routes_are_the_ones_the_plan_lists():
    assert set(WR.GUARDED) == set(WIRED)
    assert "project/restore" not in WR.GUARDED and "shot/edit" not in WR.GUARDED  # restore runs only when project.json cannot be read; Save the shot has its own band


@pytest.mark.parametrize("path", sorted(WIRED))
def test_every_listed_route_asks_before_it_writes(tmp_path, monkeypatch, path):
    film, setup, body = WIRED[path]
    if film == "bin":
        root, r = _bin_film(tmp_path)
        name = "bin"
    else:
        root, r = _lamp(tmp_path, still=film == "still")
        name = "lamp"
    if setup:
        with pytest.MonkeyPatch.context() as mp:
            setup(root, mp)
    if path == "shot/storyboard":
        body = dict(body, rev=PR.load(root, name)["rev"])
    if "entry" in body:
        body = dict(body, entry=BIN.list_bin(root, "bin")["entries"][0]["entry"])
    asked = []
    monkeypatch.setattr(SR, "drops_between", lambda *a, **k: (asked.append(1), FAKE)[1])
    before, files = _bytes(root, name), sorted(os.listdir(PR.folder(root, name)))
    (sa, ja), = _calls(root, r, tmp_path, [(path, dict(body, name=name))])
    assert sa == 409 and ja["drops"] == FAKE and asked, (path, ja)
    assert _bytes(root, name) == before, path  # nothing written, nothing moved
    if path.startswith("bin/"):
        assert all(e["state"] == ("partial" if path == "bin/put_back" else "in_bin") for e in BIN.list_bin(root, "bin")["entries"])
    (sb, jb), = _calls(root, r, tmp_path, [(path, dict(body, name=name, use="fields"))])
    assert sb == 200, (path, jb)


# ---------------------------------------------------------------- after the reviews (2026-11-26)
def test_a_new_plan_says_the_accepted_prompt_goes_with_the_old_shot(tmp_path):
    # story apply clears every shot and adds the new ones under the same ids: S02's accepted prompt and its history go with
    # the old S02. The band must not say it stays in the Prompter (safety review, I1).
    root, r = _lamp(tmp_path, still=False)
    _accept(root, "S02")
    script = PR.load(root, "lamp").get("script") or ""
    assert script
    (sa, ja), = _calls(root, r, tmp_path, [("story/apply", {"name": "lamp", "text": script})])
    assert sa == 409, ja
    d = next(d for d in ja["drops"] if d["shot"] == "S02")
    assert d.get("removed") is True, ja["drops"]
    (sb, jb), = _calls(root, r, tmp_path, [("story/apply", {"name": "lamp", "text": script, "use": "fields"})])
    assert sb == 200 and not (PR.load(root, "lamp")["shots"]["S02"].get("prompter") or {}).get("clip"), jb  # what the band said


def test_a_shot_that_cannot_be_built_after_the_change_counts_as_a_drop(tmp_path, monkeypatch):
    root, r = _lamp(tmp_path, still=False)
    _accept(root, "S02")
    p = PR.load(root, "lamp")
    q = json.loads(json.dumps(p))
    real = SR.forces
    monkeypatch.setattr(SR, "forces", lambda root_, name, runner, pp, sid, **k: (_ for _ in ()).throw(KeyError("CH_GONE")) if pp is q else real(root_, name, runner, pp, sid, **k))
    gone = SR.drops_between(root, "lamp", r, p, q)
    assert [(d["shot"], d["kind"], d["from"]) for d in gone] == [("S02", "clip", "prompter")] and not gone[0].get("removed")


def test_the_film_after_a_change_is_read_with_the_still_ticks_of_before(tmp_path, monkeypatch):
    root, r = _lamp(tmp_path, still=False)
    _accept(root, "S02")
    p = PR.load(root, "lamp")
    q = json.loads(json.dumps(p))
    real, seen = SR.forces, []
    def spy(root_, name, runner, pp, sid, **k):
        out = real(root_, name, runner, pp, sid, **k)
        seen.append(("after" if pp is q else "before", k.get("ticks"), out["still_ticks"]))
        return out
    monkeypatch.setattr(SR, "forces", spy)
    SR.drops_between(root, "lamp", r, p, q)
    (b, _t, ticks), (a, given, _u) = seen
    assert (b, a) == ("before", "after") and given == ticks and given is not None


def test_bring_up_to_date_leaves_no_backup_when_it_asks(tmp_path, monkeypatch):
    root, r = _lamp(tmp_path, still=False)
    monkeypatch.setattr(SR, "drops_between", lambda *a, **k: FAKE)
    bk = os.path.join(PR.folder(root, "lamp"), "backups")
    was = sorted(os.listdir(bk)) if os.path.isdir(bk) else []
    (sa, ja), = _calls(root, r, tmp_path, [("project/upgrade", {"name": "lamp", "choices": {"leave": True}})])
    assert sa == 409, ja
    assert (sorted(os.listdir(bk)) if os.path.isdir(bk) else []) == was  # the dated copy is made only once the change goes ahead


def test_the_bin_refuses_a_missing_confirm_word_before_it_asks(tmp_path):
    root, r = _bin_film(tmp_path)
    _accept(root, "S02", name="bin")
    (sa, ja), = _calls(root, r, tmp_path, [("bin/shot", {"name": "bin", "id": "S01", "confirm": "NO"})])
    assert sa != 409 and "drops" not in ja and "Move to the bin" in ja["error"], ja


def test_the_bin_looks_and_moves_under_the_projects_lock(tmp_path, monkeypatch):
    import threading
    root, r = _bin_film(tmp_path)
    _accept(root, "S02", name="bin")
    real, held = BIN.shapes, []
    def spy(root_, name, kind, **a):
        lk, got = PR.locked(root_, name), []
        def other():
            got.append(lk.acquire(blocking=False))
            if got[0]:
                lk.release()
        t = threading.Thread(target=other)
        t.start()
        t.join()
        held.append(not got[0])
        return real(root_, name, kind, **a)
    monkeypatch.setattr(BIN, "shapes", spy)
    (sa, ja), = _calls(root, r, tmp_path, [("bin/shot", {"name": "bin", "id": "S01", "confirm": "BIN"})])
    assert sa == 409 and held == [True], (ja, held)


def test_a_band_that_grew_before_the_press_is_asked_about_again(tmp_path):
    # the page sends back the drops it showed (`seen`): words that became droppable between the band and Change it (another
    # tab, Direct every shot) are asked about, not dropped unnamed (both reviews)
    root, r = _lamp(tmp_path, still=False)
    _accept(root, "S02")
    body = {"name": "lamp", "style": "An oil painting look with thick brush strokes"}
    (sa, ja), = _calls(root, r, tmp_path, [("project/words", body)])
    assert sa == 409 and {d["shot"] for d in ja["drops"]} == {"S02"}, ja
    _accept(root, "S03")  # accepted while the band was open
    rev = PR.load(root, "lamp")["rev"]
    (sb, jb), = _calls(root, r, tmp_path, [("project/words", dict(body, use="fields", seen=ja["drops"]))])
    assert sb == 409 and {d["shot"] for d in jb["drops"]} == {"S02", "S03"}, jb
    assert PR.load(root, "lamp")["rev"] == rev
    (sc, jc), = _calls(root, r, tmp_path, [("project/words", dict(body, use="fields", seen=jb["drops"]))])
    assert sc == 200 and PR.load(root, "lamp")["rev"] == rev + 1, jc


def test_save_the_shot_asks_again_when_its_band_grew(tmp_path):
    root, r = _lamp(tmp_path, still=False)
    _accept(root, "S04")
    with pytest.raises(SR.NeedsChoice) as e:
        SR.save_shot(root, "lamp", r, "S01", {"lines": LINE("Anjana", "Come home.")})
    with pytest.raises(SR.NeedsChoice):
        SR.save_shot(root, "lamp", r, "S01", {"lines": LINE("Anjana", "Come home.")}, use="fields", seen=[])
    SR.save_shot(root, "lamp", r, "S01", {"lines": LINE("Anjana", "Come home.")}, use="fields", seen=e.value.drops)
    assert PR.load(root, "lamp")["shots"]["S01"]["lines"][0]["speaker"] == "Anjana"


def test_the_check_runs_off_the_event_loop(tmp_path, monkeypatch):
    # every listed shot is built twice for a check: on a long film that must not hold up ComfyUI's own server
    import threading
    root, r = _lamp(tmp_path, still=False)
    where = []
    real_guard, real_save = SR.guard, SR.save_shot
    monkeypatch.setattr(SR, "guard", lambda *a, **k: (where.append(threading.current_thread() is threading.main_thread()), real_guard(*a, **k))[1])
    monkeypatch.setattr(SR, "save_shot", lambda *a, **k: (where.append(threading.current_thread() is threading.main_thread()), real_save(*a, **k))[1])
    got = _calls(root, r, tmp_path, [("shot/join", {"name": "lamp", "id": "S02", "join": "motion"}),
                                     ("story/apply", {"name": "lamp", "text": ANOTHER}),
                                     ("shot/edit", {"name": "lamp", "id": "S01", "fields": {"action": "Kesari waits."}})])
    assert [s for s, _j in got] == [200, 200, 200], got
    assert where == [False, False, False]
