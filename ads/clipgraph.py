"""AI Director Studio: changes to the clip's ComfyUI graph that need no ComfyUI to write, so they are tested here.

The runner (comfy_runner.ComfyRunner._clip_graph) takes the old app's first-frame graph (cs_server._h3_api) and changes
it with the three functions here: enlarge (the 2x test), two_stage, and carry (a clip that carries on from the one
before). They work on that graph's node numbers, so tests/test_ads_w2_graph.py builds the real graph from the old
app's source and checks every one of them against it.

two_stage is the wiring of the latent upscaler's own author (LBH-123-AI's image-to-video example workflow, read on
2026-11-15), rebuilt with ComfyUI's own nodes only. A latent upscaler on its own adds nothing (the 2x test of
2026-11-15 was softer than a plain resize); it belongs in the middle of one sampling run:

  1. the first 4 steps of an 8-step "simple" schedule at half the size. On H3's own shift of 12 that schedule runs
     1.0, 0.988, 0.973, 0.952, 0.923, ... so these steps only lay out the picture;
  2. the sampler's clean estimate (its second output) is enlarged 2x by the upscaler, the size it was trained at;
  3. the same seed's noise is put back and 3 steps are sampled at the full size: 0.9035, 0.6316, 0.3158, 0.

The 4-step turbo LoRA is on for both halves, the sampler is euler, and attention runs on ComfyUI's INT8 backend, as
in that workflow. Its sigma-shift node is left out: it sets 12 / 3, which is what ComfyUI gives H3 already.
Building the graph queues nothing.
"""

import os

TWO_STAGE = {"of_steps": 8, "first_steps": 4, "sigmas": "0.9035, 0.6316, 0.3158, 0.0", "attention": "comfy kitchen attention"}


def two_stage_profile(final, model, about=""):
    """The profile for a clip at `final`'s size made in two stages; `model` is the latent upscaler's file name."""
    w, h = int(final["width"]), int(final["height"])
    if w % 32 or h % 32:
        raise ValueError("a two-stage clip needs a size that halves onto H3's 16 pixel grid")
    last = len(TWO_STAGE["sigmas"].split(",")) - 1
    return {"width": w, "height": h, "steps": last, "lora_strength": 1.0, "sampler": "euler", "scheduler": "simple",
            "label": "Final size in two stages (a test): the first steps at half size, the last steps at full size",
            "two_stage": dict(TWO_STAGE, model=model, width=w // 2, height=h // 2, about=about)}


def enlarge(g, up):
    """The 2x test quality, in place: enlarge the sampled latent, then decode the picture at the larger size. The sound part
    of the latent passes through untouched, and the sound is decoded from the sampler's own latent (node 16 is not touched)."""
    for k in ("14", "15"):
        if k not in g:
            raise ValueError("this is not the first-frame clip graph")
    g["23"] = {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": up["model"]}}
    g["24"] = {"class_type": "MiniMaxH3LatentUpscaleWithModel", "inputs": {"model": ["23", 0], "samples": ["14", 0], "width": int(up["width"]), "height": int(up["height"])}}
    g["15"]["inputs"]["samples"] = ["24", 0]
    return g


def carry(g, video_rel, sound=False):
    """A carried join, in place, with ComfyUI's own nodes only: no first frame; the last frames of the clip before (22, or
    39 with their sound) are pinned at frame 0 by Add Guide. `video_rel` is that file's name inside ComfyUI's input folder,
    where Load Video reads it (the runner copies it there). Add Guide gives back the conditioning only, so the guider
    reads it and the sampler keeps node 9's latent.
    Not for a graph that was enlarged or made in two stages: the first stage of a two-stage graph is a copy of node 9 with
    its first frame, which a carried clip does not have, and a carried clip has to be the size of the clip before. The
    run card refuses both (shotruns.clip_dry_run); this is the same refusal for whoever builds a graph another way."""
    for k in ("1", "7", "8", "9", "13"):
        if k not in g:
            raise ValueError("this is not the first-frame clip graph")
    if any(n.get("class_type") == "MiniMaxH3LatentUpscaleWithModel" for n in g.values()):
        raise ValueError("a clip that carries on from the clip before cannot be enlarged or made in two stages")
    del g["1"]
    g["9"]["inputs"].pop("first_frame", None)
    g["20"] = {"class_type": "LoadVideo", "inputs": {"file": video_rel}}
    g["21"] = {"class_type": "GetVideoComponents", "inputs": {"video": ["20", 0]}}
    guide = {"positive": ["9", 0], "latent": ["9", 1], "frame_idx": 0, "vae": ["7", 0], "image": ["21", 0]}
    if sound:
        guide.update(audio_vae=["8", 0], audio=["21", 1])
    g["22"] = {"class_type": "MiniMaxH3AddGuide", "inputs": guide}
    g["13"]["inputs"]["conditioning"] = ["22", 0]
    return g


# ---------------------------------------------------------------- pi-H3: the few-step H3 (added 2026-12-11)
# pi-H3 1.5 makes an H3 clip in 2 or 4 steps (ComfyUI-piFlow's adapters on the FL2VA model, with Spark attention for the
# 5080's SM120). Measured on this laptop (2026-12-09 to 12-11): a 5.2 s clip at 544 x 960 in 60 to 90 s once the models are
# loaded. First-frame conditioning is the default. A closing guide is optional and can affect camera movement.
HD_MODEL = "RealESRGAN_x4plus_anime_6B.pth"


PIH3 = {
    "unet": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "video_vae": "minimax_h3_video_vae_int8_convrot.safetensors",
    "adapters": {2: "pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors", 4: "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors"},
    "nodes": ("Load LakonLab Adapter", "pi-Flow Scheduler", "DWD Decode", "MiniMaxH3SigmaShift", "MiniMaxH3SparkAttentionSM120"),
    "shift": {"shift_video": 12, "shift_audio": 3},
    # the Spark attention settings of the official pi-H3 workflow (read 2026-12-09), unchanged
    "spark": {"mode": "speed", "warmup_mode": "warmup_ratio", "warmup_ratio": 0, "warmup_steps": 4, "topk_mode": "topk_ratio", "topk_ratio": 0.2,
              "topk_blocks": 228, "dense_layers": 0, "min_tokens": 12288, "strict": True, "dense_backend": "inherit", "tail_granularity": "query",
              "reblock_layout": "q_reuse_k", "sparse_scope": "target-video", "producer_chunk": 16384, "chunk_path": "none"},
}


def use_spark():
    return os.environ.get("ADS_H3_ATTENTION")!="dense"


def pih3_profile(draft, steps):
    """The profile for a pi-H3 clip at `draft`'s size in 2 or 4 steps. The size is the Preview size: that is the size it was tested at."""
    if steps not in PIH3["adapters"]:
        raise ValueError("pi-H3 has a 2-step and a 4-step adapter")
    return {"width": int(draft["width"]), "height": int(draft["height"]), "steps": steps, "sampler": "euler", "scheduler": "pi-flow",
            "label": f"pi-H3, {steps} steps: fast, from the first frame only (a test)",
            "pih3": {"steps": steps, "adapter": PIH3["adapters"][steps], "unet": PIH3["unet"], "video_vae": PIH3["video_vae"]}}


def pih3(g, p):
    """pi-H3, in place, on the first-frame clip graph: the model goes through the LakonLab adapter for `p['steps']`, H3's sigma shift and
    Spark attention; the scheduler is pi-Flow's; the picture is decoded by DWD Decode. The first frame is scaled to the clip's size
    (a still of another size would otherwise be cropped by the node). Nodes 1 (frame), 4 (model), 7 (video VAE), 9, 13, 14 stay."""
    for k in ("1", "4", "5", "7", "9", "12", "13", "14", "15"):
        if k not in g:
            raise ValueError("this is not the first-frame clip graph")
    if is_ref_graph(g) or any(n.get("class_type") == "MiniMaxH3AddGuide" for n in g.values()):
        raise ValueError("pi-H3 makes a clip from its first frame only: not from reference pictures and not carried on from the clip before")
    w, h = g["9"]["inputs"]["width"], g["9"]["inputs"]["height"]
    g["4"]["inputs"]["unet_name"] = p["unet"]
    g["7"]["inputs"]["vae_name"] = p["video_vae"]
    g["27"] = {"class_type": "ImageScale", "inputs": {"image": ["1", 0], "upscale_method": "lanczos", "width": int(w), "height": int(h), "crop": "center"}}
    g["9"]["inputs"]["first_frame"] = ["27", 0]
    g["5"] = {"class_type": "Load LakonLab Adapter", "inputs": {"adapter_name": p["adapter"], "adapter_strength": 1, "model": ["4", 0]}}
    g["25"] = {"class_type": "MiniMaxH3SigmaShift", "inputs": dict(PIH3["shift"], model=["5", 0])}
    g["26"] = {"class_type": "MiniMaxH3SparkAttentionSM120", "inputs": dict(PIH3["spark"], steps=int(p["steps"]), model=["25", 0])}
    g["12"] = {"class_type": "pi-Flow Scheduler", "inputs": {"steps": int(p["steps"]), "min_raw_t": 0, "max_raw_t": 1, "final_step_size_scale": 0.5, "model": ["26", 0]}}
    g["13"]["inputs"]["model"] = ["26", 0]
    if not use_spark():
        del g["26"]
        g["12"]["inputs"]["model"] = ["25", 0]
        g["13"]["inputs"]["model"] = ["25", 0]
    g["15"] = {"class_type": "DWD Decode", "inputs": {"samples": ["14", 0]}}
    return g


def finish_hd(g,hd):
    if "28" in g or g["17"]["inputs"]["images"]!=["15",0] or hd["model"]!=HD_MODEL:
        raise ValueError("Check the H3 output and cinematic upscale model.")
    g["28"]={"class_type":"ADSUpscaleClip","inputs":{"images":["15",0],"model_name":hd["model"],
        "width":hd["width"],"height":hd["height"]}}
    g["17"]["inputs"]["images"]=["28",0]


def blender_anchors(g,anchors):
    """Chain interior and closing poses after the existing H3 opening."""
    if not anchors or g["9"]["class_type"]!="MiniMaxH3ImageToVideo" or "first_frame" not in g["9"]["inputs"] or g["13"]["inputs"]["conditioning"]!=["9",0]:
        raise ValueError("Blender poses need an independent H3 first-frame shot.")
    if any(n["class_type"] in ("MiniMaxH3AddGuide","Load LakonLab Adapter","MiniMaxH3LatentUpscaleWithModel") for n in g.values()):
        raise ValueError("Use H3 Preview or single-stage Final for Blender guides.")
    parent=["9",0]
    previous=0
    for i,(frame,path) in enumerate(anchors):
        image,node=str(70+2*i),str(71+2*i)
        if image in g or node in g or not previous<frame<g["9"]["inputs"]["length"]:
            raise ValueError("Invalid guide position in the shot.")
        g[image]={"class_type":"CSLoadImagePath","inputs":{"path":path}}
        g[node]={"class_type":"MiniMaxH3AddGuide","inputs":{"positive":parent,"latent":["9",1],"image":[image,0],"vae":["7",0],"frame_idx":frame}}
        previous=frame
        parent=[node,0]
    g["13"]["inputs"]["conditioning"]=parent
    return g


def time_ending(g, frame):
    """Direct H3 to the visible end of a shot even when the latent extends further."""
    node = g["9"]["inputs"]
    if "last_frame" not in node or not 0 < frame < node["length"]:
        raise ValueError("The closing guide needs a valid frame in the shot.")
    if frame == node["length"] - 1:
        return g
    if g["13"]["inputs"]["conditioning"] != ["9",0] or "43" in g:
        raise ValueError("This clip graph cannot accept a timed ending.")
    g["43"] = {"class_type":"MiniMaxH3AddGuide","inputs":{
        "positive":["9",0],"latent":["9",1],"frame_idx":frame,
        "vae":["7",0],"image":node.pop("last_frame")}}
    g["13"]["inputs"]["conditioning"] = ["43",0]
    return g


def for_job(g, profile, video_rel=None, sound=False, tail=None, tail_prefix=None):
    """The first-frame graph changed for one clip, in the runner's order: the 2x enlarge when the quality has one, the two
    stages when it has them, then the carried join when the clip carries on (`video_rel`: the carried frames' file inside
    ComfyUI's input folder; `sound`: they come with their sound), then the lossless tail (`tail`: {start_f, frames},
    saved under `tail_prefix`). A plain Preview or Final clip with no tail comes back untouched."""
    prof = profile or {}
    if prof.get("pih3") and (prof.get("upscale") or prof.get("two_stage") or video_rel):
        raise ValueError("a pi-H3 clip cannot be enlarged, made in two stages or carried on from the clip before")
    if is_ref_graph(g) and (prof.get("two_stage") or video_rel or prof.get("pih3")):  # both rebuild the first-frame node; a reference clip has none
        raise ValueError("a clip from reference pictures cannot be made in two stages or carried on from the clip before")
    if prof.get("pih3"):
        pih3(g, prof["pih3"])
        if prof.get("hd"):
            hd = prof["hd"]
            g["28"] = {"class_type": "ADSUpscaleClip", "inputs": {
                "images": ["15", 0], "model_name": hd["model"], "width": hd["width"], "height": hd["height"]}}
            g["17"]["inputs"]["images"] = ["28", 0]
    if prof.get("upscale"):
        enlarge(g, prof["upscale"])
    if prof.get("two_stage"):
        two_stage(g, prof["two_stage"])
    if video_rel:
        carry(g, video_rel, sound)
    if tail:
        save_tail(g, tail, tail_prefix)
    return g


TAIL_FRAMES = 39  # the most a carried join takes (motion and sound); a join of 22 takes the last 22 of these


def tail_plan(frames, length_s, lead=0, fps=24):
    """Which decoded frames the clip's graph saves as PNG for a later carried join -> {start_f, frames}, or None.
    The last TAIL_FRAMES frames that play in the film: they end where the shot's length ends (after the carried frames
    at the head, `lead`), not at the clip's last frame, because H3 makes clips in fixed lengths and the overshoot is
    trimmed in the Cut. A trim set by hand later, or a changed length, falls outside them: make_tail then reads the MP4."""
    total = int(frames or 0)
    want = int(round(float(length_s or 0) * fps))
    end = min(total, int(lead) + want) if want else total
    if end <= 0:
        return None
    start = max(0, end - TAIL_FRAMES)
    return {"start_f": start, "frames": end - start}


def save_tail(g, tail, prefix):
    """Save the decoded frames `tail` names ({start_f, frames}) as PNG, losslessly, beside the clip, in place. Core
    nodes only: ImageFromBatch takes them out of the decoded picture (node 15, whatever came before it), SaveImage
    writes them. The video and its sound are untouched; nothing else reads these nodes."""
    if "15" not in g or "18" not in g:
        raise ValueError("this is not the first-frame clip graph")
    g["40"] = {"class_type": "ImageFromBatch", "inputs": {"image": ["15", 0], "batch_index": int(tail["start_f"]), "length": int(tail["frames"])}}
    g["41"] = {"class_type": "SaveImage", "inputs": {"images": ["40", 0], "filename_prefix": str(prefix or g["18"]["inputs"]["filename_prefix"] + "_tail")}}
    return g


def links(g):
    """Every link in a graph, as (the node that reads, the input's name, the node it reads from, which of its outputs)."""
    return [(k, name, v[0], v[1]) for k, n in g.items() for name, v in n["inputs"].items()
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)]


def two_stage(g, ts):
    """Rewire the first-frame H3 graph (cs_server._h3_api, built at the full size) in place. Node 14 stays the sampler the
    decode reads, so everything after it is untouched."""
    for k in ("5", "9", "10", "11", "13", "14"):
        if k not in g:
            raise ValueError("this is not the first-frame clip graph")
    small = dict(g["9"]["inputs"], width=int(ts["width"]), height=int(ts["height"]))
    g["30"] = {"class_type": "ModelAttentionBackend", "inputs": {"model": ["5", 0], "attention": ts["attention"]}}
    g["31"] = {"class_type": "MiniMaxH3ImageToVideo", "inputs": small}
    g["32"] = {"class_type": "BasicGuider", "inputs": {"model": ["30", 0], "conditioning": ["31", 0]}}
    g["12"] = {"class_type": "BasicScheduler", "inputs": {"model": ["5", 0], "scheduler": "simple", "steps": int(ts["of_steps"]), "denoise": 1.0}}
    g["33"] = {"class_type": "SplitSigmas", "inputs": {"sigmas": ["12", 0], "step": int(ts["first_steps"])}}
    g["34"] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["10", 0], "guider": ["32", 0], "sampler": ["11", 0], "sigmas": ["33", 0], "latent_image": ["31", 1]}}
    g["35"] = {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": ts["model"]}}
    g["36"] = {"class_type": "MiniMaxH3LatentUpscaleWithModel", "inputs": {"model": ["35", 0], "samples": ["34", 1], "width": int(g["9"]["inputs"]["width"]), "height": int(g["9"]["inputs"]["height"])}}
    g["37"] = {"class_type": "ManualSigmas", "inputs": {"sigmas": ts["sigmas"]}}
    g["13"]["inputs"]["model"] = ["30", 0]
    g["14"]["inputs"].update(sigmas=["37", 0], latent_image=["36", 0])
    return g


# ---------------------------------------------------------------- a clip from reference pictures (MiniMax H3 Ref2VA)
# ComfyUI's own template video_minimax_h3_r2v ("MiniMax H3 reference to video", read 2026-11-20), node for node, in the
# numbers of the first-frame graph above so enlarge and save_tail work on it unchanged: the Ref2VA model, its 4-step
# turbo LoRA (the template's "Enable Lightning LoRA": the LoRA at strength 1 and 4 steps; off, the plain model and 20
# steps), the text encoder and both VAEs, MiniMaxH3ReferenceToVideo with one picture per ref_images.ref_image_N input
# (ref_image_0 is <Picture 1>), res_multistep, a "simple" schedule, BasicGuider (no negative prompt, cfg 1), and the
# sampler on the node's own joint picture-and-sound latent. Two changes, as in the Studio's first-frame graph: the
# picture is decoded in tiles (VAEDecodeTiled: memory), and the video VAE is the fp16 file this computer has.
# Building it queues nothing.
REF_MODEL = {"unet": "minimax_h3_ref2va_pruned_int8_convrot.safetensors", "lora": "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"}
REF_PICTURES = 9  # MiniMax's node takes nine pictures at most
REF_PREVIEW_STEPS = 8


def ref_profiles(draft, final):
    """The two qualities of a reference clip, at the film's Preview and Final sizes (cs_core quality_profiles): Preview is
    the template with the turbo LoRA on at strength 1, Final the template with it off (20 steps). Preview runs 8 steps,
    not the template's 4: the reference-to-video workflow studied on 2026-11-20 runs the turbo LoRA at 8 (R1 of The Red
    Kite, the reference picture showing through around a cut, came at 4)."""
    out = {}
    for key, q, steps, lora, label in (("preview", draft, REF_PREVIEW_STEPS, 1.0, f"Preview: the turbo LoRA, {REF_PREVIEW_STEPS} steps; holds the references more loosely"),
                                       ("final", final, 20, 0.0, "Final: 20 steps, no LoRA; holds the references best")):
        w, h = int(q["width"]), int(q["height"])
        if w % 32 or h % 32:
            raise ValueError("a reference clip's size is a multiple of 32 pixels each way")
        out[key] = {"width": w, "height": h, "steps": steps, "lora_strength": lora, "sampler": "res_multistep", "scheduler": "simple", "ref_image_size": "match", "label": label}
    return out


def ref_graph(cf, prof, prompt, frames, seed, refs, prefix, fps=24):
    """The API graph of one clip from reference pictures. `cf`: the model files (cs_core's H3 entry: clip, clip_type,
    video_vae, audio_vae, vae_tile; the Ref2VA model and LoRA are REF_MODEL's unless `cf` names them as unet_ref and
    lora_ref); `prof`: ref_profiles' quality; `refs`: each picture's path for CSLoadImagePath, in Picture order."""
    refs = list(refs or [])
    if not 1 <= len(refs) <= REF_PICTURES:
        raise ValueError(f"a reference clip is given one to {REF_PICTURES} pictures")
    w, h = int(prof["width"]), int(prof["height"])
    if w % 32 or h % 32:
        raise ValueError("a reference clip's size is a multiple of 32 pixels each way")
    t = cf.get("vae_tile", [512, 64, 16, 8])
    g = {
        "4": {"class_type": "UNETLoader", "inputs": {"unet_name": cf.get("unet_ref") or REF_MODEL["unet"], "weight_dtype": "default"}},
        "5": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["4", 0], "lora_name": cf.get("lora_ref") or REF_MODEL["lora"], "strength_model": float(prof.get("lora_strength", 0))}},
        "6": {"class_type": "CLIPLoader", "inputs": {"clip_name": cf["clip"], "type": cf.get("clip_type", "minimax"), "device": "default"}},
        "7": {"class_type": "VAELoader", "inputs": {"vae_name": cf["video_vae"]}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": cf["audio_vae"]}},
        "9": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"clip": ["6", 0], "vae": ["7", 0], "audio_vae": ["8", 0], "prompt": prompt, "width": w, "height": h,
                                                                  "length": int(frames), "ref_image_size": prof.get("ref_image_size", "match")}},
        "10": {"class_type": "RandomNoise", "inputs": {"noise_seed": int(seed)}},
        "11": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": prof.get("sampler", "res_multistep")}},
        "12": {"class_type": "BasicScheduler", "inputs": {"model": ["5", 0], "scheduler": prof.get("scheduler", "simple"), "steps": int(prof.get("steps", 4)), "denoise": 1.0}},
        "13": {"class_type": "BasicGuider", "inputs": {"model": ["5", 0], "conditioning": ["9", 0]}},
        "14": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["10", 0], "guider": ["13", 0], "sampler": ["11", 0], "sigmas": ["12", 0], "latent_image": ["9", 1]}},
        "15": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["14", 0], "vae": ["7", 0], "tile_size": t[0], "overlap": t[1], "temporal_size": t[2], "temporal_overlap": t[3]}},
        "16": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["14", 0], "vae": ["8", 0]}},
        "17": {"class_type": "CreateVideo", "inputs": {"images": ["15", 0], "audio": ["16", 0], "fps": float(fps)}},
        "18": {"class_type": "SaveVideo", "inputs": {"video": ["17", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}},
    }
    if not float(prof.get("lora_strength", 0)):  # the template's "Enable Lightning LoRA" off: no LoRA node, so Final needs no LoRA file
        del g["5"]
        g["12"]["inputs"]["model"] = g["13"]["inputs"]["model"] = ["4", 0]
    for k, path in enumerate(refs):
        g[str(50 + k)] = {"class_type": "CSLoadImagePath", "inputs": {"path": path}}
        g["9"]["inputs"][f"ref_images.ref_image_{k}"] = [str(50 + k), 0]
    return g


# ---------------------------------------------------------------- references, opening on a frame
# ComfyUI's own template video_minimax_h3_multiframe_reference ("MiniMax H3 multi-frame reference", read 2026-11-20):
# the reference graph above, then MiniMaxH3AddGuide pins a picture at a frame of the output (positive chained from the
# Ref2VA node's conditioning, latent from its latent, both VAEs, the image, frame_idx), the last guide's positive goes
# into BasicGuider, and the sampler keeps the Ref2VA node's latent. A picture given to Add Guide only is not seen by the
# text encoder (the template's notes), so the still is also ref_image_0, <Picture 1>. Add Guide fits the picture to the
# clip's size itself (it resizes and centre-crops it). Building it queues nothing.
def open_on_still(g):
    """Pin the reference graph's first picture (node 50, ref_image_0: the shot's still) at frame 0, in place."""
    if not is_ref_graph(g) or "50" not in g or g["9"]["inputs"].get("ref_images.ref_image_0") != ["50", 0]:
        raise ValueError("this is not a reference clip graph with the still as its first picture")
    g["22"] = {"class_type": "MiniMaxH3AddGuide", "inputs": {"positive": ["9", 0], "latent": ["9", 1], "vae": ["7", 0], "audio_vae": ["8", 0],
                                                             "image": ["50", 0], "frame_idx": 0}}
    g["13"]["inputs"]["conditioning"] = ["22", 0]
    return g


def is_ref_graph(g):
    return (g.get("9") or {}).get("class_type") == "MiniMaxH3ReferenceToVideo"


# ---------------------------------------------------------------- one still picture from reference pictures (Ref2VA as a still engine)
# A character sheet made as ONE still frame by the H3 reference model, not by H3-Image. The settings are learned from
# Mickmumpitz's public H3 workflow pack (its character sheet, read 2026-11-24; settings only: no text of it is here): the
# Ref2VA model asked for the shortest clip H3 makes (5 frames), its references at the reference pipeline's own size
# ("max", a 2048 px short edge, for the face), MiniMax's own sigma shift node at its defaults (video 12, audio 3),
# BasicGuider (no negative prompt: cfg 1), the "beta" schedule, euler and 4 steps with a turbo LoRA at up to 1344 x 768
# (8 above it), res_multistep and many steps without; then the picture is decoded and frame 0 is kept as a PNG. Nothing is
# made into a video and no sound is decoded. The LoRA is the Studio's own Ref2VA turbo LoRA (REF_MODEL), already on this
# computer; the pack's other turbo LoRA is not. Building the graph queues nothing.
STILL_FRAMES = 5           # the shortest length H3's nodes take (17k+5, k = 0)
STILL_TURBO_AREA = 1344 * 768
STILL_FULL_STEPS = 50
STILL_SHIFT = {"shift_video": 12.0, "shift_audio": 3.0}  # MiniMaxH3SigmaShift's own defaults (comfy_extras/nodes_minimax_h3.py)
STILL_SIZES = {"fast": (1344, 768), "full": (2016, 1152)}  # H3's wide size and 1.5 times it (7:4, which H3 calls 16:9), on its 32 pixel grid


def still_steps(width, height, turbo):
    """How many steps a still takes: with the turbo LoRA 4 up to 1344 x 768 and 8 above it; without it STILL_FULL_STEPS."""
    if not turbo:
        return STILL_FULL_STEPS
    return 4 if int(width) * int(height) <= STILL_TURBO_AREA else 8


def still_profiles(turbo=True):
    """The two qualities of a still from reference pictures: Fast, the turbo LoRA at 1344 x 768 (offered only when the
    LoRA file is there: `turbo`), and Full, no LoRA and many steps at 2016 x 1152."""
    out = {}
    for key, lora, sampler, label in (("fast", 1.0, "euler", "Fast: the turbo LoRA, a few steps; a draft to judge the layout"),
                                      ("full", 0.0, "res_multistep", "Full: no LoRA, many steps; holds the reference best")):
        if key == "fast" and not turbo:
            continue
        w, h = STILL_SIZES[key]
        out[key] = {"width": w, "height": h, "steps": still_steps(w, h, bool(lora)), "lora_strength": lora, "sampler": sampler, "scheduler": "beta",
                    "ref_image_size": "max", "label": label}
    return out


def still_graph(cf, prof, prompt, seed, refs, prefix, shift=True):
    """The API graph of one still picture from reference pictures. `cf`: the model files (as ref_graph); `prof`:
    still_profiles' quality; `refs`: each picture's path for CSLoadImagePath, Picture 1 first; `prefix`: SaveImage's
    filename prefix. `shift` False leaves MiniMax's sigma shift node out (a ComfyUI that has not got it)."""
    refs = list(refs or [])
    if not 1 <= len(refs) <= REF_PICTURES:
        raise ValueError(f"a still from reference pictures is given one to {REF_PICTURES} pictures")
    w, h = int(prof["width"]), int(prof["height"])
    if w % 32 or h % 32:
        raise ValueError("a still's size is a multiple of 32 pixels each way")
    lora = float(prof.get("lora_strength", 0))
    g = {
        "4": {"class_type": "UNETLoader", "inputs": {"unet_name": cf.get("unet_ref") or REF_MODEL["unet"], "weight_dtype": "default"}},
        "6": {"class_type": "CLIPLoader", "inputs": {"clip_name": cf["clip"], "type": cf.get("clip_type", "minimax"), "device": "default"}},
        "7": {"class_type": "VAELoader", "inputs": {"vae_name": cf["video_vae"]}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": cf["audio_vae"]}},
        "9": {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"clip": ["6", 0], "vae": ["7", 0], "audio_vae": ["8", 0], "prompt": prompt, "width": w, "height": h,
                                                                  "length": STILL_FRAMES, "ref_image_size": prof.get("ref_image_size", "max")}},
        "10": {"class_type": "RandomNoise", "inputs": {"noise_seed": int(seed)}},
        "11": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": prof.get("sampler", "euler")}},
        "12": {"class_type": "BasicScheduler", "inputs": {"model": None, "scheduler": prof.get("scheduler", "beta"), "steps": int(prof.get("steps", 4)), "denoise": 1.0}},
        "13": {"class_type": "BasicGuider", "inputs": {"model": None, "conditioning": ["9", 0]}},
        "14": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["10", 0], "guider": ["13", 0], "sampler": ["11", 0], "sigmas": ["12", 0], "latent_image": ["9", 1]}},
        "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["7", 0]}},
        "40": {"class_type": "ImageFromBatch", "inputs": {"image": ["15", 0], "batch_index": 0, "length": 1}},
        "41": {"class_type": "SaveImage", "inputs": {"images": ["40", 0], "filename_prefix": prefix}},
    }
    model = ["4", 0]
    if lora:  # the turbo LoRA for Fast only: Full names no LoRA, so it needs no LoRA file
        g["5"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": model, "lora_name": cf.get("lora_ref") or REF_MODEL["lora"], "strength_model": lora}}
        model = ["5", 0]
    if shift:
        g["19"] = {"class_type": "MiniMaxH3SigmaShift", "inputs": dict(STILL_SHIFT, model=model)}
        model = ["19", 0]
    g["12"]["inputs"]["model"] = g["13"]["inputs"]["model"] = model
    for k, path in enumerate(refs):
        g[str(50 + k)] = {"class_type": "CSLoadImagePath", "inputs": {"path": path}}
        g["9"]["inputs"][f"ref_images.ref_image_{k}"] = [str(50 + k), 0]
    return g
