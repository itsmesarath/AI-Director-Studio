"""AI Director Studio: the audit of 2026-11-16, the faults in states, Next and shot runs. Pure, no ComfyUI, no GPU.
  core-1    a still that was not given every picture its shot uses (a close frame, a first frame, a blocking) stands once approved
  core-6    when every take of a shot is rejected, Next says to make another clip, not to review
  core-7    a Library picture the film does not need comes last in Next and is not counted as work left
  core-10   a preview is named without reading the picture, and two requests for one preview do not spoil it
  clips-2   a run with no seed gets a new one; a seed given as a number is used as it is
  clips-12  the clip's run card says when the still it starts from needs redoing"""
import asyncio
import os
import threading

import pytest
from PIL import Image

from ads import api as API
from ads import blocking as BL
from ads import compile as CP
from ads import links as LK
from ads import project as PR
from ads import runs as RUNS
from ads import shotruns as SR
from test_ads_m0 import _mini
from test_ads_m4 import Runner, _film, _png
from test_ads_sizes import _film as _light


def _approve_all(root, p, tmp_path):
    for i, iid in enumerate(p["library"]):
        PR.add_version(root, p, iid, _png(tmp_path / f"i{i}.png", (i * 40, 90, 90)), source="upload")
        PR.approve(p, iid, 1)


def _new_picture(root, name, tmp_path, item_id, colour):
    """A newer approved picture of a Library item -> the number of the one it replaces."""
    def go(p):
        was = p["library"][item_id]["approved"]
        v = PR.add_version(root, p, item_id, _png(tmp_path / f"{item_id}_{colour[0]}.png", colour), source="upload")
        PR.approve(p, item_id, v["n"])
        return was
    return RUNS.change(root, name, go)


def _made_still(root, name, runner, shot_id, **body):
    """One still made through the stand-in runner, collected and approved -> the project and the still."""
    asyncio.run(SR.start_still(root, name, runner, dict({"id": shot_id, "confirm": "GENERATE"}, **body)))
    runner.finish(f"p{runner.started}", colour=(10 * runner.started, 60, 90))
    n = RUNS.sync(root, name, runner)["arrived"][-1]["n"]
    RUNS.change(root, name, lambda q: PR.approve_still(q, shot_id, n))
    p = PR.load(root, name)
    return p, next(v for v in p["shots"][shot_id]["still"]["versions"] if v["n"] == n)


# ---------------------------------------------------------------- core-1
def test_a_close_still_stands_when_approved_and_goes_stale_only_with_what_it_was_given(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    # S05 is a medium close-up in the cave: the place goes in as words, so the engine is given Kesari and Anjana only
    assert SR.still_dry_run(root, "lamp", r, "S05")["plan"]["automatic"]
    assert [i["item"] for i in SR.still_dry_run(root, "lamp", r, "S05",collage=False)["plan"]["inputs"]] == ["CH_KESARI", "CH_ANJANA"]
    p, v = _made_still(root, "lamp", r, "S05",collage=False)
    uses = sorted(u["item"] for u in p["shots"]["S05"]["uses"])
    assert "PL_CAVE_NIGHT" in uses and v["inputs"] == {"items": {i: LK.approved_sha(p, i) for i in ("CH_KESARI", "CH_ANJANA")}, "uses": uses}
    st = LK.still_state(p, "S05")
    assert st["state"] == "approved" and st["reasons"] == []  # it used to read: Cave, night was added to this shot after this still was made
    assert LK.clip_state(p, "S05")["blocked_by"] == [] and not any(e["kind"] == "still" and e["id"] == "S05" for e in LK.next_list(p))
    # a newer picture of the place does not touch a still that never saw the place's picture
    _new_picture(root, "lamp", tmp_path, "PL_CAVE_NIGHT", (3, 3, 3))
    assert LK.still_state(PR.load(root, "lamp"), "S05")["state"] == "approved"
    # a newer picture of someone it was given does, and going back clears it
    was = _new_picture(root, "lamp", tmp_path, "CH_KESARI", (4, 4, 4))
    st = LK.still_state(PR.load(root, "lamp"), "S05")
    assert st["state"] == "needs_redoing" and st["reasons"] == ["Kesari's picture changed since this still was made"]
    RUNS.change(root, "lamp", lambda q: PR.approve(q, "CH_KESARI", was))
    p = PR.load(root, "lamp")
    assert LK.still_state(p, "S05")["state"] == "approved"
    # something added to the shot, or taken out of it, is judged from the shot's items, whether or not the engine was given them
    p["shots"]["S05"]["uses"].append({"item": "PL_FOREST_PATH_NIGHT", "role": "place"})
    assert LK.still_state(p, "S05")["reasons"] == ["Forest Path, night was added to this shot after this still was made"]
    p["shots"]["S05"]["uses"] = [u for u in p["shots"]["S05"]["uses"] if u["item"] not in ("PL_FOREST_PATH_NIGHT", "PL_CAVE_NIGHT")]
    assert LK.still_state(p, "S05")["reasons"] == ["Cave, night was taken out of this shot after this still was made"]
    p["shots"]["S05"]["uses"] = [u for u in p["shots"]["S05"]["uses"] if u["item"] != "CH_ANJANA"]
    assert "Anjana was taken out of this shot after this still was made" in LK.still_state(p, "S05")["reasons"]


def test_a_still_of_the_first_frame_is_not_marked_for_someone_who_comes_in_later(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)

    def later(q):  # the plan says Anjana alone is in the first frame of S05, a wide shot; Kesari comes in afterwards
        q["shots"]["S05"]["first"] = ["CH_ANJANA"]
        q["shots"]["S05"]["cuts"][0].update(size="WS", framing="WS", subject="Anjana", action="Anjana sits by the lamp on the ledge")
    RUNS.change(root, "lamp", later)
    r = Runner(str(tmp_path / "out"))
    p, v = _made_still(root, "lamp", r, "S05")
    assert sorted(v["inputs"]["items"]) == ["CH_ANJANA", "PL_CAVE_NIGHT"] and v["inputs"]["uses"] == ["CH_ANJANA", "CH_KESARI", "PL_CAVE_NIGHT"]
    assert LK.still_state(p, "S05")["state"] == "approved" and LK.clip_state(p, "S05")["ready"]  # it used to read: Kesari was added to this shot
    _new_picture(root, "lamp", tmp_path, "CH_KESARI", (5, 5, 5))  # he is not in the still
    assert LK.still_state(PR.load(root, "lamp"), "S05")["state"] == "approved"
    _new_picture(root, "lamp", tmp_path, "PL_CAVE_NIGHT", (6, 6, 6))  # the place is
    assert LK.still_state(PR.load(root, "lamp"), "S05")["reasons"] == ["Cave, night's picture changed since this still was made"]


def test_a_blocked_still_stands_when_approved(tmp_path):
    root, p = _light(tmp_path)
    BL.set_blocking(p, "S02", auto_it=True)  # an extreme close-up of the leaf: no place picture, the leaf alone on its canvas
    PR.save(root, p)
    r = Runner(str(tmp_path / "out"))
    p, v = _made_still(root, "light", r, "S02")
    assert list(v["inputs"]["items"]) == ["OB_LEAF"] and v["inputs"]["uses"] == ["OB_LEAF", "PL_HOLLOW_NIGHT"]
    assert LK.still_state(p, "S02")["state"] == "approved"
    _new_picture(root, "light", tmp_path, "PL_HOLLOW_NIGHT", (7, 7, 7))
    assert LK.still_state(PR.load(root, "light"), "S02")["state"] == "approved"
    _new_picture(root, "light", tmp_path, "OB_LEAF", (8, 8, 8))
    assert LK.still_state(PR.load(root, "light"), "S02")["reasons"] == ["The peepal leaf's picture changed since this still was made"]


def test_a_picture_swapped_in_for_a_composed_one_is_watched_and_not_read_as_taken_out(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)

    def compose(q):  # Kesari in the cave: a version in his folder, made from the place and from him, and the one S05 uses
        f = PR.add_follower(q, "CH_KESARI", "in the cave", "kneeling by the lamp")
        f["refs_plan"] = {"refs": ["PL_CAVE_NIGHT", "CH_KESARI"], "actions": {"CH_KESARI": "kneeling by the lamp"}, "change": ""}
        PR.add_version(root, q, f["id"], _png(tmp_path / "composed.png", (90, 20, 20)), source="upload")
        PR.approve(q, f["id"], 1)
        for u in q["shots"]["S05"]["uses"]:
            if u["item"] == "CH_KESARI":
                u["item"] = f["id"]
        return f["id"]
    fid = RUNS.change(root, "lamp", compose)
    r = Runner(str(tmp_path / "out"))
    p, v = _made_still(root, "lamp", r, "S05")
    assert "CH_KESARI" in v["inputs"]["items"] and fid not in v["inputs"]["items"] and fid in v["inputs"]["uses"]  # in a close frame his own picture goes in
    assert LK.still_state(p, "S05")["state"] == "approved"  # it used to read: Kesari was taken out of this shot
    _new_picture(root, "lamp", tmp_path, "CH_KESARI", (9, 9, 9))
    assert LK.still_state(PR.load(root, "lamp"), "S05")["reasons"] == ["Kesari's picture changed since this still was made"]


def test_a_still_recorded_before_the_shots_items_were_kept_and_one_of_your_own(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    _approve_all(root, p, tmp_path)
    # a record from before: the pictures the engine was given, and nothing about the shot's items
    PR.add_still(root, p, "S01", _png(tmp_path / "old.png", (9, 9, 9)), inputs={"items": {"CH_KESARI": LK.approved_sha(p, "CH_KESARI")}})
    PR.approve_still(p, "S01", 1)
    assert LK.still_state(p, "S01")["state"] == "approved"  # the cave is not read as added
    v = PR.add_version(root, p, "CH_KESARI", _png(tmp_path / "k2.png", (250, 250, 0)), source="upload")
    PR.approve(p, "CH_KESARI", v["n"])
    assert LK.still_state(p, "S01")["reasons"] == ["Kesari's picture changed since this still was made"]
    PR.save(root, p)
    # your own picture records the shot as it stands, both ways
    import base64
    raw = base64.b64encode(open(_png(tmp_path / "mine.png", (1, 200, 1)), "rb").read()).decode()
    up = SR.upload_still(root, "mini", "S01", "mine.png", raw)
    assert up["inputs"] == LK.still_inputs(PR.load(root, "mini"), "S01") and up["inputs"]["uses"] == ["CH_KESARI", "PL_CAVE"]
    p = RUNS.change(root, "mini", lambda q: PR.approve_still(q, "S01", up["n"])) and PR.load(root, "mini")
    assert LK.still_state(p, "S01")["state"] == "approved"
    PR.add_item(p, "OB_LAMP", "object", "Lamp")
    p["shots"]["S01"]["uses"].append({"item": "OB_LAMP", "role": "object"})
    assert "Lamp was added to this shot after this still was made" in LK.still_state(p, "S01")["reasons"]


# ---------------------------------------------------------------- core-6
def test_when_every_take_is_rejected_next_says_to_make_another_clip(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    _approve_all(root, p, tmp_path)
    PR.add_still(root, p, "S01", _png(tmp_path / "s1.png", (9, 9, 9)), inputs=LK.still_inputs(p, "S01"))
    PR.approve_still(p, "S01", 1)
    clip = lambda: next(e for e in LK.next_list(p) if e["kind"] == "clip" and e["id"] == "S01")
    PR.add_take(root, p, "S01", _png(tmp_path / "t1.mp4", (5, 5, 5)), inputs=LK.clip_inputs(p, "S01"), seed=7)
    assert LK.clip_state(p, "S01")["state"] == "draft" and clip()["label"] == "Review the takes for S01"
    PR.reject_take(p, "S01", 1)
    c = LK.clip_state(p, "S01")
    assert c["state"] == "missing" and c["rejected"] == 1 and c["ready"]
    assert (clip()["action"], clip()["label"], clip()["ready"]) == ("make", "Make another clip for S01", True)
    # a second take, not looked at yet, is there to review again
    PR.add_take(root, p, "S01", _png(tmp_path / "t2.mp4", (6, 6, 6)), inputs=LK.clip_inputs(p, "S01"), seed=8)
    assert LK.clip_state(p, "S01")["state"] == "draft" and "rejected" not in LK.clip_state(p, "S01") and clip()["action"] == "review"
    PR.reject_take(p, "S01", 2)
    assert clip()["label"] == "Make another clip for S01" and LK.clip_state(p, "S01")["rejected"] == 2
    # and it says what stands in the way, which a review never did
    v = PR.add_version(root, p, "CH_KESARI", _png(tmp_path / "k2.png", (250, 250, 0)), source="upload")
    PR.approve(p, "CH_KESARI", v["n"])
    assert (clip()["ready"], clip()["blocked_by"]) == (False, ["the still for S01 needs redoing"])
    PR.approve(p, "CH_KESARI", 1)
    PR.keep_take(p, "S01", 2)  # a rejected take can still be kept
    assert LK.clip_state(p, "S01")["state"] == "approved" and not any(e["kind"] == "clip" and e["id"] == "S01" for e in LK.next_list(p))
    assert LK.clip_state(p, "S02")["state"] == "missing" and "rejected" not in LK.clip_state(p, "S02")  # a shot with no take is not "another"
    assert next(e for e in LK.next_list(p) if e["id"] == "S02")["label"] == "Make the clip for S02"


# ---------------------------------------------------------------- core-7
def test_a_library_picture_no_shot_needs_comes_last_and_is_not_work_left(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    _approve_all(root, p, tmp_path)
    side = PR.add_follower(p, "PL_CAVE", "turned 58 right")  # a side view nobody has set a shot in, with a draft picture
    PR.add_version(root, p, side["id"], _png(tmp_path / "side.png", (1, 1, 1)), source="studio")
    assert LK.needed(p) == {"PL_CAVE", "CH_KESARI"}
    n = LK.next_list(p)
    assert n[0]["action"] == "sheet" and n[0]["id"] == "CH_KESARI"  # three-view sheets: test_ads_sheets3
    n = n[1:]
    assert [(e["kind"], e["id"]) for e in n] == [("still", "S01"), ("clip", "S01"), ("clip", "S02"), ("library", side["id"])]
    assert n[-1]["optional"] is True and n[-1]["label"] == "Choose a picture of Cave, turned 58 right" and not any("optional" in e for e in n[:-1])
    assert LK.first_ready(n)["label"] == "Make the still for S01"  # it used to be the side view, until that was approved
    assert LK.summary(p) == {"library": {"done": 2, "of": 2}, "stills": {"done": 0, "of": 1}, "clips": {"done": 0, "of": 2}, "left": 4, "sheets": {"left": 1}, "extra": {"done": 0, "of": 1}}  # Kesari's sheet is left too
    v = API.view(root, PR.save(root, p)["name"])
    assert v["first"]["id"] == "CH_KESARI" and v["first"]["action"] == "sheet" and v["summary"]["extra"] == {"done": 0, "of": 1} and v["states"]["library"][side["id"]]["state"] == "draft"  # it is still there, with its state
    # set a shot in the side view and it is needed again, before the stills
    p["shots"]["S01"]["uses"][0]["item"] = side["id"]
    n = LK.next_list(p)
    assert (n[0]["kind"], n[0]["id"]) == ("library", side["id"]) and "optional" not in n[0] and LK.first_ready(n)["id"] == side["id"]
    assert LK.needed(p) == {side["id"], "PL_CAVE", "CH_KESARI"}  # the base of a version a shot uses is needed: the version is made from it
    assert LK.summary(p)["library"] == {"done": 2, "of": 3} and LK.summary(p)["extra"] == {"done": 0, "of": 0} and LK.summary(p)["left"] == 5  # with Kesari's sheet


def test_what_the_film_needs_reaches_voice_cards_and_the_pictures_a_picture_is_made_from(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.add_item(p, "VO_KESARI", "voice", "Kesari")  # a voice card is found by the speaker's name: no shot uses it
    PR.add_item(p, "OB_LAMP", "object", "Lamp", description="a clay lamp")
    PR.add_item(p, "OB_ROPE", "object", "Rope", description="a coil of rope")
    PR.add_item(p, "OB_ZIB", "object", "Zib", description="a thing nobody uses")
    held = PR.add_follower(p, "CH_KESARI", "with the lamp", "holding the lamp")
    held["refs_plan"] = {"refs": ["PL_CAVE", "CH_KESARI", "OB_LAMP"], "actions": {"CH_KESARI": "holding the lamp"}, "change": ""}
    p["shots"]["S02"]["uses"] = [{"item": held["id"], "role": "person"}]
    PR.save(root, p)
    # a composed picture that is not made yet needs the pictures its plan names: the lamp is in no shot
    assert LK.needed(p) == {"PL_CAVE", "CH_KESARI", held["id"], "OB_LAMP", "VO_KESARI"}
    n = LK.next_list(p)
    assert {e["id"] for e in n if e.get("optional")} == {"OB_ROPE", "OB_ZIB"} and n[-2]["id"] == "OB_ROPE" and n[-1]["id"] == "OB_ZIB"
    assert any(e["label"] == "Describe the voice of Kesari" and "optional" not in e for e in n)
    # once it is made, what it was really made from is what it needs
    for i, iid in enumerate(("PL_CAVE", "CH_KESARI", "OB_ROPE")):
        PR.add_version(root, p, iid, _png(tmp_path / f"n{i}.png", (i * 40, 90, 90)), source="upload")
        PR.approve(p, iid, 1)
    v = PR.add_version(root, p, held["id"], _png(tmp_path / "held.png", (200, 10, 10)), source="studio")
    v["inputs"] = {"items": {iid: LK.approved_sha(p, iid) for iid in ("PL_CAVE", "CH_KESARI", "OB_ROPE")}}
    PR.approve(p, held["id"], 1)
    assert LK.needed(p) == {"PL_CAVE", "CH_KESARI", held["id"], "OB_ROPE", "VO_KESARI"}
    s = LK.summary(p)
    assert s["library"] == {"done": 4, "of": 5} and s["extra"] == {"done": 0, "of": 2}


def test_a_library_made_before_any_shot_is_all_needed_and_an_extra_is_offered_when_nothing_else_is_ready(tmp_path):
    root = str(tmp_path)
    p = PR.new("early")
    PR.add_item(p, "PL_CAVE", "place", "Cave", description="a rock cave")
    PR.add_item(p, "CH_KESARI", "person", "Kesari")
    assert LK.needed(p) == {"PL_CAVE", "CH_KESARI"}
    n = LK.next_list(p)
    assert [e["id"] for e in n] == ["PL_CAVE", "CH_KESARI"] and not any("optional" in e for e in n) and LK.first_ready(n)["id"] == "PL_CAVE"
    assert LK.summary(p) == {"library": {"done": 0, "of": 2}, "stills": {"done": 0, "of": 0}, "clips": {"done": 0, "of": 0}, "left": 2, "extra": {"done": 0, "of": 0}}
    # a film with every still and clip done, and one Library entry no shot uses: it is all that is left to offer, so Next offers it
    p = _mini()
    PR.save(root, p)
    PR.add_item(p, "OB_ZIB", "object", "Zib")
    for iid in ("PL_CAVE", "CH_KESARI"):
        PR.add_version(root, p, iid, _png(tmp_path / f"{iid}.png", (len(iid), 9, 9)), source="upload")
    PR.approve(p, "PL_CAVE", 1)
    PR.approve(p, "CH_KESARI", 1)
    for sid in ("S01", "S02"):
        PR.add_still(root, p, sid, _png(tmp_path / f"{sid}.png", (len(sid), 1, ord(sid[-1]))), inputs=LK.still_inputs(p, sid))
        PR.approve_still(p, sid, 1)
        PR.add_take(root, p, sid, _png(tmp_path / f"{sid}.mp4", (ord(sid[-1]), 2, 2)), inputs=LK.clip_inputs(p, sid), seed=1, carry={"from": "S01", "frames": 22} if sid == "S02" else None)
        PR.keep_take(p, sid, 1)
    n = LK.next_list(p)
    assert [e["id"] for e in n] == ["CH_KESARI", "OB_ZIB"] and n[0]["action"] == "sheet" and LK.first_ready(n)["id"] == "CH_KESARI"  # Kesari's three-view sheet is work left
    PR.set_sheets(p, False)  # with the film setting off, the sheet is made by its own press only
    n = LK.next_list(p)
    assert [e["id"] for e in n] == ["OB_ZIB"] and n[0]["optional"] and LK.first_ready(n)["id"] == "OB_ZIB"
    assert LK.summary(p)["left"] == 0 and LK.summary(p)["extra"] == {"done": 0, "of": 1}  # the film is finished; the extra is not work left


# ---------------------------------------------------------------- core-10
def _one(root, tmp_path):
    p = API.create(root, "film", title="Film")
    PR.add_item(p, "PL_CAVE", "place", "Cave")
    PR.add_version(root, p, "PL_CAVE", _png(tmp_path / "cave.png", (30, 60, 90), size=(720, 1280)), source="upload")
    PR.save(root, p)
    return p["library"]["PL_CAVE"]["versions"][0]["file"]


def test_a_preview_is_found_without_reading_the_picture(tmp_path, monkeypatch):
    root = str(tmp_path / "projects")
    rel = _one(root, tmp_path)
    monkeypatch.setattr(PR, "sha256_file", lambda path: (_ for _ in ()).throw(AssertionError("a preview must not hash the picture")))
    t = API.thumb_path(root, "film", rel, 168)
    with Image.open(t) as im:
        assert im.size[0] == 240 and im.format == "JPEG"
    with monkeypatch.context() as m:
        m.setattr(Image, "open", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a preview that exists is not made again")))
        assert API.thumb_path(root, "film", rel, 168) == t and API.thumb_path(root, "film", rel.replace("/", "\\"), 200) == t
    assert API.thumb_path(root, "film", rel, 400) != t  # another width is another preview
    d = os.path.dirname(t)
    assert d.endswith(os.path.join("cache", "thumbs")) and sorted(f.split("_")[1] for f in os.listdir(d)) == ["240.jpg", "480.jpg"]  # and no temporary file is left
    # a file of the same name with other contents gets a preview of its own
    src = API.media_path(root, "film", rel)
    Image.new("RGB", (300, 300), (200, 0, 0)).save(src, format="PNG")
    t2 = API.thumb_path(root, "film", rel, 168)
    with Image.open(t2) as im:
        assert t2 != t and im.size == (240, 240)
    for bad in ("../project.json", "media/../project.json", "media/library/nope.png"):
        with pytest.raises(FileNotFoundError):
            API.thumb_path(root, "film", bad, 240)


def test_two_requests_for_one_preview_do_not_spoil_it(tmp_path, monkeypatch):
    root = str(tmp_path / "projects")
    rel = _one(root, tmp_path)
    got, errors = [], []

    def ask():
        try:
            got.append(API.thumb_path(root, "film", rel, 480))
        except Exception as e:  # pragma: no cover - the test fails on it below
            errors.append(e)
    threads = [threading.Thread(target=ask) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors and len(set(got)) == 1 and len(got) == 8
    with Image.open(got[0]) as im:
        im.load()  # whole, not half of one file and half of another
        assert im.size[0] == 480
    assert os.listdir(os.path.dirname(got[0])) == [os.path.basename(got[0])]
    # the other request put its preview in place first and holds it open: this one's rename fails, and theirs is used
    real = os.replace

    def lost(src, dst):
        real(src, dst)
        raise PermissionError("in use")
    monkeypatch.setattr(API.os, "replace", lost)
    t = API.thumb_path(root, "film", rel, 96)
    assert os.path.isfile(t) and t.endswith("_96.jpg")
    # a rename that fails with no preview there is a real error, and leaves nothing behind
    monkeypatch.setattr(API.os, "replace", lambda src, dst: (_ for _ in ()).throw(PermissionError("no")))
    with pytest.raises(PermissionError):
        API.thumb_path(root, "film", rel, 960)
    assert sorted(f.split("_")[1] for f in os.listdir(os.path.dirname(t))) == ["480.jpg", "96.jpg"]


# ---------------------------------------------------------------- clips-2
def test_a_seed_is_picked_when_none_is_given_and_used_as_it_is_when_one_is():
    for none in ({}, {"seed": None}, {"seed": ""}, {"seed": "  "}):
        picked = {SR.seed_for(none) for _ in range(12)}
        assert all(isinstance(s, int) and 1 <= s <= 2147483647 for s in picked) and len(picked) > 1  # a new one each run
    assert [SR.seed_for({"seed": s}) for s in (1, 7, "7", " 42 ", 0, "0", 9.0, 2147483648)] == [1, 7, 7, 42, 0, 0, 9, 2147483648]
    for bad in ("abc", -1, 1.5, True, [3], 2 ** 64):
        with pytest.raises(ValueError, match="The seed has to be a whole number"):
            SR.seed_for({"seed": bad})


def test_a_take_made_again_gets_another_seed_and_a_given_seed_repeats(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    card = SR.still_dry_run(root, "lamp", r, "S02")
    assert card["seed"] is None and card["seed_note"] == "A new seed is picked when the run starts, so this still will not repeat an earlier one."
    # stills: two presses with nothing changed are two different runs
    p, a = _made_still(root, "lamp", r, "S02")
    p, b = _made_still(root, "lamp", r, "S02")
    sa, sb = r.jobs["p1"]["job"]["seed"], r.jobs["p2"]["job"]["seed"]
    assert sa != sb and 1 <= sa <= 2147483647 and 1 <= sb <= 2147483647 and (a["provenance"]["seed"], b["provenance"]["seed"]) == (sa, sb)
    p, c = _made_still(root, "lamp", r, "S02", seed=sa)  # asked for on purpose: the same seed again
    assert r.jobs["p3"]["job"]["seed"] == sa == c["provenance"]["seed"]
    card = SR.still_dry_run(root, "lamp", r, "S02", seed=sa)
    assert card["seed"] == sa and card["seed_note"] == (f"Seed {sa}, as asked. Version 3 of this still was made with seed {sa}: with the same wording and the same pictures, the picture would be the same.")
    assert SR.still_dry_run(root, "lamp", r, "S02", seed=sb + 1 if sb + 1 != sa else sb + 2)["seed_note"].endswith("as asked.")
    # clips: the same
    card = SR.clip_dry_run(root, "lamp", r, "S02")
    assert card["seed"] is None and card["seed_note"] == "A new seed is picked when the run starts, so this take will not repeat an earlier one."
    runs = [asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE"})) for _ in range(2)]
    assert runs[0]["seed"] != runs[1]["seed"] and all(1 <= x["seed"] <= 2147483647 for x in runs) and r.jobs["p4"]["job"]["seed"] == runs[0]["seed"]
    r.finish("p4")
    r.finish("p5", colour=(1, 2, 3))
    RUNS.sync(root, "lamp", r)
    takes = PR.load(root, "lamp")["shots"]["S02"]["takes"]
    assert [t["seed"] for t in takes] == [runs[0]["seed"], runs[1]["seed"]]  # the take keeps the seed its run had
    again = asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE", "seed": runs[1]["seed"], "quality": "preview"}))
    assert again["seed"] == runs[1]["seed"]
    card = SR.clip_dry_run(root, "lamp", r, "S02", seed=str(runs[1]["seed"]))
    assert card["seed"] == runs[1]["seed"] and card["seed_note"] == (f"Seed {card['seed']}, as asked. Take 2 was made with seed {card['seed']} at this quality: "
                                                                     "with the same wording and the same first frame, the clip would be the same.")
    assert SR.clip_dry_run(root, "lamp", r, "S02", quality="final", seed=runs[1]["seed"])["seed_note"] == f"Seed {runs[1]['seed']}, as asked."  # another quality is another clip
    with pytest.raises(ValueError, match="whole number"):
        asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE", "seed": "lucky"}))
    with pytest.raises(PermissionError):  # a seed is not a confirm: nothing starts without the word
        asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "seed": 5}))
    assert r.started == 6


# ---------------------------------------------------------------- clips-12
def test_the_clips_run_card_says_when_its_still_needs_redoing(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    _made_still(root, "lamp", r, "S02")  # a wide shot: the place's picture is in the still
    card = SR.clip_dry_run(root, "lamp", r, "S02")
    assert not card["blocked"] and not any("needs redoing" in n for n in card["notes"])
    _new_picture(root, "lamp", tmp_path, "PL_FOREST_PATH_NIGHT", (2, 2, 2))
    card = SR.clip_dry_run(root, "lamp", r, "S02")
    assert card["notes"][0] == ("The still needs redoing: Forest Path, night's picture changed since this still was made. "
                                "This clip would start from the still as it is now.")
    assert card["blocked"] == "" and card["still"]["n"] == 1  # said, not refused: the clip can still be made from the still on a press
    run = asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE", "seed": 4}))
    assert run["seed"] == 4 and r.started == 2
