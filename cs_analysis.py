"""Reference Image Analysis helpers (v5): the GPU analysis graph, the CPU worker job, character placement from
the profile, geometry-first reprojection and the overlay pictures. Building a graph never queues it.
"""
import io
import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw

try:
    from . import cs_color as C
    from . import cs_profile as P
except ImportError:
    import cs_color as C
    import cs_profile as P

GPU_FILES = {"da3_mono_large": "geometry_estimation/depth_anything_3_mono_large.safetensors",
             "da3_metric_large": "geometry_estimation/depth_anything_3_metric_large.safetensors",
             "moge2": "geometry_estimation/moge_2_vitl_normal_fp16.safetensors",
             "sam3": "checkpoints/sam3.1_multiplex_fp16.safetensors",
             "vlm": "text_encoders/qwen3.5_9b_w4a8_gptq.safetensors"}
CPU_FILES = {"da3_small": "geometry_estimation/depth_anything_3_small.safetensors"}
VRAM_GB = {"gpu": 9.5, "cpu": 0}


def available(models_root):
    return {k: os.path.isfile(os.path.join(models_root, v)) for k, v in {**GPU_FILES, **CPU_FILES}.items()}


def build_graph(image_token, work_token, concepts, have, vlm_prompt=None):
    """One ComfyUI API graph: DA3 Mono-Large (+ Metric-Large), MoGe-2 (+FOV), SAM 3.1 per concept, Qwen3.5 VLM.
    Only analyzers whose files are present are added. Everything is saved raw by CS Analysis Save."""
    g, n = {}, [0]

    def add(cls, **inp):
        n[0] += 1
        g[str(n[0])] = {"class_type": cls, "inputs": inp}
        return str(n[0])
    img = add("CSLoadImagePath", path=image_token)
    if have.get("da3_mono_large"):
        m = add("LoadDA3Model", model_name=os.path.basename(GPU_FILES["da3_mono_large"]), weight_dtype="default")
        geo = add("DA3Inference", da3_model=[m, 0], image=[img, 0], resolution=1008, resize_method="upper_bound_resize", mode="mono")
        add("CSAnalysisSave", out_dir=work_token, key="da3", da3_geometry=[geo, 0])
    if have.get("da3_metric_large"):
        m = add("LoadDA3Model", model_name=os.path.basename(GPU_FILES["da3_metric_large"]), weight_dtype="default")
        geo = add("DA3Inference", da3_model=[m, 0], image=[img, 0], resolution=1008, resize_method="upper_bound_resize", mode="mono")
        add("CSAnalysisSave", out_dir=work_token, key="da3_metric", da3_geometry=[geo, 0])
    if have.get("moge2"):
        m = add("LoadMoGeModel", model_name=os.path.basename(GPU_FILES["moge2"]))
        geo = add("MoGeInference", moge_model=[m, 0], image=[img, 0], resolution_level=9, fov_x_degrees=0.0, batch_size=1,
                  force_projection=True, apply_mask=True, refine_steps=0)
        add("CSAnalysisSave", out_dir=work_token, key="moge", moge_geometry=[geo, 0])
        fov = add("MoGeGeometryToFOV", moge_geometry=[geo, 0], axis="horizontal", unit="degrees")
        add("CSAnalysisSave", out_dir=work_token, key="moge_fov", number=[fov, 0])
    if have.get("sam3"):
        ck = add("CheckpointLoaderSimple", ckpt_name=os.path.basename(GPU_FILES["sam3"]))
        for key, text in concepts:
            cond = add("CLIPTextEncode", clip=[ck, 1], text=text)
            mk = add("SAM3_Detect", model=[ck, 0], image=[img, 0], conditioning=[cond, 0], threshold=0.3, refine_iterations=2, individual_masks=False)
            add("CSAnalysisSave", out_dir=work_token, key="sam3_" + key, mask=[mk, 0])
    if have.get("vlm"):
        clip = add("CLIPLoader", clip_name=os.path.basename(GPU_FILES["vlm"]), type="stable_diffusion", device="default")
        tg = add("TextGenerate", clip=[clip, 0], prompt=vlm_prompt or P.VLM_PROMPT, max_length=700, sampling_mode="off", image=[img, 0],
                 thinking=False, use_default_template=True)
        add("CSAnalysisSave", out_dir=work_token, key="vlm", text=[tg, 0])
    return g


def cpu_job(image_abs, work_abs, comfy_root, concepts, hf_dir, geocalib_dir, steps=None, device="cpu"):
    return {"image": image_abs, "work_dir": work_abs, "device": device, "comfy_root": comfy_root, "concepts": concepts,
            "steps": steps or ["da3", "moge", "geocalib", "florence", "sam2"], "da3_model": "depth_anything_3_small.safetensors",
            "hf_dir": hf_dir, "geocalib_dir": geocalib_dir}


# ------------------------------------------------------------------ placement (keyframes): scale from the profile
def placement(project, loc, standpoint, shot, profile=None, img_wh=(720, 1280), height_m=None):
    """Where each blocked character lands in the set frame and how tall (pixels), from the map and the measured FOV.
    Returns [{cast, frame_x, dist_m, height_px, box:[x0,y0,x1,y1] in 0..1}] and a scale sentence per character."""
    try:
        from . import cs_core as core
    except ImportError:
        import cs_core as core
    sp = (loc.get("standpoints") or {}).get(standpoint or "") or {}
    if not sp.get("xy"):
        return []
    W, H = img_wh
    hfov = ((profile or {}).get("camera") or {}).get("hfov_deg") or sp.get("hfov_deg", 54)
    f = (W / 2) / math.tan(math.radians(float(hfov) / 2))
    horizon = ((profile or {}).get("camera") or {}).get("horizon_y") or 0.5
    cam_h = 1.5  # metres, eye level unless the profile says otherwise
    sc = next((x for x in project.get("scenes", []) if x.get("id") == shot.get("scene")), {}) or {}
    blk = (shot.get("blocking") or sc.get("blocking") or {})
    out = []
    for cid in [c["id"] if isinstance(c, dict) else c for c in shot.get("cast", [])]:
        xy = blk.get(cid)
        if not xy:
            continue
        dx, dy = xy[0] - sp["xy"][0], xy[1] - sp["xy"][1]
        rel = (math.degrees(math.atan2(dx, dy)) - float(sp.get("heading_deg", 0)) + 540) % 360 - 180
        dist = max(0.3, math.hypot(dx, dy) * math.cos(math.radians(rel)))
        if abs(rel) >= 80:
            continue
        fx = 0.5 + math.tan(math.radians(rel)) * f / W
        card = next((c for c in project.get("cast", []) if c.get("id") == cid), {})
        hm = height_m or card.get("height_m") or (0.6 if "baby" in (cid + card.get("name", "")).lower() else 1.6)
        hp = f * hm / dist
        foot = horizon * H + f * cam_h / dist
        top = foot - hp
        wd = hp * 0.42
        box = [max(0, (fx * W - wd / 2) / W), max(0, top / H), min(1, (fx * W + wd / 2) / W), min(1, foot / H)]
        out.append({"cast": cid, "frame_x": round(fx, 3), "dist_m": round(dist, 2), "height_px": round(hp), "height_frac": round(hp / H, 3),
                    "box": [round(v, 3) for v in box],
                    "sentence": f"{card.get('name', cid)} stands about {round(dist, 1)} m from camera, about {round(100 * hp / H)}% of frame height, at frame {P._side(fx)}."})
    return out


def placement_mask(places, wh, grow=0.25):
    W, H = wh
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    for p in places:
        x0, y0, x1, y1 = p["box"]
        gx, gy = (x1 - x0) * grow, (y1 - y0) * grow * 0.5
        d.rectangle([(x0 - gx) * W, (y0 - gy) * H, (x1 + gx) * W, (y1 + gy * 0.3) * H], fill=255)
    return m


# ------------------------------------------------------------------ geometry-first reprojection (derived angles)
def reproject(rgb, depth, hfov_deg, yaw_deg=0.0, pitch_deg=0.0, move=(0.0, 0.0, 0.0), out_hfov=None):
    """Forward-warp a plate to a new camera (yaw right +, pitch up +, move = metres right/up/forward).
    depth: metric (or relative for pure rotation). Returns (guide RGB float, hole mask bool, coverage)."""
    a = C.to_array(rgb)
    H, W = a.shape[:2]
    d = C.resize_to(np.asarray(depth, np.float32), (H, W)).astype(np.float64)
    d = np.where(np.isfinite(d) & (d > 0), d, np.nanmax(d[np.isfinite(d)]) * 4 if np.isfinite(d).any() else 1e3)
    f = (W / 2) / math.tan(math.radians(hfov_deg / 2))
    fo = (W / 2) / math.tan(math.radians((out_hfov or hfov_deg) / 2))
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float64)
    X = (xs - W / 2) / f * d
    Y = -(ys - H / 2) / f * d
    Z = d
    P3 = np.stack([X - move[0], Y - move[1], Z - move[2]], -1).reshape(-1, 3)
    cy, sy = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    cp, spt = math.cos(math.radians(pitch_deg)), math.sin(math.radians(pitch_deg))
    Ry = np.array([[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]])  # camera turns right -> world moves left
    Rx = np.array([[1, 0, 0], [0, cp, -spt], [0, spt, cp]])
    Q = P3 @ (Rx @ Ry).T
    z = Q[:, 2]
    ok = z > 1e-3
    u = (Q[:, 0] / np.where(ok, z, 1)) * fo + W / 2
    v = -(Q[:, 1] / np.where(ok, z, 1)) * fo + H / 2
    ui, vi = np.round(u).astype(int), np.round(v).astype(int)
    ok &= (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
    idx = np.nonzero(ok)[0]
    order = idx[np.argsort(-z[idx])]  # far first, near overwrites
    out = np.zeros((H * W, 3), np.float32)
    zb = np.zeros(H * W, bool)
    lin = vi[order] * W + ui[order]
    out[lin] = a.reshape(-1, 3)[order]
    zb[lin] = True
    hole = ~zb.reshape(H, W)
    try:  # close 1-px splat gaps; real disocclusions stay holes
        from scipy import ndimage as ndi
        small = hole & ~ndi.binary_opening(hole, iterations=2)
        filled = out.reshape(H, W, 3).copy()
        for c in range(3):
            filled[..., c] = np.where(small, ndi.grey_dilation(filled[..., c], size=3), filled[..., c])
        hole = hole & ~small
        out = filled.reshape(-1, 3)
    except Exception:
        pass
    return out.reshape(H, W, 3), hole, round(float(1 - hole.mean()), 4)


# ------------------------------------------------------------------ overlays (Analyse panel)
def _png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def overlay(kind, img_path, work_dir, profile):
    im = Image.open(img_path).convert("RGB")
    W, H = im.size
    if kind == "depth":
        z = P._load_npz(work_dir, "da3") or P._load_npz(work_dir, "moge") or {}
        d = z.get("da3_depth") if "da3_depth" in z else z.get("moge_depth")
        if d is None:
            return None
        d = C.norm01(np.nan_to_num(C.resize_to(np.asarray(d, np.float32), (H, W)), nan=float(np.nanmax(d))))
        r = np.clip(1.5 - np.abs(4 * d - 3), 0, 1)
        gch = np.clip(1.5 - np.abs(4 * d - 2), 0, 1)
        b = np.clip(1.5 - np.abs(4 * d - 1), 0, 1)
        return _png(Image.fromarray(C.to_uint8(np.stack([r, gch, b], -1))))
    if kind == "masks":
        base = np.asarray(im, np.float32) / 255 * 0.55
        cols = [(1, .3, .3), (.3, 1, .3), (.3, .5, 1), (1, .8, .2), (.9, .3, 1), (.2, 1, 1), (1, .6, .3), (.6, 1, .6)]
        dr = None
        for i, (name, r) in enumerate(sorted((profile.get("regions") or {}).items())):
            if not r.get("present") or not r.get("mask"):
                continue
            z = P._load_npz(os.path.dirname(r["mask"]), os.path.basename(r["mask"])[:-4])
            mk = C.resize_to(z["mask"].astype(np.float32), (H, W)) > 0.5
            base[mk] = base[mk] * 0.4 + np.array(cols[i % len(cols)]) * 0.6
        out = Image.fromarray(C.to_uint8(base))
        dr = ImageDraw.Draw(out)
        for name, r in sorted((profile.get("regions") or {}).items()):
            if r.get("present"):
                x, y = r["centroid_xy"]
                dr.text((x * W, y * H), name + ("" if r.get("side_ok") in (None, True) else " (!)"), fill=(255, 255, 255))
        return _png(out)
    if kind == "light":
        out = im.copy()
        dr = ImageDraw.Draw(out)
        lt = profile.get("light") or {}
        for e in lt.get("warm_emitters", []):
            x0, y0, x1, y1 = e["bbox"]
            dr.rectangle([x0 * W, y0 * H, x1 * W, y1 * H], outline=(255, 170, 40), width=3)
            dr.text((x0 * W, y1 * H + 4), f"{e['cct_k']} K", fill=(255, 200, 80))
        k = lt.get("key") or {}
        if k.get("azimuth_cam_deg") is not None:
            cx, cy = W / 2, H / 2
            ang = math.radians(k["azimuth_cam_deg"])
            dr.line([cx, cy, cx + math.sin(ang) * W * 0.35, cy - math.sin(math.radians(k.get("elevation_deg") or 0)) * H * 0.2], fill=(255, 220, 0), width=4)
        cam = profile.get("camera") or {}
        hy = cam.get("horizon_y")
        if hy is not None:
            roll = math.radians(cam.get("roll_deg") or 0)
            dy = math.tan(roll) * W / 2
            dr.line([0, hy * H + dy, W, hy * H - dy], fill=(0, 255, 255), width=2)
        return _png(out)
    if kind == "palette":
        pal = (profile.get("palette") or {}).get("global") or []
        out = Image.new("RGB", (W, 80), (0, 0, 0))
        dr = ImageDraw.Draw(out)
        x = 0
        for p in pal:
            w = max(1, int(round(p["weight"] * W)))
            dr.rectangle([x, 0, x + w, 80], fill=p["hex"])
            dr.text((x + 3, 62), p["hex"], fill=(255, 255, 255) if p["lab"][0] < 55 else (0, 0, 0))
            x += w
        return _png(out)
    return None


# ------------------------------------------------------------------ DINOv2-small place identity (Apache-2.0)
_DINO = {}


def dinov2_embedder(model_dir, device="cpu"):
    """Returns embed(PIL) -> CLS vector (float32). Loaded once per process; local files only."""
    if model_dir in _DINO:
        return _DINO[model_dir]
    import torch
    from transformers import AutoImageProcessor, AutoModel
    proc = AutoImageProcessor.from_pretrained(model_dir, local_files_only=True)
    model = AutoModel.from_pretrained(model_dir, local_files_only=True).to(device).eval()

    def embed(im):
        with torch.no_grad():
            x = proc(images=im.convert("RGB"), return_tensors="pt").to(device)
            v = model(**x).last_hidden_state[0, 0]
        return (v / v.norm()).float().cpu().numpy()
    _DINO[model_dir] = embed
    return embed
