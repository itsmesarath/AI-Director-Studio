"""Continuity Studio core logic (no torch, no ComfyUI imports).

Everything here is zero-cost: JSON project handling, plan checks, prompt
assembly, frame metrics, background restore, panorama cuts, camera planning
and ffmpeg assembly. Nothing in this file calls a generator or the network.

Prompt rules adapted from Serge Shima - github.com/smixs/visual-skills (CC BY 4.0).
"""
from __future__ import annotations

import copy
import csv
import datetime as _dt
import glob
import json
import math
import os
import re
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

try:
    from . import cs_schema
    from . import cs_prompting
except ImportError:  # plain import (tests, tools)
    import cs_schema
    import cs_prompting

SCHEMA = "continuity_studio/1"

# --------------------------------------------------------------------------
# paths
# --------------------------------------------------------------------------
_TOKENS = {}


def set_path_tokens(**tokens):
    """Register {input}, {output}, {user}, {project} style tokens."""
    _TOKENS.update({k: v for k, v in tokens.items() if v})


def resolve_path(p, project=None):
    if not p:
        return ""
    s = str(p)
    toks = dict(_TOKENS)
    if project is not None and project.get("_dir"):
        toks.setdefault("project", project["_dir"])
        base = project.get("base_dir") or project["_dir"]
    else:
        base = ""
    for k, v in toks.items():
        s = s.replace("{" + k + "}", v)
    s = os.path.expanduser(s)
    if not os.path.isabs(s) and base:
        b = base
        for k, v in toks.items():
            b = b.replace("{" + k + "}", v)
        s = os.path.join(b, s)
    return os.path.normpath(s)


# --------------------------------------------------------------------------
# project file
# --------------------------------------------------------------------------
DEFAULT_SETTINGS = {
    "models": [
        {
            "id": "h3_local_fl2va", "label": "MiniMax H3 FL2VA int8 (local ComfyUI)",
            "backend": "comfyui", "min_shot_s": 5.0, "max_shot_s": 15.0,
            "fps": 24, "frame_grid": [17, 5], "start_frame": True, "end_frame": True,
            "max_refs": 2, "cost_per_run": 0, "cost_unit": "credits (local GPU)",
            "est_minutes": {"draft": 2, "final": 18},
            "prompt_preamble": "Use the supplied image as the exact opening frame.",
            "prompt_preamble_end": "The clip starts exactly on the first supplied frame and ends exactly on the last supplied frame.",
            "uses_at_names": False,
            "tested_frames": {"draft": 124, "final": 124},
            "comfy": {"unet": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                      "lora": "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
                      "clip": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "clip_type": "minimax",
                      "video_vae": "minimax_h3_video_vae_fp16.safetensors", "audio_vae": "minimax_h3_audio_vae_fp32.safetensors",
                      "vae_tile": [512, 64, 16, 8]},
            "notes": "Trained ~124-362 frames (5-15 s). Final needs --cache-none + VAEDecodeTiled on 16 GB VRAM / 32 GB RAM."
        },
        {
            "id": "h3_local_ref2va", "label": "MiniMax H3 Ref2VA int8 (local ComfyUI)",
            "backend": "comfyui", "min_shot_s": 5.0, "max_shot_s": 15.0,
            "fps": 24, "frame_grid": [17, 5], "start_frame": False, "end_frame": False,
            "max_refs": 9, "cost_per_run": 0, "cost_unit": "credits (local GPU)",
            "est_minutes": {"draft": 3, "final": 25},
            "prompt_preamble": "", "prompt_preamble_end": "", "uses_at_names": False,
            "notes": "Refs are tagged <Picture 1>..<Picture n> in the prompt."
        },
        {
            "id": "flow_veo", "label": "Google Flow - Veo (frames to video)",
            "backend": "flow", "min_shot_s": 8.0, "max_shot_s": 8.0,
            "fps": 24, "frame_grid": None, "start_frame": True, "end_frame": True,
            "max_refs": 3, "cost_per_run": None, "cost_unit": "Flow credits - read the exact number in Flow before every run",
            "est_minutes": {"draft": 2, "final": 4},
            "prompt_preamble": "", "prompt_preamble_end": "", "uses_at_names": True,
            "notes": "Fixed ~8 s clips; @Character references. Edit limits here when Flow changes."
        }
    ],
    "quality_profiles": {
        "draft": {"width": 544, "height": 960, "steps": 4, "lora_strength": 1.0,
                  "sampler": "res_multistep", "scheduler": "simple"},
        "final": {"width": 768, "height": 1344, "steps": 20, "lora_strength": 0.0,
                  "sampler": "euler", "scheduler": "beta"}
    },
    "check_thresholds": {
        "first_ssim": {"pass": 0.70, "warn": 0.50},
        "end_ssim": {"pass": 0.60, "warn": 0.40},
        "hist_corr": {"pass": 0.90, "warn": 0.75},
        "edge_corr": {"pass": 0.60, "warn": 0.40},
        "bg_ssim": {"pass": 0.60, "warn": 0.40},
        "sharpness_ratio": {"pass": 0.60, "warn": 0.40},
        "colour_shift": {"pass": 8.0, "warn": 16.0}
    },
    "banned_words": ["cinematic", "epic", "stunning", "masterpiece", "breathtaking",
                     "award-winning", "8k", "4k", "ultra detailed", "hyperrealistic", "beautiful"],
    "keep_line": "Keep faces, hair, clothes, props and the place exactly as in the attached frames and references.",
    "no_music_line": "No music.",
    "max_handoffs": 3,
    "ffmpeg_path": "",
    "export": {"crf": 14, "preset": "slow", "audio_bitrate": "192k", "crossfade_s": 0.0},
    "clip_audio": "keep_ambience",  # v2 reference clips: keep_ambience | mute (H3's own sound track; no speech is ever asked for)
}

DEFAULT_PROJECT = {
    "schema": SCHEMA, "title": "Untitled", "logline": "", "aspect": "9:16",
    "fps": 24, "target_length_s": 60.0, "tolerance_pct": 5.0,
    "default_model": "h3_local_fl2va", "quality": "draft",
    "style_line": "", "base_dir": "", "settings": DEFAULT_SETTINGS,
    "cast": [], "world": [], "shots": [], "log": []
}


def _merge_defaults(dst, src):
    for k, v in src.items():
        if k not in dst:
            dst[k] = copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(dst[k], dict) and k != "quality_profiles":
            _merge_defaults(dst[k], v)
    return dst


def load_project(path):
    with open(path, "r", encoding="utf-8") as f:
        p = json.load(f)
    _merge_defaults(p, DEFAULT_PROJECT)
    cs_schema.migrate(p)  # v2: additive keys, in memory only
    p["_path"] = os.path.abspath(path)
    p["_dir"] = os.path.dirname(p["_path"])
    return p


# Owner's hard rule: these project files are never written by the app, a node or a route. Open them, read them, and
# work on a copy ("Save as" under another name). Extra names can be added in settings.protected_projects of any project.
PROTECTED_PROJECTS = {"hanuman_ep01.json"}


class ProtectedProject(PermissionError):
    pass


def is_protected(path, project=None):
    names = set(PROTECTED_PROJECTS) | {str(n).lower() for n in (((project or {}).get("settings") or {}).get("protected_projects") or [])}
    return os.path.basename(str(path or "")).lower() in {n.lower() for n in names}


def save_project(project, path=None, backup=True):
    path = os.path.abspath(path or project.get("_path"))
    if is_protected(path, project):
        raise ProtectedProject(f"{os.path.basename(path)} is protected and is never changed. Nothing was saved. "
                               "Work on a copy: start a project or copy the file under another name.")
    if backup and os.path.exists(path):
        bdir = os.path.join(os.path.dirname(path), "backups")
        os.makedirs(bdir, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        prefix = os.path.join(bdir, f"{os.path.splitext(os.path.basename(path))[0]}_{stamp}")
        candidate = prefix + ".json"
        suffix = 1
        while True:
            try:
                target = open(candidate, "xb")
                break
            except FileExistsError:
                suffix += 1
                candidate = f"{prefix}_{suffix}.json"
        try:
            with target, open(path, "rb") as source:
                shutil.copyfileobj(source, target)
        except BaseException:
            os.remove(candidate)
            raise
    clean = {k: v for k, v in project.items() if not k.startswith("_")}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    project["_path"] = path
    project["_dir"] = os.path.dirname(path)
    return path


def log_event(project, text):
    project.setdefault("log", []).append({"t": _dt.datetime.now().isoformat(timespec="seconds"), "event": text})


def get_model(project, model_id=None):
    mid = model_id or project.get("default_model")
    for m in project["settings"]["models"]:
        if m["id"] == mid:
            return m
    raise KeyError(f"model '{mid}' not in settings.models")


def get_shot(project, shot_id):
    for s in project["shots"]:
        if s["id"].lower() == str(shot_id).strip().lower():
            return s
    raise KeyError(f"shot '{shot_id}' not found; shots: {[s['id'] for s in project['shots']]}")


def get_cast(project, cid):
    for c in project["cast"]:
        if c["id"] == cid:
            return c
    raise KeyError(f"cast '{cid}' not found")


def get_location(project, lid):
    for w in project["world"]:
        if w["id"] == lid:
            return w
    raise KeyError(f"location '{lid}' not found")


def ordered_shots(project):
    return sorted(project["shots"], key=lambda s: (s.get("scene", 0), s.get("order", 0)))


def snap_frames(seconds, fps=24, grid=(17, 5)):
    n = int(math.ceil(seconds * fps - 0.25))  # tolerate a quarter-frame undershoot (5.17 s @24 -> 124 frames)
    if not grid:
        return max(1, n)
    a, b = grid
    k = max(0, math.ceil((n - b) / a))
    return a * k + b


# --------------------------------------------------------------------------
# stage 2: plan check
# --------------------------------------------------------------------------
def plan_check(project, model_override=None):
    lines, problems, warns = [], [], []
    target = float(project.get("target_length_s", 0))
    tol = float(project.get("tolerance_pct", 5.0))
    total = 0.0
    shots = ordered_shots(project)
    lines.append(f"PLAN CHECK - {project.get('title')}  ({len(shots)} shots)")
    lines.append(f"{'shot':<8}{'len s':>6}  {'model':<16}{'limit s':>10}  status")
    for s in shots:
        L = float(s.get("length_s", 0))
        total += L
        try:
            m = get_model(project, model_override or s.get("model"))
        except KeyError as e:
            problems.append(f"{s['id']}: {e}")
            continue
        mx, mn = m.get("max_shot_s"), m.get("min_shot_s")
        st = "ok"
        if s.get("cut") == "hold" or s.get("generate") is False:
            st = "no generation (hold/still)"
        elif mx and L > mx + 1e-6:
            parts = math.ceil(L / mx)
            st = f"TOO LONG -> split into {parts} parts via last-frame hand-off"
            if parts - 1 > project["settings"].get("max_handoffs", 3):
                st += f" (>{project['settings'].get('max_handoffs', 3)} hand-offs: restart from a clean start frame)"
            problems.append(f"{s['id']}: {L:g}s > {m['id']} max {mx:g}s")
        elif mn and L < mn - 1e-6:
            st = f"shorter than model minimum {mn:g}s -> generate {mn:g}s and trim"
            warns.append(f"{s['id']}: {L:g}s < min {mn:g}s (trim in Assemble)")
        lines.append(f"{s['id']:<8}{L:>6.2f}  {m['id']:<16}{(str(mn) + '-' + str(mx)):>10}  {st}")
        # field checks
        if s.get("generate", True) and s.get("cut") != "hold":
            if not s.get("location"):
                warns.append(f"{s['id']}: no location")
            elif str(s["location"]).startswith("?"):
                warns.append(f"{s['id']}: waits for place {s['location'][1:]} (build it in World before Frames)")
            else:
                try:
                    get_location(project, s["location"])
                except KeyError as e:
                    problems.append(f"{s['id']}: {e}")
            for c in s.get("cast", []):
                cid = c["id"] if isinstance(c, dict) else c
                if str(cid).startswith("?"):
                    warns.append(f"{s['id']}: waits for cast {cid[1:]} (add them in Cast before Frames)")
                    continue
                try:
                    get_cast(project, cid)
                except KeyError as e:
                    problems.append(f"{s['id']}: {e}")
            if m.get("start_frame") and s.get("start_frame"):
                if not os.path.exists(resolve_path(s["start_frame"], project)):
                    warns.append(f"{s['id']}: start frame file missing: {s['start_frame']}")
            if s.get("end_frame") and not m.get("end_frame"):
                warns.append(f"{s['id']}: has an end frame but {m['id']} ignores end frames")
            if not (s.get("purpose") or "").strip():
                warns.append(f"{s['id']}: no purpose noted - does it change emotion, move the action or raise pressure?")
            bad = banned_hits(project, " ".join(str(s.get(k, "")) for k in ("action", "camera_move", "prompt_override")))
            if bad:
                warns.append(f"{s['id']}: empty words in prompt fields: {', '.join(bad)}")
    diff = total - target
    pct = (abs(diff) / target * 100.0) if target else 100.0
    lines.append("")
    lines.append(f"TOTAL {total:.2f}s vs TARGET {target:.2f}s  ->  {diff:+.2f}s ({pct:.1f}%, tolerance {tol:g}%)")
    if pct > tol:
        problems.append(f"running total {total:.2f}s is {pct:.1f}% off target {target:g}s (allowed {tol:g}%)")
    ok = not problems
    lines.append("")
    lines.append("RESULT: " + ("PASS - generation may be queued (each run still needs the owner's click)" if ok else "BLOCKED - fix the problems below before generating"))
    for p_ in problems:
        lines.append("  FAIL " + p_)
    for w in warns:
        lines.append("  WARN " + w)
    return {"pass": ok, "total_s": round(total, 3), "target_s": target, "off_pct": round(pct, 2),
            "problems": problems, "warnings": warns, "report": "\n".join(lines)}


def banned_hits(project, text):
    t = text.lower()
    return [w for w in project["settings"].get("banned_words", []) if re.search(r"\b" + re.escape(w.lower()) + r"\b", t)]


# --------------------------------------------------------------------------
# stage 6: prompt builder
# --------------------------------------------------------------------------
def _join(items):
    return "; ".join(i for i in items if i)


def placeholders_of(project, s):
    """v3 hard stop: names a shot still waits for (?Name cast or place, or ids that are not in the project)."""
    out = []
    for c in s.get("cast", []) or []:
        cid = c["id"] if isinstance(c, dict) else c
        if str(cid).startswith("?") or not any(x.get("id") == cid for x in project.get("cast", [])):
            out.append(str(cid).lstrip("?"))
    loc = s.get("location") or ""
    if loc and (str(loc).startswith("?") or not any(w.get("id") == loc for w in project.get("world", []))):
        out.append(str(loc).lstrip("?"))
    return out


def build_prompt(project, shot_id, model_id=None, quality=None):
    """Return dict(positive, negative, card, refs, ...) in the fixed order."""
    s = get_shot(project, shot_id)
    waiting = placeholders_of(project, s)
    if waiting:
        raise ValueError(f"{s['id']} waits for {', '.join(waiting)}. Add them in Cast or World first (Frames and Animate unlock after that).")
    m = get_model(project, model_id or s.get("model"))
    q = quality or project.get("quality", "draft")
    use_at = m.get("uses_at_names", False)
    parts, refs = [], []

    has_end = bool(s.get("end_frame")) and m.get("end_frame")
    pre = m.get("prompt_preamble_end") if has_end else m.get("prompt_preamble")
    if pre:
        parts.append(pre)
    # 1 style line, verbatim
    if project.get("style_line"):
        parts.append(project["style_line"].strip())
    # 2 location fixed description (+ standpoint)
    loc = None
    if s.get("location"):
        loc = get_location(project, s["location"])
        sp = (loc.get("standpoints") or {}).get(s.get("standpoint") or "", {})
        fixed = sp.get("fixed_description") or loc.get("fixed_description", "")
        if fixed:
            parts.append(fixed.strip())
        if loc.get("master_plate"):
            refs.append(("location master plate", loc["master_plate"]))
        if sp.get("set_frame"):
            refs.append(("set frame", sp["set_frame"]))
    # 3 identity lines
    never = []
    for c in s.get("cast", []):
        cid = c["id"] if isinstance(c, dict) else c
        card = get_cast(project, cid)
        name = card.get("flow_name") if (use_at and card.get("flow_name")) else card.get("name", cid)
        pos = c.get("position") if isinstance(c, dict) else ""
        line = f"{name}: {card.get('identity_line', '').strip()}"
        look = (s.get("look_refs") or {}).get(cid)
        if look:  # v3 look lock: the scene's wardrobe from the Cast card, word for word
            line += f" Wearing {look.strip().rstrip('.')}."
        if pos:
            line += f" ({pos})"
        parts.append(line)
        for k in ("front", "three_quarter", "full_body", "sheet"):
            r = (card.get("refs") or {}).get(k)
            if r:
                refs.append((f"{cid} {k}", r))
                break
        if card.get("never_changes"):
            never.append(f"{card.get('name', cid)}: " + ", ".join(card["never_changes"]))
    # 4 action in this shot only (timed beats allowed)
    if s.get("action"):
        parts.append(s["action"].strip())
    # 5 one camera move
    look = cs_prompting.look(project, s)
    cam = _join([s.get("framing", ""), ", ".join(x for x in (s.get("lens", ""), look["dof"]) if x), s.get("camera_move", "")])
    if cam:
        parts.append("Camera: " + cam + ".")
    # 6 dialogue
    for d in s.get("dialogue", []) or []:
        parts.append(f'{d.get("speaker")}: "{d.get("line")}"')
    # 7 ambient sound (location, same words every time) + shot sound
    snd = []
    if loc and loc.get("ambient_sound"):
        snd.append(loc["ambient_sound"].strip().rstrip("."))
    if s.get("sound"):
        snd.append(s["sound"].strip().rstrip("."))
    if snd:
        parts.append("Audio: " + "; ".join(snd) + ". " + ("" if s.get("dialogue") else "No dialogue. ") + project["settings"].get("no_music_line", "No music."))
    # 8 light line as seen by this camera
    light = s.get("light_as_seen") or (loc or {}).get("light_line", "")
    if light:
        parts.append("Light: " + light.strip())
    # 8a prompting look: light preset, atmosphere (+ backlight), respect line for revered figures
    if look["line"]:
        parts.append("Look: " + look["line"] + ".")
    # 8b v5: measured look from the LOCKED world profile of this standpoint (same words every time)
    prof = [x for x in ((loc or {}).get("profiles") or []) if x.get("locked") and x.get("standpoint") == s.get("standpoint") and x.get("sentence")]
    if prof:
        parts.append("Measured look: " + max(prof, key=lambda x: x.get("version", 0))["sentence"].strip())
    # 9 keep line
    parts.append(project["settings"].get("keep_line", ""))
    # 10 shot extras (owner's fix notes, kept last so they are easy to see)
    for x in s.get("prompt_notes", []) or []:
        parts.append(x.strip())
    if loc:
        if loc.get("never_changes"):
            never.append(f"{loc.get('name', loc['id'])}: " + ", ".join(loc["never_changes"]))
    neg = list(s.get("negatives", []) or [])
    negative = "; ".join(([", ".join(neg)] if neg else []) + never)
    positive = "\n".join(p for p in parts if p)
    if negative and m.get("backend") == "comfyui":
        # H3 BasicGuider has no negative input: carry the locks inside the prompt.
        positive += "\nNever: " + negative + "."
    if s.get("prompt_override"):
        positive = s["prompt_override"]
    refs.extend((f"extra ref", r) for r in s.get("refs", []) or [])
    refs = refs[: m.get("max_refs") or len(refs)] if m.get("max_refs") else refs
    return {"shot": s, "model": m, "quality": q, "positive": positive, "negative": negative,
            "refs": refs, "has_end": bool(has_end), "banned": banned_hits(project, positive), "look": look}


def run_card(project, shot_id, model_id=None, quality=None):
    b = build_prompt(project, shot_id, model_id, quality)
    s, m, q = b["shot"], b["model"], b["quality"]
    prof = project["settings"]["quality_profiles"].get(q, {})
    frames = snap_frames(float(s.get("length_s", 5)), m.get("fps", 24), m.get("frame_grid"))
    L = float(s.get("length_s", 5))
    gen_len = max(L, m.get("min_shot_s") or 0)
    frames = snap_frames(gen_len, m.get("fps", 24), m.get("frame_grid")) if m.get("frame_grid") else frames
    cost = m.get("cost_per_run")
    cost_s = (f"{cost} {m.get('cost_unit')}" if cost is not None else f"UNKNOWN - {m.get('cost_unit')}")
    est = (m.get("est_minutes") or {}).get(q)
    lines = [
        "=== RUN CARD (nothing has been queued) ===",
        f"Shot: {s['id']} (scene {s.get('scene')})  status: {s.get('status', 'planned')}",
        f"Model: {m['label']}  [{m['id']}]   quality: {q}",
        f"Length: {L:g}s planned -> {frames} frames @ {m.get('fps', 24)} fps" + (f" (generate {gen_len:g}s, trim in Assemble)" if gen_len > L else ""),
        f"Size: {prof.get('width')}x{prof.get('height')}  steps {prof.get('steps')}  sampler {prof.get('sampler')}/{prof.get('scheduler')}  lora {prof.get('lora_strength')}",
        f"Seed: {s.get('seed', 1)}",
        f"Start frame: {s.get('start_frame') or '-'}",
        f"End frame:   {s.get('end_frame') or '-'}" + ("" if b['has_end'] or not s.get('end_frame') else "  (ignored by this model)"),
        "References (location first, then characters, then props):",
    ] + [f"  - {k}: {v}" for k, v in b["refs"]] + [
        f"Cost: {cost_s}" + (f";  est. ~{est} min on the laptop" if est else ""),
        "", "--- FULL PROMPT ---", b["positive"],
        "", "--- NEGATIVE / NEVER CHANGES ---", b["negative"] or "-",
    ]
    if b["banned"]:
        lines.append("WARN empty words found: " + ", ".join(b["banned"]))
    for n in b["look"]["notes"]:
        lines.append("NOTE " + n)
    tested = (m.get("tested_frames") or {}).get(q)
    if tested and frames > tested:
        lines.append(f"WARN {frames} frames is more than this machine has been tested with at {q} ({tested}); "
                     "memory may run out - consider a shorter generation + trim, or split the shot.")
    lines.append("")
    lines.append("Approval: the owner reviews this card and clicks Queue. No automatic retries.")
    b.update({"frames": frames, "profile": prof, "card": "\n".join(lines),
              "prefix": f"continuity_studio/{_slug(project.get('title'))}/{s['id']}_{q}"})
    return b


def _slug(t):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(t or "project")).strip("_")[:40] or "project"


# --------------------------------------------------------------------------
# image helpers / metrics
# --------------------------------------------------------------------------
def load_rgb(path):
    return np.asarray(Image.open(path).convert("RGB"))


def _resize(a, size):
    return np.asarray(Image.fromarray(a).resize(size, Image.LANCZOS))


def _gray(a):
    a = a.astype(np.float64)
    return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]


def _box(x, r):
    # mean filter of size (2r+1) using integral image, same-size output (edge clamp)
    p = np.pad(x, r + 1, mode="edge")
    c = p.cumsum(0).cumsum(1)
    k = 2 * r + 1
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return s[: x.shape[0], : x.shape[1]] / (k * k)


def ssim_map(a, b, r=3):
    x, y = _gray(a), _gray(b)
    C1, C2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mx, my = _box(x, r), _box(y, r)
    sxx = _box(x * x, r) - mx * mx
    syy = _box(y * y, r) - my * my
    sxy = _box(x * y, r) - mx * my
    return ((2 * mx * my + C1) * (2 * sxy + C2)) / ((mx * mx + my * my + C1) * (sxx + syy + C2))


def hist_corr(a, b, bins=32):
    cs = []
    for ch in range(3):
        ha, _ = np.histogram(a[..., ch], bins=bins, range=(0, 256))
        hb, _ = np.histogram(b[..., ch], bins=bins, range=(0, 256))
        ha = ha - ha.mean()
        hb = hb - hb.mean()
        d = np.sqrt((ha * ha).sum() * (hb * hb).sum())
        cs.append(float((ha * hb).sum() / d) if d else 1.0)
    return float(np.mean(cs))


def _sobel(g):
    p = np.pad(g, 1, mode="edge")
    gx = (p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[1:-1, :-2] + p[2:, :-2])
    gy = (p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[:-2, 1:-1] + p[:-2, 2:])
    return np.hypot(gx, gy)


def edge_corr(a, b):
    ea, eb = _sobel(_gray(a)).ravel(), _sobel(_gray(b)).ravel()
    ea, eb = ea - ea.mean(), eb - eb.mean()
    d = np.sqrt((ea * ea).sum() * (eb * eb).sum())
    return float((ea * eb).sum() / d) if d else 1.0


def sharpness(a):
    g = _gray(a)
    p = np.pad(g, 1, mode="edge")
    lap = p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] - 4 * g
    return float(lap.var())


def colour_shift(a, b):
    return float(np.abs(a.reshape(-1, 3).mean(0) - b.reshape(-1, 3).mean(0)).mean())


def ring_mask(h, w, frac=0.2):
    m = np.zeros((h, w), bool)
    bh, bw = int(h * frac), int(w * frac)
    m[:bh, :] = m[-bh:, :] = True
    m[:, :bw] = m[:, -bw:] = True
    return m


def compare(ref, frame, size=(288, 512), bg_frac=0.2):
    """Metrics between a reference still and a video frame (both RGB uint8)."""
    r = _resize(ref, size)
    f = _resize(frame, size)
    sm = ssim_map(r, f)
    mask = ring_mask(size[1], size[0], bg_frac)
    return {
        "ssim": round(float(sm.mean()), 4),
        "bg_ssim": round(float(sm[mask].mean()), 4),
        "hist_corr": round(hist_corr(r, f), 4),
        "edge_corr": round(edge_corr(r, f), 4),
        "colour_shift": round(colour_shift(r, f), 2),
    }


# --------------------------------------------------------------------------
# video io (PyAV preferred, ffmpeg fallback)
# --------------------------------------------------------------------------
def find_ffmpeg(project=None):
    cand = []
    if project:
        cand.append(project["settings"].get("ffmpeg_path") or "")
    cand.append(shutil.which("ffmpeg") or "")
    la = os.environ.get("LOCALAPPDATA")
    if la:
        cand += sorted(glob.glob(os.path.join(la, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "*", "bin", "ffmpeg.exe")), reverse=True)
        cand.append(os.path.join(la, "Microsoft", "WinGet", "Links", "ffmpeg.exe"))
    try:
        import imageio_ffmpeg  # noqa
        cand.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    for c in cand:
        if c and os.path.exists(c):
            return c
    return None


def probe_video(path, project=None):
    try:
        import av
        with av.open(path) as c:
            v = c.streams.video[0]
            fps = float(v.average_rate) if v.average_rate else 24.0
            n = v.frames or 0
            if not n:
                n = sum(1 for _ in c.decode(video=0))
            dur = float(c.duration / 1e6) if c.duration else n / fps
            has_a = len(c.streams.audio) > 0
            return {"width": v.codec_context.width, "height": v.codec_context.height, "fps": fps,
                    "frames": n, "duration": dur, "has_audio": has_a, "codec": v.codec_context.name}
    except ImportError:
        pass
    ff = find_ffmpeg(project)
    fp = os.path.join(os.path.dirname(ff), "ffprobe" + (".exe" if ff.endswith(".exe") else ""))
    out = subprocess.run([fp, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    v = [s for s in j["streams"] if s["codec_type"] == "video"][0]
    num, den = v["r_frame_rate"].split("/")
    fps = float(num) / float(den)
    dur = float(j["format"].get("duration", 0))
    n = int(v.get("nb_frames") or round(dur * fps))
    return {"width": int(v["width"]), "height": int(v["height"]), "fps": fps, "frames": n, "duration": dur,
            "has_audio": any(s["codec_type"] == "audio" for s in j["streams"]), "codec": v["codec_name"]}


def read_frames(path, indices, project=None):
    """Return {index: RGB uint8} for the requested frame indices (negative = from end)."""
    info = probe_video(path, project)
    n = info["frames"]
    want = sorted({(i if i >= 0 else n + i) for i in indices})
    want = [min(max(0, i), n - 1) for i in want]
    out = {}
    try:
        import av
        with av.open(path) as c:
            for i, fr in enumerate(c.decode(video=0)):
                if i in want:
                    out[i] = fr.to_ndarray(format="rgb24")
                if len(out) == len(set(want)):
                    break
        # last frame may not be at n-1 when metadata frame count is off
        if want and want[-1] not in out:
            with av.open(path) as c:
                last = None
                for fr in c.decode(video=0):
                    last = fr
                out[want[-1]] = last.to_ndarray(format="rgb24")
    except ImportError:
        ff = find_ffmpeg(project)
        with tempfile.TemporaryDirectory() as td:
            sel = "+".join(f"eq(n\\,{i})" for i in want)
            subprocess.run([ff, "-v", "error", "-i", path, "-vf", f"select='{sel}'", "-vsync", "0",
                            os.path.join(td, "f%03d.png")], check=True)
            files = sorted(glob.glob(os.path.join(td, "f*.png")))
            for i, fp in zip(want, files):
                out[i] = load_rgb(fp)
    res = {}
    for i in indices:
        j = min(max(0, i if i >= 0 else n + i), n - 1)
        res[i] = out.get(j)
    return res, info


# --------------------------------------------------------------------------
# stage 7: check
# --------------------------------------------------------------------------
def _grade(value, th, higher_is_better=True):
    if value is None:
        return "n/a"
    if higher_is_better:
        return "pass" if value >= th["pass"] else ("warn" if value >= th["warn"] else "fail")
    return "pass" if value <= th["pass"] else ("warn" if value <= th["warn"] else "fail")


def _label(img, text, h=36):
    im = Image.fromarray(img)
    canvas = Image.new("RGB", (im.width, im.height + h), (18, 18, 18))
    canvas.paste(im, (0, h))
    d = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arial.ttf", 20)
    except Exception:
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 20)
        except Exception:
            font = ImageFont.load_default()
    d.text((8, 7), text, fill=(235, 235, 235), font=font)
    return np.asarray(canvas)


def _diff_heat(a, b):
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).mean(-1)
    d = np.clip(d * 3, 0, 255).astype(np.uint8)
    heat = np.stack([d, (d * 0.4).astype(np.uint8), 255 - d], -1)
    return heat


def clip_check(project, shot_id, clip_path=None, take_id=None, frames=None, out_dir=None, tile_h=640):
    """Compare first/mid/last frames of a clip with the shot's sources. Zero cost."""
    s = get_shot(project, shot_id)
    th = project["settings"]["check_thresholds"]
    take = None
    if take_id:
        take = next((t for t in s.get("takes", []) if t.get("id") == take_id), None)
        if take and not clip_path:
            clip_path = take.get("path")
    if not clip_path and frames is None:  # no take named: the approved take, else the newest take that has a file
        take = approved_take(s) or next((t for t in reversed(s.get("takes", []) or []) if t.get("path")), None)
        if take is None:
            raise ValueError(f"{shot_id} has no take to check yet. Make or add a take first.")
        clip_path, take_id = take.get("path"), take.get("id")
    if frames is None:
        cp = resolve_path(clip_path, project)
        fr, info = read_frames(cp, [0, -1], project)
        n = info["frames"]
        mid = read_frames(cp, [n // 2], project)[0][n // 2]
        first, last = fr[0], fr[-1]
    else:
        cp = clip_path or "(IMAGE input)"
        n = len(frames)
        first, mid, last = frames[0], frames[n // 2], frames[-1]
        info = {"frames": n, "width": first.shape[1], "height": first.shape[0], "fps": None}
    sf = ((take or {}).get("settings") or {}).get("start_frame_path") or s.get("start_frame")
    start = load_rgb(resolve_path(sf, project)) if sf else None
    end = load_rgb(resolve_path(s["end_frame"], project)) if s.get("end_frame") else None
    loc = get_location(project, s["location"]) if s.get("location") else None
    master = None
    if loc and loc.get("master_plate") and os.path.exists(resolve_path(loc["master_plate"], project)):
        master = load_rgb(resolve_path(loc["master_plate"], project))

    size = (288, 512) if first.shape[0] >= first.shape[1] else (512, 288)
    metrics, items = {}, []

    def add(name, value, key, higher=True, note=""):
        g = _grade(value, th[key], higher)
        items.append({"item": name, "value": value, "grade": g, "note": note})

    if start is not None:
        m0 = compare(start, first, size)
        metrics["first_vs_start"] = m0
        add("first frame matches start frame (SSIM)", m0["ssim"], "first_ssim")
        add("first frame colour histogram", m0["hist_corr"], "hist_corr")
        add("first frame line/edge match", m0["edge_corr"], "edge_corr")
        mm = compare(start, mid, size)
        metrics["mid_vs_start"] = mm
        add("background held at mid (ring SSIM)", mm["bg_ssim"], "bg_ssim", note="outer 20% border vs start frame")
        add("colour drift at mid (mean RGB shift)", mm["colour_shift"], "colour_shift", higher=False)
        ml = compare(start, last, size)
        metrics["last_vs_start"] = ml
        add("background held at end (ring SSIM)", ml["bg_ssim"], "bg_ssim")
        add("colour drift at end (mean RGB shift)", ml["colour_shift"], "colour_shift", higher=False)
        s0 = sharpness(_resize(start, size))
        metrics["sharpness"] = {"start": round(s0, 1), "first": round(sharpness(_resize(first, size)), 1),
                                "mid": round(sharpness(_resize(mid, size)), 1), "last": round(sharpness(_resize(last, size)), 1)}
        ratio = round(min(metrics["sharpness"]["mid"], metrics["sharpness"]["last"]) / s0, 3) if s0 else None
        metrics["sharpness"]["ratio_min"] = ratio
        add("detail kept (sharpness mid/last vs start)", ratio, "sharpness_ratio", note="low = softening / mushy line work")
    if end is not None:
        me = compare(end, last, size)
        metrics["last_vs_end"] = me
        add("last frame matches end frame (SSIM)", me["ssim"], "end_ssim")
        add("last frame colour histogram vs end", me["hist_corr"], "hist_corr")
    if master is not None:
        mp = {"hist_corr": round(hist_corr(_resize(master, size), _resize(mid, size)), 4)}
        metrics["mid_vs_master_palette"] = mp
        items.append({"item": "palette vs location master plate (info)", "value": mp["hist_corr"], "grade": "info",
                      "note": "different camera views differ; read as a trend only"})
    # previous shot continuity
    prev = _previous_approved_clip(project, s)
    if prev:
        try:
            pf = read_frames(resolve_path(prev, project), [-1], project)[0][-1]
            pm = compare(pf, first, size)
            metrics["first_vs_prev_last"] = pm
            items.append({"item": "cut from previous shot: colour continuity (info)", "value": pm["hist_corr"], "grade": "info",
                          "note": "match cuts / continues should be high"})
        except Exception as e:  # noqa
            items.append({"item": "previous shot last frame", "value": None, "grade": "info", "note": f"could not read: {e}"})

    # take length vs planned slot
    dur = info.get("duration") or (info["frames"] / info["fps"] if info.get("fps") else None)
    if dur:
        planned = float(s.get("length_s", 0) or 0)
        half = 0.5 / float(info.get("fps") or 24)  # half-frame tolerance
        g = "pass" if dur + half >= planned else ("warn" if dur >= planned * 0.8 else "fail")
        items.append({"item": "clip length covers the planned slot", "value": round(dur, 2), "grade": g,
                      "note": f"planned {planned:g}s" + ("" if g == "pass" else " - extend, slow the edit or re-plan the slot")})
    # human/agent review list (the numbers cannot judge these)
    ledger = []
    if loc:
        for lm in loc.get("landmarks", []):
            for d in lm.get("ledger", []):
                ledger.append(f"{lm.get('name')}: {d}")
    review = ["face (each character vs Cast refs)", "hair", "wardrobe", "props in hand",
              "landmarks present and on the correct side", "detail ledger items", "light direction",
              "screen direction", "motion speed / real-time feel"]
    for r in review:
        items.append({"item": r, "value": None, "grade": "review", "note": "look at the sheet / play the clip"})

    grades = [i["grade"] for i in items]
    verdict = "fail" if "fail" in grades else ("warn" if "warn" in grades else "pass")
    fixes = []
    for i in items:
        if i["grade"] == "fail" and len(fixes) < 2:
            fixes.append(_suggest_fix(i["item"]))

    # sheet
    tiles = []
    th_ = tile_h

    def tile(a, label):
        h, w = a.shape[:2]
        return _label(_resize(a, (int(w * th_ / h), th_)), label)
    row = []
    if start is not None:
        row.append(tile(start, "START frame (source)"))
    row += [tile(first, "clip FIRST"), tile(mid, "clip MID"), tile(last, "clip LAST")]
    if end is not None:
        row.append(tile(end, "END frame (source)"))
    elif master is not None:
        row.append(tile(master, "location MASTER"))
    row2 = []
    if start is not None:
        sz = (row[0].shape[1], th_)
        row2 = [tile(_diff_heat(_resize(start, sz), _resize(first, sz)), "diff start/first"),
                tile(_diff_heat(_resize(start, sz), _resize(mid, sz)), "diff start/mid"),
                tile(_diff_heat(_resize(start, sz), _resize(last, sz)), "diff start/last")]
    sheet = _grid([row, row2] if row2 else [row])
    tag = take_id or os.path.splitext(os.path.basename(str(cp)))[0]
    report = {"shot": s["id"], "take": tag, "clip": str(cp), "checked": _dt.datetime.now().isoformat(timespec="seconds"),
              "video": info, "verdict": verdict, "items": items, "metrics": metrics, "fix_suggestions": fixes}
    sheet_path = json_path = None
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        sheet_path = os.path.join(out_dir, f"{s['id']}_{_slug(tag)}_check.jpg")
        json_path = os.path.join(out_dir, f"{s['id']}_{_slug(tag)}_check.json")
        Image.fromarray(sheet).save(sheet_path, quality=90)
        report["sheet"] = sheet_path
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
    return report, sheet


def _grid(rows):
    hs = [max(t.shape[0] for t in r) for r in rows]
    ws = [sum(t.shape[1] for t in r) + 8 * (len(r) - 1) for r in rows]
    W = max(ws)
    H = sum(hs) + 8 * (len(rows) - 1)
    out = np.full((H, W, 3), 18, np.uint8)
    y = 0
    for r, h in zip(rows, hs):
        x = 0
        for t in r:
            out[y:y + t.shape[0], x:x + t.shape[1]] = t
            x += t.shape[1] + 8
        y += h + 8
    return out


def _suggest_fix(item):
    if "start frame" in item or "first frame" in item:
        return f"{item}: check the take used this start frame (crop vs stretch) or rebuild the start frame"
    if "end frame" in item:
        return f"{item}: regenerate with the end frame attached on a FL2VA model, or split the shot with a cut"
    if "background" in item:
        return f"{item}: lock the camera in the prompt and regenerate from the same frames, or edit the clip background"
    if "colour" in item:
        return f"{item}: colour-grade the clip back to the start frame (edit, no regeneration)"
    if "sharpness" in item or "detail" in item:
        return f"{item}: run the final profile (more steps, no turbo LoRA) or restore the face from the start frame"
    if "length" in item:
        return f"{item}: re-plan the slot length, or generate a longer take (more frames = more memory) - owner decides"
    return f"{item}: regenerate with a stronger reference"


def _previous_approved_clip(project, shot):
    shots = ordered_shots(project)
    idx = [x["id"] for x in shots].index(shot["id"])
    for p in reversed(shots[:idx]):
        t = approved_take(p)
        if t:
            return t.get("path")
    return None


def approved_take(shot):
    aid = shot.get("approved_take")
    for t in shot.get("takes", []) or []:
        if t.get("id") == aid:
            return t
    return None


def record_check(project, shot_id, take_id, report):
    s = get_shot(project, shot_id)
    for t in s.setdefault("takes", []):
        if t.get("id") == take_id:
            t["check"] = {"verdict": report["verdict"], "checked": report["checked"],
                          "sheet": report.get("sheet"), "fixes": report["fix_suggestions"],
                          "key": {i["item"]: i["value"] for i in report["items"] if i["value"] is not None}}
            break
    else:
        s["takes"].append({"id": take_id, "path": report["clip"], "check": {"verdict": report["verdict"], "sheet": report.get("sheet")}})
    log_event(project, f"check {shot_id}/{take_id}: {report['verdict']}")


# --------------------------------------------------------------------------
# stage 5: background restore (frame clean-up after an image edit)
# --------------------------------------------------------------------------
def background_restore(set_frame, edited, threshold=18, grow=12, feather=6):
    """Put back every set-frame pixel the edit did not need to change."""
    if set_frame.shape != edited.shape:
        set_frame = _resize(set_frame, (edited.shape[1], edited.shape[0]))
    d = np.abs(set_frame.astype(np.int16) - edited.astype(np.int16)).max(-1).astype(np.float32)
    d = _box(d, 2)
    m = (d > threshold).astype(np.float32)
    if grow > 0:
        m = (_box(m, grow) > 0.02).astype(np.float32)
    if feather > 0:
        m = np.clip(_box(m, feather), 0, 1)
    out = edited.astype(np.float32) * m[..., None] + set_frame.astype(np.float32) * (1 - m[..., None])
    return out.clip(0, 255).astype(np.uint8), m, float(m.mean())


# --------------------------------------------------------------------------
# stage 4: panorama cut + camera planner
# --------------------------------------------------------------------------
def panorama_cut(pano, heading_deg, pitch_deg=0.0, hfov_deg=60.0, out_w=768, out_h=1344):
    """Flat view from a 2:1 equirectangular panorama (centre column = north)."""
    H, W = pano.shape[:2]
    f = (out_w / 2) / math.tan(math.radians(hfov_deg) / 2)
    xs = np.arange(out_w) - out_w / 2 + 0.5
    ys = np.arange(out_h) - out_h / 2 + 0.5
    x, y = np.meshgrid(xs, ys)
    z = np.full_like(x, f)
    # camera: x right, y down, z forward ; rotate pitch then yaw
    p = math.radians(pitch_deg)
    y2 = y * math.cos(p) - z * math.sin(p)
    z2 = y * math.sin(p) + z * math.cos(p)
    yaw = math.radians(heading_deg)
    x3 = x * math.cos(yaw) + z2 * math.sin(yaw)
    z3 = -x * math.sin(yaw) + z2 * math.cos(yaw)
    lon = np.arctan2(x3, z3)  # 0 = north
    lat = np.arctan2(-y2, np.hypot(x3, z3))
    u = ((lon / (2 * math.pi) + 0.5) * W) % W
    v = np.clip((0.5 - lat / math.pi) * H, 0, H - 1)
    return pano[v.astype(int), u.astype(int) % W]


def camera_plan(project, location_id, cam_xy, heading_deg, hfov_deg=54.0):
    """Which landmarks a camera sees, ordered frame left -> frame right.

    Map convention: x = metres east, y = metres north, heading 0 = north, 90 = east.
    """
    loc = get_location(project, location_id)
    cx, cy = cam_xy
    seen, hidden = [], []
    walls = [w for w in loc.get("walls", []) if w.get("a") and w.get("b")]
    for lm in loc.get("landmarks", []):
        if lm.get("xy") is None:
            continue
        dx, dy = lm["xy"][0] - cx, lm["xy"][1] - cy
        blocker = next((w for w in walls if _seg_cross((cx, cy), lm["xy"], w["a"], w["b"])), None)
        bearing = math.degrees(math.atan2(dx, dy)) % 360
        rel = (bearing - heading_deg + 540) % 360 - 180  # -left / +right
        dist = math.hypot(dx, dy)
        facing_side = _side_seen(-dx, -dy)
        rec = {"id": lm.get("id"), "name": lm.get("name"), "rel_deg": round(rel, 1), "dist_m": round(dist, 1),
               "frame_x": round(0.5 + math.tan(math.radians(rel)) / (2 * math.tan(math.radians(hfov_deg / 2))), 2) if abs(rel) < 89 else None,
               "side_visible": facing_side}
        if blocker is not None:
            rec["hidden_by"] = blocker.get("name") or blocker.get("id") or "wall"
        (seen if abs(rel) <= hfov_deg / 2 and blocker is None else hidden).append(rec)
    seen.sort(key=lambda r: r["rel_deg"])
    lines = [f"CAMERA at {cam_xy} heading {heading_deg} deg, lens hfov {hfov_deg} deg - {loc.get('name')}",
             "In frame, left to right:"]
    for r in seen:
        pos = "frame left" if r["frame_x"] < 0.38 else ("frame right" if r["frame_x"] > 0.62 else "centre")
        lines.append(f"  {r['name']}: {pos} (x={r['frame_x']}), {r['dist_m']} m, its {r['side_visible']} side faces camera")
    lines.append("Out of frame / hidden: " + (", ".join(f"{r['name']} ({'behind ' + r['hidden_by'] if r.get('hidden_by') else format(r['rel_deg'], '+.0f') + ' deg'})" for r in hidden) or "-"))
    if not walls:
        lines.append("(No walls drawn on the map: occlusion not checked.)")
    return {"in_frame": seen, "out_of_frame": hidden, "text": "\n".join(lines)}


def _side_seen(dx, dy):
    ang = math.degrees(math.atan2(dx, dy)) % 360
    return ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][int((ang + 22.5) // 45) % 8]


# --------------------------------------------------------------------------
# stage 8: assemble
# --------------------------------------------------------------------------
def parse_clip_list(text):
    """Lines: path | in_s | out_s | label   (in/out optional)."""
    items = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        f = [x.strip() for x in ln.split("|")]
        items.append({"path": f[0], "trim_in_s": float(f[1]) if len(f) > 1 and f[1] else 0.0,
                      "trim_out_s": float(f[2]) if len(f) > 2 and f[2] else 0.0,
                      "label": f[3] if len(f) > 3 and f[3] else os.path.splitext(os.path.basename(f[0]))[0]})
    return items


def approved_clip_list(project):
    items, skipped = [], []
    for s in ordered_shots(project):
        t = approved_take(s)
        if not t or t.get("nc_test"):  # nc_test: made with a non-commercial test engine (StoryMem) - never assembled
            skipped.append(s["id"])
            continue
        items.append({"path": t["path"], "trim_in_s": float(s.get("trim_in_s", 0) or 0),
                      "trim_out_s": float(s.get("trim_out_s", 0) or 0),
                      "label": f"{int(s.get('scene', 0)):02d}_S{int(s.get('scene', 0)):02d}_{s['id']}_{t['id']}",
                      "shot": s["id"]})
    return items, skipped


def assemble(project, items, out_name, out_dir, make_package=True, crossfade_s=None):
    ff = find_ffmpeg(project)
    if not ff:
        raise RuntimeError("ffmpeg not found: set settings.ffmpeg_path in the project file")
    exp = project["settings"].get("export", {})
    xf = float(exp.get("crossfade_s", 0) if crossfade_s is None else crossfade_s)
    os.makedirs(out_dir, exist_ok=True)
    infos = []
    for it in items:
        p = resolve_path(it["path"], project)
        if not os.path.exists(p):
            raise FileNotFoundError(p)
        it["abs"] = p
        infos.append(probe_video(p, project))
    tw = max(i["width"] for i in infos)
    th = max(i["height"] for i in infos)
    fps = infos[0]["fps"] or project.get("fps", 24)
    same = len({(i["width"], i["height"], round(i["fps"], 3), i["codec"], i["has_audio"]) for i in infos}) == 1
    no_trim = all(not it["trim_in_s"] and not it["trim_out_s"] and not it.get("colour") for it in items)
    out_path = os.path.join(out_dir, out_name if out_name.endswith(".mp4") else out_name + ".mp4")
    log = []
    if same and no_trim and xf <= 0:
        lst = os.path.join(out_dir, "_concat.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for it in items:
                f.write("file '" + it["abs"].replace("\\", "/").replace("'", "'\\''") + "'\n")
        cmd = [ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", out_path]
        mode = "stream copy (bit-exact source quality)"
    else:
        cmd = [ff, "-y", "-v", "error"]
        fl = []
        for k, (it, inf) in enumerate(zip(items, infos)):
            cmd += ["-i", it["abs"]]
        segs = []
        for k, (it, inf) in enumerate(zip(items, infos)):
            start = it["trim_in_s"]
            end = inf["duration"] - it["trim_out_s"]
            if end <= start:
                raise ValueError(f"{it['label']}: trims remove the whole clip")
            it["dur"] = end - start
            lut = ""
            if it.get("colour"):
                g, o = it["colour"]["gain"], it["colour"]["offset"]
                lut = ("format=rgb24," + "lutrgb=" + ":".join(f"{ch}='clip(val*{g[i]:.4f}+{o[i]:.2f},0,255)'" for i, ch in enumerate("rgb")) + ",")
            fl.append(f"[{k}:v]trim=start={start:.4f}:end={end:.4f},setpts=PTS-STARTPTS,"
                      f"scale={tw}:{th}:flags=lanczos,fps={fps:g},{lut}format=yuv420p,setsar=1[v{k}]")
            if inf["has_audio"]:
                fl.append(f"[{k}:a]atrim=start={start:.4f}:end={end:.4f},asetpts=PTS-STARTPTS,"
                          f"aresample=48000,aformat=channel_layouts=stereo[a{k}]")
            else:
                fl.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={it['dur']:.4f}[a{k}]")
            segs.append(k)
        if xf > 0 and len(segs) > 1:
            cur_v, cur_a, acc = "v0", "a0", items[0]["dur"]
            for k in segs[1:]:
                off = acc - xf
                fl.append(f"[{cur_v}][v{k}]xfade=transition=fade:duration={xf}:offset={off:.4f}[vx{k}]")
                fl.append(f"[{cur_a}][a{k}]acrossfade=d={xf}[ax{k}]")
                cur_v, cur_a = f"vx{k}", f"ax{k}"
                acc = acc + items[k]["dur"] - xf
            vmap, amap = f"[{cur_v}]", f"[{cur_a}]"
        else:
            fl.append("".join(f"[v{k}][a{k}]" for k in segs) + f"concat=n={len(segs)}:v=1:a=1[vout][aout]")
            vmap, amap = "[vout]", "[aout]"
        cmd += ["-filter_complex", ";".join(fl), "-map", vmap, "-map", amap,
                "-c:v", "libx264", "-crf", str(exp.get("crf", 14)), "-preset", exp.get("preset", "slow"),
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", exp.get("audio_bitrate", "192k"),
                "-movflags", "+faststart", out_path]
        mode = f"re-encode x264 crf {exp.get('crf', 14)} {tw}x{th} @ {fps:g} fps" + (f", crossfade {xf}s" if xf > 0 else ", straight cuts")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr[-1500:])
    res = probe_video(out_path, project)
    log.append(f"ASSEMBLED {len(items)} clips -> {out_path}")
    log.append(f"mode: {mode}")
    log.append(f"result: {res['width']}x{res['height']} {res['fps']:.3f} fps, {res['frames']} frames, {res['duration']:.2f}s, audio={res['has_audio']}")
    for it, inf in zip(items, infos):
        log.append(f"  {it['label']}: {inf['width']}x{inf['height']} {inf['duration']:.2f}s  in {it['trim_in_s']:g}s out {it['trim_out_s']:g}s")
    if (tw, th) != (infos[0]["width"], infos[0]["height"]) or len({(i['width'], i['height']) for i in infos}) > 1:
        log.append(f"  note: mixed sizes, smaller clips upscaled to {tw}x{th} (lanczos)")
    pkg = None
    if make_package:
        pkg = os.path.join(out_dir, os.path.splitext(os.path.basename(out_path))[0] + "_package")
        os.makedirs(pkg, exist_ok=True)
        for n, it in enumerate(items, 1):
            shutil.copy2(it["abs"], os.path.join(pkg, f"{n:02d}_{_slug(it['label'])}.mp4"))
        with open(os.path.join(pkg, "shot_list.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["order", "label", "shot", "source", "trim_in_s", "trim_out_s", "width", "height", "duration_s", "check"])
            for n, (it, inf) in enumerate(zip(items, infos), 1):
                chk = ""
                if it.get("shot"):
                    t = approved_take(get_shot(project, it["shot"]))
                    chk = ((t or {}).get("check") or {}).get("verdict", "")
                w.writerow([n, it["label"], it.get("shot", ""), it["abs"], it["trim_in_s"], it["trim_out_s"],
                            inf["width"], inf["height"], round(inf["duration"], 3), chk])
        clean = {k: v for k, v in project.items() if not k.startswith("_")}
        with open(os.path.join(pkg, "project.json"), "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=2, ensure_ascii=False)
        log.append(f"package (Download all): {pkg}")
    return {"path": out_path, "package": pkg, "result": res, "report": "\n".join(log)}


def shot_table(project):
    pc = plan_check(project)
    rows = []
    for s in ordered_shots(project):
        t = approved_take(s)
        rows.append({"id": s["id"], "scene": s.get("scene"), "length_s": s.get("length_s"), "location": s.get("location"),
                     "cast": [c["id"] if isinstance(c, dict) else c for c in s.get("cast", [])],
                     "status": s.get("status", "planned"), "model": s.get("model") or project.get("default_model"),
                     "start_frame": s.get("start_frame"), "end_frame": s.get("end_frame"),
                     "takes": [{"id": x.get("id"), "verdict": (x.get("check") or {}).get("verdict")} for x in s.get("takes", [])],
                     "approved_take": s.get("approved_take"), "verdict": ((t or {}).get("check") or {}).get("verdict"),
                     "purpose": s.get("purpose", "")})
    return {"title": project.get("title"), "target_s": project.get("target_length_s"), "total_s": pc["total_s"],
            "off_pct": pc["off_pct"], "plan_pass": pc["pass"], "quality": project.get("quality"),
            "style_line": project.get("style_line"), "shots": rows, "problems": pc["problems"], "warnings": pc["warnings"]}


def _seg_cross(p, q, a, b):
    def o(p1, p2, p3):
        return (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])
    d1, d2, d3, d4 = o(a, b, p), o(a, b, q), o(p, q, a), o(p, q, b)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


# --------------------------------------------------------------------------
# frame extraction + colour match (long clip chain)
# --------------------------------------------------------------------------
def extract_frame(video_path, index, out_path, project=None):
    fr, info = read_frames(video_path, [index], project)
    a = fr[index]
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    Image.fromarray(a).save(out_path)
    return out_path, info


def colour_match_params(ref_rgb, frame_rgb, strength=1.0):
    """Per-channel gain/offset that maps frame's mean/std onto ref's (for lutrgb)."""
    r = ref_rgb.reshape(-1, 3).astype(np.float64)
    f = frame_rgb.reshape(-1, 3).astype(np.float64)
    g = np.clip(r.std(0) / np.maximum(f.std(0), 1e-3), 0.8, 1.25)
    o = r.mean(0) - f.mean(0) * g
    g = 1 + (g - 1) * strength
    o = o * strength
    return {"gain": [round(float(x), 4) for x in g], "offset": [round(float(x), 2) for x in o]}
