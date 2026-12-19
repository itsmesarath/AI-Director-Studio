"""Regression cases for interrupted saves, logs, clip boundaries and external replies."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
import pytest

import cs_core
from ads import api, cut, model_center, project as P, runlog, styles


def test_stale_save_cannot_resurrect_a_missing_project(tmp_path):
    p = api.create(tmp_path, "Bay")
    (tmp_path / "Bay").rename(tmp_path / "Archived")
    with pytest.raises(P.Conflict):
        P.save(tmp_path, p)
    assert not (tmp_path / "Bay").exists()
    assert P.load(tmp_path, "Archived")["rev"] == 1


def test_new_project_does_not_hide_recovery_data(tmp_path):
    p = api.create(tmp_path, "Bay")
    P.backup(tmp_path, "Bay")
    (tmp_path / "Bay/project.json").unlink()
    with pytest.raises(FileExistsError):
        api.create(tmp_path, "Bay")
    assert P.restore(tmp_path, "Bay")["rev"] == p["rev"]


def test_replacement_same_revision_cannot_be_overwritten(tmp_path):
    p = api.create(tmp_path, "Bay")
    (tmp_path / "Bay").rename(tmp_path / "Archived")
    replacement = api.create(tmp_path, "Bay", title="Different film")
    assert p["rev"] == replacement["rev"]
    with pytest.raises(P.Conflict):
        P.save(tmp_path, p)
    assert P.load(tmp_path, "Bay")["title"] == "Different film"


def test_old_manifest_backup_uses_time_of_copy(tmp_path):
    p = api.create(tmp_path, "Bay")
    os.utime(tmp_path / "Bay/project.json", (1000000000, 1000000000))
    P.save(tmp_path, p)
    P.save(tmp_path, p)
    assert len(list((tmp_path / "Bay/backups").glob("*.json"))) == 1
    assert P.backup(tmp_path, "Bay") != P.backup(tmp_path, "Bay")


def test_parallel_imports_never_overwrite_another_take(tmp_path):
    p = api.create(tmp_path, "Bay")
    sources = [tmp_path / f"{n}.mp4" for n in range(16)]
    for src in sources:
        src.write_bytes(src.name.encode())
    with ThreadPoolExecutor(max_workers=8) as pool:
        copies = list(pool.map(lambda src: P._store(tmp_path, p, str(src), "takes", "v", 1), sources))
    assert len(set(copies)) == len(sources)
    for (rel, _), src in zip(copies, sources):
        assert (tmp_path / "Bay" / rel).read_bytes() == src.read_bytes()


def test_failed_media_copy_leaves_no_partial_take(tmp_path, monkeypatch):
    p = api.create(tmp_path, "Bay")
    src = tmp_path / "take.mp4"
    src.write_bytes(b"footage")
    def interrupted(source, dest, *args, **kwargs):
        dest.write(b"partial")
        raise OSError("disk full")
    monkeypatch.setattr(P.shutil, "copyfileobj", interrupted)
    with pytest.raises(OSError):
        P._store(tmp_path, p, str(src), "takes", "v", 1)
    assert not list((tmp_path / "Bay/media/takes").iterdir())


def test_failed_legacy_save_preserves_the_original_and_no_partial_file(tmp_path):
    path = tmp_path / "draft.json"
    cs_core.save_project({"name": "First"}, path)
    with pytest.raises(TypeError):
        cs_core.save_project({"name": object()}, path)
    assert json.loads(path.read_text()) == {"name": "First"}
    assert not list(tmp_path.glob("*.tmp"))


def test_legacy_backups_survive_fast_saves(tmp_path, monkeypatch):
    class FixedClock(cs_core._dt.datetime):
        @classmethod
        def now(cls):
            return cls(2026, 12, 19, 1, 2, 3)
    monkeypatch.setattr(cs_core._dt, "datetime", FixedClock)
    for i in range(3):
        cs_core.save_project({"version": i}, tmp_path / "draft.json")
    assert sorted(json.loads(f.read_text())["version"] for f in (tmp_path / "backups").glob("*.json")) == [0, 1]


@pytest.mark.parametrize("tail", [b'{"ev":"ev', b'{"ev":"start","id":"second"}'])
def test_first_event_after_interrupted_log_is_retained(tmp_path, tail):
    r = runlog.start(tmp_path, "Bay", "clip", {}, "test")
    path = tmp_path / "Bay/runs.jsonl"
    before = path.read_bytes() + tail
    path.write_bytes(before)
    runlog.event(tmp_path, "Bay", r["id"], "done")
    assert path.read_bytes().startswith(before)
    records = runlog.read(tmp_path, "Bay")
    assert records[0]["status"] == "done"
    if tail.endswith(b"}"):
        assert records[1]["id"] == "second"


def test_repeated_log_entry_only_counts_once(tmp_path):
    r = runlog.start(tmp_path, "Bay", "clip", {}, "test")
    path = tmp_path / "Bay/runs.jsonl"
    path.write_bytes(path.read_bytes() * 2)
    runlog.event(tmp_path, "Bay", r["id"], "done")
    assert [row["status"] for row in runlog.read(tmp_path, "Bay")] == ["done"]


def test_style_does_not_override_project_aspect():
    s = {"medium_line": "A 9:16 composition.", "still_image_preamble": "Fine ink. Use 16 : 9. Soft grain."}
    assert styles.film_look(s) == "Fine ink. Soft grain."


def clip(frames=20, carry=3):
    p = P.new("Bay")
    P.add_scene(p, "1")
    P.add_shot(p, "S01", "1", kept=1, takes=[dict(n=1, file="a.mp4", frames=frames, carry={"frames": carry})])
    return p


def test_trim_boundaries_and_rejection_are_exact():
    p = clip()
    sh = p["shots"]["S01"]
    for start in range(-1, 22):
        for stop in range(-1, 22):
            before = sh.get("trim")
            if start >= 3 and stop <= 20 and stop - start >= 12:
                span = cut.set_trim(p, "S01", start, stop)
                assert (span["in_f"], span["out_f"]) == (start, stop)
            else:
                with pytest.raises(ValueError):
                    cut.set_trim(p, "S01", start, stop)
                assert sh.get("trim") == before


@pytest.mark.parametrize("value", [3.8, True, float("inf")])
def test_bad_trim_cannot_round_into_valid_frames(value):
    p = clip(carry=0)
    with pytest.raises(ValueError):
        cut.set_trim(p, "S01", value, 20)
    assert "trim" not in p["shots"]["S01"]


@pytest.mark.parametrize("frames", [2, 3])
def test_carried_frames_cannot_subtract_time_or_replay_prior_clip(frames):
    p = clip(frames=frames)
    for trim in (None, {"take": 1, "in": 3, "out": 20}):
        p["shots"]["S01"]["trim"] = trim
        el = cut.edit_list(p)
        assert el["frames"] == 0 and not el["clips"]
        assert el["warnings"] and el["missing"] == ["S01"]


def test_ollama_bad_row_does_not_hide_installed_models(monkeypatch):
    good = {"name": "local:1"}
    monkeypatch.setattr(model_center, "_local", lambda *args: {"models": [None, 42, good]})
    assert model_center.installed() == {"local:1": good}


def test_motion_join_needs_enough_untrimmed_frames():
    p = clip(frames=50, carry=0)
    p["shots"]["S01"]["takes"][0]["sha256"] = "original"
    carry = {"frames": 22, "from": "S01", "out_f": 50, "sha256": "original"}
    P.add_shot(p, "S02", "1", join="motion", kept=1, takes=[dict(n=1, file="b.mp4", frames=50, carry=carry)])
    cut.set_trim(p, "S01", 28, 50)
    assert not cut.carry_plan(p, "S02")["blocked"]
    assert cut.edit_list(p)["clips"][1]["join"] == "motion"
    cut.set_trim(p, "S01", 38, 50)
    assert cut.carry_plan(p, "S02")["blocked"]
    assert cut.edit_list(p)["clips"][1]["join"] == "cut"


def test_ollama_local_vision_only(monkeypatch):
    reply = {"capabilities": ["vision", "completion"]}
    monkeypatch.setattr(model_center, "_local", lambda *args: reply)
    assert model_center.compatible("local:1")
    reply["remote_host"] = "remote"
    assert not model_center.compatible("local:1")


@pytest.mark.parametrize("data", [[], None, {"capabilities": [{}]}, {"capabilities": [{}, "vision", "completion"]}])
def test_ollama_malformed_status_is_unavailable(monkeypatch, data):
    monkeypatch.setattr(model_center, "_local", lambda *args: data)
    assert model_center.installed() is None
    assert not model_center.compatible("local:1")
