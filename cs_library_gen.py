"""v2 milestone 4 routes: make scene-library images from RECIPES with the local image engines.

/cs/api/library/recipe    POST dry run: prompt, approved parent images, engine + licence. Never queues.
/cs/api/library/generate  POST one image run; needs the typed GENERATE; nothing retries.
/cs/api/library/refresh   POST finished runs become DRAFT versions (never overwrite), with checks against the parent.
                          Variant / edit recipes: the parts the edit did not change are pasted back from the parent
                          pixel for pixel (cs_nodrift; the raw result is kept and named in the provenance).

Local engines only (the existing registry: licence badges; red engines need the project's saved authorization).
API image providers: none set up. One would need its key in the environment, a cost card and your yes per run.
"""
import datetime as _dt
import os
import tempfile

from PIL import Image

from . import cs_server as S
from . import cs_core as core
from . import cs_image as IM
from . import cs_image_server as IMS
from . import cs_nodrift as ND
from . import cs_recipes as RC
from . import cs_scenes as SC
from . import gpu_lane
from .cs_scenes_server import _proj, _lib, _write, _store_image

routes = S.routes
API_PROVIDERS = []


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def _engines(p):
    out = []
    for e in IM.registry():
        ok, why = IM.usable(e, p, IMS._models_root())
        out.append({"id": e["id"], "label": e["label"], "steps": e.get("steps", []), "family": e.get("family"), "max_refs": e.get("max_refs", 1),
                    "badge": IM.badge(e), "usable": ok, "why": why, "est_s": e.get("est_s"), "vram_gb": e.get("vram_gb"),
                    "licence": (e.get("licence") or {}).get("licence_id")})
    return out


def _plan(p, b):
    lib = _lib(p)
    a = SC.get_asset(lib, b["id"])
    pl = RC.plan(b["recipe"], lib, a, b.get("parent"), b.get("change", ""), b.get("extra_inputs") or (), bool(b.get("new_design")))
    engs = _engines(p)
    eid = b.get("engine") or RC.pick_engine(engs, pl["step"], len(pl["inputs"]))
    e = next((x for x in engs if x["id"] == eid), None)
    return lib, a, pl, engs, e


@routes.post("/cs/api/library/recipe")
async def cs_library_recipe(request):
    b = await S._json(request)
    try:
        p = S._load(_proj(b))
        lib, a, pl, engs, e = _plan(p, b)
        offered = [x for x in engs if pl["step"] in x["steps"]]
        return S._ok({"plan": pl, "engine": e, "engines": offered, "related": RC.related(lib, a), "api_providers": API_PROVIDERS,
                      "recipes": {k: RC.RECIPES[k][3] for k in RC.recipes_for(a["type"])}, "confirm": IM.CONFIRM})
    except Exception as e:
        return S._err(e)


@routes.post("/cs/api/library/generate")
async def cs_library_generate(request):
    b = await S._json(request)
    if b.get("confirm") != IM.CONFIRM:
        return S._err("refused: generating needs the typed GENERATE confirm from the app", 403)
    try:
        name = _proj(b)
        p0 = S._load(name)
        if core.is_protected(S._pname(name), p0):
            return S._err("this project is protected; work on a copy", 403)
        msg = IMS._guard(True)
        if msg:
            return S._err(msg, 409)
        lib, a, pl, engs, e = _plan(p0, b)
        if not e:
            return S._err(f"no local engine is ready for a {pl['step']} image with {len(pl['inputs'])} input(s)", 409)
        if not e["usable"]:
            return S._err(f"{e['label']}: {e['why']}", 403)
        if pl["step"] not in e["steps"]:
            return S._err(f"{e['label']} is not offered for {pl['step']} images", 400)
        if len(pl["inputs"]) > int(e["max_refs"] or 1):
            return S._err(f"{e['label']} takes at most {e['max_refs']} input images; this recipe has {len(pl['inputs'])}", 400)
        seed = int(b.get("seed") or 1)
        keep = bool(pl.get("keep_unchanged")) and b.get("keep_unchanged", True) is not False
        op = {"prompt": pl["prompt"], "images": [S._to_token(IMS._abs(p0, i["file"])) for i in pl["inputs"]], "mask": None,
              "seed": seed, "width": pl["width"], "height": pl["height"],
              "prefix": S._safe_prefix(f"continuity_studio/{core._slug(p0.get('title'))}/library/{a['id']}_{b['recipe']}_s{seed}")}
        g = IM.build(IM.get(e["id"]), op)
        v = await S._validate(g)
        if not v["valid"]:
            return S._err("graph did not validate: " + str(v)[:1200])
        pid = await S._post_gpu(g, b.get("client_id") or "continuity-studio", "image", f"library {a['id']} {b['recipe']}")
        job = {"id": _dt.datetime.now().strftime("%H%M%S") + "_" + a["id"], "prompt_id": pid, "asset": a["id"], "recipe": b["recipe"],
               "engine": e["id"], "licence": e.get("licence"), "badge": e["badge"], "seed": seed, "prompt": pl["prompt"], "inputs": pl["inputs"],
               "new_design": pl["new_design"], "keep_unchanged": keep, "status": "queued", "made": _now(), "models": IM.graph_models(g)}

        def fn(p):
            _lib(p).setdefault("jobs", []).append(job)
            core.log_event(p, f"LIBRARY IMAGE queued {a['id']} ({b['recipe']}, {e['id']}, seed {seed}) prompt {pid} - owner typed GENERATE")
            return job
        await _write(name, fn)
        return S._ok({"job": job})
    except gpu_lane.LaneBusy as e:
        return S._err(e, 409)
    except PermissionError as e:
        return S._err(e, 403)
    except Exception as e:
        return S._err(e)


def _colour_shift(a_abs, b_abs):
    import numpy as np
    A = np.asarray(Image.open(a_abs).convert("RGB").resize((96, 96)), dtype=np.float32)
    B = np.asarray(Image.open(b_abs).convert("RGB").resize((96, 96)), dtype=np.float32)
    return float(np.abs(A.mean((0, 1)) - B.mean((0, 1))).mean())


def parent_checks(p, asset, src_abs, inputs):
    """Free checks of a new image against its approved parent: colour shift for places/objects, same-face for characters."""
    out = []
    if not inputs:
        return out
    par = IMS._abs(p, inputs[0]["file"])
    ref = f"{inputs[0]['asset']} v{inputs[0]['version']}"
    if asset["type"] in ("plate", "object"):
        try:
            d = _colour_shift(src_abs, par)
            big = d > 25
            out.append({"level": "warn" if big else "info", "text": f"colour shift from {ref}: {d:.0f}" + (" (large: check it still matches)" if big else "")})
        except Exception:
            pass
    if asset["type"] == "character":
        try:
            from . import cs_consistency as CS
            root = IMS._models_root()
            st = CS.status(root)
            if st.get("installed") and not st.get("missing_packages"):
                s = CS.best_similarity(CS.embed(root, [Image.open(src_abs).convert("RGB")]), CS.embed(root, [Image.open(par).convert("RGB")]))
                low = s < 0.75
                out.append({"level": "warn" if low else "info", "text": f"same-face score against {ref}: {s:.2f}" + (" (low: the identity may have drifted)" if low else "")})
            else:
                out.append({"level": "info", "text": "same-face score is not installed; check the face by eye"})
        except Exception as e:
            out.append({"level": "info", "text": "same-face score unavailable: " + str(e)[:80]})
    return out


@routes.post("/cs/api/library/refresh")
async def cs_library_refresh(request):
    b = await S._json(request)
    try:
        def fn(p):
            lib, done = _lib(p), []
            for j in lib.get("jobs") or []:
                if j.get("status") != "queued":
                    continue
                st, files = IMS._history_images(j["prompt_id"])
                if st == "pending":
                    continue
                if st == "error" or not files:
                    j["status"] = "error - no retry"
                    done.append(j["asset"] + ": error")
                    continue
                a = SC.get_asset(lib, j["asset"])
                prov = {k: j.get(k) for k in ("recipe", "engine", "licence", "seed", "prompt", "inputs", "prompt_id", "new_design", "models")}
                src, nd_check, tmp = files[0], None, None
                if j.get("keep_unchanged") and j.get("inputs"):
                    try:
                        par = IMS._abs(p, j["inputs"][0]["file"])
                        fd, tmp = tempfile.mkstemp(suffix=".png")
                        os.close(fd)
                        rep = ND.keep_unchanged(par, files[0], tmp)
                        prov["no_drift"] = dict(rep, raw=S._to_token(files[0]))
                        nd_check = ND.report_text(rep, f"{j['inputs'][0]['asset']} v{j['inputs'][0]['version']}")
                        src = tmp
                    except Exception as e:
                        nd_check = {"level": "warn", "text": "No-drift paste-back failed, kept the result as made: " + str(e)[:100]}
                try:
                    v = _store_image(p, a, src, "studio_local", prov)
                    if nd_check:
                        v["checks"].append(nd_check)
                    v["checks"].extend(parent_checks(p, a, IMS._abs(p, v["file"]), j.get("inputs") or []))
                    j.update(status="done", version=v["version"])
                    done.append(f"{a['id']} v{v['version']}")
                except ValueError as e:
                    j["status"] = "done (not stored: " + str(e) + ")"
                finally:
                    if tmp and os.path.exists(tmp):
                        os.remove(tmp)
            return done
        p, done = await _write(_proj(b), fn)
        return S._ok({"updated": done, "queued": [j for j in p["library"].get("jobs", []) if j.get("status") == "queued"]})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)
