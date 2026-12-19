"""Stable Audio 3 Small SFX (Stability AI Community Licence: free for research, non-commercial, and commercial
use under US$1M yearly revenue; commercial use needs a free registration at stability.ai/community-license.
Its T5Gemma text encoder is under the Gemma Terms of Use). Runs in its own env with the stable-audio-3 library
(MIT). Loads everything from the local model folder; never contacts the Hub."""
import json
import os

from common import main, model_dir, set_seed


def local_config(d):
    with open(os.path.join(d, "model_config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    for c in cfg["model"]["conditioning"]["configs"]:
        if c.get("type") == "t5gemma":
            sub = c["config"].pop("subfolder", None) or "t5gemma-b-b-ul2"
            c["config"].pop("repo_id", None)
            c["config"]["model_path"] = os.path.join(d, sub)
    return cfg


def run(job):
    import soundfile as sf
    import torch
    from stable_audio_3.loading_utils import load_diffusion_cond
    from stable_audio_3.model import StableAudioModel
    seed = int(job.get("seed", 1))
    set_seed(seed)
    d = model_dir(job, "stable-audio-3-small-sfx")
    cfg = local_config(d)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    half = dev == "cuda"
    m = StableAudioModel(load_diffusion_cond(cfg, os.path.join(d, "model.safetensors"), device=dev, model_half=half), cfg, dev, half)
    secs = max(1.0, min(20.0, float(job.get("seconds", 3))))
    audio = m.generate(prompt=job["prompt"], duration=secs, steps=int(job.get("steps", 8)), seed=seed)
    wav = audio[0] if audio.ndim == 3 else audio
    sf.write(job["out"], wav.to(torch.float32).clamp(-1, 1).cpu().numpy().T, int(cfg["sample_rate"]))
    return {"engine": "sa3_sfx", "seconds": round(wav.shape[-1] / cfg["sample_rate"], 2)}


if __name__ == "__main__":
    main(run)
