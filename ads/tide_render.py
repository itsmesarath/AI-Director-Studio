"""Tidelands agent tool. Plan without a GPU, render only a bounded, reviewed shot."""

import base64
from . import motion_guide as MG
import hashlib
import logging
import time
from contextlib import contextmanager
import json
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import project as P, cut, links, runs

WORKER = Path(__file__).with_name("tidelands") / "worker.py"
LANE = threading.Lock()
ENGINE = "Sunlit Tidelands 3D"
OPTIONS = {
    "set": ["coast", "sandcastle"],
    "subject": ["landscape", "sailboat", "crab", "turtle", "duo", "shell"],
    "light": ["lagoon_day", "apricot_sunset", "blue_hour"],
    "water": ["calm", "rolling", "surge"],
    "gate": ["closed", "opening", "open"],
    "camera": ["track", "locked", "push", "pull", "orbit"],
}
LIMITS = {
    "seed": [1, 999999, 1],
    "azimuth": [-180, 180, 1],
    "elevation": [24, 88, 1],
    "span": [2, 12, 0.1],
    "start_y": [-3, 3, 0.1],
    "end_y": [-3, 3, 0.1],
}


def validate(scene):
    if not isinstance(scene, dict) or set(scene) != set(OPTIONS) | set(LIMITS):
        raise ValueError("Check the 3D shot settings.")
    for key, choices in OPTIONS.items():
        if scene[key] not in choices:
            raise ValueError("Unknown 3D setting for " + key)
    for key, (low, high, step) in LIMITS.items():
        x = scene[key]
        if type(x) not in (int, float) or not low <= x <= high or (step == 1 and x != int(x)):
            raise ValueError(f"Choose {key} between {low} and {high}.")
    if scene["gate"] != "closed" and scene["set"] != "sandcastle":
        raise ValueError("Only a sandcastle has a gate.")
    return dict(scene, seed=int(scene["seed"]))


def timing(p, sid):
    order = P.film_order(p)
    if sid not in order:
        raise ValueError("Choose a shot on this board.")
    if links.carries(p, sid) or links.clip_from(p, sid) != "still":
        raise ValueError(
            "Motion guidance uses the approved artwork. Choose a straight cut and the shot’s own still first."
        )
    frames = round(p["shots"][sid]["length_s"] * 24)
    sizes = cut.film_sizes(p)
    if p["fps"] != 24 or not sizes or not 1 <= frames <= 24 * 30:
        raise ValueError("Choose a 24 fps shot up to 30 seconds in portrait, landscape or square.")
    start = sum(round(p["shots"][s]["length_s"] * 24) for s in order[: order.index(sid)]) / 24
    return dict(size=[sizes[0]["width"], sizes[0]["height"]], frames=frames, start=start)


def kept_scene(p, sid, source):
    sh = p["shots"].get(source)
    if sh and sh["scene"] == p["shots"][sid]["scene"]:
        guide = MG.active(sh)
        if guide and guide["engine"] == ENGINE:
            return validate(guide["scene"])
        for take in sh["takes"]:
            if take["n"] == sh["kept"]:
                meta = take.get("provenance") or {}
                if meta.get("engine") == ENGINE:
                    try:
                        return validate(meta.get("scene"))
                    except ValueError:
                        pass
    return {}


def directions(scene, text):
    # Read the storyboard first. Explicit shot directions override individual fields.
    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", text, re.I)

    if has("castle|sandcastle|fort|gate|turrets?"):
        scene["set"] = "sandcastle"
    elif has("open beach|coast|shoreline|no castle|plain beach"):
        scene.update(set="coast", gate="closed")
    if has("empty|landscape|water only|no characters|waves only|environment only"):
        scene["subject"] = "landscape"
    elif has("boat|sailboat|sailing|skiff"):
        scene["subject"] = "sailboat"
    elif has("duo") or has("crabs?") and has("turtles?|hatchling"):
        scene["subject"] = "duo"
    elif has("crabs?"):
        scene["subject"] = "crab"
    elif has("turtles?|hatchling"):
        scene["subject"] = "turtle"
    elif has("shell|seashell|scallop"):
        scene["subject"] = "shell"
    for field, variants in {
        "light": {
            "blue_hour": "blue hour|twilight|night",
            "apricot_sunset": "sunset|golden hour|dusk",
            "lagoon_day": "daylight|noon|morning|sunny",
        },
        "camera": {
            "orbit": "orbit(?:ing)?|arc",
            "push": "push(?:es)?|dolly in|zoom in",
            "pull": "pull(?:s)?|dolly out|zoom out",
            "locked": "locked|static|fixed",
            "track": "track(?:ing)?|follow",
        },
        "water": {
            "calm": "calm|gentle|quiet",
            "surge": "surge|rough|storm|big wave",
            "rolling": "rolling|swell",
        },
        "gate": {
            "opening": "opening gate|breach|gate opens|erosion",
            "open": "open gate",
            "closed": "closed gate",
        },
        "elevation": {78: "aerial|overhead|top.down", 29: "low angle|low camera"},
        "span": {9: "wide|establishing|ws", 2.6: "close.up|close|cu", 4: "medium|ms"},
    }.items():
        for value, pattern in variants.items():
            if has(pattern):
                scene[field] = value
                break
    if has("stationary|at rest|anchored|stay still"):
        scene["end_y"] = scene["start_y"]
    if has("reverse|right to left"):
        scene.update(start_y=1.6, end_y=-1.6)
    if has("left to right"):
        scene.update(start_y=-1.6, end_y=1.6)
    seed = re.search(r"\bseed\s+(\d{1,6})\b", text, re.I)
    if seed:
        scene["seed"] = int(seed[1])


def plan(p, sid, message, suggestion=""):
    spec = timing(p, sid)
    sh = p["shots"][sid]
    old = kept_scene(p, sid, links.previous_shot(p, sid))
    saved = kept_scene(p, sid, sid)
    light = p.get("settings", {}).get("style_variant")
    seed = int(hashlib.sha256((p["created"] + str(sh["scene"])).encode()).hexdigest()[:8], 16)
    scene = dict(
        set="coast",
        subject="landscape",
        light=light if light in OPTIONS["light"] else "lagoon_day",
        camera="track",
        water="rolling",
        gate="closed",
        seed=1 + seed % 999999,
        azimuth=65,
        elevation=46,
        span=4,
        start_y=-1.6,
        end_y=1.6,
    )
    if old:
        for k in ("set", "gate", "light", "water", "seed", "subject"):
            scene[k] = old[k]
        if old["gate"] == "opening":
            scene["gate"] = "open"
    directions(
        scene,
        " ".join(str(sh.get(k) or "") for k in ("title", "action", "opens"))
        + " "
        + " ".join(str(c.get(k) or "") for c in sh.get("cuts", []) for k in ("camera", "size", "action")),
    )
    # A revision keeps manual edits (including the seed and both path endpoints).
    # An explicit new direction can still replace any matching control.
    if saved:
        scene.update(saved)
    if isinstance(suggestion, str):
        directions(scene, suggestion[:600])
    directions(scene, message)
    if not saved and scene["subject"] == "landscape" and scene["span"] == 4:
        scene["span"] = 8
    if (
        not saved
        and old
        and all(old[k] == scene[k] for k in ("set", "subject", "seed"))
        and not re.search(
            "reverse|right to left|left to right|at rest|stationary|anchored|stay still", message, re.I
        )
    ):
        scene["start_y"] = old["end_y"]
        scene["end_y"] = round(max(-3, min(3, old["end_y"] + (old["end_y"] - old["start_y"]) / 2)), 1)
    if scene["set"] == "coast":
        scene["gate"] = "closed"
    return dict(
        shot=sid,
        scene=validate(scene),
        options=OPTIONS,
        limits=LIMITS,
        **spec,
        reply=f"{sid} · {ENGINE} · {spec['frames'] / 24:g} s. Preview the movement for H3. "
        "Only motion cues go to H3. Approve an independent still for the final look.",
    )


def worker(job, folder):
    ff = cut.find_ffmpeg()
    if not job["preview"] and not ff:
        raise ValueError("Install FFmpeg and ffprobe before rendering the take.")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", str(WORKER.resolve()), ff or ""],
            input=json.dumps(job).encode(),
            cwd=folder,
            capture_output=True,
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise ValueError("3D render timed out. Try a shorter shot.") from None
    if proc.returncode:
        import logging

        logging.getLogger(__name__).error("Tidelands worker failed: %s", proc.stderr[-1800:])
        raise ValueError(
            "3D render failed. Check OpenGL 3.3, the ModernGL runtime and FFmpeg in the Studio log."
        )
    if not job["preview"]:
        facts = cut.probe(str(folder / "take.mp4"), ff)
        if (
            not facts
            or facts["frames"] != job["frames"]
            or [facts["width"], facts["height"]] != job["size"]
        ):
            raise ValueError("The rendered take failed frame verification. Check ffprobe.")
        return facts


def check(p, body):
    if p["created"] != body.get("created") or p["rev"] != body.get("rev"):
        raise P.Conflict("The film changed. Refresh and review the 3D shot again.")


@contextmanager
def render_workspace():
    # On Windows a helper can briefly retain the working directory after Blender exits.
    # A cleanup failure must never turn a committed take into a failed render.
    tmp = tempfile.TemporaryDirectory(prefix="ads-tide-")
    try:
        yield tmp.name
    finally:
        for delay in (0, 0.1, 0.3, 0.8):
            if delay:
                time.sleep(delay)
            try:
                tmp.cleanup()
                break
            except OSError:
                if delay == 0.8:
                    logging.getLogger(__name__).warning("Could not clean render directory %s", tmp.name, exc_info=True)


def render(root, body, *, backend=None, progress=None):
    name, sid = body["name"], body["id"]
    preview = body.get("op") == "preview"
    if not preview and (body.get("op") != "guide" or body.get("confirm") != "SAVE_H3_MOTION"):
        raise ValueError("Confirm the H3 motion guide before rendering.")
    p = P.load(root, name)
    check(p, body)
    scene = backend.validate(body.get("scene"),root,p) if backend else validate(body.get("scene"))
    job = dict(timing(p, sid), scene=scene, preview=preview)
    runs.not_while_making(root, name)
    if not LANE.acquire(blocking=False):
        raise ValueError("A 3D shot is already rendering. Try again when it finishes.")
    try:
        with render_workspace() as tmp:
            folder = Path(tmp)
            # Motion analysis needs temporal resolution, not delivery resolution.
            job["size"] = [round(x / 6) * 2 for x in job["size"]]
            backend.worker(job,folder,root,p,progress) if backend else worker(job, folder)
            if preview:
                check(P.load(root, name), body)
                return {
                    "images": [
                        base64.b64encode((folder / f"frame{i}.jpg").read_bytes()).decode("ascii")
                        for i in range(3)
                    ]
                }

            timing_data = MG.measure(folder / "take.mp4")

            def commit(p):
                check(p, body)
                runs.not_while_making(root, name)
                if progress:
                    progress("Saving",job["frames"])
                guide = MG.save(root,p,sid,folder / "take.mp4",backend.ENGINE if backend else ENGINE,
                                scene,job["frames"],timing_data)
                if backend:
                    guide["assets"]=backend.archive(root,p,sid,guide,folder)
                return dict(shot=sid,rev=p["rev"]+1,guide=guide["n"],file=guide["file"],
                            assets=guide["assets"],cue=guide["cue"])

            return runs.change(root, name, commit)
    finally:
        LANE.release()
