"""VoxCPM2 (Apache-2.0, OpenBMB). task 'design': voice from a description (no reference audio).
task 'line': a line in a LOCKED voice, using the app-made sample as reference (never an uploaded voice)."""
from common import main, model_dir, set_seed


def run(job):
    import soundfile as sf
    from voxcpm import VoxCPM
    set_seed(job.get("seed", 1))
    m = VoxCPM.from_pretrained(model_dir(job, "VoxCPM2"), load_denoiser=False)
    kw = dict(cfg_value=float(job.get("cfg", 2.0)), inference_timesteps=int(job.get("steps", 10)), seed=int(job.get("seed", 1)))
    text = job["text"].strip()
    if job["task"] == "design":
        text = f"({job['description'].strip()}){text}"
    else:
        # Controllable reference mode only: the locked app-made sample sets the timbre and the
        # (emotion) prefix is read as a style hint. Prompt-continuation (prompt_wav + prompt_text)
        # is NOT used: in that mode the bracketed hint is spoken aloud and lines run long.
        if job.get("emotion"):
            text = f"({job['emotion'].strip()}){text}"
        kw["reference_wav_path"] = job["reference_wav"]
    try:
        wav = m.generate(text=text, **kw)
    except TypeError:  # older builds without seed=
        kw.pop("seed", None)
        wav = m.generate(text=text, **kw)
    sf.write(job["out"], wav, m.tts_model.sample_rate)
    return {"engine": "voxcpm", "text_sent": text}


if __name__ == "__main__":
    main(run)
