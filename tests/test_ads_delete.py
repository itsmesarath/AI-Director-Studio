"""AI Director Studio: deleting projects, Library items, pictures, scenes, shots, takes and stills, with a bin they can be
restored from (ads/trash.py). Every delete is a press with a confirm word; only Empty the bin removes files for good.
No engine runs anywhere, and the old app's projects are never reached."""
import asyncio
import copy
import hashlib
import json
import os

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from ads import api as API
from ads import links as LK
from ads import project as PR
from ads import runlog as RL
from ads import runs as RUNS
from ads import trash as BIN
from ads import web_routes as WR


def _png(path, colour, size=(32, 48)):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    Image.new("RGB", size, colour).save(str(path), format="PNG")
    return str(path)


def _film(root, tmp_path, name="bin"):
    """Two scenes: S01 and S02 (carries on from S01) in scene 1, S03 in scene 2. Kesari has a follower (festival dress);
    Mira is in S01 and S02 with a blocking box in S01. Every picture approved; stills approved; a kept take for S01 and S02."""
    p = PR.new(name)
    PR.add_item(p, "PL_CAVE", "place", "Cave", place="CAVE")
    PR.add_item(p, "CH_KESARI", "person", "Kesari")
    PR.add_item(p, "CH_MIRA", "person", "Mira")
    PR.add_follower(p, "CH_MIRA", "festival dress", "a red dress")
    p["text"]["places"]["CAVE"] = "A low cave with a lamp."
    PR.add_scene(p, "1", title="The cave", place="CAVE", light="NIGHT")
    PR.add_scene(p, "2", title="The hill", place="HILL", light="DAWN")
    cut = lambda a: [{"start": 0, "end": 5, "size": "MS", "framing": "MS", "camera": "static", "subject": "Kesari", "action": a}]
    both = [{"item": "PL_CAVE", "role": "place"}, {"item": "CH_KESARI", "role": "person"}, {"item": "CH_MIRA", "role": "person"}]
    PR.add_shot(p, "S01", "1", length_s=5, uses=[dict(u) for u in both], cuts=cut("Kesari walks in"), first=["CH_KESARI", "CH_MIRA"],
                blocking={"size": "MS", "boxes": {"CH_KESARI": {"x": 0.3, "y": 0.9, "h": 0.6}, "CH_MIRA": {"x": 0.7, "y": 0.9, "h": 0.5}}},
                looks={"CH_MIRA": "at Kesari"})
    PR.add_shot(p, "S02", "1", length_s=5, uses=[dict(u) for u in both], join="motion", cuts=cut("Kesari kneels"))
    PR.add_shot(p, "S03", "2", length_s=5, uses=[{"item": "CH_KESARI", "role": "person"}], cuts=cut("Kesari on the hill"))
    for i, iid in enumerate(list(p["library"])):
        PR.add_version(root, p, iid, _png(tmp_path / "src" / f"{iid}.png", (40 * i, 80, 120)), source="upload")
        PR.approve(p, iid, 1)
    for sid in p["shots"]:
        if LK.still_needed(p, sid):
            PR.add_still(root, p, sid, _png(tmp_path / "src" / f"{sid}.png", (9, 9, ord(sid[-1]))), inputs=LK.still_inputs(p, sid))
            PR.approve_still(p, sid, 1)
    for sid in ("S01", "S02"):
        t = PR.add_take(root, p, sid, _png(tmp_path / "src" / f"{sid}_t.mp4", (3, 2, ord(sid[-1]))), inputs=LK.clip_inputs(p, sid), seed=1)
        t.update(frames=124, width=32, height=48, audio=True)
        PR.keep_take(p, sid, t["n"])
    PR.save(root, p)
    return PR.load(root, name)


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _files(root, name):
    d = PR.folder(root, name)
    out = {}
    for top, _dirs, names in os.walk(os.path.join(d, "media")):
        for n in names:
            full = os.path.join(top, n)
            out[os.path.relpath(full, d).replace(os.sep, "/")] = _sha(full)
    return out


def _same(a, b):
    """Two projects that hold the same film, written the same way (the order of every list and every dict's keys, which
    the Next list and the prompts read): everything but the revision, the time of saving and the bin's ids."""
    strip = lambda p: {k: v for k, v in p.items() if k not in ("rev", "updated", "made_with", "binned")}
    return json.dumps(strip(a)) == json.dumps(strip(b))


# ---------------------------------------------------------------- a Library item
def test_deleting_an_item_takes_its_folder_and_every_reference_and_restore_puts_back_the_same_film_and_files(tmp_path):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    files0 = _files(root, "bin")
    assert LK.still_state(p0, "S01")["state"] == "approved"
    r = BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    assert r["label"] == "Mira and 1 more" and r["files"] == 2
    p = PR.load(root, "bin")
    assert "CH_MIRA" not in p["library"] and "CH_MIRA_FESTIVAL_DRESS" not in p["library"]
    assert all(u["item"] != "CH_MIRA" for sh in p["shots"].values() for u in sh["uses"])
    assert p["shots"]["S01"]["first"] == ["CH_KESARI"] and list(p["shots"]["S01"]["blocking"]["boxes"]) == ["CH_KESARI"]
    assert "CH_MIRA" not in p["shots"]["S01"].get("looks", {})
    assert set(PR.binned(p, "items")) == {"CH_MIRA", "CH_MIRA_FESTIVAL_DRESS"}
    # the stills made with her read Needs redoing, by links' own reason
    st = LK.still_state(p, "S01")
    assert st["state"] == "needs_redoing" and any("Mira was taken out of this shot" in x for x in st["reasons"])
    assert not os.path.exists(os.path.join(PR.folder(root, "bin"), "media", "library", "CH_MIRA"))  # the empty folder is gone too
    entry = BIN.list_bin(root, "bin")["entries"][0]
    assert entry["restorable"] and entry["kind"] == "item" and entry["files"] == 2
    log = [json.loads(x) for x in open(os.path.join(PR.folder(root, "bin"), "runs.jsonl"), encoding="utf-8")]
    assert log[-1]["ev"] == "bin" and log[-1]["action"] == "delete" and RL.read(root, "bin") == []  # not a run
    back = BIN.restore(root, "bin", entry["entry"])
    assert back["restored"] == "Mira and 1 more" and not back["skipped"]
    p2 = PR.load(root, "bin")
    assert _same(p0, p2) and _files(root, "bin") == files0
    assert LK.still_state(p2, "S01")["state"] == "approved" and not BIN.list_bin(root, "bin")["entries"]
    assert not PR.binned(p2, "items")


def test_a_place_takes_its_shared_words_only_when_no_other_place_uses_them(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    BIN.delete_item(root, "bin", "PL_CAVE", "BIN")
    assert "CAVE" not in PR.load(root, "bin")["text"]["places"]
    BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    assert PR.load(root, "bin")["text"]["places"]["CAVE"] == "A low cave with a lamp."


# ---------------------------------------------------------------- one picture
def test_the_approved_picture_is_refused_without_its_own_confirm_and_never_while_locked(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_version(root, p, "CH_KESARI", _png(tmp_path / "src" / "k2.png", (1, 200, 3)), source="upload")
    PR.lock(p, "CH_KESARI", True)
    PR.save(root, p)
    with pytest.raises(ValueError, match="locked on version 1"):
        BIN.delete_version(root, "bin", "CH_KESARI", 1, "BIN", accept_none=True)
    RUNS.change(root, "bin", lambda q: PR.lock(q, "CH_KESARI", False))
    with pytest.raises(ValueError, match="approved picture"):
        BIN.delete_version(root, "bin", "CH_KESARI", 1, "BIN")
    assert BIN.preview(root, "bin", "version", id="CH_KESARI", n="1")["flags"] == {"approved": True}
    BIN.delete_version(root, "bin", "CH_KESARI", 2, "BIN")  # a draft goes without asking twice
    BIN.delete_version(root, "bin", "CH_KESARI", 1, "BIN", accept_none=True)
    q = PR.load(root, "bin")
    assert q["library"]["CH_KESARI"]["approved"] is None and not q["library"]["CH_KESARI"]["versions"]
    assert LK.still_state(q, "S03")["state"] != "approved"
    # a new picture does not take a number that is in the bin
    v = PR.add_version(root, q, "CH_KESARI", _png(tmp_path / "src" / "k3.png", (5, 5, 5)), source="upload")
    assert v["n"] == 3
    PR.save(root, q)
    for e in BIN.list_bin(root, "bin")["entries"]:  # newest first: version 1, then version 2
        BIN.restore(root, "bin", e["entry"])
    k = PR.load(root, "bin")["library"]["CH_KESARI"]
    assert [v["n"] for v in k["versions"]] == [1, 2, 3] and k["approved"] == 1  # the slot was empty: approved again


def test_a_restored_picture_comes_back_as_a_draft_when_another_is_approved_now(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_version(root, p, "CH_KESARI", _png(tmp_path / "src" / "k2.png", (1, 200, 3)), source="upload")
    PR.save(root, p)
    BIN.delete_version(root, "bin", "CH_KESARI", 1, "BIN", accept_none=True)
    RUNS.change(root, "bin", lambda q: PR.approve(q, "CH_KESARI", 2))
    r = BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    k = PR.load(root, "bin")["library"]["CH_KESARI"]
    assert k["approved"] == 2 and k["versions"][0]["status"] == "draft" and "comes back as a draft" in r["note"]


# ---------------------------------------------------------------- scenes and shots
def test_a_scene_goes_with_its_shots_files_and_colour_and_comes_back_in_its_place(tmp_path):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    RUNS.change(root, "bin", lambda q: q.setdefault("cut", {}).setdefault("colour", {}).update({"1": {"on": True, "ref": "S01", "strength": 0.5}}))
    p0, files0 = PR.load(root, "bin"), _files(root, "bin")
    pre = BIN.preview(root, "bin", "scene", scene="1")
    assert pre["label"] == "Scene 1 and its 2 shots" and pre["affected"]["shots"] == ["S01", "S02"] and pre["files"] == 3  # S01's still, two takes (S02 carries on: no still)
    BIN.delete_scene(root, "bin", "1", "BIN")
    p = PR.load(root, "bin")
    assert [sc["id"] for sc in p["scenes"]] == ["2"] and list(p["shots"]) == ["S03"] and "1" not in p["cut"]["colour"]
    assert not any(k.startswith(("media/stills/S01", "media/takes/S01", "media/takes/S02")) for k in _files(root, "bin"))
    assert PR.next_shot_id(p) == "S04"  # S01 and S02 are in the bin: their ids are not handed out again
    BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    assert _same(p0, PR.load(root, "bin")) and _files(root, "bin") == files0


def test_a_shot_says_who_carries_on_from_it_and_a_shot_whose_scene_is_gone_waits_for_its_scene(tmp_path):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    pre = BIN.preview(root, "bin", "shot", id="S01")
    assert pre["notes"] == ["S02 carries on from S01's clip: it will need redoing"]
    BIN.delete_shot(root, "bin", "S01", "BIN")
    p = PR.load(root, "bin")
    assert p["scenes"][0]["shots"] == ["S02"] and p["shots"]["S02"]["join"] == "motion"  # the join is not touched
    BIN.delete_shot(root, "bin", "S02", "BIN")
    assert PR.load(root, "bin")["scenes"][0]["shots"] == []  # an empty scene stays
    BIN.delete_scene(root, "bin", "1", "BIN")
    entries = BIN.list_bin(root, "bin")["entries"]  # newest first: the scene, S02, S01
    assert [e["kind"] for e in entries] == ["scene", "shot", "shot"]
    assert not entries[1]["restorable"] and "Restore scene 1 first" in entries[1]["why_not"]
    with pytest.raises(ValueError, match="Restore scene 1 first"):
        BIN.restore(root, "bin", entries[2]["entry"])
    for e in entries:
        BIN.restore(root, "bin", e["entry"])
    assert _same(p0, PR.load(root, "bin"))


def test_a_shot_is_not_deleted_while_its_still_or_clip_is_being_made(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    RL.start(root, "bin", "clip", {"kind": "clip", "id": "S03"}, "h3")
    with pytest.raises(ValueError, match="being made"):
        BIN.delete_shot(root, "bin", "S03", "BIN")
    with pytest.raises(ValueError, match="being made"):
        BIN.delete_item(root, "bin", "CH_KESARI", "BIN")  # S03 uses Kesari
    with pytest.raises(ValueError, match="A run is out"):
        BIN.delete_project(root, "bin", "DELETE")
    BIN.delete_shot(root, "bin", "S01", "BIN")  # another shot is not held up
    assert os.path.isdir(PR.folder(root, "bin"))


# ---------------------------------------------------------------- takes and stills
def test_the_kept_take_needs_its_own_confirm_and_comes_back_kept_with_its_trim(tmp_path):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    RUNS.change(root, "bin", lambda q: q["shots"]["S01"].update(trim={"take": 1, "in": 2, "out": 100}))
    p0 = PR.load(root, "bin")
    with pytest.raises(ValueError, match="kept take"):
        BIN.delete_take(root, "bin", "S01", 1, "BIN")
    pre = BIN.preview(root, "bin", "take", id="S01", n="1")
    assert pre["flags"] == {"kept": True} and pre["notes"] == ["S02 carries on from S01's clip: it will need redoing"]
    BIN.delete_take(root, "bin", "S01", 1, "BIN", unkeep=True)
    p = PR.load(root, "bin")
    assert p["shots"]["S01"]["kept"] is None and "trim" not in p["shots"]["S01"] and not p["shots"]["S01"]["takes"]
    assert LK.clip_state(p, "S01")["state"] == "missing"
    BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    assert _same(p0, PR.load(root, "bin"))


def test_a_still_and_the_numbers_in_the_bin(tmp_path):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    with pytest.raises(ValueError, match="approved still"):
        BIN.delete_still(root, "bin", "S01", 1, "BIN")
    BIN.delete_still(root, "bin", "S01", 1, "BIN", unapprove=True)
    p = PR.load(root, "bin")
    assert p["shots"]["S01"]["still"] == {"versions": [], "approved": None}
    v = PR.add_still(root, p, "S01", _png(tmp_path / "src" / "s2.png", (7, 7, 7)), inputs=LK.still_inputs(p, "S01"))
    assert v["n"] == 2  # still 1 is in the bin
    t = PR.add_take(root, p, "S03", _png(tmp_path / "src" / "t.mp4", (7, 7, 8)), inputs={})
    assert t["n"] == 1


# ---------------------------------------------------------------- the confirm, failures, shared files
def test_nothing_moves_without_the_confirm_word(tmp_path):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    files0 = _files(root, "bin")
    for bad in (None, "", "bin", "DELETE", True):
        with pytest.raises(ValueError, match="Move to the bin"):
            BIN.delete_item(root, "bin", "CH_MIRA", bad)
    with pytest.raises(ValueError, match="Type DELETE"):
        BIN.delete_project(root, "bin", "BIN")
    with pytest.raises(ValueError, match="Type EMPTY"):
        BIN.empty(root, "bin", [], "BIN")
    assert PR.load(root, "bin")["rev"] == p0["rev"] and _files(root, "bin") == files0
    assert not os.path.exists(BIN.project_bin(root, "bin"))


def test_a_save_that_fails_moves_every_file_back_and_leaves_no_entry(tmp_path, monkeypatch):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    files0 = _files(root, "bin")

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(PR, "save", boom)
    with pytest.raises(OSError):
        BIN.delete_scene(root, "bin", "1", "BIN")
    monkeypatch.undo()
    assert _files(root, "bin") == files0 and PR.load(root, "bin")["rev"] == p0["rev"]
    assert not os.listdir(BIN.project_bin(root, "bin"))


def test_a_file_something_else_still_names_is_not_moved(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    shared = p["library"]["CH_MIRA"]["versions"][0]["file"]
    p["library"]["CH_KESARI"]["versions"].append(dict(p["library"]["CH_MIRA"]["versions"][0], n=2))  # Kesari's version 2 is the same file
    PR.save(root, p)
    r = BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    e = BIN.list_bin(root, "bin")["entries"][0]
    assert r["files"] == 1 and os.path.isfile(os.path.join(PR.folder(root, "bin"), shared))
    rec = json.load(open(os.path.join(BIN.project_bin(root, "bin"), e["entry"], "entry.json"), encoding="utf-8"))
    assert rec["kept_shared"] == [shared]
    BIN.restore(root, "bin", e["entry"])


def test_a_delete_that_stopped_part_way_is_put_back(tmp_path, monkeypatch):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    files0 = _files(root, "bin")
    real = BIN._unmove
    monkeypatch.setattr(BIN, "_unmove", lambda done: None)  # as if the power went: the files moved, the save never came
    monkeypatch.setattr(BIN, "_rmtree", lambda d, base: None)
    monkeypatch.setattr(PR, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("power")))
    with pytest.raises(OSError):
        BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    monkeypatch.undo()
    e = BIN.list_bin(root, "bin")["entries"][0]
    assert e["state"] == "partial" and not e["restorable"] and "stopped part way" in e["why_not"]
    with pytest.raises(ValueError, match="Put back"):
        BIN.restore(root, "bin", e["entry"])
    with pytest.raises(ValueError, match="Nothing was removed"):
        BIN.empty(root, "bin", [e["entry"]], "EMPTY")  # a partial entry is never emptied
    BIN.put_back(root, "bin", e["entry"])
    assert _files(root, "bin") == files0 and not BIN.list_bin(root, "bin")["entries"] and real


# ---------------------------------------------------------------- emptying
def test_emptying_needs_the_word_and_the_list_that_was_shown_and_frees_the_ids(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    first = [e["entry"] for e in BIN.list_bin(root, "bin")["entries"]]
    BIN.delete_shot(root, "bin", "S03", "BIN")
    with pytest.raises(ValueError, match="changed since you opened it"):
        BIN.empty(root, "bin", first, "EMPTY")
    for bad in ("empty", "BIN", None):
        with pytest.raises(ValueError, match="Type EMPTY"):
            BIN.empty(root, "bin", first, bad)
    now = [e["entry"] for e in BIN.list_bin(root, "bin")["entries"]]
    r = BIN.empty(root, "bin", now, "EMPTY")
    assert r["emptied"] == 2 and r["bytes"] > 0 and not os.listdir(BIN.project_bin(root, "bin"))
    p = PR.load(root, "bin")
    assert not p.get("binned") and RUNS.new_item(p, "person", "Mira")["id"] == "CH_MIRA"
    log = [json.loads(x) for x in open(os.path.join(PR.folder(root, "bin"), "runs.jsonl"), encoding="utf-8")]
    assert log[-1]["action"] == "empty" and sorted(log[-1]["entries"]) == sorted(now)


def test_new_ids_skip_what_is_in_the_bin(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    BIN.delete_shot(root, "bin", "S03", "BIN")
    p = PR.load(root, "bin")
    assert RUNS.new_item(p, "person", "Mira")["id"] == "CH_MIRA_2"
    assert PR.next_shot_id(p) == "S04"
    PR.add_item(p, "CH_ANU", "person", "Anu")
    PR.add_follower(p, "CH_ANU", "festival dress")
    assert "CH_ANU_FESTIVAL_DRESS" in p["library"]


# ---------------------------------------------------------------- a whole project
def test_a_whole_project_goes_to_the_studios_bin_in_one_move_and_comes_back(tmp_path):
    root = str(tmp_path / "studio" / "projects")
    p0 = _film(root, tmp_path)
    files0 = _files(root, "bin")
    r = BIN.delete_project(root, "bin", "DELETE")
    assert not os.path.exists(PR.folder(root, "bin")) and r["bytes"] > 0
    sb = BIN.list_studio_bin(root)["entries"]
    assert len(sb) == 1 and sb[0]["restorable"] and sb[0]["counts"] == {"shots": 3, "pictures": 4, "clips": 2}
    assert os.path.isdir(os.path.join(str(tmp_path / "studio"), "bin", sb[0]["entry"], "project"))
    assert [x["name"] for x in PR.list_projects(root)] == []
    # a new film of the same name: the old one cannot come back over it
    API.create(root, "bin")
    assert not BIN.list_studio_bin(root)["entries"][0]["restorable"]
    with pytest.raises(FileExistsError):
        BIN.restore_project(root, sb[0]["entry"])
    BIN.delete_project(root, "bin", "DELETE")
    entries = BIN.list_studio_bin(root)["entries"]
    old = next(e for e in entries if e["entry"] == sb[0]["entry"])
    BIN.restore_project(root, old["entry"])
    assert _same(p0, PR.load(root, "bin")) and _files(root, "bin") == files0
    left = [e["entry"] for e in BIN.list_studio_bin(root)["entries"]]
    with pytest.raises(ValueError, match="changed since"):
        BIN.empty_studio(root, [], "EMPTY")
    assert BIN.empty_studio(root, left, "EMPTY")["emptied"] == 1 and not BIN.list_studio_bin(root)["entries"]
    log = [json.loads(x) for x in open(os.path.join(str(tmp_path / "studio"), "studio_bin.jsonl"), encoding="utf-8")]
    assert [x["action"] for x in log] == ["delete", "delete", "restore", "empty"]


def test_only_the_studios_own_folders_are_ever_touched(tmp_path):
    """The old app's projects folder (with a hanuman file) sits beside; nothing reaches it, and no name leads out."""
    studio = tmp_path / "user" / "default"
    root = str(studio / "ai_director_studio" / "projects")
    old = studio / "continuity_studio"
    os.makedirs(old)
    (old / "hanuman_ep01.json").write_bytes(b'{"schema": "continuity_studio/1", "shots": []}')
    before = _sha(str(old / "hanuman_ep01.json"))
    _film(root, tmp_path)
    for bad in ("../continuity_studio", "..", "C:/x", "hanuman_ep01.json"):
        with pytest.raises((ValueError, FileNotFoundError)):
            BIN.delete_project(root, bad, "DELETE")
    for bad in ("../x", "20261120_101010_item_x_00g0", "..\\..\\continuity_studio"):
        with pytest.raises((ValueError, FileNotFoundError)):
            BIN.restore(root, "bin", bad)
        with pytest.raises((ValueError, FileNotFoundError)):
            BIN.restore_project(root, bad)
    os.makedirs(os.path.join(root, "notafilm"))  # a folder that is not a Studio project is never moved
    with pytest.raises(FileNotFoundError):
        BIN.delete_project(root, "notafilm", "DELETE")
    BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    BIN.delete_project(root, "bin", "DELETE")
    BIN.empty_studio(root, [e["entry"] for e in BIN.list_studio_bin(root)["entries"]], "EMPTY")
    assert os.listdir(old) == ["hanuman_ep01.json"] and _sha(str(old / "hanuman_ep01.json")) == before
    assert os.path.isdir(os.path.join(root, "notafilm"))


def test_a_copy_leaves_the_bin_behind(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    API.copy_project(root, "bin", "bin2")
    assert not os.path.exists(BIN.project_bin(root, "bin2")) and not PR.load(root, "bin2").get("binned")


# ---------------------------------------------------------------- the routes
def _app(tmp_path, root):
    routes = web.RouteTableDef()
    WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None})
    app = web.Application()
    app.add_routes(routes)
    return app


def test_the_routes_need_the_confirm_and_say_what_is_in_the_bin(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)

    async def go():
        async with TestClient(TestServer(_app(tmp_path, root))) as cl:
            post = lambda path, body: cl.post("/ads/api/" + path, json=body)
            r = await post("bin/item", {"name": "bin", "id": "CH_MIRA"})
            assert r.status == 400 and "Move to the bin" in (await r.json())["error"]
            r = await cl.get("/ads/api/bin/preview?name=bin&kind=item&id=CH_MIRA")
            j = await r.json()
            assert j["ok"] and j["label"] == "Mira and 1 more" and j["affected"]["shots"] == ["S01", "S02"]
            r = await post("bin/item", {"name": "bin", "id": "CH_MIRA", "confirm": "BIN"})
            entry = (await r.json())["entry"]
            j = await (await cl.get("/ads/api/bin?name=bin")).json()
            assert [e["entry"] for e in j["entries"]] == [entry]
            r = await post("bin/restore", {"name": "bin", "entry": "../../x"})
            assert r.status == 400
            r = await post("bin/restore", {"name": "bin", "entry": entry})
            assert (await r.json())["restored"] == "Mira and 1 more"
            r = await post("project/delete", {"name": "bin", "confirm": "delete"})
            assert r.status == 400 and os.path.isdir(PR.folder(root, "bin"))
            r = await post("project/delete", {"name": "bin", "confirm": "DELETE"})
            assert (await r.json())["ok"]
            j = await (await cl.get("/ads/api/studio_bin")).json()
            assert len(j["entries"]) == 1
            r = await post("studio_bin/restore", {"entry": j["entries"][0]["entry"]})
            assert (await r.json())["ok"] and PR.exists(root, "bin")
    asyncio.run(go())


# ---------------------------------------------------------------- the review of 646cb8b
def test_a_failed_delete_never_removes_a_file_that_could_not_go_back(tmp_path, monkeypatch):
    """The save fails and one file cannot be moved back (held open by another program): that file stays in the bin, the
    entry stays "partial", and Put back returns it. Nothing is removed."""
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    files0 = _files(root, "bin")
    real_replace, tries = os.replace, {"n": 0}

    def replace(src, dst):
        if os.sep + "bin" + os.sep in str(src) and os.sep + "files" + os.sep in str(src):  # out of the bin, back to the film
            tries["n"] += 1
            if tries["n"] == 1:
                raise PermissionError("held open")
        return real_replace(src, dst)
    monkeypatch.setattr(BIN.os, "replace", replace)
    monkeypatch.setattr(PR, "save", lambda *a, **k: (_ for _ in ()).throw(PR.Conflict("someone saved first")))
    with pytest.raises(PR.Conflict):
        BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    monkeypatch.undo()
    p = PR.load(root, "bin")
    assert "CH_MIRA" in p["library"] and "CH_MIRA_FESTIVAL_DRESS" in p["library"]
    e = BIN.list_bin(root, "bin")["entries"]
    assert len(e) == 1 and e[0]["state"] == "partial"
    held = BIN._walk_files(os.path.join(BIN.project_bin(root, "bin"), e[0]["entry"], "files"))
    assert len(held) == 1  # the one that could not go back is kept, not removed
    BIN.put_back(root, "bin", e[0]["entry"])
    assert _files(root, "bin") == files0 and not BIN.list_bin(root, "bin")["entries"]


def _queue(root, kind, sid, **job):
    return RL.start(root, "bin", "clip" if kind == "clip" else "image", {"kind": kind, "id": sid}, "h3", **job)


def test_nothing_a_queued_run_will_read_is_moved(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    kesari = p["library"]["CH_KESARI"]["versions"][0]["file"]
    # a run whose job names the file, by its path in the project or as a whole path: refused, naming the file
    for given in (kesari, os.path.join(PR.folder(root, "bin"), kesari.replace("/", os.sep))):
        run = _queue(root, "library", "PL_CAVE", inputs=[{"file": given}])
        with pytest.raises(ValueError, match="reads media/library/CH_KESARI"):
            BIN.delete_item(root, "bin", "CH_KESARI", "BIN")
        RL.event(root, "bin", run["id"], "done")
    # a still queued for a shot that uses Mira: none of her pictures moves, approved or not
    run = _queue(root, "still", "S01")
    with pytest.raises(ValueError, match="S01's still or clip is being made"):
        BIN.delete_version(root, "bin", "CH_MIRA", 1, "BIN", accept_none=True)
    RL.event(root, "bin", run["id"], "done")
    # a picture made from her folder's base is being made
    run = _queue(root, "library", "CH_MIRA_FESTIVAL_DRESS")
    with pytest.raises(ValueError, match="is being made"):
        BIN.delete_version(root, "bin", "CH_MIRA", 1, "BIN", accept_none=True)
    RL.event(root, "bin", run["id"], "done")
    # S03 opens on S02's last frame and its clip is queued: S02's take, S02 and its scene stay
    p = PR.load(root, "bin")
    p["shots"]["S03"]["clip_from"] = "prev_refs"
    PR.save(root, p)
    run = _queue(root, "clip", "S03")
    with pytest.raises(ValueError, match="S03's clip"):
        BIN.delete_take(root, "bin", "S02", 1, "BIN", unkeep=True)
    with pytest.raises(ValueError, match="S03's clip"):
        BIN.delete_shot(root, "bin", "S02", "BIN")
    RL.event(root, "bin", run["id"], "done")
    assert not BIN.list_bin(root, "bin")["entries"]
    BIN.delete_take(root, "bin", "S02", 1, "BIN", unkeep=True)  # nothing out now


def test_a_restore_puts_every_key_back_in_its_place(tmp_path):
    """Kesari sits between the cave and Mira, and his box comes before Mira's: both come back where they were."""
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    raw0 = json.dumps({k: v for k, v in p0.items() if k not in ("rev", "updated", "made_with")})
    BIN.delete_item(root, "bin", "CH_KESARI", "BIN")
    BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    BIN.delete_shot(root, "bin", "S01", "BIN")
    BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    p1 = PR.load(root, "bin")
    assert list(p1["library"]) == list(p0["library"]) and list(p1["shots"]) == list(p0["shots"])
    assert list(p1["shots"]["S01"]["blocking"]["boxes"]) == ["CH_KESARI", "CH_MIRA"]
    assert json.dumps({k: v for k, v in p1.items() if k not in ("rev", "updated", "made_with")}) == raw0


def test_an_old_still_record_says_who_was_deleted_by_name(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    p["shots"]["S01"]["still"]["versions"][0]["inputs"].pop("uses", None)  # a still made before `uses` was kept
    PR.save(root, p)
    BIN.delete_item(root, "bin", "PL_CAVE", "BIN")
    st = LK.still_state(PR.load(root, "bin"), "S01")
    assert st["state"] == "needs_redoing" and "Cave was taken out of this shot after this still was made" in st["reasons"]


def test_a_composed_picture_planned_with_a_deleted_item_waits_for_it_by_name(tmp_path):
    from ads import makeall as MA
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_follower(p, "CH_KESARI", "in the cave", "kneeling")
    fid = [f for f in PR.followers(p, "CH_KESARI")][0]
    p["library"][fid]["refs_plan"] = {"refs": ["PL_CAVE", "CH_KESARI"], "actions": {"CH_KESARI": "kneels"}, "change": ""}
    PR.save(root, p)
    pre = BIN.preview(root, "bin", "item", id="PL_CAVE")
    assert pre["affected"]["composed"] == [fid] and any("planned with Cave" in x for x in pre["also"])
    assert any("The words for CAVE in Look and places go too" in x for x in pre["also"])
    BIN.delete_item(root, "bin", "PL_CAVE", "BIN")
    p = PR.load(root, "bin")
    e = next(x for x in LK.next_list(p) if x["id"] == fid)
    assert not e["ready"] and e["blocked_by"] == ["PL_CAVE"] and any(r.startswith("Cave is in the bin") for r in e["reasons"])
    body, why = MA.entry_for(p, fid)
    assert body is None and why.startswith("Cave is in the bin: restore it")


def test_the_dialog_says_a_locked_item_goes_too(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.lock(p, "CH_KESARI", True)
    PR.save(root, p)
    pre = BIN.preview(root, "bin", "item", id="CH_KESARI")
    assert any("Kesari is locked on picture 1" in x for x in pre["also"])


def test_deleting_the_approved_still_says_the_kept_clip_needs_redoing_and_why(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    pre = BIN.preview(root, "bin", "still", id="S01", n=1)
    assert pre["also"] == ["S01's kept clip was made from this still: it will need redoing."]
    BIN.delete_still(root, "bin", "S01", 1, "BIN", unapprove=True)
    c = LK.clip_state(PR.load(root, "bin"), "S01")
    assert c["state"] == "needs_redoing" and "the still this clip was made from is no longer approved" in c["reasons"]


def test_a_box_kept_under_the_base_goes_with_the_only_follower_and_comes_back(tmp_path):
    root = str(tmp_path / "pr")
    p0 = _film(root, tmp_path)
    fd = "CH_MIRA_FESTIVAL_DRESS"
    sh = p0["shots"]["S01"]
    sh["uses"] = [u if u["item"] != "CH_MIRA" else dict(u, item=fd) for u in sh["uses"]]
    sh["first"] = ["CH_KESARI", fd]
    PR.save(root, p0)
    p0 = PR.load(root, "bin")
    assert "CH_MIRA" in p0["shots"]["S01"]["blocking"]["boxes"]  # kept under the base
    BIN.delete_item(root, "bin", fd, "BIN")
    p = PR.load(root, "bin")
    assert list(p["shots"]["S01"]["blocking"]["boxes"]) == ["CH_KESARI"]
    BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    assert _same(p0, PR.load(root, "bin"))


def test_what_a_hand_holds_goes_with_the_thing_and_comes_back(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_item(p, "OB_LAMP", "object", "Lamp")
    p["shots"]["S01"]["uses"].append({"item": "OB_LAMP", "role": "object"})
    p["shots"]["S01"]["hands"] = {"CH_KESARI": {"right": "OB_LAMP"}}
    PR.save(root, p)
    p0 = PR.load(root, "bin")
    BIN.delete_item(root, "bin", "OB_LAMP", "BIN")
    p = PR.load(root, "bin")
    assert "OB_LAMP" not in json.dumps(p["shots"]["S01"].get("hands"))
    PR.edit_shot(p, "S01", {"hands": p["shots"]["S01"].get("hands") or {}})  # no refusal for a thing that is gone
    BIN.restore(root, "bin", BIN.list_bin(root, "bin")["entries"][0]["entry"])
    assert _same(p0, PR.load(root, "bin"))


def test_an_empty_that_stops_part_way_frees_and_logs_only_what_went(tmp_path, monkeypatch):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    BIN.delete_shot(root, "bin", "S03", "BIN")
    BIN.delete_item(root, "bin", "CH_MIRA", "BIN")
    entries = [e["entry"] for e in BIN.list_bin(root, "bin")["entries"]]  # newest first: Mira, then S03
    real, seen = BIN._rmtree, []

    def rm(d, base):
        seen.append(d)
        if len(seen) == 2:
            raise PermissionError("held open")
        return real(d, base)
    monkeypatch.setattr(BIN, "_rmtree", rm)
    with pytest.raises(PermissionError):
        BIN.empty(root, "bin", entries, "EMPTY")
    monkeypatch.undo()
    p = PR.load(root, "bin")
    assert "CH_MIRA" not in PR.binned(p, "items") and "S03" in PR.binned(p, "shots")
    log = [json.loads(x) for x in open(os.path.join(PR.folder(root, "bin"), "runs.jsonl"), encoding="utf-8")]
    assert log[-1]["action"] == "empty" and log[-1]["entries"] == [entries[0]]
    assert [e["entry"] for e in BIN.list_bin(root, "bin")["entries"]] == [entries[1]]


def test_the_studios_bin_does_one_thing_at_a_time(tmp_path):
    import threading
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    BIN.delete_project(root, "bin", "DELETE")
    entry = BIN.list_studio_bin(root)["entries"][0]["entry"]
    done = []
    with BIN._studio_lock:
        t = threading.Thread(target=lambda: done.append(BIN.empty_studio(root, [entry], "EMPTY")))
        t.start()
        t.join(0.3)
        assert t.is_alive() and not done  # waits while another press holds the Studio's bin
    t.join(5)
    assert done and done[0]["emptied"] == 1
