"""OmniVoice (Apache-2.0, k2-fsa). 'design': voice from attributes; 'line': locked voice from its app-made sample
(ref_text is always given, so no ASR model is loaded); 'duration' fits the line to an exact length in seconds."""
from common import main, model_dir, set_seed


def run(job):
    import soundfile as sf
    import torch
    from omnivoice import OmniVoice
    set_seed(job.get("seed", 1))
    m = OmniVoice.from_pretrained(model_dir(job, "OmniVoice"), device_map="cuda:0" if torch.cuda.is_available() else "cpu",
                                  dtype=torch.float16 if torch.cuda.is_available() else torch.float32)
    kw = {"num_step": int(job.get("steps", 32))}
    if job.get("duration_s"):
        kw["duration"] = float(job["duration_s"])
        kw["postprocess_output"] = False  # keep the exact length (post-processing trims silence)
    if job["task"] == "design":
        kw["instruct"] = (job.get("instruct") or job["description"]).strip()  # fixed OmniVoice item list
    else:
        if not job.get("reference_text"):
            raise RuntimeError("locked voice has no sample text; remake the sample")
        kw["ref_audio"] = job["reference_wav"]
        kw["ref_text"] = job["reference_text"]
    audio = m.generate(text=job["text"].strip(), **kw)
    sf.write(job["out"], audio[0], 24000)
    return {"engine": "omnivoice", "fit_to_s": kw.get("duration")}


if __name__ == "__main__":
    main(run)
