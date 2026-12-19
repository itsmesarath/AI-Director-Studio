"""Store each unique display-referred 17³ RGB look once per edit."""
import base64
import hashlib
import json
from pathlib import Path

SIZE = 17
LIMITS = {"mix": (0, 100), "ev": (-20, 20), "contrast": (-100, 100),
          "sat": (-100, 100), "warmth": (-100, 100), "tint": (-100, 100),
          "shadows": (-100, 100), "lights": (-100, 100)}
LOOKS = ("clean", "amber", "coast", "print", "silver", "night", "custom")


def table(encoded):
    if not isinstance(encoded, str) or len(encoded) != SIZE**3 * 4:
        raise ValueError("Expected a 17-point RGB LUT.")
    return base64.b64decode(encoded, validate=True)


def validate(g):
    if not isinstance(g, dict) or g.get("look") not in LOOKS:
        raise ValueError("Choose a grading preset.")
    out = {"look": g["look"], "lut": g.get("lut")}
    table(out["lut"])
    if out["look"] == "custom":
        table(g.get("source"))
        out.update(source=g["source"], title=str(g.get("title", "Imported"))[:80])
    for key, (lo, hi) in LIMITS.items():
        v = g.get(key, 100 if key == "mix" else 0)
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError(f"{key} must be an integer between {lo} and {hi}.")
        out[key] = v
    return out


def apply(p, b):
    from . import cut as C
    cut = p.setdefault("cut", {})
    grades = cut.get("grades", {})
    refs = dict(grades.get("refs", {}))
    looks = dict(grades.get("looks", {}))
    sid = b["id"]
    shots = p["shots"]
    if not C.kept(p, sid):
        raise ValueError("Select a kept clip to grade.")
    if "restore" in b:
        changes = b["restore"]["refs"]
        incoming = b["restore"]["looks"]
    else:
        scope = b.get("scope", "clip")
        if scope not in ("clip", "scene", "film"):
            raise ValueError("Choose a clip, scene or film.")
        ids = [c["shot"] for c in C.edit_list(p)["clips"] if scope == "film"
               or c["shot"] == sid or (scope == "scene" and c["scene"] == shots[sid]["scene"])]
        changes = {s: "new" if b["grade"] is not None else None for s in ids}
        incoming = {"new": b["grade"]}
    before = {s: refs.get(s) for s in changes}
    undo = {"id": sid, "restore": {"refs": before,
            "looks": {k: looks[k] for k in set(before.values()) if k}}}
    keys = {}
    for s, key in changes.items():
        if s not in shots:
            raise ValueError("A graded shot has changed.")
        if key is None:
            refs.pop(s, None)
            continue
        if key not in keys:
            look = validate(incoming[key])
            digest = hashlib.sha256(json.dumps(look, sort_keys=True).encode()).hexdigest()
            keys[key] = digest
            looks[digest] = look
        refs[s] = keys[key]
    if refs:
        cut["grades"] = {"refs": refs, "looks": {k: looks[k] for k in set(refs.values())}}
    else:
        cut.pop("grades", None)
    return {"saved": True, "undo": undo}


def filters(p, folder, base, graph_dir, clips):
    grades = p.get("cut", {}).get("grades", {})
    result, files = {}, {}
    for clip in clips:
        sid = clip["shot"]
        key = grades.get("refs", {}).get(sid)
        if not key:
            continue
        if key not in files:
            data = table(grades["looks"][key]["lut"])
            rel = f"{graph_dir}/grade_{hashlib.sha256(data).hexdigest()[:24]}.cube"
            rows = [" ".join(f"{n / 255:.8f}" for n in data[i:i+3]) for i in range(0, len(data), 3)]
            (Path(folder)/rel).write_text(f"LUT_3D_SIZE {SIZE}\n" + "\n".join(rows)+"\n", encoding="ascii")
            path = (Path(base)/rel).as_posix()
            if "'" in path:
                raise ValueError("Use a shorter project path for LUT export.")
            files[key] = "lut3d=file='" + path.replace(":", "\\:") + "':interp=trilinear"
        result[sid] = files[key]
    return result
