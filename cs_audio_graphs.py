"""ComfyUI API graphs for v4 (built here, validated and queued only by the server on a confirmed click).

* ACE-Step 1.5 music (ComfyUI's own nodes; template audio_ace_step_1_5_checkpoint).
* InfiniteTalk lip-sync (ComfyUI's own WanInfiniteTalkToVideo; template video_wan2_1_infinitetalk), single speaker,
  extended in ~3.2 s chunks until the dialogue fits.
* H3 voice handoff: MiniMax H3 Ref2VA with the locked voice samples as <Audio j> references and the start frame
  anchored at frame 0 with MiniMaxH3AddGuide.
Nothing here imports ComfyUI or touches the queue.
"""
import math

ACE = {"ckpt": "ace_step_1.5_turbo_aio.safetensors", "steps": 8, "cfg": 1.0, "shift": 3.0, "sampler": "euler", "scheduler": "simple",
       "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9, "top_k": 0, "min_p": 0.0}
IT = {"unet": "Wan2_1-I2V-14B-480p_fp8_e4m3fn_scaled_KJ.safetensors", "lora": "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
      "patch": "wan2.1_infiniteTalk_single_fp16.safetensors", "w2v": "wav2vec2-chinese-base_fp16.safetensors",
      "clip": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "vae": "Wan2_1_VAE_bf16.safetensors",
      "fps": 25, "chunk_frames": 81, "motion_frames": 9, "steps": 6, "max_chunks": 5}
H3R = {"unet": "minimax_h3_ref2va_pruned_int8_convrot.safetensors", "lora": "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
       "clip": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "clip_type": "minimax",
       "video_vae": "minimax_h3_video_vae_fp16.safetensors", "audio_vae": "minimax_h3_audio_vae_fp32.safetensors"}
ACE_LANGS = {"en", "hi", "sa", "ja", "zh", "es", "fr", "de", "ko", "pt", "ru", "it", "ar", "bn", "ta", "te", "ur", "unknown"}


def ace_graph(cue, seconds, prefix, cfg=None):
    c = dict(ACE, **(cfg or {}))
    lyrics = (cue.get("lyrics") or "").strip() if cue.get("kind") == "song" else ""
    lang = (cue.get("language") or "en")[:2]
    lang = lang if lang in ACE_LANGS else "en"
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": c["ckpt"]}},
        "2": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": {
            "clip": ["1", 1], "tags": (cue.get("tags") or "").strip() or "gentle Indian classical score, bansuri, tanpura drone, soft tabla",
            "lyrics": lyrics or "[Instrumental]", "seed": int(cue.get("seed", 1)), "bpm": int(cue.get("bpm") or 90),
            "duration": float(seconds), "timesignature": str(cue.get("timesignature") or "4"), "language": lang,
            "keyscale": cue.get("keyscale") or "D minor", "generate_audio_codes": True, "cfg_scale": c["cfg_scale"],
            "temperature": c["temperature"], "top_p": c["top_p"], "top_k": c["top_k"], "min_p": c["min_p"]}},
        "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": c["shift"]}},
        "4": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": float(seconds), "batch_size": 1}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}},
        "6": {"class_type": "KSampler", "inputs": {"model": ["3", 0], "positive": ["2", 0], "negative": ["5", 0], "latent_image": ["4", 0],
                                                   "seed": int(cue.get("seed", 1)), "steps": c["steps"], "cfg": c["cfg"],
                                                   "sampler_name": c["sampler"], "scheduler": c["scheduler"], "denoise": 1.0}},
        "7": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveAudioAdvanced", "inputs": {"audio": ["7", 0], "filename_prefix": prefix, "format": "flac"}},
    }


def it_chunks(audio_s, cfg=None):
    c = dict(IT, **(cfg or {}))
    first = c["chunk_frames"] / c["fps"]
    step = (c["chunk_frames"] - c["motion_frames"]) / c["fps"]
    n = 1 if audio_s <= first else 1 + math.ceil((audio_s - first) / step)
    return min(n, c["max_chunks"])


def it_size(aspect):
    return (480, 832) if str(aspect) in ("9:16", "3:4", "4:5") else (832, 480)


def infinitetalk_graph(start_frame, audio_path, prompt, aspect, audio_s, seed, prefix, cfg=None):
    c = dict(IT, **(cfg or {}))
    w, h = it_size(aspect)
    n = it_chunks(audio_s, c)
    g = {
        "1": {"class_type": "CSLoadImagePath", "inputs": {"path": start_frame}},
        "2": {"class_type": "CSLoadAudioPath", "inputs": {"path": audio_path}},
        "3": {"class_type": "UNETLoader", "inputs": {"unet_name": c["unet"], "weight_dtype": "default"}},
        "4": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["3", 0], "lora_name": c["lora"], "strength_model": 1.0}},
        "5": {"class_type": "CLIPLoader", "inputs": {"clip_name": c["clip"], "type": "wan", "device": "default"}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["5", 0], "text": prompt}},
        "7": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["6", 0]}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": c["vae"]}},
        "9": {"class_type": "ModelPatchLoader", "inputs": {"name": c["patch"]}},
        "10": {"class_type": "AudioEncoderLoader", "inputs": {"audio_encoder_name": c["w2v"]}},
        "11": {"class_type": "AudioEncoderEncode", "inputs": {"audio_encoder": ["10", 0], "audio": ["2", 0]}},
        "12": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
    }
    prev, batch = None, None
    for k in range(n):
        b = 100 + k * 10
        it = {"model": ["4", 0], "model_patch": ["9", 0], "positive": ["6", 0], "negative": ["7", 0], "vae": ["8", 0],
              "audio_encoder_output_1": ["11", 0], "start_image": ["1", 0], "mode": "single_speaker", "width": w, "height": h,
              "length": c["chunk_frames"], "motion_frame_count": c["motion_frames"], "audio_scale": 1.0}
        if prev:
            it["previous_frames"] = prev
        g[str(b)] = {"class_type": "WanInfiniteTalkToVideo", "inputs": it}
        g[str(b + 1)] = {"class_type": "RandomNoise", "inputs": {"noise_seed": int(seed) + k}}
        g[str(b + 2)] = {"class_type": "BasicScheduler", "inputs": {"model": [str(b), 0], "scheduler": "normal", "steps": c["steps"], "denoise": 1.0}}
        g[str(b + 3)] = {"class_type": "CFGGuider", "inputs": {"model": [str(b), 0], "positive": [str(b), 1], "negative": [str(b), 2], "cfg": 1.0}}
        g[str(b + 4)] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": [str(b + 1), 0], "guider": [str(b + 3), 0], "sampler": ["12", 0],
                                                                         "sigmas": [str(b + 2), 0], "latent_image": [str(b), 3]}}
        g[str(b + 5)] = {"class_type": "VAEDecode", "inputs": {"samples": [str(b + 4), 0], "vae": ["8", 0]}}
        cur = [str(b + 5), 0]
        if batch is None:
            batch = cur
        else:
            g[str(b + 6)] = {"class_type": "ImageBatch", "inputs": {"image1": batch, "image2": cur}}
            batch = [str(b + 6), 0]
        prev = cur
    g["90"] = {"class_type": "CreateVideo", "inputs": {"images": batch, "audio": ["2", 0], "fps": float(c["fps"])}}
    g["91"] = {"class_type": "SaveVideo", "inputs": {"video": ["90", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}}
    return g, {"chunks": n, "width": w, "height": h, "fps": c["fps"], "seconds_max": round((c["chunk_frames"] + (n - 1) * (c["chunk_frames"] - c["motion_frames"])) / c["fps"], 2)}


def h3_voice_prompt(base_prompt, speakers):
    """speakers: [(name, line)] in <Audio j> order. Tells H3 whose voice each <Audio j> is."""
    tags = " ".join(f"<Audio {j + 1}> is {n}'s voice." for j, (n, _) in enumerate(speakers))
    says = " ".join(f'{n} says: "{l}"' for n, l in speakers if l)
    return f"<Picture 1> is the opening frame. {tags} {says} {base_prompt}".strip()


def h3_voice_graph(prof, prompt, frames, seed, first, voice_paths, prefix, cfg=None, fps=24, vae_tile=(512, 64, 16, 8)):
    c = dict(H3R, **(cfg or {}))
    if not voice_paths:
        raise ValueError("no locked voices for the speakers in this shot")
    if len(voice_paths) > 3:
        raise ValueError("H3 takes at most 3 voice references per shot")
    t = list(vae_tile)
    w, h = int(prof.get("width", 544)), int(prof.get("height", 960))
    g = {
        "1": {"class_type": "CSLoadImagePath", "inputs": {"path": first}},
        "4": {"class_type": "UNETLoader", "inputs": {"unet_name": c["unet"], "weight_dtype": "default"}},
        "5": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["4", 0], "lora_name": c["lora"], "strength_model": float(prof.get("lora_strength", 0))}},
        "6": {"class_type": "CLIPLoader", "inputs": {"clip_name": c["clip"], "type": c["clip_type"], "device": "default"}},
        "7": {"class_type": "VAELoader", "inputs": {"vae_name": c["video_vae"]}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": c["audio_vae"]}},
        "9": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"clip": ["6", 0], "vae": ["7", 0], "audio_vae": ["8", 0], "prompt": prompt,
                                                                    "width": w, "height": h, "length": int(frames), "ref_image_size": "match",
                                                                    "ref_images.ref_image_0": ["1", 0]}},
        "19": {"class_type": "MiniMaxH3AddGuide", "inputs": {"positive": ["9", 0], "vae": ["7", 0], "latent": ["9", 1], "image": ["1", 0], "frame_idx": 0}},
        "10": {"class_type": "RandomNoise", "inputs": {"noise_seed": int(seed)}},
        "11": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": prof.get("sampler", "euler")}},
        "12": {"class_type": "BasicScheduler", "inputs": {"model": ["5", 0], "scheduler": prof.get("scheduler", "beta"), "steps": int(prof.get("steps", 20)), "denoise": 1.0}},
        "13": {"class_type": "BasicGuider", "inputs": {"model": ["5", 0], "conditioning": ["19", 0]}},
        "14": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["10", 0], "guider": ["13", 0], "sampler": ["11", 0], "sigmas": ["12", 0], "latent_image": ["9", 1]}},
        "15": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["14", 0], "vae": ["7", 0], "tile_size": t[0], "overlap": t[1], "temporal_size": t[2], "temporal_overlap": t[3]}},
        "16": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["14", 0], "vae": ["8", 0]}},
        "17": {"class_type": "CreateVideo", "inputs": {"images": ["15", 0], "audio": ["16", 0], "fps": float(fps)}},
        "18": {"class_type": "SaveVideo", "inputs": {"video": ["17", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}},
    }
    for j, p in enumerate(voice_paths):
        g[str(30 + j)] = {"class_type": "CSLoadAudioPath", "inputs": {"path": p}}
        g["9"]["inputs"][f"ref_audios.ref_audio_{j}"] = [str(30 + j), 0]
    return g
