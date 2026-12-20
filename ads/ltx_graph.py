"""Local LTX-2.5 distilled ComfyUI graph. No imports from the inference runtime."""
import json
import math
from pathlib import Path

DEFAULT = "ltx25"
HD = "ltx25_hd"
FILES = json.loads(Path(__file__).with_name("model_packs.json").read_text(encoding="utf-8"))[DEFAULT]["files"]
DENOISE = "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"
REFINE = "0.85, 0.7250, 0.4219, 0.0"
FPS = 24
GUIDED = {"cinematic": "0.963, 0.909375, 0.725, 0.421875, 0.0",
          "close": "0.909375, 0.725, 0.421875, 0.0"}


def profiles(folder_paths):
    missing = []
    for entry in FILES:
        folder, name = entry["dest"].split("/")
        path = folder_paths.get_full_path(folder, name)
        if not path or not Path(path).is_file() or Path(path).stat().st_size != entry["bytes"]:
            missing.append(name)
    return {
        DEFAULT: dict(label="LTX-2.5 · Preview", width=768, height=448, steps=8,
                      missing=[m for m in missing if m != Path(FILES[-1]["dest"]).name]),
        HD: dict(label="LTX-2.5 · Final · 2× spatial", width=1280, height=704, steps=11, missing=missing),
    }


def size(profile, aspect, hd):
    # Both sampling stages must have complete 32-pixel latent cells.
    try:
        x, y = map(float, str(aspect).split(":"))
        if not (math.isfinite(x) and math.isfinite(y) and min(x, y) > 0):
            raise ValueError
    except ValueError:
        raise ValueError("Choose a valid project aspect ratio for LTX-2.5.") from None
    grid = 64 if hd else 32
    long = profile["width"]
    short = max(2 * grid, round(long * min(x, y) / max(x, y) / grid) * grid)
    w, h = (long, short) if x >= y else (short, long)
    return dict(profile, width=w, height=h)


def graph(job, first, prefix, *, reference=None):
    """One audio/video diffusion pass per sequence (plus optional spatial refinement).
    Split decoded samples at display boundaries before encoding, excluding grid padding.
    """
    hd = job["quality"] == HD
    width, height, frames = job["width"], job["height"], job["frames"]
    scale = 2 if hd else 1
    lengths = [row["frames"] for row in job["segments"]]
    if (not 1 <= len(lengths) <= 4 or min(lengths) < 1 or frames > 1000 or
            frames != ((sum(lengths) + 7) // 8) * 8 + 1 or
            width % (32 * scale) or height % (32 * scale)):
        raise ValueError("Invalid LTX-2.5 sequence dimensions or timing.")
    nodes = {}

    def add(kind, **inputs):
        key = str(len(nodes) + 1)
        nodes[key] = {"class_type": kind, "inputs": inputs}
        return [key, 0]

    dit, encoder, video, audio, upscaler = [Path(f["dest"]).name for f in FILES]
    model = add("UNETLoader", unet_name=dit, weight_dtype="default")
    clip = add("CLIPLoader", clip_name=encoder, type="ltxv", device="default")
    vae = add("VAELoader", vae_name=video)
    sound = add("VAELoader", vae_name=audio)
    pos = add("CLIPTextEncode", clip=clip, text=job["prompt"])
    neg = add("CLIPTextEncode", clip=clip, text="")
    cond = add("LTXVConditioning", positive=pos, negative=neg, frame_rate=float(FPS))
    guider = add("LTXVDualCFGGuider", model=model, positive=cond, negative=[cond[0], 1],
                 video_cfg=1.0, audio_cfg=1.0)
    sampler = add("KSamplerSelect", sampler_name="euler_ancestral")
    guide = job.get("reference_3d")
    schedule = DENOISE
    if guide is not None or reference is not None:
        if not guide or not reference or first or guide.get("mode") not in GUIDED or (
                guide["width"], guide["height"], guide["frames"]) != (width//scale, height//scale, frames):
            raise ValueError("Check the 3D reference, opening mode and LTX sampling grid.")
        pixels = add("GetVideoComponents", video=add("LoadVideo", file=reference))
        v = add("VAEEncodeTiled", pixels=pixels, vae=vae, tile_size=512, overlap=64,
                temporal_size=64, temporal_overlap=16)
        # A full-noise start would erase the encoded camera and subject motion.
        schedule = GUIDED[guide["mode"]]
    else:
        v = add("EmptyLTXVLatentVideo", width=width//scale, height=height//scale, length=frames, batch_size=1)
    a = add("LTXVEmptyLatentAudio", audio_vae=sound, frames_number=frames, frame_rate=FPS, batch_size=1)
    if first:
        image = add("CSLoadImagePath", path=first)
        image = add("LTXVPreprocess", image=image, img_compression=18)
    for stage in range(scale):
        if stage:
            up = add("LatentUpscaleModelLoader", model_name=upscaler)
            v = add("LTXVLatentUpsampler", samples=v, upscale_model=up, vae=vae)
        if first:
            v = add("LTXVImgToVideoInplace", vae=vae, image=image, latent=v,
                    strength=1.0 if stage else 0.7, bypass=False)
        av = add("LTXVConcatAVLatent", video_latent=v, audio_latent=a)
        noise = add("RandomNoise", noise_seed=42 if stage else job["seed"])
        sigmas = add("ManualSigmas", sigmas=REFINE if stage else schedule)
        sampled = add("SamplerCustomAdvanced", noise=noise, guider=guider, sampler=sampler,
                      sigmas=sigmas, latent_image=av)
        v = add("LTXVSeparateAVLatent", av_latent=sampled)
        a = [v[0], 1]
    decoded = add("VAEDecodeTiled", samples=v, vae=vae, tile_size=512, overlap=64,
                  temporal_size=64, temporal_overlap=16)
    waveform = add("LTXVAudioVAEDecode", samples=a, audio_vae=sound)
    offset = 0
    for i, length in enumerate(lengths):
        images = add("ImageFromBatch", image=decoded, batch_index=offset, length=length)
        track = add("TrimAudioDuration", audio=waveform, start_index=offset/FPS, duration=length/FPS)
        movie = add("CreateVideo", images=images, audio=track, fps=float(FPS))
        add("SaveVideo", video=movie, filename_prefix=f"{prefix}_part{i+1:02d}", format="mp4",
            **{"format.codec": "h264"})
        offset += length
    return nodes
