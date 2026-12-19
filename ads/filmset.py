"""An approved location is the common plate. Looks are draft siblings, crops belong to shots."""
import base64
import io
import os
import tempfile

from . import blocking as BL, links as LK, project as PR, runs as RUNS, set_depth, set_surfaces

LIMITS = {"exposure": (-100, 100), "warmth": (-100, 100), "mist": (0, 100),
          "rain": (0, 100), "wind": (-100, 100)}
LAMP = {"x": (0, 100), "y": (0, 100), "power": (0, 100), "radius": (5, 100)}


def _values(raw, limits):
    if not isinstance(raw, dict):
        raise ValueError("Missing set settings.")
    for key, (low, high) in limits.items():
        if type(raw.get(key)) is not int or not low <= raw[key] <= high:
            raise ValueError(f"Check the set setting for {key}.")
    return {k: raw[k] for k in limits}


def settings(raw):
    out = _values(raw, LIMITS)
    out.update({key: _values(raw.get(key), LAMP) for key in ("warm", "cool")})
    if "depth" in raw:
        out["depth"] = set_depth.settings(raw["depth"])
    return out


def _source(p, b):
    it = p["library"].get(b.get("id"))
    if not it or it["kind"] != "place":
        raise ValueError("Choose a location in the Library.")
    v = next((v for v in it["versions"] if v["n"] == it.get("approved") and v.get("file")), None)
    if not v or not v.get("sha256") or v["sha256"] != b.get("sha"):
        raise ValueError("The approved location changed. Reopen Set Studio.")
    if LK.item_state(p, it["id"])["state"] != "approved":
        raise ValueError("Review this location against its original before using it again.")
    return it, v


def _words(s):
    parts = []
    if s["exposure"]:
        parts.append("lower exposure" if s["exposure"] < 0 else "brighter exposure")
    if s["warmth"]:
        parts.append("warmer tones" if s["warmth"] > 0 else "cooler tones")
    for key in ("warm", "cool"):
        if s[key]["power"]:
            where = "left" if s[key]["x"] < 35 else "right" if s[key]["x"] > 65 else "centre"
            parts.append(f"{key} light at the {where}")
    if s["mist"]:
        parts.append("thick mist" if s["mist"] > 60 else "soft mist")
    if s["rain"]:
        parts.append("heavy rain" if s["rain"] > 60 else "falling rain")
    if not parts:
        raise ValueError("Adjust the light or weather before saving a look.")
    return ", ".join(parts)


def save(root, b):
    """Canvas draws the same layers at source resolution. Only accept one still of that size."""
    from PIL import Image
    from .api import media_path
    name = b["name"]
    src, v = _source(PR.load(root, name), b)
    label = " ".join(str(b.get("label") or "").split())
    if not label or len(label) > 40:
        raise ValueError("Name the look in 40 characters or fewer.")
    s = settings(b.get("settings"))
    if "depth" in s:
        set_depth.verify(root, name, v["sha256"], s["depth"])
        if "surfaces" in b["settings"]["depth"]:
            s["depth"]["surfaces"] = set_surfaces.settings(root,name,v["sha256"],b["settings"]["depth"]["surfaces"])
    words = _words(s)
    data = b.get("png")
    if not isinstance(data, str) or len(data) > RUNS.UPLOAD_MAX * 4 // 3 + 4:
        raise ValueError("Use a picture under 40 MB.")
    raw = base64.b64decode(data, validate=True)
    if len(raw) > RUNS.UPLOAD_MAX:
        raise ValueError("The set picture exceeds 40 MB.")
    if PR.sha256_file(media_path(root, name, v["file"])) != v["sha256"]:
        raise ValueError("The source file changed outside Studio. Check its Library picture.")
    with tempfile.TemporaryDirectory(dir=RUNS._work(root, name)) as td:
        tmp = os.path.join(td, "look.png")
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as im:
            if im.size != (v["width"], v["height"]) or im.width * im.height > 24000000 or im.is_animated:
                raise ValueError("Save the whole location at its original size.")
            im.convert("RGB").save(tmp, compress_level=2)

        def add(p):
            item, source = _source(p, b)
            if (item.get("base"), source["n"]) != (src.get("base"), v["n"]):
                raise ValueError("The location changed. Reopen Set Studio.")
            if (source.get("provenance") or {}).get("recipe") == "set_look":
                raise ValueError("Reopen the original location to avoid applying effects twice.")
            dst = PR.add_follower(p, item["id"], label, words)
            dst["light_here"] = words
            if item.get("view"):
                dst["view"] = item["view"]
            if item.get("base"):
                dst["description"] = PR.place_text(p, item).rstrip(". ") + ". " + words + "."
            provenance = {"recipe": "set_look", "plate": item["id"], "version": source["n"], "settings": s, "renderer": 1}
            if "depth" in s:
                provenance.update(renderer=2, depth_revision=set_depth.REVISION, depth_format=set_depth.FORMAT)
                if "surfaces" in s["depth"]:
                    provenance.update(renderer=3, surface_models=set_surfaces.VERSIONS, surface_format=set_surfaces.FORMAT)
            draft = PR.add_version(root, p, dst["id"], tmp, "set", provenance=provenance)
            draft["inputs"] = {"items": {item["id"]: source["sha256"]}}
            return {"item": dst["id"], "version": draft["n"]}
        return RUNS.change(root, name, add)


def frame_info(p, b):
    it, _ = _source(p, b)
    sh = p["shots"].get(b.get("shot"))
    if not sh or not any(u.get("role") == "place" and u["item"] == it["id"] for u in sh["uses"]):
        raise ValueError("The shot uses a different set. Reopen it from the Board.")
    block = sh.get("blocking") or BL.auto(p, sh["id"])
    if not block.get("frame") and BL.frame_items(p, sh["id"]):
        raise ValueError("This detail shot uses subject references without a location crop. Use Blocking to adjust the subjects.")
    return {"ratio": BL.frame_ratio(p, sh["id"]), "blocking": sh.get("blocking"), "proposal": block}


def frame(p, b):
    info = frame_info(p, b)
    if info["blocking"] != b.get("previous") or info["ratio"] != b.get("ratio"):
        raise ValueError("The framing changed. Reopen the shot before saving.")
    sh = p["shots"][b["shot"]]
    block = dict(info["proposal"])
    crop = b.get("frame")
    if not isinstance(crop, list) or len(crop) != 4 or any(type(x) not in (int, float) or not 0 <= x <= 1 for x in crop):
        raise ValueError("Choose a frame inside the location.")
    block["frame"] = crop
    return {"blocking": BL.set_blocking(p, sh["id"], block)}
