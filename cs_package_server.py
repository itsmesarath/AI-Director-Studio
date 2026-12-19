"""v2 milestone 7 routes: director packages.

/cs/api/package/import  POST {path, apply, trust_approval}  preview (report) or apply (backup first)
/cs/api/package/export  POST {}                             <episode>.status.json + <episode>.narration.csv for the director
Images are found next to the package (its own paths, else exported files named after the source id, e.g. P04_*.png) and
copied into the versioned store; an image already approved in the library is never replaced. Zero cost.
"""
import csv
import io
import json
import os

from . import cs_server as S
from . import cs_core as core
from . import cs_package as PK
from . import cs_scenes as SC
from .cs_scenes_server import _proj, _write, _store_image

routes = S.routes
MAX_PKG = 8 * 1024 * 1024


def _listing(d, cap=5000):
    out = []
    for root, _dirs, files in os.walk(d):
        for f in files:
            if f.lower().endswith(PK.IMG):
                out.append(os.path.relpath(os.path.join(root, f), d).replace("\\", "/"))
                if len(out) >= cap:
                    return out
    return out


def _read(path):
    path = os.path.abspath(str(path or ""))
    if not path.lower().endswith(".json") or not os.path.isfile(path):
        raise ValueError(f"not a package file: {path}")
    if os.path.getsize(path) > MAX_PKG:
        raise ValueError("the package is larger than 8 MB")
    with open(path, encoding="utf-8") as f:
        return PK.validate(json.load(f)), os.path.dirname(path)


@routes.post("/cs/api/package/import")
async def cs_package_import(request):
    b = await S._json(request)
    try:
        name = _proj(b)
        pkg, d = _read(b.get("path"))
        listing = await S._bg(lambda: _listing(d))
        p = S._load(name)
        pl = PK.plan(pkg, p, listing)
        summary = {"package": pl["package"], "report": pl["report"], "scenes": [{"title": s["title"], "clips": s["clips"]} for s in pl["scenes"]],
                   "assets": len(pl["assets"]), "clips": len(pl["shots"])}
        if not b.get("apply"):
            return S._ok({"preview": summary})
        trust = b.get("trust_approval", True)

        def fn(p):
            PK.apply(p, pl)
            lib, done = p["library"], []
            for a in pl["assets"]:
                x = lib["assets"][a["id"]]
                if a["keep_image"] or SC.approved(x) or not a["image"]:
                    continue
                try:
                    v = _store_image(p, x, os.path.join(d, a["image"]), "import", {"package": pl["package"], "file": a["image"], "package_status": a["package_status"]})
                except ValueError:
                    continue  # the same image is already stored
                if trust and a["package_status"] == "approved":
                    try:
                        SC.set_status(x, v["version"], "approved", "director package", "approved in the director package")
                    except (ValueError, PermissionError):
                        pass  # breaks an image rule or the asset is locked: stays a draft
                done.append(f"{a['id']} v{v['version']}")
            core.log_event(p, f"PACKAGE imported {pl['package']} ({len(pl['shots'])} clips, {len(done)} images) - owner applied")
            return done
        p, done = await _write(name, fn)
        return S._ok({"applied": True, "images_imported": done, **summary})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/package/export")
async def cs_package_export(request):
    b = await S._json(request)
    try:
        p = S._load(_proj(b))
        base = PK.safe_name(p.get("title"))
        d = S._out_dir(p, "director")
        st_path, nr_path = os.path.join(d, base + ".status.json"), os.path.join(d, base + ".narration.csv")
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump(PK.status(p), f, indent=1, ensure_ascii=False)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["clip", "start_s", "line"])
        rows = PK.narration_rows(p)
        w.writerows(rows)
        with open(nr_path, "w", encoding="utf-8", newline="") as f:
            f.write(buf.getvalue())
        return S._ok({"status": S._to_token(st_path), "narration": S._to_token(nr_path), "lines": len(rows), "dir": d})
    except Exception as e:
        return S._err(e)
