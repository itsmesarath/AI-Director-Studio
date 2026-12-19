"""MOSS-SoundEffect v2.0 (Apache-2.0, OpenMOSS). Text to sound effect / ambience bed."""
import os
os.environ.setdefault("TORCHDYNAMO_DISABLE", "1")  # no Triton compile on Windows
from common import main, model_dir, set_seed


def run(job):
    import torch
    from moss_soundeffect_v2 import MossSoundEffectPipeline
    set_seed(job.get("seed", 1))
    pipe = MossSoundEffectPipeline.from_pretrained(model_dir(job, "MOSS-SoundEffect-v2.0"), torch_dtype=torch.bfloat16,
                                                   device="cuda" if torch.cuda.is_available() else "cpu")
    audio = pipe(prompt=job["prompt"].strip(), seconds=max(1, min(30, float(job.get("seconds", 3)))),
                 num_inference_steps=int(job.get("steps", 50)), cfg_scale=float(job.get("cfg", 4.0)))
    import soundfile as sf  # torchaudio 2.9 save needs torchcodec; soundfile writes the same WAV
    wav = audio.detach().cpu().to(torch.float32)
    wav = wav[0] if wav.ndim == 3 else (wav.unsqueeze(0) if wav.ndim == 1 else wav)
    sf.write(job["out"], wav.clamp(-1, 1).numpy().T, int(pipe.sample_rate))
    return {"engine": "moss_sfx"}


if __name__ == "__main__":
    main(run)
