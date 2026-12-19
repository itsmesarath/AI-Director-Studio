"""HTTP routes for the Continuity Studio app (registered on ComfyUI's PromptServer).

Everything is zero-cost EXCEPT the two queue routes (/cs/api/queue_shot and
/cs/api/long/queue), which refuse unless the body carries confirm == "QUEUE" - the app
sends that only after the owner's click and confirm dialog. Nothing retries automatically.
"""
import asyncio
import copy
import datetime as _dt
import json
import os
import re
import shutil
import uuid

import aiohttp
import numpy as np
from aiohttp import web
from PIL import Image

import folder_paths
from server import PromptServer

from . import cs_core as core
from . import cs_longclip as lcm
from . import cs_grammar as grammar
from . import cs_planner as planner
from . import cs_prompting as prompting
from . import cs_lint as linter
from . import cs_ollama as ollama
from . import cs_director as director
from . import cs_outline as outline
from . import cs_coverage as coverage
from . import cs_snapshots as snapshots
from . import cs_animatic as animatic
from . import cs_export as exporter
from . import cs_screenplay as screenplay
from . import cs_templates as templates
from . import cs_consistency as consistency
from . import cs_engines as engines
from . import cs_audio as audio
from . import cs_audio_run as audio_run
from . import cs_audio_graphs as agraphs
from . import gpu_lane
from . import cs_storymem as smem
from . import cs_storymem_run as smem_run
from .nodes import PROJECT_DIR, _list_projects

routes = PromptServer.instance.routes
HERE = os.path.dirname(__file__)
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VID_EXT = {".mp4", ".mov", ".webm", ".mkv"}
AUD_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
_last_backup = {}
_IMPROVING = {"on": False}
_watchers = {}
_plocks = {}   # one lock per project file: load, change and save of the run state never interleave


def _pkey(name_or_path):
    return os.path.basename(_pname(name_or_path)).lower()


def _plock(name_or_path):
    return _plocks.setdefault(_pkey(name_or_path), asyncio.Lock())


def _ok(data=None, **kw):
    d = {"ok": True}
    if data is not None:
        d.update(data if isinstance(data, dict) else {"data": data})
    d.update(kw)
    return web.json_response(d)


def _err(msg, status=400):
    return web.json_response({"ok": False, "error": str(msg)}, status=status)


def _pname(name):
    name = os.path.basename(str(name or ""))
    if not name:
        raise ValueError("no project name")
    if not name.lower().endswith(".json"):
        name += ".json"
    return os.path.join(PROJECT_DIR, name)


def _load(name):
    return core.load_project(_pname(name))


def _roots():
    return [os.path.abspath(folder_paths.get_input_directory()), os.path.abspath(folder_paths.get_output_directory()),
            os.path.abspath(folder_paths.get_user_directory())]


def _safe(path):
    ap = os.path.abspath(path)
    for r in _roots():
        if os.path.commonpath([ap, r]) == r:
            return ap
    raise PermissionError(f"path outside ComfyUI input/output/user: {path}")


def _to_token(ap):
    ap = os.path.abspath(ap)
    for tok, r in (("{input}", folder_paths.get_input_directory()), ("{output}", folder_paths.get_output_directory()),
                   ("{user}", folder_paths.get_user_directory())):
        r = os.path.abspath(r)
        if os.path.commonpath([ap, r]) == r:
            return tok + "/" + os.path.relpath(ap, r).replace("\\", "/")
    return ap


async def _json(request):
    try:
        return await request.json()
    except Exception:
        return {}


def _save(project, force_backup=False):
    path = project.get("_path")
    key = os.path.abspath(path)
    now = _dt.datetime.now().timestamp()
    backup = force_backup or (now - _last_backup.get(key, 0) > 300)
    if backup:
        _last_backup[key] = now
    core.save_project(project, path, backup=backup)
    return path, backup


def _work_dir(project, *sub):
    d = os.path.join(folder_paths.get_input_directory(), "continuity_studio", core._slug(project.get("title")), *sub)
    os.makedirs(d, exist_ok=True)
    return d


def _out_dir(project, *sub):
    d = os.path.join(folder_paths.get_output_directory(), "continuity_studio", core._slug(project.get("title")), *sub)
    os.makedirs(d, exist_ok=True)
    return d


async def _bg(fn):
    return await asyncio.get_running_loop().run_in_executor(None, fn)


# ================================================================= projects
@routes.get("/cs/api/projects")
async def cs_projects(request):
    return _ok({"dir": PROJECT_DIR, "projects": _list_projects()})


@routes.get("/cs/api/project")
async def cs_project_get(request):
    try:
        p = _load(request.query.get("name"))
        return _ok({"project": {k: v for k, v in p.items() if not k.startswith("_")}, "path": p["_path"],
                    "mtime": os.path.getmtime(p["_path"]), "protected": core.is_protected(p["_path"], p)})
    except Exception as e:
        return _err(e, 404)


def _guard_v5(proj, old):
    from . import cs_profile
    notes = cs_profile.guard_save(proj, old)
    if old:  # locked image versions and the app-written job/asset lists only change through the app's routes
        for k in ("image_assets", "image_jobs", "analysis_jobs", "library"):  # library: v2 scenes, changed only by /cs/api/library*
            if old.get(k) is not None and proj.get(k) != old.get(k):
                proj[k] = old[k]
                notes.append(f"kept {k} from disk (changed only by the image routes)")
    return notes


@routes.post("/cs/api/project/save")
async def cs_project_save(request):
    b = await _json(request)
    try:
        proj = b["project"]
        if proj.get("schema") != core.SCHEMA:
            return _err("not a continuity_studio/1 project")
        path = _pname(b.get("name"))
        if core.is_protected(path, proj):
            return _err(core.ProtectedProject(f"{os.path.basename(path)} is protected and is never changed. Nothing was saved. "
                                              "Work on a copy under another name."), 403)
        async with _plock(path):  # waits for a chain step in flight, so the 409 check sees what it wrote
            if os.path.exists(path) and b.get("expect_mtime") and not b.get("overwrite"):
                if abs(os.path.getmtime(path) - float(b["expect_mtime"])) > 0.0005:  # two saves a few ms apart must not look the same
                    return _err("The file changed on disk since you loaded it (a node or another tab saved it). Reload, or Save again to overwrite.", 409)
            core._merge_defaults(proj, core.DEFAULT_PROJECT)
            old = None
            if os.path.exists(path):
                try:
                    with open(path, encoding="utf-8") as f:
                        old = json.load(f)
                except Exception:
                    old = None
            audio_notes = audio.guard_save(proj, old)  # v4: voice locks and takes only from the app
            audio_notes += _guard_v5(proj, old)  # v5: locked world profiles and locked image versions
            audio_notes += lcm.guard_save(proj, old)  # run state of the Long Clip chain and shot takes: from disk only
            for n in audio_notes:
                core.log_event(proj, "SAVE GUARD " + n)
            proj["_path"] = path
            if b.get("event"):
                core.log_event(proj, b["event"])
            path, backed = _save(proj, force_backup=bool(b.get("backup")))
            return _ok({"path": path, "backup": backed, "mtime": os.path.getmtime(path), "audio_notes": audio_notes})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/project/new")
async def cs_project_new(request):
    b = await _json(request)
    try:
        path = _pname(b.get("name"))
        if os.path.exists(path):
            return _err("a project with that name exists")
        p = copy.deepcopy(core.DEFAULT_PROJECT)
        p["title"] = b.get("title") or os.path.splitext(os.path.basename(path))[0]
        p["base_dir"] = "{input}/continuity_studio/" + core._slug(p["title"])
        p.setdefault("settings", {}).setdefault("ui", {})["guided"] = bool(b.get("guided", True))  # v7: Guided mode for new projects
        core.save_project(p, path, backup=False)
        return _ok({"path": path, "name": os.path.basename(path)})
    except Exception as e:
        return _err(e)


@routes.get("/cs/api/backups")
async def cs_backups(request):
    d = os.path.join(PROJECT_DIR, "backups")
    stem = os.path.splitext(os.path.basename(request.query.get("name", "")))[0]
    fs = sorted([f for f in os.listdir(d) if f.startswith(stem)], reverse=True) if os.path.isdir(d) else []
    return _ok({"backups": fs[:60]})


# ================================================================= plan / cards / camera
def _proj_from(b):
    if b.get("project"):
        p = b["project"]
        core._merge_defaults(p, core.DEFAULT_PROJECT)
        core.cs_schema.migrate(p)
        p["_path"] = _pname(b.get("name") or "unsaved.json")
        p["_dir"] = PROJECT_DIR
        return p
    return _load(b.get("name"))


@routes.post("/cs/api/plan_check")
async def cs_plan(request):
    b = await _json(request)
    try:
        return _ok(core.plan_check(_proj_from(b)))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/run_card")
async def cs_card(request):
    b = await _json(request)
    try:
        c = core.run_card(_proj_from(b), b["shot"], b.get("model") or None, b.get("quality") or None)
        return _ok({k: c[k] for k in ("card", "positive", "negative", "frames", "profile", "refs", "has_end", "model", "quality", "banned", "prefix")})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/camera_plan")
async def cs_camera(request):
    b = await _json(request)
    try:
        return _ok(core.camera_plan(_proj_from(b), b["location"], tuple(b["xy"]), float(b["heading"]), float(b.get("hfov", 54))))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/script_to_shots")
async def cs_script(request):
    b = await _json(request)
    try:
        p = _proj_from(b)
        shots = lcm.shots_from_script(p, b["script"], float(b["target_s"]), b.get("model"), b.get("location"), b.get("cast"))
        return _ok({"shots": shots, "total_s": round(sum(s["length_s"] for s in shots), 2)})
    except Exception as e:
        return _err(e)


# ================================================================= files
@routes.get("/cs/api/file")
async def cs_file(request):
    try:
        p = None
        if request.query.get("name"):
            try:
                p = _load(request.query["name"])
            except Exception:
                p = None
        ap = _safe(core.resolve_path(request.query.get("path", ""), p))
        if not os.path.isfile(ap):
            return _err("missing: " + ap, 404)
        if request.query.get("thumb") and os.path.splitext(ap)[1].lower() in IMG_EXT:
            from io import BytesIO
            im = Image.open(ap).convert("RGB")
            im.thumbnail((int(request.query.get("thumb")),) * 2)
            buf = BytesIO(); im.save(buf, "JPEG", quality=82)
            return web.Response(body=buf.getvalue(), content_type="image/jpeg", headers={"Cache-Control": "no-cache"})
        return web.FileResponse(ap, headers={"Cache-Control": "no-cache"})
    except PermissionError as e:
        return _err(e, 403)
    except Exception as e:
        return _err(e)


@routes.get("/cs/api/files")
async def cs_files(request):
    root = request.query.get("root", "input")
    kind = request.query.get("kind", "image")
    base = folder_paths.get_input_directory() if root == "input" else folder_paths.get_output_directory()
    exts = IMG_EXT if kind == "image" else AUD_EXT if kind == "audio" else VID_EXT
    out = []
    for dp, dn, fn in os.walk(base):
        if os.path.relpath(dp, base).count(os.sep) > 6:
            continue
        for f in fn:
            if os.path.splitext(f)[1].lower() in exts:
                ap = os.path.join(dp, f)
                out.append({"path": _to_token(ap), "name": f, "mtime": os.path.getmtime(ap)})
    out.sort(key=lambda x: -x["mtime"])
    return _ok({"files": out[:800]})


@routes.get("/cs/api/resolve")
async def cs_resolve(request):
    try:
        p = _load(request.query["name"]) if request.query.get("name") else None
        ap = core.resolve_path(request.query.get("path", ""), p)
        return _ok({"abs": ap, "exists": os.path.exists(ap), "token": _to_token(ap)})
    except Exception as e:
        return _err(e)


# ================================================================= frames / world images
def _img(path, project):
    return core.load_rgb(_safe(core.resolve_path(path, project)))


@routes.post("/cs/api/bg_restore")
async def cs_bg_restore(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        sf, ed = _img(b["set_frame"], p), _img(b["edited_frame"], p)
        out, m, frac = core.background_restore(sf, ed, int(b.get("threshold", 18)), int(b.get("grow", 12)), int(b.get("feather", 6)))
        d = _work_dir(p, "frames")
        stem = f"{b.get('shot', 'frame')}_{b.get('slot', 'start')}_restored_{_dt.datetime.now().strftime('%H%M%S')}"
        fp = os.path.join(d, stem + ".png"); Image.fromarray(out).save(fp)
        mp = os.path.join(d, stem + "_mask.png"); Image.fromarray((m * 255).astype(np.uint8)).save(mp)
        sfr = sf if sf.shape == out.shape else core._resize(sf, (out.shape[1], out.shape[0]))
        return _ok({"path": _to_token(fp), "mask": _to_token(mp), "kept_pct": round(frac * 100, 2), "bg": core.compare(sfr, out)})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/pano_cut")
async def cs_pano(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        pano = _img(b["panorama"], p)
        v = core.panorama_cut(pano, float(b.get("heading", 0)), float(b.get("pitch", 0)), float(b.get("hfov", 54)),
                              int(b.get("width", 768)), int(b.get("height", 1344)))
        fp = os.path.join(_work_dir(p, "set_frames"), f"{b.get('label', 'setframe')}_h{int(float(b.get('heading', 0)))}_p{int(float(b.get('pitch', 0)))}_f{int(float(b.get('hfov', 54)))}.png")
        Image.fromarray(v).save(fp)
        return _ok({"path": _to_token(fp)})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/compare")
async def cs_compare(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        return _ok(core.compare(_img(b["a"], p), _img(b["b"], p)))
    except Exception as e:
        return _err(e)


# ================================================================= check / takes
@routes.post("/cs/api/clip_check")
async def cs_check(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        rep, _s = await _bg(lambda: core.clip_check(p, b["shot"], b.get("clip") or None, b.get("take") or None, None, _out_dir(p, "checks")))
        if b.get("save", True):
            core.record_check(p, b["shot"], b.get("take") or rep["take"], rep)
            _save(p)
        rep["sheet_token"] = _to_token(rep["sheet"]) if rep.get("sheet") else None
        return _ok({"report": rep})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/take")
async def cs_take(request):
    """action: add | approve | reject | unapprove"""
    b = await _json(request)
    try:
        p = _load(b["name"])
        s = core.get_shot(p, b["shot"])
        act = b.get("action")
        takes = s.setdefault("takes", [])
        if act == "add":
            tid = b.get("take") or f"v{len(takes) + 1:02d}"
            if any(t["id"] == tid for t in takes):
                return _err("take id exists")
            takes.append({"id": tid, "path": b["path"], "quality": b.get("quality", ""), "status": "added", "made": _dt.date.today().isoformat()})
        else:
            t = next((t for t in takes if t["id"] == b.get("take")), None)
            if not t:
                return _err("no such take")
            if act == "approve":
                s["approved_take"] = t["id"]; t["status"] = "approved"
            elif act == "reject":
                t["status"] = "rejected"
                if s.get("approved_take") == t["id"]:
                    s["approved_take"] = None
            elif act == "unapprove":
                s["approved_take"] = None; t["status"] = "reviewed"
        core.log_event(p, f"take {act} {s['id']}/{b.get('take', '')}")
        _save(p)
        return _ok({"shot": s})
    except Exception as e:
        return _err(e)


def _zip_pkg(r):
    """Download-all: zip the package folder next to it (new file only)."""
    if r.get("package") and os.path.isdir(r["package"]):
        import shutil
        z = shutil.make_archive(r["package"], "zip", r["package"])
        r["package_token"] = _to_token(z)


# ================================================================= assemble
@routes.post("/cs/api/assemble")
async def cs_assemble(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        if b.get("items"):
            items = [{"path": i["path"], "trim_in_s": float(i.get("trim_in_s", 0) or 0), "trim_out_s": float(i.get("trim_out_s", 0) or 0),
                      "label": i.get("label") or os.path.splitext(os.path.basename(i["path"]))[0], "shot": i.get("shot")} for i in b["items"]]
            skipped = []
        else:
            items, skipped = core.approved_clip_list(p)
        if not items:
            return _err("No approved takes to assemble yet. Approve takes in the Check tab, or pass a clip list.")
        r = await _bg(lambda: core.assemble(p, items, b.get("output_name") or "assembly", _out_dir(p), bool(b.get("package", True)), b.get("crossfade_s")))
        r["video_token"] = _to_token(r["path"]); r["skipped"] = skipped
        _zip_pkg(r)
        core.log_event(p, f"assembled {len(items)} clips -> {r['path']}")
        _save(p)
        return _ok(r)
    except Exception as e:
        return _err(e)


# ================================================================= generation graphs
def _h3_api(project, model, prof, prompt, frames, seed, first, last, prefix):
    if model.get("backend") != "comfyui":
        raise ValueError(f"{model['id']} is a {model.get('backend')} model: copy the prompt into Flow by hand")
    cf = model.get("comfy") or core.DEFAULT_SETTINGS["models"][0]["comfy"]
    t = cf.get("vae_tile", [512, 64, 16, 8])
    g = {
        "1": {"class_type": "CSLoadImagePath", "inputs": {"path": core.resolve_path(first, project)}},
        "4": {"class_type": "UNETLoader", "inputs": {"unet_name": cf["unet"], "weight_dtype": "default"}},
        "5": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["4", 0], "lora_name": cf["lora"], "strength_model": float(prof.get("lora_strength", 0))}},
        "6": {"class_type": "CLIPLoader", "inputs": {"clip_name": cf["clip"], "type": cf.get("clip_type", "minimax"), "device": "default"}},
        "7": {"class_type": "VAELoader", "inputs": {"vae_name": cf["video_vae"]}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": cf["audio_vae"]}},
        "9": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"clip": ["6", 0], "vae": ["7", 0], "prompt": prompt, "width": int(prof.get("width", 544)),
                                                              "height": int(prof.get("height", 960)), "length": int(frames), "first_frame": ["1", 0]}},
        "10": {"class_type": "RandomNoise", "inputs": {"noise_seed": int(seed)}},
        "11": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": prof.get("sampler", "euler")}},
        "12": {"class_type": "BasicScheduler", "inputs": {"model": ["5", 0], "scheduler": prof.get("scheduler", "beta"), "steps": int(prof.get("steps", 20)), "denoise": 1.0}},
        "13": {"class_type": "BasicGuider", "inputs": {"model": ["5", 0], "conditioning": ["9", 0]}},
        "14": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["10", 0], "guider": ["13", 0], "sampler": ["11", 0], "sigmas": ["12", 0], "latent_image": ["9", 1]}},
        "15": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["14", 0], "vae": ["7", 0], "tile_size": t[0], "overlap": t[1], "temporal_size": t[2], "temporal_overlap": t[3]}},
        "16": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["14", 0], "vae": ["8", 0]}},
        "17": {"class_type": "CreateVideo", "inputs": {"images": ["15", 0], "audio": ["16", 0], "fps": float(model.get("fps", 24))}},
        "18": {"class_type": "SaveVideo", "inputs": {"video": ["17", 0], "filename_prefix": prefix, "format": "mp4", "format.codec": "h264"}},
    }
    if last:
        g["2"] = {"class_type": "CSLoadImagePath", "inputs": {"path": core.resolve_path(last, project)}}
        g["9"]["inputs"]["last_frame"] = ["2", 0]
    return g


async def _validate(graph):
    import execution
    r = await execution.validate_prompt(str(uuid.uuid4()), graph, None)
    return {"valid": bool(r[0]), "error": r[1], "node_errors": r[3] if len(r) > 3 else None}


async def _post_prompt(graph, client_id):
    ps = PromptServer.instance
    host = getattr(ps, "address", None) or "127.0.0.1"
    host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    port = getattr(ps, "port", 8188) or 8188
    async with aiohttp.ClientSession() as s:
        async with s.post(f"http://{host}:{port}/prompt", json={"prompt": graph, "client_id": client_id}) as r:
            j = await r.json()
            if r.status != 200:
                raise RuntimeError("ComfyUI refused the prompt: " + json.dumps(j)[:1500])
            return j["prompt_id"]


def _queue_busy():
    try:
        return not _queue_state()["idle"]
    except Exception:
        return True


async def _post_gpu(graph, client_id, owner, job, wait_s=600):
    """Queue a ComfyUI GPU graph through the shared GPU lane (gpu_lane.json in the projects folder).
    owner 'h3' waits for a running audio/image job to finish (H3 always wins); others refuse if the lane is held."""
    if owner == "h3":
        tok = await _bg(lambda: gpu_lane.acquire(PROJECT_DIR, "h3", job=job, timeout_s=wait_s, ttl_s=120))
    else:
        tok = gpu_lane.acquire(PROJECT_DIR, owner, job=job, timeout_s=0, ttl_s=120)
    try:
        return await _post_prompt(graph, client_id)
    finally:
        gpu_lane.release(PROJECT_DIR, tok)


def _safe_prefix(px):
    px = str(px).replace("\\", "/").strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*", px) or ".." in px:
        raise ValueError("bad filename prefix: " + px)
    return px


def _engines_dir():
    d = os.path.join(PROJECT_DIR, "engines")
    os.makedirs(d, exist_ok=True)
    return d


def _h3_voices(p, s):
    """Locked, app-made voice samples of the speakers in a shot (H3 voice handoff). Refuses anything else."""
    voices, speakers, seen = [], [], {}
    for d in s.get("dialogue", []) or []:
        card = audio.card_of(p, d.get("speaker"))
        if not card:
            raise ValueError(f"{s.get('id')}: speaker '{d.get('speaker')}' is not in Cast")
        v = card.get("voice") or {}
        if not v.get("locked") or not v.get("synthetic"):
            raise ValueError(f"{card.get('name') or card.get('id')}: lock a designed voice in Cast first")
        ap = _safe(core.resolve_path(v["sample"], p))
        if not audio.registered(p, v["sample"], ap, kind="voice"):
            raise ValueError(f"{card.get('name')}: the voice sample was not made by this app or has changed")
        if card["id"] not in seen:
            seen[card["id"]] = len(voices)
            voices.append(ap)
            speakers.append((card.get("name") or card["id"], d.get("line", "")))
        else:
            n, l = speakers[seen[card["id"]]]
            speakers[seen[card["id"]]] = (n, (l + " " + d.get("line", "")).strip())
    if not voices:
        raise ValueError(f"{s.get('id')} has no dialogue for the H3 voice handoff")
    return voices, speakers


def _shot_graph(p, shot_id, quality, prompt_text, frames=None, prefix=None):
    """frames / prefix are optional owner-approved overrides (frames must sit on the model's frame grid)."""
    c = core.run_card(p, shot_id, quality=quality)
    s = c["shot"]
    if not s.get("start_frame"):
        raise ValueError("shot has no start frame")
    if frames:
        frames = int(frames)
        grid = c["model"].get("frame_grid")
        if grid and (frames - grid[1]) % grid[0] != 0:
            raise ValueError(f"frames {frames} is not on the model grid {grid[0]}k+{grid[1]}")
        c["frames"] = frames
    pfx = _safe_prefix(prefix) if prefix else c["prefix"] + f"_take{len(s.get('takes', [])) + 1:02d}"
    if s.get("audio_mode") == "h3_voice":
        voices, speakers = _h3_voices(p, s)
        prompt = agraphs.h3_voice_prompt(prompt_text or c["positive"], speakers)
        m = c["model"]
        g = agraphs.h3_voice_graph(c["profile"], prompt, c["frames"], s.get("seed", 1), core.resolve_path(s["start_frame"], p), voices, pfx,
                                   fps=m.get("fps", 24), vae_tile=(m.get("comfy") or {}).get("vae_tile") or (512, 64, 16, 8))
        c["positive"] = prompt
        c["prefix_used"] = pfx
        c["voice_handoff"] = [n for n, _ in speakers]
        return g, c
    if smem.is_storymem(c["model"]):
        raise ValueError("StoryMem runs on the separate test ComfyUI in two stages: queue it from the app (no single graph to show)")
    if engines.engine_of(c["model"]) == "template":
        g = engines.template_graph(_engines_dir(), c["model"], c["profile"], prompt_text or c["positive"], c["frames"], s.get("seed", 1),
                                   core.resolve_path(s["start_frame"], p),
                                   core.resolve_path(s["end_frame"], p) if (c["has_end"] and s.get("end_frame")) else None, pfx)
    else:
        g = _h3_api(p, c["model"], c["profile"], prompt_text or c["positive"], c["frames"], s.get("seed", 1), s["start_frame"],
                    s.get("end_frame") if c["has_end"] else None, pfx)
    c["prefix_used"] = pfx
    return g, c


@routes.post("/cs/api/animate_graph")
async def cs_animate_graph(request):
    """Build (and optionally validate) the API graph for a shot. Never queues."""
    b = await _json(request)
    try:
        p = _load(b["name"])
        g, c = _shot_graph(p, b["shot"], b.get("quality") or "draft", b.get("prompt") or "", b.get("frames"), b.get("prefix"))
        out = {"graph": g, "card": c["card"], "frames": c["frames"]}
        if b.get("validate"):
            out["validation"] = await _validate(g)
        return _ok(out)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/animate_workflow")
async def cs_animate_workflow(request):
    """UI workflow for app.loadGraphData() with shot/quality/prompt set. Never queues."""
    b = await _json(request)
    try:
        with open(os.path.join(HERE, "example_workflows", "continuity_studio__animate_h3_shot.json"), encoding="utf-8") as f:
            wf = json.load(f)
        p = _load(b["name"])
        q = b.get("quality") or "draft"
        prof = p["settings"]["quality_profiles"].get(q, {})
        for n in wf["nodes"]:
            t = n["type"]
            if t == "CSProjectLoad":
                n["widgets_values"][0] = os.path.basename(_pname(b["name"]))
            elif t == "CSShotSelect":
                n["widgets_values"][:3] = [b["shot"], q, True]
            elif t == "CSPromptBuilder":
                n["widgets_values"][:3] = [b["shot"], q, b.get("prompt") or ""]
            elif t == "KSamplerSelect":
                n["widgets_values"][0] = prof.get("sampler", "euler")
            elif t == "BasicScheduler":
                n["widgets_values"][0] = prof.get("scheduler", "beta")
        return _ok({"workflow": wf})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/queue_shot")
async def cs_queue_shot(request):
    """Queues ONE shot run. Requires confirm == 'QUEUE' (the app's confirm dialog). No retries."""
    b = await _json(request)
    if b.get("confirm") != "QUEUE":
        return _err("refused: queueing needs the explicit confirm from the app dialog", 403)
    if _IMPROVING["on"]:
        return _err("refused: the planner's local AI is running; queue again when it has finished", 409)
    try:
        p = _load(b["name"])
        waiting = core.placeholders_of(p, core.get_shot(p, b["shot"]))
        if waiting:
            return _err(f"refused: {b['shot']} waits for {', '.join(waiting)}. Add them in Cast or World first.", 409)
        pc = core.plan_check(p)
        if not pc["pass"]:
            return _err("Plan Check is BLOCKED: " + "; ".join(pc["problems"]))
        q = b.get("quality") or "draft"
        c0 = core.run_card(p, b["shot"], quality=q)
        if smem.is_storymem(c0["model"]):
            return await _queue_storymem(p, b, c0, q)
        g, c = _shot_graph(p, b["shot"], q, b.get("prompt") or "", b.get("frames"), b.get("prefix"))
        v = await _validate(g)
        if not v["valid"]:
            return _err("graph did not validate: " + json.dumps(v)[:1500])
        pid = await _post_gpu(g, b.get("client_id") or "continuity-studio", "h3", f"shot {b['shot']}")
        s = core.get_shot(p, b["shot"])
        tid = b.get("take") or f"v{len(s.get('takes', [])) + 1:02d}"
        if any(t.get("id") == tid for t in s.get("takes", [])):
            tid = f"v{len(s.get('takes', [])) + 1:02d}"
        s.setdefault("takes", []).append({"id": tid, "status": "queued", "prompt_id": pid, "quality": q, "model": c["model"]["id"],
                                          "prompt_sent": b.get("prompt") or c["positive"], "filename_prefix": c.get("prefix_used"),
                                          "settings": dict(c["profile"], frames=c["frames"], seed=s.get("seed", 1), start_frame_path=s.get("start_frame"),
                                                           vae_decode="VAEDecodeTiled " + "/".join(str(x) for x in ((c["model"].get("comfy") or {}).get("vae_tile") or [512, 64, 16, 8]))),
                                          "made": _dt.datetime.now().isoformat(timespec="seconds")})
        core.log_event(p, f"QUEUED {s['id']} {tid} ({q}) prompt {pid} - owner confirmed in app")
        _save(p, force_backup=True)
        return _ok({"prompt_id": pid, "take": tid})
    except Exception as e:
        return _err(e)


async def _queue_storymem(p, b, c, q):
    """StoryMem TEST engine: one confirmed run (two stages) on the separate test ComfyUI. Take is marked nc_test."""
    m, s = c["model"], c["shot"]
    if not await smem_run.remote_up(m["remote_url"]):
        return _err(f"The StoryMem test ComfyUI is not running at {m['remote_url']}. Start it with "
                    "tools/storymem/start_storymem_comfyui.bat, then queue again.", 409)
    if not s.get("start_frame"):
        return _err("shot has no start frame")
    sources = smem.memory_sources(core.ordered_shots(p), s["id"])
    if not sources:
        return _err(f"StoryMem needs at least one earlier shot with a made take to remember. {s['id']} is the first; use H3 for it.", 409)
    run_id = smem_run.new_run_id()
    start, memory, labels = await _bg(lambda: smem_run.prepare_inputs(m, sources, core.resolve_path(s["start_frame"], p),
                                                                     lambda x: core.resolve_path(x, p), run_id))
    prompt = b.get("prompt") or c["positive"]
    frames = smem.frames_for(float(s.get("length_s", 5)), m.get("fps", 16), tuple(m.get("frame_grid") or (4, 1)), int(m.get("max_frames", 97)))
    tid = f"v{len(s.get('takes', [])) + 1:02d}"
    prefix = f"cs_storymem/{core._slug(p.get('title'))}_{s['id']}_{tid}_NC"
    tok = gpu_lane.acquire(PROJECT_DIR, "storymem", job=f"StoryMem test {s['id']}", timeout_s=0, ttl_s=2700, h3_busy=_queue_busy)
    try:
        g1 = smem.graph("high", m.get("comfy") or {}, prompt, smem_run.NEG, start, memory, frames, s.get("seed", 1), prefix)
        pid1 = await smem_run.post(m["remote_url"], g1, b.get("client_id") or "continuity-studio")
    except Exception:
        gpu_lane.release(PROJECT_DIR, tok)
        raise
    s.setdefault("takes", []).append({"id": tid, "status": "queued", "prompt_id": pid1, "quality": q, "model": m["id"], "nc_test": True,
                                      "licence": m.get("licence", "CC BY-NC 4.0"), "remote": m["remote_url"], "memory": labels,
                                      "prompt_sent": prompt, "filename_prefix": prefix,
                                      "settings": {"frames": frames, "seed": s.get("seed", 1), "start_frame_path": s.get("start_frame"),
                                                   "engine": "storymem", **(m.get("comfy") or {})},
                                      "made": _dt.datetime.now().isoformat(timespec="seconds")})
    core.log_event(p, f"QUEUED {s['id']} {tid} (StoryMem TEST, non-commercial) stage 1 prompt {pid1} on {m['remote_url']} - owner confirmed in app")
    _save(p, force_backup=True)
    name, sid = b["name"], s["id"]

    async def done(status, video, pid2):
        try:
            path = None
            if video:
                dst_dir = _out_dir(p, "storymem_NC_test")
                dst = os.path.join(dst_dir, os.path.basename(video))
                shutil.copy(video, dst)
                path = "{output}/" + os.path.relpath(dst, folder_paths.get_output_directory()).replace("\\", "/")
            async with _plock(name):
                pp = _load(name)
                for t in core.get_shot(pp, sid).get("takes", []):
                    if t.get("id") == tid:
                        t["status"], t["path"] = status, path
                        if pid2:
                            t["prompt_id_stage2"] = pid2
                core.log_event(pp, f"StoryMem TEST {sid} {tid}: {status}")
                _save(pp)
        finally:
            gpu_lane.release(PROJECT_DIR, tok)

    asyncio.ensure_future(smem_run.run_two_stages(m, {"prompt": prompt, "start": start, "memory": memory, "frames": frames,
                                                      "seed": s.get("seed", 1), "prefix": prefix, "run_id": run_id, "pid1": pid1}, done))
    return _ok({"prompt_id": pid1, "take": tid, "engine": "storymem", "memory": labels,
                "note": "StoryMem test run: about 9 minutes in two stages; the take is test-only (non-commercial)."})


def _history_video(prompt_id):
    h = PromptServer.instance.prompt_queue.get_history(prompt_id=prompt_id)
    if prompt_id not in h:
        return None, None
    e = h[prompt_id]
    st = (e.get("status") or {}).get("status_str")
    for o in (e.get("outputs") or {}).values():
        for it in (o.get("images") or []) + (o.get("videos") or []) + (o.get("gifs") or []):
            fn = it.get("filename", "")
            if os.path.splitext(fn)[1].lower() in VID_EXT:
                return st, "{output}/" + "/".join(x for x in (it.get("subfolder"), fn) if x)
    return st, None


@routes.post("/cs/api/refresh_takes")
async def cs_refresh(request):
    """Fill output paths of queued shot takes from ComfyUI history (zero cost)."""
    b = await _json(request)
    try:
        p = _load(b["name"])
        changed = []
        for s in p["shots"]:
            for t in s.get("takes", []):
                if t.get("status") == "queued" and t.get("prompt_id"):
                    st, path = _history_video(t["prompt_id"])
                    if st:
                        t["path"] = path
                        t["status"] = "made" if st == "success" and path else f"failed ({st}) - no retry"
                        changed.append(f"{s['id']}/{t['id']}: {t['status']}")
        if changed:
            _save(p)
        return _ok({"changed": changed})
    except Exception as e:
        return _err(e)


# ================================================================= LONG CLIP
def _lc_state(p):
    lc = p.get("long_clip") or {}
    return {k: v for k, v in lc.items()}


@routes.post("/cs/api/long/plan")
async def cs_long_plan(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        block = lcm.queue_block(p.get("long_clip"))
        if block:  # re-planning would drop the run that is rendering
            return _err("The chain cannot be re-planned now. " + block, 409)
        if p.get("long_clip", {}).get("segments") and any(s.get("take") for s in p["long_clip"]["segments"]) and not b.get("replace"):
            return _err("this project already has a chain with generated clips; send replace=true to re-plan (old chain kept in a backup)")
        lc = lcm.plan_chain(p, float(b["target_s"]), b.get("model"), b.get("quality") or "draft", b.get("shots") or None)
        lc["mode"] = b.get("mode") or lc.get("mode", "step")
        _save(p, force_backup=True)
        return _ok({"long_clip": lc, "estimate": lcm.batch_estimate(p)})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/long/keyframe")
async def cs_long_keyframe(request):
    """set image / add edit note / rebuild card for a keyframe (zero cost)."""
    b = await _json(request)
    try:
        p = _load(b["name"])
        lc = p["long_clip"]
        k = next(x for x in lc["keyframes"] if x["id"] == b["id"])
        if b.get("image") is not None:
            k["image"] = b["image"]; k["status"] = "set by owner"
        if b.get("note"):
            k.setdefault("notes", []).append(b["note"]); k["status"] = "edit requested (notes)"
        k["card"] = lcm.keyframe_card(p, k["id"])
        _save(p)
        return _ok({"keyframe": k})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/long/card")
async def cs_long_card(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        c = lcm.segment_card(p, int(b["index"]), b.get("quality") or None)
        out = {k: c[k] for k in ("card", "prompt", "first", "last", "ready", "frames", "quality", "est_min")}
        if b.get("validate") and c["ready"]:
            sg = p["long_clip"]["segments"][int(b["index"])]
            g = _h3_api(p, c["model"], c["profile"], c["prompt"], c["frames"], c["seed"], c["first"], c["last"], "x")
            out["graph"] = g
            out["validation"] = await _validate(g)
        return _ok(out)
    except Exception as e:
        return _err(e)


async def _queue_segment(p, idx, client_id, prompt=None):
    lc = p["long_clip"]
    sg = lc["segments"][idx]
    block = lcm.queue_block(lc, idx)
    if block:
        raise ValueError(block)
    prev_st = str(lc["segments"][idx - 1].get("status", "")) if idx > 0 else "approved"
    ok_prev = prev_st == "approved" or prev_st.startswith("checked: pass")  # a warned clip waits for the owner's Approve
    if not ok_prev:
        raise ValueError(f"{lc['segments'][idx - 1]['id']} is not approved / passed yet - the chain waits")
    if prompt:
        sg["prompt_override"] = prompt
    c = lcm.segment_card(p, idx)
    if not c["ready"]:
        raise ValueError("segment not ready: needs first frame and end keyframe")
    prefix = f"continuity_studio/{core._slug(p.get('title'))}/longclip/{sg['id']}_{c['quality']}"
    g = _h3_api(p, c["model"], c["profile"], c["prompt"], c["frames"], c["seed"], c["first"], c["last"], prefix)
    v = await _validate(g)
    if not v["valid"]:
        raise ValueError("graph did not validate: " + json.dumps(v)[:1200])
    pid = await _post_gpu(g, client_id, "h3", f"long clip {sg['id']}")
    sg.update({"status": "queued", "prompt_id": pid, "first_frame_used": c["first"], "last_frame_target": c["last"],
               "prompt_sent": c["prompt"], "queued_at": _dt.datetime.now().isoformat(timespec="seconds"), "quality": c["quality"]})
    core.log_event(p, f"LONG CLIP queued {sg['id']} prompt {pid}")
    return pid


async def _advance(p, client_id="continuity-studio"):
    """Zero-cost bookkeeping for the chain: pick up finished clips, extract last frame, run Check.
    It NEVER queues anything: every clip needs its own confirm from the owner (hard rule: one yes = one run).
    Callers hold _plock for this project and pass a project loaded inside it."""
    lc = p.get("long_clip") or {}
    msgs = []
    for i, sg in enumerate(lc.get("segments", [])):
        if sg.get("status") == "queued" and sg.get("prompt_id"):
            st, path = _history_video(sg["prompt_id"])
            if not st:
                continue
            if st != "success" or not path:
                sg["status"] = f"failed ({st}) - chain stopped, no retry"
                msgs.append(f"{sg['id']} failed; chain stopped")
                continue
            await _bg(lambda: lcm.register_clip(p, i, path, _work_dir(p, "longclip")))
            sg["last_frame"] = _to_token(sg.pop("last_frame_abs"))
            rep = await _bg(lambda: lcm.check_segment(p, i, _out_dir(p, "checks")))
            msgs.append(f"{sg['id']} made; last frame extracted; check {rep['verdict']}")
            stop_on = lc.get("stop_on", "fail")
            bad = rep["verdict"] == "fail" or (stop_on == "warn" and rep["verdict"] == "warn")
            if bad:
                sg["status"] = f"checked: {rep['verdict']} - chain stopped, waiting for owner"
            elif i + 1 < len(lc["segments"]):
                msgs.append(f"{lc['segments'][i + 1]['id']} is next: it needs its own confirm")
    if (lc.get("batch") or {}).get("active"):  # a batch flag left by an older version: one yes is one run now
        lc["batch"]["active"] = False
        msgs.append("old batch flag cleared; each clip needs its own confirm")
    if msgs:
        _save(p)
    return msgs


async def _watch(name):
    try:
        while True:
            await asyncio.sleep(5)
            async with _plock(name):
                p = _load(name)
                lc = p.get("long_clip") or {}
                busy = any(s.get("status") == "queued" for s in lc.get("segments", []))
                await _advance(p)
            if not busy and not lc.get("batch", {}).get("active"):
                break
    finally:
        _watchers.pop(name, None)


def _ensure_watch(name):
    if name not in _watchers:
        _watchers[name] = asyncio.get_running_loop().create_task(_watch(name))


@routes.post("/cs/api/long/queue")
async def cs_long_queue(request):
    """Queue ONE segment. Needs confirm == 'QUEUE' every time; there is no batch (one yes = one run)."""
    b = await _json(request)
    if b.get("confirm") != "QUEUE":
        return _err("refused: queueing needs the explicit confirm from the app dialog", 403)
    if b.get("batch"):
        return _err("refused: every clip needs its own confirm (one yes = one run). Queue the next clip from its row "
                    "when the clip before it has passed its Check or you approved it.", 403)
    if _IMPROVING["on"]:
        return _err("refused: the planner's local AI is running; queue again when it has finished", 409)
    try:
        async with _plock(b["name"]):
            p = _load(b["name"])
            lc = p["long_clip"]
            idx = int(b.get("index", next((i for i, s in enumerate(lc["segments"]) if s.get("status") != "approved"), 0)))
            block = lcm.queue_block(lc, idx)
            if block:
                return _err(block, 409)
            lc["batch"] = {"active": False}
            pid = await _queue_segment(p, idx, b.get("client_id") or "continuity-studio", b.get("prompt") or None)
            _save(p, force_backup=True)
            _ensure_watch(os.path.basename(_pname(b["name"])))
            return _ok({"prompt_id": pid, "segment": lc["segments"][idx]["id"]})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/long/stop")
async def cs_long_stop(request):
    b = await _json(request)
    try:
        async with _plock(b["name"]):
            p = _load(b["name"])
            p["long_clip"].setdefault("batch", {})["active"] = False
            core.log_event(p, "long clip batch stopped by owner (running clip, if any, is left to finish)")
            _save(p)
        return _ok()
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/long/refresh")
async def cs_long_refresh(request):
    b = await _json(request)
    try:
        async with _plock(b["name"]):
            p = _load(b["name"])
            msgs = await _advance(p, b.get("client_id") or "continuity-studio")
        return _ok({"messages": msgs, "long_clip": p.get("long_clip")})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/long/segment")
async def cs_long_segment(request):
    """Owner actions on a segment: approve | reject | set_clip (register an existing clip, zero cost) | check | edit prompt."""
    b = await _json(request)
    try:
        async with _plock(b["name"]):
            p = _load(b["name"])
            lc = p["long_clip"]
            i = int(b["index"])
            sg = lc["segments"][i]
            act = b.get("action")
            out = {}
            if act == "set_clip":
                si = lcm.segment_inputs(p, i)
                sg["first_frame_used"] = si["first"]
                await _bg(lambda: lcm.register_clip(p, i, b["path"], _work_dir(p, "longclip")))
                sg["last_frame"] = _to_token(sg.pop("last_frame_abs"))
                out["last_frame"] = sg["last_frame"]
            elif act == "check":
                rep = await _bg(lambda: lcm.check_segment(p, i, _out_dir(p, "checks")))
                out["report"] = rep
                rep["sheet_token"] = _to_token(rep["sheet"]) if rep.get("sheet") else None
            elif act == "approve":
                sg["status"] = "approved"
            elif act == "reject":
                sg["status"] = "rejected - fix (edit keyframe / prompt) then re-run on click"
                lc.setdefault("batch", {})["active"] = False
            elif act == "prompt":
                sg["prompt_override"] = b.get("prompt", "")
            elif act == "reset":
                for k in ("take", "last_frame", "check", "prompt_id", "first_frame_used"):
                    sg[k] = None
                sg["status"] = "planned"
            core.log_event(p, f"long clip {act} {sg['id']}")
            _save(p)
            out["segment"] = sg
            return _ok(out)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/long/assemble")
async def cs_long_assemble(request):
    b = await _json(request)
    try:
        p = _load(b["name"])
        items = await _bg(lambda: lcm.chain_items(p, bool(b.get("colour_match", p["long_clip"].get("colour_match", True)))))
        if not items:
            return _err("no generated segments yet")
        r = await _bg(lambda: core.assemble(p, items, b.get("output_name") or "long_clip", _out_dir(p, "longclip"), bool(b.get("package", True)), 0.0))
        r["video_token"] = _to_token(r["path"]); r["items"] = items
        _zip_pkg(r)
        p["long_clip"]["last_export"] = {"path": r["video_token"], "at": _dt.datetime.now().isoformat(timespec="seconds"), "segments": len(items)}
        _save(p)
        return _ok(r)
    except Exception as e:
        return _err(e)


# legacy read-only routes (sidebar summary)
@routes.get("/continuity_studio/projects")
async def _cs_projects_legacy(request):
    return web.json_response({"dir": PROJECT_DIR, "projects": _list_projects()})


@routes.get("/continuity_studio/project")
async def _cs_project_legacy(request):
    try:
        return web.json_response(core.shot_table(_load(request.query.get("name"))))
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)


# ================================================================= v2: plan scene, lint, queue state
def _queue_state():
    running = pending = 0
    try:
        cur = PromptServer.instance.prompt_queue.get_current_queue()
        running, pending = len(cur[0]), len(cur[1])
    except Exception:
        try:
            pending = PromptServer.instance.prompt_queue.get_tasks_remaining()
        except Exception:
            pending = 0
    batch = []
    for n in _list_projects():
        try:
            with open(os.path.join(PROJECT_DIR, n), encoding="utf-8") as f:
                pj = json.load(f)
            if ((pj.get("long_clip") or {}).get("batch") or {}).get("active"):
                batch.append(n)
        except Exception:
            pass
    return {"idle": running == 0 and pending == 0 and not batch, "running": running, "pending": pending,
            "batch_active": batch, "improving": _IMPROVING["on"]}


@routes.get("/cs/api/vocab")
async def cs_vocab(request):
    v = grammar.vocab()
    v["templates"] = v["templates"] + coverage.patterns()
    return _ok(v)


@routes.post("/cs/api/prompt_formula")
async def cs_prompt_formula(request):
    """Read-only: the shot's prompt assembled for image, image-edit and video models. Never queues."""
    b = await _json(request)
    try:
        p = _proj_from(b)
        s = core.get_shot(p, b["shot"])
        lk = prompting.look(p, s)
        return _ok({"prompts": prompting.formula_prompts(p, s), "look": lk, "summary": prompting.summary(s),
                    "orders": prompting.vocab()["orders"]})
    except Exception as e:
        return _err(e)


@routes.get("/cs/api/queue_state")
async def cs_queue_state(request):
    return _ok(_queue_state())


@routes.post("/cs/api/plan_scene")
async def cs_plan_scene(request):
    """Preview only: never writes the project and never queues anything."""
    b = await _json(request)
    try:
        p = _proj_from(b) if (b.get("project") or b.get("name")) else copy.deepcopy(core.DEFAULT_PROJECT)
        ctx, arc = None, b.get("arc")
        sc = outline.get_scene(p, b["scene_id"]) if b.get("scene_id") is not None and b.get("use_outline", True) else None
        if sc and ((sc.get("needs") or {}).get("cast") or (sc.get("needs") or {}).get("location")):
            ctx = outline.scene_context(p, b["scene_id"])
            arc = arc or sc.get("plan_with") or None
        r = planner.plan_scene(b.get("idea", ""), float(b.get("target_s") or 0), project=p, hero=b.get("hero"),
                               object=b.get("object"), place=b.get("place"), arc=arc, count=b.get("count"),
                               location=b.get("location"), standpoint=b.get("standpoint"), cast=b.get("cast"),
                               scene_id=b.get("scene_id"), model=b.get("model"), scene_ctx=ctx, look=b.get("look"))
        for s in r["shots"]:
            s["look_summary"] = prompting.summary(s)
        r.pop("slots", None)
        r["world_aware"] = bool(ctx)
        if ctx:
            r["scene_cast"] = ctx["cast"]
            r["location_ref"] = ctx["location_ref"]
            r["axis"] = ctx["axis"]
        q = {"shots": r["shots"], "scenes": [r["scene"]], "world": p.get("world", []), "cast": p.get("cast", []),
             "settings": p.get("settings", {}), "default_model": p.get("default_model")}
        r["lints"] = linter.lint(q)
        return _ok(r)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/plan_scene/apply")
async def cs_plan_apply(request):
    """Adds the planned shots (append) or replaces one scene (old shots move to archived_shots). Saves with a backup."""
    b = await _json(request)
    try:
        path = _pname(b["name"])
        if b.get("expect_mtime") and not b.get("overwrite") and abs(os.path.getmtime(path) - float(b["expect_mtime"])) > 0.0005:  # two saves a few ms apart must not look the same
            return _err("The file changed on disk since you loaded it. Reload, or apply again to overwrite.", 409)
        p = core.load_project(path)
        shots = b.get("shots") or []
        for s in shots:
            s.pop("look_summary", None)  # display only, not stored
        scene = b.get("scene") or {}
        if not shots:
            return _err("no shots to add")
        mode = b.get("mode") or "append"
        archived = []
        sid = scene.get("id", shots[0].get("scene"))
        if mode == "replace_scene":
            keep = []
            for s in p["shots"]:
                (archived if str(s.get("scene")) == str(sid) else keep).append(s)
            p["shots"] = keep
            for s in archived:
                s["archived_on"] = _dt.datetime.now().isoformat(timespec="seconds")
            p.setdefault("archived_shots", []).extend(archived)
        used = {s.get("id") for s in p["shots"]} | {s.get("id") for s in p.get("archived_shots", [])}
        nxt = max([int(s.get("order", 0) or 0) for s in p["shots"]] or [0])
        for s in shots:
            if s.get("id") in used:
                n = 1
                while f"SH{n:02d}" in used:
                    n += 1
                s["id"] = f"SH{n:02d}"
            used.add(s["id"])
            nxt += 1
            s["order"] = nxt
            s["scene"] = sid
        p["shots"].extend(shots)
        scenes = [sc for sc in p.get("scenes", []) if str(sc.get("id")) != str(sid)]
        if scene:
            scenes.append(dict(scene, id=sid))
        p["scenes"] = scenes
        core.log_event(p, f"Plan scene: {len(shots)} shots added to scene {sid} ({mode}); {len(archived)} archived")
        path, backed = _save(p, force_backup=True)
        return _ok({"mtime": os.path.getmtime(path), "added": [s["id"] for s in shots], "archived": [s.get("id") for s in archived]})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/plan_scene/improve")
async def cs_plan_improve(request):
    """Optional local-AI wording pass. Only on click, only when the queue is idle. Never writes the project."""
    b = await _json(request)
    st = _queue_state()
    if not st["idle"]:
        return web.json_response({"ok": False, "reason": "busy", "error": "ComfyUI is busy. Improve again when the queue is empty."}, status=409)
    if _IMPROVING["on"]:
        return web.json_response({"ok": False, "reason": "busy", "error": "The local AI is already working on a plan."}, status=409)
    shots = b.get("shots") or []
    if not shots:
        return _err("no shots")
    model = b.get("model")
    banned = list(core.DEFAULT_SETTINGS["banned_words"])
    if b.get("name"):
        try:
            pj = _load(b["name"])
            model = model or ((pj.get("settings") or {}).get("planner") or {}).get("ollama_model")
            banned = pj["settings"].get("banned_words", banned)
        except Exception:
            pass
    _IMPROVING["on"] = True
    try:
        out, changed = await _bg(lambda: ollama.improve(shots, b.get("idea", ""), model, banned))
        return _ok({"shots": out, "changed": changed})
    except ollama.ImproveError as e:
        return web.json_response({"ok": False, "reason": e.reason, "error": str(e)}, status=200)
    except Exception as e:
        return web.json_response({"ok": False, "reason": "invalid", "error": str(e)}, status=200)
    finally:
        _IMPROVING["on"] = False


# ================================================================= v7 AI director (proposes only; never saves or queues)
def _comfy_busy():
    try:
        cur = PromptServer.instance.prompt_queue.get_current_queue()
        return bool(len(cur[0]) or len(cur[1]))
    except Exception:
        return False


def _director_ai(p):
    st = ((p or {}).get("settings") or {}).get("planner") or {}
    if (st.get("director_provider") or "ollama") != "ollama":
        raise director.DirectorError("not_built", "Only the local AI is available to the director.")  # phase 5 hook
    return director.LocalAI(lane_dir=PROJECT_DIR, h3_busy=_comfy_busy, model=st.get("ollama_model") or director.DEFAULT_MODEL,
                            timeout=float(st.get("director_timeout_s") or director.TIMEOUT_S))


def _director_ctx(p, b):
    if b.get("scene_id") is None or not b.get("use_outline", True):
        return None, b.get("arc")
    sc = outline.get_scene(p, b["scene_id"])
    if sc and ((sc.get("needs") or {}).get("cast") or (sc.get("needs") or {}).get("location")):
        return outline.scene_context(p, b["scene_id"]), b.get("arc") or sc.get("plan_with") or None
    return None, b.get("arc")


@routes.get("/cs/api/director/status")
async def cs_director_status(request):
    on = await _bg(lambda: director.reachable())
    return _ok({"local_ai": on, "model": director.DEFAULT_MODEL, "installed": (await _bg(lambda: director.installed())) if on else False,
                "lane": gpu_lane.state(PROJECT_DIR), "comfy_busy": _comfy_busy(), "providers": [k for k, v in director.PROVIDERS.items() if v]})


@routes.post("/cs/api/director/plan")
async def cs_director_plan(request):
    """Director plan preview for one scene (one sentence or a pasted script). Never writes the project."""
    b = await _json(request)
    try:
        p = _proj_from(b) if (b.get("project") or b.get("name")) else copy.deepcopy(core.DEFAULT_PROJECT)
        ctx, arc = _director_ctx(p, b)
        ai = _director_ai(p) if b.get("use_ai", True) else None
        kw = dict(target_s=float(b.get("target_s") or 0), ai=ai, scene_ctx=ctx, look=b.get("look"), look_pinned=b.get("look_pinned") or [],
                  count=b.get("count"), arc=arc, hero=b.get("hero"), object=b.get("object"), place=b.get("place"),
                  scene_id=b.get("scene_id"), model_id=b.get("model"), use_ai=bool(b.get("use_ai", True)))
        if (b.get("script") or "").strip():
            kw.pop("object")
            r = await _bg(lambda: director.plan_from_script(p, b["script"], int(b.get("script_scene") or 0), **kw))
        else:
            r = await _bg(lambda: director.plan(p, idea=b.get("idea", ""), **kw))
        r["world_aware"] = bool(ctx)
        if ctx:
            r["scene_cast"], r["location_ref"], r["axis"] = ctx["cast"], ctx["location_ref"], ctx["axis"]
        q = {"shots": r["shots"], "scenes": [r["scene"]], "world": p.get("world", []), "cast": p.get("cast", []),
             "settings": p.get("settings", {}), "default_model": p.get("default_model")}
        r["lints"] = linter.lint(q)
        return _ok(r)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/director/other")
async def cs_director_other(request):
    b = await _json(request)
    try:
        p = _proj_from(b) if (b.get("project") or b.get("name")) else copy.deepcopy(core.DEFAULT_PROJECT)
        ctx, _ = _director_ctx(p, b)
        ai = _director_ai(p) if b.get("use_ai", True) else None
        r = await _bg(lambda: director.other_idea(p, b["shot"], ai=ai, use_ai=bool(b.get("use_ai", True)), idea=b.get("idea", ""), ctx=ctx))
        return _ok(r)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/director/fill")
async def cs_director_fill(request):
    """Suggestions for the 'Not set' fields of one shot. The app applies only what you keep."""
    b = await _json(request)
    try:
        p = _proj_from(b)
        ai = _director_ai(p) if b.get("use_ai") else None
        return _ok(await _bg(lambda: director.fill_blanks(p, b["shot"], ai=ai, use_ai=bool(b.get("use_ai")))))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/director/fix")
async def cs_director_fix(request):
    """Preview of the self-check fix for one shot (the Fix button). The app applies it as one Undo step."""
    b = await _json(request)
    try:
        return _ok(director.fix_shot(_proj_from(b), b["shot"], b.get("rule")))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/director/ask")
async def cs_director_ask(request):
    """'Ask the director': an answer plus previewed changes. The app applies only what you keep."""
    b = await _json(request)
    try:
        p = _proj_from(b)
        ai = _director_ai(p) if b.get("use_ai") else None
        return _ok(await _bg(lambda: director.ask(p, b.get("message", ""), b.get("shot") or None, ai=ai, use_ai=bool(b.get("use_ai")))))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/director/take_note")
async def cs_director_take_note(request):
    """A plain reading of a checked take and one suggested edit note. Reads only; nothing is retried."""
    b = await _json(request)
    try:
        return _ok(director.take_note(_proj_from(b), b["shot"], b.get("take") or None))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/lint")
async def cs_lint_route(request):
    b = await _json(request)
    try:
        p = _proj_from(b)
        items = linter.lint(p)
        try:  # v7: the director's code checks also run on shots made by hand (advice only)
            items += director.project_issues(p)
        except Exception as e:
            print(f"[ContinuityStudio] director checks skipped: {e}")
        return _ok({"items": items})
    except Exception as e:
        return _err(e)


# ================================================================= v3: outline, placeholders, coverage
@routes.post("/cs/api/outline/suggest")
async def cs_outline_suggest(request):
    """Rule-based beats and scenes from a logline. Preview only (the app applies it, so Undo works)."""
    b = await _json(request)
    try:
        start = b.get("start_id")
        if start is None and (b.get("project") or b.get("name")):
            p = _proj_from(b)
            start = max([int(sc.get("id")) for sc in p.get("scenes", []) if str(sc.get("id")).isdigit()] or [0]) + 1
        return _ok(outline.suggest_outline(b.get("logline", ""), float(b.get("target_s") or 60), int(b.get("scenes") or 3), start or 1))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/outline/status")
async def cs_outline_status(request):
    b = await _json(request)
    try:
        p = _proj_from(b)
        scenes = []
        for sc in p.get("scenes", []):
            ax = outline.effective_axis(p, sc)
            scenes.append({"id": sc.get("id"), "axis": ax, "location": outline.resolve_location(p, (sc.get("needs") or {}).get("location"))})
        return _ok({"unresolved": outline.unresolved(p), "scenes": scenes})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/outline/bind")
async def cs_outline_bind(request):
    """Swap ?Name placeholders that now match Cast / World for their ids. Returns the changed project; never saves."""
    b = await _json(request)
    try:
        p = _proj_from(b)
        q, changes = outline.bind(p)
        clean = {k: v for k, v in q.items() if not str(k).startswith("_")}
        return _ok({"project": clean, "changes": changes})
    except Exception as e:
        return _err(e)


# ================================================================= v3: named snapshots
@routes.get("/cs/api/snapshots")
async def cs_snapshots(request):
    try:
        return _ok({"snapshots": snapshots.list_snapshots(PROJECT_DIR, request.query.get("name"))})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/snapshots/save")
async def cs_snapshot_save(request):
    b = await _json(request)
    try:
        p = b.get("project") or _load(b["name"])
        return _ok(snapshots.save(PROJECT_DIR, b["name"], p, b.get("label") or "snapshot"))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/snapshots/load")
async def cs_snapshot_load(request):
    """Returns a snapshot's project to the app. Does not write the project file."""
    b = await _json(request)
    try:
        p, meta = snapshots.load(PROJECT_DIR, b["name"], b["file"])
        core._merge_defaults(p, core.DEFAULT_PROJECT)
        core.cs_schema.migrate(p)
        return _ok({"project": p, "snapshot": meta})
    except PermissionError as e:
        return _err(e, 403)
    except Exception as e:
        return _err(e)


# ================================================================= v3: animatic (ffmpeg only, no generation)
@routes.post("/cs/api/animatic/plan")
async def cs_animatic_plan(request):
    b = await _json(request)
    try:
        p = _proj_from(b)
        r = animatic.plan(p)
        for it in r["items"]:
            if it["image"]:
                try:
                    it["exists"] = os.path.isfile(core.resolve_path(it["image"], p))
                except Exception:
                    it["exists"] = False
        return _ok(r)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/animatic/render")
async def cs_animatic_render(request):
    """Writes the animatic MP4 with ffmpeg (CPU). Only on the owner's click (confirm == 'RENDER')."""
    b = await _json(request)
    if b.get("confirm") != "RENDER":
        return _err("refused: the animatic is made only from the app's button", 403)
    try:
        p = _proj_from(b)
        audio = None
        if b.get("audio"):
            audio = _safe(core.resolve_path(b["audio"], p))
            if os.path.splitext(audio)[1].lower() not in AUD_EXT | VID_EXT or not os.path.isfile(audio):
                return _err("temp audio must be an audio file in ComfyUI input or output")
        name = re.sub(r"[^A-Za-z0-9_-]+", "_", b.get("output_name") or "animatic")[:60] or "animatic"
        out = os.path.join(_out_dir(p, "animatic"), name + ".mp4")
        ff = core.find_ffmpeg(p)
        r = await _bg(lambda: animatic.render(p, out, lambda x: _safe(core.resolve_path(x, p)), ff, audio=audio,
                                              height=int(b.get("height") or 720), fps=int(p.get("fps") or 24)))
        r["video_token"] = _to_token(r["path"])
        if r.get("srt"):
            r["srt_token"] = _to_token(r["srt"])
        return _ok(r)
    except PermissionError as e:
        return _err(e, 403)
    except Exception as e:
        return _err(e)


# ================================================================= v3: editor export (EDL, FCPXML, OTIO)
@routes.post("/cs/api/export_timeline")
async def cs_export_timeline(request):
    b = await _json(request)
    try:
        p = _proj_from(b)
        base = re.sub(r"[^A-Za-z0-9_-]+", "_", b.get("output_name") or (core._slug(p.get("title")) + "_timeline"))[:60]
        fm = [f for f in (b.get("formats") or ["edl", "fcpxml", "otio"]) if f in ("edl", "fcpxml", "otio")]
        r = await _bg(lambda: exporter.export(p, _out_dir(p, "timeline"), base, lambda x: core.resolve_path(x, p), formats=fm))
        r["tokens"] = {k: _to_token(v) for k, v in r["files"].items()}
        return _ok(r)
    except Exception as e:
        return _err(e)


# ================================================================= v3: script import
@routes.post("/cs/api/import_script")
async def cs_import_script(request):
    """Fountain / FDX text -> Outline scenes with ?Name placeholders. Preview only."""
    b = await _json(request)
    try:
        start = 1
        if b.get("project") or b.get("name"):
            p = _proj_from(b)
            start = max([int(sc.get("id")) for sc in p.get("scenes", []) if str(sc.get("id")).isdigit()] or [0]) + 1
        return _ok(screenplay.script_to_outline(b.get("text") or "", b.get("kind"), start))
    except Exception as e:
        return _err(e)


# ================================================================= v3: templates gallery
@routes.get("/cs/api/templates")
async def cs_templates(request):
    return _ok({"templates": templates.list_templates(os.path.join(PROJECT_DIR, "templates"))})


@routes.post("/cs/api/templates/instantiate")
async def cs_template_inst(request):
    b = await _json(request)
    try:
        t = next((x for x in templates.list_templates(os.path.join(PROJECT_DIR, "templates")) if x["id"] == b.get("id")), None)
        if not t:
            return _err("unknown template")
        return _ok(templates.instantiate(t, int(b.get("start_id") or 1), b.get("cast_names") or {}, b.get("place"), b.get("place_label")))
    except Exception as e:
        return _err(e)


# ================================================================= v3: character consistency (optional, CPU only)
def _models_root():
    return getattr(folder_paths, "models_dir", os.path.join(os.path.dirname(folder_paths.get_input_directory()), "models"))


@routes.get("/cs/api/consistency/status")
async def cs_consistency_status(request):
    return _ok(consistency.status(_models_root()))


@routes.post("/cs/api/consistency/install")
async def cs_consistency_install(request):
    b = await _json(request)
    if b.get("confirm") != "DOWNLOAD":
        return _err("refused: the model is downloaded only from the app's Install button", 403)
    try:
        return _ok(await _bg(lambda: consistency.install(_models_root())))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/consistency/score")
async def cs_consistency_score(request):
    """CPU only, only when the queue is empty, only on click."""
    b = await _json(request)
    st = _queue_state()
    if not st["idle"]:
        return web.json_response({"ok": False, "reason": "busy", "error": "ComfyUI is busy. Score again when the queue is empty."}, status=409)
    try:
        info = consistency.status(_models_root())
        if not info["installed"] or info["missing_packages"]:
            return _err(info["message"], 409)
        p = _load(b["name"])

        def frame_of(s):
            take = next((t for t in s.get("takes", []) or [] if t.get("id") == s.get("approved_take") and t.get("path")), None)
            try:
                if take:
                    vp = core.resolve_path(take["path"], p)
                    pr = core.probe_video(vp, p)
                    n = int(pr.get("frames") or 0)
                    fr, _info = core.read_frames(vp, [max(0, n // 2)], p)  # returns (frames, info)
                    if fr:
                        return Image.fromarray(next(iter(fr.values())))
                if s.get("start_frame"):
                    return Image.open(core.resolve_path(s["start_frame"], p))
            except Exception:
                return None
            return None
        r = await _bg(lambda: consistency.score_project(p, _models_root(), lambda x: core.resolve_path(x, p), frame_of, b.get("shots")))
        return _ok(r)
    except Exception as e:
        return _err(e)


# ================================================================= v3: engines (plug-ins)
@routes.get("/cs/api/engines")
async def cs_engines(request):
    return _ok({"catalog": engines.catalog(), "workflows": engines.workflow_files(_engines_dir()), "dir": _engines_dir()})


# ================================================================= v4: voice, dialogue, music, sound, lip-sync
from . import cs_audio_server  # noqa: E402,F401  registers /cs/api/audio/* and /cs/api/lipsync/*
from . import cs_image_server  # noqa: E402,F401  v5: registers /cs/api/profile/* and /cs/api/image/*
from . import cs_scenes_server  # noqa: E402,F401  v2 scenes: registers /cs/api/library* and /cs/api/scene/*
from . import cs_library_gen  # noqa: E402,F401  v2 milestone 4: /cs/api/library/recipe, generate, refresh
from . import cs_refclip_server  # noqa: E402,F401  v2 milestone 5: /cs/api/scene/clip_graph, queue_clip (local H3 reference mode)
from . import cs_scenes_plan_server  # noqa: E402,F401  v2 milestone 6: /cs/api/scenes/* (script to scenes, count, split, merge) and /cs/api/scene/fill
from . import cs_package_server  # noqa: E402,F401  v2 milestone 7: /cs/api/package/import, export (director packages)
