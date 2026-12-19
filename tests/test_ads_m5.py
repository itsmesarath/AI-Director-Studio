"""AI Director Studio, milestone 5: joins and the cut. Carried joins, trims, the edit list, sound lanes, the export.
The tests that cut and write real video use ffmpeg and are skipped where it is not installed; no engine runs anywhere."""
import asyncio
import os
import subprocess

import pytest
from PIL import Image

from ads import compile as CP
from ads import cut as CUT
from ads import links as LK
from ads import lint as LN
from ads import project as PR
from ads import runs as RUNS
from ads import shotruns as SR

FF = CUT.find_ffmpeg()
needs_ffmpeg = pytest.mark.skipif(not FF, reason="ffmpeg is not installed")


def _png(path, colour, size=(72, 128)):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    Image.new("RGB", size, colour).save(str(path), format="PNG")
    return str(path)


def _film(root, tmp_path, joins=("cut", "motion", "cut")):
    """Three shots in one scene (S03 in a second scene), with approved pictures and stills where a still is needed."""
    p = PR.new("joins")
    PR.add_item(p, "PL_CAVE", "place", "Cave")
    PR.add_item(p, "CH_KESARI", "person", "Kesari")
    PR.add_scene(p, "1", title="The cave", place="CAVE", light="NIGHT")
    PR.add_scene(p, "2", title="The hill", place="HILL", light="DAWN")
    uses = [{"item": "PL_CAVE", "role": "place"}, {"item": "CH_KESARI", "role": "person"}]
    cut = lambda size, action, start=0, end=5: {"start": start, "end": end, "size": size, "framing": size, "camera": "static", "subject": "Kesari", "action": action}
    PR.add_shot(p, "S01", "1", length_s=5, uses=uses, join=joins[0], cuts=[cut("WS", "Kesari walks into the cave")])
    PR.add_shot(p, "S02", "1", length_s=5, uses=uses, join=joins[1], cuts=[cut("WS", "Kesari kneels by the lamp", 0, 3), cut("CU", "Kesari looks up", 3, 5)])
    PR.add_shot(p, "S03", "2", length_s=5, uses=uses, join=joins[2], cuts=[cut("MS", "Kesari stands on the hill")])
    for i, iid in enumerate(p["library"]):
        PR.add_version(root, p, iid, _png(tmp_path / f"{iid}.png", (40 * i, 80, 120)), source="upload")
        PR.approve(p, iid, 1)
    for sid in p["shots"]:
        if LK.still_needed(p, sid):
            PR.add_still(root, p, sid, _png(tmp_path / f"{sid}.png", (9, 9, ord(sid[-1]))), inputs=LK.still_inputs(p, sid))
            PR.approve_still(p, sid, 1)
    PR.save(root, p)
    return p


def _take(root, p, sid, tmp_path, frames=124, carry=None, size=(544, 960), n=""):
    """A kept take recorded the way a collected clip is: its real length and size, and what it carried."""
    t = PR.add_take(root, p, sid, _png(tmp_path / f"{sid}{n}.mp4", (len(p["shots"][sid]["takes"]) + 3, 2, ord(sid[-1]))), inputs=LK.clip_inputs(p, sid), seed=1, carry=carry,
                    provenance={"quality": "preview" if size[0] == 544 else "final"})
    t.update(frames=frames, width=size[0], height=size[1], audio=True)
    PR.keep_take(p, sid, t["n"])
    return t


# ---------------------------------------------------------------- which frames play
def test_a_take_plays_for_the_shots_length_and_a_carried_take_starts_after_its_carried_frames(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    assert CUT.span(p, "S01") is None  # nothing kept yet
    _take(root, p, "S01", tmp_path)
    assert CUT.span(p, "S01") == {"in_f": 0, "out_f": 120, "total": 124, "carry": 0}  # 5 s of a 124-frame clip: H3's overshoot is cut off
    c = CUT.carry_plan(p, "S02")
    _take(root, p, "S02", tmp_path, frames=158, carry={k: c[k] for k in ("from", "take", "frames", "sound", "start_f", "out_f", "sha256")})
    assert CUT.span(p, "S02") == {"in_f": 22, "out_f": 142, "total": 158, "carry": 22}


def test_a_trim_set_by_hand_belongs_to_its_take_and_cannot_reach_into_the_carried_frames(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    with pytest.raises(ValueError, match="no kept clip"):
        CUT.set_trim(p, "S01", out_f=100)
    _take(root, p, "S01", tmp_path)
    assert CUT.set_trim(p, "S01", out_f=110)["out_f"] == 110 and CUT.set_trim(p, "S01", in_f=6)["in_f"] == 6
    for bad in ({"out_f": 125}, {"in_f": 105}):  # past the end of the file; shorter than half a second
        with pytest.raises(ValueError):
            CUT.set_trim(p, "S01", **bad)
    _take(root, p, "S01", tmp_path, n="b")  # a new kept take: the old trim was for other frames
    assert CUT.span(p, "S01")["out_f"] == 120 and CUT.span(p, "S01")["in_f"] == 0
    CUT.set_trim(p, "S01", out_f=100)
    assert CUT.set_trim(p, "S01")["out_f"] == 120  # both None: back to the planned trim
    c = CUT.carry_plan(p, "S02")
    _take(root, p, "S02", tmp_path, frames=158, carry={k: c[k] for k in ("from", "take", "frames", "sound", "start_f", "out_f", "sha256")})
    with pytest.raises(ValueError, match="repeat the clip before"):
        CUT.set_trim(p, "S02", in_f=10)


# ---------------------------------------------------------------- carried joins
def test_a_carried_shot_needs_no_still_and_waits_for_the_clip_before(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    assert LK.still_state(p, "S02") == {"state": "approved", "ready": True, "blocked_by": [], "reasons": [], "not_needed": True}
    assert not any(e["kind"] == "still" and e["id"] == "S02" for e in LK.next_list(p))
    assert LK.summary(p)["stills"] == {"done": 2, "of": 2}
    cs = LK.clip_state(p, "S02")
    assert not cs["ready"] and cs["blocked_by"] == ["S01 has no kept clip to continue from"]
    assert CUT.carry_plan(p, "S01") is None and CUT.carry_plan(p, "S03") is None  # a cut; and the film's first shot never carries
    assert CUT.carry_plan(p, "S02")["blocked"] == "S01 has no kept clip to continue from."
    _take(root, p, "S01", tmp_path)
    c = CUT.carry_plan(p, "S02")
    assert not c["blocked"] and (c["from"], c["take"], c["frames"], c["sound"]) == ("S01", 1, 22, False)
    assert (c["start_f"], c["out_f"]) == (98, 120) and (c["width"], c["height"]) == (544, 960)  # the 22 frames just before S01's end in the film
    PR.set_join(p, "S02", "motion_sound")
    assert (CUT.carry_plan(p, "S02")["frames"], CUT.carry_plan(p, "S02")["start_f"], CUT.carry_plan(p, "S02")["sound"]) == (39, 81, True)
    kept = CUT.kept(p, "S01")
    kept["audio"] = False
    assert "no sound to carry" in CUT.carry_plan(p, "S02")["blocked"]
    kept["audio"], kept["frames"] = True, 30
    p["shots"]["S01"]["length_s"] = 1
    assert "shorter than the 39 frames" in CUT.carry_plan(p, "S02")["blocked"]


def test_a_carried_clip_needs_redoing_when_the_clip_before_or_its_end_point_changes(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    _take(root, p, "S01", tmp_path)
    c = CUT.carry_plan(p, "S02")
    carry = {k: c[k] for k in ("from", "take", "frames", "sound", "start_f", "out_f", "sha256")}
    _take(root, p, "S02", tmp_path, frames=158, carry=carry)
    assert LK.clip_state(p, "S02")["state"] == "approved" and LK.clip_inputs(p, "S02")["still"] is None and LK.clip_inputs(p, "S02")["prev_out"] == 120
    CUT.set_trim(p, "S01", out_f=110)  # S01 now ends ten frames earlier: S02 starts on frames that are no longer the end
    r = LK.clip_state(p, "S02")
    assert r["state"] == "needs_redoing" and "S01 now ends on a different frame" in r["reasons"][0]
    CUT.set_trim(p, "S01")
    assert LK.clip_state(p, "S02")["state"] == "approved"
    _take(root, p, "S01", tmp_path, n="b")
    assert "S01's kept clip changed" in LK.clip_state(p, "S02")["reasons"][0]
    # a clip made from a still on a shot that is set to carry says so
    q = _film(str(tmp_path / "pr2"), tmp_path)
    _take(str(tmp_path / "pr2"), q, "S01", tmp_path, n="c")
    _take(str(tmp_path / "pr2"), q, "S02", tmp_path, n="c")
    assert LK.clip_state(q, "S02")["reasons"] == ["this clip starts from a still, and the shot is set to carry on from S01"]


def test_the_carried_clips_prompt_has_no_picture_line_and_its_cut_times_move_later(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    _take(root, p, "S01", tmp_path)
    plain = CP.clip_prompt(p, "S01")
    assert plain["mode"] == "first_frame" and plain["text"].startswith(CP.ALIGN_FIRST)
    c = CP.clip_prompt(p, "S02", carry=CUT.carry_plan(p, "S02"))
    assert c["mode"] == "carry" and c["text"].startswith("integrated_multimodal_description: [Shot 1] ") and "<Picture" not in c["text"] and c["alignment"] == ""
    assert "The shot continues as one unbroken take from where the clip before ended, in a wide shot of Kesari: Kesari kneels by the lamp." in c["text"]
    assert "[Shot 2] At 00:03.917, the camera cuts to a close-up of Kesari" in c["text"]  # 3 s into the shot, plus the 22 carried frames
    assert c["frames"] == CP.frames_for(5 + 22 / 24) == 158 and "opening frames kept exactly" in c["text"]
    assert not CP.BAN.search(c["text"]) and "overall_soundscape:" in c["text"] and "non_diegetic_music:" in c["text"]
    PR.set_join(p, "S02", "motion_sound")
    assert "At 00:04.625" in CP.clip_prompt(p, "S02", carry=CUT.carry_plan(p, "S02"))["text"]  # 39 frames


def test_lint_knows_a_carried_join_is_not_a_cut(tmp_path):
    p = _film(str(tmp_path / "pr"), tmp_path, joins=("cut", "motion", "motion"))
    rules = {(w["shot"], w["rule"]) for w in LN.lint(p)}
    assert ("S03", "carry_scene") in rules  # another scene: another place and light
    assert ("S02", "carry_framing") not in rules and ("S02", "jump_cut") not in rules  # same wide framing carried on: no cut, so no jump
    p["shots"]["S02"]["cuts"][0].update(size="CU", framing="CU")
    w = next(x for x in LN.lint(p) if x["rule"] == "carry_framing")
    assert w["shot"] == "S02" and "starts as close-ups and S01 ends as wide shots" in w["text"]


# ---------------------------------------------------------------- the run card and the run
class Runner:
    """Records what a clip run is given. finish() writes a real clip with ffmpeg: a carried one opens with its given frames."""
    confirm, clip_confirm = "GENERATE", "QUEUE"

    def __init__(self, out):
        self.out, self.jobs, self.started = out, {}, 0
        os.makedirs(out, exist_ok=True)

    def engines(self):
        return []

    def clip_profiles(self):
        return {"preview": {"width": 160, "height": 288, "steps": 4, "label": "Preview"}, "final": {"width": 320, "height": 576, "steps": 20, "label": "Final"}}

    async def start_clip(self, name, job, first_frame, tail=None):
        self.started += 1
        self.jobs[f"p{self.started}"] = {"job": job, "first": first_frame, "tail": tail}
        return f"p{self.started}"

    def clip_status(self, pid):
        j = self.jobs[pid]
        return ("done", [j["file"]], None, 100) if j.get("file") else ("pending", [], None, 40)

    def finish(self, pid, tone=220):
        j = self.jobs[pid]
        job = j["job"]
        w, h, n = job["width"], job["height"], job["frames"]
        out = os.path.join(self.out, pid + ".mp4")
        enc = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", out]
        if j["tail"]:
            c = job["carry"]["frames"]
            fc = (f"[0:v]scale={w}:{h},setsar=1,fps=24,format=yuv420p[v0];testsrc2=s={w}x{h}:r=24:d={(n - c) / 24:.4f},format=yuv420p[v1];[v0][v1]concat=n=2:v=1:a=0[v];"
                  f"sine=f={tone}:r=48000:d={n / 24:.4f},aformat=channel_layouts=stereo[a]")
            args = ["-i", j["tail"], "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-frames:v", str(n)]
        else:
            args = ["-f", "lavfi", "-i", f"testsrc=s={w}x{h}:r=24:d={n / 24:.4f}", "-f", "lavfi", "-i", f"sine=f={tone}:r=48000:d={n / 24:.4f}", "-frames:v", str(n)]
        subprocess.run([FF, "-v", "error", "-y"] + args + enc, check=True)
        j["file"] = out


def _framemd5(path, a, b):
    r = subprocess.run([FF, "-v", "error", "-i", path, "-vf", f"trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS", "-an", "-pix_fmt", "yuv420p", "-f", "framemd5", "-"], stdout=subprocess.PIPE, check=True)
    return [l.split(",")[-1].strip() for l in r.stdout.decode().splitlines() if l and not l.startswith("#")]


@needs_ffmpeg
def test_two_clips_join_through_a_carried_join_and_the_film_exports(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path, joins=("cut", "motion_sound", "cut"))
    r = Runner(str(tmp_path / "out"))
    # S01: an ordinary clip from its still
    asyncio.run(SR.start_clip(root, "joins", r, {"id": "S01", "confirm": "QUEUE"}))
    assert r.jobs["p1"]["tail"] is None and r.jobs["p1"]["first"].endswith(".png") and r.jobs["p1"]["job"]["carry"] is None
    r.finish("p1", tone=220)
    RUNS.sync(root, "joins", r)
    p = PR.load(root, "joins")
    t1 = p["shots"]["S01"]["takes"][0]
    assert (t1["frames"], t1["width"], t1["height"], t1["audio"]) == (124, 160, 288, True)  # read from the file itself
    # S02 carries on: blocked until S01 is kept, then a run card that says what it starts from
    assert SR.clip_dry_run(root, "joins", r, "S02")["blocked"] == "S01 has no kept clip to continue from."
    with pytest.raises(ValueError):
        asyncio.run(SR.start_clip(root, "joins", r, {"id": "S02", "confirm": "QUEUE"}))
    RUNS.change(root, "joins", lambda q: PR.keep_take(q, "S01", 1))
    card = SR.clip_dry_run(root, "joins", r, "S02")
    assert not card["blocked"] and card["still"] is None and card["carry"]["frames"] == 39 and card["prompt"]["mode"] == "carry"
    assert any("Carries on from S01: the last 39 frames (1.6 s) of its kept clip, with their sound," in n for n in card["notes"])
    assert not os.path.isdir(os.path.join(PR.folder(root, "joins"), "cache", "tails"))  # a run card writes nothing
    assert "same size" in SR.clip_dry_run(root, "joins", r, "S02", quality="final")["blocked"]  # size never changes inside a chain
    with pytest.raises(PermissionError):
        asyncio.run(SR.start_clip(root, "joins", r, {"id": "S02", "confirm": "GENERATE"}))
    asyncio.run(SR.start_clip(root, "joins", r, {"id": "S02", "confirm": "QUEUE"}))
    j = r.jobs["p2"]
    assert r.started == 2 and j["first"] is None and j["job"]["still"] is None and j["job"]["frames"] == 175  # 5 s + 39 frames, on H3's grid
    assert j["job"]["carry"] == {"from": "S01", "take": 1, "frames": 39, "sound": True, "start_f": 81, "out_f": 120, "sha256": t1["sha256"]}
    # the carried frames are S01's frames 81 to 119 exactly, with their sound
    tail = CUT.probe(j["tail"])
    assert (tail["frames"], tail["width"], tail["height"], tail["audio"]) == (39, 160, 288, True)
    assert _framemd5(j["tail"], 0, 39) == _framemd5(os.path.join(PR.folder(root, "joins"), t1["file"]), 81, 120)
    r.finish("p2", tone=330)
    assert RUNS.sync(root, "joins", r)["arrived"] == [{"kind": "clip", "shot": "S02", "n": 1}]
    RUNS.change(root, "joins", lambda q: PR.keep_take(q, "S02", 1))
    p = PR.load(root, "joins")
    assert p["shots"]["S02"]["takes"][0]["carry"]["frames"] == 39 and LK.clip_state(p, "S02")["state"] == "approved"
    # the cut: S01 whole, then S02 from after its carried frames; S03 has no clip yet
    el = CUT.edit_list(p)
    assert [(c["shot"], c["in_f"], c["out_f"], c["start_f"], c["join"]) for c in el["clips"]] == [("S01", 0, 120, 0, "cut"), ("S02", 39, 159, 120, "motion_sound")]
    assert el["missing"] == ["S03"] and el["frames"] == 240 and el["seconds"] == 10.0 and (el["width"], el["height"]) == (160, 288) and not el["warnings"]
    # a lane of your own sound under the film, then the export
    wav = str(tmp_path / "music.wav")
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=110:r=48000:d=4", wav], check=True)
    lane = RUNS.change(root, "joins", lambda q: CUT.add_lane(root, q, "My Theme.wav", open(wav, "rb").read()))
    assert lane == {"n": 1, "label": "My Theme", "file": "media/sound/lane_01.wav", "start_s": 0.0, "level_db": -12.0, "on": True, "seconds": 4.0}
    seen = []
    res = CUT.export_film(root, "joins", on_progress=seen.append)
    film = os.path.join(PR.folder(root, "joins"), res["file"])
    made = CUT.probe(film)
    assert res["file"].startswith("media/exports/joins_") and (made["frames"], made["width"], made["height"], made["audio"]) == (240, 160, 288, True)
    assert res["clips"] == 2 and res["missing"] == ["S03"] and res["lanes"] == ["My Theme"] and seen and max(seen) <= 99
    assert [(e["shot"], e["in_f"], e["out_f"]) for e in res["edit"]] == [("S01", 0, 120), ("S02", 39, 159)]
    out = subprocess.run([FF, "-hide_banner", "-nostats", "-i", film, "-af", "loudnorm=print_format=json", "-f", "null", "-"], stderr=subprocess.PIPE)
    loud = CUT.parse_loudness(out.stderr.decode("utf-8", "replace"))
    assert abs(float(loud["input_i"]) - CUT.LOUD["I"]) < 1.0 and float(loud["input_tp"]) <= CUT.LOUD["TP"] + 0.05  # mastered to -14 LUFS, peaks under -1 dBTP
    RUNS.change(root, "joins", lambda q: CUT.record_export(q, res))
    assert PR.load(root, "joins")["cut"]["exports"][0]["file"] == res["file"]
    # a new kept take of S01 breaks the join: the cut says so and plays S02 as a plain cut
    asyncio.run(SR.start_clip(root, "joins", r, {"id": "S01", "confirm": "QUEUE", "seed": 2}))
    r.finish("p3", tone=260)
    RUNS.sync(root, "joins", r)
    RUNS.change(root, "joins", lambda q: PR.keep_take(q, "S01", 2))
    el = CUT.edit_list(PR.load(root, "joins"))
    assert el["clips"][1]["join"] == "cut" and el["clips"][1]["in_f"] == 39 and "plays as a plain cut until the clip is made again" in el["warnings"][0]["text"]


# ---------------------------------------------------------------- the edit list, lanes, the export graph
def test_the_edit_list_warns_about_mixed_sizes_and_keeps_film_order(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path, joins=("cut", "cut", "cut"))
    assert CUT.edit_list(p) == {"clips": [], "missing": ["S01", "S02", "S03"], "frames": 0, "seconds": 0.0, "width": 0, "height": 0, "warnings": [], "of": 3}
    _take(root, p, "S03", tmp_path, size=(768, 1344))
    _take(root, p, "S01", tmp_path)
    el = CUT.edit_list(p)
    assert [c["shot"] for c in el["clips"]] == ["S01", "S03"] and el["missing"] == ["S02"] and (el["width"], el["height"]) == (768, 1344)
    assert el["clips"][1]["start_f"] == 120 and "not all one size" in el["warnings"][0]["text"] and "S01 is smaller" in el["warnings"][0]["text"]
    CUT.set_level(p, "S01", -6)
    assert CUT.edit_list(p)["clips"][0]["level_db"] == -6.0
    with pytest.raises(ValueError):
        CUT.set_level(p, "S01", 40)


def test_sound_lanes_are_your_own_files_with_a_start_and_a_level(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    with pytest.raises(ValueError, match="WAV, MP3"):
        CUT.add_lane(root, p, "voice.txt", b"x")
    a = CUT.add_lane(root, p, "rain bed.mp3", b"abc", label="Rain")
    b = CUT.add_lane(root, p, "theme.flac", b"abcd")
    assert (a["n"], a["label"], b["n"], b["label"]) == (1, "Rain", 2, "theme") and os.path.isfile(os.path.join(PR.folder(root, "joins"), a["file"]))
    assert CUT.set_lane(p, 2, start_s=12.5, level_db=-18, on=False) == dict(b, start_s=12.5, level_db=-18.0, on=False)
    for bad in ({"start_s": -1}, {"level_db": 30}):
        with pytest.raises(ValueError):
            CUT.set_lane(p, 1, **bad)
    CUT.remove_lane(p, 1)
    assert [l["n"] for l in CUT.lanes(p)] == [2] and os.path.isfile(os.path.join(PR.folder(root, "joins"), a["file"]))  # out of the cut; the file is not deleted
    with pytest.raises(KeyError):
        CUT.remove_lane(p, 1)


def test_the_export_graph_trims_every_clip_mixes_the_lanes_and_masters_the_sound(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path, joins=("cut", "cut", "cut"))
    _take(root, p, "S01", tmp_path)
    _take(root, p, "S02", tmp_path)["audio"] = False
    el = CUT.edit_list(p)
    lanes = [{"n": 1, "file": "media/sound/lane_01.wav", "start_s": 2.5, "level_db": -12.0, "on": True}, {"n": 2, "file": "x.wav", "on": False}]
    measure = CUT.export_graph(el, lanes, None, video=False)
    assert "[0:a]atrim=start=0.000000:end=5.000000" in measure and "anullsrc=r=48000:cl=stereo,atrim=duration=5.000000[a1]" in measure  # a clip without sound plays silent
    assert "[a0][a1]concat=n=2:v=0:a=1[clips]" in measure and "[2:a]" in measure and "adelay=2500:all=1[m0]" in measure and "[3:a]" not in measure
    # aims 1 dB under the -1 dBTP limit; the measuring pass carries no picture
    assert "amix=inputs=2:duration=first:normalize=0[mix]" in measure and measure.endswith("[mix]loudnorm=I=-14:TP=-2:LRA=11:print_format=json[a]") and ":v]" not in measure
    m = {"input_i": "-23.1", "input_tp": "-6.0", "input_lra": "3.0", "input_thresh": "-33.4", "target_offset": "0.2"}
    final = CUT.export_graph(el, lanes, m, video=True)
    assert "[0:v]trim=start_frame=0:end_frame=120,setpts=PTS-STARTPTS,fps=24,scale=544:960" in final and "[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][clips]" in final
    assert "measured_I=-23.1" in final and "linear=true" in final
    assert final.endswith(f"linear=true,alimiter=limit={CUT.LIMIT:g}:attack=5:release=50:level=false,aresample=48000[a]") and 0.80 < CUT.LIMIT < 0.83  # then a limiter holds the peaks
    assert CUT.export_graph(el, [], {}, video=True).endswith("[clips]anull[a]")  # a silent film is left as it is
    assert CUT.parse_loudness('x\n{\n"input_i" : "-inf",\n"input_tp" : "-inf"\n}\n') == {}
    with pytest.raises(ValueError, match="nothing to export"):
        CUT.export_film(root, "empty", ffmpeg="ffmpeg") if PR.save(root, PR.new("empty")) else None
