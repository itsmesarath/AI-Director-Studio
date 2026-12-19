"""Neural silhouette fitting for approved views of a single Library person."""

import base64
import hashlib
import io
from statistics import median
from PIL import Image, ImageOps
from . import links, sequence as SQ, visual_refs as VR, vision26


def sources(p, key):
    from .character_identity import active

    item = p["library"][key]
    base = SQ.approved(item)
    if not base:
        return {}
    out = {}
    sheet = links.sheet_item(p, key)
    v = SQ.approved(sheet) if sheet else None
    if (
        v
        and v.get("status") == "approved"
        and ((v.get("inputs") or {}).get("items") or {}).get(key) == base["sha256"]
    ):
        out["sheet"] = v
    for kind in ("front", "back", "profile", "neutral"):
        v = active(item, kind)
        # Character Identity stores its approval on the view bank. active() also
        # verifies the current parent version and digest. A crop is not a new angle.
        if v and not v.get("region"):
            out[kind] = v
    return out


BOX = dict(type="array", items=dict(type="integer", minimum=0, maximum=1000), minItems=4, maxItems=4)
ANGLES = ("front", "back", "profile", "portrait")


def panels(path, visual):
    props = {key: BOX for key in ANGLES}
    schema = dict(type="object", properties=props, required=list(props), additionalProperties=False)
    prompt = """You locate separate drawings on a character turnaround sheet. Respond with tight bounding boxes in [left,top,right,bottom] order, all coordinates normalized from 0 to 1000. Include head, hands and feet within the box for each full-length figure. front means full body facing us. back means a full body facing away with no face visible. profile means full body strictly side-on, only one eye. portrait is the separate large head detail, hair through chin only. For each missing view use exactly [0,0,0,0]. Do not reuse the same drawing for two views. Ignore writing."""
    v = visual(
        prompt,
        "Locate each view. Absent angles must have zero boxes.",
        schema,
        [vision26.preview(path, 1050)],
    )
    return v[0] if isinstance(v, tuple) else v


def signature(views):
    return (
        hashlib.sha256(
            "|".join(f"{label}:{v['sha256']}" for label, v in sorted(views.items())).encode()
        ).hexdigest()
        if views
        else "none"
    )


def valid_regions(data):
    out = {}
    if not isinstance(data, dict):
        return out
    for label in ANGLES:
        box = data.get(label)
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(type(v) is int and 0 <= v <= 1000 for v in box)
        ):
            continue
        x, y, r, b = box
        if r - x < 28 or b - y < 75:
            continue
        for X, Y, R, B in out.values():
            shared = max(0, min(r, R) - max(x, X)) * max(0, min(b, B) - max(y, Y))
            if shared > 0.4 * min((r - x) * (b - y), (R - X) * (B - Y)):
                break
        else:
            out[label] = box
    return out


def measure(mask, box):
    left, top, right, base = [round(v * d / 1000) for v, d in zip(box, mask.size * 2)]
    cut = mask.crop((left, top, right, base))
    bounds = cut.getbbox()
    if not bounds or bounds[3] - bounds[1] < 0.53 * cut.height or bounds[2] - bounds[0] < 0.19 * cut.width:
        raise ValueError(
            "The segmented view is incomplete. Check the character sheet or select Single view."
        )
    cut = cut.crop(bounds)
    if not 0.11 < cut.histogram()[255] / (cut.width * cut.height) < 0.97:
        raise ValueError("Unclear silhouette. Approve an isolated full-length view or select Single view.")
    widths = []
    for i in range(100):
        row = cut.crop(
            (0, int(cut.height * i / 100), cut.width, int(cut.height * (i + 1) / 100) + 1)
        ).getbbox()
        widths.append((row[2] - row[0]) / cut.height if row else 0)
    return dict(widths=widths, rect=[left + bounds[0], top + bounds[1], left + bounds[2], top + bounds[3]])


def clamp(x, lo=0.85, hi=1.15):
    return round(min(hi, max(lo, x)), 3)


def geometry(h, measurements, ratio):
    # Horizontal slices are normalized to standing height. Measure the envelope above
    # the elbows, then center the waist to avoid transferring the pose of the arms.
    faces = [measurements[k]["widths"] for k in ("front", "back") if k in measurements]
    if not faces or not ("back" in measurements or "profile" in measurements):
        raise ValueError("Approve a rear or side view and a front view, or use Single view.")

    def band(profile, y):
        return median(profile[max(0, y - 2) : y + 3])

    head = round(max(0.1, min(0.29, ratio or 0.19)) * 100)
    sizes = [band(f, head // 2) for f in faces]
    if min(sizes) <= 0.035 or max(sizes) > min(sizes) * 1.6:
        raise ValueError("The views disagree on head proportions. Review the sheet or use Single view.")
    width = median(sizes)
    h["faceWidth"] = clamp(0.45 * h["faceWidth"] + 0.55 * width / (head * 0.008), 0.84, 1.13)
    # Anchor shirt widths to the average shoulder span. Rear silhouette controls
    # the rear half independently. A profile controls front-to-back depth.
    levels = [head + int((49 - head) * k) for k in (0.19, 0.39, 0.62, 0.85)]

    def envelope(f):
        scale = band(f, levels[0])
        if scale < 0.08:
            raise ValueError("The shoulders are obscured. Review the selected view.")
        return [clamp(band(f, z) / scale / (1 + 0.08 * i), 0.9, 1.1) for i, z in enumerate(levels)]

    span = median(band(f, levels[0]) for f in faces)
    h["shoulders"] = clamp(1 + 0.6 * (span / (0.21 + 0.53 * head / 100) - 1), 0.9, 1.1)
    h["frontFit"] = envelope(faces[0])
    h["rearFit"] = envelope(faces[-1])
    if "portrait" in measurements:
        f = measurements["portrait"]["widths"]
        h["jaw"] = clamp(0.98 * (band(f, 63) + 0.01) / (band(f, 42) + 0.01), 0.9, 1.06)
    if "profile" in measurements:
        f = measurements["profile"]["widths"]
        h["depth"] = clamp(median(band(f, z) for z in levels) / (0.65 * span), 0.86, 1.19)
    return h


def back_details(h, path, mask, rect):
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src).convert("RGB").resize(mask.size)
    x, y, r, b = rect
    w = r - x
    ht = b - y

    def rgb(key):
        return tuple(bytes.fromhex(h[key][1:]))

    # Identify the visible extent of the hair and any matching backpack color
    # strictly inside the rear silhouette. A strap alone cannot create a bag.
    hair, trim = rgb("hair"), rgb("trim")

    def near(px, ref):
        return sum((c - d) ** 2 for c, d in zip(px, ref)) < 78**2

    rows = []
    hair_rows = []
    for i in range(55):
        py = y + int(ht * i / 100)
        line = [im.getpixel((u, py)) for u in range(x + w // 4, r - w // 4) if mask.getpixel((u, py))]
        if not line:
            continue
        if i < 32 and sum(near(c, hair) for c in line) > 0.6 * len(line):
            hair_rows.append(i)
        if i > 23 and sum(near(c, trim) for c in line) > 0.27 * len(line):
            rows.append(i)
    if hair_rows:
        h["nape"] = clamp((max(hair_rows) + 1) / max(10, (h["headScale"] - 0.28) * 100 / 2.32), 0.68, 1.22)
    if h["bag"] == "backpack" and len(rows) >= 6:
        h["packScale"] = clamp(len(rows) / 18, 0.76, 1.14)


def fuse(root, p, key, design, report, views, visual, runner):
    paths, regions = [], []
    direct = {("portrait" if k == "neutral" else k): v for k, v in views.items() if k != "sheet"}
    if "sheet" in views:
        path = VR.verified(root, p["name"], views["sheet"])
        boxes = {k: b for k, b in valid_regions(panels(path, visual)).items() if k not in direct}
        if boxes:
            paths.append(path)
            regions.append(boxes)
    if "front" not in direct and not any("front" in r for r in regions):
        if not report.get("headFraction"):
            raise ValueError("Approve a full-length front view for multi-view reconstruction.")
        direct["front"] = SQ.approved(p["library"][key])
    for label, v in direct.items():
        paths.append(VR.verified(root, p["name"], v))
        regions.append({label: [0, 0, 1000, 1000]})
    models = vision26.inventory()[0]
    if not models.get("sam"):
        raise ValueError("Install SAM 2.1 in Model Center or choose Single view.")
    job = dict(action="character_views", files=paths, regions=regions, models={"sam": models["sam"]})
    data = vision26.invoke(job, runner)
    measurements = {}
    h = design["look"]
    for path, rows in zip(paths, regions):
        for label, box in rows.items():
            value = data.get("masks", {}).get(label)
            if not value:
                raise ValueError("SAM 2.1 could not measure this view. Retry or choose Single view.")
            with Image.open(io.BytesIO(base64.b64decode(value))) as decoded:
                mask = decoded.convert("L")
            measurements[label] = measure(mask, box)
            if label == "back":
                back_details(h, path, mask, measurements[label]["rect"])
    geometry(h, measurements, report["headFraction"])
    h["views"] = signature(views)
    report.update(angles=list(measurements), segmentation="SAM 2.1", regions=regions)
    if "profile" not in measurements:
        report["warnings"].append("No profile view. Torso depth is estimated.")
    return design, report
