"""One local, CPU-only estimate. Exit releases model memory between sets."""
import sys
import json
from pathlib import Path


def estimate(src, model_root, output):
    import numpy as np
    import torch
    from PIL import Image, ImageOps
    from transformers import DepthAnythingForDepthEstimation

    torch.set_num_threads(min(6, torch.get_num_threads()))
    with Image.open(src) as im:
        if im.width * im.height > 24000000:
            raise ValueError("The plate exceeds the set editor's size limit.")
        image = ImageOps.exif_transpose(im).convert("RGB")
    # Keep aspect and patch alignment on portrait paintings and panoramas alike.
    scale = min(518 / min(image.size), 924 / max(image.size))
    size = tuple(max(28, round(d * scale / 14) * 14) for d in image.size)
    rgb = np.asarray(image.resize(size, Image.Resampling.BICUBIC), np.float32) / 255
    cfg = json.loads((Path(model_root) / "preprocessor_config.json").read_text())
    values = (rgb - np.array(cfg["image_mean"], np.float32)) / np.array(cfg["image_std"], np.float32)
    model = DepthAnythingForDepthEstimation.from_pretrained(
        model_root, local_files_only=True, use_safetensors=True).eval()
    with torch.inference_mode():
        pred = model(pixel_values=torch.from_numpy(values).permute(2, 0, 1).unsqueeze(0)).predicted_depth[0].numpy()
    lo, hi = np.percentile(pred, [1, 99])
    if not np.isfinite(pred).all() or hi - lo < 1e-5:
        raise ValueError("No useful depth range.")
    near = np.clip((pred-lo)/(hi-lo), 0, 1)
    Image.fromarray(np.rint(near*255).astype(np.uint8)).save(output, format="PNG")


if __name__ == "__main__":
    estimate(*sys.argv[1:])
