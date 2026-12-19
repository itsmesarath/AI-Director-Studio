"""Shared helpers for the sidecar runners. Each runner: python <runner>.py job.json -> writes job['result']."""
import json
import os
import sys
import traceback


def load_job():
    with open(sys.argv[1], encoding="utf-8") as f:
        return json.load(f)


def write_result(job, **res):
    with open(job["result"], "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


def model_dir(job, name):
    d = os.path.join(job["model_root"], name)
    if not os.path.isdir(d):
        raise RuntimeError(f"model folder missing: {d}")
    return d


def seconds_of(path):
    import soundfile as sf
    i = sf.info(path)
    return round(i.frames / float(i.samplerate), 3), i.samplerate


def set_seed(seed):
    import random
    import numpy as np
    import torch
    seed = int(seed or 0) % (2 ** 31)
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def main(fn):
    job = load_job()
    try:
        out = dict(fn(job) or {})
        out.setdefault("out", job.get("out"))
        if out.get("out") and os.path.isfile(out["out"]):
            s, sr = seconds_of(out["out"])
            out.setdefault("seconds", s); out.setdefault("sample_rate", sr)
        write_result(job, ok=True, **out)
    except Exception as e:  # report, never retry
        write_result(job, ok=False, error=f"{type(e).__name__}: {e}"[:1500], trace=traceback.format_exc()[-3000:])
        sys.exit(1)
