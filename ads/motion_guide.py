"""Motion-only bridge. The rendered movie stays in the project, outside H3 image inputs."""

import math
import subprocess

CAMERA = {
    "locked": "Hold the camera steady",
    "track": "Track smoothly with the subject",
    "follow": "Follow the subject smoothly",
    "orbit": "Arc gently around the subject",
    "crane": "Lift the camera smoothly",
    "push": "Ease the camera forward",
    "pull": "Ease the camera back",
}
ACTIONS = {
    "walk": "walks",
    "run": "runs",
    "nod": "nods",
    "bow": "bows",
    "reach": "reaches out",
    "wave": "waves a hand",
    "hover": "hovers with a small vertical sway",
    "launch": "accelerates",
    "spin": "turns through one full rotation",
    "bounce": "bounces rhythmically",
    "capture": "moves with the indicated rhythm",
}


def measure(path):
    """Estimate the motion envelope, including camera travel. No pixels leave this step."""
    import numpy as np
    from . import cut

    ff = cut.find_ffmpeg()
    if not ff:
        raise ValueError("Install FFmpeg to read motion guides.")
    try:
        data = subprocess.run(
            [
                ff,
                "-v",
                "error",
                "-nostdin",
                "-i",
                str(path),
                "-an",
                "-vf",
                "fps=12,scale=128:72:flags=area,format=gray",
                "-frames:v",
                "360",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            capture_output=True,
            check=True,
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError("Cannot measure the guide. Render the motion again.") from e
    if len(data) < 9216 or len(data) % 9216:
        raise ValueError("The guide has no readable frames.")
    frames = np.frombuffer(data, dtype=np.uint8).reshape(-1, 72, 128)
    diff = np.abs(np.diff(frames.astype(np.int16), axis=0))
    strength = np.maximum(diff - 5, 0)
    return dict(envelope(strength), halves=[envelope(strength[:, :, :64]), envelope(strength[:, :, 64:])])


def envelope(strength):
    import numpy as np

    energy = strength.mean(axis=(1, 2))
    if not len(energy) or energy.max() < 0.015:
        return {"rhythm": "still"}
    # Ignore codec noise and avoid inventing a peak during uniform travel.
    smooth = np.convolve(energy, [0.25, 0.5, 0.25], "full")[1:-1]
    if smooth.max() < 1.45 * smooth.mean():
        return {"rhythm": "even"}
    cumulative = smooth.cumsum()
    start, end = [
        round((int(np.searchsorted(cumulative, cumulative[-1] * q)) + 1) / 12, 2) for q in (0.1, 0.9)
    ]
    return dict(rhythm="accent", start=start, peak=round((int(smooth.argmax()) + 1) / 12, 2), end=end)


def direction(delta, angle):
    x, y, z = delta
    side = x * math.cos(angle) + y * math.sin(angle)
    depth = y * math.cos(angle) - x * math.sin(angle)
    words = []
    threshold = max(0.01, math.hypot(x, y, z) * 0.35)
    if abs(side) > threshold:
        words.append("rightward" if side > 0 else "leftward")
    if abs(depth) > threshold:
        words.append("away from camera" if depth > 0 else "toward camera")
    if abs(z) > threshold:
        words.append("upward" if z > 0 else "downward")
    return " and ".join(words)


def cast_names(p, sh):
    # Match the shot's Library people to the original source images, independent of screen order.
    names = {}
    for use in sh.get("uses", []):
        item = p.get("library", {}).get(use["item"], {})
        if item.get("kind") == "person" and item.get("name"):
            for v in item.get("versions", []):
                if v.get("sha256"):
                    names[v["sha256"]] = item["name"]
    return names


def cues(scene, timing, names=None):
    """Whitelist movement only. Never copy free text, wardrobe, materials, lens or lighting."""
    angle = math.radians(scene.get("angle", scene.get("azimuth", 0)))
    beats = [CAMERA[scene["camera"]]]
    if "actors" in scene:
        actors = sorted(
            scene["actors"], key=lambda a: a["start"][0] * math.cos(angle) + a["start"][1] * math.sin(angle)
        )
        # The Blender worker centres these two stationary full-body performers around x=0 on screen.
        split = (
            len(actors) == 2
            and scene["camera"] == "locked"
            and scene["angle"] == 0
            and actors[0]["start"][0] < actors[1]["start"][0]
            and actors[0]["start"][1] == actors[1]["start"][1]
            and all(
                a.get("character")
                and a["character"][0].get("framing") == "body"
                and a["character"][0].get("source", "none") != "none"
                and a["start"] == a["end"]
                for a in actors
            )
            and len(timing.get("halves", [])) == 2
        )
        for i, a in enumerate(actors):
            who = (
                "The subject"
                if len(actors) == 1
                else (
                    ["The subject on the left", "The subject on the right"][i]
                    if len(actors) == 2
                    else f"Subject {i + 1} from the left"
                )
            )
            if a.get("character") and names:
                who = names.get(a["character"][0].get("source"), who)
            travel = direction([v - u for u, v in zip(a["start"], a["end"])], angle)
            action = ACTIONS.get(a["motion"])
            if action or travel:
                local = timing["halves"][i] if split else {}
                accent = (
                    f"with the main accent near {local['peak']:g}s"
                    if local.get("rhythm") == "accent"
                    else ""
                )
                beats.append(" ".join(filter(None, [who, action or "moves", travel, accent])))
    else:
        beats.append(
            {"calm": "Gentle ripples", "rolling": "Rolling waves", "surge": "Water surges and recedes"}[
                scene["water"]
            ]
        )
        travel = direction([0, scene["end_y"] - scene["start_y"], 0], angle)
        if scene["subject"] == "sailboat":
            beats.append("The subject bobs and tilts with each wave")
        if travel and scene["subject"] != "landscape":
            beats.append("The subject travels " + travel)
        if scene["gate"] == "opening":
            beats.append("The gate swings open")
    if "actors" in scene and split and any(x["rhythm"] == "accent" for x in timing["halves"]):
        return ". ".join(beats) + "."
    if timing["rhythm"] == "accent":
        beats.append(f"Motion is strongest near {timing['peak']:g}s")
    elif timing["rhythm"] == "even":
        beats.append("Maintain an even pace")
    else:
        beats.append("Keep movement subtle")
    return ". ".join(beats) + "."


def active(sh):
    return next((g for g in sh.get("motion_guides", []) if g["n"] == sh.get("motion_id")), None)


def summary(g):
    return {k: g[k] for k in ("n", "engine", "sha256", "frames", "timing", "cue")}


def save(root, p, sid, path, engine, scene, frames, timing, assets=None):
    from . import project as P

    sh = p["shots"][sid]
    guides = sh.setdefault("motion_guides", [])
    n = max((g["n"] for g in guides), default=0) + 1
    file, n = P._store(root, p, str(path), f"motion/{sid}", f"{sid}_motion", n)
    g = dict(
        n=n,
        file=file,
        engine=engine,
        sha256=P.sha256_file(path),
        scene=scene,
        frames=frames,
        timing=timing,
        cue=cues(scene, timing, cast_names(p, sh)),
        assets=assets or {},
    )
    guides.append(g)
    sh["motion_id"] = n
    return g


def select(root, body):
    from . import runs, tide_render as T, visual_refs as VR

    name, sid = body["name"], body["id"]

    def change(p):
        T.check(p, body)
        runs.not_while_making(root, name)
        sh = p["shots"][sid]
        n = body["guide"]
        if n is None:
            sh.pop("motion_id", None)
            return {"guide": None}
        frames = T.timing(p, sid)["frames"]
        if body.get("legacy"):
            t = next((x for x in sh["takes"] if x["n"] == n and x.get("status") != "rejected"), None)
            meta = (t or {}).get("provenance") or {}
            if meta.get("engine") not in ("Blender Stage", T.ENGINE) or t.get("frames") != frames:
                raise ValueError("Choose a 3D take matching this shot's duration.")
            path = VR.verified(root, name, t)
            g = save(
                root, p, sid, path, meta["engine"], meta["scene"], frames, measure(path), meta.get("assets")
            )
        else:
            g = next((x for x in sh.get("motion_guides", []) if x["n"] == n), None)
            if not g or g["frames"] != frames:
                raise ValueError("Choose a guide matching this shot's duration.")
            VR.verified(root, name, g)
            sh["motion_id"] = n
        return {"guide": summary(g)}

    return runs.change(root, name, change)
