"""Anatomy tracking with local Grounding DINO Tiny in the isolated Studio worker."""

import subprocess
from PIL import Image
import torch


@torch.inference_mode()
def track(job, device, proposals):
    from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection

    path = job["models"]["grounding"]
    proc = AutoProcessor.from_pretrained(path, local_files_only=True)
    model = (
        AutoModelForZeroShotObjectDetection.from_pretrained(
            path, local_files_only=True, use_safetensors=True
        )
        .to(device)
        .eval()
    )
    labels = ["face", "hand", "eye", "mouth", "wristwatch"]
    cmd = [
        job["ffmpeg"],
        "-nostdin",
        "-v",
        "error",
        "-i",
        job["video"],
        "-frames:v",
        str(job["n"]),
        "-vf",
        "crop=" + ":".join(map(str, job["crop"])),
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    w, h, x, y = job["crop"]
    result = []
    with subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as movie:
        for i in range(job["n"]):
            buf = movie.stdout.read(w * h * 3)
            if len(buf) != w * h * 3:
                raise ValueError("Incomplete frames")
            if i % job.get("step", 1):
                continue
            frame = Image.frombytes("RGB", (w, h), buf)
            args = proc(images=frame, text=[labels], return_tensors="pt").to(device)
            ids = args.input_ids[0].tolist()
            stop = proc.tokenizer.convert_tokens_to_ids(".")
            pred = model(**args)
            hits = proposals(pred, frame, labels, "grounding", 0.13, (ids, stop), limit=6)
            result.append(
                [
                    (
                        r["label"],
                        round(r["score"], 2),
                        *[round(j * k) + a for j, k, a in zip(r["box"], (w, h, w, h), (x, y, 0, 0))],
                    )
                    for r in hits
                ]
            )
        if movie.wait():
            raise ValueError("Frame decode failed")
    return dict(tracks=result)
