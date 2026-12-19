"""v2 milestone 1 routes: the per-episode image library and scene continuity. Zero cost: nothing here generates.

/cs/api/library            GET  library + per-scene readiness
/cs/api/library/asset      POST create an asset record or update its text fields
/cs/api/library/upload     POST add a version from an uploaded image (data URL in JSON, at most 30 MB)
/cs/api/library/import     POST preview (apply=false) or apply an import from a folder (+ optional index .csv/.json)
/cs/api/library/status     POST approve / reject / back to draft, one version (explicit click)
/cs/api/library/lock       POST lock or unlock an asset's approved version
/cs/api/scene/update       POST scene v2 fields (place, light, objects, characters, prompt fields, continuity use)
/cs/api/scene/continuity   POST take the last frame of the previous scene's approved clip as a continuity image
Every write runs under the project lock, makes a backup and refuses protected projects (hanuman_ep01.json).
"""
import base64
import csv
import datetime as _dt
import io
import json
import os
import shutil
import tempfile

from PIL import Image

from . import cs_server as S
from . import cs_core as core
from . import cs_image as IM
from . import cs_scenes as SC
from . import cs_compile as CC

routes = S.routes
MAX_UPLOAD = 30 * 1024 * 1024
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def _proj(b):
    """The app's serverAction() sends the project as 'name'; scripts may send 'project'."""
    n = b.get("project") or b.get("name")
    if not n:
        raise ValueError("no project name")
    return n


def _lib(p):
    SC.migrate(p)
    return p["library"]


async def _write(name, fn):
    """Load, apply fn(project) -> result, save with a backup. Refuses protected projects before anything is written."""
    path = S._pname(name)
    async with S._plock(path):
        p = S._load(name)
        if core.is_protected(path, p):
            raise core.ProtectedProject(f"{os.path.basename(path)} is protected and is never changed. Work on a copy.")
        res = fn(p)
        S._save(p, force_backup=True)
        return p, res


def _store_image(p, asset, src_abs, source, provenance):
    """Copy an image into the versioned store (never overwrites) and add it as a draft version."""
    with Image.open(src_abs) as im:
        w, h = im.size
    rel = f"library/{asset['type']}/{asset['id']}/{asset['id']}"
    dst, _v, _sc = IM.store(src_abs, S._work_dir(p, "assets"), rel, {"asset": asset["id"], "source": source, "provenance": provenance})
    return SC.add_version(asset, S._to_token(dst), IM.sha256_file(dst), w, h, source, dict(provenance, stored=_now()))


@routes.get("/cs/api/library")
async def cs_library(request):
    try:
        p = S._load(request.query.get("name"))
        lib = _lib(p)
        ready = {str(sc.get("id")): SC.scene_readiness(sc, lib) for sc in p.get("scenes") or []}
        return S._ok({"library": lib, "readiness": ready, "types": SC.ASSET_TYPES})
    except Exception as e:
        return S._err(e)


@routes.post("/cs/api/library/asset")
async def cs_library_asset(request):
    b = await S._json(request)
    try:
        def fn(p):
            lib = _lib(p)
            if b.get("create"):
                aid = b.get("id") or SC.suggest_id(b["type"], b.get("name"))
                return SC.new_asset(lib, aid, b["type"], b.get("name"), **(b.get("fields") or {}))
            return SC.update_text(SC.get_asset(lib, b["id"]), dict(b.get("fields") or {}, **({"name": b["name"]} if b.get("name") else {})))
        p, a = await _write(_proj(b), fn)
        return S._ok({"asset": a})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/library/text")
async def cs_library_text(request):
    """The episode's fixed sentences: style_line, negative_rules, locations {key: layout}, lights {key: light}. Pasted word for word."""
    b = await S._json(request)
    try:
        def fn(p):
            lib, f = _lib(p), b.get("fields") or {}
            for k in ("style_line", "negative_rules"):
                if k in f:
                    lib[k] = str(f[k] or "").strip()
            for k in ("locations", "lights"):
                for kk, vv in (f.get(k) or {}).items():
                    if vv is None:
                        lib[k].pop(kk, None)
                        continue
                    v = str(vv).strip()
                    if k == "locations":  # pasted after "Layout: " and followed by the compiler's full stop
                        lib[k][str(kk)] = v.rstrip(".")
                    else:  # a light is a whole sentence of its own
                        v = v[:1].upper() + v[1:]
                        lib[k][str(kk)] = v if v.endswith(".") else v + "."
            return {k: lib[k] for k in ("style_line", "negative_rules", "locations", "lights")}
        p, r = await _write(_proj(b), fn)
        return S._ok(r)
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/library/upload")
async def cs_library_upload(request):
    b = await S._json(request)
    try:
        data = str(b.get("data") or "")
        if "," in data[:100]:
            data = data.split(",", 1)[1]
        raw = base64.b64decode(data, validate=False)
        if len(raw) > MAX_UPLOAD:
            raise ValueError("image is larger than 30 MB")
        ext = os.path.splitext(b.get("filename") or "")[1].lower() or ".png"
        if ext not in IMG_EXT:
            raise ValueError("only PNG, JPG or WEBP")
        Image.open(io.BytesIO(raw)).verify()
        tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
        tmp.write(raw)
        tmp.close()
        try:
            def fn(p):
                a = SC.get_asset(_lib(p), b["id"])
                return _store_image(p, a, tmp.name, "upload", {"filename": os.path.basename(b.get("filename") or ""), "note": b.get("note", "")})
            p, v = await _write(_proj(b), fn)
        finally:
            os.unlink(tmp.name)
        return S._ok({"version": v})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


def _read_index(path):
    if path.lower().endswith(".json"):
        with open(path, encoding="utf-8") as f:
            j = json.load(f)
        return j if isinstance(j, list) else j.get("images") or j.get("assets") or []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


@routes.post("/cs/api/library/import")
async def cs_library_import(request):
    """Folder (absolute path on this computer) + optional index file. apply=false shows the plan; apply=true copies."""
    b = await S._json(request)
    try:
        folder = os.path.abspath(b["folder"])
        if not os.path.isdir(folder):
            raise ValueError(f"not a folder: {folder}")
        if b.get("index"):
            rows = _read_index(os.path.join(folder, b["index"]) if not os.path.isabs(b["index"]) else b["index"])
        else:
            rows = [{"file": f} for f in sorted(os.listdir(folder)) if f.lower().endswith(IMG_EXT)]
        p = S._load(_proj(b))
        plan = SC.plan_import(rows, _lib(p)["assets"])
        for it in plan:
            if it["action"] != "skip" and not os.path.isfile(os.path.join(folder, it["file"])):
                it.update(action="skip", reason="file not found")
        if not b.get("apply"):
            return S._ok({"plan": plan, "applied": False})

        def fn(p):
            lib, done = _lib(p), []
            for it in plan:
                if it["action"] == "skip":
                    continue
                a = lib["assets"].get(it["id"]) or SC.new_asset(lib, it["id"], it["type"], it["name"], **it["fields"])
                try:
                    v = _store_image(p, a, os.path.join(folder, it["file"]), "import", dict(it["provenance"], file=it["file"]))
                    done.append(f"{a['id']} v{v['version']}")
                except ValueError as e:
                    it.update(action="skip", reason=str(e))
            return done

        p, done = await _write(_proj(b), fn)
        return S._ok({"plan": plan, "applied": True, "imported": done})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/library/status")
async def cs_library_status(request):
    b = await S._json(request)
    try:
        def fn(p):
            return SC.set_status(SC.get_asset(_lib(p), b["id"]), b["version"], b["status"], b.get("by", "owner"), b.get("note", ""), _now())
        p, v = await _write(_proj(b), fn)
        return S._ok({"version": v, "asset": _lib(p)["assets"][b["id"]]})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/library/lock")
async def cs_library_lock(request):
    b = await S._json(request)
    try:
        p, a = await _write(_proj(b), lambda p: SC.set_lock(SC.get_asset(_lib(p), b["id"]), bool(b.get("locked", True)), b.get("by", "owner"), _now()))
        return S._ok({"asset": a})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


SCENE_KEYS = ("script_excerpt", "location", "light", "time_of_day", "characters", "objects", "prompt_fields", "notes")


def _scene(p, sid):
    for sc in p.get("scenes") or []:
        if str(sc.get("id")) == str(sid):
            return sc
    raise KeyError(f"scene {sid} not found")


@routes.post("/cs/api/scene/update")
async def cs_scene_update(request):
    b = await S._json(request)
    try:
        def fn(p):
            SC.migrate(p)
            sc = _scene(p, b["scene"])
            for k in SCENE_KEYS:
                if k in (b.get("fields") or {}):
                    v = b["fields"][k]
                    if k == "prompt_fields":
                        sc["prompt_fields"].update({kk: str(vv) for kk, vv in (v or {}).items() if kk in SC.SCENE_V2_DEFAULTS["prompt_fields"]})
                    else:
                        sc[k] = v
            use = (b.get("fields") or {}).get("continuity_use")
            if use is not None:
                if use not in ("none", "reference", "start_frame"):
                    raise ValueError("continuity_use must be none, reference or start_frame")
                sc["continuity"]["use"] = use
            return sc
        p, sc = await _write(_proj(b), fn)
        return S._ok({"scene": sc, "readiness": SC.scene_readiness(sc, p["library"])})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


def _scene_shots(p, sc):
    return [s for s in core.ordered_shots(p) if str(s.get("scene")) == str(sc.get("id"))]


def _ctx(lib):
    return CC.context(lib.get("style_line"), lib.get("locations"), lib.get("lights"), lib.get("negative_rules"))


@routes.post("/cs/api/scene/slots")
async def cs_scene_slots(request):
    """Default slots (place, objects, characters, continuity) or a given order (drag and drop); renumbers. Free."""
    b = await S._json(request)
    try:
        def fn(p):
            lib, sc = _lib(p), _scene(p, b["scene"])
            cat = CC.from_library(lib)
            if b.get("order"):
                known = {r["asset"]: r for r in sc.get("references") or []}
                refs = CC.renumber([known.get(a) or {"asset": a, "role": CC.KIND_OF_ROLE.get(cat.get(a, {}).get("kind"), "prop"), "file": "full"}
                                    for a in b["order"]])
            else:
                plate = SC._plate_for(sc, lib)
                ct = sc["continuity"].get("asset") if sc["continuity"].get("use") == "reference" else None
                chars = [c.get("asset") if isinstance(c, dict) else c for c in sc.get("characters") or []]
                clip = CC.studio_clip(dict(sc, references=[]), (_scene_shots(p, sc) or [{"id": "x"}])[0], lib)
                refs = CC.default_slots([plate] if plate else [], sc.get("objects"), chars, ct, None, clip["character_framings"], cat)
            for r in refs:
                a = lib["assets"].get(r["asset"])
                r["version"] = a and a.get("approved_version")
            sc["references"] = refs
            return refs
        p, refs = await _write(_proj(b), fn)
        n = len(refs)
        warn = ([f"{n} images: above the budget of {CC.BUDGET}"] if CC.BUDGET < n <= CC.MAX_IMAGES else []) + \
               ([f"{n} images: the limit is {CC.MAX_IMAGES}"] if n > CC.MAX_IMAGES else [])
        return S._ok({"references": refs, "warn": warn})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/scene/compile")
async def cs_scene_compile(request):
    """Compile one clip (a shot of the scene) in reference mode. Read-only: shows exactly what would be sent. Free."""
    b = await S._json(request)
    try:
        p = S._load(_proj(b))
        lib, sc = _lib(p), _scene(p, b["scene"])
        shots = _scene_shots(p, sc)
        shot = next((s for s in shots if s["id"].lower() == str(b.get("shot") or "").lower()), shots[0] if shots else None)
        if not shot:
            raise ValueError(f"scene {sc['id']} has no shots")
        if not sc.get("references"):
            raise ValueError("set the scene's reference slots first")
        cat = CC.from_library(lib)
        clip = CC.studio_clip(sc, shot, lib)
        missing = [r["asset"] for r in clip["references"] if r["asset"] not in cat]
        if missing:
            raise ValueError("not in the library: " + ", ".join(missing))
        ctx = _ctx(lib)
        if clip["light"] not in ctx["lights"] and not clip["light_text"]:
            raise ValueError(f"no light sentence for '{clip['light']}': add it to the library's lights or write the scene's lighting field")
        for r in clip["references"]:
            if r["role"] == "location" and cat[r["asset"]].get("location") not in ctx["locations"]:
                raise ValueError(f"no layout sentence for place '{cat[r['asset']].get('location')}' in the library's locations")
        text = shot.get("prompt_override_v2") or CC.compile_prompt(ctx, cat, clip)
        checks = CC.validate(text, clip, cat, first_frame=None)
        return S._ok({"shot": shot["id"], "text": text, "local_text": CC.to_picture_tags(text), "override": bool(shot.get("prompt_override_v2")),
                      "chars": len(text), "images": len(clip["references"]), "checks": checks,
                      "ready": not any(c["level"] == "block" for c in checks), "clip": clip})
    except Exception as e:
        return S._err(e)


def _last_frame(video_abs, out_png):
    import av
    c = av.open(video_abs)
    last = None
    try:
        for f in c.decode(video=0):
            last = f
    finally:
        c.close()
    if last is None:
        raise ValueError("the previous clip has no frames")
    last.to_image().save(out_png)


@routes.post("/cs/api/scene/continuity")
async def cs_scene_continuity(request):
    """Free: the last frame of the previous scene's APPROVED clip becomes the scene's continuity image (approved, from a take)."""
    b = await S._json(request)
    try:
        p0 = S._load(_proj(b))
        SC.migrate(p0)
        sc0 = _scene(p0, b["scene"])
        shot, take = SC.previous_clip(p0, sc0["id"], core.ordered_shots(p0))
        if not take:
            raise ValueError("the scene before this one has no approved clip yet; approve one in Check first")
        tmpd = tempfile.mkdtemp(prefix="cs_ct_")
        png = os.path.join(tmpd, "last.png")
        await S._bg(lambda: _last_frame(core.resolve_path(take["path"], p0), png))
        try:
            def fn(p):
                lib, sc = _lib(p), _scene(p, b["scene"])
                aid = SC.continuity_id(sc["id"])
                a = lib["assets"].get(aid) or SC.new_asset(lib, aid, "continuity", f"End of the scene before scene {sc['id']}")
                SC.update_text(a, {"from_scene": shot.get("scene"), "from_shot": shot["id"], "from_take": take["id"]})
                try:
                    v = _store_image(p, a, png, "take_frame", {"shot": shot["id"], "take": take["id"], "take_path": take["path"], "frame": "last"})
                except ValueError:  # the same frame is already stored
                    v = next(x for x in a["versions"] if x["sha256"] == IM.sha256_file(png))
                if not a.get("locked"):  # a frame of an approved take is a fact, not a design: it is approved as taken
                    SC.set_status(a, v["version"], "approved", "app (approved take)", f"last frame of {shot['id']} {take['id']}", _now())
                sc["continuity"].update(from_scene=shot.get("scene"), from_clip=f"{shot['id']}/{take['id']}", asset=aid)
                if sc["continuity"].get("use") == "none" and b.get("use") in ("reference", "start_frame"):
                    sc["continuity"]["use"] = b["use"]
                return {"asset": a, "version": v, "scene": sc}
            p, r = await _write(_proj(b), fn)
        finally:
            shutil.rmtree(tmpd, ignore_errors=True)
        return S._ok(r)
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)
