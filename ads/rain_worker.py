"""The process that draws rain: python -I -B -s rain_worker.py <job.json>. CPU only, numpy, Pillow and ffmpeg.

It runs apart from ComfyUI so the event loop and the models' memory are never touched. It loads rain.py by its path (with -I
the script's folder is not on the path, and nothing of the Studio's or ComfyUI's is imported).

Talks in JSON lines on stdout: {"stage": "camera" | "picture" | "drawing" | "finishing", "done": n, "total": n}, then one {"ok": true, ...}
or {"ok": false, "error": sentence, "stopped": bool}. A line "stop" on stdin stops it; so does stdin closing, which is what
happens when ComfyUI dies. A stopped or failed run removes its own partial file.

Phase C: job["vision"] names the vision step's files for this take and map (vision_worker.py wrote them before this process
started). They are read with rain.Vision.load; a file that does not match is not used, and the rain is drawn as before. The worker
never fails because of them. A preview writes the key of what it drew beside its picture, and a run given that preview draws the
same frame and says whether it is the same picture.

Phase C.3: job["until"] (a preview of a take that cuts to another shot) is the frame the other shot begins. Only the frames before it
are read, measured, studied and drawn on, and the camera and the study measured on them are kept apart from the whole take's. A run
is never given one: the server refuses a take with a cut. This process does not look for cuts itself; it only refuses a job that
does not hold together (a run given `until`, a preview of a frame at or past it), so a server fault cannot draw past a cut it found.

Phase D: job["vision"] may also name the fine outlines (fine, fkey) and what the server planned to cut out (cutout). A fine file that
does not match turns off only the cut-out. The answer's "cutout" says what was really drawn, shape by shape, never what was planned. A
preview of a frame with someone cut out also writes them on plain green (cut_name), for looking at only.

Weather and light (plan section 26): a job with job["effects"], which the server sends only when something other than rain is on, and
every "preview5" job, is drawn by look.py (loaded by its path too): no camera, no map and no vision for a time of day. A run goes through
the same writer with the same arguments. "preview5" draws five frames over the clip at 480 px, each in a file of its own. A job with only
rain takes the path above, line for line.
"""
import hashlib
import importlib.util
import json
import os
import sys
import threading

import numpy as np


def say(**kw):
    sys.stdout.write(json.dumps(kw) + "\n")
    sys.stdout.flush()


def load(file="rain.py", as_name="ads_rain_engine"):
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location(as_name, os.path.join(here, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lower_priority():
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # below normal
        else:
            os.nice(5)
    except Exception:
        pass


def upto(job):
    """How many frames are drawn on: the whole take, or the frames before another shot begins (job["until"])."""
    u = job.get("until")
    return int(job["frames"]) if u is None else int(u)


def _cache_upto(path, job):
    """A camera or a study measured on the first shot only is not the whole take's: it is kept in a file of its own."""
    n = upto(job)
    return path if n == job["frames"] else f"{path[:-5]}_to{n}.json"


def camera_for(R, job, stop):
    """The camera's path through this take: read from its cache file when this map has been measured, else measured."""
    cache, N = _cache_upto(job["camera_cache"], job), upto(job)
    cam = _cached(cache, N, "v", R.CAMERA_V)
    if cam:
        return cam
    W, H = job["width"], job["height"]
    tw = min(R.WORK_W, W)
    th = int(round(H * tw / W))
    gray = R.read_gray(job["source"], tw, th, job["ffmpeg"])
    if len(gray) != job["frames"]:
        raise RuntimeError("The take's frames could not all be read.")
    gray = gray[:N]
    cam = R.track(gray, job["map"]["shapes"], tw / W, should_stop=stop.is_set, progress=lambda a, b: say(stage="camera", done=a, total=b))
    del gray
    _keep(cache, cam)
    return cam


def _cached(path, frames, version_key, version):
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                got = json.load(f)
            if got.get("frames") == frames and got.get(version_key) == version:
                return got
        except (OSError, ValueError):
            pass
    return None


def _keep(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _file_sha(job, what):
    """The SHA-256 a vision file has to have, or None when the job does not say."""
    return (((job.get("vision") or {}).get("files") or {}).get(what) or {}).get("sha256")


def _fine_matches(R, job):
    """Does the note beside the fine outlines (its sidecar) say they are this job's: this take, this map, these masks, this very file?"""
    v = job["vision"]
    want = {"v": R.FINE_V, "what": "fine", "source_sha": job.get("source_sha"), "fkey": v.get("fkey"), "masks_sha256": _file_sha(job, "masks"),
            "size": [job["width"], job["height"]], "frames": job["frames"], "file_sha256": _file_sha(job, "fine")}
    try:
        with open(os.path.splitext(v["fine"])[0] + ".json", encoding="utf-8") as f:
            side = json.load(f)
        return all(x is not None and side.get(k) == x for k, x in want.items())
    except Exception:
        return False


def vision_for(R, job):
    """The vision step's result for this take and map -> (Vision or None, words). Never raises: without it the rain is Phase B's. The
    fine outlines are judged on their own (here by their sidecar, then in Vision.load): when they are refused, the masks and the depth
    are still used, and Vision.fine_words says why nothing is cut out."""
    v = job.get("vision") or {}
    if not (v.get("masks") or v.get("depth")):
        return None, ""
    try:
        sha = {k: _file_sha(job, k) for k in ("masks", "depth", "fine")}
        fine = v.get("fine") if v.get("fine") and _fine_matches(R, job) else None
        got, words = R.Vision.load(v.get("masks"), v.get("depth"), job["width"], job["height"], job["frames"], job["map"]["shapes"], job.get("source_sha"), sha,
                                   fine_path=fine, fkey=v.get("fkey"))
        if got is not None and v.get("fine") and not fine:
            got.fine_words = R.FINE_WORDS
        return got, words
    except Exception:
        return None, "the vision result did not match this take, so it was not used"


def cutout_for(R, job, vision, rain):
    """What was really cut out of this take or preview, for its record: every person-like shape on the map, cut or not, and why not. The
    server's plan (job["vision"]["cutout"]) gives only the reasons and the frames to look at. None for a job without a vision part."""
    v = job.get("vision")
    if not isinstance(v, dict):
        return None
    plan = v.get("cutout") or {}
    planned, requested = plan.get("shapes") or {}, plan.get("requested") is True
    # why nothing could be cut out: the fine file was refused here, or the server had none to give
    failed = (vision.fine_words if vision is not None else "") or plan.get("why") or (R.FINE_WORDS if v.get("fine") and vision is None else "")

    def why_not(p):
        if not requested:
            return "Cut people out was off"
        if p and not p.get("cut") and p.get("why"):
            return p["why"]
        if p is None and planned:
            return "too many shapes to follow"
        return failed or "its finer outline could not be made"
    rows = []
    for s in job["map"]["shapes"]:
        if R._is_person(s):
            p, cut = planned.get(s["id"]), s["id"] in rain.cut
            look = p.get("look") if p and (cut or not p.get("cut")) else None   # planned and not drawn: nothing to look at
            rows.append({"id": s["id"], "label": s.get("label") or s["id"], "cut": cut, "why": "" if cut else why_not(p), "look": look})
    used = bool(rain.cut)
    words = "" if used else failed if requested else "Cut people out was off."
    file = dict((v.get("files") or {}).get("fine") or {}) if used else None
    return {"requested": requested, "used": used, "words": words, "shapes": rows, "dry_beside": list(rain.check.get("dry_beside") or []),
            "file": {"name": file.get("name"), "sha256": vision.sha.get("fine")} if file is not None else None}


def vision_used(vision):
    """What the drawing really used: the masks only when at least one shape was followed well enough to replace its polygon (a file
    whose every shape failed the flicker check draws each one as in Phase B), and which shapes those were."""
    followed = list(vision.followed) if vision is not None and vision.has_masks else []
    return {"used": {"masks": bool(followed), "depth": bool(vision is not None and vision.has_depth)}, "followed": followed}


def vision_checks(said, job):
    """What the drawing measured, for the take's record: rain on people, the depth's calibration, and the zones (Dry, the Drips edge)
    carried with the followed roof because the camera's path failed its check, by their labels."""
    out = dict(people_max=said.get("people_max", 0), people_frames=said.get("people_frames", 0), **({"calibration": said["calibration"]} if "calibration" in said else {}))
    out.update({k: said[k] for k in ("people_checked", "people_unvouched", "people_unvouched_from") if k in said})   # the frames it could vouch for
    if said.get("roof_carried"):
        labels = {s["id"]: s.get("label") or s["id"] for s in (job.get("map") or {}).get("shapes") or []}
        out["roof_carried"] = [labels.get(k, k) for k in said["roof_carried"]]
    return out


def _masks_key(job, vision):
    return (job.get("vision") or {}).get("mkey") if vision is not None and vision.has_masks else None


def scene_for(R, job, cam, stop, vision=None):
    """What the take's picture says about this map (materials, the roof's real edge, the leaf tips followed through the take): read
    from its cache file when this map has been studied by this engine and with the same followed masks (the same key and the same file:
    masks made again are another result), else read from the take once. The fine outlines have no part in it."""
    mkey = _masks_key(job, vision)
    used = {"masks": mkey, "masks_sha": vision.sha.get("masks") if mkey else None}
    cache, N = _cache_upto(job["scene_cache"], job), upto(job)
    got = _cached(cache, N, "v", R.RAIN_ENGINE)
    if got and got.get("vision") == used:
        return got
    W, H = job["width"], job["height"]
    tw = min(R.WORK_W, W)
    th = int(round(H * tw / W))
    g = R.frames(job["source"], tw, th, job["ffmpeg"], resize=True)
    try:
        scene = R.study((a for _, a in zip(range(N), g)), job["map"], cam, tw / W, N,
                        should_stop=stop.is_set, progress=lambda a, b: say(stage="picture", done=a, total=b), vision=vision if mkey else None)
    finally:
        g.close()
    if scene["frames"] != N:
        raise RuntimeError("The take's frames could not all be read.")
    scene["vision"] = used
    _keep(cache, scene)
    return scene


def preview_parts(R, job, frame, vision, cut=()):
    """What a picture of one frame is drawn from. The fine outlines are part of it only when someone is cut out with them."""
    sha = vision.sha if vision is not None else {}
    return {"source_sha": job.get("source_sha"), "map_sha": R.map_sha(job["map"]), "settings": R.clean_settings(job["settings"]), "seed": int(job["seed"]),
            "engine": R.RAIN_ENGINE, "frame": int(frame), "masks_sha": sha.get("masks") if vision is not None and vision.has_masks else None,
            "depth_sha": sha.get("depth") if vision is not None and vision.has_depth else None,
            "fine_sha": sha.get("fine") if cut else None, "cut": sorted(cut) if cut else None}


def preview_key(parts):
    """The same key, the same picture."""
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


def look_parts(R, L, job, effects, study_key):
    """Weather and light's part of a preview key (plan 26.9): the look's engine and versions, what is drawn, the whole map and the look
    study's key. Only a job with something other than rain on has it, so a rain-only preview key is made of the same parts as before."""
    m = job.get("look_map")
    return {"engine": L.LOOK_ENGINE, "effect_v": L.EFFECT_V, "effects": effects, "map_sha": R.map_sha(m) if m else None, "study": study_key,
            "dither": bool(job.get("dither"))}


def look_preview_parts(R, L, job, frame, effects, study_key):
    """What a picture of one frame of a look without rain is drawn from: the take, the seed (grain), the frame and the look."""
    return {"source_sha": job.get("source_sha"), "seed": int(job["seed"]), "frame": int(frame), "look": look_parts(R, L, job, effects, study_key)}


# what each part of a preview is called when it is another one now
CHANGES = (("the map", ("map_sha",)), ("the settings", ("settings",)), ("the seed", ("seed",)), ("the engine", ("engine",)), ("the shapes' outlines", ("masks_sha",)),
           ("the depth", ("depth_sha",)), ("what is cut out", ("fine_sha", "cut")), ("the light", ("look",)))


def changed_parts(was, now):
    """What is another one since the preview, by name. A preview kept without its parts was drawn by an older engine."""
    if not isinstance(was, dict):
        return ["the engine"]
    return [name for name, keys in CHANGES if any(was.get(k) != now.get(k) for k in keys)]


def _not_compared(R, job, was, now, vision, rain):
    """Why a preview that was seen is not the run's picture: what changed, and why someone cut out in it is not cut out now."""
    changed = changed_parts(was, now)
    why = "since the preview, " + (", ".join(changed) + " changed" if changed else "something it was drawn from changed")
    rows = (cutout_for(R, job, vision, rain) or {}).get("shapes") or []
    for row in rows:
        if isinstance(was, dict) and row["id"] in (was.get("cut") or []) and not row["cut"]:
            why += f". {row['label']} was cut out in it and is not now: {row['why']}"
    return {"compared": False, "why": why, "seen": True, "changed": changed}


def first_frame(R, job):
    """Frame 0 in the take's own size: a preview and the run are given the same one."""
    g = R.frames(job["source"], job["width"], job["height"], job["ffmpeg"])
    try:
        return next(g).copy()
    except StopIteration:
        raise RuntimeError("The take's first frame could not be read.") from None
    finally:
        g.close()


def make_rain(R, job, cam, scene, vision=None):
    W, H = job["width"], job["height"]
    models = R.models_for(job["source"], W, H, job["map"]["shapes"], job["ffmpeg"])
    return R.Rain(W, H, upto(job), job["map"], job["settings"], job["seed"], cam, models, first=first_frame(R, job), scene=scene, vision=vision, cut_at=job.get("until"))


def cut_name(out):
    """Where a preview's cut-out picture goes: preview.png, preview.cut.png."""
    return os.path.splitext(out)[0] + ".cut.png"


def preview_files(out):
    """Every file a preview writes, finished and temporary."""
    cut = cut_name(out)
    return [out, out + ".tmp.png", cut, cut + ".tmp.png", out + ".json", f"{out}.json.{os.getpid()}.tmp"]


def preview(R, job, cam, scene, stop, vision=None):
    from PIL import Image
    W, H, f = job["width"], job["height"], int(job["frame"])
    rain = make_rain(R, job, cam, scene, vision)
    for i, rgb in enumerate(R.frames(job["source"], W, H, job["ffmpeg"])):
        if stop.is_set():
            raise R.Stopped()
        if i < f - R.LIFE:
            continue
        rain.observe(i, rgb)
        say(stage="drawing", done=i - max(0, f - R.LIFE) + 1, total=f - max(0, f - R.LIFE) + 1)
        if i == f:
            out, cut = job["out"], cut_name(job["out"]) if rain.cut else None
            parts = preview_parts(R, job, f, vision, rain.cut)
            pics = ([(cut, rain.cut_picture(i, rgb))] if cut else []) + [(out, rain.draw(i, rgb))]   # the picture last, and its note after it
            for p, a in pics:
                Image.fromarray(a).save(p + ".tmp.png")
                os.replace(p + ".tmp.png", p)
            _keep(out + ".json", {"key": preview_key(parts), "frame": f, "parts": parts})
            return {"file": out, "frame": f, "cut_file": cut, "engine": R.RAIN_ENGINE, "people": dict(rain.check), "cutout": cutout_for(R, job, vision, rain), "bodies": rain.bodies}
    raise RuntimeError("That frame is not in the take.")


def _preview_seen(job):
    """The preview the owner last saw of this take, when the server passed one -> (frame, key, png path, its parts or None) or None."""
    p = job.get("preview") or {}
    try:
        with open(p["meta"], encoding="utf-8") as fh:
            meta = json.load(fh)
        if os.path.isfile(p["png"]):
            return int(meta["frame"]), str(meta["key"]), p["png"], meta.get("parts")
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def run(R, job, cam, scene, stop, vision=None):
    W, H, N = job["width"], job["height"], job["frames"]
    rain = make_rain(R, job, cam, scene, vision)
    seen, compared = _preview_seen(job), {"compared": False, "why": "no preview was seen", "seen": False, "changed": []}
    if seen:
        now = preview_parts(R, job, seen[0], vision, rain.cut)
        if seen[1] != preview_key(now):
            compared, seen = _not_compared(R, job, seen[3], now, vision, rain), None
    wr = R.writer(job["source"], job["out"], W, H, job["fps"], job["ffmpeg"])
    n = 0
    try:
        for i, rgb in enumerate(R.frames(job["source"], W, H, job["ffmpeg"])):
            if stop.is_set():
                raise R.Stopped()
            rain.observe(i, rgb)
            out = rain.draw(i, rgb)
            if seen and i == seen[0]:  # the run's own frame against the picture the owner looked at
                from PIL import Image
                with Image.open(seen[2]) as im:
                    was = np.asarray(im.convert("RGB")) if im.size == (W, H) else None
                diff = int(np.abs(out.astype(np.int16) - was.astype(np.int16)).max()) if was is not None else 255
                compared = {"compared": True, "why": "", "frame": i, "equal": diff == 0, "max_diff": diff, "seen": True, "changed": []}
            wr.stdin.write(out.tobytes())
            n = i + 1
            if n % 2 == 0 or n == N:
                say(stage="drawing", done=n, total=N)
        say(stage="finishing", done=0, total=1)
        wr.stdin.close()
        if wr.wait() != 0:
            raise RuntimeError("ffmpeg could not write the clip.")
    except BaseException:
        try:
            wr.stdin.close()
        except OSError:
            pass
        wr.kill()
        wr.wait()
        raise
    if n != N:
        raise RuntimeError(f"Only {n} of the take's {N} frames could be read.")
    return {"file": job["out"], "frames": n, "engine": R.RAIN_ENGINE, "people": dict(rain.check), "preview": compared, "cutout": cutout_for(R, job, vision, rain), "bodies": rain.bodies}


# ---------------------------------------------------------------- Weather and light (plan 26.6 and 26.9)
# Phase 1 draws a time of day alone: look.py's grade on each clean frame, through the writer rain uses, unchanged. Rain alone never comes
# here (the server sends `effects` only when something other than rain is on). Rain drawn on the graded frame is Phase 2 (26.7.7), so a
# job with both is refused, here as on the server, before anything is decoded.
RAIN_WITH_LOOK = "Rain with a time of day is not in this version yet: choose Time of day or Rain."
FIVE_NO_RAIN = "Five frames are drawn without rain, because each frame of rain needs the frames before it. Turn Rain off, or preview one frame."
NOTHING = "Nothing to add: turn on Time of day or Rain."   # rainrun.NOTHING, word for word
FIVE_W = 480   # how wide the five frames are


def is_look(job):
    """A Weather and light job: five frames, or anything the server sent effects for."""
    return job.get("mode") == "preview5" or "effects" in job


def five_frames(n):
    """The five frames that show the change over the clip: the first, a quarter, the middle, three quarters and the last."""
    n = int(n)
    return sorted({int(round(k * (n - 1) / 4)) for k in range(5)}) if n > 0 else []


def _transfer_tag(R, job):
    """The take's own transfer tag: recorded on the take and in the study's key, never used to choose a curve (26.6, step 2)."""
    try:
        return R.colour_tags(job["source"], job["ffmpeg"]).get("color_transfer")
    except Exception:
        return None


def look_study_for(R, L, job):
    """The look study for this take, map and transfer tag, from its file in cache/rain when it was measured -> (study or None, key,
    path, tag). It is measured from the frames a run or five frames decode anyway (look_keep_study)."""
    tag = _transfer_tag(R, job)
    m = job.get("look_map")
    key = L.study_key(R.map_sha(m) if m else None, None, None, tag)
    path = os.path.join(job["study_dir"], L.study_name(job["source_sha"], key))
    got = None
    try:
        with open(path, encoding="utf-8") as fh:
            j = json.load(fh)
        if j.get("v") == L.LOOK_V and j.get("key") == key and j.get("take_frames") == job["frames"] and isinstance(j.get("study"), dict):
            got = j["study"]
    except (OSError, ValueError, AttributeError):
        pass
    return got, key, path, tag


def look_keep_study(L, job, key, path, grabbed):
    study = L.study(grabbed, job.get("look_map"))
    _keep(path, {"v": L.LOOK_V, "key": key, "source_sha": job.get("source_sha"), "take_frames": job["frames"], "study": study})
    return study


def look_preview(R, L, job, look, effects, key, stop):
    """One frame of the look: decoded from frame 0 as rain's are (frames() always starts there), drawn alone. Nothing is carried from
    one frame to the next, so it is frame f of the run, byte for byte."""
    from PIL import Image
    W, H, f = job["width"], job["height"], int(job["frame"])
    g = R.frames(job["source"], W, H, job["ffmpeg"])
    try:
        for i, rgb in enumerate(g):
            if stop.is_set():
                raise R.Stopped()
            if i == f or i % 4 == 0:
                say(stage="drawing", done=i + 1, total=f + 1)
            if i == f:
                out = job["out"]
                parts = look_preview_parts(R, L, job, f, effects, key)
                Image.fromarray(look.frame(i, rgb)).save(out + ".tmp.png")
                os.replace(out + ".tmp.png", out)
                _keep(out + ".json", {"key": preview_key(parts), "frame": f, "parts": parts})
                return {"file": out, "frame": f, "cut_file": None, "engine": L.LOOK_ENGINE}
    finally:
        g.close()
    raise RuntimeError("That frame is not in the take.")


def look_five(R, L, job, look, effects, key, stop, picks):
    """Five frames over the clip at 480 px, in one decode to the last frame, each in a file of its own beside a note with their key:
    five_<take>.<frame>.png and five_<take>.json. The one-frame preview's files are another name and are never touched."""
    from PIL import Image
    W, H, N = job["width"], job["height"], job["frames"]
    want = five_frames(N)
    w5 = min(FIVE_W, W)
    h5 = max(1, int(round(H * w5 / W)))
    base = job["out"][:-4]
    files, grabbed, end = [], [], max(want + sorted(picks))
    g = R.frames(job["source"], W, H, job["ffmpeg"])
    try:
        for i, rgb in enumerate(g):
            if stop.is_set():
                raise R.Stopped()
            if i in picks:
                grabbed.append(rgb.copy())
            if i in want:
                im = Image.fromarray(look.frame(i, rgb))
                if w5 != W:
                    im = im.resize((w5, h5), Image.LANCZOS)
                p = f"{base}.{i}.png"
                im.save(p + ".tmp.png")
                os.replace(p + ".tmp.png", p)
                files.append(p)
            if i % 4 == 0 or i == end:
                say(stage="drawing", done=i + 1, total=end + 1)
            if i >= end:
                break
    finally:
        g.close()
    if len(files) != len(want):
        raise RuntimeError(f"Only {len(files)} of the five frames could be read from the take.")
    parts = {"source_sha": job.get("source_sha"), "seed": int(job["seed"]), "frames": want, "look": look_parts(R, L, job, effects, key)}
    _keep(base + ".json", {"key": preview_key(parts), "frames": want, "parts": parts, "files": [os.path.basename(x) for x in files]})
    return {"files": files, "frames": want, "engine": L.LOOK_ENGINE}, grabbed


def look_run(R, L, job, look, effects, key, stop, picks):
    """The whole take with the look on it, through rain's writer with the same arguments: the source's colour tags, its sound copied."""
    W, H, N = job["width"], job["height"], job["frames"]
    seen, compared = _preview_seen(job), {"compared": False, "why": "no preview was seen", "seen": False, "changed": []}
    if seen:
        now = look_preview_parts(R, L, job, seen[0], effects, key)
        if seen[1] != preview_key(now):
            changed = changed_parts(seen[3], now)
            compared = {"compared": False, "why": "since the preview, " + (", ".join(changed) + " changed" if changed else "something it was drawn from changed"),
                        "seen": True, "changed": changed}
            seen = None
    grabbed = []
    wr = R.writer(job["source"], job["out"], W, H, job["fps"], job["ffmpeg"])
    n = 0
    try:
        for i, rgb in enumerate(R.frames(job["source"], W, H, job["ffmpeg"])):
            if stop.is_set():
                raise R.Stopped()
            if i in picks:
                grabbed.append(rgb.copy())
            out = look.frame(i, rgb)
            if seen and i == seen[0]:  # the run's own frame against the picture the owner looked at
                from PIL import Image
                with Image.open(seen[2]) as im:
                    was = np.asarray(im.convert("RGB")) if im.size == (W, H) else None
                diff = int(np.abs(out.astype(np.int16) - was.astype(np.int16)).max()) if was is not None else 255
                compared = {"compared": True, "why": "", "frame": i, "equal": diff == 0, "max_diff": diff, "seen": True, "changed": []}
            wr.stdin.write(out.tobytes())
            n = i + 1
            if n % 2 == 0 or n == N:
                say(stage="drawing", done=n, total=N)
        say(stage="finishing", done=0, total=1)
        wr.stdin.close()
        if wr.wait() != 0:
            raise RuntimeError("ffmpeg could not write the clip.")
    except BaseException:
        try:
            wr.stdin.close()
        except OSError:
            pass
        wr.kill()
        wr.wait()
        raise
    if n != N:
        raise RuntimeError(f"Only {n} of the take's {N} frames could be read.")
    return {"file": job["out"], "frames": n, "engine": L.LOOK_ENGINE, "preview": compared}, grabbed


def look_main(R, job, stop):
    """A Weather and light job, to its last line: {"ok": true, ...} with the look study and the preview check, or an error raised."""
    L = load("look.py", "ads_look_engine")
    effects = L.clean_effects(job.get("effects"), job.get("look_map"))
    if job["mode"] == "preview5" and "rain" in effects:
        raise RuntimeError(FIVE_NO_RAIN)
    if "rain" in effects:
        raise RuntimeError(RAIN_WITH_LOOK if len(effects) > 1 else "Rain alone is drawn by Add rain's own path.")
    if not effects:
        raise RuntimeError(NOTHING)
    study, key, path, tag = look_study_for(R, L, job)
    look = L.Look(effects, job["frames"], job["width"], job["height"], seed=job["seed"], study=study, transfer_tag=tag, dither=job.get("dither", L.DITHER_DEFAULT))
    picks = set() if study is not None else set(L.study_frames(job["frames"]))
    grabbed = []
    if job["mode"] == "preview":
        out = look_preview(R, L, job, look, effects, key, stop)
    elif job["mode"] == "preview5":
        out, grabbed = look_five(R, L, job, look, effects, key, stop, picks)
    else:
        out, grabbed = look_run(R, L, job, look, effects, key, stop, picks)
    if study is None and picks and len(grabbed) == len(picks):
        study = look_keep_study(L, job, key, path, grabbed)
    seen = out.pop("preview", None)
    if seen is not None:
        out["checks"] = {"preview": seen, "preview_equal": seen["equal"] if seen.get("compared") else None}
    say(ok=True, look=True, study=study, study_key=key, transfer_tag=tag, **out)


def past_the_cut(job):
    """A job that does not hold together -> a sentence, or "": a run given the frame another shot begins at (the server refuses a take
    with a cut, so it never sends one), or a preview of a frame at or past it. It finds no cut of its own: the server's finders do."""
    until = job.get("until")
    if job["mode"] != "preview" and until is not None:
        return "This take changes to another shot, so rain cannot be laid on the whole of it. No take was added."
    if until is not None and int(job.get("frame", 0)) >= int(until):
        return f"Frame {int(job['frame'])} is another shot (it begins at frame {int(until)}), and the map was drawn on the first. Nothing was drawn."
    return ""


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        job = json.load(f)
    lower_priority()
    # Everything that loads a library comes first. On Windows, loading a DLL while another thread is blocked reading this
    # pipe hangs the process for good (seen with numpy), so the thread that listens for "stop" starts after it.
    R = load()
    from PIL import Image
    Image.preinit()
    stop = threading.Event()

    def listen():
        try:
            for line in sys.stdin:
                if line.strip() == "stop":
                    break
        except (OSError, ValueError):
            pass
        stop.set()  # asked to, or stdin closed because the server is gone

    threading.Thread(target=listen, daemon=True).start()
    try:
        refused = past_the_cut(job)
        if refused:
            raise RuntimeError(refused)
        if is_look(job):  # Weather and light: a pass of its own. Rain alone never comes here, so its path below is as it was
            look_main(R, job, stop)
            return 0
        cam = camera_for(R, job, stop)
        if stop.is_set():
            raise R.Stopped()
        said = R.camera_refusal(cam)
        if said and job["mode"] != "preview" and job.get("accept_camera") is not True:
            raise RuntimeError(said + " No take was added. Look at the preview, then tick Use this camera path anyway if it is right.")
        vision, vwords = vision_for(R, job)
        scene = scene_for(R, job, cam, stop, vision)
        if stop.is_set():
            raise R.Stopped()
        out = preview(R, job, cam, scene, stop, vision) if job["mode"] == "preview" else run(R, job, cam, scene, stop, vision)
        study = {"materials": scene.get("materials") or {}, "eaves": {k: v["moved"] for k, v in (scene.get("eaves") or {}).items()}, "tips": len(scene.get("tips") or [])}
        people, seen = out.pop("people", {}), out.pop("preview", None)
        checks = vision_checks(people, job)
        if seen is not None:
            checks["preview"] = seen
        out["vision"] = dict(vision_used(vision), words=vwords, checks=checks, summary=(job.get("vision") or {}).get("summary"))
        say(ok=True, camera=dict(cam["summary"], surfaces=sorted(cam.get("surfaces") or {}), fallbacks=cam.get("fallbacks") or [], check=cam.get("check") or {}), study=study, **out)
    except R.Stopped:
        _clean(job)
        say(ok=False, stopped=True, error="Stopped. No take was added.")
    except BaseException as e:
        _clean(job)
        say(ok=False, stopped=False, error=" ".join(str(e).split())[:300] or type(e).__name__)
        return 1
    return 0


def _clean(job):
    """Takes away what a stopped or failed job wrote: a run's clip, or everything a preview writes."""
    out = job.get("out")
    if out and job.get("mode") == "preview5":   # five frames: every file of its own name, finished or not
        d, stem = os.path.split(out[:-4])
        try:
            names = [os.path.join(d, x) for x in os.listdir(d) if x.startswith(stem + ".")]
        except OSError:
            names = []
        out, more = None, names
    else:
        more = []
    for p in more + ([] if not out else preview_files(out) if job.get("mode") == "preview" else [out]):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)  # the thread that listens for "stop" is parked on stdin, and a normal exit can hang on it
