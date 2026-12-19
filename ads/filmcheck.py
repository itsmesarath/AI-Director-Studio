"""On-demand checks of kept takes. One shot per request so a scan can stop between clips."""
import subprocess

import numpy as np

from . import colour as COL
from . import cut as CUT
from . import project as PR
from . import takecheck as TC


def edges(root, name, take, span):
    """Sample the two frames used by Cut, including a weather pass if kept, before colour matching."""
    path = TC._media_file(root, name, take["file"])
    ff = CUT.find_ffmpeg()
    if not ff or not path or not path.lower().endswith(CUT.VIDEO_EXT):
        return None
    a, b = span["in_f"], span["out_f"] - 1
    if a < 0 or b < a:
        return None
    # ffmpeg's frame counter honours trims without assuming constant keyframe spacing.
    count = 1 if a == b else 2
    vf = f"select='eq(n,{a})+eq(n,{b})',scale=64:64:flags=area,format=rgb24"
    try:
        proc = CUT._run([ff, "-nostdin", "-v", "error", "-i", path, "-an", "-vf", vf,
                         "-fps_mode", "passthrough", "-frames:v", str(count), "-f", "rawvideo", "pipe:1"], timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode or len(proc.stdout) != count * 64 * 64 * 3:
        return None
    rgb = np.frombuffer(proc.stdout, dtype=np.uint8).reshape(count, 64, 64, 3)
    return {"first": COL.lab_mean(rgb[0]), "last": COL.lab_mean(rgb[-1]), "frames": [a, b]}


def inspect(root, name, sid, rev):
    p = PR.load(root, name)
    if str(p["rev"]) != str(rev):
        raise PR.Conflict("The cut changed. Refresh the project and run the check again.")
    t = CUT.kept(p, sid)
    if not t:
        raise ValueError("This shot no longer has a kept take.")
    report = TC.check(root, name, sid, t["n"], categories=True)
    report["edges"] = edges(root, name, t, CUT.span(p, sid))
    if PR.load(root, name)["rev"] != p["rev"]:
        raise PR.Conflict("The cut changed. Refresh the project and run the check again.")
    return {"check": report, "limits": {"light": TC.LIGHT_STEP, "colour": TC.COLOUR_STEP}}

