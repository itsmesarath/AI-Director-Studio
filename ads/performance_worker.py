"""Offline DINOv2 appearance curves in Blender-projected regions."""

import subprocess

import numpy as np
import torch
from PIL import Image


def measure(job, device, embeddings):
    w, h = job["size"]
    count = job["frames"]
    boxes = job["boxes"]
    cmd = [
        job["ffmpeg"],
        "-nostdin",
        "-v",
        "error",
        "-i",
        job["video"],
        "-frames:v",
        str(count),
        "-vf",
        f"scale={w}:{h}:flags=area",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    raw = subprocess.run(
        cmd,
        check=True,
        stdout=subprocess.PIPE,
        timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(count, h, w, 3)
    crops = [Image.fromarray(frame[y:b, x:r]) for x, y, r, b in boxes for frame in frames]
    features = embeddings(job["models"]["dino"], crops, device).reshape(len(boxes), count, -1)
    f = torch.nn.functional.normalize(features.float(), dim=-1)
    distance = 1 - (f[:, :3].mean(1, keepdim=True) * f).sum(-1)
    jumps = 1 - (f[:, 1:] * f[:, :-1]).sum(-1)
    luma = frames.mean(axis=(1, 2, 3))
    # A quiet, narrow vertical band can separate two performances in a locked shot.
    initial = frames[0].astype(np.int16)
    activity = np.max([(np.abs(frame - initial).mean(-1) > 38).mean(0) for frame in frames], axis=0)
    return dict(
        curves=distance.tolist(),
        jumps=jumps.tolist(),
        activity=activity.tolist(),
        flicker=float(np.percentile(abs(np.diff(luma)), 95)),
        device=device,
    )
