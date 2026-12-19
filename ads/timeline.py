"""Non-destructive, frame-based edits and soundtrack envelopes."""
import functools
import math
import subprocess

from . import project as PR


def camera(raw):
    move = raw.get("move", "locked")
    dip = raw.get("dip", "cut")
    if move not in ("locked", "push", "pull", "left", "right", "up", "down"):
        raise ValueError("Unknown camera movement.")
    if dip not in ("cut", "black", "white"):
        raise ValueError("Unknown transition.")
    fx = dict(move=move, dip=dip)
    for k, default, low, high in (("amount", 12, 1, 40), ("x", 50, 0, 100),
                                  ("y", 50, 0, 100), ("span", 8, 2, 24)):
        n = raw.get(k, default)
        if type(n) is not int or not low <= n <= high:
            raise ValueError(f"{k} must be a whole number from {low} to {high}.")
        fx[k] = n
    return fx


def edit(p, b):
    from . import cut as C
    if p["rev"] != b.get("rev") or p["created"] != b.get("created"):
        raise PR.Conflict("The timeline changed. Refresh the cut first.")
    if "vfx" in b:
        from . import vfx
        return vfx.edit(p,b)
    if "grade" in b or "restore" in b:
        from . import grading
        return grading.apply(p, b)
    if "lane" in b:
        lane = next((l for l in C.lanes(p) if l["n"] == b["lane"]), None)
        if not lane:
            raise ValueError("This sound lane no longer exists.")
        undo = {"lane": lane["n"], "start_s": lane["start_s"]}
        if "frame" in b:
            frame = b["frame"]
            if type(frame) is not int or not 0 <= frame < C.edit_list(p)["frames"]:
                raise ValueError("Place the sound inside the cut.")
            start = frame / C.FPS
        else:
            start = float(b["start_s"])
            if not math.isfinite(start):
                raise ValueError("Choose a valid start time.")
        C.set_lane(p, b["lane"], start_s=start)
    else:
        sid = b["id"]
        if not C.kept(p, sid):
            raise ValueError("Keep a clip before editing it.")
        if "camera" in b:
            undo = {"id": sid, "camera": p["shots"][sid].get("camera_fx", {})}
            fx = camera(b["camera"])
            if fx["move"] == "locked" and fx["dip"] == "cut":
                p["shots"][sid].pop("camera_fx", None)
            else:
                p["shots"][sid]["camera_fx"] = fx
        elif "target" in b:
            undo = {"id": sid, "target": b["target"]}
            order = PR.film_order(p)
            delta = order.index(b["target"]) - order.index(sid)
            for _ in range(abs(delta)):
                PR.storyboard_edit(p, sid, step=1 if delta > 0 else -1)
        else:
            trim = p["shots"][sid].get("trim") or {}
            undo = {"id": sid}
            if trim.get("take") == C.kept(p, sid)["n"]:
                undo.update({"in": trim["in"], "out": trim["out"]})
            span = C.set_trim(p, sid, b.get("in"), b.get("out"))
            return {"saved": True, "undo": undo, "span": span}
    return {"saved": True, "undo": undo}


def filters(clips, i, w, h, fps):
    c = clips[i]
    n = c["frames"]
    fx = camera(c.get("camera_fx", {}))
    move = fx["move"]
    chain = ""
    if move != "locked":
        t = f"(on/{max(1, n-1)})"
        ease = f"({t}*{t}*(3-2*{t}))"
        progress = {"push": ease, "pull": f"(1-{ease})"}.get(move, "1")
        x = {"left": f"(1-{ease})", "right": ease}.get(move, fx["x"]/100)
        y = {"up": f"(1-{ease})", "down": ease}.get(move, fx["y"]/100)
        chain = (f",format=yuv444p,scale={2*w}:{2*h}:flags=bilinear,"
                 f"zoompan=z='1+{fx['amount']/100}*{progress}':x='(iw-iw/zoom)*{x}':"
                 f"y='(ih-ih/zoom)*{y}':d=1:s={w}x{h}:fps={fps},setsar=1,format=yuv420p")
    for direction, j in (("in", i), ("out", i+1)):
        if not 0 < j < len(clips) or clips[j-1].get("still") or clips[j].get("still"):
            continue
        transition = camera(clips[j].get("camera_fx", {}))
        length = min(transition["span"], clips[j-1]["frames"]//2, clips[j]["frames"]//2)
        if length >= 2 and transition["dip"] != "cut":
            start = 0 if direction == "in" else n-length
            chain += f",fade=t={direction}:s={start}:n={length-1}:color={transition['dip']}"
    return chain


@functools.lru_cache(maxsize=128)
def envelope(ff, path, stamp, start, duration):
    import numpy as np
    # Limit each decode and keep the response small even for a long music bed.
    samples = subprocess.run([ff, "-v", "error", "-ss", str(start), "-i", path,
                              "-t", str(min(duration, 3600)), "-vn", "-ac", "1",
                              "-ar", "4000", "-f", "s16le", "pipe:1"],
                             capture_output=True, timeout=30, check=True).stdout
    a = np.abs(np.frombuffer(samples, dtype="<i2").astype(np.int32))
    if not a.size:
        return []
    width = max(40, (len(a)+4095)//4096)
    return (np.maximum.reduceat(a, np.arange(0, len(a), width))//128).tolist()


def waves(root, name):
    from . import api, cut as C
    from pathlib import Path
    p = PR.load(root, name)
    ff = C.find_ffmpeg()
    result = {}
    if ff:
        el = C.edit_list(p)
        items = [(c["shot"], c["file"], c["in_f"]/C.FPS, c["frames"]/C.FPS)
                 for c in el["clips"] if c["audio"]]
        items.extend((f"lane{l['n']}", l["file"], 0, l.get("seconds") or el["seconds"])
                     for l in C.lanes(p))
        for key, rel, start, duration in items:
            try:
                path = Path(api.media_path(root, name, rel))
                result[key] = envelope(ff, str(path), path.stat().st_mtime_ns, start, duration)
            except (OSError, ValueError, subprocess.SubprocessError):
                continue
    return {"waves": result, "rev": p["rev"]}
