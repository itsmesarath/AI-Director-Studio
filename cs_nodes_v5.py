"""v5 helper nodes for in-app image generation and Reference Image Analysis. Zero cost: they only load or save.

CS Load Mask (path)   - a black/white PNG as a MASK (for masked edits; white = may change)
CS Analysis Save      - writes raw analyzer output (Depth Anything 3 / MoGe geometry, masks, text, numbers) as
                        .npz / .json into the project's profile work folder, so the app measures real values
                        instead of 8-bit previews.
"""
import json
import os

import numpy as np

import folder_paths

try:
    from . import cs_core as core
except ImportError:
    import cs_core as core

CAT = "Continuity Studio"


def _inside(ap):
    ap = os.path.abspath(ap)
    roots = [os.path.abspath(r) for r in (folder_paths.get_input_directory(), folder_paths.get_output_directory(), folder_paths.get_user_directory())]
    if not any(os.path.commonpath([ap, r]) == r for r in roots):
        raise PermissionError("path outside ComfyUI input/output/user: " + ap)
    return ap


class CSLoadMaskPath:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"path": ("STRING", {"default": "{input}/mask.png"})}}
    RETURN_TYPES = ("MASK",)
    FUNCTION = "load"
    CATEGORY = CAT
    DESCRIPTION = "Load a mask PNG by path (white = the edit may change these pixels)."

    @classmethod
    def IS_CHANGED(cls, path):
        p = core.resolve_path(path)
        return os.path.getmtime(p) if os.path.exists(p) else float("nan")

    def load(self, path):
        import torch
        from PIL import Image
        ap = _inside(core.resolve_path(path))
        m = np.asarray(Image.open(ap).convert("L"), dtype=np.float32) / 255.0
        return (torch.from_numpy(m)[None],)


def _np(t):
    try:
        return t.detach().float().cpu().numpy()
    except AttributeError:
        return np.asarray(t)


class CSAnalysisSave:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"out_dir": ("STRING", {"default": "{input}/continuity_studio/profile_work"}),
                             "key": ("STRING", {"default": "result"})},
                "optional": {"da3_geometry": ("DA3_GEOMETRY",), "moge_geometry": ("MOGE_GEOMETRY",), "mask": ("MASK",),
                             "text": ("STRING", {"forceInput": True}), "number": ("FLOAT", {"forceInput": True}),
                             "number2": ("FLOAT", {"forceInput": True})}}
    RETURN_TYPES = ()
    FUNCTION = "save"
    OUTPUT_NODE = True
    CATEGORY = CAT
    DESCRIPTION = "Save raw analyzer output (depth, normals, masks, text, numbers) for the Continuity Studio world profile."

    def save(self, out_dir, key, da3_geometry=None, moge_geometry=None, mask=None, text=None, number=None, number2=None):
        d = _inside(core.resolve_path(out_dir))
        os.makedirs(d, exist_ok=True)
        key = "".join(ch for ch in str(key) if ch.isalnum() or ch in "_-") or "result"
        arrays = {}
        if da3_geometry is not None:
            for f in ("depth", "sky", "confidence", "intrinsics", "extrinsics"):
                if isinstance(da3_geometry, dict) and da3_geometry.get(f) is not None:
                    arrays["da3_" + f] = _np(da3_geometry[f])[0].astype(np.float32)
        if moge_geometry is not None:
            for f in ("depth", "normal", "mask", "intrinsics"):
                if isinstance(moge_geometry, dict) and moge_geometry.get(f) is not None:
                    a = _np(moge_geometry[f])[0]
                    if f == "depth":
                        a = np.where(np.isfinite(a), a, np.nan)
                    arrays["moge_" + f] = a.astype(np.float32)
        if mask is not None:
            arrays["mask"] = (_np(mask).reshape(-1, *_np(mask).shape[-2:]).max(0) > 0.5).astype(np.uint8)
        if arrays:
            np.savez_compressed(os.path.join(d, key + ".npz"), **arrays)
        meta = {}
        if text is not None:
            meta["text"] = text
        if number is not None:
            meta["number"] = float(number)
        if number2 is not None:
            meta["number2"] = float(number2)
        if meta:
            with open(os.path.join(d, key + ".json"), "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
        return {"ui": {"text": [key]}}


NODE_CLASS_MAPPINGS = {"CSLoadMaskPath": CSLoadMaskPath, "CSAnalysisSave": CSAnalysisSave}
NODE_DISPLAY_NAME_MAPPINGS = {"CSLoadMaskPath": "CS Load Mask (path)", "CSAnalysisSave": "CS Analysis Save"}
