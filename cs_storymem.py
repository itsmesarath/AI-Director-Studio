"""StoryMem test engine (Wan 2.2 I2V A14B + StoryMem MI2V memory LoRA), run on a SEPARATE test ComfyUI.

StoryMem (Kevin-thu/StoryMem, arXiv 2512.19539) generates each shot from a memory bank of keyframes of the earlier shots.
Its weights are CC BY-NC 4.0: clips made with it are for tests only and can never be assembled into the series
(Assemble skips any take marked nc_test). The node that feeds the memory is WanVideoAddStoryMemLatents in kijai's
ComfyUI-WanVideoWrapper (Apache-2.0), which lives only in the test ComfyUI so the live install stays unchanged.

Pure logic here (memory choice, graphs); the server does the file work, the GPU lane and the two-stage run.
One confirmed run = stage 1 (high noise) + stage 2 (low noise) of the same clip. Nothing retries.
"""
import os

ENGINE = "storymem"
MEM_FIRST, MEM_LAST, MEM_MAX = 3, 5, 8  # StoryMem's rule: the first 3 keyframes + the latest 5


def is_storymem(model):
    return (model or {}).get("engine") == ENGINE


def keyframe_indices(n_frames):
    """First, middle and last frame of a clip (StoryMem keeps 3 keyframes per shot)."""
    if n_frames <= 0:
        return []
    return sorted({0, (n_frames - 1) // 2, n_frames - 1})


def usable_take(shot):
    """The approved take, else the newest made one. Test (nc) takes never feed memory of later shots unless nothing else exists."""
    takes = [t for t in (shot.get("takes") or []) if t.get("path") and str(t.get("status", "")).startswith("made")]
    aid = shot.get("approved_take")
    for t in takes:
        if t.get("id") == aid:
            return t
    clean = [t for t in takes if not t.get("nc_test")]
    return (clean or takes or [None])[-1]


def memory_sources(ordered_shots, shot_id):
    """[(shot_id, take)] for every shot BEFORE shot_id (story order) that has a usable take."""
    out = []
    for s in ordered_shots:
        if s["id"].lower() == str(shot_id).lower():
            break
        t = usable_take(s)
        if t:
            out.append((s["id"], t))
    return out


def pick_memory(frames):
    """frames: list in story order. Keep the first 3 and the latest 5 (no duplicates), at most 8."""
    if len(frames) <= MEM_MAX:
        return list(frames)
    return list(frames[:MEM_FIRST]) + list(frames[-MEM_LAST:])


def frames_for(seconds, fps=16, grid=(4, 1), max_frames=97):
    """Wan wants 4k+1 frames; at 16 fps 81 frames = 5 s (the trained length), 97 = about 6 s (the engine's cap)."""
    n = int(round(float(seconds) * fps))
    k = max(1, round((n - grid[1]) / grid[0]))
    return min(max_frames, k * grid[0] + grid[1])


def graph(stage, cfg, prompt, negative, start_image, memory_images, frames, seed, prefix, latent_file=None):
    """API graph for one stage. stage 'high' ends in SaveLatent; stage 'low' loads it and saves the video.
    cfg: the engine's 'comfy' block (model files, sizes, steps, lora strengths). Image names are relative to the test
    ComfyUI's input folder."""
    if stage not in ("high", "low"):
        raise ValueError("stage must be high or low")
    if not memory_images:
        raise ValueError("StoryMem needs at least one memory frame")
    W, H = int(cfg.get("width", 480)), int(cfg.get("height", 832))
    steps, split = int(cfg.get("steps", 4)), int(cfg.get("split_step", 2))
    unet, fast, story = cfg[f"unet_{stage}"], cfg[f"lightning_{stage}"], cfg[f"storymem_{stage}"]
    g = {
        "vae": {"class_type": "WanVideoVAELoader", "inputs": {"model_name": cfg.get("vae", "Wan2_1_VAE_bf16.safetensors"), "precision": "bf16"}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": cfg.get("text_encoder", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"), "type": "wan"}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": prompt}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": negative or ""}},
        "txt": {"class_type": "WanVideoTextEmbedBridge", "inputs": {"positive": ["pos", 0], "negative": ["neg", 0]}},
        "start": {"class_type": "LoadImage", "inputs": {"image": start_image}},
        "i2v": {"class_type": "WanVideoImageToVideoEncode", "inputs": {"width": W, "height": H, "num_frames": int(frames), "noise_aug_strength": 0.0,
                "start_latent_strength": 1.0, "end_latent_strength": 1.0, "force_offload": True, "vae": ["vae", 0], "start_image": ["start", 0],
                "fun_or_fl2v_model": True, "tiled_vae": False}},
        "lora1": {"class_type": "WanVideoLoraSelect", "inputs": {"lora": fast, "strength": float(cfg.get("lightning_strength", 1.0)),
                  "low_mem_load": True, "merge_loras": False}},
        "lora2": {"class_type": "WanVideoLoraSelect", "inputs": {"lora": story, "strength": float(cfg.get("storymem_strength", 1.2)),
                  "prev_lora": ["lora1", 0], "low_mem_load": True, "merge_loras": False}},
        "swap": {"class_type": "WanVideoBlockSwap", "inputs": {"blocks_to_swap": int(cfg.get("blocks_to_swap", 32)), "offload_img_emb": False, "offload_txt_emb": False}},
        "model": {"class_type": "WanVideoModelLoader", "inputs": {"model": unet, "base_precision": "bf16", "quantization": "fp8_e4m3fn_scaled",
                  "load_device": "offload_device", "attention_mode": "sdpa", "block_swap_args": ["swap", 0], "lora": ["lora2", 0]}},
    }
    prev = None
    for i, m in enumerate(memory_images):
        g[f"m{i}"] = {"class_type": "LoadImage", "inputs": {"image": m}}
        if prev is None:
            prev = [f"m{i}", 0]
        else:
            g[f"b{i}"] = {"class_type": "ImageBatch", "inputs": {"image1": prev, "image2": [f"m{i}", 0]}}
            prev = [f"b{i}", 0]
    g["mem"] = {"class_type": "WanVideoAddStoryMemLatents", "inputs": {"vae": ["vae", 0], "embeds": ["i2v", 0], "memory_images": prev,
                "rope_negative_offset": False, "rope_negative_offset_frames": 5}}
    s = {"model": ["model", 0], "image_embeds": ["mem", 0], "text_embeds": ["txt", 0], "steps": steps, "cfg": 1.0,
         "shift": float(cfg.get("shift", 5.0)), "seed": int(seed), "force_offload": True, "scheduler": cfg.get("scheduler", "euler"), "riflex_freq_index": 0}
    if stage == "high":
        s.update(start_step=0, end_step=split)
        g["samp"] = {"class_type": "WanVideoSampler", "inputs": s}
        g["save"] = {"class_type": "SaveLatent", "inputs": {"samples": ["samp", 0], "filename_prefix": prefix + "_high"}}
    else:
        if not latent_file:
            raise ValueError("stage low needs the stage 1 latent")
        g["lat"] = {"class_type": "LoadLatent", "inputs": {"latent": latent_file}}
        s.update(start_step=split, end_step=-1, samples=["lat", 0], add_noise_to_samples=False)
        g["samp"] = {"class_type": "WanVideoSampler", "inputs": s}
        g["dec"] = {"class_type": "WanVideoDecode", "inputs": {"vae": ["vae", 0], "samples": ["samp", 0], "enable_vae_tiling": True,
                    "tile_x": 272, "tile_y": 272, "tile_stride_x": 144, "tile_stride_y": 128}}
        g["vid"] = {"class_type": "CreateVideo", "inputs": {"images": ["dec", 0], "fps": float(cfg.get("fps", 16))}}
        g["out"] = {"class_type": "SaveVideo", "inputs": {"video": ["vid", 0], "filename_prefix": prefix, "format": "mp4"}}
    return g


def run_card_lines(model, n_memory, frames):
    c = model.get("comfy") or {}
    return [f"StoryMem TEST engine - licence {model.get('licence', 'CC BY-NC 4.0')}: test only, never for the series (Assemble skips it).",
            f"Runs on the test ComfyUI at {model.get('remote_url')} (two stages, ~9 min on this laptop), {c.get('width', 480)}x{c.get('height', 832)}, "
            f"{frames} frames at {c.get('fps', 16)} fps.",
            f"Memory: {n_memory} keyframes from the earlier shots (first 3 + latest 5)."]


def remote_dirs(model):
    base = (model.get("remote_base") or "").replace("/", os.sep)
    if not base:
        raise ValueError("the StoryMem engine needs remote_base (the test ComfyUI's base folder)")
    return os.path.join(base, "input"), os.path.join(base, "output")
