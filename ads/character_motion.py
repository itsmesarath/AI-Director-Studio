"""Read numeric Generic/Blender BVH motion. Project paths never enter the BVH parser."""

import base64
import hashlib
import math
import re
from pathlib import Path
from . import project as P, tide_render as T

MAX_BYTES = 16 * 1024 * 1024
BODY = {
    "Hips": None,
    "Spine": "Hips",
    "Spine1": "Spine",
    "Spine2": "Spine1",
    "Neck": "Spine2",
    "Head": "Neck",
}
for side in ("Left", "Right"):
    for chain in (
        ("Hips", "UpLeg", "Leg", "Foot", "ToeBase"),
        ("Spine2", "Shoulder", "Arm", "ForeArm", "Hand"),
    ):
        parent = chain[0]
        for joint in chain[1:]:
            BODY[side + joint] = parent
            parent = side + joint


def parse(raw):
    """Check hierarchy, axes, duration and finite values before starting Blender."""
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Choose a BVH up to 16 MiB.")
    try:
        lines = iter(l.strip() for l in raw.decode("ascii").splitlines() if l.strip())
        if next(lines) != "HIERARCHY":
            raise ValueError

        def values(row, count):
            fields = row.split()
            if len(fields) != count:
                raise ValueError
            result = list(map(float, fields))
            if not all(math.isfinite(x) and abs(x) < 100000 for x in result):
                raise ValueError
            return result

        joints = {}
        width = 0

        def joint(line, parent, depth):
            nonlocal width
            if depth > 20 or len(joints) >= 96 or next(lines) != "{":
                raise ValueError
            offset = next(lines).split(maxsplit=1)
            if offset[0] != "OFFSET":
                raise ValueError
            xyz = values(offset[1], 3)
            if line == "End Site":
                if next(lines) != "}":
                    raise ValueError
                return
            prefix, name = line.split()
            name = name.split(":")[-1]
            if (
                prefix != ("JOINT" if parent else "ROOT")
                or name in joints
                or not re.fullmatch(r"[a-zA-Z0-9_]{1,60}", name)
            ):
                raise ValueError
            ch = next(lines).split()
            num = 3 if parent else 6
            if ch[:2] != ["CHANNELS", str(num)] or len(ch) != num + 2:
                raise ValueError
            if not parent and ch[2:5] != ["Xposition", "Yposition", "Zposition"]:
                raise ValueError
            if sorted(ch[-3:]) != ["Xrotation", "Yrotation", "Zrotation"]:
                raise ValueError
            width += num
            joints[name] = (width - 3, "".join(k[0] for k in ch[-3:]), xyz, parent)
            while (child := next(lines)) != "}":
                joint(child, name, depth + 1)

        joint(next(lines), None, 0)
        if any(k not in joints or joints[k][3] != parent for k, parent in BODY.items()):
            raise ValueError(
                "Select RGB MoCap’s Generic / Blender BVH with a Hips root and the full body hierarchy."
            )
        if next(lines) != "MOTION":
            raise ValueError
        frames = int(re.fullmatch(r"Frames:\s*(\d+)", next(lines))[1])
        dt = float(re.fullmatch(r"Frame Time:\s*([0-9.eE+-]+)", next(lines))[1])
        if not 1 <= frames <= 7200 or not 1 / 241 <= dt <= 1:
            raise ValueError
        data = [values(next(lines), width) for _ in range(frames)]
        if next(lines, None) is not None:
            raise ValueError
        return dict(joints={k: joints[k] for k in BODY}, dt=dt, rows=data)
    except (ValueError, TypeError, StopIteration, IndexError) as e:
        if str(e).startswith("Select RGB"):
            raise
        raise ValueError(
            "Invalid BVH. Export Generic / Blender at 1–240 fps, up to 7,200 frames."
        ) from None


def directory(root, p):
    base = Path(P.folder(root, p["name"])).resolve()
    d = base / "media" / "motions"
    if d.resolve() != d:
        raise ValueError("Use the project's own motion folder.")
    return d


def library(root, p):
    d = directory(root, p)
    return sorted(
        f.stem
        for f in d.glob("*.bvh")
        if f.is_file()
        and f.resolve().parent == d
        and re.fullmatch(r"[a-zA-Z0-9_-]{1,40}_[0-9a-f]{16}", f.stem)
        and f.stat().st_size <= MAX_BYTES
    )[:50]


def upload(root, p, b):
    if (
        b.get("confirm") != "IMPORT_MOTION"
        or not isinstance(b.get("data"), str)
        or len(b["data"]) > MAX_BYTES * 1.35
    ):
        raise ValueError("Confirm a BVH up to 16 MiB.")
    raw = base64.b64decode(b["data"], validate=True)
    parsed = parse(raw)
    label = re.sub("[^A-Za-z0-9_-]", "_", str(b.get("label") or "take")[:40])
    stem = label + "_" + hashlib.sha256(raw).hexdigest()[:16]
    with P.locked(root, p["name"]):
        T.check(P.load(root, p["name"]), b)
        d = directory(root, p)
        d.mkdir(exist_ok=True)
        dst = d / (stem + ".bvh")
        if not dst.exists():
            if len(library(root, p)) >= 50:
                raise ValueError("Motion library is full.")
            with dst.open("xb") as f:
                f.write(raw)
    return dict(motion=stem, frames=len(parsed["rows"]), fps=round(1 / parsed["dt"], 3))


def stage(root, p, ref):
    if ref not in library(root, p):
        raise ValueError("Import the selected motion again.")
    raw = (directory(root, p) / (ref + ".bvh")).read_bytes()
    if not ref.endswith("_" + hashlib.sha256(raw).hexdigest()[:16]):
        raise ValueError("Motion file changed. Import it again.")
    return parse(raw)
