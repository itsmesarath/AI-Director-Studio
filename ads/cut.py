"""The cut: the film as its kept takes in film order, with every join trimmed, plus sound lanes and the export.

Nothing here generates. It reads the project, works out which frames of each kept take play (the carried frames at
the head of a continued clip are a repeat of the clip before, so they are cut off; H3 makes clips in fixed lengths,
so the overshoot at the end is cut off too), and writes the film with ffmpeg: one picture track, the clips' own
sound, any lanes you added (music, effects), mastered to -14 LUFS with peaks under -1 dBTP.

Before the clips are made the film can be passed through on its stills (edit_list with stills): a shot with no kept
clip is held on its approved still for its planned length, silent. The export can write that pass as an animatic, and
can write either at a film size (1080 x 1920 for a 9:16 film): a resize of what is there, never a new picture.

A carried join (plan section 6): the clip is made with the last 22 frames (motion) or 39 frames (motion and sound)
of the clip before pinned at its start. carry_plan() says which frames those are; make_tail() cuts them out,
losslessly, for the engine. Sizes never change inside a chain.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import tempfile
from . import vfx as VFX
import time

from . import project as PR
from . import timeline as TL

FPS = 24
CARRY_FRAMES = {"cut": 0, "motion": 22, "motion_sound": 39}
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm")
AUDIO_EXT = (".wav", ".mp3", ".flac", ".m4a", ".ogg")
LANE_MAX = 80 * 1024 * 1024
LOUD = {"I": -14.0, "TP": -1.0, "LRA": 11.0}
# The peak limit is held in two steps, because the first export of a real film came out 0.6 dB over it (2026-11-15):
# loudnorm aims 1 dB under the limit, then a limiter catches what is left, with room for what the AAC encoder adds.
MASTER_TP = LOUD["TP"] - 1.0
LIMIT = round(10 ** ((LOUD["TP"] - 0.7) / 20.0), 4)
LEVEL_RANGE = (-40.0, 12.0)
INLINE_FILTER_MAX = 24000  # Windows command lines stop near 32k characters; longer graphs go in a file
# Windows takes a command of 32,767 characters at most. The export counts its own before it starts ffmpeg, with room
# to spare, and runs ffmpeg from the project's folder so that every file is named by its short path inside it.
CMD_MAX = 32000
CWD_MAX = 240  # Windows starts no program in a folder whose path is longer than about 258 characters
CWD_MAX = 240  # Windows starts no program in a folder whose path is longer than about 258 characters
GRAPH_DIR = "cache/export"  # inside the project: where a graph too long for the command line is written
# The sizes an export is offered at, by the film's shape. Any other shape is exported as made.
FILM_SIZES = {"9:16": [(1080, 1920)], "16:9": [(1920, 1080)], "1:1": [(1080, 1080)]}
# A pass through the stills of a film with no kept clip yet has no clip to take its size from: it is a Preview clip's.
STILLS_SIZE = {"9:16": (544, 960), "16:9": (960, 544), "1:1": (768, 768)}


# ---------------------------------------------------------------- ffmpeg
def find_ffmpeg():
    """ffmpeg on this computer, or None. ADS_FFMPEG wins; then the PATH; then where WinGet puts it."""
    for c in (os.environ.get("ADS_FFMPEG"), shutil.which("ffmpeg")):
        if c and os.path.isfile(c):
            return c
    local = os.environ.get("LOCALAPPDATA")
    if local:
        hits = sorted(glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", "ffmpeg.exe")))
        if hits:
            return hits[-1]
    return None


def _run(args, timeout=600, cwd=None):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, cwd=cwd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def probe(path, ffmpeg=None):
    """What a clip file really holds: {frames, seconds, width, height, audio}. None when it cannot be read."""
    ff = ffmpeg or find_ffmpeg()
    if not ff or not os.path.isfile(path):
        return None
    fp = os.path.join(os.path.dirname(ff), "ffprobe" + os.path.splitext(ff)[1])
    if not os.path.isfile(fp):
        return None
    r = _run([fp, "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets,width,height:format=duration", "-of", "json", path], timeout=120)
    try:
        d = json.loads(r.stdout.decode("utf-8", "replace"))
        v = next(s for s in d["streams"] if s.get("codec_type") == "video")
        return {"frames": int(v["nb_read_packets"]), "seconds": round(float(d["format"]["duration"]), 3), "width": int(v["width"]), "height": int(v["height"]),
                "audio": any(s.get("codec_type") == "audio" for s in d["streams"])}
    except (ValueError, KeyError, StopIteration):
        return None


def sound_seconds(path, ffmpeg=None):
    """How long a sound file runs, or None when ffprobe is not there or cannot read it."""
    ff = ffmpeg or find_ffmpeg()
    fp = os.path.join(os.path.dirname(ff), "ffprobe" + os.path.splitext(ff)[1]) if ff else ""
    if not fp or not os.path.isfile(fp):
        return None
    try:
        return round(float(json.loads(_run([fp, "-v", "error", "-show_entries", "format=duration", "-of", "json", path], timeout=60).stdout.decode("utf-8", "replace"))["format"]["duration"]), 2)
    except (ValueError, KeyError):
        return None


# ---------------------------------------------------------------- which frames of a take play
def kept(p, shot_id):
    sh = p["shots"][shot_id]
    return next((t for t in sh["takes"] if t["n"] == sh.get("kept")), None)


def post_source(t):
    """A take with something laid on it after the clip names the clean take it was made from ({n, sha256}): a weather take in
    provenance.post (light, sky, haze, and rain too when it was drawn), a rain take in provenance.rain. Any other take has none. This is
    the clean-source rule's one test: whatever it names a source for never goes to an engine, a carried join, a pin, the next clip's
    first frame or the take check, and nothing is ever laid on such a take (rainrun._source goes back to the clean one)."""
    pv = (t or {}).get("provenance") or {}
    for part in ("post", "rain"):
        r = pv.get(part)
        if isinstance(r, dict) and r.get("source"):
            return r["source"]
    return None


rain_source = post_source   # the name every caller of the rule has used since rain: the same function

POST_WORDS = {"sky": "a new sky", "lights": "lamp light", "air": "haze", "rays": "rays", "reflect": "lamps in the water"}   # by effect, after the time of day


def _and(words):
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else "".join(words)


def post_words(t):
    """What was laid on a take, as a sentence says it ("Take 4 has ... on it"): "rain" for a rain take, exactly, so every sentence said of
    rain stays as it was; for a weather take its light, then rain when rain was drawn too: "night light", "blue hour to night light and
    rain", "lamp light, haze and rain". "" for a clean take."""
    pv = (t or {}).get("provenance") or {}
    post = pv.get("post") if isinstance(pv.get("post"), dict) else None
    rain = isinstance(pv.get("rain"), dict)
    if post is None:
        return "rain" if rain else ""
    name = lambda k: " ".join(str(k).replace("_", " ").replace("-", " ").split()).lower()
    tm = post.get("time") if isinstance(post.get("time"), dict) else {}
    ends = [name(k) for k in (tm.get("from"), tm.get("to")) if k not in (None, "") and name(k) != "as shot"]
    ends = [x for i, x in enumerate(ends) if i == 0 or x != ends[i - 1]]
    words = [" to ".join(ends) + " light"] if ends else []
    order = post.get("order") if isinstance(post.get("order"), list) else []
    words += [POST_WORDS[k] for k in dict.fromkeys(order) if k in POST_WORDS]
    if rain or "rain" in order:
        words.append("rain")
    return _and(words) or "a new light"


def engine_take(p, shot_id, t):
    """The take whose frames an engine may be given. Rain is drawn for the film, and never goes back into a generation:
    for a rain take this is its clean source, or None when that source is in the Bin. For any other take, the take."""
    src = rain_source(t)
    if not src:
        return t
    return next((x for x in p["shots"][shot_id]["takes"] if x["n"] == src["n"] and x.get("sha256") == src["sha256"]), None)


def source_gone(p, shot_id, src, doing, on="rain"):
    """How a sentence about a missing clean source ends: it is in the Bin and can come back, or it was removed for good. `on` is what
    was laid on the take (post_words): rain's words, as before, for a rain take; a weather take needs a take with nothing laid on it."""
    b = p.get("binned") if isinstance(p.get("binned"), dict) else {}
    if f"{shot_id}:{src['n']}" in (b.get("takes") or []):
        return f"is in the Bin. Restore take {src['n']} to {doing}."
    return f"was removed for good. To {doing}, keep a take with {'no rain' if on == 'rain' else 'nothing laid'} on it."


def engine_sha(t):
    """The hash of the frames an engine is given from this take: keeping a rain take changes no later shot's source."""
    src = rain_source(t)
    return src["sha256"] if src else t["sha256"]


def _facts(t):
    pv = t.get("provenance") or {}
    return {"frames": int(t.get("frames") or pv.get("frames") or 0), "width": int(t.get("width") or pv.get("width") or 0),
            "height": int(t.get("height") or pv.get("height") or 0), "audio": bool(t.get("audio", True))}


def span(p, shot_id, take=None):
    """The frames of the shot's kept take that play in the film: {in_f, out_f, total, carry}. None with no kept take.

    in_f skips the carried frames at the head; out_f stops at the shot's planned length. A trim set by hand
    (set_trim) replaces both, and belongs to the take it was set on."""
    sh = p["shots"][shot_id]
    t = take or kept(p, shot_id)
    if not t:
        return None
    total = max(0, _facts(t)["frames"])
    carry = max(0, int((t.get("carry") or {}).get("frames") or 0))
    if total and carry >= total:
        # A truncated import can contain only the repeated join, even with a saved trim.
        return {"in_f": total, "out_f": total, "total": total, "carry": carry}
    want = int(round(float(sh.get("length_s") or 0) * FPS))
    in_f = carry
    out_f = in_f + want if want else max(in_f, total)
    if total:
        out_f = min(total, out_f) if want else total
    tr = sh.get("trim") or {}
    if tr.get("take") == t["n"]:
        in_f = max(carry, int(tr.get("in", in_f)))
        out_f = int(tr.get("out", out_f))
        if total:
            in_f, out_f = min(in_f, total - 1), min(out_f, total)
        out_f = max(in_f + 1, out_f)
    return {"in_f": in_f, "out_f": out_f, "total": total, "carry": carry}


def short_by(p, shot_id, take=None):
    """How many frames the kept take falls short of the shot's planned length (after any carried frames): 0 when it
    holds enough, when its length is not known, or when the trim was set by hand (then the length is your choice).
    A take comes up short when the shot was made longer after its clip was kept."""
    sh = p["shots"][shot_id]
    t = take or kept(p, shot_id)
    if not t or (sh.get("trim") or {}).get("take") == t["n"]:
        return 0
    total = _facts(t)["frames"]
    want = int(round(float(sh.get("length_s") or 0) * FPS))
    carry = int((t.get("carry") or {}).get("frames") or 0)
    return max(0, carry + want - total) if total and want else 0


def fill_facts(p, folder, ffmpeg=None, read=None):
    """Read the length, size and sound of every kept clip that has none recorded (a take brought in from the old app),
    into this copy of the project only: nothing is saved. -> the shots that were read.
    Without this the export would not trim such a clip's end, and would ask for sound from a file that has none."""
    done = []
    for sid in PR.film_order(p):
        t = kept(p, sid)
        if not t or _facts(t)["frames"] or not str(t.get("file") or "").lower().endswith(VIDEO_EXT):
            continue
        m = (read or probe)(os.path.join(folder, t["file"]), ffmpeg)
        if m and m.get("frames"):
            t.update(frames=int(m["frames"]), width=int(t.get("width") or m.get("width") or 0), height=int(t.get("height") or m.get("height") or 0), audio=bool(m.get("audio")))
            done.append(sid)
    return done


def set_trim(p, shot_id, in_f=None, out_f=None):
    """Move where the kept take starts or stops in the film, in frames. Both None puts the planned trim back."""
    sh = p["shots"][shot_id]
    t = kept(p, shot_id)
    if not t:
        raise ValueError(f"{shot_id} has no kept clip to trim")
    if in_f is None and out_f is None:
        sh.pop("trim", None)
        return span(p, shot_id)
    sp = span(p, shot_id)
    def frame(value):
        if type(value) is int or (isinstance(value, str) and value.strip().isdecimal()):
            return int(value)
        if isinstance(value, float) and value.is_integer():
            return int(value)
        raise ValueError("Trim points must be whole frame numbers.")
    a = sp["in_f"] if in_f is None else frame(in_f)
    b = sp["out_f"] if out_f is None else frame(out_f)
    if a < sp["carry"]:
        raise ValueError(f"the first {sp['carry']} frames repeat the clip before; the clip cannot start earlier than frame {sp['carry']}")
    if sp["total"] and b > sp["total"]:
        raise ValueError(f"the clip has {sp['total']} frames; it cannot end later than that")
    if b - a < 12:
        raise ValueError("a clip in the cut is at least half a second (12 frames)")
    sh["trim"] = {"take": t["n"], "in": a, "out": b}
    return span(p, shot_id)


def set_level(p, shot_id, db):
    db = float(db)
    if not LEVEL_RANGE[0] <= db <= LEVEL_RANGE[1]:
        raise ValueError(f"a level is between {LEVEL_RANGE[0]:g} and +{LEVEL_RANGE[1]:g} dB")
    p["shots"][shot_id]["level_db"] = round(db, 1)
    return p["shots"][shot_id]


# ---------------------------------------------------------------- carried joins
def carry_plan(p, shot_id):
    """What a carried clip continues from, or None when the shot starts on a cut.
    -> {from, frames, sound, seconds, blocked, take, file, sha256, start_f, out_f, width, height}"""
    sh = p["shots"][shot_id]
    n = CARRY_FRAMES.get(sh.get("join"), 0)
    order = PR.film_order(p)
    i = order.index(shot_id)
    if not n or i == 0:
        return None
    prev = order[i - 1]
    out = {"from": prev, "frames": n, "sound": sh["join"] == "motion_sound", "seconds": round(n / FPS, 3), "blocked": ""}
    t = kept(p, prev)
    if not t:
        return dict(out, blocked=f"{prev} has no kept clip to continue from.")
    clean = engine_take(p, prev, t)
    if not clean:  # the rain take still plays in the Cut; the carried frames must be the clean ones
        src = rain_source(t)
        return dict(out, take=src["n"], sha256=src["sha256"], blocked=f"{prev}'s kept take has {post_words(t)} on it, and the clean take {src['n']} it was made from {source_gone(p, prev, src, 'carry on from it', post_words(t))}")
    sp = span(p, prev)
    t = clean
    f = _facts(t)
    out.update(take=t["n"], file=t["file"], sha256=t["sha256"], start_f=sp["out_f"] - n, out_f=sp["out_f"], width=f["width"], height=f["height"])
    if t.get("tail"):
        out["tail"] = t["tail"]  # the lossless frames its graph saved (clipgraph.save_tail); make_tail uses them when they cover these frames
    if not str(t["file"]).lower().endswith(VIDEO_EXT):
        return dict(out, blocked=f"{prev}'s kept clip is not a video file, so nothing can be carried on from it.")
    if out["start_f"] < sp["in_f"]:
        return dict(out, blocked=f"{prev}'s kept clip is shorter than the {n} frames this join carries.")
    if out["sound"] and not f["audio"]:
        return dict(out, blocked=f"{prev}'s kept clip has no sound to carry. Set this join to Carry motion.")
    return out


def tail_png(root, name, c):
    """The lossless frames saved beside the take (`c["tail"]`, clipgraph.save_tail) that cover the frames this join
    carries -> (the folder's pattern for ffmpeg, the first frame's number), or None when they do not cover them all, are
    not all there, or lie outside the project's media folder. Then the MP4 is read, as before."""
    tl = c.get("tail") or {}
    files, start = tl.get("files") or [], tl.get("start_f")
    if not files or start is None:
        return None
    a, b = int(c["start_f"]), int(c["start_f"]) + int(c["frames"])
    start = int(start)
    if a < start or b > start + len(files):
        return None
    folder = PR.folder(root, name)
    media = os.path.realpath(os.path.join(folder, "media"))
    want = files[a - start:b - start]
    stem = re.match(r"^(.*_f)(\d+)\.png$", os.path.basename(want[0]))
    if not stem:
        return None
    for k, rel in enumerate(want):
        path = os.path.realpath(os.path.join(folder, str(rel).replace("\\", "/")))
        try:
            inside = os.path.commonpath([path, media]) == media
        except ValueError:
            inside = False
        if not inside or not os.path.isfile(path) or os.path.basename(path) != f"{stem.group(1)}{a + k:03d}.png":
            return None
    return os.path.join(os.path.dirname(os.path.realpath(os.path.join(folder, want[0]))), stem.group(1) + "%03d.png"), a


def tail_path(root, name, c, png=False):
    return os.path.join(PR.folder(root, name), "cache", "tails",
                        f"{c['from']}_t{int(c['take']):03d}_{c['start_f']}_{c['frames']}{'s' if c['sound'] else ''}_{c['sha256'][:8]}{'_png' if png else ''}.mkv")


def make_tail(root, name, c, ffmpeg=None):
    """The frames a carried clip starts from, cut out of the clip before without loss (and its sound, when carried).
    Made once and kept in the project's cache. No engine runs.
    When the clip before kept its last frames as PNG (tail_png), the picture is read from them and stored as RGB with
    no loss, so the carried frames never go through the MP4's 8-bit 4:2:0 picture; the sound still comes from the MP4.
    Otherwise, or when ffmpeg cannot read a saved frame, the picture is cut out of the MP4, as before."""
    png = tail_png(root, name, c)
    if png:
        dst = tail_path(root, name, c, png=True)
        if os.path.isfile(dst):
            return dst
        try:
            return _cut_tail(root, name, c, png, dst, ffmpeg)
        except RuntimeError:
            if not (ffmpeg or find_ffmpeg()):
                raise
            # a saved frame that ffmpeg cannot read (cut short, damaged): the MP4, as when there are none
    dst = tail_path(root, name, c, png=False)
    if os.path.isfile(dst):
        return dst
    return _cut_tail(root, name, c, None, dst, ffmpeg)


def _cut_tail(root, name, c, png, dst, ffmpeg=None):
    """make_tail's one ffmpeg run, from the saved PNGs (`png`) or the MP4. Writes dst through a tmp file, or nothing."""
    ff = ffmpeg or find_ffmpeg()
    if not ff:
        raise RuntimeError("ffmpeg was not found on this computer; a carried join needs it to cut the frames it continues from")
    src = os.path.join(PR.folder(root, name), c["file"])
    a, b = int(c["start_f"]), int(c["start_f"]) + int(c["frames"])
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if png:
        args = [ff, "-v", "error", "-y", "-framerate", str(FPS), "-start_number", str(png[1]), "-i", png[0]]
        if c["sound"]:
            args += ["-i", src, "-map", "0:v", "-map", "1:a"]
        args += ["-frames:v", str(b - a), "-r", str(FPS), "-c:v", "libx264rgb", "-qp", "0", "-pix_fmt", "rgb24"]
    else:
        args = [ff, "-v", "error", "-y", "-i", src, "-vf", f"trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS", "-r", str(FPS), "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p"]
    args += ["-af", f"atrim=start={a / FPS:.6f}:end={b / FPS:.6f},asetpts=PTS-STARTPTS", "-c:a", "flac"] if c["sound"] else ["-an"]
    tmp = dst + ".tmp.mkv"
    r = _run(args + [tmp])
    short = False
    if png and r.returncode == 0 and os.path.isfile(tmp):
        try:
            short = int(probe(tmp, ff).get("frames") or 0) != b - a  # ffmpeg skips a frame it cannot read and carries on
        except Exception:
            short = True
    if r.returncode != 0 or not os.path.isfile(tmp) or short:
        if os.path.isfile(tmp):
            os.remove(tmp)  # our own half-written cache file, never listed by the project
        raise RuntimeError("ffmpeg could not cut the frames to carry: " + r.stderr.decode("utf-8", "replace")[-400:])
    os.replace(tmp, dst)
    return dst


# ---------------------------------------------------------------- the edit list
def _secs(frames):
    """A length in plain words: "5.2 s", or "3 frames" when it is under half a second."""
    return f"{frames / FPS:.1f}".rstrip("0").rstrip(".") + " s" if frames >= FPS / 2 else f"{frames} frame{'s' if frames != 1 else ''}"


def _carried_ok(p, sid, prev, t):
    """Was this take really made from the clip before as it stands now?"""
    c, pk = t.get("carry"), kept(p, prev)
    if not c or not pk or c.get("from") != prev or c.get("sha256") != engine_sha(pk):
        return False
    before = span(p, prev, pk)
    return c.get("out_f") == before["out_f"] and int(c.get("frames") or 0) <= before["out_f"] - before["in_f"]


def approved_still(sh):
    """The shot's approved still (its version record), or None."""
    st = sh.get("still") or {}
    return next((v for v in st.get("versions") or [] if v["n"] == st.get("approved") and v.get("file")), None)


def _still_entry(p, sid, before, at):
    """A shot with no kept clip as it goes into a pass through the stills, or None when it has no picture to show.

    Its approved still is held for the shot's planned length, silent. A shot that carries on from the shot before and
    has no still of its own holds the picture before it: the last frame that plays of the kept clip before (`video`,
    with the frame in `at_f`), or the still the shot before is shown with. `held_from` names the shot the picture
    belongs to. With no picture before it either, the shot is left out, as in the film."""
    sh = p["shots"][sid]
    n = int(round(float(sh.get("length_s") or 0) * FPS))
    if n < 1:
        return None
    e = {"shot": sid, "scene": sh["scene"], "take": None, "in_f": 0, "out_f": n, "total": n, "carry": 0, "frames": n, "seconds": round(n / FPS, 3), "short_f": 0, "start_f": at,
         "join": "cut", "set_join": sh.get("join", "cut"), "audio": False, "level_db": 0.0, "trimmed": False, "quality": None, "still": True}
    v = approved_still(sh)
    if v:
        return dict(e, file=v["file"], width=int(v.get("width") or 0), height=int(v.get("height") or 0), video=False, held_from=None, at_f=None)
    if sh.get("join", "cut") == "cut" or not before:
        return None
    if before.get("still"):
        return dict(e, file=before["file"], width=before["width"], height=before["height"], video=before["video"], held_from=before["held_from"] or before["shot"], at_f=before["at_f"])
    if not before["video"]:
        return None
    return dict(e, file=before["file"], width=before["width"], height=before["height"], video=True, held_from=before["shot"], at_f=max(before["in_f"], before["out_f"] - 1))


def _stills_size(p, entries):
    """The size of a pass through the stills when no clip is kept: a Preview clip's for the film's shape. For a shape
    the Studio has no clip size for, the first still's own shape with its long side at 960."""
    known = STILLS_SIZE.get(str(p.get("aspect") or "").strip())
    if known:
        return known
    w, h = next(((c["width"], c["height"]) for c in entries if c["width"] and c["height"]), (0, 0))
    if not w:
        return STILLS_SIZE["9:16"]
    k = 960.0 / max(w, h)
    return max(2, int(round(w * k / 2)) * 2), max(2, int(round(h * k / 2)) * 2)


def edit_list(p, stills=False):
    """The film as it stands: every kept take in film order with the frames that play.
    -> {clips, missing, frames, seconds, width, height, warnings, of}

    With `stills`, the pass through the film before its clips are made: a shot with no kept take is in the list too, as
    an entry marked `still` (see _still_entry), and `stills` in the answer names those shots. A still never sets the
    film's size: that comes from the kept clips only, and from a Preview clip's size when no clip is kept at all.
    Without `stills` the answer is what it always was."""
    clips, missing, warnings, at = [], [], [], 0
    order = PR.film_order(p)
    for i, sid in enumerate(order):
        sh, t = p["shots"][sid], kept(p, sid)
        if not t:
            e = _still_entry(p, sid, clips[-1] if i and clips and clips[-1]["shot"] == order[i - 1] else None, at) if stills else None
            if e:
                clips.append(e)
                at += e["frames"]
            else:
                missing.append(sid)
            continue
        sp, f = span(p, sid, t), _facts(t)
        if sp["out_f"] <= sp["in_f"]:
            missing.append(sid)
            warnings.append({"shot": sid, "text": f"{sid} has no playable frames after the join. Keep a longer clip."})
            continue
        prev = order[i - 1] if i else None
        joined = "cut"
        if prev and sh.get("join", "cut") != "cut":
            if _carried_ok(p, sid, prev, t):
                joined = "motion_sound" if t["carry"].get("sound") else "motion"
            else:
                warnings.append({"shot": sid, "text": f"{sid} is set to carry on from {prev}, but its kept clip was not made from {prev}'s kept clip as it stands now. "
                                                      f"It plays as a plain cut until the clip is made again."})
        if not f["frames"]:
            warnings.append({"shot": sid, "text": f"The length of {sid}'s kept clip is not known, so its end is not trimmed."})
        used = sp["out_f"] - sp["in_f"]
        short = short_by(p, sid, t)
        if short:
            warnings.append({"shot": sid, "text": f"{sid}'s kept clip holds {_secs(used)} and the shot is planned at {_secs(used + short)}: the film is {_secs(short)} shorter here. "
                                                  f"Make the clip again, or set the shot's length to what the clip holds."})
        clips.append({"shot": sid, "scene": sh["scene"], "take": t["n"], "file": t["file"], "in_f": sp["in_f"], "out_f": sp["out_f"], "total": sp["total"], "carry": sp["carry"],
                      "frames": used, "seconds": round(used / FPS, 3), "short_f": short, "start_f": at, "join": joined, "set_join": sh.get("join", "cut"), "width": f["width"], "height": f["height"],
                      "audio": f["audio"] and not any(l.get("on",True) and l.get("mute_clips") for l in lanes(p)),
                      "level_db": float(sh.get("level_db") or 0), "trimmed": (sh.get("trim") or {}).get("take") == t["n"],
                      "quality": (t.get("provenance") or {}).get("quality"), "video": str(t["file"]).lower().endswith(VIDEO_EXT)})
        if sh.get("vfx"):
            clips[-1]["vfx"] = VFX.settings(sh["vfx"])
        if sh.get("camera_fx"):
            clips[-1]["camera_fx"] = TL.camera(sh["camera_fx"])
        at += used
    sizes = sorted({(c["width"], c["height"]) for c in clips if not c.get("still") and c["width"] and c["height"]}, key=lambda s: s[0] * s[1])
    w, h = sizes[-1] if sizes else (0, 0)
    if len(sizes) > 1:
        small = [c["shot"] for c in clips if not c.get("still") and (c["width"], c["height"]) != (w, h)]
        warnings.append({"shot": None, "text": f"The kept clips are not all one size. The export scales them to {w} x {h}; "
                                               f"{', '.join(small[:6])}{' and others' if len(small) > 6 else ''} {'is' if len(small) == 1 else 'are'} smaller and will look softer."})
    out = {"clips": clips, "missing": missing, "frames": at, "seconds": round(at / FPS, 2), "width": w, "height": h, "warnings": warnings, "of": len(order)}
    if stills:
        out["stills"] = [c["shot"] for c in clips if c.get("still")]
        if not sizes and out["stills"]:
            out["width"], out["height"] = _stills_size(p, clips)
    return out


def kept_only(el):
    """An edit list with the kept clips only: what the colour match measures and moves (a still has no take)."""
    return dict(el, clips=[c for c in el["clips"] if not c.get("still")]) if el.get("stills") else el


# ---------------------------------------------------------------- the export's size
def film_sizes(p):
    """The sizes the export offers besides "as made", from the film's shape: [{width, height}]. None for a shape the
    Studio has no film size for."""
    return [{"width": w, "height": h} for w, h in FILM_SIZES.get(str(p.get("aspect") or "").strip(), [])]


def film_size(p, size):
    """The size asked of an export as (width, height), or None for "as made". A size the film's shape is not offered is refused."""
    if size in (None, "", "made", "as made"):
        return None
    try:
        if isinstance(size, dict):
            w, h = int(size["width"]), int(size["height"])
        elif isinstance(size, str):
            w, h = (int(x) for x in re.split(r"\s*[xX]\s*", size.strip()))
        else:
            w, h = (int(x) for x in size)
    except (TypeError, ValueError, KeyError):
        raise ValueError("The export's size was not understood. Choose it in the export dialog.") from None
    offered = [(s["width"], s["height"]) for s in film_sizes(p)]
    if (w, h) not in offered:
        if not offered:
            raise ValueError(f"A {p.get('aspect') or 'film of this shape'} film is exported as made: no other size is offered for it.")
        raise ValueError(f"This film is {p.get('aspect')}: it is exported as made or at {' or '.join(f'{a} x {b}' for a, b in offered)}. {w} x {h} is not offered.")
    return w, h


def _fitted(w, h, W, H, many):
    """How a picture of w x h is made to fill W x H -> (the words after "was" or "were", crop_x, crop_y, left as made).
    It is resized until it covers the frame and what hangs over is cropped at the centre."""
    k = max(W / w, H / h)
    cx, cy = max(0, int(round(w * k)) - W), max(0, int(round(h * k)) - H)
    went = " and ".join(f"{n} px came off {'their' if many else 'its'} {side}" for n, side in ((cx, "width"), (cy, "height")) if n)
    if abs(k - 1) <= 0.001:  # the size it was made at already fills the frame: at most a few pixels go
        return (f"cropped from {w} x {h} to {W} x {H}: {went}" if went else f"made at {W} x {H}"), cx, cy, not went
    return f"{'enlarged' if k > 1 else 'made smaller'} from {w} x {h} to {W} x {H} with a resize" + (f" and cropped to that shape: {went}" if went else ""), cx, cy, False


def size_note(el, size):
    """What an export at a film size did to the pictures that went in, for its record:
    {width, height, from_width, from_height, crop_x, crop_y, text}. Each picture is resized until it covers the frame
    and what hangs over is cropped at the centre; nothing is made again.

    The kept clips (and a frame held from one) are read at their own size and the stills at theirs: an animatic's
    stills are far larger than its clips, and a film with no kept clip has no clip size at all. Where everything that
    went in is one size, the record carries that size and the crop that was taken. Where sizes differ, each kind is
    said by itself, a kind made at several sizes is said without a figure, and from_width, from_height and the crop
    are None."""
    W, H = size
    out = {"width": W, "height": H, "from_width": None, "from_height": None, "crop_x": None, "crop_y": None}
    entries = el.get("clips")
    if entries is None:  # an edit list's size alone
        kinds = [("picture", [(el["width"], el["height"])])]
    else:
        of = lambda still: [(c["width"], c["height"]) for c in entries if bool(c.get("still") and not c["video"]) == still]
        kinds = [(word, sizes) for word, sizes in (("clip", of(False)), ("still", of(True))) if sizes]
        if [k[0] for k in kinds] == ["clip"] and len(set(kinds[0][1])) == 1:
            kinds = [("picture", kinds[0][1][:1])]  # a film of kept clips of one size: its picture, as the record has always said
    said = []
    for word, sizes in kinds:
        many = len(sizes) > 1
        name, was = (f"The {word}s", "were") if many else (f"The {word}", "was")
        seen = sorted({z for z in sizes if z[0] and z[1]}, key=lambda z: z[0] * z[1])
        if not seen or len(seen) < len(set(sizes)):  # a size nobody recorded
            said.append((f"{name} {was} resized to {W} x {H} and cropped to that shape.", False, many))
        elif len(seen) > 1:
            said.append((f"{name} {was} made at several sizes ({', '.join(f'{x} x {y}' for x, y in seen)}): each was resized until it filled {W} x {H} and cropped to that shape.", False, many))
        else:
            words, cx, cy, as_made = _fitted(seen[0][0], seen[0][1], W, H, many)
            said.append((f"{name} {was} {words}" + (f": {'they are' if many else 'it is'} as made." if as_made else "."), as_made, many))
            if len(kinds) == 1:
                out.update(from_width=seen[0][0], from_height=seen[0][1], crop_x=cx, crop_y=cy)
    if len(said) == 1:
        text, as_made, many = said[0]
        return dict(out, text=text if as_made else f"{text} {'They were' if many else 'It was'} not made again.")
    return dict(out, text=" ".join(t for t, _, _ in said) + " Nothing was made again.")


# ---------------------------------------------------------------- sound lanes (music, effects): files you add
def lanes(p):
    return (p.get("cut") or {}).get("lanes") or []


def add_lane(root, p, filename, raw, label=""):
    """A sound file of your own under the film (music, an effect). It is mixed into the export and never given to an engine."""
    ext = os.path.splitext(str(filename))[1].lower()
    if ext not in AUDIO_EXT:
        raise ValueError("add a WAV, MP3, FLAC, M4A or OGG sound file")
    if len(raw) > LANE_MAX:
        raise ValueError("that sound file is over 80 MB")
    cut = p.setdefault("cut", {})
    ls = cut.setdefault("lanes", [])
    n = max([l["n"] for l in ls] or [0]) + 1
    rel = f"media/sound/lane_{n:02d}{ext}"
    dst = os.path.join(PR.folder(root, p["name"]), rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(raw)
    lane = {"n": n, "label": " ".join(str(label or os.path.splitext(os.path.basename(str(filename)))[0]).split())[:60], "file": rel, "start_s": 0.0, "level_db": -12.0, "on": True}
    secs = sound_seconds(dst)
    if secs:
        lane["seconds"] = secs  # how long it runs, for drawing it on the timeline
    ls.append(lane)
    return lane


def set_lane(p, n, start_s=None, level_db=None, on=None, mute_clips=None):
    lane = next((l for l in lanes(p) if l["n"] == int(n)), None)
    if not lane:
        raise KeyError(f"no sound lane {n}")
    if start_s is not None:
        if float(start_s) < 0:
            raise ValueError("a lane starts at 0 seconds or later")
        lane["start_s"] = round(float(start_s), 6)
    if level_db is not None:
        if not LEVEL_RANGE[0] <= float(level_db) <= LEVEL_RANGE[1]:
            raise ValueError(f"a level is between {LEVEL_RANGE[0]:g} and +{LEVEL_RANGE[1]:g} dB")
        lane["level_db"] = round(float(level_db), 1)
    if on is not None:
        lane["on"] = bool(on)
    if mute_clips is not None:
        lane["mute_clips"] = mute_clips is True
    return lane


def remove_lane(p, n):
    """Takes the lane out of the cut. Its file stays in the project's media folder."""
    ls = lanes(p)
    lane = next((l for l in ls if l["n"] == int(n)), None)
    if not lane:
        raise KeyError(f"no sound lane {n}")
    ls.remove(lane)
    return lane


# ---------------------------------------------------------------- export
def _duck_filter(on):
    """Smooth 9 dB dip in the background around enabled voiceovers, in film time."""
    windows = sorted((float(l["start_s"]), float(l["start_s"])+float(l["seconds"]))
                     for l in on if l.get("kind") == "voice" and l.get("duck") and l.get("seconds"))
    merged = []
    for start, end in windows:
        if merged and start <= merged[-1][1]+.4:
            merged[-1][1] = max(end, merged[-1][1])
        else:
            merged.append([start,end])
    if not merged:
        return ""
    dips = [f"clip(min((t-{a-.12:.4f})/0.12,({b+.28:.4f}-t)/0.28),0,1)" for a,b in merged]
    return ",volume='if(isnan(t),1,1-0.65*(" + "+".join(dips) + "))':eval=frame"


def export_graph(el, lane_list, measured=None, video=True, colour=None, size=None, rendered=None, master_db=0):
    """The ffmpeg filter graph for the film. Inputs are the clips in order, then the lanes that are on.
    Without `measured` the sound ends in a loudness measurement; with it, in the master at -14 LUFS.
    `colour` is {shot: ffmpeg filter} for the clips a scene's colour match changes (colour.py).
    `size` is a film size (width, height): every clip is resized until it covers that frame and what hangs over is
    cropped at the centre, so nothing is squeezed (a 768 x 1344 clip is 4:7, not 9:16). Without it the graph is what it
    always was: every clip scaled to the film's own size.
    An entry marked `still` (edit_list with stills) is one picture held for its length, silent: a looped image input,
    or the one frame of the clip before, cloned. A still is always fitted by cover and crop, never stretched."""
    colour = colour or {}
    parts, pads = [], []
    w, h = size or (el["width"], el["height"])
    cover = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1,format=yuv420p"
    fit = cover if size else f"scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p"
    for i, c in enumerate(el["clips"]):
        d = c["frames"] / FPS
        if video and c.get("still"):
            if c["video"]:  # the last frame of the clip before, held: with that clip's colour match, so the hold shows no step
                match = f",{colour[c['held_from']]}" if c["held_from"] in colour else ""
                parts.append(f"[{i}:v]trim=start_frame={c['at_f']}:end_frame={c['at_f'] + 1},setpts=PTS-STARTPTS,fps={FPS}{match},tpad=stop_mode=clone:stop={c['frames'] - 1},{fit}[v{i}]")
            else:
                parts.append(f"[{i}:v]trim=end_frame={c['frames']},setpts=PTS-STARTPTS,fps={FPS},{cover}[v{i}]")
        elif video and rendered and c["shot"] in rendered:
            parts.append(f"[{rendered[c['shot']]}:v]setpts=PTS-STARTPTS,fps={FPS},setsar=1,format=yuv420p{TL.filters(el['clips'], i, w, h, FPS)}[v{i}]")
        elif video:
            match = f",{colour[c['shot']]}" if c["shot"] in colour else ""
            parts.append(f"[{i}:v]trim=start_frame={c['in_f']}:end_frame={c['out_f']},setpts=PTS-STARTPTS,fps={FPS}{match},{fit}{TL.filters(el['clips'], i, w, h, FPS)}[v{i}]")
        if c["audio"]:
            fade = min(0.008, d / 4)  # a few milliseconds at each edge: a hard switch of sound clicks
            parts.append(f"[{i}:a]atrim=start={c['in_f'] / FPS:.6f}:end={c['out_f'] / FPS:.6f},asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                         f"volume={c['level_db']:g}dB,afade=t=in:d={fade:.4f},afade=t=out:st={d - fade:.4f}:d={fade:.4f},apad=whole_dur={d:.6f},atrim=duration={d:.6f}[a{i}]")
        else:
            parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={d:.6f}[a{i}]")
        pads.append((f"[v{i}]" if video else "") + f"[a{i}]")
    n = len(el["clips"])
    parts.append("".join(pads) + f"concat=n={n}:v={1 if video else 0}:a=1" + ("[v][clips]" if video else "[clips]"))
    mix = "[clips]"
    on = [l for l in lane_list if l.get("on", True)]
    duck = _duck_filter(on)
    if duck:
        parts.append("[clips]anull" + duck + "[bed]")
        mix = "[bed]"
    for k, l in enumerate(on):
        reduce = duck if l.get("kind") != "voice" else ""
        parts.append(f"[{n + k}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume={float(l.get('level_db') or 0):g}dB,"
                     f"adelay={int(round(float(l.get('start_s') or 0) * 1000))}:all=1{reduce}[m{k}]")
    if on:
        parts.append(mix + "".join(f"[m{k}]" for k in range(len(on))) + f"amix=inputs={len(on) + 1}:duration=first:normalize=0[mix]")
        mix = "[mix]"
    ln = f"loudnorm=I={LOUD['I']:g}:TP={MASTER_TP:g}:LRA={LOUD['LRA']:g}"
    if measured is None:
        parts.append(f"{mix}{ln}:print_format=json[a]")
    elif measured:
        gain = f"volume={max(-3.,min(3.,float(master_db))):.3f}dB," if master_db else ""
        parts.append(f"{mix}{ln}:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:measured_LRA={measured['input_lra']}:"
                     f"measured_thresh={measured['input_thresh']}:offset={measured['target_offset']}:linear=true,"
                     f"{gain}alimiter=limit={LIMIT:g}:attack=5:release=50:level=false,aresample=48000[a]")
    else:  # a silent film: nothing to measure, nothing to master
        parts.append(f"{mix}anull[a]")
    return ";".join(parts)


def _inputs(folder, el, lane_list):
    """The files ffmpeg reads, in the graph's order. `folder` is the project's folder, or "" for each file's path inside
    it: the export runs ffmpeg from that folder, so that a film of many shots stays inside the longest command Windows takes."""
    at = (lambda rel: os.path.join(folder, rel)) if folder else (lambda rel: rel)
    args = []
    for c in el["clips"]:
        if c.get("still") and not c["video"]:  # a still: the one picture, read again and again for a little longer than it is held
            args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{c['frames'] / FPS + 1:.3f}"]
        args += ["-i", at(c["file"])]
    for l in lane_list:
        if l.get("on", True):
            args += ["-i", at(l["file"])]
    return args


STILL_DIR = "cache/export/stills"  # inside the project: the first frame of a still that is an animated picture


def one_frame(folder, c):
    """The picture an animatic holds for this entry. A still that is an animated picture (an animated WebP or PNG can be
    added as a still) cannot be held by ffmpeg as it is, so its first frame is written once into the project's cache
    and held instead: -> the entry with that file, or the entry as it is for a single picture, a clip, or a file
    Pillow cannot open (ffmpeg is then left to read it, as before). Nothing in `media` is touched.
    An animated picture whose first frame cannot be read is refused in a sentence that names the shot."""
    if not c.get("still") or c.get("video"):
        return c
    from PIL import Image
    src = os.path.join(folder, str(c["file"]).replace("/", os.sep))
    try:
        im = Image.open(src)
    except Exception:
        return c
    try:
        if getattr(im, "n_frames", 1) <= 1:
            return c
        rel = f"{STILL_DIR}/{_slug(c['shot'])}_{_slug(os.path.splitext(os.path.basename(str(c['file'])))[0])}_{os.path.getsize(src)}.png"
        dst = os.path.join(folder, rel.replace("/", os.sep))
        if not os.path.isfile(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            im.seek(0)
            tmp = dst + f".{os.getpid()}.tmp"
            im.convert("RGB").save(tmp, format="PNG")
            os.replace(tmp, dst)
        return dict(c, file=rel)
    except Exception:
        raise ValueError(f"{c['shot']}'s still is an animated picture, and its first frame could not be read, so it cannot be held in the animatic. Nothing was written. "
                         f"Approve a single picture for {c['shot']}, or keep a clip for it.") from None
    finally:
        im.close()


def _cmd_len(args):
    """How long a command is as Windows is given it."""
    return len(subprocess.list2cmdline(args))


def _graph_args(graph, folder, file, rest, base=""):
    """The graph as ffmpeg is given it: on the command line while it is short and the whole command (`rest` is every
    other word of it) stays inside what Windows takes; else in a file in the project's cache, named by its path inside
    the project, where ffmpeg runs (`base` is "" then; the project's folder when ffmpeg is given full paths)."""
    if len(graph) <= INLINE_FILTER_MAX and _cmd_len(rest + ["-filter_complex", graph]) <= CMD_MAX:
        return ["-filter_complex", graph]
    with open(os.path.join(folder, GRAPH_DIR, file), "w", encoding="utf-8") as f:
        f.write(graph)
    return ["-/filter_complex", os.path.join(base, GRAPH_DIR, file) if base else f"{GRAPH_DIR}/{file}"]


WRITE_HEAD = ["-hide_banner", "-nostats", "-y", "-progress", "pipe:1"]
PROFILES = {"delivery": ("medium", "16"), "review": ("veryfast", "23"), "master": ("slow", "12")}
WRITE_TAIL = ["-map", "[v]", "-map", "[a]", "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]


def check_fits(ff, el, lane_list, base=""):
    """Refuses, in a sentence, an export whose command would be longer than Windows takes: before ffmpeg is started.
    Counted with the graph in its file, which is the shortest the command can be; what is left is one name for every
    clip, still and sound lane. The writing pass is the longer of the two, so it is the one counted."""
    at = (lambda rel: os.path.join(base, rel)) if base else (lambda rel: rel)
    tail = ["-/filter_complex", at(f"{GRAPH_DIR}/export_graph.txt")] + WRITE_TAIL + [at("media/exports/.00000000_000000.part.mp4")]
    count = lambda entries: _cmd_len([ff] + WRITE_HEAD + _inputs(base, dict(el, clips=entries), lane_list) + tail)
    clips = el["clips"]
    if count(clips) <= CMD_MAX:
        return
    fit = next((k for k in range(len(clips) - 1, 0, -1) if count(clips[:k]) <= CMD_MAX), 0)
    stills = sum(1 for c in clips if c.get("still"))
    if stills:
        fits = sum(1 for c in clips[:fit] if c.get("still"))
        raise ValueError(f"This animatic would hold {stills} stills, and one export can hold about {fits} on this computer: Windows limits how long one command to ffmpeg can be. Nothing was written. "
                         "Watch the pass through the stills in the Cut, which has no such limit, or export it once more shots have a kept clip: a clip takes about half the room of a still.")
    raise ValueError(f"This film has {len(clips)} kept clips, and one export can hold about {fit} on this computer: Windows limits how long one command to ffmpeg can be. Nothing was written. "
                     "A film this long cannot be exported as one file yet.")


def parse_loudness(stderr_text):
    """The numbers ffmpeg's loudnorm prints after a measuring pass, or {} when the film is silent."""
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr_text, re.S)
    if not m:
        raise RuntimeError("ffmpeg did not report the film's loudness")
    d = json.loads(m[-1])
    if "inf" in str(d.get("input_i", "")).lower():
        return {}
    return d


LOUD_NEAR = 0.5  # a film within this many LU of the target is on it


def measure_sound(path, ffmpeg=None):
    """How loud a written file really is: {"lufs", "dbtp"}, {} for a silent file, None when it could not be measured.
    One read of the file's sound with ffmpeg (the picture is not decoded). Nothing is written and nothing is made again."""
    ff = ffmpeg or find_ffmpeg()
    if not ff or not os.path.isfile(path):
        return None
    try:
        r = _run([ff, "-hide_banner", "-nostats", "-vn", "-i", path, "-af", "loudnorm=print_format=json", "-f", "null", "-"], timeout=1800)
        d = parse_loudness(r.stderr.decode("utf-8", "replace"))
        return {"lufs": round(float(d["input_i"]), 1), "dbtp": round(float(d["input_tp"]), 1)} if d else {}
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError):
        return None


def loudness_report(before_lufs, after, silent=False):
    """What the export says about its sound: the targets, the level before mastering, and what the written file
    measures (after_lufs, after_dbtp), with `on_target` and one sentence in `text`. The figures are reported as they
    are: the film is not written a second time to move them."""
    out = {"target_lufs": LOUD["I"], "peak_dbtp": LOUD["TP"], "before_lufs": before_lufs, "silent": bool(silent),
           "after_lufs": None, "after_dbtp": None, "on_target": None, "text": ""}
    if silent:
        return dict(out, text="The film has no sound.")
    if not after:
        return dict(out, text="The film was written, but its loudness could not be measured.")
    lufs, dbtp = float(after["lufs"]), float(after["dbtp"])
    off, over = round(lufs - LOUD["I"], 1), dbtp > LOUD["TP"]
    text = f"The file measures {lufs:g} LUFS with peaks at {dbtp:g} dBTP."
    if abs(off) > LOUD_NEAR:
        text += f" That is {abs(off):g} LU {'under' if off < 0 else 'over'} the {LOUD['I']:g} LUFS target."
    if over:
        text += f" The peaks are over the {LOUD['TP']:g} dBTP limit."
    return dict(out, after_lufs=lufs, after_dbtp=dbtp, on_target=abs(off) <= LOUD_NEAR and not over, text=text)


def export_film(root, name, on_progress=None, ffmpeg=None, size=None, stills=False, expected_rev=None, profile="delivery", captions=False):
    """Write the film: kept clips in film order, joins trimmed, lanes mixed, mastered to -14 LUFS. No engine runs.
    -> {file, seconds, clips, missing, width, height, loudness}. The file lands in the project's media/exports.
    `loudness` holds what the written file measures, read back once; the film is never written again to chase the target.

    `size` is a film size the film's shape is offered (film_sizes): the picture is resized and cropped to it, and the
    record says so in `film_size`. `stills` writes an animatic: a shot with no kept clip is held on its still for its
    planned length, silent (`stills` in the record names those shots). With neither, the export is what it always was."""
    ff = ffmpeg or find_ffmpeg()
    if not ff:
        raise RuntimeError("ffmpeg was not found on this computer; the export needs it")
    p = PR.load(root, name)
    _check_export_revision(p, expected_rev)
    target = film_size(p, size)
    fill_facts(p, PR.folder(root, name), ff)  # for this export only: the project is not saved here
    el = edit_list(p, stills=True) if stills else edit_list(p)
    if not el["clips"]:
        raise ValueError("No clip is kept and no still is approved yet, so there is nothing to export." if stills else "No clip is kept yet, so there is nothing to export.")
    held = el.get("stills") or []
    bad = [c["shot"] for c in el["clips"] if not c["video"] and not c.get("still")]
    if bad:
        raise ValueError(f"{', '.join(bad)}: the kept clip is not a video file and cannot go into the film.")
    folder = PR.folder(root, name)
    if held:  # a still that is an animated picture is held on its first frame (one_frame)
        el = dict(el, clips=[one_frame(folder, c) for c in el["clips"]])
    ls = lanes(p)
    # ffmpeg runs from the project's folder: every clip, still and lane, the graph's file and the film itself are named
    # by their path inside it, so the command's length does not grow with where the projects are kept. A folder whose
    # own path is too long for Windows to start a program in is the one exception: there the files are named in full,
    # as they always were, and a film too long for that is refused in a sentence like any other.
    base, cwd = ("", folder) if len(os.path.abspath(folder)) <= CWD_MAX else (folder, None)
    check_fits(ff, el, ls, base)  # more files than one command can name: said here, before ffmpeg is started
    os.makedirs(os.path.join(folder, GRAPH_DIR), exist_ok=True)
    out_dir = os.path.join(folder, "media", "exports")
    os.makedirs(out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    rel = f"media/exports/{_slug(name)}_{stamp}{'_stills' if held else ''}.mp4"
    inputs = _inputs(base, el, ls)
    head, tail = [ff, "-hide_banner", "-nostats", "-y"] + inputs, ["-map", "[a]", "-f", "null", "-"]
    try:
        r = _run(head + _graph_args(export_graph(el, ls, None, video=False), folder, "export_graph_sound.txt", head + tail, base) + tail, timeout=3600, cwd=cwd)
    except OSError as e:
        raise RuntimeError(_not_started(e)) from None
    if r.returncode != 0:
        raise RuntimeError("ffmpeg could not read the film's sound: " + r.stderr.decode("utf-8", "replace")[-600:])
    measured = parse_loudness(r.stderr.decode("utf-8", "replace"))
    part = f"media/exports/.{stamp}.part.mp4"
    tmp = os.path.join(folder, part)
    from . import colour as COL  # here, not at the top: colour.py builds on this module
    lines = COL.corrections(root, name, p, kept_only(el))
    from . import grading
    effects = {s: COL.filter_for(a, b) for s, (a, b) in lines.items()}
    grades = grading.filters(p, folder, base, GRAPH_DIR, kept_only(el)["clips"])
    for sid, lut in grades.items():
        effects[sid] = ",".join(filter(None, (effects.get(sid), lut)))
    with tempfile.TemporaryDirectory(dir=os.path.join(folder, GRAPH_DIR)) as directory:
        w, h = target or (el["width"], el["height"])
        rendered = VFX.prepare(root, name, ff, directory, cwd, el, w, h, target, effects, inputs, on_progress)
        sub = VFX.subtitles(ls, el["frames"]/FPS) if captions else ""
        extra = []
        if sub:
            path = os.path.abspath(os.path.join(directory, "voice.srt"))
            with open(path, "w", encoding="utf-8") as f:
                f.write(sub)
            extra = ["-map", f"{inputs.count('-i')}:s:0", "-c:s", "mov_text", "-disposition:s:0", "0",
                     "-metadata:s:s:0", "title=Voiceover"]
            inputs.extend(["-i", path])
        head, tail = [ff] + WRITE_HEAD + inputs, WRITE_TAIL + extra + [tmp if base else part]
        tail[tail.index("-preset")+1], tail[tail.index("-crf")+1] = PROFILES[profile]
        graph = export_graph(el, ls, measured, video=True, colour=effects, size=target, rendered=rendered,
                             master_db=p.get("cut",{}).get("post_master_db",0))
        args = head + _graph_args(graph, folder, "export_graph.txt", head + tail, base) + tail
        _encode(args, cwd, tmp, on_progress, el, 65 if rendered else 0)
    os.replace(tmp, os.path.join(folder, rel))
    made = probe(os.path.join(folder, rel), ff) or {}
    after = measure_sound(os.path.join(folder, rel), ff) if measured else None
    res = {"file": rel, "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": made.get("seconds", el["seconds"]), "frames": made.get("frames"), "clips": len(el["clips"]) - len(held),
           "missing": el["missing"], "width": w, "height": h, "lanes": [l["label"] for l in ls if l.get("on", True)], "colour_matched": sorted(lines),
           "loudness": loudness_report(float(measured["input_i"]) if measured else None, after, silent=not measured),
           "edit": [{"shot": c["shot"], "still": True, "frames": c["frames"], "held_from": c["held_from"]} if c.get("still") else {k: c[k] for k in ("shot", "take", "in_f", "out_f", "join")} for c in el["clips"]]}
    from . import delivery
    res["verification"] = delivery.check(os.path.join(folder,rel),ff,el["frames"],w,h,bool(sub))
    if sub:
        res["captions"] = True
    if profile != "delivery":
        res["profile"] = profile
    for entry, clip in zip(res["edit"], el["clips"]):
        if clip.get("vfx"):
            entry["vfx"] = clip["vfx"]
        if clip["shot"] in grades:
            library = p["cut"]["grades"]
            look = library["looks"][library["refs"][clip["shot"]]]
            entry["grade"] = {k: v for k, v in look.items() if k not in ("lut", "source")}
        if clip.get("camera_fx"):
            entry["camera_fx"] = clip["camera_fx"]
    if target:
        res["film_size"] = size_note(el, target)
    if held:
        res["stills"] = held
    return res


def _encode(args, cwd, tmp, on_progress, el, start):
    try:
        pr = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        raise RuntimeError(_not_started(e)) from None
    err = []
    th = threading.Thread(target=lambda: err.append(pr.stderr.read()), daemon=True)
    th.start()
    for line in pr.stdout:
        m = re.match(rb"out_time_(?:us|ms)=(\d+)", line.strip())
        if m and on_progress and el["seconds"]:
            on_progress(min(99, start + int(int(m.group(1)) / 1e6 / el["seconds"] * (100-start))))
    pr.wait()
    th.join(timeout=5)
    if pr.returncode != 0 or not os.path.isfile(tmp):
        if os.path.isfile(tmp):
            os.remove(tmp)
        raise RuntimeError("ffmpeg could not write the film: " + b"".join(err).decode("utf-8", "replace")[-600:])


def _not_started(e):
    """ffmpeg could not be started at all, in the Studio's words: Windows' own never reach the page."""
    if getattr(e, "winerror", None) == 206 or "too long" in str(e).lower():
        return "The export could not start: the command to ffmpeg for this many clips and stills is longer than Windows takes. Nothing was written."
    return "The export could not start ffmpeg on this computer. Nothing was written."


def plain_failure(e):
    """Why an export failed, as the Cut page says it. The Studio's own sentences are kept; an error from Windows about
    a file (its words carry the file's full path on this disk) is said in the Studio's."""
    if isinstance(e, OSError) and (e.errno is not None or getattr(e, "winerror", None)):
        return "Windows would not let the Studio read or write one of the export's files just now (another program may have it open, or the disk may be full). The film was not written. Try again."
    return str(e)


def _slug(name):
    return "".join(c if (c.isascii() and c.isalnum()) or c in "-_" else "_" for c in str(name)).strip("_") or "film"


def record_export(p, result):
    cut = p.setdefault("cut", {})
    cut.setdefault("exports", []).append(result)
    return result


def _check_export_revision(p, expected_rev):
    if expected_rev is not None and p["rev"] != expected_rev:
        raise ValueError("The film changed. Review the updated cut before exporting.")


class Exporter:
    """One export at a time per project, off the server's loop. status() says how far it is; the result is saved in the project."""

    def __init__(self):
        self.jobs = {}

    def start(self, root, name, save, size=None, stills=False, expected_rev=None, profile="delivery", captions=False):
        if profile not in PROFILES:
            raise ValueError("Unknown export profile.")
        j = self.jobs.get(name)
        if j and j["state"] == "running":
            raise RuntimeError("An export of this film is already running.")
        if expected_rev is not None:
            _check_export_revision(PR.load(root, name), expected_rev)
        if size:  # a size the film is not offered is refused here, before anything starts, so the page hears why
            film_size(PR.load(root, name), size)
        j = self.jobs[name] = {"state": "running", "pct": 0, "error": "", "result": None, "started": time.time()}

        def work():
            try:
                options = {"size": size, "stills": bool(stills)} if size or stills else {}
                if expected_rev is not None:
                    options["expected_rev"] = expected_rev
                if profile != "delivery":
                    options["profile"] = profile
                if captions:
                    options["captions"] = True
                res = export_film(root, name, on_progress=lambda pct: j.__setitem__("pct", pct), **options)
                save(res)
                j.update(state="done", pct=100, result=res)
            except Exception as e:  # shown on the Cut page, in the Studio's words; nothing is retried
                j.update(state="failed", error=plain_failure(e))

        threading.Thread(target=work, daemon=True).start()
        return self.status(name)

    def status(self, name):
        j = self.jobs.get(name)
        return {"state": "idle"} if not j else {k: j[k] for k in ("state", "pct", "error", "result")}
