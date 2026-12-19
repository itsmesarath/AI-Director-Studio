"""Audio checks (all local): Whisper word check (MIT), ECAPA voice similarity (Apache-2.0), loudness (pyloudnorm, MIT).
job: {checks: [...], audio, text?, language?, reference?}. Measures only; grading happens in the app."""
import os
from common import main, model_dir


def _load_mono(path, sr):
    import librosa
    y, _ = librosa.load(path, sr=sr, mono=True)
    return y


def run(job):
    import numpy as np
    out = {}
    checks = job.get("checks") or ["loudness"]
    if "loudness" in checks:
        import pyloudnorm as pyln
        import soundfile as sf
        y, sr = sf.read(job["audio"], always_2d=True)
        out["lufs"] = round(float(pyln.Meter(sr).integrated_loudness(y)), 2) if len(y) > sr * 0.4 else None
        pk = float(np.max(np.abs(y))) if len(y) else 0.0
        out["peak_db"] = round(20 * np.log10(max(pk, 1e-9)), 2)
    if "words" in checks:
        import torch
        from transformers import pipeline
        asr = pipeline("automatic-speech-recognition", model=model_dir(job, "whisper-large-v3-turbo"),
                       torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                       device="cuda:0" if torch.cuda.is_available() else "cpu")
        lang = {"hi": "hindi", "sa": "sanskrit", "en": "english"}.get((job.get("language") or "")[:2])
        r = asr(_load_mono(job["audio"], 16000), generate_kwargs={"language": lang, "task": "transcribe"} if lang else {"task": "transcribe"})
        out["heard"] = r["text"].strip()
    if "voice" in checks and job.get("reference"):
        import torch
        from speechbrain.inference.speaker import EncoderClassifier
        from speechbrain.utils.fetching import LocalStrategy
        md = model_dir(job, "spkrec-ecapa-voxceleb")
        enc = EncoderClassifier.from_hparams(source=md, savedir=md, local_strategy=LocalStrategy.NO_LINK,  # no symlinks on Windows
                                             overrides={"pretrained_path": md.replace("\\", "/")},  # yaml points at the Hub; stay local
                                             run_opts={"device": "cuda:0" if torch.cuda.is_available() else "cpu"})
        a = enc.encode_batch(torch.tensor(_load_mono(job["audio"], 16000)).unsqueeze(0)).squeeze()
        b = enc.encode_batch(torch.tensor(_load_mono(job["reference"], 16000)).unsqueeze(0)).squeeze()
        out["similarity"] = round(float(torch.nn.functional.cosine_similarity(a, b, dim=0)), 3)
    return out


if __name__ == "__main__":
    main(run)
