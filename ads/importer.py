"""Bring an old Continuity Studio project (continuity_studio/1 with a v2 scene library) into a new project folder.

Copy only: the old file is opened for reading and nothing in or beside it is changed. Pictures are copied into the new
project's media folder; a picture whose file cannot be found is reported and left out, never invented. A project name
that already exists is refused, so an import can never write over work. One odd entry in the old file (a picture
recorded twice, an id used twice, an entry without an id) is left out and reported; it does not stop the import. An id
that could lead out of the project's folder is refused before anything is written.
"""
import datetime as _dt
import hashlib
import json
import os

from . import cut as CUT
from . import project as PR
from . import shotcheck as SC

KIND_OF = {"plate": "place", "character": "person", "object": "object"}
ROLE_OF = {"location": "place", "character": "person", "prop": "object", "object": "object"}


MARK = "project.importing.json"  # in a folder that is being imported into: it is not a project until project.json is there
ID_MAX = 120


def _odd_id(i):
    """Why an id from the old file cannot be used in a path, or "". The Studio's own ids are letters, numbers and _."""
    s = str(i)
    if any(c in s for c in "/\\:") or ".." in s or any(ord(c) < 32 for c in s):
        return "it holds a slash, a colon, two dots or a control character"
    return f"it is over {ID_MAX} characters" if len(s) > ID_MAX else ""


def _note(d, **fields):
    with open(os.path.join(d, MARK), "w", encoding="utf-8") as f:
        json.dump(dict(fields, at=_dt.datetime.now().isoformat(timespec="seconds")), f, ensure_ascii=False, indent=1)


def import_old(old_path, root, name, resolve):
    """resolve(token) -> a readable file path, or None. Returns a report: counts, files copied, items whose files are missing.
    The new folder is a project only once everything is in it: until then its manifest is not written, so an import that
    stops half way leaves no empty film in the list and does not hold the name. Its folder is kept and set aside under
    another name when the same name is imported again."""
    d = PR.folder(root, name)
    if PR.exists(root, name) or (os.path.exists(d) and not os.path.isfile(os.path.join(d, MARK))):
        raise FileExistsError(f"a project called {name} already exists; choose another name")
    with open(old_path, "rb") as f:
        raw = f.read()
    old = json.loads(raw.decode("utf-8"))
    lib = old.get("library") or {}
    # ids from the old file become folder and file names: one that could lead out of the project is refused before anything is written
    for what, i in [("asset", a.get("id")) for a in (lib.get("assets") or {}).values()] + [("shot", s.get("id")) for s in old.get("shots") or []]:
        if i is not None and _odd_id(i):
            raise ValueError(f"The {what} id {str(i)[:60]!r} in {os.path.basename(old_path)} cannot be used: {_odd_id(i)}. Nothing was imported.")
    aside = None
    if os.path.exists(d):  # an earlier import under this name stopped half way: its folder is kept under another name
        aside, k = f"{name} failed {_dt.datetime.now():%Y%m%d_%H%M%S}", 2
        while os.path.exists(os.path.join(root, aside)):
            aside, k = f"{name} failed {_dt.datetime.now():%Y%m%d_%H%M%S} {k}", k + 1
        os.rename(d, os.path.join(root, aside))
    os.makedirs(os.path.join(d, "media"))
    _note(d, importing=name, file=os.path.basename(old_path))
    try:
        rep = _build(old, raw, old_path, root, name, resolve)
    except Exception as e:
        why = (str(e.args[0]) if isinstance(e, KeyError) and e.args else str(e)).strip().rstrip(".") or type(e).__name__
        try:
            _note(d, importing=name, file=os.path.basename(old_path), failed=why)
        except OSError:
            pass  # the first note is still there: the folder is known as a stopped import either way
        raise RuntimeError(f"The import of {os.path.basename(old_path)} stopped: {why}. {name} was not made. What was copied so far is kept in its folder, "
                           "which is set aside under another name when you import under this name again.") from e
    os.remove(os.path.join(d, MARK))  # the note this import wrote a moment ago: project.json is there now
    if aside:
        rep["set_aside"] = aside
    return rep


def _build(old, raw, old_path, root, name, resolve):
    lib = old.get("library") or {}
    p = PR.new(name, title=old.get("title") or name, aspect=old.get("aspect") or "9:16", fps=old.get("fps") or 24)
    p["imported_from"] = {"file": os.path.basename(old_path), "sha256": hashlib.sha256(raw).hexdigest(), "schema": old.get("schema"),
                          "at": _dt.datetime.now().isoformat(timespec="seconds")}
    p["text"] = {"style": lib.get("style_line") or old.get("style_line") or "", "places": dict(lib.get("locations") or {}),
                 "lights": dict(lib.get("lights") or {})}
    p["legacy"] = {"negative_rules": lib.get("negative_rules") or "", "skipped_assets": [], "skipped_references": []}
    rep = {"name": name, "scenes": 0, "shots": 0, "items": 0, "files_copied": 0, "files_missing": [], "skipped": [], "notes": []}

    for a in (lib.get("assets") or {}).values():
        kind = KIND_OF.get(a.get("type"))
        if not kind:
            p["legacy"]["skipped_assets"].append(a)
            rep["skipped"].append(f"{a.get('id')} ({a.get('type')})")
            continue
        if not a.get("id") or a["id"] in p["library"]:  # one odd entry is left out and said; it does not stop the import
            p["legacy"]["skipped_assets"].append(a)
            rep["skipped"].append(f"{a['id']} (a second asset with that id)" if a.get("id") else f"an asset without an id ({a.get('name') or a.get('type')})")
            continue
        it = PR.add_item(p, a["id"], kind, a.get("name") or a["id"], description=a.get("description") or "",
                         descriptions=dict(a.get("descriptions") or {}), place=a.get("location") or "", light=a.get("light") or "",
                         state=a.get("state") or "", notes=list(a.get("notes") or []))
        for v in a.get("versions") or []:
            src = resolve(v.get("file"))
            status = v.get("status") if v.get("status") in ("approved", "draft", "rejected") else "draft"
            prov = dict(v.get("provenance") or {}, imported_from=v.get("file"), old_source=v.get("source"))
            if src and os.path.isfile(src):
                notes = list(v.get("notes") or [])
                sha = PR.sha256_file(src)
                same = next((o for o in it["versions"] if o.get("file") and o.get("sha256") == sha), None)
                if same:  # the old file recorded one picture twice: it is copied once
                    rep["skipped"].append(f"version {v.get('version')} of {a['id']} (the same picture as version {same['n']})")
                    continue
                if sha != v.get("sha256"):
                    notes.insert(0, f"sha256_differs_from_record: the file found is not the one recorded ({str(v.get('sha256'))[:12]})")
                PR.add_version(root, p, a["id"], src, source="import", provenance=prov, checks=v.get("checks"), n=v.get("version"),
                               status="draft", notes=notes)
                rep["files_copied"] += 1
            else:
                it["versions"].append({"n": int(v.get("version") or len(it["versions"]) + 1), "file": None, "missing_file": v.get("file"),
                                       "sha256": v.get("sha256"), "width": v.get("width"), "height": v.get("height"), "source": "import",
                                       "status": status, "provenance": prov, "checks": list(v.get("checks") or []), "notes": list(v.get("notes") or [])})
                if a["id"] not in rep["files_missing"]:
                    rep["files_missing"].append(a["id"])
        ap = a.get("approved_version")
        if ap and any(v["n"] == ap and v.get("file") for v in it["versions"]):
            PR.approve(p, a["id"], ap)
        elif ap:
            it["approved"] = ap  # recorded, but it does not count until its file is found
        it["locked"] = bool(a.get("locked")) and it.get("approved") is not None
        rep["items"] += 1

    scene_refs = {}
    for sc in old.get("scenes") or []:
        if sc.get("id") is None or str(sc["id"]) in scene_refs:
            rep["skipped"].append(f"scene {sc['id']} (a second scene with that number)" if sc.get("id") is not None else "a scene without a number")
            continue
        PR.add_scene(p, sc["id"], title=sc.get("title") or "", place=sc.get("location") or "", light=sc.get("light") or "",
                     lines=sc.get("script_excerpt") or "", notes=sc.get("notes") or "", locked=bool(sc.get("locked")),
                     fields=dict(sc.get("prompt_fields") or {}))
        scene_refs[str(sc["id"])] = sc.get("references") or []
        rep["scenes"] += 1

    for s in sorted(old.get("shots") or [], key=lambda x: (x.get("order") or 0)):
        if not s.get("id") or s["id"] in p["shots"]:
            rep["skipped"].append(f"shot {s['id']} (a second shot with that id)" if s.get("id") else "a shot without an id")
            continue
        scene = str(s.get("scene")) if s.get("scene") is not None else "0"
        if not any(x["id"] == scene for x in p["scenes"]):
            PR.add_scene(p, scene, title="Unsorted")
        uses = []
        for r in sorted(s.get("references") or scene_refs.get(scene) or [], key=lambda x: x.get("slot") or 0):
            role = ROLE_OF.get(r.get("role"))
            if role and r.get("asset") in p["library"]:
                uses.append({"item": r["asset"], "role": role, "job": ""})
            else:
                p["legacy"]["skipped_references"].append({"shot": s["id"], **r})
        PR.add_shot(p, s["id"], scene, title=s.get("title") or "", action=s.get("action") or "", length_s=float(s.get("length_s") or 5),
                    mode=s.get("mode") or "reference", cuts=[dict(c) for c in s.get("cuts") or []], uses=uses,
                    framings=dict(s.get("character_framings") or {}), light=s.get("light_key") or "", sound=s.get("sfx_text") or "",
                    narration=list(s.get("narration") or []), music=s.get("music_note") or "", ends_on=s.get("ends_on") or "",
                    seed=s.get("seed"), join="cut")
        sh = p["shots"][s["id"]]
        # the old app's words are not a person's typing here: H3's labels are taken out and said, and a sound or music over
        # what a shot holds is cut to its last whole sentence that fits, and said, so the first Save of the shot is not
        # refused (Phase 2, step 1). The old project is only read: it keeps them whole.
        SC.tidy_writer(sh, s["id"], rep["notes"], "the old project")
        for k in ("sound", "music"):
            kept, lost = SC.fit(sh.get(k), PR.SOUND_CHARS)
            if lost:
                rep["notes"].append(f"{s['id']}: its {k} was {len(' '.join(str(sh.get(k) or '').split()))} characters and a shot holds {PR.SOUND_CHARS}; "
                                    f"it is cut to its last whole sentence that fits (the old project keeps it whole). Left out: \"{' '.join(lost.split()[:12])}...\"")
                sh[k] = kept
        for t in s.get("takes") or []:  # old takes carry no record of what they were made from, and no latent
            src = resolve(t.get("path"))
            if src and os.path.isfile(src):
                nt = PR.add_take(root, p, s["id"], src, inputs=None, seed=t.get("seed"), provenance={"imported_from": t.get("path"), "old_id": t.get("id")})
                # what the file really holds, as for a clip made here (shotruns.collect_clip): the Cut trims by it, and
                # a clip without sound gets silence in the export. A read with ffmpeg; without ffmpeg it stays unknown.
                facts = CUT.probe(src) if str(src).lower().endswith(CUT.VIDEO_EXT) else None
                if facts:
                    nt.update(facts)
                if s.get("approved_take") == t.get("id"):
                    PR.keep_take(p, s["id"], nt["n"])
                rep["files_copied"] += 1
            else:
                rep["skipped"].append(f"take {t.get('id')} of {s['id']} (file not found)")
        sh["legacy"] = {k: s[k] for k in ("package_clip", "fallback_start_frame", "status") if k in s}
        rep["shots"] += 1

    if rep["notes"]:  # what the import changed in the words is kept with the new project, not only said for a moment on the page
        p["legacy"]["import_notes"] = list(rep["notes"])
    PR.save(root, p)
    return rep
