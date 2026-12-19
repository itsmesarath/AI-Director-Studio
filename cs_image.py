"""In-app image generation (v5): engine registry with licence badges, ComfyUI API graph builders, a versioned
asset store with sidecars, lock promotion and a re-roll cap. Building a graph never queues it; queueing needs
confirm == "GENERATE" (the app's typed confirm) and the shared GPU lane (H3 always wins).

Engines live in engines_image/*.json (licence fields per report section 4). Graphs use only ComfyUI core nodes plus
this pack's CS Load Image/Mask (path) nodes, so no extra node-pack licences.
Editing-first: every engine takes the locked image as image 1; a mask (white = may change) composites the result
back onto the original so protected pixels stay byte-identical.
"""
import copy
import datetime as _dt
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REG_DIR = os.path.join(HERE, "engines_image")
CONFIRM = "GENERATE"
REROLL_CAP = 2
STEPS = ("cast", "world", "frames", "fix", "move", "layout")  # move and layout: each asked for by its own Studio dialog only
BADGE = {"green": "Apache/MIT, no territory limit", "amber": "commercial use with conditions", "red": "non-commercial or territory-excluded: disabled"}


def registry():
    out = []
    for fn in sorted(os.listdir(REG_DIR)) if os.path.isdir(REG_DIR) else []:
        if fn.endswith(".json"):
            with open(os.path.join(REG_DIR, fn), encoding="utf-8") as f:
                e = json.load(f)
            e["badge"] = badge(e)
            out.append(e)
    return out


def get(engine_id):
    e = next((x for x in registry() if x["id"] == engine_id), None)
    if not e:
        raise KeyError("unknown image engine: " + str(engine_id))
    return e


def badge(e):
    lic = e.get("licence") or {}
    if lic.get("commercial") == "no" or lic.get("territory_excluded"):
        return "red"
    if lic.get("commercial") == "yes" and not lic.get("obligations"):
        return "green"
    return "amber"


def installed(e, models_root):
    miss = []
    for f in e.get("files", []):
        if not os.path.isfile(os.path.join(models_root, f)):
            miss.append(f)
    return {"ok": not miss, "missing": miss}


def usable(e, project=None, models_root=None):
    """(ok, reason). Red engines need a written-authorization file stored in the project."""
    b = badge(e)
    if e.get("remote") and not (project or {}).get("_studio"):  # an engine run by another ComfyUI over HTTP: only AI Director Studio talks to it
        return False, "runs only in AI Director Studio, through a second ComfyUI (" + str((e.get("remote") or {}).get("default_url", "")) + ")"
    if b == "red":
        auth = ((project or {}).get("settings") or {}).get("licence_authorizations", {}).get(e["id"])
        if not auth:
            return False, "disabled: " + (e.get("licence") or {}).get("licence_id", "licence") + " is non-commercial or excludes your territory"
    if (e.get("licence") or {}).get("needs_owner_acceptance") and not ((project or {}).get("settings") or {}).get("licence_accepted", {}).get(e["id"]):
        return False, "needs the owner's own acceptance of " + e["licence"]["licence_id"] + " (Settings -> Image engines)"
    if models_root:
        st = installed(e, models_root)
        if not st["ok"]:
            return False, "model files missing: " + ", ".join(os.path.basename(m) for m in st["missing"])
    return True, ""


# ---------------------------------------------------------------- graph building
class G:
    def __init__(self):
        self.g = {}
        self.n = 0

    def add(self, cls, **inputs):
        self.n += 1
        k = str(self.n)
        self.g[k] = {"class_type": cls, "inputs": inputs}
        return k

    @staticmethod
    def o(k, i=0):
        return [k, i]


def _load_imgs(g, images, w, h):
    out = []
    for i, p in enumerate(images):
        k = g.add("CSLoadImagePath", path=p)
        if i == 0:
            k = g.add("ImageScale", image=G.o(k), upscale_method="lanczos", width=int(w), height=int(h), crop="center")
        out.append(k)
    return out


def _finish(g, base_img, decoded, mask_path, grow, prefix):
    img = decoded
    if mask_path:
        mk = g.add("CSLoadMaskPath", path=mask_path)
        if grow:
            mk = g.add("GrowMask", mask=G.o(mk), expand=int(grow), tapered_corners=True)
        img = g.add("ImageCompositeMasked", destination=G.o(base_img), source=G.o(decoded), x=0, y=0, resize_source=True, mask=G.o(mk))
    g.add("SaveImage", images=G.o(img), filename_prefix=prefix)
    return g.g


def build(engine, op):
    """op: {prompt, images:[paths], mask, seed, width, height, prefix, steps?, cfg?, variant?, loras?:[[name, w]], control?:{kind, image, strength}}"""
    fam = engine["family"]
    w, h = int(op.get("width", 768)), int(op.get("height", 1344))
    w, h = max(16, round(w / 16) * 16), max(16, round(h / 16) * 16)  # the latent grid: other sizes get cropped and drift
    imgs = list(op.get("images") or [])
    prefix = op["prefix"]
    seed = int(op.get("seed", 1))
    c = engine.get("comfy", {})
    steps = int(op.get("steps") or engine.get("defaults", {}).get("steps", 20))
    cfg = float(op.get("cfg") if op.get("cfg") is not None else engine.get("defaults", {}).get("cfg", 1.0))
    if fam == "ideogram46":
        raise ValueError("Ideogram 4.6 runs in its own ComfyUI: AI Director Studio builds that graph (ads/ideogram.py), not this one")
    g = G()
    if fam == "qwen_edit":
        if not imgs:
            raise ValueError("Qwen-Image-Edit needs image 1 (the locked plate or sheet)")
        L = _load_imgs(g, imgs[:int(engine.get("max_refs", 3))], w, h)
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        for ln, lw in (op.get("loras") if op.get("loras") is not None else engine.get("defaults", {}).get("loras", [])):
            m = g.add("LoraLoaderModelOnly", model=G.o(m), lora_name=ln, strength_model=float(lw))
        m = g.add("ModelSamplingAuraFlow", model=G.o(m), shift=3.1)
        m = g.add("CFGNorm", model=G.o(m), strength=1.0)
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="qwen_image", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        ii = {f"image{i + 1}": G.o(k) for i, k in enumerate(L)}
        if op.get("exact_ref", engine.get("defaults", {}).get("exact_ref", True)):
            # No-drift: the encoder would rescale image 1 to ~1 MP for its reference latent, which then no longer matches
            # the output size and the picture comes back shifted. Give it no VAE (vision only) and set the reference
            # latents ourselves at the exact size: image 1 as the output canvas, the others at ~1 MP on a 16 px grid.
            pos = g.add("TextEncodeQwenImageEditPlus", clip=G.o(clip), prompt=op["prompt"], **ii)
            neg = g.add("TextEncodeQwenImageEditPlus", clip=G.o(clip), prompt=op.get("negative", ""), **ii)
            for i, k in enumerate(L):
                src = k if i == 0 else g.add("ImageScaleToTotalPixels", image=G.o(k), upscale_method="lanczos", megapixels=1.0, resolution_steps=16)
                rl = g.add("VAEEncode", pixels=G.o(src), vae=G.o(vae))
                pos = g.add("ReferenceLatent", conditioning=G.o(pos), latent=G.o(rl))
                neg = g.add("ReferenceLatent", conditioning=G.o(neg), latent=G.o(rl))
        else:
            pos = g.add("TextEncodeQwenImageEditPlus", clip=G.o(clip), prompt=op["prompt"], vae=G.o(vae), **ii)
            neg = g.add("TextEncodeQwenImageEditPlus", clip=G.o(clip), prompt=op.get("negative", ""), vae=G.o(vae), **ii)
        pos = g.add("FluxKontextMultiReferenceLatentMethod", conditioning=G.o(pos), reference_latents_method="index_timestep_zero")
        neg = g.add("FluxKontextMultiReferenceLatentMethod", conditioning=G.o(neg), reference_latents_method="index_timestep_zero")
        lat = g.add("VAEEncode", pixels=G.o(L[0]), vae=G.o(vae))
        s = g.add("KSampler", model=G.o(m), seed=seed, steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple",
                  positive=G.o(pos), negative=G.o(neg), latent_image=G.o(lat), denoise=float(op.get("denoise", 1.0)))
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        return _finish(g, L[0], d, op.get("mask"), op.get("mask_grow", 8), prefix)
    if fam == "flux2_klein":
        L = _load_imgs(g, imgs[:4], w, h)
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        for ln, lw in (op.get("loras") or engine.get("defaults", {}).get("loras", [])):
            m = g.add("LoraLoaderModelOnly", model=G.o(m), lora_name=ln, strength_model=float(lw))
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="flux2", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        pos = g.add("CLIPTextEncode", clip=G.o(clip), text=op["prompt"])
        neg = g.add("ConditioningZeroOut", conditioning=G.o(pos))
        for i, k in enumerate(L):
            src = k if i == 0 else g.add("ImageScaleToTotalPixels", image=G.o(k), upscale_method="lanczos", megapixels=1.0, resolution_steps=16)
            lat = g.add("VAEEncode", pixels=G.o(src), vae=G.o(vae))
            pos = g.add("ReferenceLatent", conditioning=G.o(pos), latent=G.o(lat))
            neg = g.add("ReferenceLatent", conditioning=G.o(neg), latent=G.o(lat))
        guide = g.add("CFGGuider", model=G.o(m), positive=G.o(pos), negative=G.o(neg), cfg=cfg)
        sig = g.add("Flux2Scheduler", steps=steps, width=w, height=h)
        lat0 = g.add("EmptyFlux2LatentImage", width=w, height=h, batch_size=1)
        sm = g.add("KSamplerSelect", sampler_name="euler")
        nz = g.add("RandomNoise", noise_seed=seed)
        s = g.add("SamplerCustomAdvanced", noise=G.o(nz), guider=G.o(guide), sampler=G.o(sm), sigmas=G.o(sig), latent_image=G.o(lat0))
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        return _finish(g, L[0] if L else d, d, op.get("mask") if L else None, op.get("mask_grow", 8), prefix)
    if fam == "flux3_klein":
        L = _load_imgs(g, imgs[:10], w, h)
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="flux3", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        pos = g.add("CLIPTextEncode", clip=G.o(clip), text=op["prompt"])
        neg = g.add("ConditioningZeroOut", conditioning=G.o(pos))
        if L:
            r = g.add("ReferenceMultiLatent", positive=G.o(pos), negative=G.o(neg), vae=G.o(vae), resolution="resize",
                      **{"resolution.megapixels": 1.0}, **{f"images.image{i}": G.o(k) for i, k in enumerate(L)})
            pos, neg = r, r
            posr, negr = G.o(r, 0), G.o(r, 1)
        else:
            posr, negr = G.o(pos), G.o(neg)
        lat0 = g.add("EmptyFlux2LatentImage", width=w, height=h, batch_size=1)
        s = g.add("KSampler", model=G.o(m), seed=seed, steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple",
                  positive=posr, negative=negr, latent_image=G.o(lat0), denoise=1.0)
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        return _finish(g, L[0] if L else d, d, op.get("mask") if L else None, op.get("mask_grow", 8), prefix)
    if fam == "mage_edit":
        if not imgs:
            raise ValueError("Mage-Flow-Edit needs image 1")
        L = _load_imgs(g, imgs[:3], w, h)
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="mage", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        enc = g.add("TextEncodeMageFlowEdit", clip=G.o(clip), prompt=op["prompt"], negative_prompt=op.get("negative", ""), vae=G.o(vae),
                    width=w, height=h, batch_size=1, **{f"images.image_{i + 1}": G.o(k) for i, k in enumerate(L)})
        s = g.add("KSampler", model=G.o(m), seed=seed, steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple",
                  positive=G.o(enc, 0), negative=G.o(enc, 1), latent_image=G.o(enc, 2), denoise=1.0)
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        return _finish(g, L[0], d, op.get("mask"), op.get("mask_grow", 8), prefix)
    if fam == "joy_edit":
        if not imgs:
            raise ValueError("JoyAI-Image-Edit needs image 1")
        L = _load_imgs(g, imgs[:6], w, h)
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        m = g.add("CFGNorm", model=G.o(m), strength=1.0, pre_cfg=True)
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="joyimage", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        ii = {f"images.image{i}": G.o(k) for i, k in enumerate(L)}
        pos = g.add("TextEncodeJoyImageEdit", clip=G.o(clip), prompt=op["prompt"], vae=G.o(vae), **ii)
        neg = g.add("TextEncodeJoyImageEdit", clip=G.o(clip), prompt=op.get("negative", ""), vae=G.o(vae), **ii)
        lat0 = g.add("EmptySD3LatentImage", width=w, height=h, batch_size=1)
        s = g.add("KSampler", model=G.o(m), seed=seed, steps=steps, cfg=cfg, sampler_name="euler", scheduler="normal",
                  positive=G.o(pos), negative=G.o(neg), latent_image=G.o(lat0), denoise=1.0)
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        return _finish(g, L[0], d, op.get("mask"), op.get("mask_grow", 8), prefix)
    if fam == "qwen_t2i_control":
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="qwen_image", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        ctl = op.get("control") or {}
        if ctl.get("image"):
            ci = g.add("CSLoadImagePath", path=ctl["image"])
            ci = g.add("ImageScale", image=G.o(ci), upscale_method="lanczos", width=w, height=h, crop="center")
            if ctl.get("kind") == "canny":
                ci = g.add("Canny", image=G.o(ci), low_threshold=0.1, high_threshold=0.2)
            patch = g.add("ModelPatchLoader", name=c["control_" + ctl.get("kind", "depth")])
            m = g.add("QwenImageDiffsynthControlnet", model=G.o(m), model_patch=G.o(patch), vae=G.o(vae), image=G.o(ci), strength=float(ctl.get("strength", 0.8)))
        m = g.add("ModelSamplingAuraFlow", model=G.o(m), shift=3.1)
        pos = g.add("CLIPTextEncode", clip=G.o(clip), text=op["prompt"])
        neg = g.add("CLIPTextEncode", clip=G.o(clip), text=op.get("negative", " "))
        lat0 = g.add("EmptySD3LatentImage", width=w, height=h, batch_size=1)
        s = g.add("KSampler", model=G.o(m), seed=seed, steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple",
                  positive=G.o(pos), negative=G.o(neg), latent_image=G.o(lat0), denoise=1.0)
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        if imgs and op.get("mask"):  # a fresh plate composited only inside the mask; the rest stays the base image
            L = _load_imgs(g, imgs[:1], w, h)
            return _finish(g, L[0], d, op.get("mask"), op.get("mask_grow", 8), prefix)
        g.add("SaveImage", images=G.o(d), filename_prefix=prefix)
        return g.g
    if fam == "qwen21_control":
        # Draw the layout (after the trial of 2026-11-19): Qwen Image 2.1 with its reference pictures (image 1 the place as
        # the frame cuts it, then each boxed person), held to the place's lines by the Fun ControlNet. The lines can be
        # blanked where a person goes (control.blank, a mask: white = no lines), so the figure is not drawn as a wall.
        d = engine.get("defaults", {})
        ctl = op.get("control") or {}
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        m = g.add("QwenImage21Cache", model=G.o(m), device=d.get("cache_device", "auto"), dtype=d.get("cache_dtype", "default"))
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="qwen_image", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        L = _load_imgs(g, imgs[:int(engine.get("max_refs", 4))], w, h)
        ctrl = None
        if ctl.get("image"):
            ctrl = g.add("CSLoadImagePath", path=ctl["image"])
            ctrl = g.add("ImageScale", image=G.o(ctrl), upscale_method="lanczos", width=w, height=h, crop="center")
        elif L:
            ctrl = L[0]
        if ctrl:
            if ctl.get("kind", "canny") == "canny":
                ctrl = g.add("Canny", image=G.o(ctrl), low_threshold=float(ctl.get("low", d.get("canny_low", 0.2))), high_threshold=float(ctl.get("high", d.get("canny_high", 0.5))))
            if ctl.get("blank"):
                mk = g.add("CSLoadMaskPath", path=ctl["blank"])
                black = g.add("EmptyImage", width=w, height=h, batch_size=1, color=0)
                ctrl = g.add("ImageCompositeMasked", destination=G.o(ctrl), source=G.o(black), x=0, y=0, resize_source=False, mask=G.o(mk))
            patch = g.add("ModelPatchLoader", name=c["control"])
            m = g.add("QwenImageDiffsynthControlnet", model=G.o(m), model_patch=G.o(patch), vae=G.o(vae), image=G.o(ctrl),
                      strength=float(ctl.get("strength", d.get("strength", 0.7))), start_percent=float(ctl.get("start", d.get("start", 0.0))),
                      end_percent=float(ctl.get("end", d.get("end", 0.5))))
        enc = g.add("TextEncodeQwenImage21", clip=G.o(clip), vae=G.o(vae), prompt=op["prompt"], negative_prompt=op.get("negative", ""),
                    resolution=int(d.get("resolution", 1024)), **{f"images.image_{i + 1}": G.o(k) for i, k in enumerate(L)})
        lat0 = g.add("EmptyLatentImage", width=w, height=h, batch_size=1)
        s = g.add("KSampler", model=G.o(m), seed=seed, steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple",
                  positive=G.o(enc, 0), negative=G.o(enc, 1), latent_image=G.o(lat0), denoise=1.0)
        dec = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        _finish(g, L[0] if L else dec, dec, None, 0, prefix)
        if ctrl:
            g.add("SaveImage", images=G.o(ctrl), filename_prefix=prefix + "_control_")
        return g.g
    if fam == "minimax_h3_image":
        # After ComfyUI's own template (image_minimax_h3_image_edit / _t2i), without the optional prompt-enhancer model.
        # Pictures are <Picture 1>, <Picture 2>, ... in the prompt; picture 1 is the one that is edited.
        L = _load_imgs(g, imgs[:int(engine.get("max_refs", 4))], w, h)
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="minimax", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        ii = {f"images.image_{i + 1}": G.o(k) for i, k in enumerate(L)}
        pos = g.add("MiniMaxH3ImageConditioning", clip=G.o(clip), vae=G.o(vae), prompt=op["prompt"], width=w - w % 32, height=h - h % 32, **ii)
        neg = g.add("ConditioningZeroOut", conditioning=G.o(pos))
        s = g.add("KSampler", model=G.o(m), seed=seed, steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple",
                  positive=G.o(pos), negative=G.o(neg), latent_image=G.o(pos, 1), denoise=1.0)
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        return _finish(g, L[0] if L else d, d, op.get("mask") if L else None, op.get("mask_grow", 8), prefix)
    if fam == "p_h3_image":
        # After ComfyUI's own template (image_p_h3_image_edit), without the optional prompt upsampler: the H3 video
        # model with the p-h3-image LoRA, flow shift 1/1, a fixed 8-step sigma list and no CFG. Picture 1 is edited.
        dflt = engine.get("defaults", {})
        L = _load_imgs(g, imgs[:int(engine.get("max_refs", 4))], w, h)
        m = g.add("UNETLoader", unet_name=c["unet"], weight_dtype="default")
        m = g.add("LoraLoaderModelOnly", model=G.o(m), lora_name=c["lora"], strength_model=1.0)
        m = g.add("MiniMaxH3SigmaShift", model=G.o(m), shift_video=1.0, shift_audio=1.0)
        clip = g.add("CLIPLoader", clip_name=c["clip"], type="minimax", device="default")
        vae = g.add("VAELoader", vae_name=c["vae"])
        ii = {f"images.image_{i + 1}": G.o(k) for i, k in enumerate(L)}
        pos = g.add("PH3ImageConditioning", clip=G.o(clip), vae=G.o(vae), prompt=op["prompt"], width=w - w % 32, height=h - h % 32, **ii)
        guide = g.add("BasicGuider", model=G.o(m), conditioning=G.o(pos))
        sig = g.add("ManualSigmas", sigmas=dflt["sigmas"])
        sm = g.add("KSamplerSelect", sampler_name=dflt.get("sampler", "er_sde"))
        nz = g.add("RandomNoise", noise_seed=seed)
        s = g.add("SamplerCustomAdvanced", noise=G.o(nz), guider=G.o(guide), sampler=G.o(sm), sigmas=G.o(sig), latent_image=G.o(pos, 1))
        d = g.add("VAEDecode", samples=G.o(s), vae=G.o(vae))
        return _finish(g, L[0] if L else d, d, op.get("mask") if L else None, op.get("mask_grow", 8), prefix)
    raise ValueError("unknown engine family " + fam)


def graph_models(graph):
    """Model files a graph loads (for the confirm card and the sidecar)."""
    out = []
    for n in graph.values():
        for k in ("unet_name", "clip_name", "vae_name", "lora_name", "name", "ckpt_name", "model_name"):
            if k in n["inputs"] and isinstance(n["inputs"][k], str):
                out.append(n["inputs"][k])
    return out


# ---------------------------------------------------------------- prompts from locked data
def cast_prompt(card, view, extra=""):
    ident = (card.get("identity_line") or "").strip()
    nv = card.get("never_changes") or []
    p = (f"Redraw the character from image 1 as a single {view} on a plain light background, one character only, "
         f"same flat 2D cel style, same proportions, same colours and the same costume as image 1. {card.get('name', '')}: {ident}")
    if nv:
        p += " Keep exactly: " + "; ".join(nv) + "."
    if extra:
        p += " " + extra.strip()
    return p


def world_prompt(loc, standpoint, profile_sentence="", task="derived view", extra=""):
    sp = (loc.get("standpoints") or {}).get(standpoint or "", {})
    fixed = sp.get("fixed_description") or loc.get("fixed_description", "")
    p = f"{task}: keep the same place as image 1, painted environment, no people. {fixed}".strip()
    if loc.get("light_line"):
        p += " Light: " + loc["light_line"].strip()
    if profile_sentence:
        p += " " + profile_sentence
    if loc.get("never_changes"):
        p += " Never: " + "; ".join(loc["never_changes"]) + "."
    if extra:
        p += " " + extra.strip()
    return p


def _prompting():
    try:
        from . import cs_prompting as PR
    except ImportError:
        import cs_prompting as PR
    return PR


def frame_prompt(project, shot, cards, loc, profile_sentence="", extra=""):
    PR = _prompting()
    parts = []
    if project.get("style_line"):
        parts.append(project["style_line"].strip())
    parts.append("Keep the background of image 1 exactly; add only the characters." if cards else "Keep image 1.")
    for i, c in enumerate(cards):
        parts.append(f"{c.get('name')} (from image {i + 2}): {(c.get('identity_line') or '').strip()}")
    if shot.get("action"):
        parts.append(shot["action"].strip())
    # prompting look: focus (aperture), light preset, atmosphere; empty for shots without these settings
    lk = PR.look(project, dict(shot, cast=shot.get("cast") or [{"id": c.get("id")} for c in cards]))
    look = ", ".join(x for x in (lk["dof"], lk["line"]) if x)
    if look:
        parts.append("Look: " + look + ".")
    if profile_sentence:
        parts.append(profile_sentence)
    nv = [n for c in cards for n in (c.get("never_changes") or [])] + list((loc or {}).get("never_changes", []))
    if nv:
        parts.append("Never: " + "; ".join(nv) + ".")
    if extra:
        parts.append(extra.strip())
    return "\n".join(parts)


# ---------------------------------------------------------------- versioned store + sidecars
def _slug(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(s or "x")).strip("_") or "x"


def asset_rel(kind, owner_id, name):
    """cast/<id>/<kind>_v###.png, world/<id>/<standpoint>_v###.png, frames/<shot>/start_v###.png"""
    return f"{kind}/{_slug(owner_id)}/{_slug(name)}"


def next_version_path(base_abs, rel_stem, ext=".png"):
    d = os.path.join(base_abs, os.path.dirname(rel_stem))
    os.makedirs(d, exist_ok=True)
    stem = os.path.basename(rel_stem)
    vs = [int(m.group(1)) for f in os.listdir(d) for m in [re.fullmatch(re.escape(stem) + r"_v(\d{3})\.[a-z]+", f)] if m]
    v = (max(vs) if vs else 0) + 1
    return os.path.join(d, f"{stem}_v{v:03d}{ext}"), v


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def store(src_abs, base_abs, rel_stem, sidecar, locked_paths=()):
    """Copy a finished output into the versioned store with a sidecar .json. Never overwrites, never touches locked files."""
    import shutil
    dst, v = next_version_path(base_abs, rel_stem, os.path.splitext(src_abs)[1].lower() or ".png")
    if os.path.abspath(dst) in {os.path.abspath(p) for p in locked_paths} or os.path.exists(dst):
        raise FileExistsError("refused: would overwrite " + dst)
    shutil.copy2(src_abs, dst)
    sc = dict(sidecar, version=v, file=os.path.basename(dst), sha256=sha256_file(dst), stored=_dt.datetime.now().isoformat(timespec="seconds"),
              approved_by=None, approved_at=None)
    with open(os.path.splitext(dst)[0] + ".json", "w", encoding="utf-8") as f:
        json.dump(sc, f, indent=1, ensure_ascii=False)
    return dst, v, sc


def rerolls_used(project, target):
    return sum(1 for j in (project.get("image_jobs") or []) if j.get("target") == target and j.get("op") == "reroll")


def promote(entry_list, path_token, by):
    """Promote to locked: an explicit click. Bumps the lock version, archives the previous locked one."""
    now = _dt.datetime.now().isoformat(timespec="seconds")
    prev = [e for e in entry_list if e.get("locked")]
    for e in prev:
        e["locked"] = False
        e["archived"] = now
    lv = max([e.get("lock_version", 0) for e in entry_list] or [0]) + 1
    e = next((x for x in entry_list if x.get("path") == path_token), None)
    if e is None:
        e = {"path": path_token}
        entry_list.append(e)
    e.update(locked=True, lock_version=lv, locked_by=by, locked_at=now)
    return e
