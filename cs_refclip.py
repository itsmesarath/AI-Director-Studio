"""v2 milestone 5: the local MiniMax H3 REFERENCE-mode graph (Ref2VA) and the first-frame fallback text. Pure.

One request is EITHER reference images (this graph) OR a first/last frame (the existing FL2VA graph), never both.
The local node names images <Picture N> by input order: ref_images.ref_image_0 is <Picture 1>.
Building a graph never queues it; the server queues only after the app's QUEUE confirm.
"""
import math

try:
    from .cs_audio_graphs import H3R
except ImportError:
    from cs_audio_graphs import H3R

FPS, GRID, MIN_S, MAX_S = 24, (17, 5), 4, 15
AUDIO_MODES = ("keep_ambience", "mute")


def frames_for(seconds, fps=FPS, grid=GRID):
    """H3 frame grid 17k+5 at 24 fps, at least 5 s of frames (124), at most 15 s."""
    s = min(max(float(seconds), 5.0), float(MAX_S))
    n = int(math.ceil(s * fps - 0.25))
    a, b = grid
    return a * max(0, math.ceil((n - b) / a)) + b


def ref_graph(prof, prompt, frames, seed, images, prefix, audio="keep_ambience", cfg=None, fps=FPS, vae_tile=(512, 64, 16, 8), ref_size="match"):
    """images: absolute paths in slot order (Image 1 first). prompt: already in <Picture N> form."""
    if not images:
        raise ValueError("a reference clip needs at least one reference image")
    if len(images) > 9:
        raise ValueError("H3 takes at most 9 reference images")
    if audio not in AUDIO_MODES:
        raise ValueError("audio must be keep_ambience or mute")
    if "Image " in prompt and "<Picture" not in prompt:
        raise ValueError("the local H3 needs <Picture N> names: convert the prompt first")
    c = dict(H3R, **(cfg or {}))
    t = list(vae_tile)
    w, h = int(prof.get("width", 544)), int(prof.get("height", 960))
    g = {
        "4": {"class_type": "UNETLoader", "inputs": {"unet_name": c["unet"], "weight_dtype": "default"}},
        "5": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["4", 0], "lora_name": c["lora"], "strength_model": float(prof.get("lora_strength", 0))}},
        "6": {"class_type": "CLIPLoader", "inputs": {"clip_name": c["clip"], "type": c["clip_type"], "device": "default"}},
        "7": {"class_type": "VAELoader", "inputs": {"vae_name": c["video_vae"]}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": c["audio_vae"]}},
        "9": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"clip": ["6", 0], "vae": ["7", 0], "audio_vae": ["8", 0], "prompt": prompt,
                                                                    "width": w - w % 32, "height": h - h % 32, "length": int(frames), "ref_image_size": ref_size}},
        "10": {"class_type": "RandomNoise", "inputs": {"noise_seed": int(seed)}},
        "11": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": prof.get("sampler", "euler")}},
        "12": {"class_type": "BasicScheduler", "inputs": {"model": ["5", 0], "scheduler": prof.get("scheduler", "beta"), "steps": int(prof.get("steps", 20)), "denoise": 1.0}},
        "13": {"class_type": "BasicGuider", "inputs": {"model": ["5", 0], "conditioning": ["9", 0]}},
        "14": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["10", 0], "guider": ["13", 0], "sampler": ["11", 0], "sigmas": ["12", 0], "latent_image": ["9", 1]}},
        "15": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["14", 0], "vae": ["7", 0], "tile_size": t[0], "overlap": t[1], "temporal_size": t[2], "temporal_overlap": t[3]}},
        "17": {"class_type": "CreateVideo", "inputs": {"images": ["15", 0], "fps": float(fps)}},
        "18": {"class_type": "SaveVideo", "inputs": {"video": ["17", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}},
    }
    if audio == "keep_ambience":
        g["16"] = {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["14", 0], "vae": ["8", 0]}}
        g["17"]["inputs"]["audio"] = ["16", 0]
    for j, p in enumerate(images):
        g[str(40 + j)] = {"class_type": "CSLoadImagePath", "inputs": {"path": p}}
        g["9"]["inputs"][f"ref_images.ref_image_{j}"] = [str(40 + j), 0]
    return g


def first_frame_text(text, preamble="Use the supplied image as the exact opening frame."):
    """For a clip that switches to first-frame mode (continuity as the start frame): the compiled text without the
    REFERENCES block (no reference images are sent in that mode)."""
    out, skip = [], False
    for line in text.split("\n"):
        if line.strip() == "REFERENCES":
            skip = True
            continue
        if skip and not line.strip():
            skip = False
            continue
        if not skip:
            out.append(line)
    return (preamble + "\n" + "\n".join(out)).strip()


def graph_images(g):
    """The reference image paths a graph sends, in order (for tests and the run card)."""
    ins = g["9"]["inputs"] if g.get("9", {}).get("class_type") == "MiniMaxH3ReferenceToVideo" else {}
    keys = sorted((k for k in ins if k.startswith("ref_images.ref_image_")), key=lambda k: int(k.rsplit("_", 1)[1]))
    return [g[ins[k][0]]["inputs"]["path"] for k in keys]
