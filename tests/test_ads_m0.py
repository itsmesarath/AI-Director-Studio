"""AI Director Studio, milestone 0: project folder, links and Next list, run log. Pure, no ComfyUI, no GPU."""
import os

import pytest
from PIL import Image

from ads import links as LK
from ads import project as PR
from ads import runlog as RL



def _png(path, colour):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (72, 128), colour).save(path, format="PNG")
    return path


def _mini():
    """One scene, two shots, a place and a person; nothing made yet."""
    p = PR.new("mini", title="Mini", aspect="9:16")
    PR.add_item(p, "PL_CAVE", "place", "Cave", description="a rock cave")
    PR.add_item(p, "CH_KESARI", "person", "Kesari", descriptions={"FULL": "a vanara chief"})
    PR.add_scene(p, "1", title="Cave, night", place="CAVE", light="NIGHT")
    PR.add_shot(p, "S01", "1", length_s=5, action="Kesari enters",
                uses=[{"item": "PL_CAVE", "role": "place"}, {"item": "CH_KESARI", "role": "person"}])
    PR.add_shot(p, "S02", "1", length_s=4, action="He looks up", uses=[{"item": "CH_KESARI", "role": "person"}], join="motion")
    return p


def _approve_all(root, p, tmp_path):
    for i, iid in enumerate(p["library"]):
        if not p["library"][iid]["versions"]:
            PR.add_version(root, p, iid, _png(str(tmp_path / f"i{i}.png"), (i * 40, 90, 90)), source="upload")
        PR.approve(p, iid, 1)


# ------------------------------------------------------------------ project folder
def test_project_folder_round_trip_and_revisions(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    d = PR.folder(root, "mini")
    assert os.path.isfile(os.path.join(d, "project.json")) and os.path.isdir(os.path.join(d, "media"))
    q = PR.load(root, "mini")
    assert q["schema"] == PR.SCHEMA and q["rev"] == 1 and q["shots"]["S02"]["join"] == "motion"
    q["title"] = "Mini 2"
    PR.save(root, q)
    assert PR.load(root, "mini")["rev"] == 2
    stale = dict(q, rev=1)  # someone saving from an old copy
    with pytest.raises(PR.Conflict):
        PR.save(root, stale)
    assert [x["name"] for x in PR.list_projects(root)] == ["mini"]


def test_names_are_safe_and_shapes_are_checked():
    with pytest.raises(ValueError):
        PR.new("../evil")
    p = _mini()
    with pytest.raises(ValueError, match="already"):
        PR.add_item(p, "PL_CAVE", "place", "Cave again")
    with pytest.raises(ValueError, match="kind"):
        PR.add_item(p, "X", "spaceship", "x")
    with pytest.raises(ValueError, match="join"):
        PR.add_shot(p, "S03", "1", join="teleport")
    with pytest.raises(KeyError):
        PR.add_shot(p, "S03", "9")


def test_versions_never_overwrite_and_approval_is_explicit(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    a = _png(str(tmp_path / "a.png"), (10, 20, 30))
    v1 = PR.add_version(root, p, "PL_CAVE", a, source="upload")
    assert v1["n"] == 1 and v1["status"] == "draft" and os.path.isfile(os.path.join(PR.folder(root, "mini"), v1["file"]))
    assert (v1["width"], v1["height"]) == (72, 128) and p["library"]["PL_CAVE"]["approved"] is None
    with pytest.raises(ValueError, match="already"):
        PR.add_version(root, p, "PL_CAVE", a, source="upload")  # the same picture twice
    v2 = PR.add_version(root, p, "PL_CAVE", _png(str(tmp_path / "b.png"), (200, 20, 30)), source="upload")
    assert v2["n"] == 2 and v2["file"] != v1["file"]
    PR.approve(p, "PL_CAVE", 2)
    assert p["library"]["PL_CAVE"]["approved"] == 2
    PR.lock(p, "PL_CAVE", True)
    with pytest.raises(PermissionError):
        PR.approve(p, "PL_CAVE", 1)


# ------------------------------------------------------------------ links, states, Next
def test_states_walk_from_missing_to_done(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    assert LK.item_state(p, "PL_CAVE")["state"] == "missing"
    PR.add_version(root, p, "PL_CAVE", _png(str(tmp_path / "a.png"), (1, 2, 3)), source="upload")
    assert LK.item_state(p, "PL_CAVE")["state"] == "draft"
    st = LK.still_state(p, "S01")
    assert st["state"] == "missing" and not st["ready"] and "Cave" in st["blocked_by"][0]
    _approve_all(root, p, tmp_path)
    assert LK.still_state(p, "S01")["ready"]
    PR.add_still(root, p, "S01", _png(str(tmp_path / "s1.png"), (9, 9, 9)), inputs=LK.still_inputs(p, "S01"))
    assert LK.still_state(p, "S01")["state"] == "draft"
    PR.approve_still(p, "S01", 1)
    assert LK.still_state(p, "S01")["state"] == "approved"
    cs = LK.clip_state(p, "S01")
    assert cs["state"] == "missing" and cs["ready"]
    PR.add_take(root, p, "S01", _png(str(tmp_path / "t1.mp4"), (5, 5, 5)), inputs=LK.clip_inputs(p, "S01"), seed=7)
    assert LK.clip_state(p, "S01")["state"] == "draft"
    PR.keep_take(p, "S01", 1)
    assert LK.clip_state(p, "S01")["state"] == "approved"


def test_a_changed_picture_marks_what_depends_on_it(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    _approve_all(root, p, tmp_path)
    for sid in ("S01", "S02"):
        PR.add_still(root, p, sid, _png(str(tmp_path / f"{sid}.png"), (len(sid), 1, ord(sid[-1]))), inputs=LK.still_inputs(p, sid))
        PR.approve_still(p, sid, 1)
        PR.add_take(root, p, sid, _png(str(tmp_path / f"{sid}.mp4"), (ord(sid[-1]), 2, 2)), inputs=LK.clip_inputs(p, sid), seed=1,
                    carry={"from": "S01", "frames": 22} if sid == "S02" else None)  # S02 carries on from S01: its take starts on S01's last frames
        PR.keep_take(p, sid, 1)
    assert LK.clip_state(p, "S02")["state"] == "approved"
    # Kesari gets a new approved picture: both stills, and so both clips, need redoing
    PR.add_version(root, p, "CH_KESARI", _png(str(tmp_path / "k2.png"), (250, 250, 0)), source="upload")
    PR.approve(p, "CH_KESARI", 2)
    s1, s2 = LK.still_state(p, "S01"), LK.still_state(p, "S02")
    assert s1["state"] == s2["state"] == "needs_redoing" and "Kesari" in s1["reasons"][0]
    c2 = LK.clip_state(p, "S02")
    assert c2["state"] == "needs_redoing" and any("Kesari" in r for r in c2["reasons"])
    # going back to the old picture clears it: nothing was lost
    PR.approve(p, "CH_KESARI", 1)
    assert LK.still_state(p, "S01")["state"] == "approved" and LK.clip_state(p, "S02")["state"] == "approved"
    # S02 carries motion from S01: a new kept take of S01 makes S02 stale
    PR.add_take(root, p, "S01", _png(str(tmp_path / "S01b.mp4"), (77, 2, 2)), inputs=LK.clip_inputs(p, "S01"), seed=2)
    PR.keep_take(p, "S01", 2)
    c2 = LK.clip_state(p, "S02")
    assert c2["state"] == "needs_redoing" and "S01" in c2["reasons"][0]
    PR.set_join(p, "S02", "cut")  # changing the join is itself a reason
    assert any("join" in r for r in LK.clip_state(p, "S02")["reasons"])


def test_next_list_is_library_then_stills_then_clips_in_film_order(tmp_path):
    root = str(tmp_path)
    p = _mini()
    PR.save(root, p)
    n = LK.next_list(p)
    assert [(e["kind"], e["id"]) for e in n[:2]] == [("library", "PL_CAVE"), ("library", "CH_KESARI")]  # order of first use
    assert n[0]["label"] == "Make a picture of Cave" and n[0]["ready"]
    # S02 carries on from S01's clip, so it has no still to make: after S01's still come the clips
    assert [(e["kind"], e["id"], e["ready"]) for e in n[2:]] == [("still", "S01", False), ("clip", "S01", False), ("clip", "S02", False)]
    assert LK.first_ready(n)["id"] == "PL_CAVE"
    PR.add_version(root, p, "PL_CAVE", _png(str(tmp_path / "a.png"), (1, 2, 3)), source="upload")
    assert LK.next_list(p)[0]["label"] == "Choose a picture of Cave"
    _approve_all(root, p, tmp_path)
    n = LK.next_list(p)
    assert n[0]["label"] == "Make Kesari's three-view sheet" and n[0]["action"] == "sheet"  # right after Kesari's picture, which is approved
    assert n[1]["kind"] == "still" and n[1]["label"] == "Make the still for S01" and n[1]["ready"]
    assert LK.summary(p) == {"library": {"done": 2, "of": 2}, "stills": {"done": 0, "of": 1}, "clips": {"done": 0, "of": 2}, "left": 4, "sheets": {"left": 1}, "extra": {"done": 0, "of": 0}}  # and Kesari's sheet


def test_an_unused_library_item_is_listed_last_not_lost():
    p = _mini()
    PR.add_item(p, "OB_LAMP", "object", "Lamp")
    lib = [e["id"] for e in LK.next_list(p) if e["kind"] == "library"]
    assert lib == ["PL_CAVE", "CH_KESARI", "OB_LAMP"]


def test_two_items_with_one_name_are_told_apart():
    p = _mini()
    PR.add_item(p, "CH_KESARI_STORM", "person", "Kesari")
    labels = [e["label"] for e in LK.next_list(p) if e["kind"] == "library"]
    assert "Make a picture of Kesari (storm)" in labels and "Make a picture of Kesari (CH_KESARI)" in labels


# ------------------------------------------------------------------ run log
def test_run_log_is_append_only_and_folds_events(tmp_path):
    root = str(tmp_path)
    PR.save(root, _mini())
    r = RL.start(root, "mini", kind="clip", target={"kind": "clip", "id": "S01"}, engine="h3", seed=7, size=[768, 1344], frames=124, prompt="x")
    RL.event(root, "mini", r["id"], "running", percent=40)
    RL.event(root, "mini", r["id"], "done", seconds=200, result={"file": "media/takes/S01/S01_t001.mp4"})
    r2 = RL.start(root, "mini", kind="clip", target={"kind": "clip", "id": "S02"}, engine="h3", seed=8, size=[768, 1344], frames=124, prompt="y")
    RL.event(root, "mini", r2["id"], "failed", error="out of memory")
    runs = RL.read(root, "mini")
    assert [x["status"] for x in runs] == ["done", "failed"] and runs[0]["seconds"] == 200 and runs[1]["error"] == "out of memory"
    with open(os.path.join(PR.folder(root, "mini"), "runs.jsonl"), encoding="utf-8") as f:
        assert len(f.readlines()) == 5  # nothing was rewritten
    assert RL.estimate_minutes(runs, kind="clip", engine="h3", frames=124) == pytest.approx(200 / 60, abs=0.01)
    assert RL.estimate_minutes(runs, kind="clip", engine="h3", frames=248) == pytest.approx(400 / 60, abs=0.01)  # scaled by length
    assert RL.estimate_minutes(runs, kind="image", engine="qwen") is None  # no past run: say so, do not guess
    with pytest.raises(ValueError):
        RL.event(root, "mini", r["id"], "exploded")
