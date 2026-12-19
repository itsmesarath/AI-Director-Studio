"""Add rain to a take: its card, its map, one frame's preview, and the run that lands as a new draft take.

The rules, kept here on the server whatever a page believes:
  - a run starts only with the confirm word RAIN; one press, one run; nothing retries and nothing is kept by itself;
  - the source take is only read. Its sound is copied unchanged. A run that fails or is stopped leaves no take and takes
    back its own partial file;
  - CPU only, in a process of its own (rain_worker.py), and never while ComfyUI renders or a clip is out, because memory is at
    the limit. The gate fails closed: what cannot be read counts as busy. A render that starts during a run stops the rain;
  - the map belongs to the source take and is not part of what the clip was made from, so editing it never marks a clip
    for redoing. It is the owner's: a suggested map is labelled so and is not saved until he accepts it.

Phase C, the vision step (vision_worker.py, in the vision venv's own python): before the rain is drawn, SAM 2.1 small follows the
owner's shapes through the take and Video Depth Anything Small reads its depth, once per take and map; preview and run read the same
files. It runs on the graphics card only while it holds the GPU lane as owner "vision" (a short lease, renewed while it works), and
it yields to H3 like image and audio: a render that starts stops it at once. Without the lane the depth may be read on the processor
when that is quick, and the shapes are not followed. Nothing ever blocks a rain take on it: whatever it could not do is said in plain
words on the card and in the take's provenance, and the rain is drawn as before for that part.

Phase C.3: a take that cuts or dissolves to another shot is refused before anything is drawn, whatever the camera tick says: the map
was drawn on the first shot (Temple pond S01 t4, 2026-11-25: after its cut at frame 70 the Steps' sheen and the rain lay on Latha).
The processor's finder (rain.find_cuts, kept per take) or the vision step's own cut is enough. A preview is allowed before the cut only.

Phase D: the vision step has a third part, "fine": a finer outline of each Moving shape, and of each In front shape without Camera, so
the rain is drawn unbroken behind it and the take's own pixels are laid back. What differs between the parts is in VW.PARTS. A fine file
belongs to one take, one map (fkey), one masks file (its hash) and one model. A finished one, also one that refuses every shape, is kept
and used. One that could not be finished serves only the job that made it; the owner's next press makes it again. So it is with a file of
any part that is damaged (its own hash is not the one in its sidecar). Whether cutting out was asked for is the owner's Cut people out
switch alone; what was really cut out is what the rain worker says it drew, never what was planned.

Weather and light (plan section 26), Phase 1: a time of day on a copy of the clean take, drawn by the rain worker with look.py, in this
one job slot, behind the same gate, Stop and H3 watcher. A body's `effects` say what is drawn (look.clean_effects); a body without them is
an old page, and so rain. Rain alone keeps its word RAIN and today's job, take and run log, line for line. Anything else needs WEATHER, is a
job without a map, camera or vision, lands provenance.post (and no provenance.rain), and keeps the run-log kind "rain" with what "weather".
Sky, Lights, Air and Rays, and rain with a time of day, are refused in a sentence until their phase. Five frames (preview5) show the change
over the clip in files of their own.
"""
import copy
import datetime as _dt
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid

from . import cut as CUT
from . import lint as LN
from . import look as LOOK
from . import project as PR
from . import rain as RN
from . import runlog as RL
from . import runs as RUNS
from . import vision_worker as VW

CONFIRM = "RAIN"
CONFIRM_LOOK = "WEATHER"   # Weather and light: any body with something other than rain on (decision 3); look.need_word says which
STRIP_W = 480      # how wide the frames for scrubbing are
CAN = ["cutout", "body", "full"]   # what this server can do and an older one cannot: until ComfyUI restarts, the page hides what is missing here
# Weather and light is said on its own (the card's can_look), so rain's list and every answer of the rain card stay as they were.
_READ = threading.Lock()   # one new read of a take for the map at a time: its strip, or one full-size frame
START_FAILED = "The rain could not be started. No take was added. Nothing was retried."
MIN_RAM = 2 * 1024 ** 3
STOP_WAIT_S = 5.0
WATCH_S = 2.0
RENDERING = "ComfyUI is rendering. Rain waits until it has finished, because memory is at the limit. Nothing was started."
CANNOT_TELL = "The Studio cannot tell whether ComfyUI is rendering, so rain was not started. Nothing was started."
H3_WON = "A render started in ComfyUI, so the rain stopped and left the memory to it. No take was added. Nothing was retried."
VISION_HELD = "Rain is reading the shapes and depth on the graphics card. It takes a few minutes. Nothing was started."
CUT_UNCHECKED = "The Studio could not read this take to look for a cut to another shot, so rain was not started. Nothing was started."
CUT_UNCHECKED_PREVIEW = "The Studio could not read this take to look for a cut to another shot, so no frame was drawn."
# Weather and light (plan section 26), Phase 1: a time of day alone. The rain worker draws it with look.py, in this one job slot.
NOTHING = "Nothing to add: turn on Time of day or Rain."   # only what this version can draw (the card says the same: rain.js LOOK_WORDS.nothing)
RAIN_WITH_LOOK = "Rain with a time of day is not in this version yet: choose Time of day or Rain."   # rain on the graded frame is Phase 2 (26.7.7)
FIVE_NO_RAIN = "Five frames are drawn without rain, because each frame of rain needs the frames before it. Turn Rain off, or preview one frame."
LOOK_H3_WON = "A render started in ComfyUI, so Weather and light stopped and left the memory to it. No take was added. Nothing was retried."
LOOK_CANNOT_TELL = "The Studio could not tell whether ComfyUI had started a render, so Weather and light stopped. No take was added. Nothing was retried."
# Seconds per frame and per megapixel of a time of day alone: the grade (look engine bench, 2026-12-03: 0.13 to 0.2 s a frame at 768x1344,
# one frame, median, grain and the change over the clip included) and the decode and the encode around it. Untuned on real takes: the
# Phase 1 bench on copies of Temple pond's takes sets them before a figure is shown as measured.
LOOK_S_PER_MP = 0.2
LOOK_IO_S_PER_MP = 0.05
LOOK_MEASURED = False   # the two figures above are from a made-up clip: until the bench on real takes sets them, the card says so
BUSY_RAIN = "Rain is already being added to a take. One at a time. Nothing was started."
BUSY_LOOK = "Weather and light is already being added to a take. One at a time. Nothing was started."
VISION_PY = r"C:\AI\vision_models\env\Scripts\python.exe"
VISION_HOME = r"C:\AI\vision_models"
VISION_MAX_S = 600.0     # past this the step is stopped, and the rain is drawn without what it had not finished
FINE_MAX_S = 900.0       # the same when it makes the finer outlines too
SAVE_BY = .9             # the step is told to have saved its finer outlines by this much of that time
VISION_WATCH_S = .5      # how often H3 is looked for while the step holds the graphics card
VISION_TTL_S, VISION_RENEW_S = 60.0, 15.0
VISION_MARGIN_GB, VISION_CPU_BUDGET_S = 1.5, 180
SAM_FRAME_RAM = 12.6 * 1024 ** 2   # SAM keeps each frame at 1024 x 1024 in float32 on the processor
SAM_FRAMES = {"masks": 0, "fine": 1}   # the parts that keep the take's frames, and how many more than it has (fine: its prompt's frame twice)
FOLLOW = ("front", "moving", "roof", "water", "ground")
TOO_MANY = "too many shapes to follow"
VISION_OFF = "vision is off for this take"
CUTOUT_OFF = "Cut people out is off for this take"
NO_PEOPLE = "the map has no Moving shape, and no In front shape without Camera"
NONE_WELL = "no outline that could be cut out was followed well"
NOT_INSTALLED = "the vision models are not installed"
UNFINISHED = "the vision step ended without finishing"
NOT_FOLLOWED = {"dry": "Dry is a zone, not a thing", "drips": "a Drips edge is where to look, not a thing"}
DRAWN_BEFORE = "Drawn as before, without the vision models: "
NOTES = ("The map is yours: the Studio cannot tell a roof from one picture, so check every shape on the frame.",
         "The camera is measured on the shapes ticked Camera: tick solid things that do not move, such as beams and posts. With none ticked it uses Roof and Drips edge, and with neither the whole frame, where leaves and people can pull it off.",
         "A Drips edge is where to look for the roof's edge: the drips hang from the edge found in the picture inside it. Leaf drips hang only from leaf tips on Plants that can be followed through the take.",
         "Each clip has its own rain, so rain does not continue across a carried join. The next clip is always made from this take's clean frames.",
         "One more encode: the rain take is a little softer than its source, and the export encodes it again.")


# ---------------------------------------------------------------- the take
def _row(p, shot_id, n):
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
    return t


def _source(p, shot_id, n):
    """The take rain goes on. Asked on a rain take, it is the clean take that one was made from: rain never goes on rain."""
    t = _row(p, shot_id, n)
    src = CUT.rain_source(t)
    if src:
        s = CUT.engine_take(p, shot_id, t)
        if not s:
            on = CUT.post_words(t)
            doing = "add rain again" if on == "rain" else "open Weather and light again"   # rain's words, as before, for a rain take
            raise ValueError(f"Take {t['n']} has {on} on it, and the clean take {src['n']} it was made from {CUT.source_gone(p, shot_id, src, doing, on)}")
        return s, t
    return t, None


def _video(root, name, t, shot_id):
    if not str(t.get("file") or "").lower().endswith(CUT.VIDEO_EXT):
        raise ValueError(f"Take {t['n']} of {shot_id} is not a video file, so rain cannot be added to it.")
    folder = PR.folder(root, name)
    media = os.path.realpath(os.path.join(folder, "media"))
    path = os.path.realpath(os.path.join(folder, str(t["file"]).replace("\\", "/")))
    try:
        inside = os.path.commonpath([path, media]) == media
    except ValueError:
        inside = False
    if not inside or not os.path.isfile(path):
        raise FileNotFoundError(f"Take {t['n']} of {shot_id} has no file in the project's media folder. Nothing was started.")
    return path


def _facts(path, t):
    ff = CUT.find_ffmpeg()
    if not ff:
        raise RuntimeError("ffmpeg was not found on this computer, and rain needs it.")
    f = RN.probe(path, ff)
    if not f["frames"]:
        raise ValueError(f"Take {t['n']} has no frames that can be read.")
    return f, ff


def _work(root, name, *more):
    d = os.path.join(PR.folder(root, name), "cache", "rain", *more)
    os.makedirs(d, exist_ok=True)
    return d


def _camera_key(m):
    return RN.map_sha([[s["id"], s["kind"], s["points"], bool(s.get("anchor"))] for s in RN.rain_view(m)["shapes"]])[:12]


def _camera_cache(root, name, t, m):
    return os.path.join(_work(root, name), f"cam_{str(t['sha256'])[:12]}_{_camera_key(m)}.json")


def _scene_cache(root, name, t, m, mkey=None):
    """What the picture says about this map: measured with the camera, once per map and engine (the engine is checked inside), and once
    per set of followed masks when the vision step's are used (`mkey`)."""
    key = RN.map_sha([[s["id"], s["kind"], s["points"], bool(s.get("anchor")), s.get("material")] for s in RN.rain_view(m)["shapes"]])[:12]
    return os.path.join(_work(root, name), f"cam_{str(t['sha256'])[:12]}_{key}{'_' + mkey if mkey else ''}_picture.json")


# ---------------------------------------------------------------- the vision step's files (Phase C)
def vision_python():
    return os.environ.get("CS_VISION_PYTHON") or VISION_PY


def vision_home():
    return os.environ.get("CS_VISION_HOME") or VISION_HOME


def vision_standin():
    """The dev server's and the tests' stand-in (no model, no torch): only when CS_VISION_STANDIN=1."""
    return os.environ.get("CS_VISION_STANDIN") == "1"


def vision_available():
    """Are the vision models installed? -> (bool, words). Only looks at files: torch is never imported here."""
    py, home = vision_python(), vision_home()
    if not os.path.isfile(py):
        return False, "they are not installed"
    if vision_standin():
        return True, ""
    need = (os.path.join(home, "weights", VW.SAM_FILE), os.path.join(home, "weights", VW.VDA_FILE),
            os.path.join(home, "src", "sam2", "sam2", *VW.SAM_CONFIG.split("/")), os.path.join(home, "src", "Video-Depth-Anything", "video_depth_anything", "video_depth.py"))
    return (True, "") if all(os.path.isfile(p) for p in need) else (False, "they are not installed")


def _follow_rank(s):
    if s["kind"] == "front":
        return 4 if s.get("anchor") else 0
    return {"moving": 1, "water": 2, "roof": 3, "ground": 5}[s["kind"]]


def followed_shapes(m):
    """Which shapes the vision step follows, people first -> (followed, carried). Dry is a zone of space and a Drips edge a search band,
    so neither is a thing SAM can find: they stay carried polygons. A Ground is prompted by its polygon (its extent is what the owner
    means); the rest are snapped to their real outline."""
    shapes = (RN.rain_view(m) if m else {}).get("shapes") or []   # the look's Sky and Light shapes are never followed, nor listed as carried
    cand = sorted([(i, s) for i, s in enumerate(shapes) if s["kind"] in FOLLOW], key=lambda x: (_follow_rank(x[1]), x[0]))
    keep = {s["id"] for _, s in cand[:VW.MAX_SHAPES]}
    followed, carried = [], []
    for s in shapes:
        if s["id"] in keep:
            followed.append({"id": s["id"], "kind": s["kind"], "label": s.get("label") or s["id"], "points": s["points"], "at_f": int(s.get("at_f", 0)) if s["kind"] == "moving" else 0,
                             "anchor": bool(s.get("anchor")), "prompt": "mask" if s["kind"] == "ground" else "refine"})
        else:
            carried.append({"id": s["id"], "why": NOT_FOLLOWED.get(s["kind"], TOO_MANY)})
    return followed, carried


def mask_key(m):
    """The followed shapes' key: their points, kind, frame and prompt. Not the label, the Camera tick or the material."""
    followed, _ = followed_shapes(m)
    return RN.map_sha([[s["id"], s["kind"], s["points"], s["at_f"], s["prompt"]] for s in followed])[:12] if followed else None


def fine_key(m):
    """The fine outlines' key: the followed shapes with their Camera tick (it says who can be cut out), and the fine file's version. Not
    the label, the material or what a Water is."""
    followed, _ = followed_shapes(m)
    return RN.map_sha([VW.PARTS["fine"]["v"], [[s["id"], s["kind"], s["points"], s["at_f"], s["prompt"], s["anchor"]] for s in followed]])[:12] if followed else None


def vision_files(root, name, t, m):
    """Where the vision step's results for this take (and map) live, beside the camera's. The depth does not depend on the map."""
    d, src, mkey, fkey = _work(root, name), str(t["sha256"])[:12], mask_key(m), fine_key(m)

    def at(part, key=""):
        return os.path.join(d, f"vis_{src}_{key}{part}_v{VW.PARTS[part]['v']}.npz")
    return {"masks": at("masks", mkey + "_") if mkey else None, "depth": at("depth"), "fine": at("fine", fkey + "_") if fkey else None, "mkey": mkey, "fkey": fkey}


def _side(npz):
    return npz[:-4] + ".json"


_HASHED = {}   # (path, size, modified): the file's SHA-256, so a card opened again does not read its files again. A press forgets them


def _hash_of(path):
    st = os.stat(path)
    key = (path, st.st_size, st.st_mtime_ns)
    sha = _HASHED.get(key)
    if sha is None:
        if len(_HASHED) > 64:
            _HASHED.clear()
        sha = _HASHED[key] = PR.sha256_file(path)
    return sha   # and not from _HASHED: another request may have emptied it since


def _vision_side(npz, what, source_sha, mkey=None, fkey=None, masks_sha=None):
    """The sidecar of a vision file made for this take (and map, and masks) by the model the Studio pins, or None. The file's own hash is
    checked too, so a damaged one is made again on the owner's next press. Both workers refuse such a file: were damaged masks called
    ready, every press would take the graphics card for finer outlines that cannot be made. A fine file may still be unfinished: see
    _vision_ready."""
    if not npz or not os.path.isfile(npz) or not os.path.isfile(_side(npz)):
        return None
    part = VW.PARTS[what]
    try:
        with open(_side(npz), encoding="utf-8") as f:
            j = json.load(f)
        check = j.get("check") or {}
        ok = (j.get("v") == part["v"] and j.get("what") == what and j.get("source_sha") == source_sha and j.get("file_sha256")
              and (j.get("model") or {}).get("sha256") in ((part["sha"], VW.STANDIN_SHA) if vision_standin() else (part["sha"],)))
        if what == "masks":   # masks made before the step looked for a cut are made again
            ok = ok and j.get("map_key") == mkey and "cut_at" in check
        if what == "fine":
            ok = (ok and fkey and masks_sha and j.get("fkey") == fkey and j.get("masks_sha256") == masks_sha
                  and isinstance(check.get("shapes"), dict) and all(isinstance(r, dict) for r in check["shapes"].values()))
        ok = ok and j["file_sha256"] == _hash_of(npz)   # last: it reads the whole file
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return j if ok else None


def _vision_ready(npz, what, source_sha, mkey=None, fkey=None, masks_sha=None):
    """A finished vision file for this take (and map, and masks), by its sidecar -> the sidecar, or None. A fine file that refuses every
    shape is finished; one that ran out of time, memory or the graphics card is not."""
    j = _vision_side(npz, what, source_sha, mkey, fkey, masks_sha)
    return j if j and (what != "fine" or j.get("complete") is True) else None


def _masks_sha(plan):
    return (plan["ready"].get("masks") or {}).get("file_sha256")


def _vision_plan(root, name, t, m, on, cutout=True):
    """What the vision step has ready for this take and map, and what it would have to make. `cutout`: the Cut people out switch. It is
    the owner's and is kept as it is: with the vision step off or its models missing, plan["why"]["fine"] says why nobody can be cut out.
    plan["people"]: the map's shapes that could be cut out, with why one cannot be when that is already known."""
    followed, carried = followed_shapes(m)
    files, left = vision_files(root, name, t, m), {c["id"]: c["why"] for c in carried}
    plan = {"on": bool(on), "cutout": bool(cutout), "followed": followed, "carried": carried, "files": files, "ready": {}, "left_out": {},
            "make": {p: False for p in VW.PARTS}, "why": {}, "notes": {},
            "people": [{"id": s["id"], "label": s.get("label") or s["id"], "why": ""} for s in (m or {}).get("shapes") or [] if VW.is_person(s)]}
    ok, words = vision_available()   # asked first: without its models the page turns the step off, and that is not the reason
    if not ok:
        plan["why"] = dict({p: words for p in VW.PARTS}, fine=NOT_INSTALLED)
        return plan
    if not on:
        plan["why"] = {p: VISION_OFF for p in VW.PARTS}
        return plan
    for s in plan["people"]:   # only now: where nothing is followed, too many shapes is not why
        s["why"] = left.get(s["id"], "")
    none = {"masks": lambda: "" if followed else "there is no shape to follow", "fine": lambda: _no_fine(plan, cutout)}
    for part in VW.PARTS:   # fine comes after the masks it is made from
        said = none[part]() if part in none else ""
        side = None if said else _vision_ready(files[part], part, t["sha256"], files["mkey"], files["fkey"], _masks_sha(plan))
        if said:
            plan["why"][part] = said
        elif side:
            plan["ready"][part] = side
        else:
            plan["make"][part] = True
    return plan


def _no_fine(plan, cutout):
    """Why no finer outline is made for this take and map, or "". Masks that are ready say whose outline was not followed well, and with
    nobody left there is nothing to take the graphics card for."""
    if not cutout:
        return CUTOUT_OFF
    rows = ((plan["ready"].get("masks") or {}).get("check") or {}).get("shapes") or {}
    for s in plan["people"]:
        if (rows.get(s["id"]) or {}).get("use") is False:
            s["why"] = VW.NOT_STEADY
    return NO_PEOPLE if not plan["people"] else NONE_WELL if all(s["why"] for s in plan["people"]) else ""


def vision_words(used, why, device=None, followed=None, of=None):
    """One plain sentence on what the vision step gave this take. `followed` of `of`: how many shapes replaced their polygons, of the
    shapes the step was asked to follow (said only when some were not)."""
    m, d = bool(used.get("masks")), bool(used.get("depth"))
    dev = {k: v for k, v in (device or {}).items() if (used.get(k))}
    on = {"cuda": " on the graphics card", "cpu": " on the processor"}.get(dev.get("masks") or dev.get("depth"), "") if len(set(dev.values())) == 1 else ""
    lead = f"{followed} of {of} shapes were followed" if followed is not None and of and followed < of else "The shapes were followed"
    if m and d:
        return f"{lead} and the depth was read{on}."
    if m:
        return f"{lead}{on}; the depth was not read: {why.get('depth') or 'it was not asked for'}."
    none = "there is no shape to follow"
    if d:
        return f"The depth was read{on}; " + ("there is no shape to follow." if why.get("masks") == none else f"the shapes follow the camera as before: {why.get('masks') or 'they could not be followed'}.")
    said = [why[p] for p in ("masks", "depth") if why.get(p) and why[p] != none]
    return DRAWN_BEFORE + (said[0] if said else "the vision step did not finish") + "."


def _vision_summary(plan):
    """What the vision step gave, from its sidecars: the files, the models, the shapes, the checks, the time it took."""
    s = {"requested": plan["on"], "why": dict(plan["why"]), "device": {}, "models": {}, "files": {}, "seconds": {}, "peak_vram_gb": {},
         "shapes": {"followed": [x["id"] for x in plan["followed"]], "carried": list(plan["carried"])}, "flicker": {}, "depth_jitter_p95": None}
    labels = {x["id"]: x["label"] for x in plan["followed"]}
    for part, side in plan["ready"].items():
        s["device"][part] = side.get("device")
        s["models"][VW.PARTS[part]["model"]] = side.get("model")
        s["files"][part] = {"name": os.path.basename(plan["files"][part]), "sha256": side.get("file_sha256")}
        s["seconds"][part] = side.get("seconds")
        s["peak_vram_gb"][part] = side.get("peak_vram_gb")
        if part == "masks":
            s["flicker"] = {k: dict({x: v.get(x) for x in ("min_iou", "low", "lost", "hidden", "use", "why", "prompt")}, label=labels.get(k, k))
                            for k, v in ((side.get("check") or {}).get("shapes") or {}).items()}
            for k, v in s["flicker"].items():
                if not v.get("use"):
                    s["shapes"]["carried"].append({"id": k, "why": v.get("why") or "its outline was not steady"})
        elif part == "depth":
            s["depth_jitter_p95"] = (side.get("check") or {}).get("jitter_p95")
    return s


def _cutout(plan):
    """What the plan gives each shape of the map that could be cut out, or why it cannot be. What was really cut out, only the rain worker
    can say. With the whole result left out (_leave_out_fine), a shape it had refused keeps its own reason."""
    side = plan["ready"].get("fine")
    why = "" if side else plan["why"].get("fine") or UNFINISHED
    rows = ((side or plan["left_out"].get("fine") or {}).get("check") or {}).get("shapes") or {}
    shapes = {}
    for s in plan["people"]:
        r = rows.get(s["id"]) or {}
        cut = bool(side and r.get("cut"))
        refused = "" if r.get("cut") else r.get("why")
        shapes[s["id"]] = {"label": s["label"], "cut": cut, "why": "" if cut else refused or (s["why"] if plan["cutout"] else "") or why or UNFINISHED, "look": r.get("look")}
    return {"requested": plan["cutout"], "why": why, "shapes": shapes}


def _low_ram(free):
    return "the Studio could not read how much memory was free" if free is None else f"only {free / 1024 ** 3:.1f} GB of memory was free"


def _leave_out_fine(plan, free):
    """The drawing holds the finer outlines in memory. Without room for them, or when that cannot be read, they alone are left out."""
    need = int((plan["ready"].get("fine") or {}).get("bytes") or 0)
    if need and (free is None or free < MIN_RAM + need):
        plan["left_out"]["fine"], plan["why"]["fine"] = plan["ready"].pop("fine"), _low_ram(free)


def _vision_job(plan):
    """job["vision"] for the rain worker: the ready files, who can be cut out, and the summary the take's provenance is made from."""
    ready, files = plan["ready"], plan["files"]
    return dict({p: files[p] if p in ready else None for p in VW.PARTS}, mkey=files["mkey"] if "masks" in ready else None, fkey=files["fkey"] if "fine" in ready else None,
                files={p: {"name": os.path.basename(files[p]), "sha256": side.get("file_sha256")} for p, side in ready.items()},
                cutout=_cutout(plan), summary=_vision_summary(plan))


def vision_prov(job, said, drew=None):
    """provenance.rain.vision: what was asked for, what was used (as the rain worker read it), why not, the models, the checks. `drew`, the
    worker's last line, says what was really cut out and what each Water was drawn as; takes from before Phase D have neither."""
    s = (job.get("vision") or {}).get("summary") or {"requested": False, "why": {}}
    said = said or {}
    used = {k: bool((said.get("used") or {}).get(k)) for k in ("masks", "depth")}
    why = dict(s.get("why") or {})
    for p in ("masks", "depth"):
        if not used[p] and p in (s.get("files") or {}) and said.get("words"):
            why[p] = said["words"]
    if not used["masks"] and "masks" in (s.get("files") or {}) and not why.get("masks") and "followed" in said:
        why["masks"] = "no shape's outline was steady enough to follow"   # the file was read, and every shape failed its check
    asked = len((s.get("shapes") or {}).get("followed") or [])
    got = len(said["followed"]) if isinstance(said.get("followed"), list) else None
    checks = said.get("checks") or {}
    mine = {VW.PARTS[p]["model"] for p in used if used[p]}
    out = {"v": RN.VISION_V, "requested": bool(s.get("requested")), "used": used, "words": vision_words(used, why, s.get("device"), got, asked),
            "device": {p: (s.get("device") or {}).get(p) for p in used if used[p]}, "models": {k: v for k, v in (s.get("models") or {}).items() if k in mine},
            "files": {p: v for p, v in (s.get("files") or {}).items() if used.get(p)}, "shapes": s.get("shapes") or {"followed": [], "carried": []},
            "checks": {"flicker": s.get("flicker") or {}, "frames": max(0, int(job.get("frames") or 1) - 1), "people_max": checks.get("people_max", 0), "people_frames": checks.get("people_frames", 0),
                       "people_checked": checks.get("people_checked"), "people_unvouched": checks.get("people_unvouched", 0), "people_unvouched_from": checks.get("people_unvouched_from"),
                       "depth_jitter_p95": s.get("depth_jitter_p95"), "calibration": checks.get("calibration"), "preview": checks.get("preview"),
                       "roof_carried": list(checks.get("roof_carried") or [])},
            "seconds": {p: v for p, v in (s.get("seconds") or {}).items() if p in used}, "peak_vram_gb": {p: v for p, v in (s.get("peak_vram_gb") or {}).items() if p in used}}
    out.update({k: drew[k] for k in ("cutout", "bodies") if isinstance((drew or {}).get(k), dict)})
    return out


def vision_status(root, name, t, m, on=True, cutout=True, other_shot=""):
    """For the card: are the models there, is vision on, and what is ready or still to make: this map's shapes, this take's depth, and the
    finer outlines for cutting people out (with a reason when there will be none). `other_shot`: RN.cut_reason of a take that changes to
    another shot. The step is never run for such a take, whatever is switched on, so nothing is promised."""
    ok, words = vision_available()
    plan = _vision_plan(root, name, t, m, on, cutout) if m else None
    has = bool(plan and plan["followed"])
    masks = "none" if not has else "ready" if "masks" in plan["ready"] else "to_make"
    depth = "ready" if plan and "depth" in plan["ready"] else "to_make"
    why = ""
    if not ok:
        fine, why = "unavailable", NOT_INSTALLED
    elif other_shot:
        fine, why = "none", other_shot
    elif not (on and cutout):
        fine, why = "off", CUTOUT_OFF if on else VISION_OFF
    elif not plan or "fine" in plan["why"]:
        fine, why = "none", plan["why"]["fine"] if plan else NO_PEOPLE
    else:
        fine = "ready" if "fine" in plan["ready"] else "to_make"
        rows = _cutout(plan)["shapes"].values()
        if fine == "ready" and not any(r["cut"] for r in rows):   # a finished answer too: it is not asked again
            why = "nothing can be cut out (" + "; ".join(f"{r['label']}: {r['why']}" for r in rows) + ")"
    first = depth == "ready" and masks in ("ready", "none")
    on_card = "on the graphics card when it is free (a few minutes)"
    if not ok:
        said = "The vision models are not installed, so the shapes follow the camera as before."
    elif not on:
        said = "Vision is off: the shapes follow the camera as before."
    elif other_shot:
        said = "The vision step is not used on a take that changes to another shot: the shapes follow the camera as before."   # rain_logic.js says the same
    elif first and fine == "to_make":
        said = f"Shapes and depth are ready. The finer outlines for cutting people out are made first, {on_card}."
    elif first:
        said = f"Shapes{', depth and finer outlines' if fine == 'ready' and not why else ' and depth'} are ready for this map: the preview and the run use them."
    else:
        said = f"The shapes are followed and the depth is read first{', then finer outlines are made for cutting people out' if fine == 'to_make' else ''}, {on_card}."
    return {"installed": ok, "on": bool(on), "masks": masks, "depth": depth, "fine": fine, "fine_why": why, "words": said}


def _sweep_vision(root, name):
    """The vision step's temporary frames, and any part file a killed step, preview or read of a frame left. Nothing finished goes."""
    d = os.path.join(PR.folder(root, name), "cache", "rain")
    shutil.rmtree(os.path.join(d, "vision_tmp"), ignore_errors=True)
    for where, left in ((d, lambda x: x.startswith("vis_") and ".tmp." in x), (os.path.join(d, "previews"), lambda x: ".tmp" in x),
                        (os.path.join(d, "frames"), lambda x: ".tmp" in x)):
        try:
            names = os.listdir(where)
        except OSError:
            continue
        for x in filter(left, names):
            _rm(os.path.join(where, x))
            shutil.rmtree(os.path.join(where, x), ignore_errors=True)   # a strip that was being made is a folder


# ---------------------------------------------------------------- a take that changes to another shot (Phase C.3)
def _cuts_file(root, name, t):
    return os.path.join(_work(root, name, "frames"), f"cuts_{str(t['sha256'])[:12]}_v{RN.CUTS_V}.json")


def _vision_cut(root, name, t):
    """The earliest cut any map's vision step saw in this take (its masks sidecar's check.cut_at), or None."""
    d, src, best, v = _work(root, name), str(t["sha256"])[:12], None, VW.PARTS["masks"]["v"]
    try:
        names = [x for x in os.listdir(d) if x.startswith(f"vis_{src}_") and x.endswith(f"_masks_v{v}.json")]
    except OSError:
        return None
    for x in names:
        try:
            with open(os.path.join(d, x), encoding="utf-8") as fh:
                j = json.load(fh)
        except (OSError, ValueError):
            continue
        c = (j.get("check") or {}).get("cut_at") if j.get("v") == v and j.get("what") == "masks" and j.get("source_sha") == t["sha256"] else None
        if isinstance(c, int) and not isinstance(c, bool) and c >= 0:
            best = c if best is None else min(best, c)
    return best


def cuts_for(root, name, t, path, ff, f, busy=None):
    """Does this take change to another shot, and where? The processor's finder, read from its file in the cache (one per take) or
    measured now unless `busy()` says ComfyUI is rendering, joined with the vision step's own cut; the earliest wins.
    -> {"checked", "frame", "end", "kind", "by", "words"}: frame None and checked False when nothing could look."""
    cpu, checked, cache = None, False, _cuts_file(root, name, t)
    try:
        with open(cache, encoding="utf-8") as fh:
            got = json.load(fh)
        if got.get("v") == RN.CUTS_V and got.get("source_sha") == t["sha256"] and got.get("frames") == f["frames"]:
            cpu, checked = got.get("first"), True
    except (OSError, ValueError, AttributeError):
        pass
    if not checked and not (busy and busy()):
        try:
            w, h = RN.cut_size(f["width"], f["height"])
            a = list(RN.frames(path, w, h, ff, resize=True))
            if len(a) == f["frames"]:
                found = RN.find_cuts(a)
                cpu, checked = RN.first_cut(found), True
                tmp = f"{cache}.{uuid.uuid4().hex[:8]}.tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump({"v": RN.CUTS_V, "source_sha": t["sha256"], "frames": f["frames"], "found": found, "first": cpu}, fh)
                os.replace(tmp, cache)
        except Exception:
            pass
    c = dict(cpu, by="cpu") if cpu else None
    vis = _vision_cut(root, name, t)
    if vis is not None and (c is None or vis < c["frame"]):
        c = {"kind": "cut", "frame": vis, "by": "vision"}
    if c is None:
        return {"checked": checked, "frame": None, "end": None, "kind": None, "by": None, "words": ""}
    return {"checked": True, "frame": int(c["frame"]), "end": c.get("end"), "kind": c["kind"], "by": c["by"], "words": RN.cut_words(c)}


def saved_map(sh, n):
    return (sh.get("rain_maps") or {}).get(str(n))


def _empty(w, h):
    return {"v": 1, "width": w, "height": h, "shapes": []}


# ---------------------------------------------------------------- the gate
def ram_free():
    """Free memory in bytes, or None when it cannot be read."""
    try:
        import psutil
        return int(psutil.virtual_memory().available)
    except Exception:
        pass
    if os.name == "nt":
        try:
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ax", ctypes.c_ulonglong)]
            s = Status()
            s.len = ctypes.sizeof(Status)
            return int(s.avail) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else None
        except Exception:
            return None
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def host_busy(runner, own=None):
    """Is ComfyUI or the GPU lane in use? -> a sentence, or "". Whatever cannot be read counts as busy. `own`: the lane token this rain
    job holds for its vision step, which is not someone else's work."""
    ask = getattr(runner, "rain_gate", None)
    if not ask:
        return CANNOT_TELL
    try:
        g = ask()
        if not isinstance(g, dict) or "rendering" not in g or "lane" not in g:
            return CANNOT_TELL
        if g["rendering"] or g.get("h3_waiting"):
            return RENDERING
        if g["lane"]:
            if own and g.get("token") == own:
                return ""
            return VISION_HELD if g["lane"] == "vision" else RENDERING
        return ""
    except Exception:
        return CANNOT_TELL


def _rendering(runner):
    """For the lane: is ComfyUI working? An error counts as yes."""
    try:
        return bool(runner.rain_gate()["rendering"])
    except Exception:
        return True


def ram_needed(n, part):
    return int((n + SAM_FRAMES[part]) * SAM_FRAME_RAM + MIN_RAM) if part in SAM_FRAMES else MIN_RAM


def film_busy(root, name):
    """A still or a clip of this film is out."""
    try:
        m = RUNS.making(root, name)
    except Exception:
        return CANNOT_TELL
    if m["still"] or m["clip"] or m["layout"] or m["library"] or m.get("views"):
        return "This film has a picture or a clip being made. Rain waits until it has arrived, because memory is at the limit. Nothing was started."
    return ""


def gate(root, name, runner, jobs, other=None, ram=None):
    """Why rain cannot start now, in a sentence, or "". `other(name)`: Make all, Direct, a plan, an export or a copy."""
    if jobs.active():
        return BUSY_LOOK if getattr(jobs, "looking", lambda: False)() else BUSY_RAIN
    said = host_busy(runner) or film_busy(root, name)
    if said:
        return said
    if other:
        try:
            busy = other(name)
        except Exception:
            return CANNOT_TELL
        if busy:
            return f"{busy}. Wait until that has ended, then add rain. Nothing was started."
    free = (ram or ram_free)()
    if free is None:
        return "The Studio cannot read how much memory is free, so rain was not started. Nothing was started."
    if free < MIN_RAM:
        return f"Only {free / 1024 ** 3:.1f} GB of memory is free, and rain needs 2 GB. Close what you can, then press again. Nothing was started."
    return ""


# ---------------------------------------------------------------- the card, the map and the frame
def reap(root, name, jobs):
    """A rain run the log says is out, that no process here is running (a restart), is said as failed, and its folder goes."""
    for r in RL.read(root, name):
        if r.get("kind") == "rain" and r.get("status") in ("queued", "running") and not jobs.owns(r["id"], name):
            what = "the take" if r.get("what") == "weather" else "the rain"   # every Weather and light job keeps the kind "rain", so it is found here too
            RL.event(root, name, r["id"], "failed", error=f"ComfyUI restarted while {what} was being drawn. No take was added. Nothing was retried.")
            _rm_run_dir(root, name, r.get("work"))


def _rm_run_dir(root, name, work):
    """A run's own working folder: one plain name directly inside cache/rain, and nothing else."""
    if not isinstance(work, str) or not work.isalnum():
        return
    base = os.path.realpath(os.path.join(PR.folder(root, name), "cache", "rain"))
    d = os.path.realpath(os.path.join(base, work))
    if os.path.dirname(d) == base and os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)


def sweep(root, jobs):
    """Once, when the server starts: a run that a crash or a restart left out would otherwise block its film."""
    try:
        names = [x["name"] for x in PR.list_projects(root)]
    except Exception:
        return
    for name in names:
        try:
            reap(root, name, jobs)
            if not jobs.active():
                _sweep_vision(root, name)
        except Exception:
            continue


def card(root, name, shot_id, n, runner, jobs, other=None):
    """Everything the Add rain card shows. Only reads."""
    p = PR.load(root, name)
    t, was_rain = _source(p, shot_id, n)
    path = _video(root, name, t, shot_id)
    f, _ = _facts(path, t)
    sh = p["shots"][shot_id]
    kept = saved_map(sh, t["n"])
    made = [x for x in sh["takes"] if CUT.rain_source(x) and (CUT.rain_source(x)["n"], CUT.rain_source(x).get("sha256")) == (t["n"], t["sha256"])]
    # rain's fields come from rain takes only, so a weather take never takes the place of the rain take a rain card starts from
    has_rain = lambda x: isinstance((x or {}).get("provenance", {}).get("rain"), dict)
    has_post = lambda x: isinstance((x or {}).get("provenance", {}).get("post"), dict)
    new = max((x for x in made if has_rain(x)), key=lambda x: x["n"], default=None)
    start = was_rain if has_rain(was_rain) else new   # the rain take whose settings the card starts from
    look_from = was_rain or max((x for x in made if has_post(x)), key=lambda x: x["n"], default=None)   # the weather take whose look it starts from
    last = start["provenance"]["rain"] if start else None
    seed = (last or {}).get("seed")
    if was_rain and not has_rain(was_rain) and has_post(was_rain):
        seed = was_rain["provenance"]["post"].get("seed")   # opened on a weather take without rain: its own seed (its grain)
    cover = str(os.path.getsize(path)) if os.path.isfile(path) else ""
    v_on = ((last or {}).get("vision") or {}).get("requested", True) is not False
    kept_settings = (last or {}).get("settings") or {}
    settings = dict(RN.clean_settings(None), **kept_settings)
    cut = cuts_for(root, name, t, path, CUT.find_ffmpeg(), f, busy=lambda: host_busy(runner))   # measured only while ComfyUI is not rendering
    other_shot = RN.cut_reason(cut) if cut["frame"] is not None else ""
    vis = vision_status(root, name, t, kept, v_on, settings["cutout"], other_shot)
    m = kept or _empty(f["width"], f["height"])
    out = {"shot": shot_id, "take": t["n"], "from_rain": was_rain["n"] if was_rain else None, "width": f["width"], "height": f["height"], "frames": f["frames"], "seconds": round(f["frames"] / CUT.FPS, 2),
            "map": m, "map_saved": bool(kept), "settings": settings, "cutout_new": {"take": start["n"]} if start and "cutout" not in kept_settings else None,
            "seed": seed if seed is not None else secrets.randbelow(2 ** 31), "kinds": [{"id": k, "word": RN.KIND_WORDS[k]} for k in RN.KINDS], "materials": list(RN.MATERIALS), "engine": RN.RAIN_ENGINE,
            "blocked": gate(root, name, runner, jobs, other), "job": jobs.status(name), "confirm": CONFIRM,
            "minutes": minutes(f, vis["installed"] and v_on and not other_shot and "to_make" in (vis["masks"], vis["depth"]), vis["fine"] == "to_make"), "notes": list(NOTES),
            "carried": bool(t.get("carry")), "cover": cover, "vision": vis, "vision_on": v_on, "bodies": RN.water_bodies(m), "strip_w": min(STRIP_W, f["width"]), "can": list(CAN),
            "result": {"take": new["n"], "vision": new["provenance"]["rain"].get("vision")} if new else None,   # what the newest rain take of this one really used
            "cut": cut}
    out.update(look_card(root, name, p, shot_id, t, look_from, f))
    return out


# ---------------------------------------------------------------- Weather and light on the card (plan 26.9, 26.11, 26.12)
def look_card(root, name, p, shot_id, t, start, f):
    """What the card needs for Weather and light. Only reads: the look's registry (every effect and preset with its phase, and whether
    this version ships it), the look of the take the card starts from, "Same look as" from the scene's other shots, the scene's light
    words (never written: the card says when they differ), the take's look study when one was measured, and the time it takes."""
    sh = p["shots"][shot_id]
    try:
        sc = PR.get_scene(p, sh["scene"])
    except Exception:
        sc = {"id": sh.get("scene"), "light": ""}
    reg = LOOK.registry_card()
    return {"can_look": True, "effects": reg, "presets": reg["presets"], "look_engine": LOOK.LOOK_ENGINE, "confirm_look": CONFIRM_LOOK,
            "look_kinds": [{"id": k, "word": RN.LOOK_KIND_WORDS[k]} for k in RN.LOOK_KINDS], "look_last": look_last(start), "scene_look": scene_look(p, shot_id),
            "scene_light": {"scene": sc.get("id"), "light": str(sc.get("light") or "")}, "time_lights": dict(LN.TIME_LIGHT), "look_study": look_study_seen(root, name, t),
            "minutes_look": minutes_look(f), "five": five_frames(f["frames"])}


def look_last(start):
    """The look of the take the card starts from (the weather take it was opened on, or this take's newest), or None."""
    post = ((start or {}).get("provenance") or {}).get("post")
    if not isinstance(post, dict):
        return None
    return {"take": start["n"], "effects": post.get("effects"), "time": post.get("time"), "order": post.get("order"), "engine": post.get("engine"),
            "words": LOOK.post_word(start["provenance"])}


def scene_look(p, shot_id):
    """"Same look as S01, take 7": the newest weather take of another shot in this shot's scene, worked out from the takes (no new
    state). Only the settings that name no shape are given (look.copyable), with the words of those left out. None when there is none."""
    try:
        sc = PR.get_scene(p, p["shots"][shot_id]["scene"])
    except Exception:
        return None
    best = None
    for sid in sc.get("shots") or []:
        if sid == shot_id or sid not in p["shots"]:
            continue
        for x in p["shots"][sid].get("takes") or []:
            post = (x.get("provenance") or {}).get("post")
            if not isinstance(post, dict):
                continue
            try:
                c = LOOK.copyable(post.get("effects"))
            except ValueError:   # a look of a later version than this one
                continue
            key = (str(x.get("made") or ""), x["n"])
            if c["effects"] and (best is None or key > best[0]):
                best = (key, sid, x, c)
    if best is None:
        return None
    _, sid, x, c = best
    return {"shot": sid, "take": x["n"], "words": LOOK.post_word(x["provenance"]), "effects": c["effects"], "left_out": c["left_out"]}


def look_study_seen(root, name, t):
    """The newest look study measured on this take (by a run or five frames), for the card's word on hard sun shadows, or None."""
    d = os.path.join(PR.folder(root, name), "cache", "rain")
    head, tail = f"look_{str(t['sha256'])[:12]}_", f"_v{LOOK.LOOK_V}.json"
    try:
        names = [os.path.join(d, x) for x in os.listdir(d) if x.startswith(head) and x.endswith(tail)]
        if not names:
            return None
        with open(max(names, key=os.path.getmtime), encoding="utf-8") as fh:
            st = json.load(fh)["study"]
        return {"hard": bool(st["hard"]), "hardness": st.get("hardness"), "words": LOOK.HARD_WORDS if st["hard"] and LOOK.HARD_MEASURED else ""}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def five_frames(n):
    """The five frames that show the change over the clip (rain_worker.five_frames, the same numbers)."""
    n = int(n)
    return sorted({int(round(k * (n - 1) / 4)) for k in range(5)}) if n > 0 else []


def minutes_look(f, effects=None):
    """Plain words for how long a time of day alone takes: the grade, the decode and the encode, by megapixels and frames."""
    import math
    s = f["frames"] * f["width"] * f["height"] / 1e6 * (LOOK_S_PER_MP + LOOK_IO_S_PER_MP)
    m = max(1, math.ceil(s / 60))
    return f"about {m} minute{'' if m == 1 else 's'}" + ("" if LOOK_MEASURED else ", not yet measured on a real take")


def busy_words(st):
    """What the Bin and the other guarded routes say while the one job slot is busy: rain's words for rain, the light's for a look."""
    if not st or st.get("status") != "running":
        return ""
    return "Weather and light is being added to a take of this film" if st.get("look") else "Rain is being added to a take of this film"


def gate_view(root, name, shot_id, n, runner, jobs, other=None):
    """The card's look at the gate: why rain cannot start now, and the take's cut, measured only while ComfyUI is not rendering, so a
    card opened during a render learns it once the render has ended. Only reads; with no take to look at, the cut is None."""
    out = {"blocked": gate(root, name, runner, jobs, other), "cut": None}
    try:
        t, _ = _source(PR.load(root, name), shot_id, n)
        path = _video(root, name, t, shot_id)
        f, _ = _facts(path, t)
    except Exception:
        return out
    out["cut"] = cuts_for(root, name, t, path, CUT.find_ffmpeg(), f, busy=lambda: host_busy(runner))
    return out


def minutes(f, vision=False, fine=False):
    """Plain words for how long a run takes, by the benches on this computer (Cedar Halt S02, 175 frames)."""
    mp = f["width"] * f["height"] / 1e6
    lo, hi = (3, 5) if mp < .7 else (4, 6)
    first = ["follow the shapes", "read the depth"] * bool(vision) + ["make the finer outlines"] * bool(fine)
    more = f", plus a few minutes the first time, to {', '.join(first[:-1])}{' and ' if first[:-1] else ''}{first[-1]}" if first else ""
    return f"about {lo} to {hi} minutes the first time (the camera is measured once for each map), then 1 to 2{more}"


def set_map(root, name, shot_id, n, rain_map):
    """Keep the owner's map for this source take. Not part of what the clip was made from: no redo comes of it."""
    def go(p):
        t, _ = _source(p, shot_id, n)
        w = int(CUT._facts(t)["width"] or (rain_map or {}).get("width") or 0)
        h = int(CUT._facts(t)["height"] or (rain_map or {}).get("height") or 0)
        if not w or not h:
            raise ValueError("The size of this take is not known.")
        m = RN.clean_map(rain_map, w, h)
        p["shots"][shot_id].setdefault("rain_maps", {})[str(t["n"])] = m
        return m
    return RUNS.change(root, name, go)


def _strip_dir(root, name, t):
    return os.path.join(_work(root, name, "frames"), f"{str(t['sha256'])[:12]}_strip")


def _make_strip(path, d, ff, width, wait):
    """Every frame once, small, in one decode: scrubbing then only reads files. One at a time on this server, and `wait()` refuses it when
    a render has started in the meantime."""
    with _READ:
        if os.path.isdir(d):
            return
        wait()
        tmp = f"{d}.{uuid.uuid4().hex[:8]}.tmp"
        os.makedirs(tmp)
        try:
            r = CUT._run([ff, "-v", "error", "-y", "-i", path, "-vf", f"scale={min(STRIP_W, width)}:-2", "-fps_mode", "passthrough", "-q:v", "4", "-start_number", "0", os.path.join(tmp, "%05d.jpg")], timeout=300)
            if r.returncode != 0:
                raise RuntimeError("ffmpeg could not read the frames of this take.")
            os.replace(tmp, d)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _read_frame(path, dst, ff, pick):
    """One frame of the take in its own size, under a temporary name and then put in place."""
    tmp = f"{dst}.{uuid.uuid4().hex}.tmp.jpg"
    try:
        r = CUT._run([ff, "-v", "error", "-y", "-i", path, *pick, "-frames:v", "1", "-q:v", "3", "-update", "1", tmp], timeout=120)
        if r.returncode != 0 or not os.path.isfile(tmp):
            raise RuntimeError("ffmpeg could not read that frame.")
        os.replace(tmp, dst)
    finally:
        _rm(tmp)


def frame_file(root, name, shot_id, n, at=0, busy=None, full=""):
    """One frame of the source take as a JPEG in the cache: what the map is drawn on. Writes nothing to the project.
    Frame 0 is full size. Any other comes from a small strip made in one decode, or with full="1" in the take's own size, for drawing on
    it zoomed in. Both are picked by the decoded frame's number, so they are the same frame; a new read waits while ComfyUI renders."""
    if full not in ("", "1"):
        raise ValueError("The full-size picture of a frame is asked for with 1, or not at all.")
    p = PR.load(root, name)
    t, _ = _source(p, shot_id, n)
    path = _video(root, name, t, shot_id)
    f, ff = _facts(path, t)
    try:
        k = int(at)
    except (TypeError, ValueError):
        raise ValueError("The frame has to be a whole number.") from None
    if not 0 <= k < f["frames"]:
        raise ValueError(f"This take has frames 0 to {f['frames'] - 1}.")

    def wait(what):
        said = busy() if busy else ""
        if said:
            raise ValueError(f"{said.split('. ')[0]}. {what}")
    if k and full:
        dst = os.path.join(_work(root, name, "frames"), f"{str(t['sha256'])[:12]}_{k}_full_v1.jpg")
        waits = "The full-size picture of this frame can be shown when it has finished."
        if not os.path.isfile(dst):
            wait(waits)
            with _READ:   # while this one waited its turn, the frame may have been read, or a render may have started
                if not os.path.isfile(dst):
                    wait(waits)
                    _read_frame(path, dst, ff, ["-vf", f"select=eq(n\\,{k})", "-fps_mode", "passthrough"])
        return dst
    if k:
        d = _strip_dir(root, name, t)
        if not os.path.isdir(d):
            waits = "Only the first frame can be shown until it has finished."
            wait(waits)
            _make_strip(path, d, ff, f["width"], lambda: wait(waits))
        dst = os.path.join(d, f"{k:05d}.jpg")
        if not os.path.isfile(dst):
            raise RuntimeError("That frame could not be read from the take.")
        return dst
    dst = os.path.join(_work(root, name, "frames"), f"{str(t['sha256'])[:12]}_{k}.jpg")
    if not os.path.isfile(dst):
        _read_frame(path, dst, ff, [])
    return dst


def _cached_camera(root, name, t, m, key=None):
    """The measured path for a map, or for the map a preview measured (by the key the preview gave). None when there is none."""
    if key:
        if not (isinstance(key, str) and len(key) == 12 and all(c in "0123456789abcdef" for c in key)):
            raise ValueError("That camera path is not one the Studio knows.")
        path = os.path.join(_work(root, name), f"cam_{str(t['sha256'])[:12]}_{key}.json")
    elif m:
        path = _camera_cache(root, name, t, m)
    else:
        return None
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        c = json.load(f)
    return c if c.get("v") == RN.CAMERA_V else None


def camera_view(root, name, shot_id, n, key=None):
    """The measured path of the saved map, or of the map a preview just measured: for the dialog's scrubber. Only reads."""
    p = PR.load(root, name)
    t, _ = _source(p, shot_id, n)
    return _cached_camera(root, name, t, saved_map(p["shots"][shot_id], t["n"]), key)


def suggest(root, name, shot_id, n, key=None, busy=None):
    """A suggested map: the shot's Blocking boxes as In front (sacred figures too, so nothing lands on them unless the owner
    draws it), and what moved once the camera is taken out, when the camera has been measured. It never guesses a roof, and
    it is not saved: the owner checks each shape and accepts it. Looking for what moved decodes frames, so it waits for `busy`."""
    p = PR.load(root, name)
    t, _ = _source(p, shot_id, n)
    path = _video(root, name, t, shot_id)
    f, ff = _facts(path, t)
    W, H = f["width"], f["height"]
    sh, shapes, notes = p["shots"][shot_id], [], []
    bl = sh.get("blocking") or {}
    for i, (item, b) in enumerate((bl.get("boxes") or {}).items()):
        if b.get("y") is None or b.get("h") is None:
            continue
        hh = float(b["h"]) / 100 * H
        ww = hh * .42
        cx, foot = float(b.get("x", 50)) / 100 * W, float(b["y"]) / 100 * H
        x0, x1, y0, y1 = max(0, cx - ww / 2), min(W, cx + ww / 2), max(0, foot - hh), min(H, foot)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        who = (p["library"].get(item) or {}).get("name") or item
        shapes.append({"id": f"f{i + 1}", "kind": "front", "label": str(who)[:40], "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]})
    c = _cached_camera(root, name, t, saved_map(sh, t["n"]), key)
    said = busy() if busy else ""
    if c and said:
        notes.append(f"What moves in the frame was not looked for: {said[0].lower() + said[1:]}")
    elif c:
        picks = [int(round(x)) for x in [(f["frames"] - 1) * k / 7 for k in range(8)]]
        grabbed, kept = [], []
        for i, rgb in enumerate(RN.frames(path, W, H, ff)):
            if i in picks:
                grabbed.append(rgb.copy())
                kept.append(c["path"][min(i, len(c["path"]) - 1)])
            if i >= picks[-1]:
                break
        import numpy as np
        for k, q in enumerate(RN.moved_regions(grabbed, [np.asarray(x) for x in kept])):
            box = (q[0][0], q[0][1], q[2][0], q[2][1])
            if any(_overlap(box, s) > .5 for s in shapes):
                continue
            shapes.append({"id": f"m{k + 1}", "kind": "moving", "label": "Moved: check", "at_f": 0, "points": q})
    else:
        notes.append("What moves in the frame can be suggested once the camera has been measured (after a preview).")
    notes.insert(0, "Suggested: check each shape. Nothing is saved until you accept it, and a roof is never guessed.")
    return {"map": RN.clean_map({"shapes": shapes}, W, H), "notes": notes}


def _overlap(box, s):
    a = s["points"]
    x0, y0, x1, y1 = max(box[0], a[0][0]), max(box[1], a[0][1]), min(box[2], a[2][0]), min(box[3], a[2][1])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
    return (x1 - x0) * (y1 - y0) / area


# ---------------------------------------------------------------- the worker
def _spawn(job_file):
    here = os.path.dirname(os.path.abspath(__file__))
    env = dict(os.environ, OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2", MKL_NUM_THREADS="2", NUMEXPR_NUM_THREADS="2", PYTHONIOENCODING="utf-8")
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)} if os.name == "nt" else {"start_new_session": True}
    return subprocess.Popen([sys.executable, "-I", "-B", "-s", os.path.join(here, "rain_worker.py"), job_file], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env, **kw)


def _spawn_vision(job_file):
    """The vision step, in the vision venv's own python. It is given no key: every *_API_KEY and *_TOKEN is taken out of its environment."""
    here = os.path.dirname(os.path.abspath(__file__))
    env = {k: v for k, v in os.environ.items() if not (k.upper().endswith("_API_KEY") or k.upper().endswith("_TOKEN") or k.upper() == "HF_TOKEN")}
    env.update(OMP_NUM_THREADS="4", MKL_NUM_THREADS="4", PYTHONIOENCODING="utf-8", HF_HUB_OFFLINE="1", TORCH_HOME=os.path.join(vision_home(), "torch_home"))
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)} if os.name == "nt" else {"start_new_session": True}
    return subprocess.Popen([vision_python(), "-I", "-B", "-s", os.path.join(here, "vision_worker.py"), job_file], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env, **kw)


def _lane():
    try:
        from .. import gpu_lane as GL  # in ComfyUI the pack is a package
    except (ImportError, ValueError):
        import gpu_lane as GL          # the tests and the dev server put the repository on the path
    return GL


def _kill_tree(proc):
    """Ends that one process and the ffmpeg it started, and nothing else."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.killpg(proc.pid, 9)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


class Jobs:
    """The one rain job this server can have. `spawn` and `spawn_vision` are seams for tests."""

    def __init__(self, spawn=_spawn, watch_s=WATCH_S, spawn_vision=_spawn_vision, vision_watch_s=VISION_WATCH_S):
        self._lock = threading.Lock()
        self.job, self.spawn, self.watch_s = None, spawn, watch_s
        self.spawn_vision, self.vision_watch_s = spawn_vision, vision_watch_s
        self.last = {}  # film -> the last finished job's words

    def active(self):
        with self._lock:
            return bool(self.job)

    def looking(self):
        """Is the job out a Weather and light job (a look without rain, or five frames)?"""
        with self._lock:
            return bool(self.job and self.job.get("look"))

    def owns(self, run_id, name=None):
        """Is this run this server's? A run of this film that is still being started has no id yet: it is treated as this one."""
        with self._lock:
            j = self.job
            return bool(j and (j.get("run") == run_id or (j["name"] == name and j["mode"] == "run" and not j.get("run"))))

    def status(self, name):
        with self._lock:
            j = self.job if self.job and self.job["name"] == name else None
            if j:
                out = {k: j.get(k) for k in ("status", "mode", "shot", "take", "stage", "done", "total", "stopping", "landing", "run")}
                if j.get("look"):   # only a look's job says so: a rain job's status keeps its keys
                    out["look"] = True
                return out
            return copy.deepcopy(self.last.get(name))

    def stop(self, name):
        with self._lock:
            j = self.job if self.job and self.job["name"] == name else None
            if not j:
                return copy.deepcopy(self.last.get(name))
            if j.get("landing"):  # the take is being written into the film: too late to stop, and the status says so
                return {k: j.get(k) for k in ("status", "mode", "shot", "take", "stage", "done", "total", "stopping", "landing", "run")}
            j["stopping"] = True
            proc = j.get("proc")
        if proc:
            self._ask_stop(proc)
        return self.status(name)

    @staticmethod
    def _ask_stop(proc):
        try:
            proc.stdin.write("stop\n")
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def _begin(self, name, mode, shot, take, why):
        with self._lock:
            if self.job:
                raise ValueError(BUSY_LOOK if self.job.get("look") else BUSY_RAIN)
            said = why()
            if said:
                raise ValueError(said)
            self.job = {"name": name, "mode": mode, "shot": shot, "take": take, "status": "running", "stage": "camera", "done": 0, "total": 0, "stopping": False}
            self.last.pop(name, None)
            return self.job

    def _end(self, job, **words):
        with self._lock:
            self.last[job["name"]] = dict({k: job.get(k) for k in ("mode", "shot", "take")}, **words)
            if job.get("look"):
                self.last[job["name"]]["look"] = True
            self.job = None

    def _prepare(self, root, name, shot_id, n, body, mode):
        p = PR.load(root, name)
        t, _ = _source(p, shot_id, n)
        path = _video(root, name, t, shot_id)
        f, ff = _facts(path, t)
        m = saved_map(p["shots"][shot_id], t["n"])
        if "map" in body and body["map"] is not None:
            m = RN.clean_map(body["map"], f["width"], f["height"])
        look_map = m
        m = RN.rain_view(m) if m else m   # rain, the camera, the study, the vision step and provenance.rain see only rain's shapes (plan 26.8)
        effects = LOOK.clean_effects(body.get("effects"), look_map)   # a body without effects is an old page, and so rain (26.9)
        if not effects:
            raise ValueError(NOTHING)
        if list(effects) != ["rain"]:   # anything other than rain alone: a job of its own, and the rain job below stays as it was
            return self._prepare_look(root, name, t, path, f, ff, look_map, effects, body, mode)
        if not m or not m["shapes"]:
            raise ValueError("This take has no rain map yet. Draw at least one shape on its first frame.")
        if (m["width"], m["height"]) != (f["width"], f["height"]):
            raise ValueError("This map was drawn for another picture size. Draw it again on this take.")
        for s in m["shapes"]:
            if s["kind"] == "moving" and s.get("at_f", 0) >= f["frames"]:
                raise ValueError(f"{s['label']} is marked on a frame this take does not have.")
        settings = RN.clean_settings(body.get("settings"))
        seed = body.get("seed")
        if seed in (None, ""):
            seed = secrets.randbelow(2 ** 31)
        if isinstance(seed, bool) or not str(seed).lstrip("-").isdigit() or not 0 <= int(seed) <= RN.SEED_MAX:
            raise ValueError(f"The seed is a whole number from 0 to {RN.SEED_MAX}.")
        if body.get("vision") not in (None, True, False):
            raise ValueError("Vision is on or off.")
        job = {"source": path, "source_sha": t["sha256"], "map": m, "settings": settings, "seed": int(seed), "width": f["width"], "height": f["height"], "frames": f["frames"],
               "fps": f["fps"], "ffmpeg": ff, "camera_cache": _camera_cache(root, name, t, m), "camera_key": _camera_key(m), "scene_cache": _scene_cache(root, name, t, m), "accept_camera": body.get("accept_camera") is True}
        if look_map != m:   # the whole map, with the look's shapes and the sun: only beside a map that has them, so a rain job is as before
            job["look_map"] = look_map
        _HASHED.clear()   # a press reads the vision step's files again (about 10 MB): damage need not change a file's size or time
        job["_plan"] = _vision_plan(root, name, t, m, body.get("vision") is not False, settings["cutout"])
        job["_scene"] = lambda mkey: _scene_cache(root, name, t, m, mkey)
        prev = os.path.join(_work(root, name, "previews"), f"{str(t['sha256'])[:12]}.png")
        if mode == "run":
            job["preview"] = {"png": prev, "meta": prev + ".json"}
        return t, f, ff, job

    def _prepare_look(self, root, name, t, path, f, ff, look_map, effects, body, mode):
        """A Weather and light job without rain. A time of day reads only the clean frames: no map, no camera and no vision (26.7.1). A map
        of the right size is passed for the take's record and the look study's Ground shapes, never as rain's."""
        if "rain" in effects:
            raise ValueError(RAIN_WITH_LOOK)
        seed = body.get("seed")
        if seed in (None, ""):
            seed = secrets.randbelow(2 ** 31)
        if isinstance(seed, bool) or not str(seed).lstrip("-").isdigit() or not 0 <= int(seed) <= RN.SEED_MAX:
            raise ValueError(f"The seed is a whole number from 0 to {RN.SEED_MAX}.")
        if body.get("vision") not in (None, True, False):
            raise ValueError("Vision is on or off.")
        job = {"source": path, "source_sha": t["sha256"], "effects": effects, "seed": int(seed), "width": f["width"], "height": f["height"], "frames": f["frames"],
               "fps": f["fps"], "ffmpeg": ff, "study_dir": _work(root, name), "dither": LOOK.DITHER_DEFAULT}
        if look_map and (look_map.get("width"), look_map.get("height")) == (f["width"], f["height"]):
            job["look_map"] = look_map
        prev = os.path.join(_work(root, name, "previews"), f"{str(t['sha256'])[:12]}.png")
        if mode == "run":
            job["preview"] = {"png": prev, "meta": prev + ".json"}
        return t, f, ff, job

    # ---- one frame
    def preview(self, root, name, shot_id, n, body, runner, other=None):
        """One frame with the rain on it. It writes one cache picture and never a take."""
        t, f, ff, job = self._prepare(root, name, shot_id, n, body, "preview")
        try:
            at = int(body.get("frame", 0))
        except (TypeError, ValueError):
            raise ValueError("The frame has to be a whole number.") from None
        if not 0 <= at < f["frames"]:
            raise ValueError(f"This take has frames 0 to {f['frames'] - 1}.")
        me = self._begin(name, "preview", shot_id, t["n"], lambda: gate_free(root, name, runner, other))
        if "effects" in job:
            me["look"] = True
        out = os.path.join(_work(root, name, "previews"), f"{str(t['sha256'])[:12]}.png")
        _clear_preview(out, keep=(out, out + ".json"))   # an old cut-out picture is another frame's or map's: however this ends, it is gone
        try:
            c = cuts_for(root, name, t, job["source"], ff, f)
        except BaseException:
            self._end(me, status="failed", error=START_FAILED)
            raise
        if (c["frame"] is not None and at >= c["frame"]) or not c["checked"]:   # past the cut, or nobody could look for one
            said = (look_cut_preview_words(c, at) if "effects" in job else RN.cut_preview_words(c, at)) if c["frame"] is not None else CUT_UNCHECKED_PREVIEW
            self._end(me, status="refused", error=said)
            raise ValueError(said)
        if c["frame"] is not None:  # the first shot only, and no graphics card for a step that would refuse every shape
            job["until"] = c["frame"]
            if "_plan" in job:   # a look without rain has no vision step
                job["_plan"] = _vision_plan(root, name, t, job["map"], False, job["_plan"]["cutout"])
                job["_plan"]["why"] = {p: RN.cut_reason(c) for p in VW.PARTS}   # this is why, whatever else is off
        try:
            job.update(mode="preview", frame=at, out=out)
            self._launch(root, name, me, job, runner, other, None)
        except BaseException:
            self._end(me, status="failed", error=START_FAILED)
            raise
        return self.status(name)

    # ---- the run
    def start(self, root, name, shot_id, n, body, runner, other=None):
        """One press, one run. Refused without the confirm word: RAIN for rain alone, WEATHER for anything else (decision 3), asked before
        anything is read."""
        need = LOOK.need_word(body.get("effects"))
        if body.get("confirm") != need:
            raise PermissionError(f"This run was not confirmed: the request must carry {need}. Nothing was started.")
        t, f, ff, job = self._prepare(root, name, shot_id, n, body, "run")
        look = "effects" in job
        if PR.sha256_file(job["source"]) != t["sha256"]:
            raise ValueError(f"The file of take {t['n']} is not the one the Studio made. Nothing was started.")
        me = self._begin(name, "run", shot_id, t["n"], lambda: gate_free(root, name, runner, other))
        if look:
            me["look"] = True
        try:
            c = cuts_for(root, name, t, job["source"], ff, f)
        except BaseException:
            self._end(me, status="failed", error=START_FAILED)
            raise
        if c["frame"] is not None or not c["checked"]:  # whatever the camera tick says: the map was drawn on the first shot
            said = (look_cut_refusal(c) if look else RN.cut_refusal(c)) if c["frame"] is not None else (LOOK_CUT_UNCHECKED if look else CUT_UNCHECKED)
            self._end(me, status="refused", error=said)
            raise ValueError(said)
        d = None
        try:
            run_id_dir = uuid.uuid4().hex[:12]
            d = _work(root, name, run_id_dir)
            job.update(mode="run", out=os.path.join(d, "weather.mp4" if look else "rain.mp4"))
            if look:   # the kind stays "rain" (reap finds it, the page's checks key on it); what, effects and look_v say it is a look
                rec = RL.start(root, name, kind="rain", target={"kind": "rain", "id": shot_id}, engine="rain", take=t["n"], frames=f["frames"], width=f["width"], height=f["height"],
                               seed=job["seed"], map_sha=RN.map_sha(job["look_map"]) if job.get("look_map") else None, engine_v=LOOK.LOOK_ENGINE, work=run_id_dir,
                               what="weather", effects=job["effects"], look_v=LOOK.LOOK_V)
            else:
                rec = RL.start(root, name, kind="rain", target={"kind": "rain", "id": shot_id}, engine="rain", take=t["n"], frames=f["frames"], width=f["width"], height=f["height"],
                               settings=job["settings"], seed=job["seed"], map_sha=RN.map_sha(job["map"]), engine_v=RN.RAIN_ENGINE, work=run_id_dir, vision_v=RN.VISION_V, fine_v=VW.PARTS["fine"]["v"])
            me["run"] = rec["id"]
            meta = {"dir": d, "source_n": t["n"], "source_sha": t["sha256"], "at": time.time()}
            self._launch(root, name, me, job, runner, other, meta)
        except BaseException:
            if d:
                shutil.rmtree(d, ignore_errors=True)
            if me.get("run"):
                try:
                    RL.event(root, name, me["run"], "failed", error=START_FAILED)
                except OSError:
                    pass
            self._end(me, status="failed", error=START_FAILED)
            raise
        return dict(self.status(name), run=me["run"])

    # ---- five frames (Weather and light)
    def preview5(self, root, name, shot_id, n, body, runner, other=None):
        """Five frames over the clip (the first, a quarter, the middle, three quarters and the last) at 480 px: the change over the clip,
        in one decode, in this one job slot. Files of their own (five_<take>.<frame>.png and five_<take>.json) and never a take. Refused while
        rain is on: each frame of rain needs the frames before it."""
        if "rain" in LOOK.clean_effects(body.get("effects")):
            raise ValueError(FIVE_NO_RAIN)
        t, f, ff, job = self._prepare(root, name, shot_id, n, body, "preview5")
        me = self._begin(name, "preview5", shot_id, t["n"], lambda: gate_free(root, name, runner, other))
        me["look"] = True
        out = os.path.join(_work(root, name, "previews"), f"five_{str(t['sha256'])[:12]}.png")
        _clear_preview(out)   # the five of before are another look's: however this ends, they are gone
        try:
            c = cuts_for(root, name, t, job["source"], ff, f)
        except BaseException:
            self._end(me, status="failed", error=START_FAILED)
            raise
        if c["frame"] is not None or not c["checked"]:   # the last frames would be another shot's
            said = look_cut_refusal(c) if c["frame"] is not None else LOOK_CUT_UNCHECKED
            self._end(me, status="refused", error=said)
            raise ValueError(said)
        try:
            job.update(mode="preview5", out=out)
            self._launch(root, name, me, job, runner, other, None)
        except BaseException:
            self._end(me, status="failed", error=START_FAILED)
            raise
        return self.status(name)

    def _launch(self, root, name, me, job, runner, other, meta):
        plan, scene = job.pop("_plan", None), job.pop("_scene", None)
        d = meta["dir"] if meta else _work(root, name, "previews")
        jf = os.path.join(d, f"job_{uuid.uuid4().hex[:8]}.json")
        if plan is not None:
            if not any(plan["make"].values()):  # else it is asked after the step, when the memory it used is free again
                _leave_out_fine(plan, ram_free())
            job["vision"] = _vision_job(plan)
            if job["vision"]["mkey"] and scene:
                job["scene_cache"] = scene(job["vision"]["mkey"])
        with open(jf, "w", encoding="utf-8") as fh:
            json.dump(job, fh)
        if plan is not None and any(plan["make"].values()):  # the vision step comes first, in this job's own thread
            with self._lock:
                me.update(stage=next(p for p in VW.PARTS if plan["make"][p]), done=0, total=0)
            threading.Thread(target=self._go, args=(root, name, me, job, runner, meta, jf, plan, scene), daemon=True).start()
            return
        if plan is None and "effects" in job:   # a look: no camera to measure, it draws from the start
            with self._lock:
                me.update(stage="drawing", done=0, total=0)
        try:
            proc = self.spawn(jf)
        except BaseException:
            _rm(jf)
            raise RuntimeError(START_FAILED) from None
        me["proc"] = proc
        threading.Thread(target=self._follow, args=(root, name, me, job, runner, meta, jf), daemon=True).start()

    def _go(self, root, name, me, job, runner, meta, jf, plan, scene):
        """The vision step, then the rain worker as Phase B with what the step made. Only the owner's Stop, H3, a cut to
        another shot and too little memory left for the drawing end the job here."""
        try:
            early = self._vision(root, name, me, job, runner, plan)
        except Exception:
            early = None
            plan["why"].update({p: "the vision step could not be run" for p, want in plan["make"].items() if want and p not in plan["ready"]})
        if early:
            return self._finish_early(root, name, me, job, meta, jf, *early)
        with self._lock:
            stopping = me.get("stopping")
        if stopping:
            return self._finish_early(root, name, me, job, meta, jf, "Stopped. No take was added.", True)
        cut_at = ((plan["ready"].get("masks") or {}).get("check") or {}).get("cut_at")
        if isinstance(cut_at, int) and not isinstance(cut_at, bool) and cut_at >= 0:  # the processor missed it; the shapes' outlines did not
            c = {"kind": "cut", "frame": cut_at}
            if meta:
                return self._finish_early(root, name, me, job, meta, jf, RN.cut_words(c) + " No take was added.", False)
            if int(job.get("frame", 0)) >= cut_at:
                return self._finish_early(root, name, me, job, meta, jf, RN.cut_preview_words(c, int(job.get("frame", 0))), False)
            job["until"] = min(int(job.get("until") or cut_at), cut_at)
            plan["ready"].pop("fine", None)
            plan["why"]["fine"] = RN.cut_reason(c)   # the outlines were refused because of it: nobody is cut out, and this is why
        free = ram_free()   # the gate looked when the button was pressed, and the step has worked for minutes since
        if plan.get("ran") and free is not None and free < MIN_RAM:
            return self._finish_early(root, name, me, job, meta, jf, f"Only {free / 1024 ** 3:.1f} GB of memory is free, and rain needs 2 GB. No take was added. "
                                      "What the vision step made is kept. Nothing was retried.", False)
        _leave_out_fine(plan, free)
        try:
            job["vision"] = _vision_job(plan)
            job["scene_cache"] = scene(job["vision"]["mkey"]) if scene else job["scene_cache"]
            with open(jf, "w", encoding="utf-8") as fh:
                json.dump(job, fh)
            proc = self.spawn(jf)
        except BaseException:
            return self._finish_early(root, name, me, job, meta, jf, START_FAILED, False)
        with self._lock:
            me["proc"] = proc
            me.update(stage="camera", done=0, total=0)
            stopping = me.get("stopping")
        if stopping:  # a Stop that came while the rain worker was being started
            self._ask_stop(proc)
        self._follow(root, name, me, job, runner, meta, jf)

    def _finish_early(self, root, name, me, job, meta, jf, words, stopped, h3=False):
        """The job ends before the rain worker ran: no take, its folder goes, and the log says why."""
        _rm(jf)
        if not meta:
            _clear_preview(job["out"])
            self._end(me, status="stopped" if stopped else "failed", error=words)
            return
        try:
            RL.event(root, name, me["run"], "cancelled" if stopped and not h3 else "failed", error=words)
        except OSError:
            pass
        self._end(me, status="stopped" if stopped else "failed", error=words)
        shutil.rmtree(meta["dir"], ignore_errors=True)

    def _vision(self, root, name, me, job, runner, plan):
        """Runs the vision step for what `plan` has to make, and puts what it made into plan["ready"]. -> None to go on to the rain, or
        (words, stopped, h3) when the owner stopped the job or H3 needs the card. Every other way it ends is said in plan["why"]."""
        GL, make, why = _lane(), plan["make"], plan["why"]
        N = int(job["frames"])
        lane_dir, tok = None, None
        try:
            lane_dir = runner.lane_dir() if callable(getattr(runner, "lane_dir", None)) else None
        except Exception:
            lane_dir = None
        if lane_dir:
            try:
                tok = GL.acquire(lane_dir, "vision", job=f"Rain: shapes and depth, {me['shot']} take {me['take']}", timeout_s=0, ttl_s=VISION_TTL_S, h3_busy=lambda: _rendering(runner))
            except Exception:
                tok = None
        with self._lock:
            me["lane_token"] = tok
        try:
            free = ram_free()
            for p in VW.PARTS:
                if not make[p]:
                    continue
                said = ""
                if p == "fine" and "masks" not in plan["ready"] and not make["masks"]:   # nothing to make it from
                    said = why.get("masks") or VW.NOT_FOLLOWED
                elif tok is None:  # no card: the shapes are never followed on the processor; the depth only when that is quick
                    dev, busy = VW.choose_device(p, False, False, 0.0, N, VISION_MARGIN_GB, VISION_CPU_BUDGET_S)
                    said = busy if dev == "skip" else ""
                if not said and (free is None or free < ram_needed(N, p)):
                    said = _low_ram(free)
                if said:
                    make[p], why[p] = False, said
            if not any(make.values()):
                return None
            return self._vision_run(root, name, me, job, runner, plan, GL, lane_dir, tok)
        finally:
            if tok:
                try:
                    GL.release(lane_dir, tok)
                except Exception:
                    pass
            with self._lock:
                me["lane_token"] = None

    def _vision_run(self, root, name, me, job, runner, plan, GL, lane_dir, tok):
        make, why, files = plan["make"], plan["why"], plan["files"]
        cap = FINE_MAX_S if make["fine"] else VISION_MAX_S
        masks = plan["ready"].get("masks")
        W, H = int(job["width"]), int(job["height"])
        tmp = os.path.join(_work(root, name, "vision_tmp"), uuid.uuid4().hex[:12])
        vjob = {"v": RN.VISION_V, "source": job["source"], "source_sha": job["source_sha"], "ffmpeg": job["ffmpeg"], "width": W, "height": H, "frames": int(job["frames"]),
                "work": list(RN.work_size(W, H)), "home": vision_home(), "want": dict(make), "gpu": bool(tok), "vram_margin_gb": VISION_MARGIN_GB,
                "cpu_budget_s": VISION_CPU_BUDGET_S, "threads": 4, "shapes": plan["followed"], "carried": plan["carried"], "map_key": files["mkey"] or "",
                "out": {p: files[p] if make[p] else None for p in VW.PARTS}, "in": {"masks": {"path": files["masks"], "sha256": masks["file_sha256"]} if masks else None},
                "fkey": files["fkey"] or "", "deadline_s": cap * SAVE_BY, "frame_ram": int(SAM_FRAME_RAM), "min_ram": MIN_RAM, "tmp": tmp, "adapter": "standin" if vision_standin() else "real"}
        vjf = os.path.join(_work(root, name), f"job_vision_{uuid.uuid4().hex[:8]}.json")
        with open(vjf, "w", encoding="utf-8") as fh:
            json.dump(vjob, fh)
        try:
            proc = self.spawn_vision(vjf)
        except BaseException:
            _rm(vjf)
            for p, want in make.items():
                if want:
                    why[p] = "the vision step could not be started"
            return None
        plan["ran"] = True
        with self._lock:
            me["proc"] = proc
            stopping = me.get("stopping")
        if stopping:
            self._ask_stop(proc)
        flag, done, last = {"h3": "", "lost": False, "late": False}, threading.Event(), {}
        t0 = time.monotonic()

        def renew():
            while tok and not done.wait(VISION_RENEW_S):
                try:
                    kept = GL.renew(lane_dir, tok, VISION_TTL_S)
                except Exception:
                    kept = False
                if not kept:  # the lease was lost: someone else may be on the card now
                    flag["lost"] = True
                    _kill_tree(proc)
                    return

        def watch():
            asked = None
            while not done.wait(self.vision_watch_s):
                busy = host_busy(runner, own=tok)
                if busy in (RENDERING, CANNOT_TELL):  # H3 goes first, at once: nothing here is worth its memory
                    flag["h3"] = busy
                    _kill_tree(proc)
                    return
                if time.monotonic() - t0 > cap and not flag["late"]:
                    flag["late"] = True
                    self._ask_stop(proc)
                    asked = time.monotonic()
                if me.get("stopping"):
                    asked = asked or time.monotonic()
                if asked and time.monotonic() - asked > STOP_WAIT_S:
                    _kill_tree(proc)
                    return

        threading.Thread(target=watch, daemon=True).start()
        threading.Thread(target=renew, daemon=True).start()
        try:
            for line in proc.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if "ok" in msg:
                    last = msg
                elif "stage" in msg:
                    with self._lock:
                        me.update(stage=msg["stage"], done=msg.get("done", 0), total=msg.get("total", 0))
                elif msg.get("note") == "device":
                    plan["notes"][msg.get("part")] = {"on": msg.get("on"), "why": msg.get("why"), "free_gb": msg.get("free_gb")}
            proc.wait()
        except Exception:
            _kill_tree(proc)
        finally:
            done.set()
            for s in (proc.stdin, proc.stdout):
                try:
                    s.close()
                except (OSError, ValueError):
                    pass
            _rm(vjf)
            shutil.rmtree(tmp, ignore_errors=True)
            _sweep_parts(files)
        if flag["h3"]:
            return (H3_WON if flag["h3"] == RENDERING else "The Studio could not tell whether ComfyUI had started a render, so the rain stopped. No take was added. Nothing was retried.",
                    True, True)
        if me.get("stopping") and not flag["late"]:
            return ("Stopped. No take was added.", True, False)
        skipped, made = last.get("skipped") or {}, last.get("fine") or {}
        for p, want in make.items():   # the masks first: a fine file is checked against the masks of this job
            if not want:
                continue
            side = _vision_side(files[p], p, job["source_sha"], files["mkey"], files["fkey"], _masks_sha(plan))
            if side and p == "fine" and side.get("complete") is not True and made.get("file_sha256") != side["file_sha256"]:
                side = None   # an unfinished one serves only the job that made it, and this is an older job's
            if side:
                plan["ready"][p] = side
                continue
            no_masks = p == "fine" and "masks" not in plan["ready"] and why.get("masks")
            why[p] = (no_masks or skipped.get(p) or ("the graphics card was taken by another job" if flag["lost"]
                      else f"the vision step did not finish in {cap / 60:g} minutes" if flag["late"] else _plain(last.get("error")) or UNFINISHED))
        return None

    def _watch(self, me, runner, proc, flag, done):
        """H3 wins: a render that starts during a run stops the rain. So does a Stop that the process does not answer."""
        asked = None
        while not done.wait(self.watch_s):
            busy = "" if flag["h3"] else host_busy(runner)
            if busy:
                with self._lock:
                    late = bool(me.get("landing"))
                    if not late:
                        flag["h3"] = busy
                        me["stopping"] = True
                if late:
                    return
                self._ask_stop(proc)
            if me.get("stopping"):
                asked = asked or time.monotonic()
                if time.monotonic() - asked > STOP_WAIT_S:
                    _kill_tree(proc)
                    return

    def _follow(self, root, name, me, job, runner, meta, jf):
        proc, last, flag, done = me["proc"], None, {"h3": False}, threading.Event()
        threading.Thread(target=self._watch, args=(me, runner, proc, flag, done), daemon=True).start()
        try:
            for line in proc.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if "ok" in msg:
                    last = msg
                elif "stage" in msg:
                    with self._lock:
                        me.update(stage=msg["stage"], done=msg.get("done", 0), total=msg.get("total", 0))
            proc.wait()
        except Exception:
            _kill_tree(proc)
        finally:
            done.set()
            for s in (proc.stdin, proc.stdout):
                try:
                    s.close()
                except (OSError, ValueError):
                    pass
        _rm(jf)
        words = lambda: (H3_WON if flag["h3"] == RENDERING else "The Studio could not tell whether ComfyUI had started a render, so the rain stopped. No take was added. Nothing was retried.") if flag["h3"] else "Stopped. No take was added." if me.get("stopping") else (last or {}).get("error") or "The rain process ended without finishing. Nothing was retried."
        if "effects" in job:   # Weather and light says its own name
            words = lambda: (LOOK_H3_WON if flag["h3"] == RENDERING else LOOK_CANNOT_TELL) if flag["h3"] else "Stopped. No take was added." if me.get("stopping") else (last or {}).get("error") or "Weather and light ended without finishing. Nothing was retried."
        said = words()
        ok = bool(last and last.get("ok")) and not me.get("stopping")
        if not meta and ok and "effects" in job:   # a look's preview or its five frames
            self._end(me, status="done", **_look_seen(root, name, job, last))
            return
        if not meta:  # a preview: one cache picture (and its cut-out picture), or nothing
            if ok:
                self._end(me, status="done", file=_rel(root, name, last["file"]), cut_file=_cut_made(root, name, job, last), frame=last.get("frame"), camera=last.get("camera"),
                          camera_key=job["camera_key"], study=last.get("study"), vision=vision_prov(job, last.get("vision"), last))
            else:
                _clear_preview(job["out"])
                self._end(me, status="stopped" if me.get("stopping") else "failed", error=said)
            return
        try:
            if not ok:
                raise _NoTake(said)
            with self._lock:
                me.update(stage="finishing", done=0, total=1)
            t = collect(root, name, me, job, meta, last.get("camera") or {}, self, words, study=last.get("study"), engine=last.get("engine"), vision=last.get("vision"), drew=last)
            drawn = t["provenance"].get("post") or t["provenance"]["rain"]   # a weather take records its look in post, and rain only when rain was drawn
            RL.event(root, name, me["run"], "done", seconds=max(1, int(time.time() - meta["at"])), result={"shot": me["shot"], "kind": "clip", "n": t["n"], "file": t["file"]},
                     engine_v=drawn["engine"])  # the engine that drew it, which the start's line could only guess
            self._end(me, status="done", n=t["n"], vision=drawn.get("vision"))
        except Exception as e:
            words = str(e) if isinstance(e, (_NoTake, ValueError, RuntimeError)) else f"The rain take could not be added ({type(e).__name__})."
            words = words if "No take" in words or "Nothing" in words else words.rstrip(".") + ". No take was added. Nothing was retried."
            try:
                RL.event(root, name, me["run"], "cancelled" if me.get("stopping") and not flag["h3"] else "failed", error=words)
            except OSError:
                pass
            self._end(me, status="stopped" if me.get("stopping") else "failed", error=words)
        finally:
            shutil.rmtree(meta["dir"], ignore_errors=True)  # the partial or the copied file: this run's own


class _NoTake(Exception):
    pass


def gate_free(root, name, runner, other):
    """The gate, asked while this server's job slot is held: the slot itself is checked by the caller."""
    return gate(root, name, runner, _Free(), other)


class _Free:
    @staticmethod
    def active():
        return False


def _rm(path):
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def _cut_picture(out):
    """Where the cut-out picture of a preview is: people on plain green, for checking."""
    return out[:-4] + ".cut.png"


def _clear_preview(out, keep=()):
    """This take's preview: its picture, its cut-out picture, its record, and any temporary file of theirs a killed worker left."""
    d, name = os.path.split(out)
    try:
        for x in os.listdir(d):
            if x.startswith(name[:-4] + ".") and os.path.join(d, x) not in keep:
                _rm(os.path.join(d, x))
    except OSError:
        pass


def _cut_made(root, name, job, last):
    """The cut-out picture this job says it wrote, by the one name it may have, or None. Any other that is still there goes."""
    path, said = _cut_picture(job["out"]), last.get("cut_file")
    if isinstance(said, str) and os.path.normcase(os.path.abspath(said)) == os.path.normcase(os.path.abspath(path)) and os.path.isfile(path):
        return _rel(root, name, path)
    _rm(path)
    return None


def _sweep_parts(files):
    """Part files a killed vision step left beside its outputs (<name>.<pid>.tmp.npz / .json)."""
    for final in (files.get(p) for p in VW.PARTS):
        if not final:
            continue
        d, base = os.path.dirname(final), os.path.basename(final)[:-4] + "."
        try:
            for x in os.listdir(d):
                if x.startswith(base) and ".tmp." in x:
                    _rm(os.path.join(d, x))
        except OSError:
            pass


def _plain(text):
    """A worker's sentence as the end of one of ours."""
    t = " ".join(str(text or "").split()).rstrip(".")
    return t[:1].lower() + t[1:] if t else ""


def _rel(root, name, path):
    return os.path.relpath(path, PR.folder(root, name)).replace(os.sep, "/")


def preview_path(root, name, rel):
    """A preview picture the worker wrote, by the name the status gave; anything else is refused."""
    base = os.path.realpath(os.path.join(PR.folder(root, name), "cache", "rain", "previews"))
    path = os.path.realpath(os.path.join(PR.folder(root, name), str(rel).replace("\\", "/")))
    try:
        inside = os.path.commonpath([path, base]) == base
    except ValueError:
        inside = False
    if not inside or not path.lower().endswith(".png") or not os.path.isfile(path):
        raise FileNotFoundError("There is no such preview of this film.")
    return path


def collect(root, name, me, job, meta, camera, jobs=None, stopped_words=None, study=None, engine=None, vision=None, drew=None):
    """The finished file into the project as a new draft take, after checking that it is what was asked for. `engine` is the version
    the worker said drew it (it loads rain.py from disk in a process of its own, which may be newer than this server's copy)."""
    out, ff = job["out"], job["ffmpeg"]
    look = "effects" in job   # Weather and light: provenance.post, and provenance.rain only when rain was drawn (26.10)
    clip = "new clip" if look else "rain clip"
    got = RN.probe(out, ff)
    if (got["frames"], got["width"], got["height"]) != (job["frames"], job["width"], job["height"]):
        raise ValueError(f"The {clip} came out at another length or size. No take was added. Nothing was retried.")
    if RN.audio_md5(job["source"], ff) != RN.audio_md5(out, ff):
        raise ValueError(f"The sound of the {clip} is not the take's own. No take was added. Nothing was retried.")
    if PR.sha256_file(job["source"]) != meta["source_sha"]:
        raise ValueError("The source take changed during the run. No take was added. Nothing was retried.")
    facts = CUT.probe(out, ff) or {}
    with PR.locked(root, name):
        p = PR.load(root, name)
        s = next((x for x in p["shots"][me["shot"]]["takes"] if x["n"] == meta["source_n"] and x.get("sha256") == meta["source_sha"]), None)
        if not s:
            raise ValueError(f"Take {meta['source_n']} is no longer in the film. No take was added. Nothing was retried.")
        if jobs:  # the last moment a Stop can count. From here on it is refused: the take is landing
            with jobs._lock:
                if me.get("stopping"):
                    raise _NoTake(stopped_words() if stopped_words else "Stopped. No take was added.")
                me["landing"] = True
        pv = s.get("provenance") or {}
        still = pv.get("still") if isinstance(pv.get("still"), dict) else None
        prov = {k: pv.get(k) for k in ("quality", "prompt", "prompt_edited", "prompt_source", "prompt_form", "clip_seconds") if pv.get(k) is not None}
        if look:
            prov.update(id=me["run"], engine="weather", frames=job["frames"], width=job["width"], height=job["height"],
                        still={"n": still.get("n")} if still and still.get("n") is not None else None, post=look_post(job, s, engine, study, drew))
        else:
            prov.update(id=me["run"], engine="rain", frames=job["frames"], width=job["width"], height=job["height"],
                        still={"n": still.get("n")} if still and still.get("n") is not None else None,
                        # no path to the source here: the bin must stay free to move the source's file
                        rain={"v": 1, "source": {"n": s["n"], "sha256": s["sha256"]}, "map": job["map"], "map_sha": RN.map_sha(job["map"]), "settings": job["settings"], "seed": job["seed"], "camera": camera,
                              "engine": engine if isinstance(engine, str) and engine else RN.RAIN_ENGINE, "study": study or {}, "vision": vision_prov(job, vision, drew)})
        before = RUNS._listed(p)
        try:
            t = PR.add_take(root, p, me["shot"], out, inputs=copy.deepcopy(s.get("inputs")), seed=None, provenance=prov, carry=copy.deepcopy(s.get("carry")))
            t.update(facts)
            t["source_made"] = s.get("source_made") or s.get("made")
            PR.save(root, p)
        except BaseException:
            RUNS._take_back(root, name, p, before)
            raise
    return t


# ---------------------------------------------------------------- Weather and light: words and records
LOOK_CUT_UNCHECKED = "The Studio could not read this take to look for a cut to another shot, so Weather and light was not started. Nothing was started."


def _cut_lead(c):
    return (f"This take cuts to another shot at frame {c['frame']}." if c["kind"] == "cut"
            else f"This take dissolves into another shot from frame {c['frame']} to frame {c.get('end', c['frame'])}.")


def look_cut_refusal(c):
    """Why a look's run or five frames are refused on a take that changes to another shot."""
    return _cut_lead(c) + " Weather and light is laid on one shot at a time, so it cannot be laid on this take. Make the take again as one shot. Nothing was started."


def look_cut_preview_words(c, f):
    """Why a look's preview of frame f is refused: it lies at or past the cut, in another shot."""
    what, at = ("cut" if c["kind"] == "cut" else "dissolve"), int(c["frame"])
    then = f"Preview a frame before {at}." if at > 1 else "Only frame 0 lies before it." if at == 1 else "No frame of this take lies before it."
    return f"Frame {f} is at or after the {what} at frame {at}: it is another shot. {then}"


def _look_seen(root, name, job, last):
    """What a finished look preview, or five frames, tells the card: the pictures by the names the worker gave, if they are this job's."""
    words = {"engine": last.get("engine"), "study": last.get("study"), "look": True}
    if job.get("mode") == "preview5":
        stem = os.path.basename(job["out"])[:-4] + "."
        files = [x for x in last.get("files") or [] if isinstance(x, str) and os.path.dirname(os.path.abspath(x)) == os.path.dirname(os.path.abspath(job["out"]))
                 and os.path.basename(x).startswith(stem) and x.endswith(".png") and os.path.isfile(x)]
        return dict(words, files=[_rel(root, name, x) for x in files], frames=list(last.get("frames") or []))
    return dict(words, file=_rel(root, name, last["file"]), cut_file=None, frame=last.get("frame"))


def look_post(job, s, engine, study, drew):
    """provenance.post for a take made by a look (26.10). `engine`, as with rain, is what the worker drew with."""
    drew = drew or {}
    m = job.get("look_map")
    post = LOOK.post_record(job["effects"], source={"n": s["n"], "sha256": s["sha256"]}, seed=job["seed"], transfer_tag=drew.get("transfer_tag"),
                            study=study if isinstance(study, dict) else None, study_key=drew.get("study_key"), look_map=m, map_sha=RN.map_sha(m) if m else None,
                            vision=None, checks=drew.get("checks") or {}, dither=job.get("dither", LOOK.DITHER_DEFAULT))
    if isinstance(engine, str) and engine:
        post["engine"] = engine
    return post
