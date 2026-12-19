"""Local ComfyUI helpers for Continuity Studio and AI Director Studio."""
import json
import os

import numpy as np
import torch

import folder_paths

from . import cs_core as core

PROJECT_DIR = os.path.join(folder_paths.get_user_directory(), "default", "continuity_studio")
os.makedirs(PROJECT_DIR, exist_ok=True)
core.set_path_tokens(input=folder_paths.get_input_directory(), output=folder_paths.get_output_directory(),
                     user=folder_paths.get_user_directory(), projects=PROJECT_DIR)
CAT = "Continuity Studio"


def _project_path(name):
    p = core.resolve_path(name)
    if not os.path.isabs(name):
        p = os.path.join(PROJECT_DIR, name)
    if not p.lower().endswith(".json"):
        p += ".json"
    return p


def _list_projects():
    try:
        return sorted(f for f in os.listdir(PROJECT_DIR) if f.endswith(".json"))
    except Exception:
        return []


def _to_tensor(a):
    return torch.from_numpy(a.astype(np.float32) / 255.0)[None, ...]


def _to_np(t, i=0):
    return (t[i].cpu().numpy().clip(0, 1) * 255).round().astype(np.uint8)[..., :3]


def _blank(w=64, h=64):
    return torch.zeros((1, h, w, 3), dtype=torch.float32)


class CSProjectLoad:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project_file": ("STRING", {"default": (_list_projects() or ["hanuman_ep01.json"])[0],
                                                        "tooltip": f"File name in {PROJECT_DIR} or an absolute path"})}}
    RETURN_TYPES = ("CS_PROJECT", "STRING")
    RETURN_NAMES = ("project", "summary")
    FUNCTION = "load"
    CATEGORY = CAT
    DESCRIPTION = "Load a Continuity Studio project JSON (title, style line, settings table, cast, world, shots)."

    @classmethod
    def IS_CHANGED(cls, project_file):
        p = _project_path(project_file)
        return os.path.getmtime(p) if os.path.exists(p) else float("nan")

    def load(self, project_file):
        p = core.load_project(_project_path(project_file))
        summ = (f"{p['title']} | {p['aspect']} | target {p['target_length_s']}s | quality {p['quality']}\n"
                f"cast: {', '.join(c['id'] for c in p['cast'])}\nworld: {', '.join(w['id'] for w in p['world'])}\n"
                f"shots: {', '.join(s['id'] for s in core.ordered_shots(p))}\nfile: {p['_path']}")
        return (p, summ)


class CSProjectSave:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project": ("CS_PROJECT",),
                             "project_file": ("STRING", {"default": "", "tooltip": "Empty = save back to the loaded file"}),
                             "backup": ("BOOLEAN", {"default": True})}}
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("path",)
    FUNCTION = "save"
    CATEGORY = CAT
    OUTPUT_NODE = True

    def save(self, project, project_file, backup):
        path = core.save_project(project, _project_path(project_file) if project_file.strip() else None, backup)
        return {"ui": {"text": [path]}, "result": (path,)}


class CSPlanCheck:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project": ("CS_PROJECT",)},
                "optional": {"model_override": ("STRING", {"default": ""})}}
    RETURN_TYPES = ("STRING", "BOOLEAN", "FLOAT")
    RETURN_NAMES = ("report", "plan_pass", "total_s")
    FUNCTION = "check"
    CATEGORY = CAT
    OUTPUT_NODE = True
    DESCRIPTION = "Stage 2: running total vs target (5% rule), per-shot model limits, missing fields. Blocks nothing by itself; read the report."

    def check(self, project, model_override=""):
        r = core.plan_check(project, model_override.strip() or None)
        return {"ui": {"text": [r["report"]]}, "result": (r["report"], r["pass"], float(r["total_s"]))}


class CSShotSelect:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project": ("CS_PROJECT",), "shot_id": ("STRING", {"default": "SH04"}),
                             "quality": (["project default", "draft", "final"],),
                             "require_plan_pass": ("BOOLEAN", {"default": False,
                                                    "tooltip": "If on, raise an error (so nothing downstream runs) while Plan Check fails"})}}
    RETURN_TYPES = ("IMAGE", "IMAGE", "BOOLEAN", "INT", "INT", "INT", "INT", "INT", "FLOAT", "STRING", "STRING")
    RETURN_NAMES = ("start_frame", "end_frame", "has_end", "width", "height", "length_frames", "seed", "steps",
                    "lora_strength", "filename_prefix", "shot_card")
    FUNCTION = "select"
    CATEGORY = CAT
    DESCRIPTION = "Stage 5/6: outputs one shot's start/end frames and the size/length/seed/steps from the project's quality profile."

    def select(self, project, shot_id, quality, require_plan_pass):
        if require_plan_pass:
            pc = core.plan_check(project)
            if not pc["pass"]:
                raise RuntimeError("Plan Check is BLOCKED:\n" + "\n".join(pc["problems"]))
        q = None if quality == "project default" else quality
        c = core.run_card(project, shot_id, quality=q)
        s, prof = c["shot"], c["profile"]
        start = _to_tensor(core.load_rgb(core.resolve_path(s["start_frame"], project))) if s.get("start_frame") else _blank()
        end = None
        if c["has_end"]:
            end = _to_tensor(core.load_rgb(core.resolve_path(s["end_frame"], project)))
        take_n = len(s.get("takes", [])) + 1
        prefix = f"{c['prefix']}_take{take_n:02d}"
        return (start, end, c["has_end"], int(prof.get("width", 768)), int(prof.get("height", 1344)), int(c["frames"]),
                int(s.get("seed", 1)), int(prof.get("steps", 20)), float(prof.get("lora_strength", 0.0)), prefix, c["card"])


class CSPromptBuilder:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project": ("CS_PROJECT",), "shot_id": ("STRING", {"default": "SH04"}),
                             "quality": (["project default", "draft", "final"],),
                             "edit_prompt": ("STRING", {"multiline": True, "default": "",
                                              "tooltip": "Leave empty to use the built prompt. Text here REPLACES it for this run (shown on the card)."})}}
    RETURN_TYPES = ("STRING", "STRING", "STRING")
    RETURN_NAMES = ("positive", "negative", "run_card")
    FUNCTION = "build"
    CATEGORY = CAT
    OUTPUT_NODE = True
    DESCRIPTION = ("Fixed order: style line > location fixed description > identity lines > action > one camera move > "
                   "dialogue > ambient sound > light line > keep line > NEVER CHANGES. Shows the full run card.")

    def build(self, project, shot_id, quality, edit_prompt):
        q = None if quality == "project default" else quality
        c = core.run_card(project, shot_id, quality=q)
        pos = edit_prompt.strip() or c["positive"]
        card = c["card"]
        if edit_prompt.strip():
            card = card.replace(c["positive"], pos + "\n(EDITED for this run)")
        return {"ui": {"text": [card]}, "result": (pos, c["negative"], card)}


class CSClipCheck:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project": ("CS_PROJECT",), "shot_id": ("STRING", {"default": "SH04"}),
                             "take_id": ("STRING", {"default": "v02"}),
                             "clip_path": ("STRING", {"default": "", "tooltip": "Empty = use the take's path from the project"}),
                             "save_to_project": ("BOOLEAN", {"default": True})},
                "optional": {"frames": ("IMAGE", {"tooltip": "Optional decoded frames instead of a file"})}}
    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("sheet", "report", "verdict")
    FUNCTION = "check"
    CATEGORY = CAT
    OUTPUT_NODE = True
    DESCRIPTION = "Stage 7: first/mid/last frames vs start/end frame, master plate and previous shot. SSIM, histogram, edges, sharpness. No credits."

    def check(self, project, shot_id, take_id, clip_path, save_to_project, frames=None):
        fr = None
        if frames is not None:
            fr = [_to_np(frames, i) for i in range(frames.shape[0])]
        out_dir = os.path.join(folder_paths.get_output_directory(), "continuity_studio",
                               core._slug(project.get("title")), "checks")
        rep, sheet = core.clip_check(project, shot_id, clip_path.strip() or None, take_id.strip() or None, fr, out_dir)
        if save_to_project and project.get("_path"):
            core.record_check(project, shot_id, take_id.strip() or rep["take"], rep)
            core.save_project(project, backup=True)
        lines = [f"CHECK {rep['shot']} / {rep['take']}: {rep['verdict'].upper()}", f"clip: {rep['clip']}"]
        for i in rep["items"]:
            v = "" if i["value"] is None else f"{i['value']}"
            lines.append(f"  [{i['grade']:>6}] {i['item']}: {v} {('- ' + i['note']) if i['note'] else ''}")
        for f in rep["fix_suggestions"]:
            lines.append("  FIX? " + f + " (owner approves)")
        lines.append(f"sheet: {rep.get('sheet')}")
        txt = "\n".join(lines)
        return {"ui": {"text": [txt]}, "result": (_to_tensor(sheet), txt, rep["verdict"])}


class CSAssemble:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project": ("CS_PROJECT",), "output_name": ("STRING", {"default": "ep_assembly"}),
                             "source": (["approved takes in story order", "clip list below"],),
                             "clip_list": ("STRING", {"multiline": True, "default": "",
                                            "tooltip": "One per line: path | trim_in_s | trim_out_s | label  ({output}/{input} tokens allowed)"}),
                             "crossfade_s": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 2.0, "step": 0.05}),
                             "download_all_package": ("BOOLEAN", {"default": True})}}
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("video_path", "report")
    FUNCTION = "run"
    CATEGORY = CAT
    OUTPUT_NODE = True
    DESCRIPTION = "Stage 8: join clips in order with trims (stream copy when possible, else x264 crf 14) + Download-all package. Uses ffmpeg."

    def run(self, project, output_name, source, clip_list, crossfade_s, download_all_package):
        if source.startswith("approved"):
            items, skipped = core.approved_clip_list(project)
        else:
            items, skipped = core.parse_clip_list(clip_list), []
        if not items:
            raise RuntimeError("No clips to assemble (no approved takes / empty clip list)")
        out_dir = os.path.join(folder_paths.get_output_directory(), "continuity_studio", core._slug(project.get("title")))
        r = core.assemble(project, items, output_name, out_dir, download_all_package, crossfade_s)
        txt = r["report"] + (f"\nshots without an approved take (left out): {', '.join(skipped)}" if skipped else "")
        return {"ui": {"text": [txt]}, "result": (r["path"], txt)}


class CSBackgroundRestore:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"set_frame": ("IMAGE",), "edited_frame": ("IMAGE",),
                             "threshold": ("INT", {"default": 18, "min": 1, "max": 255}),
                             "grow_px": ("INT", {"default": 12, "min": 0, "max": 128}),
                             "feather_px": ("INT", {"default": 6, "min": 0, "max": 64})}}
    RETURN_TYPES = ("IMAGE", "MASK", "STRING")
    RETURN_NAMES = ("restored", "changed_mask", "info")
    FUNCTION = "run"
    CATEGORY = CAT
    DESCRIPTION = "Stage 5: after adding characters by image edit, put back every set-frame pixel the edit did not need to change."

    def run(self, set_frame, edited_frame, threshold, grow_px, feather_px):
        out, m, frac = core.background_restore(_to_np(set_frame), _to_np(edited_frame), threshold, grow_px, feather_px)
        return (_to_tensor(out), torch.from_numpy(m)[None, ...], f"kept edit on {frac*100:.1f}% of the frame; rest restored from the set frame")


class CSPanoramaCut:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"panorama": ("IMAGE",),
                             "heading_deg": ("FLOAT", {"default": 0.0, "min": -360, "max": 360, "step": 1}),
                             "pitch_deg": ("FLOAT", {"default": 0.0, "min": -89, "max": 89, "step": 1}),
                             "hfov_deg": ("FLOAT", {"default": 54.0, "min": 10, "max": 150, "step": 1}),
                             "width": ("INT", {"default": 768, "min": 64, "max": 8192, "step": 16}),
                             "height": ("INT", {"default": 1344, "min": 64, "max": 8192, "step": 16})}}
    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("set_frame",)
    FUNCTION = "run"
    CATEGORY = CAT
    DESCRIPTION = "Stage 4f fallback: cut a flat SET FRAME from a 2:1 equirectangular panorama at a typed heading (centre = north)."

    def run(self, panorama, heading_deg, pitch_deg, hfov_deg, width, height):
        return (_to_tensor(core.panorama_cut(_to_np(panorama), heading_deg, pitch_deg, hfov_deg, width, height)),)


class CSCameraPlanner:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"project": ("CS_PROJECT",), "location_id": ("STRING", {"default": "ep01_cave"}),
                             "cam_x_m": ("FLOAT", {"default": -11.0, "min": -1000, "max": 1000, "step": 0.1}),
                             "cam_y_m": ("FLOAT", {"default": 0.0, "min": -1000, "max": 1000, "step": 0.1}),
                             "heading_deg": ("FLOAT", {"default": 90.0, "min": 0, "max": 360, "step": 1}),
                             "hfov_deg": ("FLOAT", {"default": 54.0, "min": 5, "max": 170, "step": 1})}}
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("camera_card",)
    FUNCTION = "run"
    CATEGORY = CAT
    OUTPUT_NODE = True
    DESCRIPTION = "Stage 4g: from the location map (x east, y north, metres) list the landmarks a camera sees, frame left to right."

    def run(self, project, location_id, cam_x_m, cam_y_m, heading_deg, hfov_deg):
        r = core.camera_plan(project, location_id, (cam_x_m, cam_y_m), heading_deg, hfov_deg)
        return {"ui": {"text": [r["text"]]}, "result": (r["text"],)}


class CSLoadImagePath:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"path": ("STRING", {"default": "{input}/example.png",
                                                  "tooltip": "Image path; {input} {output} {user} tokens allowed (must stay inside ComfyUI folders)"})}}
    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "load"
    CATEGORY = CAT
    DESCRIPTION = "Load an image by path (used by the app's Long Clip chain for extracted last frames and keyframes)."

    @classmethod
    def IS_CHANGED(cls, path):
        p = core.resolve_path(path)
        return os.path.getmtime(p) if os.path.exists(p) else float("nan")

    def load(self, path):
        ap = os.path.abspath(core.resolve_path(path))
        roots = [os.path.abspath(r) for r in (folder_paths.get_input_directory(), folder_paths.get_output_directory(), folder_paths.get_user_directory())]
        if not any(os.path.commonpath([ap, r]) == r for r in roots):
            raise PermissionError("path outside ComfyUI input/output/user: " + ap)
        return (_to_tensor(core.load_rgb(ap)),)


class CSLoadAudioPath:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"path": ("STRING", {"default": "{input}/example.wav",
                                                  "tooltip": "Audio path; {input} {output} {user} tokens allowed (must stay inside ComfyUI folders)"})}}
    RETURN_TYPES = ("AUDIO",)
    FUNCTION = "load"
    CATEGORY = CAT
    DESCRIPTION = "Load an audio file by path (used by the app for locked voice samples and dialogue takes)."

    @classmethod
    def IS_CHANGED(cls, path):
        p = core.resolve_path(path)
        return os.path.getmtime(p) if os.path.exists(p) else float("nan")

    def load(self, path):
        ap = os.path.abspath(core.resolve_path(path))
        roots = [os.path.abspath(r) for r in (folder_paths.get_input_directory(), folder_paths.get_output_directory(), folder_paths.get_user_directory())]
        if not any(os.path.commonpath([ap, r]) == r for r in roots):
            raise PermissionError("path outside ComfyUI input/output/user: " + ap)
        from comfy_extras.nodes_audio import load as _load_audio
        wav, sr = _load_audio(ap)
        return ({"waveform": wav.unsqueeze(0), "sample_rate": sr},)


class CSShotPlanner:
    """Plan scene for graph users: idea in, shot list out. Rules only, no files, no network."""
    @classmethod
    def INPUT_TYPES(cls):
        from . import cs_grammar as G
        from . import cs_prompting as PR
        return {"required": {
            "idea": ("STRING", {"default": "a boy finds an old temple in the forest", "multiline": True,
                                "tooltip": "One sentence: who, what they find or face, and where."}),
            "target_s": ("FLOAT", {"default": 42.0, "min": 5.0, "max": 600.0, "step": 0.5}),
            "arc": (["auto"] + list(G.TEMPLATES.keys()), {"default": "auto"}),
            "shots": ("INT", {"default": 0, "min": 0, "max": 9, "tooltip": "0 = let the planner choose"}),
        }, "optional": {"project": ("CS_PROJECT",),
                        "atmosphere": ([a["value"] for a in PR.DATA["atmospheres"]], {"default": "none",
                                       "tooltip": "Something in the air for every planned shot: haze, dust, sparks, rain, mist, smoke, incense."}),
                        "backlight": ("BOOLEAN", {"default": False, "tooltip": "Light from behind, so the air and the outline glow."}),
                        "aperture": ([a["value"] for a in PR.DATA["apertures"]], {"default": "auto",
                                     "tooltip": "Depth of field. Auto: close-ups f/1.4-2, medium f/2.8, wide f/8, establishing f/16."}),
                        "light": ([a["value"] or "from_world" for a in PR.DATA["lights"]], {"default": "from_world",
                                  "tooltip": "Optional light preset added to the World light line."}),
                        }}
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("plan_text", "shots_json")
    FUNCTION = "plan"
    CATEGORY = CAT
    DESCRIPTION = ("Turns a one-sentence idea into a shot list (size, angle, one camera move and its reason, purpose, length). "
                   "Preview only: it changes no file. Shot grammar adapted from Visual Skills by Serge Shima (CC BY 4.0).")

    def plan(self, idea, target_s, arc, shots, project=None, atmosphere="none", backlight=False, aperture="auto", light="from_world"):
        from . import cs_planner as P
        from . import cs_prompting as PR
        look = {"atmosphere": atmosphere, "backlight": bool(backlight), "aperture": aperture,
                "light_preset": "" if light == "from_world" else light}
        r = P.plan_scene(idea, target_s, project=project, arc=None if arc == "auto" else arc, count=shots or None, look=look)
        lines = [f"PLAN SCENE - {r['template']} - {len(r['shots'])} shots, {r['total_s']} s", ""]
        for s in r["shots"]:
            lines.append(f"{s['id']}  {s['length_s']:>4} s  {s['size']:<6} {s['angle']:<8} {s['move']:<13} {s['function']:<10} {s['title']}")
            lines.append(f"      {s['action']}")
            lines.append(f"      why the camera does this: {s['move_reason']}")
            if PR.summary(s):
                lines.append(f"      look: {PR.summary(s)}")
        lines += [""] + r["notes"] + ["", r["credit"]]
        return ("\n".join(lines), json.dumps({"scene": r["scene"], "shots": r["shots"]}, ensure_ascii=False, indent=1))


class CSRunGate:
    """Stops a graph before the sampler until 'run_for_real' is ticked. Shows the run card either way."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "run_card": ("STRING", {"forceInput": True}),
            "first_frame": ("IMAGE",),
            "prompt": ("STRING", {"forceInput": True}),
            "run_for_real": ("BOOLEAN", {"default": False, "label_on": "run for real", "label_off": "preview only",
                                         "tooltip": "Read the run card first. Tick, then Run. It switches back off after each run."}),
        }}
    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("first_frame", "prompt")
    FUNCTION = "gate"
    OUTPUT_NODE = True
    CATEGORY = CAT
    DESCRIPTION = "Run gate: while 'run for real' is off, everything after this node is blocked and only the run card is shown."

    def gate(self, run_card, first_frame, prompt, run_for_real):
        ui = {"text": [run_card]}
        if run_for_real:
            return {"ui": ui, "result": (first_frame, prompt)}
        msg = "Tick 'run for real' after reading the run card, then Run."
        try:
            from comfy_execution.graph import ExecutionBlocker
        except Exception:
            raise RuntimeError(msg)
        return {"ui": ui, "result": (ExecutionBlocker(msg), ExecutionBlocker(msg))}


class ADSUpscaleClip:
    """Keep only one 4x frame on the GPU. The video encoder consumes the CPU batch."""
    CATEGORY = "AI Director Studio"
    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "upscale"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"images": ("IMAGE",), "model_name": (folder_paths.get_filename_list("upscale_models"),),
                             "width": ("INT", {"default": 1080, "min": 1, "max": 1920}),
                             "height": ("INT", {"default": 1920, "min": 1, "max": 1920})}}

    @torch.inference_mode()
    def upscale(self, images, model_name, width, height):
        from comfy import model_management as mm, utils
        from spandrel import ModelLoader
        from torch.nn import functional as F

        device = mm.get_torch_device()
        mm.free_memory(5 * 1024**3, device)
        path = folder_paths.get_full_path_or_raise("upscale_models", model_name)
        model = ModelLoader().load_from_state_dict(utils.load_torch_file(path, safe_load=True)).eval()
        dtype = torch.float16 if device.type == "cuda" else torch.float32
        model.model.to(device=device, dtype=dtype, memory_format=torch.channels_last)
        count, h, w, _ = images.shape
        # Center crop before inference, e.g. 544 x 960 to 540 x 960 for portrait.
        cw, ch = min(w, round(h * width / height)), min(h, round(w * height / width))
        x, y = (w - cw) // 2, (h - ch) // 2
        result = torch.empty((count, height, width, 3), dtype=torch.float16, device="cpu")
        progress = utils.ProgressBar(count)
        for i in range(count):
            mm.throw_exception_if_processing_interrupted()
            src = images[i:i+1, y:y+ch, x:x+cw, :3].movedim(-1, 1).to(device=device, dtype=dtype)
            high = F.interpolate(model(src), size=(height, width), mode="area")
            # Retain brush texture and moderate frame-to-frame sharpening.
            base = F.interpolate(src, size=(height, width), mode="bilinear", align_corners=False)
            frame = high.lerp_(base, 0.17).clamp_(0, 1)
            result[i].copy_(frame[0].movedim(0, -1))
            progress.update(1)
        return (result,)


NODE_CLASS_MAPPINGS = {
    "ADSUpscaleClip": ADSUpscaleClip,
    "CSLoadImagePath": CSLoadImagePath,
    "CSLoadAudioPath": CSLoadAudioPath,
    "CSProjectLoad": CSProjectLoad, "CSProjectSave": CSProjectSave, "CSPlanCheck": CSPlanCheck,
    "CSShotSelect": CSShotSelect, "CSPromptBuilder": CSPromptBuilder, "CSClipCheck": CSClipCheck,
    "CSAssemble": CSAssemble, "CSBackgroundRestore": CSBackgroundRestore, "CSPanoramaCut": CSPanoramaCut,
    "CSCameraPlanner": CSCameraPlanner, "CSShotPlanner": CSShotPlanner, "CSRunGate": CSRunGate,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "CSLoadImagePath": "CS Load Image (path)",
    "CSLoadAudioPath": "CS Load Audio (path)",
    "CSProjectLoad": "CS Project Load", "CSProjectSave": "CS Project Save", "CSPlanCheck": "CS Plan Check",
    "CSShotSelect": "CS Shot Select", "CSPromptBuilder": "CS Prompt Builder (run card)", "CSClipCheck": "CS Clip Check",
    "CSAssemble": "CS Assemble + Export", "CSBackgroundRestore": "CS Background Restore",
    "CSPanoramaCut": "CS Panorama Cut (set frame)", "CSCameraPlanner": "CS Camera Planner",
    "CSShotPlanner": "CS Shot Planner (Plan scene)", "CSRunGate": "CS Run Gate",
}
