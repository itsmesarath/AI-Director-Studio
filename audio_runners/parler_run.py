"""Indic Parler-TTS (Apache-2.0, AI4Bharat). The voice is the caption: same caption + same seed = same voice.
(Parler has no reference-audio input, so a locked voice re-uses its caption and seed.)"""
from common import main, model_dir, set_seed


def run(job):
    import soundfile as sf
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer
    d = model_dir(job, "indic-parler-tts")
    dev = "cuda:0" if torch.cuda.is_available() else "cpu"
    set_seed(job.get("seed", 1))
    model = ParlerTTSForConditionalGeneration.from_pretrained(d).to(dev)
    tok = AutoTokenizer.from_pretrained(d)
    import os
    local = os.path.join(d, "description_tokenizer")  # google/flan-t5-large tokenizer (Apache-2.0), stored with the model
    dtok = AutoTokenizer.from_pretrained(local if os.path.isdir(local) else model.config.text_encoder._name_or_path)
    desc = dtok(job["description"].strip(), return_tensors="pt").to(dev)
    prompt = tok(job["text"].strip(), return_tensors="pt").to(dev)
    gen = model.generate(input_ids=desc.input_ids, attention_mask=desc.attention_mask,
                         prompt_input_ids=prompt.input_ids, prompt_attention_mask=prompt.attention_mask)
    sf.write(job["out"], gen.cpu().numpy().squeeze(), model.config.sampling_rate)
    return {"engine": "indic_parler"}


if __name__ == "__main__":
    main(run)
