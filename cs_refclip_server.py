"""v2 milestone 5 routes: send a scene's clip to the LOCAL H3.

/cs/api/scene/clip_graph  POST build the graph and let ComfyUI validate it; returns the run card. Never queues.
/cs/api/scene/queue_clip  POST queue ONE clip; needs confirm == "QUEUE" from the app dialog. No retries.

Reference mode: the scene's approved images in slot order + the compiled prompt (<Picture N>) -> MiniMaxH3ReferenceToVideo.
If the scene carries on from the previous one AS THE START FRAME, the clip switches to first-frame mode (FL2VA) with
that frame and sends no reference images: one mode per request. Sound: settings.clip_audio keep_ambience | mute.
API (partner) H3 route: not set up; it would need a cost card and your yes per run.
"""
import datetime as _dt
import os

from . import cs_server as S
from . import cs_core as core
from . import cs_compile as CC
from . import cs_refclip as R
from . import cs_image_server as IMS
from .cs_scenes_server import _proj, _lib, _write, _scene, _scene_shots, _ctx

routes = S.routes


def _model(p, mid):
    return next((m for m in p["settings"]["models"] if m["id"] == mid), None) or next(m for m in core.DEFAULT_SETTINGS["models"] if m["id"] == mid)


def _build(p, b):
    lib, sc = _lib(p), _scene(p, b["scene"])
    shot = next((s for s in _scene_shots(p, sc) if s["id"].lower() == str(b.get("shot") or "").lower()), None)
    if not shot:
        raise ValueError(f"{b.get('shot')} is not a shot of scene {sc['id']}")
    if not sc.get("references"):
        raise ValueError("set the scene's reference images first (Scenes, section 6)")
    q = b.get("quality") or "draft"
    prof = dict(p["settings"]["quality_profiles"].get(q) or {})
    cat = CC.from_library(lib)
    clip = CC.studio_clip(sc, shot, lib)
    missing = [r["asset"] for r in clip["references"] if r["asset"] not in cat]
    if missing:
        raise ValueError("not in the library: " + ", ".join(missing))
    text = shot.get("prompt_override_v2") or CC.compile_prompt(_ctx(lib), cat, clip)
    seed = int(shot.get("seed") or 1)
    frames = R.frames_for(float(shot.get("length_s") or 5))
    audio = (p["settings"].get("clip_audio") or "keep_ambience")
    n = len(shot.get("takes") or []) + 1
    prefix = S._safe_prefix(f"continuity_studio/{core._slug(p.get('title'))}/{shot['id']}_ref_take{n:02d}")
    use = (sc.get("continuity") or {}).get("use")
    if use == "start_frame":
        ct = lib["assets"].get((sc.get("continuity") or {}).get("asset") or "")
        v = ct and next((x for x in ct["versions"] if x["version"] == ct.get("approved_version")), None)
        if not v:
            raise ValueError("carry on as the start frame is on, but no frame of the previous scene has been taken")
        m = _model(p, "h3_local_fl2va")
        prompt = R.first_frame_text(text)
        g = S._h3_api(p, m, prof, prompt, frames, seed, v["file"], None, prefix)
        if audio == "mute":
            g["17"]["inputs"].pop("audio", None)
            g.pop("16", None)
        checks = [c for c in CC.validate(text, clip, cat) if c["level"] == "block" and "approved" in c["text"]]
        card = {"mode": "first_frame", "model": m["id"], "start_frame": v["file"], "images": [], "prompt": prompt}
        check_ref = v["file"]
    else:
        checks = CC.validate(text, clip, cat, first_frame=None)
        imgs, used = [], []
        for r in sorted(clip["references"], key=lambda x: x["slot"]):
            e = cat[r["asset"]]
            f = (e["files"].get("face") if r.get("file") == "face" else None) or e["files"].get("full")
            if not f:
                if e.get("approved") is not False:  # unapproved assets are already listed by validate()
                    checks.append({"level": "block", "text": f"{r['asset']} has no approved image file"})
                continue
            imgs.append(IMS._abs(p, f))
            used.append({"slot": r["slot"], "asset": r["asset"], "version": e.get("version"), "role": r["role"], "file": f})
        m = _model(p, "h3_local_ref2va")
        prompt = CC.to_picture_tags(text)
        g = R.ref_graph(prof, prompt, frames, seed, imgs, prefix, audio, fps=m.get("fps", 24)) if imgs else None
        card = {"mode": "reference", "model": m["id"], "images": used, "prompt": prompt}
        plate = next((u for u in used if u["role"] == "location"), None)
        check_ref = plate["file"] if plate else None
    blocks = [c["text"] for c in checks if c["level"] == "block"]
    card.update(shot=shot["id"], scene=sc["id"], quality=q, frames=frames, seconds=round(frames / 24, 2), seed=seed, audio=audio,
                est_minutes=(m.get("est_minutes") or {}).get(q), cost="0 (local GPU)", checks=checks, blocked=blocks,
                canonical_text=text, override=bool(shot.get("prompt_override_v2")))
    return g, card, shot, prof, check_ref


@routes.post("/cs/api/scene/clip_graph")
async def cs_scene_clip_graph(request):
    b = await S._json(request)
    try:
        p = S._load(_proj(b))
        g, card, shot, prof, _ = _build(p, b)
        if g is not None and not card["blocked"] and b.get("validate", True):
            card["validation"] = await S._validate(g)
        return S._ok({"card": card})
    except Exception as e:
        return S._err(e)


@routes.post("/cs/api/scene/queue_clip")
async def cs_scene_queue_clip(request):
    """Queues ONE clip. Requires confirm == 'QUEUE' (the app's confirm dialog). No retries."""
    b = await S._json(request)
    if b.get("confirm") != "QUEUE":
        return S._err("refused: queueing needs the explicit confirm from the app dialog", 403)
    try:
        name = _proj(b)
        p0 = S._load(name)
        if core.is_protected(S._pname(name), p0):
            return S._err("this project is protected; work on a copy", 403)
        g, card, shot, prof, check_ref = _build(p0, b)
        if card["blocked"]:
            return S._err("not ready: " + "; ".join(card["blocked"]), 409)
        v = await S._validate(g)
        if not v["valid"]:
            return S._err("graph did not validate: " + str(v)[:1500])
        pid = await S._post_gpu(g, b.get("client_id") or "continuity-studio", "h3", f"clip {shot['id']} ({card['mode']})")

        def fn(p):
            s = core.get_shot(p, shot["id"])
            tid = f"v{len(s.get('takes') or []) + 1:02d}"
            s.setdefault("takes", []).append({
                "id": tid, "status": "queued", "prompt_id": pid, "quality": card["quality"], "model": card["model"], "mode": card["mode"],
                "references": card["images"], "prompt_sent": card["prompt"], "canonical_prompt": card["canonical_text"],
                "settings": dict(prof, frames=card["frames"], seed=card["seed"], audio=card["audio"], start_frame_path=check_ref,
                                 engine="h3_local", scene=card["scene"]),
                "made": _dt.datetime.now().isoformat(timespec="seconds")})
            core.log_event(p, f"QUEUED {s['id']} {tid} ({card['mode']}, {card['quality']}) prompt {pid} - owner confirmed in app")
            return tid
        p, tid = await _write(name, fn)
        return S._ok({"prompt_id": pid, "take": tid, "mode": card["mode"]})
    except Exception as e:
        return S._err(e, 409 if "GPU busy" in str(e) else 400)
