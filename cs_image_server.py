"""v5 routes: Reference Image Analysis (world profiles) and local image generation (Cast / World / Frames / fix tools).

Confirms (typed in the app, like QUEUE):
  ANALYSE   - run the analyzers on a locked plate (GPU graph through the lane, or the low-priority CPU worker)
  LOCK      - lock a profile version or promote an image version (explicit click; locked things are never overwritten)
  GENERATE  - queue a local image graph (licence badge shown; red engines refused) or run a CPU fix tool
GPU work takes the shared lane (gpu_lane.json, owner "image"); H3 always wins. Nothing retries or regenerates by itself.
"""
import datetime as _dt
import json
import os
import subprocess
import sys
import threading
import uuid

import folder_paths
from aiohttp import web

from . import cs_server as S
from . import cs_core as core
from . import cs_image as IM
from . import cs_profile as P
from . import cs_analysis as A
from . import gpu_lane
from .nodes import PROJECT_DIR

routes = S.routes
_ok, _err, _json, _bg, _save, _to_token = S._ok, S._err, S._json, S._bg, S._save, S._to_token
HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE_MODELS = os.environ.get("CS_IMAGE_MODEL_ROOT") or (r"C:\AI\image_models" if os.name == "nt" else os.path.expanduser("~/image_models"))
_CPU = {"busy": False, "job": "", "since": 0.0}
_CPU_LOCK = threading.Lock()


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def _models_root():
    return folder_paths.models_dir


def _guard(gpu=True):
    q = S._queue_state()
    if gpu and not q["idle"]:
        return "ComfyUI is busy (a render is queued or running). Try again when it has finished."
    if q.get("improving"):
        return "The planner's local AI is running. Try again when it has finished."
    st = gpu_lane.state(PROJECT_DIR)
    if st.get("holder") or st.get("h3_waiting"):  # CPU analysis also waits: nothing runs while H3 or audio hold the lane
        return f"The GPU is in use ({st.get('holder') or 'H3 waiting'}). Try again when it is free."
    return ""


def _loc(p, wid):
    loc = next((w for w in p.get("world", []) if w.get("id") == wid), None)
    if loc is None:
        raise KeyError("no world " + str(wid))
    return loc


def _abs(p, token):
    ap = core.resolve_path(token, p)
    if not os.path.isabs(ap):
        ap = os.path.join(S._work_dir(p), ap)
    return S._safe(ap)


def _plate(p, loc, sp, path=None):
    tok = path or ((loc.get("standpoints") or {}).get(sp) or {}).get("set_frame") or loc.get("master_plate")
    if not tok:
        raise ValueError("this standpoint has no set frame yet")
    return tok, _abs(p, tok)


def _analysis_dir(p, wid, sp, job):
    return S._work_dir(p, "analysis", core._slug(wid), core._slug(sp or "ref"), job)


def _profile_dir(p, wid):
    return S._work_dir(p, "profiles", core._slug(wid))


def _embedder():
    d = os.path.join(IMAGE_MODELS, "hf", "dinov2-small")
    if not os.path.isdir(d):
        return None
    try:
        return A.dinov2_embedder(d)
    except Exception:
        return None


def profile_sentence(p, loc, sp):
    """Locked profile -> one short line for prompts (Frames, video). Empty when nothing is locked."""
    e = P.active(loc, sp)
    if not e or not e.get("locked"):
        return ""
    if e.get("sentence"):
        return e["sentence"]
    try:
        body = P.load_body(e, lambda t: _abs(p, t))
        s = P.sentences(body)
        return s if isinstance(s, str) else " ".join(s)
    except Exception:
        return ""


# ================================================================== world profiles
@routes.get("/cs/api/profile/status")
async def cs_profile_status(request):
    try:
        p = S._load(request.query.get("name"))
        loc = _loc(p, request.query.get("world"))
        sp = request.query.get("standpoint")
        have = A.available(_models_root())
        jobs = [j for j in p.get("analysis_jobs", []) if j.get("world") == loc["id"] and j.get("standpoint") == sp][-5:]
        return _ok({"profiles": [x for x in loc.get("profiles", []) if x.get("standpoint") == sp], "active": P.active(loc, sp),
                    "analyzers": P.ANALYZERS, "available": have, "jobs": jobs, "cpu": dict(_CPU),
                    "gpu_ready": all(have.get(k) for k in ("da3_mono_large", "moge2", "sam3")), "lane": gpu_lane.state(PROJECT_DIR)})
    except Exception as e:
        return _err(e)


def _cpu_worker(job_file, jid, log_file):
    try:
        cmd = [sys.executable, os.path.join(HERE, "cs_analysis_run.py"), job_file]
        kw = {"creationflags": 0x00004000} if os.name == "nt" else {"preexec_fn": lambda: os.nice(10)}  # below-normal priority
        with open(log_file, "w", encoding="utf-8") as lf:
            subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, timeout=3600, env=dict(os.environ, HF_HUB_OFFLINE="1"), **kw)
    finally:
        _CPU.update(busy=False, job="")
        _CPU_LOCK.release()


@routes.post("/cs/api/profile/analyse")
async def cs_profile_analyse(request):
    b = await _json(request)
    if b.get("confirm") != "ANALYSE":
        return _err("refused: analysing needs the explicit confirm from the app", 403)
    try:
        p = S._load(b["name"])
        loc = _loc(p, b["world"])
        sp = b.get("standpoint")
        tok, img = _plate(p, loc, sp, b.get("path"))
        have = A.available(_models_root())
        device = b.get("device") or ("gpu" if all(have.get(k) for k in ("da3_mono_large", "moge2", "sam3")) else "cpu")
        msg = _guard(device == "gpu")
        if msg:
            return _err(msg, 409)
        jid = _dt.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + device
        wd = _analysis_dir(p, loc["id"], sp, jid)
        concepts = P.concepts_for(loc, sp)
        entry = {"id": jid, "world": loc["id"], "standpoint": sp, "source": tok, "device": device, "status": "running", "made": _now(), "work": _to_token(wd)}
        geocal = os.path.join(IMAGE_MODELS, "pylibs")
        if device == "gpu":
            g = A.build_graph(_to_token(img), _to_token(wd), concepts, have)
            v = await S._validate(g)
            if not v["valid"]:
                return _err("analysis graph did not validate: " + str(v)[:1200])
            entry["prompt_id"] = await S._post_gpu(g, b.get("client_id") or "continuity-studio", "image", f"analysis: {loc['id']}/{sp}")
            entry["after"] = ["geocalib"]  # CPU step run by /finish
        else:
            if not _CPU_LOCK.acquire(blocking=False):
                return _err("another CPU analysis is running", 409)
            _CPU.update(busy=True, job=jid, since=_dt.datetime.now().timestamp())
            job = A.cpu_job(img, wd, os.path.dirname(folder_paths.__file__), concepts, os.path.join(IMAGE_MODELS, "hf"), geocal)
            jf = os.path.join(wd, "job.json")
            with open(jf, "w", encoding="utf-8") as f:
                json.dump(job, f, indent=1)
            threading.Thread(target=_cpu_worker, args=(jf, jid, os.path.join(wd, "worker.log")), daemon=True).start()
        p.setdefault("analysis_jobs", []).append(entry)
        core.log_event(p, f"ANALYSE {loc['id']}/{sp} {device} job {jid} - owner confirmed")
        _save(p)
        return _ok({"job": entry})
    except Exception as e:
        return _err(e)


def _job_done(entry, wd):
    if entry["device"] == "cpu":
        return os.path.isfile(os.path.join(wd, "run.json")) and not (_CPU["busy"] and _CPU["job"] == entry["id"])
    h = S.PromptServer.instance.prompt_queue.get_history(prompt_id=entry.get("prompt_id"))
    st = (h.get(entry.get("prompt_id")) or {}).get("status") or {}
    return bool(st.get("completed")) or st.get("status_str") == "error"


@routes.post("/cs/api/profile/finish")
async def cs_profile_finish(request):
    """When the analyzers are done: (GPU path: run GeoCalib on CPU), measure, write a NEW profile version (unlocked)."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        loc = _loc(p, b["world"])
        entry = next(j for j in p.get("analysis_jobs", []) if j["id"] == b["job"])
        wd = _abs(p, entry["work"])
        if not _job_done(entry, wd):
            return _ok({"waiting": True})
        img = _abs(p, entry["source"])
        if entry["device"] == "gpu" and "geocalib" in entry.get("after", []) and not os.path.isfile(os.path.join(wd, "geocalib.json")):
            job = A.cpu_job(img, wd, os.path.dirname(folder_paths.__file__), [], os.path.join(IMAGE_MODELS, "hf"), os.path.join(IMAGE_MODELS, "pylibs"), steps=["geocalib"])
            jf = os.path.join(wd, "job_geocalib.json")
            with open(jf, "w", encoding="utf-8") as f:
                json.dump(job, f)
            await _bg(lambda: subprocess.run([sys.executable, os.path.join(HERE, "cs_analysis_run.py"), jf], capture_output=True, timeout=900))
        emb = await _bg(_embedder)
        body = await _bg(lambda: P.measure(img, wd, loc, p, entry["standpoint"], embed=emb))
        pe, full = P.new_version(loc, entry["standpoint"], entry["source"], img, body, _profile_dir(p, loc["id"]),
                                 _to_token(_profile_dir(p, loc["id"])))
        entry.update(status="done", profile_version=pe["version"], finished=_now())
        core.log_event(p, f"PROFILE {loc['id']}/{entry['standpoint']} v{pe['version']} written ({len(body['disagreements'])} disagreements)")
        _save(p)
        return _ok({"profile": pe, "sentences": P.sentences(full), "disagreements": body["disagreements"]})
    except StopIteration:
        return _err("no such analysis job", 404)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/profile/lock")
async def cs_profile_lock(request):
    b = await _json(request)
    if b.get("confirm") != "LOCK":
        return _err("refused: locking needs the explicit confirm from the app", 403)
    try:
        p = S._load(b["name"])
        loc = _loc(p, b["world"])
        e = P.lock(loc, b["standpoint"], b["version"], b.get("by") or "owner")
        try:
            body = P.load_body(e, lambda t: _abs(p, t))
            ss = P.sentences(body)
            e["sentence"] = ss if isinstance(ss, str) else " ".join(ss)
        except Exception:
            pass
        core.log_event(p, f"PROFILE LOCKED {loc['id']}/{b['standpoint']} v{b['version']}")
        _save(p)
        return _ok({"profile": e, "sentence": profile_sentence(p, loc, b["standpoint"])})
    except Exception as e:
        return _err(e)


@routes.get("/cs/api/profile/overlay")
async def cs_profile_overlay(request):
    try:
        p = S._load(request.query.get("name"))
        loc = _loc(p, request.query.get("world"))
        sp = request.query.get("standpoint")
        ver = int(request.query.get("version") or 0)
        e = next((x for x in loc.get("profiles", []) if x.get("standpoint") == sp and (not ver or x.get("version") == ver)), None) if ver else P.active(loc, sp)
        if not e:
            return _err("no profile yet", 404)
        body = P.load_body(e, lambda t: _abs(p, t))
        img = _abs(p, e["source"])
        job = next((j for j in reversed(p.get("analysis_jobs", [])) if j.get("profile_version") == e["version"] and j.get("standpoint") == sp), None)
        wd = _abs(p, job["work"]) if job else ""
        png = await _bg(lambda: A.overlay(request.query.get("kind", "light"), img, wd, body))
        if png is None:
            return _err("that overlay needs analyzer output this profile does not have", 404)
        return web.Response(body=png, content_type="image/png")
    except Exception as e:
        return _err(e)


def _score_path(p, loc, sp, tok, mode, mask_tok=None):
    e = P.active(loc, sp)
    if not e:
        return {"verdict": "n/a", "rows": [], "note": "no profile for this standpoint"}
    body = P.load_body(e, lambda t: _abs(p, t))
    from PIL import Image
    ref = Image.open(_abs(p, e["source"])).convert("RGB")
    im = Image.open(_abs(p, tok)).convert("RGB")
    mask = None
    if mask_tok:
        import numpy as np
        mask = np.asarray(Image.open(_abs(p, mask_tok)).convert("L"), np.float32) / 255
    r = P.score(im.resize(ref.size), body, ref_img=ref if mode in ("same", "frame") else None, mode=mode, mask=mask, embed=_embedder())
    r.update(profile_version=e["version"], locked=bool(e.get("locked")))
    return r


@routes.post("/cs/api/profile/score")
async def cs_profile_score(request):
    b = await _json(request)
    try:
        p = S._load(b["name"])
        loc = _loc(p, b["world"])
        r = await _bg(lambda: _score_path(p, loc, b.get("standpoint"), b["path"], b.get("mode", "same"), b.get("mask")))
        return _ok(r)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/profile/check_all")
async def cs_profile_check_all(request):
    """Check tab: score the newest image version of every world standpoint and frame against its active profile. Warns only."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        out = []
        for it in p.get("image_assets", []):
            if it.get("kind") not in ("world", "frames") or not it.get("versions"):
                continue
            loc = next((w for w in p.get("world", []) if w.get("id") == it.get("world")), None)
            if not loc:
                continue
            v = it["versions"][-1]
            mode = "frame" if it["kind"] == "frames" else ("same" if it.get("standpoint") in (loc.get("standpoints") or {}) and v.get("task") == "fix" else "derived")
            r = await _bg(lambda: _score_path(p, loc, it.get("standpoint"), v["path"], mode, v.get("mask")))
            out.append({"target": it["target"], "version": v.get("version"), "path": v["path"], **r})
        return _ok({"rows": out})
    except Exception as e:
        return _err(e)


# ================================================================== image engines
@routes.get("/cs/api/image/engines")
async def cs_image_engines(request):
    try:
        p = S._load(request.query.get("name")) if request.query.get("name") else {}
        out = []
        for e in IM.registry():
            ok, why = IM.usable(e, p, _models_root())
            out.append({"id": e["id"], "label": e["label"], "steps": e.get("steps", []), "badge": IM.badge(e), "badge_text": IM.BADGE.get(IM.badge(e)),
                        "licence": e.get("licence"), "usable": ok, "why": why, "vram_gb": e.get("vram_gb"), "est_s": e.get("est_s"),
                        "role": e.get("role"), "max_refs": e.get("max_refs", 1)})
        return _ok({"engines": out, "confirm": IM.CONFIRM, "reroll_cap": IM.REROLL_CAP})
    except Exception as e:
        return _err(e)


def _asset(p, kind, target, **kw):
    lst = p.setdefault("image_assets", [])
    a = next((x for x in lst if x.get("target") == target), None)
    if a is None:
        a = {"target": target, "kind": kind, "versions": [], "locks": [], **kw}
        lst.append(a)
    return a


def _card_refs(card):
    r = card.get("refs") or {}
    order = ["front", "three_quarter", "full_body"]
    return [r[k] for k in order if r.get(k)] + [v for k, v in r.items() if k not in order and isinstance(v, str) and v]


def _op_for(p, b, need_files=True):
    """Turn an app request into (engine, op, asset target, sidecar). Prompts come from locked data, never free invention."""
    step = b["step"]
    e = IM.get(b["engine"])
    if step not in e.get("steps", []):
        raise ValueError(f"{e['label']} is not offered for {step}")
    ok, why = IM.usable(e, p, _models_root() if need_files else None)
    if not ok:
        raise PermissionError(why)
    seed = int(b.get("seed") or 1)
    extra = (b.get("extra") or "").strip()
    w, h = int(b.get("width") or 768), int(b.get("height") or 1344)
    if step == "cast":
        card = next(c for c in p.get("cast", []) if c.get("id") == b["cast"])
        refs = [r for r in (b.get("refs") or _card_refs(card)) if r][: e.get("max_refs", 1)]
        prompt = IM.cast_prompt(card, b.get("view") or "front view", extra)
        target = IM.asset_rel("cast", card["id"], b.get("view_id") or "view")
        side = {"cast": card["id"], "view": b.get("view")}
        mask = None
    elif step == "world":
        loc = _loc(p, b["world"])
        sp = b.get("standpoint")
        tok, _ = _plate(p, loc, sp, b.get("base"))
        refs = [tok] + [r for r in (b.get("refs") or [])][: e.get("max_refs", 1) - 1]
        prompt = IM.world_prompt(loc, sp, profile_sentence(p, loc, sp), b.get("task") or "derived view", extra)
        target = IM.asset_rel("world", loc["id"], b.get("new_standpoint") or sp or "view")
        side = {"world": loc["id"], "standpoint": sp, "new_standpoint": b.get("new_standpoint")}
        mask = b.get("mask")
    elif step == "frames":
        s = core.get_shot(p, b["shot"])
        loc = next((w for w in p.get("world", []) if w.get("id") == s.get("location")), None) or {}
        sp = s.get("standpoint")
        tok, plate_abs = _plate(p, loc, sp, b.get("base"))
        cards = [c for c in p.get("cast", []) if c.get("id") in [x["id"] if isinstance(x, dict) else x for x in s.get("cast", [])]]
        refs = [tok] + [(_card_refs(c) or [None])[0] for c in cards if _card_refs(c)]
        refs = refs[: e.get("max_refs", 1)]
        prof = None
        pe = P.active(loc, sp)
        if pe:
            prof = P.load_body(pe, lambda t: _abs(p, t))
        from PIL import Image
        wh = Image.open(plate_abs).size
        places = A.placement(p, loc, sp, s, prof, wh)
        scale = " ".join(x["sentence"] for x in places)
        prompt = IM.frame_prompt(p, s, cards, loc, (profile_sentence(p, loc, sp) + " " + scale).strip(), extra)
        mask = b.get("mask")
        if places and not mask:  # protect the background: only the blocking area may change
            md = S._work_dir(p, "masks", core._slug(s["id"]))
            mp = os.path.join(md, f"place_{b.get('which', 'start')}_{uuid.uuid4().hex[:6]}.png")
            A.placement_mask(places, wh).save(mp)
            mask = _to_token(mp)
        target = IM.asset_rel("frames", s["id"], b.get("which") or "start")
        side = {"shot": s["id"], "which": b.get("which") or "start", "placement": places}
    else:
        raise ValueError("unknown step " + step)
    if b.get("prompt_override"):
        prompt = b["prompt_override"]
    op = {"prompt": prompt, "images": [_to_token(_abs(p, r)) for r in refs], "mask": _to_token(_abs(p, mask)) if mask else None,
          "mask_grow": int(b.get("grow") or 8), "seed": seed, "width": w, "height": h,
          "prefix": S._safe_prefix(f"continuity_studio/{core._slug(p.get('title'))}/images/{target}_s{seed}")}
    for k in ("steps", "cfg", "loras", "control"):
        if b.get(k) is not None:
            op[k] = b[k]
    side.update(step=step, engine=e["id"], licence=(e.get("licence") or {}).get("licence_id"), badge=IM.badge(e), prompt=prompt,
                seed=seed, refs=refs, mask=mask, task=b.get("task") or step)
    return e, op, target, side


@routes.post("/cs/api/image/graph")
async def cs_image_graph(request):
    """Build (and optionally validate) the graph and show what it will load. Never queues."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        e, op, target, side = _op_for(p, b, need_files=False)
        g = IM.build(e, op)
        out = {"missing": IM.installed(e, _models_root()).get("missing", []), "graph": g, "models": IM.graph_models(g), "prompt": op["prompt"], "target": target, "badge": IM.badge(e),
               "licence": e.get("licence"), "vram_gb": e.get("vram_gb"), "est_s": e.get("est_s")}
        if b.get("validate"):
            out["validation"] = await S._validate(g)
        return _ok(out)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/image/generate")
async def cs_image_generate(request):
    b = await _json(request)
    if b.get("confirm") != IM.CONFIRM:
        return _err("refused: generating needs the typed GENERATE confirm from the app", 403)
    try:
        p = S._load(b["name"])
        msg = _guard(True)
        if msg:
            return _err(msg, 409)
        e, op, target, side = _op_for(p, b)
        if b.get("op") == "reroll" and IM.rerolls_used(p, target) >= IM.REROLL_CAP:
            return _err(f"re-roll cap reached ({IM.REROLL_CAP}) for {target}: use a fix tool or lock what you have", 409)
        g = IM.build(e, op)
        v = await S._validate(g)
        if not v["valid"]:
            return _err("graph did not validate: " + str(v)[:1200])
        pid = await S._post_gpu(g, b.get("client_id") or "continuity-studio", "image", f"image {side['step']} {target}")
        job = {"id": uuid.uuid4().hex[:10], "prompt_id": pid, "target": target, "kind": side["step"], "op": b.get("op") or "generate",
               "status": "queued", "made": _now(), "sidecar": dict(side, models=IM.graph_models(g))}
        p.setdefault("image_jobs", []).append(job)
        _asset(p, side["step"], target, world=side.get("world"), standpoint=side.get("new_standpoint") or side.get("standpoint"),
               shot=side.get("shot"), cast=side.get("cast"))
        core.log_event(p, f"IMAGE queued {target} {e['id']} seed {op['seed']} prompt {pid} - owner confirmed")
        _save(p)
        return _ok({"prompt_id": pid, "job": job})
    except PermissionError as e:
        return _err(e, 403)
    except Exception as e:
        return _err(e)


def _history_images(prompt_id):
    h = S.PromptServer.instance.prompt_queue.get_history(prompt_id=prompt_id)
    item = h.get(prompt_id)
    if not item:
        return "pending", []
    st = item.get("status") or {}
    if st.get("status_str") == "error":
        return "error", []
    files = []
    for out in (item.get("outputs") or {}).values():
        for im in out.get("images", []) or []:
            if im.get("type") == "output":
                files.append(os.path.join(folder_paths.get_output_directory(), im.get("subfolder", ""), im["filename"]))
    return ("done" if files else ("pending" if not st.get("completed") else "error")), files


def _locked_paths(p):
    return [_abs(p, v["path"]) for a in p.get("image_assets", []) for v in a.get("versions", []) if v.get("locked")]


@routes.post("/cs/api/image/refresh")
async def cs_image_refresh(request):
    """Collect finished jobs into the versioned store (cast/<id>/<kind>_v###.png ...) with a sidecar. Never overwrites."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        base = S._work_dir(p, "assets")
        changed = []
        for j in p.get("image_jobs", []):
            if j.get("status") != "queued":
                continue
            st, files = _history_images(j["prompt_id"])
            if st == "pending":
                continue
            if st == "error":
                j["status"] = "error"
                changed.append(j["id"])
                continue
            a = _asset(p, j["kind"], j["target"])
            for f in files[:1]:
                dst, ver, sc = IM.store(f, base, j["target"], dict(j["sidecar"], prompt_id=j["prompt_id"]), _locked_paths(p))
                a["versions"].append({"version": ver, "path": _to_token(dst), "sidecar": _to_token(os.path.splitext(dst)[0] + ".json"),
                                      "engine": j["sidecar"]["engine"], "seed": j["sidecar"]["seed"], "made": _now(), "task": j["sidecar"].get("task"),
                                      "mask": j["sidecar"].get("mask"), "locked": False})
            j["status"] = "done"
            changed.append(j["id"])
        if changed:
            _save(p)
        return _ok({"updated": changed, "assets": p.get("image_assets", [])})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/image/promote")
async def cs_image_promote(request):
    b = await _json(request)
    if b.get("confirm") != "LOCK":
        return _err("refused: promoting needs the explicit confirm from the app", 403)
    try:
        p = S._load(b["name"])
        a = next(x for x in p.get("image_assets", []) if x.get("target") == b["target"])
        v = next(x for x in a["versions"] if x["path"] == b["path"])
        for x in a["versions"]:
            if x.get("locked") and x is not v:
                x.update(locked=False, archived=_now())
        v.update(locked=True, locked_by=b.get("by") or "owner", locked_at=_now())
        sc = _abs(p, v["sidecar"])
        try:
            with open(sc, encoding="utf-8") as f:
                d = json.load(f)
            d.update(approved_by=v["locked_by"], approved_at=v["locked_at"])
            with open(sc, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1, ensure_ascii=False)
        except Exception:
            pass
        core.log_event(p, f"IMAGE LOCKED {b['target']} v{v['version']}")
        _save(p)
        return _ok({"asset": a})
    except StopIteration:
        return _err("no such asset/version", 404)
    except Exception as e:
        return _err(e)


# ------------------------------------------------------------------ CPU fix tools (no GPU, no model)
@routes.post("/cs/api/image/fix_cpu")
async def cs_image_fix_cpu(request):
    """palette_snap | relight (night/storm/dawn grade) | reproject (geometry guide + hole mask for a fill pass). Saves a new version."""
    b = await _json(request)
    if b.get("confirm") != IM.CONFIRM:
        return _err("refused: fix tools need the typed GENERATE confirm from the app", 403)
    try:
        from PIL import Image
        import numpy as np
        from . import cs_color as C
        p = S._load(b["name"])
        a = next(x for x in p.get("image_assets", []) if x.get("target") == b["target"])
        src_tok = b.get("path") or a["versions"][-1]["path"]
        src = _abs(p, src_tok)
        loc = _loc(p, a.get("world") or b.get("world")) if (a.get("world") or b.get("world")) else None
        sp = a.get("standpoint") or b.get("standpoint")
        pe = P.active(loc, sp) if loc else None
        tool = b["tool"]
        tmp = os.path.join(S._work_dir(p, "tmp"), f"fix_{uuid.uuid4().hex[:8]}.png")
        extra = {}

        def run():
            rgb = C.to_array(Image.open(src).convert("RGB"))
            if tool == "palette_snap":
                if not pe:
                    raise ValueError("palette snap needs a profile for this standpoint")
                ref = C.to_array(Image.open(_abs(p, pe["source"])).convert("RGB"))
                mk = None
                if b.get("mask"):
                    mk = np.asarray(Image.open(_abs(p, b["mask"])).convert("L").resize(rgb.shape[1::-1]), np.float32) / 255 < 0.5
                out = C.hist_match(rgb, C.resize_to(ref, rgb.shape[:2]), mask=mk)
            elif tool == "relight":
                out = C.grade(rgb, b.get("look") or "night")
            elif tool == "reproject":
                if not pe:
                    raise ValueError("reproject needs an analysed profile (depth) for this standpoint")
                job = next(j for j in reversed(p.get("analysis_jobs", [])) if j.get("profile_version") == pe["version"] and j.get("standpoint") == pe["standpoint"])
                wd = _abs(p, job["work"])
                z = np.load(os.path.join(wd, "da3_metric.npz" if os.path.isfile(os.path.join(wd, "da3_metric.npz")) else "da3.npz"))
                d = z[[k for k in z.files if k.endswith("depth")][0]]
                body = P.load_body(pe, lambda t: _abs(p, t))
                hf = (body.get("camera") or {}).get("hfov_deg") or 54
                g, hole, cov = A.reproject(rgb, d, hf, float(b.get("yaw") or 0), float(b.get("pitch") or 0), tuple(b.get("move") or (0, 0, 0)))
                out = np.where(hole[..., None], 0.5, g)
                mp = os.path.splitext(tmp)[0] + "_holes.png"
                Image.fromarray((hole * 255).astype("uint8")).save(mp)
                extra.update(hole_mask=_to_token(mp), coverage=cov)
            else:
                raise ValueError("unknown CPU fix tool " + tool)
            Image.fromarray(C.to_uint8(out)).save(tmp)
        await _bg(run)
        dst, ver, sc = IM.store(tmp, S._work_dir(p, "assets"), a["target"], {"step": "fix", "tool": tool, "source": src_tok, "engine": "cpu",
                                                                         "licence": "n/a (own code)", "badge": "green", **extra}, _locked_paths(p))
        a["versions"].append({"version": ver, "path": _to_token(dst), "sidecar": _to_token(os.path.splitext(dst)[0] + ".json"), "engine": "cpu:" + tool,
                              "made": _now(), "task": "fix", "locked": False, **extra})
        core.log_event(p, f"IMAGE FIX {tool} {a['target']} -> v{ver}")
        _save(p)
        return _ok({"version": a["versions"][-1]})
    except Exception as e:
        return _err(e)
