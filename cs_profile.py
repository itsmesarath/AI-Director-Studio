"""Reference Image Analysis -> versioned, lockable world profile (v5, report section 6).

The app reads a reference / master / set-frame image pixel by pixel:
  * measured here on the CPU (numpy, deterministic): LAB palette (global + per region), L* key/contrast, chroma,
    LAB histogram, light sources with colour temperature, warm-emitter count, key-light direction (order-1 SH fit
    on normals), edge map, horizon/roll fallback;
  * read from analyzer files when present (written by the analysis graph or the CPU runner):
    Depth Anything 3 Mono/Metric-Large or Small (Apache-2.0) depth + sky, MoGe-2 ViT-L normal (MIT) normals/FOV,
    GeoCalib (Apache-2.0 code, CC-BY-4.0 weights) roll/pitch/FOV, SAM 3.1 (SAM Licence) or SAM 2.1 (Apache-2.0)
    region masks, Florence-2-large (MIT) captions/boxes, Qwen3.5-9B (Apache-2.0) structured description.
Rules (report 6.2): the profile only ADDS measured facts; locked identity / fixed lines are never rewritten;
VLM claims that contradict never_changes are listed as disagreements, never written into the profile;
every version keeps its source hashes; a locked version is never modified (re-analysis makes a new version).
"""
import base64
import datetime as _dt
import hashlib
import json
import math
import os
import re

import numpy as np
from PIL import Image

try:
    from . import cs_color as C
except ImportError:  # tests import modules flat
    import cs_color as C

SCHEMA = "cs_world_profile/1"
ANALYZERS = {
    "da3_mono_large": ("Depth Anything 3 Mono-Large", "Apache-2.0", "depth_anything_3_mono_large.safetensors"),
    "da3_metric_large": ("Depth Anything 3 Metric-Large", "Apache-2.0", "depth_anything_3_metric_large.safetensors"),
    "da3_small": ("Depth Anything 3 Small", "Apache-2.0", "depth_anything_3_small.safetensors"),
    "moge2": ("MoGe-2 ViT-L normal", "MIT", "moge_2_vitl_normal_fp16.safetensors"),
    "geocalib": ("GeoCalib pinhole", "Apache-2.0 (code), CC-BY-4.0 (weights)", "geocalib-pinhole.tar"),
    "sam3": ("SAM 3.1", "SAM License (commercial use allowed)", "sam3.1_multiplex_fp16.safetensors"),
    "sam2": ("SAM 2.1 hiera-tiny", "Apache-2.0", "sam2.1-hiera-tiny"),
    "florence2": ("Florence-2-large", "MIT", "Florence-2-large"),
    "vlm": ("Qwen3.5-9B w4a8", "Apache-2.0", "qwen3.5_9b_w4a8_gptq.safetensors"),
    "dinov2": ("DINOv2-small", "Apache-2.0", "dinov2-small"),
    "cpu_measure": ("Continuity Studio pixel measurements", "MIT (this pack)", "cs_color.py"),
}
DEFAULT_CHECKS = {"palette_de00_warn": 6.0, "palette_de00_fail": 10.0, "hist_emd_warn": 0.6, "hist_emd_fail": 1.0,
                  "depth_ssim_pass": 0.80, "depth_ssim_warn": 0.65, "dinov2_pass": 0.80, "dinov2_warn": 0.65,
                  "edge_chamfer_warn": 2.5, "edge_chamfer_fail": 4.0, "horizon_deg_max": 2.0, "fov_deg_max": 5.0, "key_az_deg_max": 30.0}
# words a VLM may use that break a location's never_changes lines -> flagged, not written
CONFLICTS = [
    (r"\b(fog|mist|haze)\b", r"fog inside", "fog/mist described"),
    (r"god ?rays?|light (shafts|beams)", r"god rays", "god rays described"),
    (r"firefl|glowing particle", r"fireflies|glowing particles", "glowing particles described"),
    (r"second (cave )?(opening|entrance)|two (openings|entrances)", r"no second opening", "a second opening described"),
    (r"\bpalm|conifer|pine\b", r"no conifers or palms", "palms/conifers described"),
]
GENERIC_WORDS = {"small", "tree", "trees", "wall", "rock", "floor", "sky", "path", "clump", "slab"}
NAMED_COLOURS = {  # project palette words -> CIELAB (fixed once; sRGB hex picked to match the word)
    "deep cobalt": "#1F2B6B", "violet": "#5B3F8C", "orange-pink horizon": "#E8876E", "rich greens": "#2E5B32",
    "warm amber lamp": "#E39A3B", "crushed blacks": "#0A0A0C", "crimson": "#9B111E", "gold": "#E8B84A",
}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def _load_npz(work, key):
    p = os.path.join(work, key + ".npz")
    if os.path.isfile(p):
        with np.load(p) as z:
            return {k: z[k] for k in z.files}
    return None


def _load_json(work, key):
    p = os.path.join(work, key + ".json")
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def _fit(a, shape):
    a = np.asarray(a, dtype=np.float32)
    if a.ndim == 3 and a.shape[0] in (1, 3) and a.shape[-1] not in (1, 3):
        a = np.moveaxis(a, 0, -1)
    if a.ndim == 3 and a.shape[-1] == 1:
        a = a[..., 0]
    return C.resize_to(a, shape) if a.shape[:2] != tuple(shape) else a


def concepts_for(loc, standpoint=None):
    """Text prompts for region masks: fixed region words + the landmark names from the ledger."""
    base = ["sky", "rock wall", "floor", "oil lamp", "small flame", "water puddle", "trees"]
    lms = [l.get("name") for l in (loc or {}).get("landmarks", []) if l.get("name")]
    out = []
    for c in base + lms:
        k = re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_")
        if k and k not in [x[0] for x in out]:
            out.append((k, c))
    return out


def expected_sides(project, loc, standpoint):
    """Map -> expected frame side of each landmark for this standpoint (frame left/centre/right, x 0..1)."""
    sp = (loc.get("standpoints") or {}).get(standpoint or "") or {}
    if not sp.get("xy"):
        return {}
    try:
        from . import cs_core as core
    except ImportError:
        import cs_core as core
    try:
        cp = core.camera_plan(project, loc["id"], sp["xy"], float(sp.get("heading_deg", 0)), float(sp.get("hfov_deg", 54)))
    except Exception:
        return {}
    out = {}
    for r in cp["in_frame"]:
        fx = r.get("frame_x")
        if fx is None:
            continue
        side = "left" if fx < 0.38 else ("right" if fx > 0.62 else "centre")
        k = re.sub(r"[^a-z0-9]+", "_", (r.get("name") or "").lower()).strip("_")
        out[k] = {"landmark": r.get("id"), "expected_side": side, "frame_x": fx, "dist_m": r.get("dist_m")}
    half = float(sp.get("hfov_deg", 54)) / 2
    for r in cp["out_of_frame"]:  # just past the frame edge: a wide set frame / portrait crop may still show it
        if r.get("hidden_by") or abs(r.get("rel_deg", 180)) > half + 25:
            continue
        k = re.sub(r"[^a-z0-9]+", "_", (r.get("name") or "").lower()).strip("_")
        out[k] = {"landmark": r.get("id"), "expected_side": "right" if r["rel_deg"] > 0 else "left", "frame_x": None,
                  "dist_m": r.get("dist_m"), "near_edge": True}
    return out


def warm_emitters(rgb, exclude=None, min_area=0.0005):
    """Compact, saturated, bright orange-yellow blobs (lamps, fires) outside the excluded (sky) region."""
    a = C.to_array(rgb)
    lab = C.rgb_to_lab(a)
    hue = np.degrees(np.arctan2(lab[..., 2], lab[..., 1]))
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    m = (lab[..., 0] > 42) & (chroma > 30) & (hue > 32) & (hue < 85)
    if exclude is not None:
        m &= ~(np.asarray(exclude) > 0.5)
    h, w = m.shape
    try:
        from scipy import ndimage as ndi
        m = ndi.binary_opening(m, iterations=1)
        lb, n = ndi.label(ndi.binary_dilation(m, iterations=max(6, int(0.03 * w))))
    except Exception:  # pragma: no cover
        lb, n = m.astype(int), int(m.any())
    out = []
    for i in range(1, n + 1):
        sel = (lb == i) & m
        area = sel.mean()
        if area < min_area:
            continue
        ys, xs = np.nonzero(sel)
        lin = C.srgb_to_linear(a[sel]).mean(0)
        out.append({"cct_k": int(round(float(np.clip(C.cct_mccamy(lin), 1000, 25000)), -1)), "area": round(float(area), 5),
                    "centroid_xy": [round(float(xs.mean() / w), 3), round(float(ys.mean() / h), 3)],
                    "bbox": [round(float(xs.min() / w), 3), round(float(ys.min() / h), 3), round(float(xs.max() / w), 3), round(float(ys.max() / h), 3)],
                    "hex": C.lab_to_hex(lab[sel].mean(0)),
                    "core_hex": [d["hex"] for d in C.palette(a, sel, k=3, n=4000)]})
    return _merge_emitters(sorted(out, key=lambda d: -d["area"]))


def _merge_emitters(es, gap=0.06):
    """One lamp often reads as flame + lit pot/slab: merge blobs that overlap in x and sit within `gap` vertically."""
    es = [dict(e) for e in es]
    changed = True
    while changed:
        changed = False
        for i in range(len(es)):
            for j in range(i + 1, len(es)):
                a, b = es[i]["bbox"], es[j]["bbox"]
                xo = min(a[2], b[2]) - max(a[0], b[0])
                vg = max(a[1], b[1]) - min(a[3], b[3])
                if xo > 0 and vg < gap:
                    big, small = (es[i], es[j]) if es[i]["area"] >= es[j]["area"] else (es[j], es[i])
                    big["bbox"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    tot = big["area"] + small["area"]
                    big["centroid_xy"] = [round((big["centroid_xy"][k] * big["area"] + small["centroid_xy"][k] * small["area"]) / tot, 3) for k in (0, 1)]
                    big["area"] = round(tot, 5)
                    big["parts"] = big.get("parts", 1) + small.get("parts", 1)
                    es = [e for e in es if e is not small]
                    changed = True
                    break
            if changed:
                break
    return sorted(es, key=lambda d: -d["area"])


def _b64(arr):
    return base64.b64encode(np.asarray(arr, dtype=np.float16).tobytes()).decode("ascii")


def _side(cx):
    return "left" if cx < 0.38 else ("right" if cx > 0.62 else "centre")


def _parse_vlm(text):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {"raw": text[:2000]}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {"raw": text[:2000]}


def measure(img_path, work_dir=None, loc=None, project=None, standpoint=None, embed=None):
    """Compute the profile body from the image + whatever analyzer files exist in work_dir. Deterministic."""
    im = Image.open(img_path).convert("RGB")
    rgb = C.to_array(im)
    H, W = rgb.shape[:2]
    used = ["cpu_measure"]
    work = work_dir or ""
    da3 = _load_npz(work, "da3") if work else None
    da3m = _load_npz(work, "da3_metric") if work else None
    moge = _load_npz(work, "moge") if work else None
    moge_fov = _load_json(work, "moge_fov") if work else None
    geo = _load_json(work, "geocalib") if work else None
    vlm = _load_json(work, "vlm") if work else None
    flor = _load_json(work, "florence") if work else None
    run = _load_json(work, "run") if work else None
    depth = sky = normals = None
    if da3 is not None and "da3_depth" in da3:
        depth = _fit(da3["da3_depth"], (H, W))
        if "da3_sky" in da3:
            sky = _fit(da3["da3_sky"], (H, W)) > 0.5
        used.append((run or {}).get("da3_model", "da3_mono_large"))
    if moge is not None:
        if "moge_normal" in moge:
            normals = _fit(moge["moge_normal"], (H, W))
            if normals.ndim == 3:
                normals = normals / (np.linalg.norm(normals, axis=-1, keepdims=True) + 1e-9)
        if sky is None and "moge_mask" in moge:
            sky = _fit(moge["moge_mask"].astype(np.float32), (H, W)) < 0.5
        if depth is None and "moge_depth" in moge:
            d = moge["moge_depth"]
            depth = _fit(np.where(np.isfinite(d), d, np.nanmax(d[np.isfinite(d)]) if np.isfinite(d).any() else 0), (H, W))
        used.append("moge2")
    # region masks (SAM 3.1 on GPU, SAM 2.1 + Florence boxes on CPU)
    regions, region_masks = {}, {}
    exp = expected_sides(project, loc, standpoint) if (project and loc) else {}
    sam_used = None
    if work and os.path.isdir(work):
        for fn in sorted(os.listdir(work)):
            mm = re.fullmatch(r"(sam3|sam2)_(.+)\.npz", fn)
            if not mm:
                continue
            z = _load_npz(work, fn[:-4])
            if z is None or "mask" not in z:
                continue
            mk = _fit(z["mask"].astype(np.float32), (H, W)) > 0.5
            sam_used = mm.group(1)
            name = mm.group(2)
            if mk.mean() < 0.0005:
                regions[name] = {"present": False}
                continue
            ys, xs = np.nonzero(mk)
            cx = float(xs.mean() / W)
            r = {"present": True, "area": round(float(mk.mean()), 4), "centroid_xy": [round(cx, 3), round(float(ys.mean() / H), 3)],
                 "bbox": [round(float(xs.min() / W), 3), round(float(ys.min() / H), 3), round(float(xs.max() / W), 3), round(float(ys.max() / H), 3)],
                 "side": _side(cx), "mask": os.path.join(work, fn).replace("\\", "/"), "palette": [d["hex"] for d in C.palette(rgb, mk, k=3, n=8000)]}
            if name in exp:
                r.update(exp[name])
                r["side_ok"] = r["side"] == exp[name]["expected_side"]
            regions[name] = r
            region_masks[name] = mk
    # grounded masks: open-vocabulary grounding always returns a box, so several concepts can land on the same blob.
    # Members of a near-identical group are "unsure" unless the caption/OD/VLM names them; their side check is skipped.
    names = sorted(region_masks)
    said = " ".join([str((flor or {}).get("caption", "")), " ".join(((flor or {}).get("od") or {}).get("labels", [])),
                     json.dumps(vlm or {})]).lower() if (flor or vlm) else ""
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ma, mb = region_masks[a], region_masks[b]
            inter = float((ma & mb).sum())
            uni = float((ma | mb).sum()) or 1.0
            if inter / uni > 0.85:
                for nm in (a, b):
                    regions[nm].setdefault("same_blob_as", []).append(b if nm == a else a)
    for nm, r in regions.items():
        if r.get("same_blob_as"):
            words = [w for w in nm.split("_") if len(w) > 2]
            specific = [w for w in words if w not in GENERIC_WORDS] or words
            named_in_text = bool(said) and any(re.search(r"\b" + re.escape(w), said) for w in specific)
            if not named_in_text:
                r["present"] = "unsure"
                if "side_ok" in r:
                    r["side_ok_raw"] = r.pop("side_ok")
                    r["side_ok"] = None
    if sam_used:
        used.append(sam_used)
    if sky is None and "sky" in region_masks:
        sky = region_masks["sky"]
    # palette / colour statistics
    pal = C.palette(rgb, k=8)
    stats = C.lab_stats(rgb)
    hist = C.lab_hist(rgb)
    # light
    srcs = C.light_sources(rgb, regions={"sky": sky} if sky is not None else None)
    emit = warm_emitters(rgb, exclude=sky)
    matte = None
    if sky is not None:
        matte = (~sky).astype(np.float32)
    for e in emit:  # keep lamps out of the Lambertian fit
        x0, y0, x1, y1 = e["bbox"]
        if matte is None:
            matte = np.ones((H, W), np.float32)
        matte[int(y0 * H):int(y1 * H) + 1, int(x0 * W):int(x1 * W) + 1] = 0
    if normals is None and depth is not None:
        normals = C.normals_from_depth(depth)
    key = C.key_light(rgb, normals=normals, mask=matte, sources=([{"centroid_xy": e["centroid_xy"], "warm": True, "share": e["area"]} for e in emit] or srcs))
    if emit:  # the main warm emitter is the key when it is the only warm light (indoor lamp)
        key["source"] = "warm emitter at frame " + _side(emit[0]["centroid_xy"][0])
        key["cct_k"] = emit[0]["cct_k"]
        key["emitter_xy"] = emit[0]["centroid_xy"]
    sky_src = [s for s in srcs if s.get("region") == "sky"]
    fill = None
    if sky is not None and sky.mean() > 0.002:
        lin = C.srgb_to_linear(rgb[sky]).mean(0)
        fill = {"source": "sky", "cct_k": int(round(float(np.clip(C.cct_mccamy(lin), 1000, 25000)), -1)), "share_of_frame": round(float(sky.mean()), 4),
                "hex": C.lab_to_hex(C.rgb_to_lab(rgb[sky]).mean(0))}
    light = {"key": key, "fill": fill, "warm_emitters": emit, "bright_clusters": srcs, "warm_count": len(emit),
             "time_of_day": None, "weather": None, "rule": None}
    if loc:
        light["rule"] = next((n for n in loc.get("never_changes", []) if "warm light" in n), None)
        light["light_line"] = loc.get("light_line")
    # camera
    cam = {"hfov_deg": None, "vfov_deg": None, "pitch_deg": None, "roll_deg": None, "horizon_y": None, "method": []}
    if geo:
        for k in ("hfov_deg", "vfov_deg", "pitch_deg", "roll_deg"):
            if geo.get(k) is not None:
                cam[k] = round(float(geo[k]), 2)
        cam["uncertainty"] = geo.get("uncertainty")
        cam["method"].append("geocalib")
        used.append("geocalib")
    if moge_fov and moge_fov.get("number"):
        cam["moge_hfov_deg"] = round(float(moge_fov["number"]), 2)
        cam["method"].append("moge2")
        if cam["hfov_deg"] is None:
            cam["hfov_deg"] = cam["moge_hfov_deg"]
            cam["fov_source"] = "moge2"
        else:
            cam["geocalib_hfov_deg"] = cam["hfov_deg"]
            unc = ((cam.get("uncertainty") or {}).get("vfov_uncertainty") or 0)
            if abs(cam["hfov_deg"] - cam["moge_hfov_deg"]) > 10 or unc > 8:
                # GeoCalib's focal estimate is weak on painted plates (wide uncertainty); MoGe-2's dense geometry wins.
                cam.setdefault("notes", []).append(f"GeoCalib hfov {cam['hfov_deg']} deg (+/-{round(unc, 1)} vfov) vs MoGe-2 {cam['moge_hfov_deg']} deg: using MoGe-2")
                cam["hfov_deg"] = cam["moge_hfov_deg"]
                cam["vfov_deg"] = round(math.degrees(2 * math.atan(math.tan(math.radians(cam["hfov_deg"] / 2)) * H / W)), 2)
                cam["fov_source"] = "moge2"
            else:
                cam["fov_source"] = "geocalib"
    if cam["roll_deg"] is None:
        cam["roll_deg"] = C.horizon_from_edges(rgb)
        cam["method"].append("edge_horizon_fallback")
    if cam["pitch_deg"] is not None and (cam.get("vfov_deg") or cam.get("hfov_deg")):
        vf = cam.get("vfov_deg") or math.degrees(2 * math.atan(math.tan(math.radians(cam["hfov_deg"] / 2)) * H / W))
        cam["horizon_y"] = round(0.5 + math.tan(math.radians(cam["pitch_deg"])) / (2 * math.tan(math.radians(vf / 2))), 3)
    sp = ((loc or {}).get("standpoints") or {}).get(standpoint or "") or {}
    if sp.get("hfov_deg") and cam["hfov_deg"] is not None:
        cam["agreement"] = {"map_hfov_deg": sp["hfov_deg"], "delta_deg": round(abs(cam["hfov_deg"] - float(sp["hfov_deg"])), 2)}
    # depth layout
    layout = None
    if depth is not None:
        dn = C.norm01(np.where(sky, np.nanmax(depth), depth) if sky is not None else depth)
        q = [float(np.percentile(dn, p)) for p in (25, 60)]
        floor = None
        if normals is not None and normals.ndim == 3:
            up = normals[..., 1] > 0.75
            up[: H // 3] = False
            if up.mean() > 0.01:
                floor = {"share": round(float(up.mean()), 4), "median_depth01": round(float(np.median(dn[up])), 3),
                         "top_y": round(float(np.nonzero(up.any(1))[0].min() / H), 3)}
        layout = {"layers": {"fg": [0, round(q[0], 3)], "mid": [round(q[0], 3), round(q[1], 3)], "bg": [round(q[1], 3), 1.0]},
                  "sky_share": round(float(sky.mean()), 4) if sky is not None else None, "floor": floor,
                  "depth_digest": hashlib.sha256(C.to_uint8(C.resize_to(dn, (64, 36))).tobytes()).hexdigest()[:16]}
        if da3m is not None and "da3_depth" in da3m:
            md = _fit(da3m["da3_depth"], (H, W))
            ok = ~sky if sky is not None else np.ones_like(md, bool)
            layout["metric_m"] = {"p5": round(float(np.percentile(md[ok], 5)), 2), "p50": round(float(np.percentile(md[ok], 50)), 2), "p95": round(float(np.percentile(md[ok], 95)), 2)}
            used.append("da3_metric_large")
    # materials / time of day / weather (VLM json, then Florence captions, then the fixed description)
    vj = _parse_vlm((vlm or {}).get("text"))
    materials, disagreements = {}, list(cam.get("notes", []))
    never = " ".join((loc or {}).get("never_changes", [])).lower()
    if vj:
        used.append("vlm")
        if isinstance(vj.get("materials"), dict):
            materials = {str(k): str(v) for k, v in vj["materials"].items()}
        for fld in ("time_of_day", "weather"):
            if vj.get(fld):
                light[fld] = str(vj[fld])
        cam["vlm_camera_height"] = vj.get("camera_height")
        cam["vlm_shot_size"] = vj.get("shot_size")
        txt = json.dumps(vj).lower()
        for pat, rule, what in CONFLICTS:
            if re.search(pat, txt) and re.search(rule, never):
                inside_only = rule == "fog inside"
                if inside_only and not re.search(r"inside[^.]{0,40}(fog|mist|haze)|(fog|mist|haze)[^.]{0,40}inside", txt):
                    continue
                disagreements.append(f"VLM: {what}, but never_changes says '{rule}' - flagged, not written to the profile")
        for fld in ("time_of_day", "weather"):
            v = str(light.get(fld) or "").lower()
            if any(re.search(p, v) for p, r, _ in CONFLICTS if re.search(r, never)):
                light[fld] = None
    if flor:
        used.append("florence2")
        if not materials and flor.get("caption"):
            materials = {"caption": flor["caption"]}
    if not materials and (sp.get("fixed_description") or (loc or {}).get("fixed_description")):
        materials = {"from_fixed_description": sp.get("fixed_description") or loc.get("fixed_description")}
    # plan agreement checks (measured, flagged; never rewritten)
    if light.get("rule") and "only warm light" in light["rule"] and len(emit) != 1:
        disagreements.append(f"measured {len(emit)} warm emitters; never_changes says '{light['rule']}'")
    lamp = next((regions[k] for k in ("oil_lamp", "lamp_slab", "small_flame") if (regions.get(k) or {}).get("present") is True), None)
    if lamp is not None:
        light["lamp_mask_side"] = lamp.get("side")
    exp_lamp = exp.get("lamp_slab")
    if emit and exp_lamp:
        s = _side(emit[0]["centroid_xy"][0])
        light["key"]["expected_side"] = exp_lamp["expected_side"]
        if s != exp_lamp["expected_side"] and not (s == "centre" or exp_lamp["expected_side"] == "centre"):
            disagreements.append(f"warm emitter at frame {s}, map puts the lamp slab at frame {exp_lamp['expected_side']}")
    if cam.get("agreement") and cam["agreement"]["delta_deg"] > DEFAULT_CHECKS["fov_deg_max"]:
        disagreements.append(f"measured hfov {cam['hfov_deg']} deg vs map {cam['agreement']['map_hfov_deg']} deg")
    named = {}
    for word in (loc or {}).get("palette", []):
        hx = NAMED_COLOURS.get(word.lower())
        if hx:
            lab = C.hex_to_lab(hx)
            cands = [("frame", pal)]
            cands += [("region:" + n, [{"lab": C.hex_to_lab(h), "hex": h} for h in r.get("palette", [])])
                      for n, r in regions.items() if r.get("present") is True and r.get("palette")]
            if light.get("warm_emitters"):
                cands.append(("warm emitter", [{"lab": C.hex_to_lab(h), "hex": h} for e in light["warm_emitters"] for h in [e["hex"]] + e.get("core_hex", [])]))
            best = min(((C.nearest_de(p, lab), where) for where, p in cands if p), default=(None, None))
            named[word] = {"hex": hx, "nearest_de00": C.nearest_de(pal, lab), "best_de00": best[0], "found_in": best[1]}
    body = {
        "size": [W, H],
        "palette": {"global": pal, "hex": [d["hex"] for d in pal], **stats, "lab_hist_8": _b64(hist), "named": named},
        "light": light, "camera": cam, "depth_layout": layout, "regions": regions, "materials": materials,
        "embeddings": {}, "checks": dict(DEFAULT_CHECKS), "disagreements": disagreements,
        "analyzers": [{"name": k, "label": ANALYZERS[k][0], "licence": ANALYZERS[k][1], "file": ANALYZERS[k][2]} for k in dict.fromkeys(used) if k in ANALYZERS],
        "edges_digest": hashlib.sha256(np.packbits(C.edges(rgb)).tobytes()).hexdigest()[:16],
    }
    if sky is not None:
        sl = C.resize_to(np.asarray(sky, np.float32), (64, 36) if sky.shape[0] > sky.shape[1] else (36, 64))
        body["light"]["sky_lowres"] = {"shape": list(sl.shape), "b64": _b64(sl)}
    if embed is not None:
        try:
            v = embed(im)
            if v is not None:
                body["embeddings"]["dinov2_small_cls"] = _b64(v)
                body["analyzers"].append({"name": "dinov2", "label": ANALYZERS["dinov2"][0], "licence": ANALYZERS["dinov2"][1], "file": ANALYZERS["dinov2"][2]})
        except Exception as e:  # optional
            body["embeddings"]["error"] = str(e)[:200]
    if vj and vj.get("raw") is None:
        body["vlm"] = vj
    return body


def sentences(profile):
    """Plain sentences for prompts (added after the locked style / light lines; never replace them)."""
    if not profile:
        return ""
    lt = profile.get("light") or {}
    key = lt.get("key") or {}
    out = []
    if key.get("cct_k") and key.get("emitter_xy"):
        side = _side(key["emitter_xy"][0])
        low = "low" if key["emitter_xy"][1] > 0.6 else ("high" if key["emitter_xy"][1] < 0.35 else "mid-height")
        out.append(f"Key light: one warm {key['cct_k']} K source, {low}, at frame {side}")
    elif key.get("azimuth_cam_deg") is not None:
        out.append(f"Key light from {'frame right' if key['azimuth_cam_deg'] > 15 else 'frame left' if key['azimuth_cam_deg'] < -15 else 'the camera side'}")
    if lt.get("fill"):
        out.append(f"cool {lt['fill']['cct_k']} K sky fill")
    pal = profile.get("palette") or {}
    lp = pal.get("l_percentiles") or {}
    if lp.get("p50") is not None and lp["p50"] < 15:
        out.append("deep crushed blacks, low-key exposure")
    s = "; ".join(out) + "." if out else ""
    cam = profile.get("camera") or {}
    bits = []
    if cam.get("hfov_deg"):
        bits.append(f"about {round(cam['hfov_deg'])} deg horizontal lens")
    if cam.get("horizon_y") is not None:
        bits.append(f"horizon at {round(cam['horizon_y'] * 100)}% of frame height")
    if cam.get("roll_deg") is not None and abs(cam["roll_deg"]) < 1.5:
        bits.append("level camera")
    if bits:
        s += (" " if s else "") + "Camera: " + ", ".join(bits) + "."
    if pal.get("hex"):
        s += (" " if s else "") + "Palette: " + ", ".join(pal["hex"][:5]) + "."
    return s.strip()


# ------------------------------------------------------------------ versions in the project
def profiles_of(loc):
    return loc.setdefault("profiles", [])


def active(loc, standpoint):
    """The newest locked profile for this standpoint, else the newest one."""
    ps = [p for p in (loc or {}).get("profiles", []) if p.get("standpoint") == standpoint]
    if not ps:
        return None
    locked = [p for p in ps if p.get("locked")]
    return max(locked or ps, key=lambda p: p.get("version", 0))


def load_body(entry, resolve=lambda p: p):
    with open(resolve(entry["file"]), encoding="utf-8") as f:
        return json.load(f)


def new_version(loc, standpoint, img_path_token, img_abs, body, profile_dir, rel_dir):
    """Write profiles/<world>/<standpoint>_profile_v###.json and add a version entry. Never overwrites."""
    vs = [p.get("version", 0) for p in profiles_of(loc) if p.get("standpoint") == standpoint]
    v = (max(vs) if vs else 0) + 1
    os.makedirs(profile_dir, exist_ok=True)
    fn = f"{re.sub(r'[^A-Za-z0-9_-]+', '_', standpoint or 'ref')}_profile_v{v:03d}.json"
    path = os.path.join(profile_dir, fn)
    if os.path.exists(path):
        raise FileExistsError(path)
    full = {"schema": SCHEMA, "world": loc.get("id"), "standpoint": standpoint, "version": v, "made": _now(), "locked": False,
            "sources": [{"path": img_path_token, "sha256": sha256_file(img_abs), "standpoint": standpoint, "size": body["size"]}], **body}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(full, f, indent=1, ensure_ascii=False)
    entry = {"standpoint": standpoint, "version": v, "file": rel_dir.rstrip("/") + "/" + fn, "sha256": sha256_file(path), "made": full["made"],
             "source": img_path_token, "source_sha256": full["sources"][0]["sha256"], "locked": False,
             "summary": {"hex": body["palette"]["hex"][:6], "warm_count": body["light"]["warm_count"], "hfov_deg": body["camera"].get("hfov_deg"),
                         "disagreements": len(body["disagreements"]), "analyzers": [a["name"] for a in body["analyzers"]]}}
    profiles_of(loc).append(entry)
    return entry, full


def lock(loc, standpoint, version, by):
    e = next((p for p in profiles_of(loc) if p.get("standpoint") == standpoint and p.get("version") == int(version)), None)
    if e is None:
        raise KeyError(f"no profile v{version} for {standpoint}")
    if e.get("locked"):
        return e
    e.update(locked=True, locked_by=by, locked_on=_now())
    return e


def guard_save(new_proj, old_proj):
    """Locked profile entries cannot be edited or removed by a save from the browser."""
    notes = []
    if not old_proj:
        return notes
    old = {(w.get("id"), p.get("standpoint"), p.get("version")): p for w in old_proj.get("world", []) for p in w.get("profiles", []) if p.get("locked")}
    for w in new_proj.get("world", []):
        have = {(w.get("id"), p.get("standpoint"), p.get("version")) for p in w.get("profiles", [])}
        for k, p in old.items():
            if k[0] != w.get("id"):
                continue
            if k not in have:
                w.setdefault("profiles", []).append(p)
                notes.append(f"kept locked profile {k[1]} v{k[2]} (it can't be removed)")
            else:
                cur = next(x for x in w["profiles"] if (w.get("id"), x.get("standpoint"), x.get("version")) == k)
                if cur != p:
                    cur.clear(); cur.update(p)
                    notes.append(f"locked profile {k[1]} v{k[2]} restored (it can't be edited)")
    return notes


# ------------------------------------------------------------------ checks: score an output against a profile
def _verdict(v, warn, fail, higher_better=False):
    if v is None:
        return "n/a"
    if higher_better:
        return "pass" if v >= warn else ("warn" if v >= fail else "fail")
    return "pass" if v <= warn else ("warn" if v <= fail else "fail")


def _sky_from_profile(profile, hw, grow=0.04):
    sl = (profile.get("light") or {}).get("sky_lowres")
    if not sl:
        return None
    a = np.frombuffer(base64.b64decode(sl["b64"]), dtype=np.float16).astype(np.float32).reshape(sl["shape"])
    m = C.resize_to(a, hw) > 0.5
    try:
        from scipy import ndimage as ndi
        m = ndi.binary_dilation(m, iterations=max(2, int(grow * hw[1])))
    except Exception:
        pass
    return m


def score(img, profile, ref_img=None, out_measure=None, mode="same", mask=None, embed=None):
    """Rows of {metric, value, pass/warn/fail, note}. Checks only warn; they never regenerate anything.
    mode: 'same' (same standpoint as the reference), 'derived' (new standpoint, layout from reprojection),
    'frame' (a keyframe: background only = outside mask)."""
    ck = dict(DEFAULT_CHECKS, **(profile.get("checks") or {}))
    rgb = C.to_array(img)
    rows = []
    bgmask = None if mask is None else (C.resize_to(np.asarray(mask, np.float32), rgb.shape[:2]) < 0.5)
    pal = C.palette(rgb, mask=bgmask, k=8)
    d = C.palette_distance(profile["palette"]["global"], pal)
    rows.append({"metric": "palette dE2000 (matched)", "value": d, "verdict": _verdict(d, ck["palette_de00_warn"], ck["palette_de00_fail"]),
                 "fix": "palette_snap"})
    if profile["palette"].get("lab_hist_8"):
        h0 = np.frombuffer(base64.b64decode(profile["palette"]["lab_hist_8"]), dtype=np.float16).astype(np.float32).reshape(8, 8, 8)
        e = C.hist_emd(h0, C.lab_hist(rgb, mask=bgmask))
        rows.append({"metric": "LAB histogram EMD", "value": e, "verdict": _verdict(e, ck["hist_emd_warn"], ck["hist_emd_fail"]), "fix": "palette_snap"})
    em = warm_emitters(rgb, exclude=_sky_from_profile(profile, rgb.shape[:2]))
    rule = (profile.get("light") or {}).get("rule")
    if rule and "only warm light" in rule:
        exp_n = (profile.get("light") or {}).get("warm_count", 1)
        rows.append({"metric": "warm light sources", "value": len(em), "verdict": "pass" if len(em) == exp_n else "fail",
                     "note": f"profile has {exp_n}; rule: {rule}", "fix": "region_edit"})
    key = (profile.get("light") or {}).get("key") or {}
    if key.get("emitter_xy") and em and mode != "derived":
        s0, s1 = _side(key["emitter_xy"][0]), _side(em[0]["centroid_xy"][0])
        rows.append({"metric": "key light side", "value": s1, "verdict": "pass" if s0 == s1 else "fail", "note": f"profile: {s0}", "fix": "region_edit"})
    if ref_img is not None and mode in ("same", "frame"):
        g0, g1 = C.gray(ref_img), C.gray(rgb)
        ss = C.ssim(g0, g1, mask=bgmask)
        rows.append({"metric": "structure SSIM vs reference" + (" (background)" if bgmask is not None else ""), "value": ss,
                     "verdict": _verdict(ss, 0.80, 0.60, True), "fix": "region_edit"})
        ch = C.chamfer(C.edges(ref_img), C.edges(rgb))
        rows.append({"metric": "edge chamfer % diag", "value": ch, "verdict": _verdict(ch, ck["edge_chamfer_warn"], ck["edge_chamfer_fail"]), "fix": "region_edit"})
    if out_measure and profile.get("depth_layout") and out_measure.get("depth") is not None and profile.get("_depth") is not None:
        ds = C.ssim(C.norm01(profile["_depth"]), C.norm01(out_measure["depth"]))
        rows.append({"metric": "depth-layout SSIM", "value": ds, "verdict": _verdict(ds, ck["depth_ssim_pass"], ck["depth_ssim_warn"], True), "fix": "reproject_fill"})
        rows.append({"metric": "depth si-log RMSE", "value": C.si_log_rmse(profile["_depth"], out_measure["depth"]), "verdict": "info"})
    cam = profile.get("camera") or {}
    roll = C.horizon_from_edges(rgb)
    if roll is not None and cam.get("roll_deg") is not None:
        dv = round(abs(roll - cam["roll_deg"]), 2)
        rows.append({"metric": "horizon / roll change deg", "value": dv, "verdict": "pass" if dv <= ck["horizon_deg_max"] else "warn", "fix": "region_edit"})
    if embed is not None and (profile.get("embeddings") or {}).get("dinov2_small_cls"):
        try:
            v0 = np.frombuffer(base64.b64decode(profile["embeddings"]["dinov2_small_cls"]), dtype=np.float16).astype(np.float32)
            v1 = np.asarray(embed(Image.fromarray(C.to_uint8(rgb))), np.float32)
            cs = round(float(v0 @ v1 / (np.linalg.norm(v0) * np.linalg.norm(v1) + 1e-9)), 4)
            rows.append({"metric": "place identity DINOv2 cosine", "value": cs, "verdict": _verdict(cs, ck["dinov2_pass"], ck["dinov2_warn"], True)})
        except Exception as e:
            rows.append({"metric": "place identity DINOv2 cosine", "value": None, "verdict": "n/a", "note": str(e)[:120]})
    worst = "pass"
    for r in rows:
        if r["verdict"] == "fail":
            worst = "fail"
        elif r["verdict"] == "warn" and worst == "pass":
            worst = "warn"
    return {"verdict": worst, "rows": rows}


VLM_PROMPT = ("You are measuring a reference image for an animation continuity sheet. Answer ONLY with one JSON object with "
              "these keys: materials (object: region -> short material description, e.g. walls, floor, ceiling, mat, foliage), "
              "time_of_day (short), weather (short), camera_height (one of: ground, low, eye level, high, aerial), "
              "shot_size (one of: close, medium, wide, extreme wide), light_sources (list of short descriptions with colour and "
              "position in frame), inside_effects (list: fog, mist, god rays, particles, none - only what is clearly visible INSIDE "
              "the space), openings (integer count of cave/room openings visible). Describe only what you see.")
