"""Pin a frame of a kept take as a draft Library version (wave 2 of the continuity plan, item 2.2).

A sheet picture shows a person standing. When a shot needs them kneeling or sitting, a frame of a kept clip where
they do (Dadu kneeling, from S04 take 2 at 3.0 s) is a truer reference than any standing picture. Pinning grabs that
one frame with ffmpeg and adds it to the chosen person's, place's or thing's folder as a new draft version:
  - nothing is overwritten and nothing is approved: it arrives as a draft, like every result;
  - it keeps where it came from (shot, take, the take's hash, the frame and its time) and is marked "from a take",
    because a frame of a clip is softer and smaller than a picture made at full size;
  - no engine runs and nothing is queued. Only ffmpeg reads the take's file, inside the project's media folder.
The idea is plan 23.2's and Context-Loop's; Context-Loop is GPL, so none of its code or words are used.
"""
import math
import os
import tempfile

from . import cut as CUT
from . import project as PR

SOURCE = "take"           # a version's `source` when it was pinned from a take
KINDS = ("person", "place", "object")  # a thing is kind "object" in the Library (project.KINDS)
KIND_WORD = {"object": "thing"}


def _take(p, shot_id, n):
    sh = p["shots"].get(shot_id)
    if not sh:
        raise KeyError(f"there is no shot {shot_id} in this film")
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise ValueError("The take's number has to be a whole number.") from None
    t = next((x for x in sh["takes"] if x["n"] == n), None)
    if not t:
        raise KeyError(f"{shot_id} has no take {n}")
    if t.get("status") != "kept":
        raise ValueError(f"Take {n} of {shot_id} is not kept. A frame is pinned from a kept take only: keep it first, or choose the kept one.")
    if not str(t.get("file") or "").lower().endswith(CUT.VIDEO_EXT):
        raise ValueError(f"Take {n} of {shot_id} is not a video file, so there is no frame to pin.")
    return t


def frame_at(take, seconds):
    """The frame of the take's file shown at `seconds` from its start -> (frame, the take's frame count or 0).
    A time outside the file is refused in a sentence."""
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        raise ValueError("The time has to be a number of seconds.") from None
    total = CUT._facts(take)["frames"]
    if not math.isfinite(s):
        raise ValueError("The time has to be a number of seconds.")
    if s < 0:
        raise ValueError("The time has to be 0 s or later.")
    f = int(s * CUT.FPS + 1e-6)
    if total and f >= total:
        raise ValueError(f"The take is {total / CUT.FPS:.2f} s long; choose a time before its end.")
    return f, total


def plan(p, shot_id, n, seconds, item_id):
    """What a pin would do, checked, with nothing written -> {shot, take, frame, seconds, item, kind, name}."""
    t = _take(p, shot_id, n)
    it = p["library"].get(item_id)
    if not it:
        raise KeyError(f"there is no {item_id} in the Library")
    if it["kind"] not in KINDS:
        raise ValueError(f"{it['name']} is a {KIND_WORD.get(it['kind'], it['kind'])}; a frame is pinned to a person, a place or a thing.")
    f, _ = frame_at(t, seconds)
    return {"shot": shot_id, "take": t["n"], "frame": f, "seconds": round(f / CUT.FPS, 3), "item": item_id, "kind": it["kind"], "name": it["name"]}


def grab(src, frame, dst, ffmpeg=None):
    """Write frame `frame` of the video `src` to the PNG `dst` with ffmpeg. -> dst. Refuses in a sentence."""
    ff = ffmpeg or CUT.find_ffmpeg()
    if not ff:
        raise RuntimeError("ffmpeg was not found on this computer; pinning a frame needs it")
    r = CUT._run([ff, "-v", "error", "-y", "-i", src, "-vf", f"select='eq(n,{int(frame)})'", "-fps_mode", "passthrough", "-frames:v", "1", "-update", "1", dst], timeout=300)
    if r.returncode != 0 or not os.path.isfile(dst) or not os.path.getsize(dst):
        raise RuntimeError(f"ffmpeg could not take frame {int(frame)} out of the take. Nothing was added.")
    return dst


def pin(root, name, shot_id, n, seconds, item_id, ffmpeg=None):
    """Pin a frame of a kept take to a Library item as a new draft version -> the version.
    The frame is grabbed first, with nothing held; then, under the project's lock, a fresh copy of the project, the
    version and the save. A picture the item already has is refused (project.add_version), so pinning the same frame
    twice adds nothing."""
    p = PR.load(root, name)
    what = plan(p, shot_id, n, seconds, item_id)
    was = _take(p, shot_id, n)
    t = CUT.engine_take(p, shot_id, was)  # a frame with rain on it never goes into the Library
    if not t:
        src = CUT.rain_source(was)
        raise ValueError(f"Take {n} of {shot_id} has {CUT.post_words(was)} on it, and the clean take {src['n']} it was made from {CUT.source_gone(p, shot_id, src, 'pin a frame', CUT.post_words(was))}")
    folder = PR.folder(root, name)
    media = os.path.realpath(os.path.join(folder, "media"))
    src = os.path.realpath(os.path.join(folder, str(t["file"]).replace("\\", "/")))
    try:
        inside = os.path.commonpath([src, media]) == media
    except ValueError:
        inside = False
    if not inside or not os.path.isfile(src):
        raise FileNotFoundError(f"Take {t['n']} of {shot_id} has no file in the project's media folder. Nothing was added.")
    work = os.path.join(folder, "cache", "pin")
    os.makedirs(work, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".png", dir=work)
    os.close(fd)
    try:
        grab(src, what["frame"], tmp, ffmpeg)
        prov = {"from_take": {"shot": shot_id, "take": t["n"], "sha256": t["sha256"], "frame": what["frame"], "seconds": what["seconds"], "file": t["file"]}}
        w, h = PR._image_size(tmp)
        note = (f"A frame of {shot_id} take {t['n']} at {what['seconds']:.2f} s (frame {what['frame']}). It is softer than a picture made here"
                + (f" and smaller ({w} x {h})" if w and h else "") + ": use it for a pose or a moment, not for fine detail.")
        with PR.locked(root, name):
            p = PR.load(root, name)
            if (CUT.engine_take(p, shot_id, _take(p, shot_id, n)) or {}).get("sha256") != t["sha256"] or plan(p, shot_id, n, seconds, item_id) != what:  # changed while the frame was grabbed
                raise ValueError("The take or the Library changed while the frame was being taken. Nothing was added; pin it again.")
            from . import runs as RUNS  # here: runs imports much of the Studio
            before = RUNS._listed(p)
            try:
                v = PR.add_version(root, p, item_id, tmp, source=SOURCE, provenance=prov, checks=[{"level": "info", "text": note}])
                PR.save(root, p)
            except Exception:
                RUNS._take_back(root, name, p, before)  # the save did not happen: the copy this pin had just put into media goes again
                raise
        return v
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def targets(p, shot_id):
    """Whom a frame of this shot can be pinned to: the shot's people, places and things first, then the rest of the
    Library's -> [{"id", "name", "kind", "in_shot"}]."""
    uses = [u["item"] for u in p["shots"][shot_id]["uses"]]
    out = [{"id": i, "name": p["library"][i]["name"], "kind": p["library"][i]["kind"], "in_shot": True}
           for i in dict.fromkeys(uses) if i in p["library"] and p["library"][i]["kind"] in KINDS]
    out += [{"id": i, "name": it["name"], "kind": it["kind"], "in_shot": False} for i, it in p["library"].items() if it["kind"] in KINDS and i not in uses]
    return out
