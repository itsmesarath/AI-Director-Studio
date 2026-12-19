"""Reference Image Analysis worker (v5). Runs in its OWN process (never inside the ComfyUI server process).

    python cs_analysis_run.py <job.json>

job.json: {"image": abs path, "work_dir": abs path, "device": "cpu"|"cuda", "comfy_root": ComfyUI folder,
           "steps": ["da3", "moge", "geocalib", "florence", "sam2"], "concepts": [[key, text], ...],
           "da3_model": "depth_anything_3_small.safetensors", "hf_dir": folder with Florence-2-large / sam2.1-hiera-tiny,
           "geocalib_dir": folder holding the geocalib package + weights}
Writes the same files as the GPU analysis graph: da3.npz, moge.npz, moge_fov.json, geocalib.json, florence.json,
sam2_<key>.npz, plus run.json (times, device, peak memory). Each step is optional and fails soft (recorded in run.json).
CPU by default and low priority; the server only starts it while the ComfyUI queue is empty and the GPU lane is free.
"""
import json
import os
import sys
import time
import traceback


def _lowprio():
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)  # BELOW_NORMAL
        else:
            os.nice(10)
    except Exception:
        pass


def _peak_mb():
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 1e6)
    except Exception:
        return None


def main(job_path):
    with open(job_path, encoding="utf-8") as f:
        job = json.load(f)
    _lowprio()
    import numpy as np
    from PIL import Image
    work = job["work_dir"]
    os.makedirs(work, exist_ok=True)
    dev = job.get("device", "cpu")
    run = {"device": dev, "steps": {}, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    im = Image.open(job["image"]).convert("RGB")
    W, H = im.size
    steps = job.get("steps") or ["da3", "florence", "sam2", "geocalib"]

    def step(name, fn):
        t = time.time()
        try:
            info = fn() or {}
            run["steps"][name] = {"ok": True, "s": round(time.time() - t, 2), "rss_mb": _peak_mb(), **info}
        except Exception as e:
            run["steps"][name] = {"ok": False, "s": round(time.time() - t, 2), "error": f"{type(e).__name__}: {e}"[:400],
                                  "trace": traceback.format_exc()[-800:]}
        with open(os.path.join(work, "run.json"), "w", encoding="utf-8") as f:
            json.dump(run, f, indent=1)

    comfy = None

    def need_comfy():
        nonlocal comfy
        if comfy is None:
            root = job["comfy_root"]
            sys.path.insert(0, root)
            sys.argv = ["cs_analysis_run"] + (["--cpu"] if dev == "cpu" else [])
            import comfy.options
            comfy.options.enable_args_parsing()
            import comfy.cli_args  # noqa: F401
            import folder_paths  # noqa: F401
            comfy = True
        import torch
        img = torch.from_numpy(np.asarray(im, dtype=np.float32) / 255.0)[None]
        return img

    def do_da3():
        img = need_comfy()
        from comfy_extras import nodes_depth_anything_3 as da3
        name = job.get("da3_model", "depth_anything_3_small.safetensors")
        m = da3.LoadDA3Model.execute(name, "default").result[0]
        g = da3.DA3Inference.execute(m, img, 504, "upper_bound_resize", {"mode": "mono"}).result[0]
        arr = {"da3_depth": g["depth"][0].float().cpu().numpy()}
        for k in ("sky", "confidence"):
            if k in g:
                arr["da3_" + k] = g[k][0].float().cpu().numpy()
        np.savez_compressed(os.path.join(work, "da3.npz"), **arr)
        run["da3_model"] = os.path.splitext(name)[0].replace("depth_anything_3_", "da3_")
        return {"model": name}

    def do_moge():
        img = need_comfy()
        import torch.nn.functional as F
        from comfy_extras import nodes_moge as moge
        if dev == "cpu":  # keep CPU memory modest
            s = 640 / max(H, W)
            img = F.interpolate(img.movedim(-1, 1), size=(int(H * s), int(W * s)), mode="area").movedim(1, -1)
        m = moge.LoadMoGeModel.execute(job.get("moge_model", "moge_2_vitl_normal_fp16.safetensors")).result[0]
        import torch
        with torch.inference_mode():
            g = moge.MoGeInference.execute(m, img, 0 if dev == "cpu" else 9, 0.0, 1, True, True, 0).result[0]
        arr = {}
        for k in ("depth", "normal", "mask"):
            if k in g:
                a = g[k][0].detach().float().cpu().numpy()
                arr["moge_" + k] = np.where(np.isfinite(a), a, np.nan) if k == "depth" else a
        np.savez_compressed(os.path.join(work, "moge.npz"), **arr)
        fov = moge.MoGeGeometryToFOV.execute(g, "horizontal", "degrees").result[0]
        with open(os.path.join(work, "moge_fov.json"), "w") as f:
            json.dump({"number": float(fov)}, f)
        return {"hfov_deg": round(float(fov), 2)}

    def do_geocalib():
        gd = job.get("geocalib_dir") or ""
        sys.path.insert(0, gd)
        import types
        if "cv2" not in sys.modules:  # geocalib only uses cv2 to read files; we pass tensors
            sys.modules["cv2"] = types.SimpleNamespace(IMREAD_GRAYSCALE=0, IMREAD_COLOR=1)
        import torch
        from geocalib import GeoCalib
        wts = os.path.join(gd, "geocalib-pinhole.tar")
        model = GeoCalib(weights=wts if os.path.isfile(wts) else "pinhole").to(dev if dev != "cuda" or torch.cuda.is_available() else "cpu")
        t = torch.from_numpy(np.asarray(im, dtype=np.float32) / 255.0).permute(2, 0, 1).to(next(model.parameters()).device)
        r = model.calibrate(t, camera_model="pinhole")
        cam, grav = r["camera"], r["gravity"]
        roll, pitch = [float(x) for x in grav.rp.squeeze().tolist()]
        out = {"roll_deg": float(np.degrees(roll)), "pitch_deg": float(np.degrees(pitch)),
               "vfov_deg": float(np.degrees(cam.vfov.item())), "hfov_deg": float(np.degrees(cam.hfov.item())) if hasattr(cam, "hfov") else None}
        try:
            unc = {k: float(np.degrees(v.item())) for k, v in r.items() if k.endswith("uncertainty") and hasattr(v, "item") and v.numel() == 1}
            out["uncertainty"] = unc or None
        except Exception:
            pass
        if out["hfov_deg"] is None:
            vf = np.radians(out["vfov_deg"])
            out["hfov_deg"] = float(np.degrees(2 * np.arctan(np.tan(vf / 2) * W / H)))
        with open(os.path.join(work, "geocalib.json"), "w") as f:
            json.dump(out, f, indent=1)
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in out.items()}

    flor = {}

    def do_florence():
        import torch
        from transformers import AutoProcessor, Florence2ForConditionalGeneration
        d = os.path.join(job["hf_dir"], job.get("florence") or ("Florence-2-base" if job.get("device", "cpu") == "cpu" and os.path.isdir(os.path.join(job["hf_dir"], "Florence-2-base")) else "Florence-2-large"))
        proc = AutoProcessor.from_pretrained(d)
        model = Florence2ForConditionalGeneration.from_pretrained(d, torch_dtype=torch.float32).eval()

        def ask(task, text=""):
            inp = proc(text=task + text, images=im, return_tensors="pt")
            with torch.no_grad():
                ids = model.generate(**inp, max_new_tokens=256, num_beams=3, do_sample=False)
            raw = proc.batch_decode(ids, skip_special_tokens=False)[0]
            return proc.post_process_generation(raw, task=task, image_size=(W, H))[task]
        flor["caption"] = ask("<MORE_DETAILED_CAPTION>")
        flor["od"] = ask("<OD>")
        flor["grounding"] = {}
        for key, text in job.get("concepts", []):
            try:
                g = ask("<CAPTION_TO_PHRASE_GROUNDING>", text)
                flor["grounding"][key] = {"bboxes": g.get("bboxes", []), "labels": g.get("labels", [])}
            except Exception as e:
                flor["grounding"][key] = {"error": str(e)[:200]}
        with open(os.path.join(work, "florence.json"), "w", encoding="utf-8") as f:
            json.dump(flor, f, indent=1)
        return {"concepts": len(flor["grounding"])}

    def do_sam2():
        import torch
        from transformers import Sam2Model, Sam2Processor
        d = os.path.join(job["hf_dir"], "sam2.1-hiera-tiny")
        proc = Sam2Processor.from_pretrained(d)
        model = Sam2Model.from_pretrained(d).eval()
        if not flor and os.path.isfile(os.path.join(work, "florence.json")):
            flor.update(json.load(open(os.path.join(work, "florence.json"), encoding="utf-8")))
        n = 0
        for key, grd in (flor.get("grounding") or {}).items():
            boxes = (grd or {}).get("bboxes") or []
            if not boxes:
                np.savez_compressed(os.path.join(work, f"sam2_{key}.npz"), mask=np.zeros((H, W), np.uint8))
                continue
            inp = proc(images=im, input_boxes=[[list(map(float, b)) for b in boxes[:4]]], return_tensors="pt")
            with torch.no_grad():
                out = model(**inp, multimask_output=False)
            masks = proc.post_process_masks(out.pred_masks.cpu(), inp["original_sizes"])[0]
            m = (masks.float().amax(dim=(0, 1)) > 0.5).numpy().astype(np.uint8)
            np.savez_compressed(os.path.join(work, f"sam2_{key}.npz"), mask=m)
            n += 1
        return {"masks": n}

    table = {"da3": do_da3, "moge": do_moge, "geocalib": do_geocalib, "florence": do_florence, "sam2": do_sam2}
    for s in steps:
        if s in table:
            step(s, table[s])
    run["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(work, "run.json"), "w", encoding="utf-8") as f:
        json.dump(run, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
