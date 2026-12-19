"""Character consistency score (v3, optional, CPU only).

Compares each shot's frame with the locked Cast reference images using DINOv2-small image features
(facebook/dinov2-small, Apache-2.0, about 88 MB). It is a rough similarity, not face recognition: use it
to find shots worth a closer look. The model is downloaded only when the owner clicks Install, runs on
the CPU only (never the GPU), and only while ComfyUI's queue is empty.
"""
import math
import os

MODEL_ID = "facebook/dinov2-small"
MODEL_LICENCE = "Apache-2.0"
MODEL_MB = 88
FILES = ["config.json", "model.safetensors", "preprocessor_config.json", "README.md"]
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
DEFAULT_TH = {"pass": 0.62, "warn": 0.45}
_cache = {"model": None, "dir": None}


def model_dir(models_root):
    return os.path.join(models_root, "continuity_studio", "dinov2-small")


def deps():
    missing = []
    for mod in ("torch", "transformers", "huggingface_hub"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    return missing


def status(models_root):
    d = model_dir(models_root)
    have = os.path.isfile(os.path.join(d, "model.safetensors")) and os.path.isfile(os.path.join(d, "config.json"))
    size = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d)) if os.path.isdir(d) else 0
    miss = deps()
    msg = ("Ready (runs on the CPU)." if have and not miss else
           ("Needs the Python packages: " + ", ".join(miss) + ". This check is optional." if miss else
            f"Optional: click Install to download {MODEL_ID} ({MODEL_LICENCE}, about {MODEL_MB} MB). It runs on the CPU only."))
    return {"installed": have, "dir": d, "bytes": size, "missing_packages": miss, "model": MODEL_ID, "licence": MODEL_LICENCE,
            "approx_mb": MODEL_MB, "message": msg}


def install(models_root):
    """Download the model files (only on the owner's click)."""
    miss = deps()
    if miss:
        raise RuntimeError("Needs the Python packages: " + ", ".join(miss))
    from huggingface_hub import snapshot_download
    d = model_dir(models_root)
    os.makedirs(d, exist_ok=True)
    snapshot_download(repo_id=MODEL_ID, local_dir=d, allow_patterns=FILES)
    return status(models_root)


def _load(models_root):
    d = model_dir(models_root)
    if _cache["model"] is not None and _cache["dir"] == d:
        return _cache["model"]
    import torch
    from transformers import AutoModel
    m = AutoModel.from_pretrained(d, local_files_only=True)
    m = m.to("cpu").eval()  # CPU only, by design
    _cache.update(model=m, dir=d)
    return m


def unload():
    _cache.update(model=None, dir=None)


def _tensor(img, crop=1.0):
    import numpy as np
    import torch
    img = img.convert("RGB")
    w, h = img.size
    if crop < 1.0:
        cw, ch = int(w * crop), int(h * crop)
        img = img.crop(((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch))
    img = img.resize((224, 224))
    a = (np.asarray(img).astype("float32") / 255.0 - np.array(MEAN, "float32")) / np.array(STD, "float32")
    return torch.from_numpy(a.transpose(2, 0, 1)).unsqueeze(0)


def embed(models_root, images, crops=(1.0, 0.6)):
    """L2-normalised features for PIL images (CLS + mean patch), one row per image per crop."""
    import torch
    m = _load(models_root)
    torch.set_num_threads(max(1, min(4, (os.cpu_count() or 2) // 2)))
    out = []
    with torch.no_grad():
        for im in images:
            rows = []
            for c in crops:
                hs = m(pixel_values=_tensor(im, c)).last_hidden_state[0]
                v = torch.cat([hs[0], hs[1:].mean(0)])
                rows.append((v / v.norm()).tolist())
            out.append(rows)
    return out


def cosine(a, b):
    s = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1e-9
    nb = math.sqrt(sum(y * y for y in b)) or 1e-9
    return s / (na * nb)


def best_similarity(frame_vecs, ref_vecs):
    best = -1.0
    for f in frame_vecs:
        for r in ref_vecs:
            best = max(best, cosine(f, r))
    return best


def verdict(score, th=None):
    th = th or DEFAULT_TH
    if score >= th["pass"]:
        return "pass"
    if score >= th["warn"]:
        return "warn"
    return "fail"


REF_KEYS = ("front", "three_quarter", "full_body", "sheet")


def score_project(project, models_root, resolve, frame_of, shot_ids=None, th=None):
    """frame_of(shot) -> PIL image or None (approved take's middle frame, else the start frame)."""
    from PIL import Image
    th = th or ((project.get("settings") or {}).get("check_thresholds") or {}).get("identity_sim") or DEFAULT_TH
    ref_cache, rows = {}, []
    for s in project.get("shots", []) or []:
        if shot_ids and s.get("id") not in shot_ids:
            continue
        cast = [c.get("id") if isinstance(c, dict) else c for c in s.get("cast", []) or []]
        cast = [c for c in cast if c and not str(c).startswith("?")]
        if not cast:
            continue
        img = frame_of(s)
        if img is None:
            rows.append({"shot": s.get("id"), "status": "no frame yet", "people": []})
            continue
        fv = embed(models_root, [img])[0]
        people = []
        for cid in cast:
            card = next((c for c in project.get("cast", []) if c.get("id") == cid), None)
            if not card:
                continue
            if cid not in ref_cache:
                ims = []
                for k in REF_KEYS:
                    p = (card.get("refs") or {}).get(k)
                    if p:
                        try:
                            ims.append(Image.open(resolve(p)))
                        except Exception:
                            pass
                ref_cache[cid] = [v for rows_ in embed(models_root, ims) for v in rows_] if ims else []
            if not ref_cache[cid]:
                people.append({"cast": cid, "name": card.get("name") or cid, "score": None, "verdict": "no reference image"})
                continue
            sc = round(best_similarity(fv, ref_cache[cid]), 3)
            people.append({"cast": cid, "name": card.get("name") or cid, "score": sc, "verdict": verdict(sc, th)})
        rows.append({"shot": s.get("id"), "status": "scored", "people": people})
    return {"rows": rows, "thresholds": th, "model": MODEL_ID, "device": "cpu",
            "note": "Rough similarity to the Cast reference images (DINOv2-small, CPU). Low scores are worth a look; they are not proof."}
