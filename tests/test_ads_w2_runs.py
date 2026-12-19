"""AI Director Studio, wave 2 of the audit, the runs lane (product-4, gap-7, product-6).

(3) The time a film will take and what is free before a press: the estimate reads every project's run log on this
    computer; a clip longer than any that has finished at its quality says so; the project view adds up what is left;
    a run card says what is free now and warns when it is less than the last finished run of that engine and size
    started with. All of it advises: a start is never refused for it.
(4) A take beside its still, with measured notes (ads/takecheck.py): the first frame against the still, where each
    cut lands, sharpness, sound. Asked for when a take is looked at, kept in the project's cache, never raising for a
    clip it cannot read. A reject can carry one reason, said on the next run card.
Pure: no ComfyUI, no GPU. A hand-drawn runner stands in for the engines; the clips are made with ffmpeg (those tests
are skipped where it is not installed). Nothing here starts a real run.
"""
import asyncio
import json
import os
import shutil
import subprocess
import threading
import time

import pytest
from PIL import Image, ImageDraw

from ads import api as API
from ads import budget as BG
from ads import cut as CUT
from ads import links as LK
from ads import project as PR
from ads import runlog as RL
from ads import runs as RUNS
from ads import shotruns as SR
from ads import takecheck as TC
from test_ads_m4 import Runner, _png

FF = CUT.find_ffmpeg()
needs_ffmpeg = pytest.mark.skipif(not FF, reason="ffmpeg is not installed")
go = asyncio.run
GB = 1024 ** 3
USES = [{"item": "PL_CAVE", "role": "place"}, {"item": "CH_KESARI", "role": "person"}]


def _cut(size, action, start=0, end=5):
    return {"start": start, "end": end, "size": size, "framing": size, "camera": "static", "subject": "Kesari", "action": action}


def _film(root, tmp_path, name="light", lengths=(8, 12, 5), stills=("S01", "S02")):
    """Three shots, every join a cut, the Library approved. S01 and S02 have an approved still; S03 has none."""
    p = PR.new(name)
    PR.add_item(p, "PL_CAVE", "place", "Cave")
    PR.add_item(p, "CH_KESARI", "person", "Kesari")
    p["library"]["PL_CAVE"]["description"] = "a rock cave with a wide mouth and a ledge on the left wall"
    p["library"]["CH_KESARI"]["description"] = "an adult vanara chief with golden fur"
    PR.add_scene(p, "1", title="The cave", place="CAVE", light="NIGHT")
    PR.add_shot(p, "S01", "1", length_s=lengths[0], uses=USES, join="cut", cuts=[_cut("WS", "Kesari walks into the cave", 0, lengths[0])])
    PR.add_shot(p, "S02", "1", length_s=lengths[1], uses=USES, join="cut", cuts=[_cut("WS", "Kesari kneels by the lamp", 0, 4), _cut("CU", "Kesari looks up", 4, lengths[1])])
    PR.add_shot(p, "S03", "1", length_s=lengths[2], uses=USES, join="cut", cuts=[_cut("MS", "Kesari stands", 0, lengths[2])])
    for i, iid in enumerate(p["library"]):
        PR.add_version(root, p, iid, _png(tmp_path / f"{name}_{iid}.png", (40 * i, 80, 120)), source="upload")
        PR.approve(p, iid, 1)
    for sid in stills:
        PR.add_still(root, p, sid, _png(tmp_path / f"{name}_{sid}.png", (9, 9, ord(sid[-1]))), inputs=LK.still_inputs(p, sid))
        PR.approve_still(p, sid, 1)
    PR.save(root, p)
    return p


def _ran(root, name, kind, engine, seconds, target=None, status="done", **fields):
    """A run in a project's log as a real one is written: started, then finished."""
    r = RL.start(root, name, kind=kind, target=target or {"kind": "clip" if kind == "clip" else "library", "id": "X"}, engine=engine, prompt_id="p", **fields)
    RL.event(root, name, r["id"], status, seconds=seconds)
    return r


class Mem(Runner):
    """The hand-drawn runner, with a memory reading that a test sets."""
    now = None

    def memory(self):
        return self.now


def _reading(vram, ram, total=16):
    return {"vram_free": int(vram * GB), "vram_total": int(total * GB), "ram_free": int(ram * GB)}


# ================================================================ (3) the time: every project's log  [product-4, parts 1 and 2]
def test_the_estimate_comes_from_another_projects_log_so_a_new_film_has_minutes(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    assert SR.clip_dry_run(root, "light", r, "S01")["minutes"] is None  # nothing has finished on this computer
    PR.save(root, PR.new("paper_boat"))
    _ran(root, "paper_boat", "clip", "h3_preview", 226, frames=243, width=544, height=960)
    _ran(root, "paper_boat", "image", "minimax_h3_image", 108, target={"kind": "still", "id": "S09"}, width=1536, height=2688, inputs=[{}])
    _ran(root, "paper_boat", "image", "minimax_h3_image", 24, target={"kind": "library", "id": "CH_MIRA"}, width=1536, height=2688, inputs=[])
    card = SR.clip_dry_run(root, "light", r, "S01")
    assert card["prompt"]["frames"] == 192 and card["minutes"] == pytest.approx(226 / 243 * 192 / 60, abs=0.001)  # scaled by this clip's length
    assert SR.clip_dry_run(root, "light", r, "S01", quality="final")["minutes"] is None  # no clip has finished at Final: said, not guessed
    assert RL.read(root, "light") == []  # the film's own log is its own: nothing was written into it
    assert SR.still_dry_run(root, "light", r, "S03",collage=False)["minutes"] == pytest.approx(108 / 60, abs=0.001)
    assert SR.still_dry_run(root, "light", r, "S03")["minutes"] is None  # no two-file run yet
    assert RUNS.dry_run(root, "light", r, "CH_KESARI", "design", new_design=True)["minutes"] == pytest.approx(24 / 60, abs=0.001)


def test_a_picture_is_timed_by_finished_runs_of_its_kind_its_size_and_its_number_of_pictures(tmp_path):
    """Second reading, point 3. On the real logs a still from four pictures (80 s) was told 60 s, a picture of a character
    in a place from three (60 s) was told 20 s, and a full-size still was timed by Library designs."""
    root = str(tmp_path / "projects")
    PR.save(root, PR.new("a"))
    pics = lambda n: [{"item": f"X{i}"} for i in range(n)]
    lib, still = {"kind": "library", "id": "PL"}, {"kind": "still", "id": "S01"}
    for secs, target, n in ((20, lib, 0), (20, lib, 0), (32, lib, 1), (60, lib, 3), (36, still, 1), (50, still, 2), (80, still, 4), (82, still, 4)):
        _ran(root, "a", "image", "h3i", secs, target=target, width=768, height=1344, inputs=pics(n))
    _ran(root, "a", "image", "h3i", 24, target=lib, width=1536, height=2688, inputs=pics(0))  # a full-size design: the only full-size picture
    _ran(root, "a", "image", "h3i", 999, target=still, width=768, height=1344, inputs=pics(4), status="failed")  # a failed run proves nothing
    runs = RL.read_all(root)
    small, full = (768, 1344), (1536, 2688)
    secs = lambda *a, **k: (lambda m: None if m is None else round(m * 60, 1))(RL.picture_minutes(runs, *a, **k))
    assert secs("still", small, 4) == 81.0 and secs("still", small, 2) == 50.0 and secs("still", small, 1) == 36.0   # its own number of pictures
    assert secs("library", small, 3) == 60.0 and secs("library", small, 0) == 20.0 and secs("library", small, 1) == 32.0
    # no still from three has finished: not known. (The nearest number used to be borrowed; the review of wave 2, runs-4.)
    assert secs("still", small, 3) is None
    assert secs("library", small, 2) is None and secs("library", small, 9) is None and secs("still", small, 0) is None
    assert secs("still", full, 4) is None    # no full-size still has finished: not known, rather than a design's 24 s
    assert secs("library", full, 0) == 24.0 and secs("library", (2048, 2048), 0) is None and secs("still", (544, 960), 1) is None
    assert secs("still", small, 4, engine="h3i") == 81.0 and secs("still", small, 4, engine="other") is None
    assert RL.picture_minutes(runs, "still", None, 1) is None and RL.picture_minutes([], "still", small, 1) is None
    # the clip's estimate is as it was: every finished run of that engine, scaled by length
    assert RL.estimate_minutes(runs, "image", "h3i") == pytest.approx(36 / 60) and RL.estimate_minutes(runs, "image", "other") is None
    # a log is read as it is found: words where a number belongs count for nothing, and stop nothing
    odd = [{"status": "done", "kind": "clip", "engine": "h3_preview", "seconds": "long", "frames": 243}, {"status": "done", "kind": "clip", "engine": "h3_preview", "seconds": 100, "frames": "many"},
           {"status": "done", "kind": "clip", "engine": "h3_preview", "seconds": 5, "frames": float("inf")},
           {"status": "done", "kind": "image", "engine": "h3i", "seconds": 50, "width": "wide", "height": None, "target": "library", "inputs": "many"}]
    assert RL.longest_done(odd, "h3_preview")["frames"] == 243 and RL.estimate_minutes(odd, "clip", "h3_preview", frames=124) == pytest.approx(52.5 / 60)
    assert RL.picture_minutes(odd, "library", small, 0) is None and BG.longest_note(odd, "h3_preview", 294) != ""


def test_the_run_cards_and_the_budget_time_a_still_by_the_pictures_it_is_given(tmp_path):
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path)
    PR.save(root, PR.new("boat"))
    for secs, n in ((40, 1), (60, 2), (80, 4)):
        _ran(root, "boat", "image", "minimax_h3_image", secs, target={"kind": "still", "id": "S01"}, width=1536, height=2688, inputs=[{}] * n)
    _ran(root, "boat", "image", "minimax_h3_image", 20, target={"kind": "library", "id": "PL"}, width=1536, height=2688, inputs=[])
    r = Runner(str(tmp_path / "out"))
    one, two = SR.still_dry_run(root, "light", r, "S03",collage=False), SR.still_dry_run(root, "light", r, "S01")
    assert SR.still_dry_run(root, "light", r, "S03")["minutes"]==pytest.approx(60/60)
    assert RL.pictures_in(dict(inputs=[{}]*4,evidence=dict(order=[{}]*3)))==3
    assert (len(one["plan"]["inputs"]), len(two["plan"]["inputs"])) == (1, 2)  # a medium shot is given the character alone; a wide shot the place too
    assert one["minutes"] == pytest.approx(40 / 60) and two["minutes"] == pytest.approx(60 / 60)
    assert RUNS.dry_run(root, "light", r, "CH_KESARI", "design", new_design=True)["minutes"] == pytest.approx(20 / 60)  # a design is not timed by stills
    p["shots"]["S01"]["still"] = {"versions": [], "approved": None}  # S01's still is to be made again: two stills left, one from two pictures
    PR.save(root, p)
    b = API.view(root, "light")["budget"]
    assert b["rows"]["still:S03"] == 1.0 and b["rows"]["still:S01"] == 1.0 and b["stills"] == {"left": 2, "choose": 0, "minutes": 2.0, "unknown": 0}
    assert BG.still_pictures(p, "S01") == 2 and BG.still_pictures(p, "S99") is None
    assert BG.item_pictures({"refs_plan": {"refs": ["PL_A", "CH_B", "OB_C"]}}) == 3 and BG.item_pictures({"base": "CH_B"}) == 1 and BG.item_pictures({}) == 0


def test_a_clip_longer_than_any_that_has_finished_at_its_quality_says_so_and_a_shorter_one_does_not(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    assert not [n for n in SR.clip_dry_run(root, "light", r, "S02")["notes"] if "No clip this long" in n]  # nothing has finished: the time reads "not known yet"
    PR.save(root, PR.new("paper_boat"))
    _ran(root, "paper_boat", "clip", "h3_preview", 147, frames=141, width=544, height=960)
    _ran(root, "paper_boat", "clip", "h3_preview", 226, frames=243, width=544, height=960)
    _ran(root, "paper_boat", "clip", "h3_preview", 300, frames=328, width=544, height=960, status="failed")  # a failed run proves nothing
    _ran(root, "paper_boat", "clip", "h3_final", 1108, frames=141, width=768, height=1344)
    long, short = SR.clip_dry_run(root, "light", r, "S02"), SR.clip_dry_run(root, "light", r, "S01")
    assert long["prompt"]["frames"] == 294 and short["prompt"]["frames"] == 192
    assert ("No clip this long has finished at this quality on this computer: the longest is 243 frames (10.1 s), and this one is 294 (12.2 s). "
            "It may run out of memory after minutes of work. Shorten the shot, or close other programs first.") in long["notes"]
    assert not [n for n in short["notes"] if "No clip this long" in n] and not long["blocked"]  # it is advice: the clip can still be made
    final = SR.clip_dry_run(root, "light", r, "S01", quality="final")  # 192 frames at Final, where only 141 have finished
    assert [n for n in final["notes"] if "No clip this long" in n] == [
        "No clip this long has finished at this quality on this computer: the longest is 141 frames (5.9 s), and this one is 192 (8.0 s). "
        "It may run out of memory after minutes of work. Shorten the shot, or try it at Preview first."]
    assert RL.longest_done(RL.read_all(root), "h3_preview")["frames"] == 243 and RL.longest_done(RL.read_all(root), "h3_two_stage") is None


def test_every_log_is_read_once_and_a_log_that_cannot_be_read_does_not_cost_the_others(tmp_path, monkeypatch):
    root = str(tmp_path / "projects")
    for name in ("a", "b"):
        PR.save(root, PR.new(name))
    _ran(root, "a", "clip", "h3_preview", 100, frames=124)
    _ran(root, "b", "clip", "h3_preview", 200, frames=124)
    os.makedirs(os.path.join(root, "broken", "runs.jsonl"))  # a folder where a log should be
    os.makedirs(os.path.join(root, "_standin_out"))          # a folder that is not a project
    os.makedirs(os.path.join(root, "torn"))
    with open(os.path.join(root, "torn", "runs.jsonl"), "wb") as f:  # a log torn by a crash, with bytes that are not text
        f.write(b'{"ev": "start", "id": "x1", "kind": "clip", "engine": "h3_preview", "at": "2026-11-01T10:00:00", "status": "queued"}\n\xff\xfe not a line\n{"ev": "sta')
    folds = []
    real = RL._fold
    monkeypatch.setattr(RL, "_fold", lambda path: (folds.append(os.path.basename(os.path.dirname(path))), real(path))[1])
    runs = RL.read_all(root)
    assert sorted(r["project"] for r in runs if r["status"] == "done") == ["a", "b"] and RL.estimate_minutes(runs, "clip", "h3_preview", frames=124) == pytest.approx(150 / 60)
    assert [r["id"] for r in runs if r["project"] == "torn"] == []  # its one whole line has no target: not a run the estimates can count
    n = len(folds)
    assert RL.read_all(root) == runs and len(folds) == n  # asked again: no file is read again
    _ran(root, "a", "clip", "h3_preview", 300, frames=124)
    again = RL.read_all(root)
    assert len(again) == len(runs) + 1 and folds[n:] == ["a"]  # only the log that grew is read again
    assert API.view(root, "a")["budget"]["clips"]["left"] == 0  # and the project view still opens beside a broken neighbour


# ================================================================ (3) the budget: what is left and what it adds up to  [product-4, part 3]
def test_the_budget_adds_up_the_stills_and_clips_left_at_every_quality_that_has_finished_here(tmp_path):
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path)
    none = BG.budget(p, RL.read_all(root))
    assert none["stills"] == {"left": 1, "choose": 0, "minutes": 0.0, "unknown": 1} and none["clips"]["left"] == 3 and none["clips"]["qualities"] == [] and none["clips"]["shown"] is None
    # not known is said, never guessed; Kesari's three-view sheet (the film setting) is left to make too
    assert none["rows"] == {"library:CH_KESARI": None, "still:S03": None, "clip:S01": None, "clip:S02": None, "clip:S03": None}
    PR.save(root, PR.new("paper_boat"))
    _ran(root, "paper_boat", "image", "minimax_h3_image", 108, target={"kind": "still", "id": "S09"}, width=1536, height=2688, inputs=[{}] * BG.still_pictures(p, "S03"))
    _ran(root, "paper_boat", "clip", "h3_final", 1108, frames=141, width=768, height=1344)
    _ran(root, "paper_boat", "clip", "h3_preview", 243, frames=243, width=544, height=960)  # one second a frame
    b = API.view(root, "light")["budget"]
    assert b["stills"] == {"left": 1, "choose": 0, "minutes": 1.8, "unknown": 0} and b["library"] == {"left": 1, "minutes": 0.0, "unknown": 1}  # the sheet: no sheet has finished here
    frames = [192, 294, 124]  # 8 s, 12 s and 5 s on H3's grid
    assert b["clips"]["left"] == 3 and b["clips"]["frames"] == sum(frames) and b["clips"]["made_seconds"] == round(sum(frames) / 24, 1) and b["clips"]["shown"] == "preview"
    assert b["clips"]["seconds"] == 25.0  # the film still to make: the shots' own 8, 12 and 5 seconds
    assert b["clips"]["qualities"] == [
        {"id": "preview", "label": "Preview", "minutes": round(sum(frames) / 60, 2), "longest": 243, "over": 1},  # S02's 294 frames have never finished at Preview
        {"id": "final", "label": "Final", "minutes": round(sum(1108 / 141 * f / 60 for f in frames), 2), "longest": 141, "over": 2}]
    assert b["rows"] == {"library:CH_KESARI": None, "still:S03": 1.8, "clip:S01": 3.2, "clip:S02": 4.9, "clip:S03": 2.07}
    # a kept take is not left; a draft take waits for a choice and costs no engine time; this film's own newest clip sets the quality the rows show
    t = PR.add_take(root, p, "S01", _png(tmp_path / "s01.mp4", (1, 2, 3)), inputs=LK.clip_inputs(p, "S01"), seed=1)
    PR.keep_take(p, "S01", t["n"])
    PR.add_take(root, p, "S02", _png(tmp_path / "s02.mp4", (4, 5, 6)), inputs=LK.clip_inputs(p, "S02"), seed=1)
    PR.save(root, p)
    _ran(root, "light", "clip", "h3_final", 1500, frames=192, width=768, height=1344)
    b = API.view(root, "light")["budget"]
    assert (b["clips"]["left"], b["clips"]["review"], b["clips"]["frames"], b["clips"]["shown"]) == (1, 1, 124, "final") and set(b["rows"]) == {"library:CH_KESARI", "still:S03", "clip:S03"}


def test_the_budget_counts_a_carried_clips_frames_and_leaves_out_a_voice_card_and_an_extra_picture(tmp_path):
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path)
    p["shots"]["S02"]["join"] = "motion"
    assert BG.clip_frames(p, "S02") == SR.clip_dry_run.__globals__["CP"].frames_for(12 + 22 / 24) == 311  # the 22 carried frames are made too
    PR.add_item(p, "VO_KESARI", "voice", "Kesari")       # words: no picture to make
    PR.add_item(p, "OB_LAMP", "object", "Lamp")          # no shot uses it: the film does not wait for it
    PR.add_item(p, "CH_ANJANA", "person", "Anjana")
    p["shots"]["S03"]["uses"] = USES + [{"item": "CH_ANJANA", "role": "person"}]
    runs = [{"status": "done", "kind": "image", "engine": "e", "seconds": 60, "width": 1536, "height": 2688, "target": {"kind": "library", "id": "x"}}]
    b = BG.budget(p, runs)
    assert b["library"] == {"left": 2, "minutes": 1.0, "unknown": 1} and b["rows"]["library:CH_ANJANA"] == 1.0 and b["rows"]["library:CH_KESARI"] is None  # and Kesari's sheet
    assert b["rows"]["library:OB_LAMP"] is None and "library:VO_KESARI" not in b["rows"]  # a thing is made at another size: no run like it, so no minute


# ================================================================ (3) free memory before a press  [gap-7]
def test_a_run_card_says_what_is_free_and_warns_when_it_is_less_than_the_last_finished_run_started_with(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Mem(str(tmp_path / "out"))
    for card in (SR.clip_dry_run(root, "light", r, "S01"), SR.still_dry_run(root, "light", r, "S03"), RUNS.dry_run(root, "light", r, "CH_KESARI", "design", new_design=True)):
        assert card["memory"] is None  # the runner cannot tell: nothing is said
    r.now = _reading(15.2, 20.0)
    first = SR.clip_dry_run(root, "light", r, "S01")
    assert first["memory"]["free"] == "15.2 of 16.0 GB on the graphics card, 20.0 GB of memory (RAM)" and first["memory"]["warn"] == "" and first["memory"]["then"] is None
    run = go(SR.start_clip(root, "light", r, {"id": "S01", "confirm": "QUEUE"}))
    assert run["memory"] == _reading(15.2, 20.0)  # the reading the run started with is written down with it
    r.now = _reading(7.9, 9.0)
    assert SR.clip_dry_run(root, "light", r, "S01")["memory"]["warn"] == ""  # that run has not finished: there is nothing to hold this against yet
    r.finish("p1")
    assert RUNS.sync(root, "light", r)["arrived"] == [{"kind": "clip", "shot": "S01", "n": 1}]
    card = SR.clip_dry_run(root, "light", r, "S01")
    assert card["memory"]["free"] == "7.9 of 16.0 GB on the graphics card, 9.0 GB of memory (RAM)"
    assert card["memory"]["warn"] == ("Other programs are using 8.1 GB of the graphics card. The last clip of this size that finished here started with 15.2 GB of the card free, and 7.9 GB is free now. "
                                      "The last clip of this size that finished here started with 20.0 GB of memory (RAM) free, and 9.0 GB is free now. "
                                      "Expect this clip to be slower, or to fail. It can still be started.")
    assert card["memory"]["then"] == _reading(15.2, 20.0) and not card["blocked"] and card["memory"]["warn"] not in card["notes"]
    assert SR.clip_dry_run(root, "light", r, "S01", quality="final")["memory"]["warn"] == ""  # no finished clip of that size: nothing to hold it against
    r.now = _reading(15.0, 19.8)  # within half a gigabyte of the last run: free memory moves that much on its own
    assert SR.clip_dry_run(root, "light", r, "S01")["memory"]["warn"] == ""
    r.now = _reading(15.2, 9.0)
    assert SR.clip_dry_run(root, "light", r, "S01")["memory"]["warn"].startswith("The last clip of this size that finished here started with 20.0 GB of memory (RAM) free")


def test_a_start_is_never_refused_for_low_memory_and_a_runner_that_cannot_tell_changes_nothing(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    PR.save(root, PR.new("paper_boat"))
    _ran(root, "paper_boat", "clip", "h3_preview", 226, frames=243, width=544, height=960, memory=_reading(15.5, 24))
    _ran(root, "paper_boat", "image", "minimax_h3_image", 108, target={"kind": "still", "id": "S09"}, width=1536, height=2688, memory=_reading(15.5, 24))
    r = Mem(str(tmp_path / "out"))
    r.now = _reading(0.4, 0.3)  # almost nothing free
    clip, still, pic = SR.clip_dry_run(root, "light", r, "S01"), SR.still_dry_run(root, "light", r, "S03"), RUNS.dry_run(root, "light", r, "CH_KESARI", "design", new_design=True)
    assert "The last clip of this size" in clip["memory"]["warn"] and "The last still of this size" in still["memory"]["warn"] and "The last picture of this size" in pic["memory"]["warn"]
    assert not clip["blocked"] and not still["blocked"] and not pic["blocked"]
    a = go(SR.start_clip(root, "light", r, {"id": "S01", "confirm": "QUEUE"}))
    b = go(SR.start_still(root, "light", r, {"id": "S03", "confirm": "GENERATE"}))
    c = go(RUNS.start(root, "light", r, {"id": "CH_KESARI", "recipe": "design", "new_design": True, "confirm": "GENERATE"}))
    assert r.started == 3 and [x["status"] for x in (a, b, c)] == ["queued"] * 3 and all(x["memory"] == _reading(0.4, 0.3) for x in (a, b, c))
    with pytest.raises(PermissionError):  # and the confirm word is still the only thing that starts a run
        go(SR.start_clip(root, "light", r, {"id": "S02"}))
    assert r.started == 3

    class Broken(Runner):
        def memory(self):
            raise RuntimeError("the card did not answer")
    for runner in (Runner(str(tmp_path / "out2")), Broken(str(tmp_path / "out3"))):  # no memory() at all, and one that fails
        assert SR.clip_dry_run(root, "light", runner, "S02")["memory"] is None and BG.reading(runner) is None
        run = go(SR.start_clip(root, "light", runner, {"id": "S02", "confirm": "QUEUE"}))
        assert "memory" not in run and run["status"] == "queued"


def test_a_reading_is_numbers_only_and_a_part_the_runner_cannot_tell_is_left_out():
    class R:
        def __init__(self, m):
            self.m = m

        def memory(self):
            return self.m
    assert BG.reading(R({"vram_free": 8 * GB, "vram_total": 16 * GB, "ram_free": 12.5 * GB, "other": "x"})) == {"vram_free": 8 * GB, "vram_total": 16 * GB, "ram_free": int(12.5 * GB)}
    assert BG.reading(R({"ram_free": 4 * GB, "vram_free": None})) == {"ram_free": 4 * GB} and BG.free_words({"ram_free": 4 * GB}) == "4.0 GB of memory (RAM)"
    for bad in (None, "8 GB", {}, {"vram_free": "8"}, {"vram_free": -1}, {"vram_free": True}, {"vram_free": float("inf")}, {"vram_free": float("nan")}, {"ram_free": -float("inf")}):
        assert BG.reading(R(bad)) is None  # (infinity used to raise OverflowError here, and with it the run card)
    assert BG.reading(R({"vram_free": float("inf"), "vram_total": 16 * GB})) == {"vram_total": 16 * GB}
    assert BG.memory_card(None, [], "e", 1, 1) is None


# ================================================================ (4) a reject can carry a reason, said on the next run card  [product-6]
def test_a_reject_keeps_its_reason_and_the_next_run_card_says_it(tmp_path):
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    for n in (1, 2):
        PR.add_take(root, p, "S01", _png(tmp_path / f"t{n}.mp4", (n, 2, 3)), inputs=LK.clip_inputs(p, "S01"), seed=n)
    PR.save(root, p)
    said = lambda: [n for n in SR.clip_dry_run(root, "light", r, "S01")["notes"] if "was rejected" in n]
    assert said() == []
    t = RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "reject"))  # X: one key, no reason asked for
    assert t["status"] == "rejected" and "reject_reason" not in t and said() == []
    t = RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "reject", "motion"))  # the reason, chosen afterwards
    assert t["reject_reason"] == "motion" and PR.load(root, "light")["shots"]["S01"]["takes"][1]["reject_reason"] == "motion"
    assert said() == ["Take 2 was rejected for the motion. A new take gets a new seed. To change what moves, change the cut's words or its camera in Edit the shot."]
    RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "reject"))  # rejected again with nothing said: the reason stays
    assert said()[0].startswith("Take 2 was rejected for the motion.")
    RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "reject", "cut"))
    assert said()[0].startswith("Take 2 was rejected for the cut.")
    with pytest.raises(ValueError, match="one of: face, motion, cut, sound"):
        RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "reject", "ugly"))
    RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 1, "reject", "face"))  # an older take's reason is not the next card's business
    assert said()[0].startswith("Take 2 was rejected for the cut.")
    RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "reject", ""))  # the reason taken away
    assert "reject_reason" not in PR.load(root, "light")["shots"]["S01"]["takes"][1] and said() == []
    RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "reject", "sound"))
    t = RUNS.change(root, "light", lambda q: SR.take_action(q, "S01", 2, "keep"))  # kept after all: it has no reason any more
    assert t["status"] == "kept" and "reject_reason" not in t and said() == []
    with pytest.raises(ValueError, match="keep or reject"):
        SR.take_action(p, "S01", 1, "delete", "face")


# ================================================================ (4) the take's check  [product-6]
def _picture(path, kind, size=(272, 480)):
    """Two pictures that do not look alike: a lit doorway on a dark wall, and bright stripes."""
    im = Image.new("RGB", size, (24, 30, 44) if kind == "door" else (210, 190, 120))
    d = ImageDraw.Draw(im)
    if kind == "door":
        d.rectangle((90, 150, 180, 400), fill=(230, 180, 90))
        d.ellipse((40, 40, 110, 110), fill=(200, 210, 230))
        for y in range(420, 480, 12):
            d.line((0, y, size[0], y), fill=(60, 70, 90), width=3)
    else:
        for x in range(0, size[0], 34):
            d.rectangle((x, 0, x + 16, size[1]), fill=(40, 90, 160))
        d.ellipse((60, 300, 220, 460), fill=(180, 40, 40))
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    im.save(str(path))
    return str(path)


def _clip(path, first, second, cut_at=100, frames=148, sound="sine"):
    """A clip made with ffmpeg: `first` held until frame `cut_at`, then `second`, a hard cut. Sound: a tone, silence, or none."""
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    a, b = cut_at / 24, (frames - cut_at) / 24
    args = ["-loop", "1", "-framerate", "24", "-t", f"{a:.4f}", "-i", first, "-loop", "1", "-framerate", "24", "-t", f"{b:.4f}", "-i", second]
    if sound:
        args += ["-f", "lavfi", "-t", f"{frames / 24:.4f}", "-i", "sine=f=220:r=48000" if sound == "sine" else "anullsrc=r=48000:cl=stereo"]
    args += ["-filter_complex", "[0:v]scale=272:480,setsar=1,format=yuv420p[a];[1:v]scale=272:480,setsar=1,format=yuv420p[b];[a][b]concat=n=2:v=1:a=0[v]", "-map", "[v]"]
    args += (["-map", "2:a", "-c:a", "aac", "-ar", "48000", "-ac", "2"] if sound else ["-an"])
    subprocess.run([FF, "-v", "error", "-y"] + args + ["-frames:v", str(frames), "-r", "24", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", str(path)], check=True)
    return str(path)


def _checked(tmp_path, first="door", second="stripes", sound="sine", cut_s=4.0, lines=None, cut_at=100):
    """A film whose S02 has a take made with ffmpeg, brought in as a collected clip is. S02's still is the door."""
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path, lengths=(8, 6, 5), stills=("S01",))
    door, stripes = _picture(tmp_path / "pics" / "door.png", "door", (544, 960)), _picture(tmp_path / "pics" / "stripes.png", "stripes", (544, 960))
    PR.add_still(root, p, "S02", door, inputs=LK.still_inputs(p, "S02"))
    PR.approve_still(p, "S02", 1)
    p["shots"]["S02"]["cuts"][1]["start"] = cut_s
    if lines:
        p["shots"]["S02"]["lines"] = lines
    pics = {"door": door, "stripes": stripes}
    video = _clip(tmp_path / "raw" / "take.mp4", pics[first], pics[second], cut_at=cut_at, sound=sound)
    run = {"id": "r1", "target": {"kind": "clip", "id": "S02"}, "engine": "h3_preview", "quality": "preview", "seed": 5, "frames": 158, "width": 272, "height": 480,
           "still": {"n": 1, "file": p["shots"]["S02"]["still"]["versions"][0]["file"]}, "made_from": LK.clip_inputs(p, "S02"),
           "prompt": f"[Shot 1] A wide shot. [Shot 2] At 00:0{int(cut_s)}.{int(round(cut_s % 1 * 1000)):03d}, the camera cuts to a close-up."}
    SR.collect_clip(root, p, run, video, None)
    PR.save(root, p)
    return root, p


@needs_ffmpeg
def test_a_hard_cut_at_frame_100_is_found_there_and_said_against_the_time_that_was_asked(tmp_path):
    root, p = _checked(tmp_path)  # the cut was asked for at 4.0 s (frame 96) and the clip cuts at frame 100
    before = open(os.path.join(PR.folder(root, "light"), "project.json"), "rb").read()
    c = TC.check(root, "light", "S02", 1)
    m, _ = TC.measured(root, "light", p["shots"]["S02"]["takes"][0], last=143)
    assert c["measured"] and len(m["cuts"]) == 1 and abs(m["cuts"][0]["frame"] - 100) <= 1 and m["frames"] == 148 and m["last"] == 143
    texts = [l["text"] for l in c["lines"]]
    assert "Cut 2 lands 4 frames late: at 4.17 s (frame 100), where 4.00 s (frame 96) was asked for." in texts
    assert next(l for l in c["lines"] if l["text"].startswith("Cut 2"))["level"] == "warn"
    assert {"level": "ok", "text": "The first frame matches the still it was made from (version 1)."} in c["lines"]
    assert c["still"] == {"n": 1, "file": p["shots"]["S02"]["still"]["versions"][0]["file"]} and c["carried"] is None
    assert any(t.startswith("Sound: ") and "LUFS" in t for t in texts) and not any("no sound" in t or "silent" in t for t in texts)
    # the strip: the first frame, the second frame after the cut where it landed, the last frame; one cached file, served by name only
    assert c["strip"]["frames"] == [0, 102, 143] and c["strip"]["labels"] == ["First frame", "After cut 2", "Last frame"]  # the last frame that plays: the shot is 6 s
    with Image.open(TC.strip_path(root, "light", c["strip"]["file"])) as im:
        assert im.size == (136 * 3, 240)
    for bad in ("../project.json", "project.json", c["strip"]["file"].replace(".jpg", ".png"), ""):
        with pytest.raises(FileNotFoundError):
            TC.strip_path(root, "light", bad)
    # looking at a take writes nothing into the project, and it is measured once
    assert open(os.path.join(PR.folder(root, "light"), "project.json"), "rb").read() == before
    made = os.path.getmtime(TC.strip_path(root, "light", c["strip"]["file"]))

    def never(*a, **k):
        raise AssertionError("the take was measured a second time")
    old = TC.measure
    TC.measure = never
    try:
        assert TC.check(root, "light", "S02", 1) == c and os.path.getmtime(TC.strip_path(root, "light", c["strip"]["file"])) == made
    finally:
        TC.measure = old


@needs_ffmpeg
def test_a_cut_that_lands_on_time_is_said_so_and_a_jump_nobody_asked_for_is_named(tmp_path):
    root, p = _checked(tmp_path, cut_s=100 / 24)  # asked for where it lands
    c = TC.check(root, "light", "S02", 1)
    assert {"level": "ok", "text": "Cut 2 lands on time, at 4.17 s (frame 100)."} in c["lines"]
    t = p["shots"]["S02"]["takes"][0]
    t["provenance"]["prompt"] = "One shot, no cut."  # the wording was typed by hand: the shot's own cuts are what was asked
    p["shots"]["S02"]["cuts"] = p["shots"]["S02"]["cuts"][:1]
    m, _ = TC.measured(root, "light", t)
    assert TC.asked_cuts(t, p["shots"]["S02"]) == [] and TC.cut_lines(m, []) == [{"level": "warn", "text": "The picture jumps at 4.17 s (frame 100), where no cut was asked for."}]
    assert TC.cut_lines(m, [(2, 30)]) == [{"level": "warn", "text": "No cut was found near 1.25 s, where cut 2 was asked for."},
                                          {"level": "warn", "text": "The picture jumps at 4.17 s (frame 100), where no cut was asked for."}]
    assert TC.cut_lines(m, [], carried=120) == [{"level": "ok", "text": "The shot has no cut, and the picture never jumps."}]  # inside the carried frames: the clip before


@needs_ffmpeg
def test_a_first_frame_unlike_the_still_warns(tmp_path):
    root, p = _checked(tmp_path, first="stripes", second="door")  # the clip opens on another picture than its still
    c = TC.check(root, "light", "S02", 1)
    first = next(l for l in c["lines"] if l["text"].startswith("The first frame"))
    assert first["level"] == "warn" and first["text"].startswith("The first frame does not look like the still it was made from (version 1) (likeness 0.")


@needs_ffmpeg
def test_a_silent_clip_with_a_spoken_line_warns_and_so_does_a_clip_with_no_sound_at_all(tmp_path):
    lines = [{"speaker": "Kesari", "text": "Someone is still awake in the cave tonight"}]
    root, _ = _checked(tmp_path / "a", sound="silence", lines=lines)
    c = TC.check(root, "light", "S02", 1)
    tagged = TC.check(root, "light", "S02", 1, categories=True)
    assert any(line.get("category") == "sound" and line["level"] == "warn" for line in tagged["lines"])
    assert {"level": "warn", "text": "This take's sound is silent from start to end. The shot has 8 words to say, about 3.2 s of speech."} in c["lines"]
    root, _ = _checked(tmp_path / "b", sound=None, lines=lines)
    assert {"level": "warn", "text": "This take has no sound. The shot has 8 words to say, about 3.2 s of speech."} in TC.check(root, "light", "S02", 1)["lines"]
    root, _ = _checked(tmp_path / "c", sound="sine", lines=lines)  # a tone all the way through: enough sound for the words, and it says what that proves
    said = [l for l in TC.check(root, "light", "S02", 1)["lines"] if "words to say" in l["text"]]
    assert said == [{"level": "info", "text": "The shot has 8 words to say, about 3.2 s of speech; 6.2 s of this take is not silent. Rain or music counts too: listen for the words."}]


def test_enough_sound_for_the_words_is_measured_against_two_and_a_half_words_a_second():
    m = {"sound": {"there": True, "silent": False, "lufs": -23.1, "dbtp": -4.0, "heard_s": 2.0}}
    assert TC.sound_lines(m, 0) == [{"level": "info", "text": "Sound: -23.1 LUFS, peaks at -4 dBTP."}]
    assert TC.sound_lines(m, 10)[1] == {"level": "warn", "text": "The shot has 10 words to say, about 4.0 s of speech, and only 2.0 s of this take is not silent."}
    assert TC.sound_lines(m, 5)[1]["level"] == "info"  # 2 s of sound for 2 s of speech
    assert TC._silences("silence_start: 1.5\nsilence_end: 3.0 | silence_duration: 1.5\nsilence_start: 5.25\n", 6.0) == pytest.approx(2.25)  # one that runs to the end has no end


def test_where_the_picture_jumps_is_told_from_fast_movement():
    quiet = [0.4] * 60
    assert TC.find_cuts(quiet[:30] + [40.0] + quiet[30:]) == [{"frame": 31, "score": 40.0}]
    assert TC.find_cuts([9.0, 10.0, 11.0, 12.0, 11.0, 10.0, 9.0] * 8) == []          # everything moves fast: no frame stands out
    assert TC.find_cuts(quiet[:30] + [22.0, 35.0] + quiet[30:]) == [{"frame": 32, "score": 35.0}]  # a blended frame at the join: one cut, not two
    assert TC.find_cuts(quiet[:10] + [6.0] + quiet[10:]) == [] and TC.find_cuts([]) == []


def test_the_sharpness_line_says_soft_only_when_the_end_holds_far_less_detail():
    assert TC.sharp_lines({"sharp": [100.0, 90.0]}, False) == [{"level": "ok", "text": "The picture is as sharp at the end as at the start."}]
    assert TC.sharp_lines({"sharp": [100.0, 50.0]}, False) == [{"level": "info", "text": "The last frame holds less fine detail than the first (50 per cent of it)."}]
    assert TC.sharp_lines({"sharp": [100.0, 50.0]}, True) == []  # two framings and nothing measured inside the last one: nothing is said (tests/test_ads_w2_review.py)
    assert TC.sharp_lines({"sharp": [100.0, 30.0]}, False)[0] == {"level": "warn", "text": "The last frame holds much less fine detail than the first (30 per cent of it): the picture has gone soft by the end."}
    assert TC.sharp_lines({"sharp": None}, False) == [] and TC.sharp_lines({"sharp": [0.0, 5.0]}, False) == []


def test_the_check_never_raises_for_a_clip_it_cannot_read(tmp_path):
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path)
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"this is not a video at all" * 40)
    PR.add_take(root, p, "S01", str(broken), inputs=LK.clip_inputs(p, "S01"), seed=1)
    PR.add_take(root, p, "S01", _png(tmp_path / "old.webp", (1, 2, 3)), inputs=None, seed=None)  # a take that is a picture file
    t3 = PR.add_take(root, p, "S01", str(broken), inputs=None, seed=2)
    PR.save(root, p)
    os.remove(os.path.join(PR.folder(root, "light"), t3["file"]))  # its file is gone from the folder
    a, b, c = (TC.check(root, "light", "S01", n) for n in (1, 2, 3))
    assert not a["measured"] and len(a["lines"]) == 1 and a["lines"][0]["text"].startswith("This take could not be measured") and a["strip"] is None
    assert b["lines"] == [{"level": "info", "text": "This take could not be measured: it is not a video file."}]
    assert c["lines"] == [{"level": "info", "text": "This take could not be measured: its file is not in the project's media folder."}]
    for line in a["lines"] + b["lines"] + c["lines"]:
        assert str(tmp_path) not in line["text"] and "Traceback" not in line["text"]  # a sentence: never a path on this disk
    assert TC.check(root, "light", "S01", 1, ffmpeg=str(tmp_path / "no_ffmpeg.exe"))["measured"] is False  # and no ffmpeg is said, not raised
    with pytest.raises(KeyError, match="S01 has no take 9"):
        TC.check(root, "light", "S01", 9)
    with pytest.raises(ValueError, match="whole number"):
        TC.check(root, "light", "S01", "two")


@needs_ffmpeg
def test_a_carried_take_has_no_still_and_says_so_rather_than_compare(tmp_path):
    root, p = _checked(tmp_path)
    t = p["shots"]["S02"]["takes"][0]
    t["carry"] = {"from": "S01", "take": 1, "frames": 22, "sound": False, "start_f": 98, "out_f": 120, "sha256": "x"}
    PR.save(root, p)
    c = TC.check(root, "light", "S02", 1)
    assert c["carried"] == "S01" and c["still"] is None and c["measured"]
    assert c["lines"][0] == {"level": "info", "text": "This take carries on from S01's clip: it starts on that clip's last 22 frames, so it has no still to be held against."}
    assert not any(l["text"].startswith("The first frame") for l in c["lines"])


@needs_ffmpeg
def test_the_routes_answer_with_the_check_and_the_strip_and_a_reject_takes_its_reason(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    root, p = _checked(tmp_path)

    async def run():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "runner": Mem(str(tmp_path / "out"))})
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            j = await (await cl.get("/ads/api/shot/take_check", params={"name": "light", "id": "S02", "n": "1"})).json()
            assert j["ok"] and j["check"]["measured"] and j["check"]["strip"]["labels"] == ["First frame", "After cut 2", "Last frame"]
            pic = await cl.get("/ads/api/shot/take_strip", params={"name": "light", "file": j["check"]["strip"]["file"]})
            assert pic.status == 200 and pic.headers["Content-Type"] == "image/jpeg"
            bad = await cl.get("/ads/api/shot/take_strip", params={"name": "light", "file": "../project.json"})
            assert bad.status == 404 and (await bad.json())["error"] == "no such strip of frames in this project"
            gone = await cl.get("/ads/api/shot/take_check", params={"name": "light", "id": "S02", "n": "7"})
            assert gone.status == 404 and (await gone.json())["error"] == "S02 has no take 7."
            j = await (await cl.post("/ads/api/shot/take", json={"name": "light", "id": "S02", "n": 1, "action": "reject", "reason": "cut"})).json()
            assert j["take"]["status"] == "rejected" and j["take"]["reject_reason"] == "cut"
            card = await (await cl.get("/ads/api/shot/clip_plan", params={"name": "light", "id": "S02"})).json()
            assert any(n.startswith("Take 1 was rejected for the cut.") for n in card["notes"]) and card["memory"] is None
            view = await (await cl.get("/ads/api/project", params={"name": "light"})).json()
            assert view["budget"]["clips"]["left"] == 3 and view["budget"]["stills"]["left"] == 1
    go(run())


# ================================================================ the second reading of wave 2: eleven points, each reproduced before it was fixed
# ---------------------------------------------------------------- 1. one odd line in any film's log
ODD = {"a target that is a word": '{"ev":"start","id":"zz1","at":"2026-11-17T10:00:00","kind":"image","engine":"minimax_h3_image","status":"done","seconds":20,"width":768,"height":1344,"target":"library"}',
       "frames that are infinite": '{"ev":"start","id":"zz2","at":"2026-11-17T10:00:00","kind":"clip","engine":"h3_preview","status":"done","seconds":20,"frames":1e999,"target":{"kind":"clip","id":"S01"}}',
       "a line of 200,000 brackets": "[" * 200000, "a line that is a number": "12", "a line that is null": "null"}


@pytest.mark.parametrize("what", sorted(ODD))
def test_one_odd_line_in_any_films_log_stops_no_film_from_opening_and_no_start(tmp_path, what):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    PR.save(root, PR.new("other"))
    _ran(root, "other", "image", "minimax_h3_image", 30, target={"kind": "library", "id": "PL"}, width=1536, height=2688, inputs=[])
    _ran(root, "other", "clip", "h3_preview", 226, frames=243, width=544, height=960)
    with open(os.path.join(root, "other", "runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(ODD[what] + "\n")
    r = Mem(str(tmp_path / "out"))
    r.now = _reading(10, 20)
    runs = RL.read_all(root)
    assert len(runs) == 2 and all(isinstance(x["target"], dict) for x in runs)  # the odd line is skipped by itself: the two whole runs beside it still count
    assert len(RL.read(root, "other")) >= 2  # and the film's own reading does not raise on it either
    b = API.view(root, "light")["budget"]  # the film opens
    assert b["clips"]["qualities"][0]["id"] == "preview" and b["clips"]["qualities"][0]["longest"] == 243
    still, pic, clip = SR.still_dry_run(root, "light", r, "S03"), RUNS.dry_run(root, "light", r, "CH_KESARI", "design", new_design=True), SR.clip_dry_run(root, "light", r, "S01")
    assert clip["minutes"] == pytest.approx(226 / 243 * 192 / 60) and pic["minutes"] == pytest.approx(30 / 60) and still["minutes"] is None and not (still["blocked"] or pic["blocked"] or clip["blocked"])
    a, c = go(SR.start_still(root, "light", r, {"id": "S03", "confirm": "GENERATE"})), go(SR.start_clip(root, "light", r, {"id": "S01", "confirm": "QUEUE"}))
    assert r.started == 2 and a["status"] == c["status"] == "queued"


def test_whatever_goes_wrong_inside_the_advice_the_card_comes_back_and_the_start_goes_through(tmp_path, monkeypatch):
    """The estimate, the budget and the memory note are advice. They read logs other films wrote, so the second layer:
    when anything at all raises inside them, the card has no minutes, no note and no memory, and nothing is refused."""
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    PR.save(root, PR.new("other"))
    _ran(root, "other", "clip", "h3_preview", 226, frames=243, width=544, height=960, memory=_reading(15, 20))
    r = Mem(str(tmp_path / "out"))
    r.now = _reading(8, 9)

    def broken(*a, **k):
        raise RecursionError("maximum recursion depth exceeded")
    for name in ("estimate_minutes", "picture_minutes", "longest_done", "last_like"):
        monkeypatch.setattr(RL, name, broken, raising=False)
    clip, still, pic = SR.clip_dry_run(root, "light", r, "S02"), SR.still_dry_run(root, "light", r, "S03"), RUNS.dry_run(root, "light", r, "CH_KESARI", "design", new_design=True)
    for card in (clip, still, pic):
        assert card["minutes"] is None and card["memory"] is None and not card["blocked"]
    assert not [n for n in clip["notes"] if "No clip this long" in n]
    assert API.view(root, "light")["budget"] is None and API.view(root, "light")["summary"]["clips"]["of"] == 3  # the film opens, with no budget
    monkeypatch.setattr(RL, "read_all", broken)  # and the reading itself
    assert BG.runs(root) == [] and SR.clip_dry_run(root, "light", r, "S02")["minutes"] is None
    a, c = go(SR.start_still(root, "light", r, {"id": "S03", "confirm": "GENERATE"})), go(SR.start_clip(root, "light", r, {"id": "S02", "confirm": "QUEUE"}))
    assert r.started == 2 and a["status"] == c["status"] == "queued" and a["memory"] == _reading(8, 9)


# ---------------------------------------------------------------- 2. a log refused for a moment
def test_a_log_that_could_not_be_read_for_a_moment_is_read_again_and_not_kept_as_empty(tmp_path, monkeypatch):
    root = str(tmp_path / "projects")
    PR.save(root, PR.new("boat"))
    _ran(root, "boat", "clip", "h3_preview", 226, frames=243, width=544, height=960)
    real, held, tries, now = RL._fold, [True], [], [100.0]

    def fold(path):
        tries.append(path)
        if held[0]:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(path)
    monkeypatch.setattr(RL, "_fold", fold)
    monkeypatch.setattr(RL, "_clock", lambda: now[0], raising=False)
    pause = getattr(RL, "RETRY_S", 2.0)
    assert RL.read_all(root) == [] and len(tries) == 1          # another program holds the log just now
    assert RL.read_all(root) == [] and len(tries) == 1          # asked again at once: the log is not hammered
    held[0] = False
    now[0] += pause
    assert [x["frames"] for x in RL.read_all(root)] == [243] and len(tries) == 2  # the failed read was not kept as the answer
    assert len(RL.read_all(root)) == 1 and len(tries) == 2      # read: now it is kept until the log changes
    _ran(root, "boat", "clip", "h3_preview", 300, frames=294, width=544, height=960)
    held[0] = True
    assert [x["frames"] for x in RL.read_all(root)] == [243]    # held again as it grew: what was last read stands in meanwhile
    held[0] = False
    now[0] += pause
    assert [x["frames"] for x in RL.read_all(root)] == [243, 294]


# ---------------------------------------------------------------- 4. several looks at one unmeasured take at once
@needs_ffmpeg
def test_several_looks_at_one_unmeasured_take_measure_it_once_and_every_look_gets_the_notes(tmp_path, monkeypatch):
    root, p = _checked(tmp_path)
    real, calls = TC.measure, []

    def slow(*a, **k):
        calls.append(1)
        time.sleep(0.3)  # long enough for every look to arrive while the first is measuring
        return real(*a, **k)
    monkeypatch.setattr(TC, "measure", slow)
    out = []
    looks = [threading.Thread(target=lambda: out.append(TC.check(root, "light", "S02", 1))) for _ in range(4)]
    for t in looks:
        t.start()
    for t in looks:
        t.join()
    assert len(out) == 4 and all(c["measured"] for c in out) and all(c == out[0] for c in out)  # nobody is told "could not be measured"
    assert len(calls) == 1  # one look measured; the others waited and read the cache
    d = os.path.join(PR.folder(root, "light"), "cache", "takecheck")
    assert [f for f in os.listdir(d) if not (f.endswith(".json") or f.endswith("_first.png") or TC._STRIP.match(f))] == []  # no temporary file is left behind


def test_measures_that_cannot_be_written_down_leave_no_temporary_file(tmp_path, monkeypatch):
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path)
    t = PR.add_take(root, p, "S01", _png(tmp_path / "t.mp4", (1, 2, 3)), inputs=None, seed=1)
    PR.save(root, p)

    def measure(path, first, ffmpeg=None, last=None):
        os.makedirs(os.path.dirname(first), exist_ok=True)
        return {"v": TC.VERSION, "cuts": object()}  # something that cannot be written as JSON
    monkeypatch.setattr(TC, "measure", measure)
    with pytest.raises(TypeError):
        TC.measured(root, "light", t)
    assert os.listdir(os.path.join(PR.folder(root, "light"), "cache", "takecheck")) == []


# ---------------------------------------------------------------- 5. a jump exactly at a carried join
def test_a_carried_take_whose_picture_jumps_at_the_join_is_told_the_join_will_show():
    at = lambda f: {"frames": 148, "cuts": [{"frame": f, "score": 60.0}]}
    assert TC.cut_lines(at(22), [], carried=22) == [{"level": "warn", "text": "The picture jumps at frame 22, the first frame after the 22 carried from the clip before: the join will show in the film."}]
    assert TC.cut_lines(at(23), [], carried=22) == [{"level": "warn", "text": "The picture jumps at 0.96 s (frame 23), where no cut was asked for."}]
    assert TC.cut_lines(at(21), [], carried=22) == [{"level": "ok", "text": "The shot has no cut, and the picture never jumps."}]  # inside the carried frames: the clip before, cut off in the Cut


# ---------------------------------------------------------------- 6. a copy of a film
def test_a_copy_of_a_film_does_not_count_its_runs_twice(tmp_path):
    root = str(tmp_path / "projects")
    lib = {"kind": "library", "id": "PL"}
    PR.save(root, PR.new("a"))
    for _ in range(3):
        _ran(root, "a", "image", "h3i", 20, target=lib, width=768, height=1344, inputs=[])
    PR.save(root, PR.new("b"))
    for _ in range(2):
        _ran(root, "b", "image", "h3i", 60, target=lib, width=768, height=1344, inputs=[])
    _ran(root, "b", "clip", "h3_final", 600, frames=141, width=768, height=1344)
    PR.save(root, PR.new("zz"))
    _ran(root, "zz", "clip", "h3_preview", 100, frames=141, width=544, height=960)  # this computer's newest clip, in another film
    assert RL.picture_minutes(RL.read_all(root), "library", (768, 1344), 0) == pytest.approx(20 / 60)
    for copy in ("b copy", "b copy 2"):  # a copy of a film is its whole folder, run log and all
        shutil.copytree(os.path.join(root, "b"), os.path.join(root, copy))
    runs = RL.read_all(root)
    assert len(runs) == 7 and len({x["id"] for x in runs}) == 7
    assert RL.picture_minutes(runs, "library", (768, 1344), 0) == pytest.approx(20 / 60)  # counted twice more, b's two slow runs outweighed a's three
    assert [x["projects"] for x in runs if x["project"] == "b"] == [("b", "b copy", "b copy 2")] * 3
    copied = PR.load(root, "b")
    copied["name"] = "b copy 2"
    assert BG.budget(copied, runs)["clips"]["shown"] == "final"  # and the copy still knows the runs as its own: its rows are timed at its own quality
    runs[0]["seconds"] = 12345  # what a caller is handed is its own: the next caller does not see a change made to it
    assert 12345 not in [x["seconds"] for x in RL.read_all(root)]


# ---------------------------------------------------------------- 7. the strip and the lines speak of the same frame
def _fake_take(tmp_path, cuts, lengths=(8, 6, 5), prompt="[Shot 1] A. [Shot 2] At 00:04.000, the camera cuts to B.", frames=148):
    """A take whose measures are given by hand, so no ffmpeg is needed: check() is run on these numbers."""
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path, lengths=lengths)
    t = PR.add_take(root, p, "S02", _png(tmp_path / "fake.mp4", (5, 6, 7)), inputs=LK.clip_inputs(p, "S02"), seed=1, provenance={"prompt": prompt})
    t.update(frames=frames, width=272, height=480, audio=False)
    PR.save(root, p)
    m = {"v": TC.VERSION, "frames": frames, "seconds": round(frames / 24, 3), "width": 272, "height": 480, "cuts": [{"frame": f, "score": 60.0} for f in cuts], "last": frames - 1, "sharp": None,
         "sound": {"there": False, "silent": False, "lufs": None, "dbtp": None, "heard_s": None}}
    return root, m


def test_the_strip_shows_under_after_cut_the_frame_the_lines_speak_of(tmp_path, monkeypatch):
    root, m = _fake_take(tmp_path, cuts=[82, 96])  # an unplanned jump 14 frames before the cut, which lands on time
    asked = []
    monkeypatch.setattr(TC, "measured", lambda root, name, take, ffmpeg=None, last=None: (asked.append(last), (m, "no_first.png"))[1])
    monkeypatch.setattr(TC, "strip", lambda root, name, take, m, frames, ffmpeg=None: "0123456789ab_cdef0123.jpg")
    c = TC.check(root, "light", "S02", 1)
    texts = [l["text"] for l in c["lines"]]
    assert "Cut 2 lands on time, at 4.00 s (frame 96)." in texts and "The picture jumps at 3.42 s (frame 82), where no cut was asked for." in texts
    assert c["strip"]["frames"] == [0, 98, 143] and c["strip"]["labels"] == ["First frame", "After cut 2", "Last frame"]  # two frames after 96, not after 82
    assert TC.landings(m, [(2, 96)]) == ([(2, 96, {"frame": 96, "score": 60.0})], [{"frame": 82, "score": 60.0}], [])
    assert TC.landings(m, [(2, 96), (3, 90)])[0][1] == (3, 90, {"frame": 82, "score": 60.0})  # a jump is one cut's landing only


# ---------------------------------------------------------------- 8. a take's file that leads out of the project
@needs_ffmpeg
def test_a_takes_file_that_leads_out_of_the_project_is_not_read_and_nothing_of_it_is_kept(tmp_path):
    root, p = _checked(tmp_path)
    _clip(tmp_path / "elsewhere" / "private.mp4", str(tmp_path / "pics" / "stripes.png"), str(tmp_path / "pics" / "door.png"))
    p = PR.load(root, "light")
    t = p["shots"]["S02"]["takes"][0]
    t.update(file="../../elsewhere/private.mp4", sha256="ab" * 32)  # project.json is words: a file name in it can say anything
    PR.save(root, p)
    assert os.path.isfile(os.path.join(PR.folder(root, "light"), "..", "..", "elsewhere", "private.mp4"))
    c = TC.check(root, "light", "S02", 1)
    assert c["measured"] is False and c["strip"] is None and c["lines"] == [{"level": "info", "text": "This take could not be measured: its file is not in the project's media folder."}]
    d = os.path.join(PR.folder(root, "light"), "cache", "takecheck")
    assert not os.path.isdir(d) or os.listdir(d) == []  # no first frame, no measures and no strip of a file that is not the project's
    assert TC.strip(root, "light", t, {}, [0, 5]) is None and TC._media_file(root, "light", "../../elsewhere/private.mp4") is None
    assert TC._media_file(root, "light", "project.json") is None and TC._media_file(root, "light", p["shots"]["S02"]["still"]["versions"][0]["file"])
    p["shots"]["S02"]["still"]["versions"][0]["file"] = "../../pics/stripes.png"  # and a still's file is held to the same rule
    assert TC._still_of(root, "light", p, "S02", {"provenance": {"still": {"n": 1}}}) == (None, "")


# ---------------------------------------------------------------- 10. a reason that is not a word
def test_a_reason_that_is_not_a_word_is_refused_in_a_sentence_and_answers_400(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path)
    PR.add_take(root, p, "S01", _png(tmp_path / "t1.mp4", (1, 2, 3)), inputs=LK.clip_inputs(p, "S01"), seed=1)
    PR.save(root, p)
    for bad in (["face"], {"a": 1}, 0, 7.5, True, "Face", "ugly"):
        with pytest.raises(ValueError, match="one of: face, motion, cut, sound"):
            SR.take_action(p, "S01", 1, "reject", bad)
    assert "reject_reason" not in p["shots"]["S01"]["takes"][0]

    async def run():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "runner": Mem(str(tmp_path / "out"))})
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            for bad in (["face"], {"a": 1}, 0):
                x = await cl.post("/ads/api/shot/take", json={"name": "light", "id": "S01", "n": 1, "action": "reject", "reason": bad})
                assert x.status == 400 and (await x.json())["error"] == f"The reason for rejecting a take is one of: {', '.join(SR.REASONS)}."  # step 8 added the Look for lines
            assert PR.load(root, "light")["shots"]["S01"]["takes"][0]["status"] == "draft"  # a refused request changed nothing
    go(run())


# ---------------------------------------------------------------- 11. the frames that play, not the whole file
def test_a_jump_in_the_frames_the_cut_trims_is_not_called_a_jump(tmp_path, monkeypatch):
    root, m = _fake_take(tmp_path, cuts=[96, 146])  # the shot is 6 s: frames 0 to 143 play, and H3 made 148
    asked = []
    monkeypatch.setattr(TC, "measured", lambda root, name, take, ffmpeg=None, last=None: (asked.append(last), (m, "no_first.png"))[1])
    monkeypatch.setattr(TC, "strip", lambda root, name, take, m, frames, ffmpeg=None: "0123456789ab_cdef0123.jpg")
    c = TC.check(root, "light", "S02", 1)
    texts = [l["text"] for l in c["lines"]]
    assert asked == [143]  # sharpness at the end is read at the last frame that plays
    assert not [t for t in texts if "jumps" in t] and "Cut 2 lands on time, at 4.00 s (frame 96)." in texts
    assert "The clip runs 4 frames past the shot's length, which the Cut trims: what happens in them is not in the film." in texts
    assert c["strip"]["frames"] == [0, 98, 143] and c["strip"]["labels"][-1] == "Last frame"
    RUNS.change(root, "light", lambda q: q["shots"]["S02"].update(length_s=6.5))  # the shot made longer than the clip: all 148 frames play
    asked.clear()
    c = TC.check(root, "light", "S02", 1)
    assert asked == [147] and "The picture jumps at 6.08 s (frame 146), where no cut was asked for." in [l["text"] for l in c["lines"]] and c["strip"]["frames"][-1] == 147
    RUNS.change(root, "light", lambda q: (q["shots"]["S02"].update(length_s=6), PR.keep_take(q, "S02", 1), CUT.set_trim(q, "S02", in_f=97, out_f=140)))
    asked.clear()
    c = TC.check(root, "light", "S02", 1)  # a trim set by hand: the film starts on frame 97, so the cut at 96 is never seen
    # it is in the file, in frames the trim leaves out: that is said as a note, and it is not called missing (the review of wave 2, runs-1)
    assert asked == [139] and {"level": "info", "text": "Cut 2 is at 4.00 s (frame 96), in frames the trim in the Cut leaves out: it is in the clip's file and not in the film."} in c["lines"]
    assert not [l for l in c["lines"] if "No cut was found" in l["text"]] and c["strip"]["frames"][-1] == 139
    assert TC.cut_lines(m, [], end=144) == [{"level": "warn", "text": "The picture jumps at 4.00 s (frame 96), where no cut was asked for."},
                                           {"level": "info", "text": "The clip runs 4 frames past the shot's length, which the Cut trims: what happens in them is not in the film."}]
    assert TC.cut_lines(dict(m, cuts=m["cuts"][:1]), [(2, 96)], end=144) == [{"level": "ok", "text": "Cut 2 lands on time, at 4.00 s (frame 96)."}]  # nothing in the trimmed frames: nothing is said of them


@needs_ffmpeg
def test_sharpness_at_the_end_and_the_strips_last_frame_are_the_last_frame_that_plays(tmp_path):
    root, p = _checked(tmp_path, cut_s=1.0, cut_at=146)  # the door until frame 146, then stripes for the two frames past it
    t = p["shots"]["S02"]["takes"][0]
    c = TC.check(root, "light", "S02", 1)
    played, whole = TC.measured(root, "light", t, last=143)[0], TC.measured(root, "light", t)[0]
    assert played["last"] == 143 and whole["last"] == 147 and played["cuts"] == whole["cuts"] and abs(whole["cuts"][0]["frame"] - 146) <= 1
    assert played["sharp"][1] == pytest.approx(played["sharp"][0], rel=0.05)   # frame 143 is still the door, as sharp as frame 0
    assert whole["sharp"][1] != pytest.approx(whole["sharp"][0], rel=0.05)     # the file's last frame is another picture, which the film never shows
    texts = [l["text"] for l in c["lines"]]
    assert "The picture is as sharp at the end as at the start." in texts and not [x for x in texts if "jumps" in x]
    assert c["strip"]["frames"] == [0, 26, 143] and "The clip runs 4 frames past the shot's length, which the Cut trims: what happens in them is not in the film." in texts
