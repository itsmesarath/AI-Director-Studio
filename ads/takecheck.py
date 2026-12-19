"""A take beside its still, with measured notes. No engine: ffmpeg reads the clip, numpy and Pillow do the rest.

What used to be found by hand on two clips, and is needed on every take of a film: is the first frame the still the
clip was made from, where did each cut really land, has the picture gone soft by the end, is there sound, and is
there enough of it for the words. check() answers in plain lines. They are advice: nothing here keeps, rejects or
changes a take, and nothing is written into the project.

It is asked for when a take is looked at, never when a take is brought in (that must not wait for it, or fail on
it). What ffmpeg measures belongs to the take's file, so it is read once and kept in the project's cache folder by
the take's hash; the lines are worked out each time from those numbers and the shot as it stands. A clip that cannot
be read gets one line that says so: check() does not raise for it.

Three things it holds to. It measures the frames the film shows (cut.span): H3 makes clips in fixed lengths, and what
lies past the shot's length is trimmed in the Cut, so the end it looks at is the last frame that plays, and a jump in
frames nobody will see is not called one. It reads a take's file only inside the project's `media` folder, as the
media route does. And one take is measured by one look at a time in this server: the others wait and read the cache.

The measures of likeness and sharpness are the old app's (cs_core.compare, cs_core.sharpness), with its thresholds.

Four readings came with wave 2 of the continuity plan (2026-11-20), as advice lines like the rest; none is a gate:
  - drift inside the take: the average lightness and colour (CIELAB, colour.lab_mean) of the last frame that plays
    against the first frame of the same framing;
  - drift across the scene: the take against the kept clip of the scene's first shot that has one;
  - burn: a rise in the finest band of detail (texture_of) from the start of the framing to its end;
  - holds: runs of frames that do not change at all (find_holds), and above all one right after a carried join.
They are our own code. The starting steps (lightness 10, colour 8, texture 0.25) are KadoBOT's numbers for other
models (ComfyUI-H3-Continuity-Studio); no code or text of it is used here. They are to be set again on our own takes.
"""
import hashlib
import json
import os
import re
import tempfile
import threading

import numpy as np
from PIL import Image

try:
    from .. import cs_core as CORE
except (ImportError, ValueError):  # tests and the dev server import `ads` as a top-level package
    import cs_core as CORE

from . import colour as COL
from . import compile as CP
from . import cut as CUT
from . import project as PR

VERSION = 4               # of what is measured: a change here measures every take again
LIGHT_STEP = 10.0         # a change of average lightness (L*, 0 to 100) this large is said as drift; half of it as a little
COLOUR_STEP = 8.0         # a change of average colour (the distance in a*-b*) this large is said as drift; half of it as a little
TEXTURE_STEP = 0.25       # the finest band of detail grown by this part of itself by the end: said as burn
HOLD_D = 0.35             # two frames (64 px wide, grey) that differ by less than this (of 255) are the same picture
HOLD_N = 8                # this many frames in a row that do not change are a hold (a third of a second)
HOLD_LONG = 24            # a hold of a second or more is a warning; a shorter one is a note
JOIN_NEAR = 3             # a hold that starts within this many frames of a carried join is the join's
FPS = CUT.FPS
SMALL = 64                # the width every frame is read at to find the cuts
ENDS = 288                # the width the first and the last frame are read at
JUMP, TIMES = 8.0, 4.0    # a cut: two frames in a row differ by this much (of 255), and by this many times what is usual round them
AFTER = 3                 # a jump is held against the pictures this many frames either side of it: a flash has gone by then
NEAR = 18                 # a cut found within this many frames of a planned one is that cut
FRAMING_MIN = 12          # the last framing of a take is judged for softness only when it plays at least this many frames
LATE = 2                  # a cut more than this many frames off its time is said as late or early
SILENCE = "silencedetect=noise=-50dB:d=0.25"
WORDS_PER_S = 2.5
TH = CORE.DEFAULT_SETTINGS["check_thresholds"]
_STRIP = re.compile(r"^[0-9a-f]{12}_[0-9a-f]{8}\.jpg$")


class Unmeasured(Exception):
    """The take cannot be measured, for a reason that can be said in a sentence."""


def _dir(root, name):
    return os.path.join(PR.folder(root, name), "cache", "takecheck")


def _media_file(root, name, rel):
    """The file `rel` names, when it lies inside the project's media folder and is there; else None.
    A take's `file` is words in project.json: one that leads out of the project is not followed (api.media_path's rule)."""
    folder = PR.folder(root, name)
    base = os.path.realpath(os.path.join(folder, "media"))
    path = os.path.realpath(os.path.join(folder, str(rel).replace("\\", "/")))
    try:
        inside = os.path.commonpath([path, base]) == base
    except ValueError:  # another drive
        inside = False
    return path if inside and os.path.isfile(path) else None


_locks, _guard = {}, threading.Lock()


def _lock(root, name, take):
    """One lock per take in this server: a take is measured, and its strip made, by one look at a time."""
    key = (os.path.normcase(os.path.abspath(_dir(root, name))), str(take["sha256"])[:12])
    with _guard:
        return _locks.setdefault(key, threading.RLock())


def _put(tmp, dst):
    """Put a finished temporary file in its place. When Windows refuses because the file is there and being read,
    another look made the same file first: theirs is used."""
    try:
        os.replace(tmp, dst)
    except OSError:
        if not os.path.isfile(dst):
            raise


def _line(level, text):
    return {"level": level, "text": text}


def _at(frame):
    return f"{frame / FPS:.2f} s"


# ---------------------------------------------------------------- what ffmpeg reads from the file (kept by the take's hash)
def texture_of(gray):
    """How much there is in the finest band of detail of a grey picture (an H x W array, at the clip's own size): the
    average size of what is left when each 2 x 2 block is replaced by its mean. Burn (crisp noise, hard edges growing
    over a clip) raises it; softness lowers it."""
    g = np.asarray(gray, dtype=np.float32)
    h, w = g.shape[0] // 2 * 2, g.shape[1] // 2 * 2
    if h < 2 or w < 2:
        return 0.0
    g = g[:h, :w]
    block = g.reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))
    return round(float(np.abs(g - np.repeat(np.repeat(block, 2, axis=0), 2, axis=1)).mean()), 4)


def find_holds(diffs):
    """Where the picture does not change at all. `diffs[i]` is how much frame i+1 differs from frame i (0 to 255).
    -> [{"from": the first frame of the hold, "to": its last frame}] for every run of at least HOLD_N frames in a row
    whose every step is under HOLD_D. A slow move still changes a little from frame to frame; a frozen picture does not."""
    out, start = [], None
    d = [float(x) for x in diffs] + [HOLD_D + 1.0]  # the end closes a run
    for i, x in enumerate(d):
        if x < HOLD_D:
            if start is None:
                start = i
            continue
        if start is not None and i - start + 1 >= HOLD_N:  # the steps start .. i-1 join the frames start .. i
            out.append({"from": start, "to": i})
        start = None
    return out


def held_diffs(frames):
    """For each pair of neighbouring frames, how much the picture AFTER frames after the pair differs from the picture
    AFTER frames before it (0 to 255): `held[i]` is frame i+1+AFTER against frame i-AFTER, each kept inside the clip.
    After a cut it is as large as the jump itself. After a flash (a light that comes and goes) the picture is back."""
    n = len(frames)
    return [float(np.abs(frames[min(n - 1, i + 1 + AFTER)] - frames[max(0, i - AFTER)]).mean()) for i in range(n - 1)]


def find_cuts(diffs, held=None):
    """Where the picture jumps. `diffs[i]` is how much frame i+1 differs from frame i (0 to 255, averaged over the
    frame). -> [{"frame": the first frame of the new picture, "score"}]. A jump is far over what is usual in the
    half second either side, so fast movement is not taken for a cut; two frames in a row over the bar are one cut.
    A change of light inside one framing is not a jump, and it is told from one in two ways:
      - a jump is still a jump a few frames later. `held` (held_diffs; None when the frames are not at hand) says how
        far the picture a few frames after is from the picture a few frames before: when less than half the jump is
        left, the picture has come back (a flash of lightning, a lamp that flickers);
      - a cut is one frame's difference, two with a blended frame at the join. When two or more of the four
        differences round it are at least half as large, the picture is changing over several frames (lightning that
        fades, a lamp coming up): that is light, not a cut."""
    d = np.asarray(diffs, dtype=np.float64)
    out = []
    for i in range(len(d)):
        if d[i] < JUMP:
            continue
        near = np.concatenate([d[max(0, i - 12):i], d[i + 1:i + 13]])
        usual = float(np.median(near)) if len(near) else 0.0
        if d[i] < TIMES * max(usual, 0.5):
            continue
        if held is not None and held[i] < 0.5 * d[i]:
            continue
        round_it = np.concatenate([d[max(0, i - 2):i], d[i + 1:i + 3]])
        if int(np.sum((round_it >= JUMP) & (round_it >= 0.5 * d[i]))) >= 2:
            continue
        if out and i + 1 - out[-1]["frame"] <= 2:  # the same cut seen on the next frame (a blended frame at the join)
            if d[i] > out[-1]["score"]:
                out[-1] = {"frame": i + 1, "score": round(float(d[i]), 1)}
            continue
        out.append({"frame": i + 1, "score": round(float(d[i]), 1)})
    return out


def _silences(text, total):
    """Seconds of silence ffmpeg's silencedetect reported. One that runs to the end has a start and no end."""
    quiet, open_at = 0.0, None
    for m in re.finditer(r"silence_(start|end): (-?[0-9.]+)(?:.*?silence_duration: ([0-9.]+))?", text):
        if m.group(1) == "start":
            open_at = max(0.0, float(m.group(2)))
        else:
            quiet += float(m.group(3)) if m.group(3) else max(0.0, float(m.group(2)) - (open_at or 0.0))
            open_at = None
    if open_at is not None:
        quiet += max(0.0, total - open_at)
    return min(total, quiet)


def measure(path, first_png, ffmpeg=None, last=None):
    """Everything read from the clip's file, in one pass over its picture and one over its sound.
    -> {frames, seconds, width, height, cuts, last, sharp: [first, last] or None, framing, sound: {there, silent, lufs, dbtp, heard_s}}.
    `last` is the last frame that plays in the film (None: the file's last frame); sharpness at the end is read there.
    `framing`: None when the picture never jumps before `last`; else the last framing that plays, {"frame": the frame
    it is read from (the second after the last jump), "sharp": [there, at `last`]}, with "sharp" None when that framing
    plays under FRAMING_MIN frames or its frame could not be read (one more short read of the file)
    The first frame is written to `first_png` for the comparison with the still."""
    ff = ffmpeg or CUT.find_ffmpeg()
    if not ff:
        raise Unmeasured("ffmpeg was not found on this computer")
    facts = CUT.probe(path, ff)
    if not facts or not facts.get("frames") or not facts.get("width") or not facts.get("height"):
        raise Unmeasured("its file could not be read as a video")
    n, w, h = int(facts["frames"]), int(facts["width"]), int(facts["height"])
    end = n - 1 if last is None else max(1, min(n - 1, int(last)))
    sh = max(2, int(round(SMALL * h / w / 2.0)) * 2)
    eh = max(2, int(round(ENDS * h / w / 2.0)) * 2)
    os.makedirs(os.path.dirname(first_png), exist_ok=True)
    fd, ends = tempfile.mkstemp(suffix=".raw", dir=os.path.dirname(first_png))
    os.close(fd)
    fd, grey = tempfile.mkstemp(suffix=".raw", dir=os.path.dirname(first_png))
    os.close(fd)
    try:
        graph = (f"[0:v]split=3[a][b][c];[a]scale={SMALL}:{sh},format=gray[g];"
                 f"[b]select='eq(n,0)+eq(n,{end})',scale={ENDS}:{eh}:flags=lanczos,format=rgb24[e];"
                 f"[c]select='eq(n,0)+eq(n,{end})',format=gray[t]")
        r = CUT._run([ff, "-v", "error", "-y", "-i", path, "-filter_complex", graph, "-map", "[g]", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1",
                      "-map", "[e]", "-fps_mode", "passthrough", "-f", "rawvideo", ends,
                      "-map", "[t]", "-fps_mode", "passthrough", "-f", "rawvideo", grey], timeout=900)
        size = SMALL * sh
        got = len(r.stdout) // size
        if r.returncode != 0 or got < 2:
            raise Unmeasured("ffmpeg could not read its picture")
        frames = np.frombuffer(r.stdout[:got * size], dtype=np.uint8).reshape(got, sh, SMALL).astype(np.int16)
        diffs = np.abs(frames[1:] - frames[:-1]).mean(axis=(1, 2))
        held = held_diffs(frames)
        with open(ends, "rb") as f:
            raw = f.read()
        with open(grey, "rb") as f:
            graw = f.read()
    finally:
        for x in (ends, grey):
            if os.path.exists(x):
                os.remove(x)
    one = ENDS * eh * 3
    pics = [np.frombuffer(raw[k * one:(k + 1) * one], dtype=np.uint8).reshape(eh, ENDS, 3) for k in range(len(raw) // one)]
    if not pics:
        raise Unmeasured("ffmpeg could not read its first frame")
    fd, tmp = tempfile.mkstemp(suffix=".png", dir=os.path.dirname(first_png))  # written whole, then put in place: another look at this take may be reading it
    os.close(fd)
    try:
        Image.fromarray(pics[0]).save(tmp, format="PNG")
        _put(tmp, first_png)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    sound = {"there": bool(facts.get("audio")), "silent": False, "lufs": None, "dbtp": None, "heard_s": None}
    if sound["there"]:
        a = CUT._run([ff, "-hide_banner", "-nostats", "-vn", "-i", path, "-af", SILENCE + ",loudnorm=print_format=json", "-f", "null", "-"], timeout=900)
        text = a.stderr.decode("utf-8", "replace")
        try:
            loud = CUT.parse_loudness(text)
            if loud:
                sound.update(lufs=round(float(loud["input_i"]), 1), dbtp=round(float(loud["input_tp"]), 1))
            else:
                sound["silent"] = True
        except (RuntimeError, ValueError, KeyError):
            pass  # the loudness stays unknown; the rest still stands
        sound["heard_s"] = 0.0 if sound["silent"] else round(max(0.0, float(facts["seconds"]) - _silences(text, float(facts["seconds"]))), 2)
    cuts = find_cuts(diffs, held)
    sharp = [round(CORE.sharpness(pics[0]), 2), round(CORE.sharpness(pics[-1]), 2)] if len(pics) > 1 else None
    lab = [COL.lab_mean(x) for x in (pics[0], pics[-1])] if len(pics) > 1 else None
    greys = [np.frombuffer(graw[k * w * h:(k + 1) * w * h], dtype=np.uint8).reshape(h, w) for k in range(len(graw) // (w * h))]
    texture = [texture_of(greys[0]), texture_of(greys[-1])] if len(greys) > 1 else None
    framing = None
    before = [c["frame"] for c in cuts if c["frame"] <= end]
    if before:  # the framing changes: fine detail at the end is held against the start of the last framing, not of the film
        f = max(before) + 2  # the second frame after the jump, clear of a blended frame at the join
        framing = {"frame": f, "sharp": None}
        if sharp and end - f + 1 >= FRAMING_MIN:
            try:
                r = CUT._run([ff, "-v", "error", "-i", path, "-vf", f"select='eq(n,{f})',scale={ENDS}:{eh}:flags=lanczos,format=rgb24", "-fps_mode", "passthrough",
                              "-frames:v", "1", "-f", "rawvideo", "pipe:1"], timeout=900)
                if r.returncode == 0 and len(r.stdout) >= one:
                    pic = np.frombuffer(r.stdout[:one], dtype=np.uint8).reshape(eh, ENDS, 3)
                    framing["sharp"] = [round(CORE.sharpness(pic), 2), sharp[1]]
                    framing["lab"] = [COL.lab_mean(pic), lab[1]] if lab else None
                r = CUT._run([ff, "-v", "error", "-i", path, "-vf", f"select='eq(n,{f})',format=gray", "-fps_mode", "passthrough",
                              "-frames:v", "1", "-f", "rawvideo", "pipe:1"], timeout=900)
                if r.returncode == 0 and len(r.stdout) >= w * h and texture:
                    framing["texture"] = [texture_of(np.frombuffer(r.stdout[:w * h], dtype=np.uint8).reshape(h, w)), texture[1]]
            except Exception:
                pass  # the last framing's softness stays unsaid; the rest still stands
    return {"v": VERSION, "frames": got, "seconds": facts["seconds"], "width": w, "height": h, "cuts": cuts, "last": end,
            "sharp": sharp, "framing": framing, "sound": sound, "lab": lab, "texture": texture,
            "holds": find_holds(diffs), "motion": round(float(np.median(diffs)), 3) if len(diffs) else None}


def measured(root, name, take, ffmpeg=None, last=None):
    """The take's measures, read from the project's cache when they are there. -> (measures, the first frame's file)
    `last`: the last frame that plays (see measure); the measures are kept by the take's hash and that frame.
    A file outside the project's media folder is not read and nothing of it is kept. One look measures a take at a
    time: a second look at the same moment waits here, then reads what the first one wrote."""
    if not str(take["file"]).lower().endswith(CUT.VIDEO_EXT):
        raise Unmeasured("it is not a video file")
    path = _media_file(root, name, take["file"])
    if not path:
        raise Unmeasured("its file is not in the project's media folder")
    d = _dir(root, name)
    stem = os.path.join(d, f"{str(take['sha256'])[:12]}_v{VERSION}" + ("" if last is None else f"_e{int(last)}"))
    first = stem + "_first.png"
    with _lock(root, name, take):
        if os.path.isfile(stem + ".json") and os.path.isfile(first):
            try:
                with open(stem + ".json", encoding="utf-8") as f:
                    m = json.load(f)
                if isinstance(m, dict) and m.get("v") == VERSION:
                    return m, first
            except (OSError, ValueError):
                pass
        m = measure(path, first, ffmpeg, last)
        fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(m, f)
            _put(tmp, stem + ".json")
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return m, first


# ---------------------------------------------------------------- the lines, from the measures and the shot as it stands
def asked_cuts(take, shot):
    """Where the take's cuts were asked for -> [(cut number, frame)], the first cut left out (it starts the clip).
    Read from the prompt the take was made with ("[Shot 2] At 00:06.000"), which has the carried frames in its times;
    a take without one (brought in from outside, or made from wording typed by hand) is held to the shot's cuts as they
    stand, moved later by the frames the take carries."""
    prompt = str((take.get("provenance") or {}).get("prompt") or "")
    found = [(int(k), int(round((int(mm) * 60 + float(ss)) * FPS))) for k, mm, ss in re.findall(r"\[Shot (\d+)\] At (\d\d):(\d\d\.\d+)", prompt)]
    if found:
        return found
    lead = int((take.get("carry") or {}).get("frames") or 0)
    return [(i + 1, lead + int(round(float(c.get("start") or 0) * FPS))) for i, c in enumerate(shot.get("cuts") or []) if i]


def landings(m, asked, lo=0, end=None):
    """Each asked cut with the jump that is taken for it, and the jumps left over.
    -> ([(cut number, asked frame, the jump or None)], [jumps nobody asked for], [jumps in frames the film never shows])
    Only the frames that play count: from `lo` up to, not including, `end`. A cut's landing is the jump nearest its
    time, within NEAR frames. The lines and the strip both read this, so they speak of the same frame."""
    seen = [c for c in m["cuts"] if c["frame"] >= lo and (end is None or c["frame"] < end)]
    past = [c for c in m["cuts"] if end is not None and c["frame"] >= end]
    pairs, used = [], set()
    for k, want in asked:
        near = [c for c in seen if abs(c["frame"] - want) <= NEAR and c["frame"] not in used]
        c = min(near, key=lambda x: abs(x["frame"] - want)) if near else None
        if c:
            used.add(c["frame"])
        pairs.append((k, want, c))
    return pairs, [c for c in seen if c["frame"] not in used], past


def trimmed(m, want, lo=0, end=None):
    """An asked cut that has no landing in the frames that play: is it in the file, in frames the Cut leaves out?
    -> the jump nearest its time (within NEAR) among those before `lo` or from `end` on; else True when the time it was
    asked for is itself in those frames; else None (it was asked for in frames that play, and is not there)."""
    out = [c for c in m["cuts"] if abs(c["frame"] - want) <= NEAR and (c["frame"] < lo or (end is not None and c["frame"] >= end))]
    if out:
        return min(out, key=lambda x: abs(x["frame"] - want))
    return True if want < lo or (end is not None and want >= end) else None


def cut_lines(m, asked, carried=0, end=None, lo=None, *, evidence=False):
    """Each planned cut against where the picture really jumps, and any jump that was not planned.
    `carried`: the frames at the head that are the clip before (cut off in the Cut). The first frame of the take's own
    is the join in the film: a jump there shows, and is said. `end`: the frame the take stops playing at (the shot's
    length; what lies past it is trimmed in the Cut). `lo`: the first frame a jump can show at, when not `carried`."""
    lo = carried if lo is None else lo
    pairs, extra, past = landings(m, asked, lo, end)
    out = []
    for k, want, c in pairs:
        if not c:
            # a take trimmed in the Cut (or a shot made shorter since): the cut can be in the file and not in the film
            t = trimmed(m, want, lo, end)
            if isinstance(t, dict):
                out.append(_line("info", f"Cut {k} is at {_at(t['frame'])} (frame {t['frame']}), in frames the trim in the Cut leaves out: it is in the clip's file and not in the film."))
            elif t:
                out.append(_line("info", f"Cut {k} was asked for at {_at(want)} (frame {want}), in frames the trim in the Cut leaves out: it is not looked for."))
            else:
                out.append(_line("warn", f"No cut was found near {_at(want)}, where cut {k} was asked for."))
            continue
        off = c["frame"] - want
        if abs(off) <= 1:
            out.append(_line("ok", f"Cut {k} lands on time, at {_at(c['frame'])} (frame {c['frame']})."))
        else:
            out.append(_line("warn" if abs(off) > LATE else "info", f"Cut {k} lands {abs(off)} frames {'late' if off > 0 else 'early'}: at {_at(c['frame'])} (frame {c['frame']}), "
                                                                     f"where {_at(want)} (frame {want}) was asked for."))
            if evidence:
                out[-1].update(offset=off,frame=c["frame"],planned=want)
    for c in extra:
        if carried and c["frame"] == carried:
            out.append(_line("warn", f"The picture jumps at frame {c['frame']}, the first frame after the {carried} carried from the clip before: the join will show in the film."))
        else:
            out.append(_line("warn", f"The picture jumps at {_at(c['frame'])} (frame {c['frame']}), where no cut was asked for."))
        if evidence:
            out[-1]["frame"]=c["frame"]
    if not asked and not extra:
        out.append(_line("ok", "The shot has no cut, and the picture never jumps."))
    if past and end is not None:
        over = int(m["frames"]) - int(end)
        out.append(_line("info", f"The clip runs {over} frame{'' if over == 1 else 's'} past the shot's length, which the Cut trims: what happens in them is not in the film."))
    return out


def first_lines(first_png, still_file, what, whose="the still's"):
    """The take's first frame against the still it was made from (or the frame of the shot before it opened on: `whose`)."""
    with Image.open(first_png) as a, Image.open(still_file) as b:
        first, still = np.asarray(a.convert("RGB")), np.asarray(b.convert("RGB"))
    size = (288, 512) if first.shape[0] >= first.shape[1] else (512, 288)
    c = CORE.compare(still, first, size)
    out, like = [], f"likeness {c['ssim']:.2f} of 1"
    if c["ssim"] >= TH["first_ssim"]["pass"]:
        out.append(_line("ok", f"The first frame matches {what}."))
    elif c["ssim"] >= TH["first_ssim"]["warn"]:
        out.append(_line("warn", f"The first frame is a little off {what} ({like}). Look at the two side by side."))
    else:
        out.append(_line("warn", f"The first frame does not look like {what} ({like})."))
    if c["colour_shift"] > TH["colour_shift"]["warn"]:
        out.append(_line("warn", f"The first frame's colour is off {whose} by {c['colour_shift']:.0f} of 255."))
    elif c["colour_shift"] > TH["colour_shift"]["pass"]:
        out.append(_line("info", f"The first frame's colour has moved a little from {whose} ({c['colour_shift']:.0f} of 255)."))
    return out, c


def sharp_lines(m, cuts):
    """Has the picture gone soft by the end? Fine detail in the last frame that plays against an earlier frame of the
    same framing. A take whose picture never jumps: against its first frame. A take with a cut: against the first frame
    of its last framing (`framing`, read by measure), because a close-up and a wide hold different amounts of detail
    whether or not anything went soft. When that framing is too short to judge, or was not read, nothing is said.
    `cuts`: the take was asked for cuts. It only matters for measures that carry no `framing`: then the first and the
    last frame may be two framings, and nothing is said."""
    if "framing" not in m and cuts:
        return []
    fr = m.get("framing")
    pair = fr.get("sharp") if fr else m.get("sharp")
    if not pair or not pair[0]:
        return []
    ratio = pair[1] / pair[0]
    than = f"the first frame of the last framing, at {_at(fr['frame'])}" if fr else "the first"
    if ratio < TH["sharpness_ratio"]["warn"]:
        return [_line("warn", f"The last frame holds much less fine detail than {than} ({ratio * 100:.0f} per cent of it): the picture has gone soft by the end.")]
    if ratio < TH["sharpness_ratio"]["pass"]:
        return [_line("info", f"The last frame holds less fine detail than {than} ({ratio * 100:.0f} per cent of it).")]
    return [_line("ok", "The last framing is as sharp at its end as at its start." if fr else "The picture is as sharp at the end as at the start.")]


def _start_of(m, key):
    """The pair a reading is judged on -> ([at the start, at the end], the words for the start), or (None, "").
    Like softness: inside the last framing when the picture jumps (a close-up and a wide differ whatever happens),
    else from the first frame. Measures from before VERSION 4 have none of these readings: nothing is said."""
    fr = m.get("framing")
    if fr:
        pair = fr.get(key)
        return (pair, f"the first frame of the last framing, at {_at(fr['frame'])}") if pair else (None, "")
    pair = m.get(key)
    return (pair, "its first frame") if pair else (None, "")


def drift_lines(m):
    """(a) Has the light or the colour moved inside the take? The average CIELAB of the last frame that plays against
    the start of the same framing. A step this size is what "darker every hop" is made of in a carried chain."""
    pair, than = _start_of(m, "lab")
    if not pair:
        return []
    dl, dc = COL.lab_step(pair[0], pair[1])
    out = []
    way = "darker" if dl < 0 else "brighter"
    if abs(dl) >= LIGHT_STEP:
        out.append(_line("warn", f"The last frame is {way} than {than}: lightness moves by {abs(dl):.0f} (of 100). If the light was not meant to change, "
                                 "the picture is drifting, and a clip carried on from this end starts from it."))
    elif abs(dl) >= LIGHT_STEP / 2:
        out.append(_line("info", f"The last frame is a little {way} than {than}: lightness moves by {abs(dl):.0f} (of 100)."))
    if dc >= COLOUR_STEP:
        out.append(_line("warn", f"The colour moves {COL.drift_words(pair[0], pair[1])} by the last frame, a step of {dc:.0f} against {than}. "
                                 "If the light was not meant to change, the picture is drifting."))
    elif dc >= COLOUR_STEP / 2:
        out.append(_line("info", f"The colour moves a little {COL.drift_words(pair[0], pair[1])} by the last frame (a step of {dc:.0f} against {than})."))
    if not out:
        out.append(_line("ok", f"Brightness and colour hold to the last frame (lightness {dl:+.0f}, colour {dc:.0f}, against {than})."))
    return out


def burn_lines(m):
    """(c) Has fine grain grown by the end? The finest band of detail in the last frame that plays against the start
    of the same framing. Softness (less detail) is sharp_lines'; this is the other way."""
    pair, than = _start_of(m, "texture")
    if not pair or not pair[0]:
        return []
    rise = pair[1] / pair[0] - 1
    if rise >= TEXTURE_STEP:
        return [_line("warn", f"The last frame holds {rise * 100:.0f} per cent more of the finest grain than {than}: the picture may be burning in "
                              "(crisp noise and hard edges that grow over the clip). Look at the end at full size.")]
    return []


def hold_lines(m, lo=0, end=None, carried=0):
    """(d) Where the picture stops changing, in the frames that play. A hold right after a carried join is said as the
    join's: the clip took the carried frames and stood still on them. A hold that runs to the last frame that plays is a
    settled end (what a carried join wants). Any other is a note, a warning from HOLD_LONG frames."""
    end = int(m["frames"]) if end is None else int(end)
    out = []
    for hd in m.get("holds") or []:
        a, b = max(int(hd["from"]), int(lo)), min(int(hd["to"]), end - 1)
        n = b - a + 1
        if n < HOLD_N:
            continue
        span_s = f"{n / FPS:.1f} s ({n} frames)"
        if carried and a <= carried + JOIN_NEAR and b >= carried:
            out.append(_line("warn", f"The picture stands still for {span_s} right after the join, from frame {a}: the clip held the carried frames "
                                     "instead of carrying their movement on. In the film the join will read as a stop."))
        elif b >= end - 1:
            out.append(_line("info", f"The picture holds still for its last {span_s}: a settled end, which a carried join can start from. "
                                     "If it was meant to be moving, it has frozen."))
        else:
            out.append(_line("warn" if n >= HOLD_LONG else "info", f"The picture holds still for {span_s}, from {_at(a)} to {_at(b)}. "
                                                                    "If nothing was meant to stop, the clip has frozen there."))
    return out


def _scene_ref(p, shot_id, take):
    """The kept clip this take is held against for drift across the scene: the kept take of the first shot of the
    scene, in film order, that has one -> (shot, take), or (None, None) when that is this very take or there is none."""
    sc = p["shots"][shot_id]["scene"]
    for sid in PR.film_order(p):
        if p["shots"][sid]["scene"] != sc:
            continue
        t = CUT.kept(p, sid)
        if t and str(t.get("file") or "").lower().endswith(CUT.VIDEO_EXT):
            same = t["n"] == take["n"] or CUT.engine_sha(t) == CUT.engine_sha(take)  # a take and its own rain version are one take
            return (None, None) if sid == shot_id and same else (sid, t)
    return None, None


def scene_lines(m, ref_shot, ref_m):
    """(b) The take against the scene's first kept clip: the average of the first and the last frame of each, in
    CIELAB. Two shots of one scene can rightly differ (a wide of a dark room, a close-up on a lamp), so this is said
    as a question to look at, with the Cut's colour match named for when they should be the same."""
    if not m.get("lab") or not ref_m or not ref_m.get("lab"):
        return []
    avg = lambda pair: [(pair[0][k] + pair[1][k]) / 2 for k in range(3)]
    mine, ref = avg(m["lab"]), avg(ref_m["lab"])
    dl, dc = COL.lab_step(ref, mine)
    said = []
    if abs(dl) >= LIGHT_STEP:
        said.append(f"{'darker' if dl < 0 else 'brighter'} by {abs(dl):.0f} in lightness")
    if dc >= COLOUR_STEP:
        said.append(f"moved {COL.drift_words(ref, mine)} by {dc:.0f} in colour")
    if said:
        return [_line("warn", f"Against {ref_shot}'s kept clip, the first of this scene, this take is {' and '.join(said)}. Shots of one scene can rightly differ "
                              f"(a wide of a dark room, a close-up on a lamp). If these should match, look at the two side by side; the Cut's Colour match can even them out.")]
    return [_line("ok", f"Brightness and colour are close to {ref_shot}'s kept clip, the first of this scene (lightness {dl:+.0f}, colour {dc:.0f}).")]


def words_to_say(p, shot):
    """How many words this shot has to be heard: its spoken lines, and its narration when narration is said inside the clips."""
    n = sum(len(str(l.get("text") or "").split()) for l in shot.get("lines") or [])
    if CP.narration_in_clips(p):
        n += sum(len(str(s).split()) for s in shot.get("narration") or [])
    return n


def sound_lines(m, words):
    s = m["sound"]
    need = words / WORDS_PER_S
    said = f"The shot has {words} word{'' if words == 1 else 's'} to say, about {need:.1f} s of speech" if words else ""
    if not s["there"]:
        return [_line("warn", "This take has no sound." + (f" {said}." if said else ""))]
    if s["silent"]:
        return [_line("warn", "This take's sound is silent from start to end." + (f" {said}." if said else ""))]
    out = [_line("info", f"Sound: {s['lufs']:g} LUFS, peaks at {s['dbtp']:g} dBTP." if s["lufs"] is not None else "The take has sound; its loudness could not be measured.")]
    if words and s["heard_s"] is not None:
        if s["heard_s"] < need * 0.8:
            out.append(_line("warn", f"{said}, and only {s['heard_s']:.1f} s of this take is not silent."))
        else:
            out.append(_line("info", f"{said}; {s['heard_s']:.1f} s of this take is not silent. Rain or music counts too: listen for the words."))
    return out


def strip(root, name, take, m, frames, ffmpeg=None, height=240):
    """One picture of the frames named, side by side, made once and kept in the project's cache. -> its file name, or None."""
    ff = ffmpeg or CUT.find_ffmpeg()
    key = hashlib.sha1(json.dumps([take["sha256"], frames, VERSION, height]).encode("utf-8")).hexdigest()[:8]
    fname = f"{str(take['sha256'])[:12]}_{key}.jpg"
    dst = os.path.join(_dir(root, name), fname)
    src = _media_file(root, name, take["file"])
    with _lock(root, name, take):
        if os.path.isfile(dst):
            return fname
        if not ff or not src:
            return None
        fd, tmp = tempfile.mkstemp(suffix=".jpg", dir=_dir(root, name))
        os.close(fd)
        try:
            vf = "select='" + "+".join(f"eq(n,{f})" for f in frames) + f"',scale=-2:{height}:flags=lanczos,tile={len(frames)}x1"
            r = CUT._run([ff, "-v", "error", "-y", "-i", src, "-vf", vf, "-fps_mode", "passthrough", "-frames:v", "1", "-update", "1", "-q:v", "3", tmp], timeout=900)
            if r.returncode != 0 or not os.path.getsize(tmp):
                return None
            _put(tmp, dst)
            return fname
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)


def strip_path(root, name, fname):
    """The file of a strip made by check(), by the name check() gave; anything else is refused."""
    path = os.path.join(_dir(root, name), str(fname))
    if not _STRIP.match(str(fname)) or not os.path.isfile(path):
        raise FileNotFoundError("no such strip of frames in this project")
    return path


def _still_of(root, name, p, shot_id, take):
    """The still this take was made from -> ({n, file}, the words for it), or (None, "") when it has none on disk."""
    sh = p["shots"][shot_id]
    was = (take.get("provenance") or {}).get("still") or {}
    v = next((x for x in sh["still"]["versions"] if x["n"] == was.get("n") and x.get("file")), None)
    what = f"the still it was made from (version {v['n']})" if v else ""
    if not v:
        v = next((x for x in sh["still"]["versions"] if x["n"] == sh["still"].get("approved") and x.get("file")), None)
        what = f"the shot's approved still (version {v['n']}; which still this take was made from is not recorded)" if v else ""
    if not v or not _media_file(root, name, v["file"]):  # a still's file is read inside the project's media folder only
        return None, ""
    return {"n": v["n"], "file": v["file"]}, what


def _prev_frame_of(root, name, take):
    """The frame of the shot before this take opened on (inputs.open_prev, written by the run) -> ({n: None, file}, the
    words for it, whose colour), or (None, "", "") when it is not recorded or not on disk."""
    op = (take.get("inputs") or {}).get("open_prev") or {}
    if not op.get("file") or not _media_file(root, name, op["file"]):
        return None, "", ""
    return ({"n": None, "file": op["file"]}, f"the last frame of {op.get('shot')}'s take {op.get('take')} it opened on (frame {op.get('frame')})",
            f"that frame's")


def check(root, name, shot_id, n, ffmpeg=None, *, categories=False):
    """The measured notes on one take -> {shot, take, measured, lines: [{level: ok | info | warn, text}], still, carried, strip}.
    `strip` is {file, frames, labels} (the file is served by strip_path) or None. A take that cannot be measured comes
    back with measured False and one line that says why; only a shot or a take that is not in the film raises."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise ValueError("The take's number has to be a whole number.") from None
    p = PR.load(root, name)
    sh = p["shots"][shot_id]
    t = next((x for x in sh["takes"] if x["n"] == n), None)
    if not t:
        raise KeyError(f"{shot_id} has no take {n}")
    carry = t.get("carry") or {}
    out = {"shot": shot_id, "take": t["n"], "measured": False, "lines": [], "still": None, "carried": carry.get("from") or None, "strip": None}
    try:
        made = (t.get("inputs") or {}).get("from")  # a take that opened on its still with references is held against that still
        refs = ((t.get("provenance") or {}).get("refs") or made == "references") and made not in ("still_refs", "prev_refs")
        whose = "the still's"
        if made == "prev_refs" and not carry:  # opened on the last frame of the shot before: held against that frame
            still, what, whose = _prev_frame_of(root, name, t)
        else:
            still, what = (None, "") if carry or refs else _still_of(root, name, p, shot_id, t)  # a reference take is never held against the shot's still
        out["still"] = still
        # the frames of this take the film shows: the carried frames at its head and what lies past the shot's length are trimmed in the Cut
        sp = CUT.span(p, shot_id, t) or {}
        lead = int(carry.get("frames") or 0)
        want = int(sp["out_f"]) if sp.get("out_f", 0) > sp.get("in_f", 0) else None
        # a take with rain on it is measured on its clean source: streaks would read as cuts, softness and colour drift
        m, first = measured(root, name, CUT.engine_take(p, shot_id, t) or t, ffmpeg, last=None if want is None else want - 1)
        end = int(m["frames"]) if want is None else min(want, int(m["frames"]))
        lo = lead if int(sp.get("in_f", lead)) <= lead else int(sp["in_f"]) + 1  # a trim by hand starts later: a jump before it is not seen
        lines = []

        def add(category, readings):
            for line in readings:
                lines.append(dict(line, category=category) if categories and line["level"] == "warn" else line)

        if carry:
            lines.append(_line("info", f"This take carries on from {carry.get('from')}'s clip: it starts on that clip's last {int(carry.get('frames') or 0)} frames, so it has no still to be held against."))
        elif refs:
            lines.append(_line("info", "This take was made from reference pictures, not from a still: there is no still to hold its first frame against."))
        elif still:
            try:
                got, scores = first_lines(first, _media_file(root, name, still["file"]), what, **({"whose": whose} if made == "prev_refs" else {}))
                if categories:
                    out["opening_scores"]=scores
                add("opening", got)
            except (OSError, ValueError):
                lines.append(_line("info", "The first frame could not be held against the still: the still's file could not be read."))
        elif made == "prev_refs":
            lines.append(_line("info", "The frame this take opened on is not in the project's media folder, so its first frame cannot be held against it."))
        else:
            lines.append(_line("info", "This shot has no still to hold the first frame against."))
        asked = asked_cuts(t, sh)
        add("cut", cut_lines(m, asked, lead, end, lo, evidence=categories))
        if categories:
            out["landings"]=[dict(planned=want,frame=c["frame"]) for _,want,c in landings(m,asked,lo,end)[0] if c]
        add("sharp", sharp_lines(m, bool(asked)))
        add("drift", drift_lines(m))
        add("burn", burn_lines(m))
        add("hold", hold_lines(m, lo, end, lead))
        ref_shot, ref_t = _scene_ref(p, shot_id, t)
        if ref_shot:
            try:  # the scene's first kept clip, measured (or read from the cache) the same way; when it cannot be, nothing is said of it
                rsp = CUT.span(p, ref_shot, ref_t) or {}
                ref_m, _ = measured(root, name, CUT.engine_take(p, ref_shot, ref_t) or ref_t, ffmpeg, last=int(rsp["out_f"]) - 1 if rsp.get("out_f", 0) > rsp.get("in_f", 0) else None)
                add("scene", scene_lines(m, ref_shot, ref_m))
            except Exception:
                pass
        add("sound", sound_lines(m, words_to_say(p, sh)))
        # the strip: the first frame, the second frame after each cut (the landing the lines speak of, else where it was
        # asked for), and the last frame that plays
        last = end - 1
        frames, labels = [0], ["First frame"]
        for k, want_f, c in landings(m, asked, lo, end)[0]:
            if not c and trimmed(m, want_f, lo, end):
                continue  # the cut is in frames the Cut leaves out: no frame of the film is "after" it
            f = min(last, (c["frame"] if c else want_f) + 2)
            if f not in frames and f < last:
                frames.append(f)
                labels.append(f"After cut {k}")
        if last not in frames:
            frames.append(last)
            labels.append("Last frame")
        fname = strip(root, name, t, m, frames, ffmpeg)
        if fname:
            out["strip"] = {"file": fname, "frames": frames, "labels": labels, "width": m["width"], "height": m["height"]}
        out.update(measured=True, lines=lines)
    except Unmeasured as e:
        out["lines"] = [_line("info", f"This take could not be measured: {e}.")]
    except Exception:  # whatever went wrong, looking at a take goes on: the notes are advice
        out["lines"] = [_line("info", "This take could not be measured.")]
    return out
