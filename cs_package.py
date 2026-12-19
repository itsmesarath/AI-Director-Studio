"""v2 milestone 7 (pure): director packages (schema director-package/1) in and out of a Studio project.

Import: library text (style, rules, places, lights), assets by id (an approved image already in the library is kept;
only text is updated), every package clip becomes one Studio shot (one generation) with its own references, cuts,
light and sound, grouped into scenes by block + place + light. Each clip's prompt is recompiled through the Studio path
and compared with the package's compiled_prompt. Re-import keeps takes, approvals and manual prompt overrides and
flags clips whose shots changed. Nothing here writes files; the server copies images and saves after a preview.
"""
import copy
import os
import re

try:
    from . import cs_scenes as SC
    from . import cs_compile as CC
except ImportError:
    import cs_scenes as SC
    import cs_compile as CC

SCHEMA = "director-package/1"
ROLE = {"location": "location", "character": "character", "prop": "prop"}
TYPE_OF_GROUP = {"plates": "plate", "characters": "character", "props": "object"}
IMG = (".png", ".jpg", ".jpeg", ".webp")


def validate(pkg):
    if not isinstance(pkg, dict):
        raise ValueError("not a director package (expected a JSON object)")
    if pkg.get("schema") != SCHEMA:
        raise ValueError(f"unknown package schema '{pkg.get('schema')}': this Studio reads {SCHEMA} only")
    for k in ("assets", "clips", "locations", "lights"):
        if k not in pkg:
            raise ValueError(f"the package has no '{k}'")
    return pkg


def lib_id(group, pid):
    """Package ids map 1:1, except props: PR_LAMP -> OB_LAMP (the Studio calls them objects)."""
    return ("OB_" + pid[3:]) if group == "props" and pid.startswith("PR_") else pid


def find_image(pkg_dir, rel, source_id, listing):
    """The package's own path if it exists, else an exported image named after its source id (P04 -> images/plates/P04_*.png).
    listing: list of relative file paths under pkg_dir. Returns a relative path or None."""
    if rel and rel.replace("\\", "/") in listing:
        return rel.replace("\\", "/")
    if source_id:
        for f in listing:
            b = os.path.basename(f)
            stem, ext = os.path.splitext(b)
            if ext.lower() in IMG and (stem == source_id or stem.startswith(source_id + "_")):
                return f
    return None


def _scene_key(clip, pkg):
    first = next((r["asset"] for r in clip["references"] if r["role"] == "location"), "")
    loc = (pkg["assets"]["plates"].get(first) or {}).get("location", "")
    return f"{clip.get('block', '')}|{loc}|{clip.get('light', '')}", loc


def plan(pkg, project, pkg_dir_listing=()):
    """-> {library_text, assets:[...], scenes:[...], shots:[...], report}. Pure: compares with the project, changes nothing."""
    validate(pkg)
    lib = copy.deepcopy(project.get("library") or SC.LIBRARY_DEFAULTS)
    lib.setdefault("assets", {})
    shots_by_clip = {s.get("package_clip"): s for s in project.get("shots") or [] if s.get("package_clip")}
    rules = pkg.get("rules") or {}
    rep = {"clips_new": [], "clips_updated": [], "takes_maybe_stale": [], "assets_matched": [], "assets_new": [], "images_found": [],
           "images_missing": [], "rule_breaks": [], "prompt_diffs": [], "runtime_s": 0}
    assets = []
    for group, items in pkg["assets"].items():
        t = TYPE_OF_GROUP.get(group)
        if not t:
            continue
        for pid, a in items.items():
            aid = lib_id(group, pid)
            have = lib["assets"].get(aid)
            rel = a.get("file") or (a.get("files") or {}).get("full")
            img = find_image("", rel, a.get("source_image"), list(pkg_dir_listing))
            face = (a.get("files") or {}).get("face")
            face = face if face and face.replace("\\", "/") in pkg_dir_listing else None
            fields = {"name": a.get("name")}
            if t == "plate":
                fields.update(location=a.get("location"), light=a.get("light"))
            elif t == "character":
                fields.update(state=a.get("state", ""), descriptions=a.get("descriptions") or {})
            else:
                fields.update(description=a.get("description", ""))
            keep = bool(have and SC.approved(have))
            assets.append({"id": aid, "package_id": pid, "type": t, "fields": fields, "package_status": a.get("status"), "image": img, "face": face,
                           "keep_image": keep, "exists": bool(have)})
            (rep["assets_matched"] if have else rep["assets_new"]).append(aid)
            if img and not keep:
                rep["images_found"].append(f"{aid}: {img}")
            elif not img and not keep:
                rep["images_missing"].append(f"{aid} ({a.get('status')}, source {a.get('source_image') or '-'})")
    # the catalog the Studio compiler will see after import (approved images count as approved)
    sim = copy.deepcopy(lib)
    sim.update(style_line=pkg.get("style_line", ""), negative_rules=pkg.get("negative_rules", ""), locations=dict(pkg["locations"]), lights=dict(pkg["lights"]))
    for a in assets:
        x = sim["assets"].get(a["id"]) or {"id": a["id"], "type": a["type"], "versions": [], "status": "to_generate", "approved_version": None, "locked": False, "notes": []}
        x.update({k: v for k, v in a["fields"].items() if v is not None})
        if not SC.approved(x):
            x["versions"] = [{"version": 1, "status": "approved", "file": "x"}]
            x["approved_version"] = 1
        sim["assets"][a["id"]] = x
    cat = CC.from_library(sim)
    ctx = CC.context(sim["style_line"], sim["locations"], sim["lights"], sim["negative_rules"])
    # A new scene starts whenever block, place or light changes, so scene order = clip order even when the episode
    # cross-cuts (forest, shore, forest). The same place can then appear in several scenes; they share its images.
    scenes, order, prev, seen = {}, 0, None, {}
    shots = []
    lo, hi = (rules.get("clip_length_s") or [4, 15])[:2]
    for clip in pkg["clips"]:
        base, loc = _scene_key(clip, pkg)
        if base != prev:
            seen[base] = seen.get(base, 0) + 1
            prev = base
            key = f"{base}#{seen[base]}"
            scenes[key] = {"package_key": key, "title": f"Block {clip.get('block', '')} · {loc}" + (f" ({seen[base]})" if seen[base] > 1 else ""),
                           "location": loc, "light": clip.get("light", ""), "clips": []}
        scenes[key]["clips"].append(clip["id"])
        order += 1
        refs = [{"slot": r["slot"], "asset": lib_id("props" if r["role"] == "prop" else "x", r["asset"]), "role": ROLE.get(r["role"], r["role"]),
                 "file": "full"} for r in clip["references"]]
        cuts = [{"start": s["start"], "end": s["end"], "framing": s["framing"], "camera": s["camera"], "action": s["action"],
                 "plate": s.get("plate"), "function": s.get("function", "")} for s in clip["shots"]]
        shot = {"id": clip["id"], "package_clip": clip["id"], "order": order, "title": (clip.get("ends_on") or clip["id"])[:60],
                "length_s": float(clip["duration"]), "mode": clip.get("mode") or rules.get("default_mode", "reference"),
                "references": refs, "character_framings": dict(clip.get("character_framings") or {}), "cuts": cuts,
                "light_key": clip.get("light", ""), "sfx_text": clip.get("sfx", ""), "narration": list(clip.get("narration") or []),
                "music_note": clip.get("music", ""), "ends_on": clip.get("ends_on", ""), "fallback_start_frame": clip.get("fallback_start_frame"),
                "action": " ".join(s["action"] for s in clip["shots"])[:600]}
        text = CC.compile_prompt(ctx, cat, CC.studio_clip({}, shot, sim))  # the same path the Studio uses for a dry run / queue
        if clip.get("compiled_prompt") and text != clip["compiled_prompt"]:
            rep["prompt_diffs"].append(clip["id"])
        shot["package_prompt_matches"] = text == clip.get("compiled_prompt")
        old = shots_by_clip.get(clip["id"])
        if old:
            rep["clips_updated"].append(clip["id"])
            if (old.get("cuts") or []) != cuts and (old.get("takes") or []):
                rep["takes_maybe_stale"].append(clip["id"])
        else:
            rep["clips_new"].append(clip["id"])
        if not (lo <= float(clip["duration"]) <= hi):
            rep["rule_breaks"].append(f"{clip['id']}: {clip['duration']} s is outside {lo}-{hi} s")
        if len(refs) > int(rules.get("max_reference_images") or 9):
            rep["rule_breaks"].append(f"{clip['id']}: {len(refs)} images, more than {rules.get('max_reference_images')}")
        if rules.get("dialogue") == "none" and clip.get("dialogue"):
            rep["rule_breaks"].append(f"{clip['id']}: has dialogue but the package rule is no dialogue")
        rep["runtime_s"] += float(clip["duration"])
        shots.append(shot)
    rep["runtime_s"] = round(rep["runtime_s"], 1)
    return {"library_text": {k: sim[k] for k in ("style_line", "negative_rules", "locations", "lights")}, "assets": assets,
            "scenes": list(scenes.values()), "shots": shots, "report": rep, "package": {k: pkg.get(k) for k in ("project", "episode", "version", "title")}}


def apply(project, pl):
    """Write a plan into the project (in memory). Keeps takes, approved_take and manual overrides of existing shots."""
    SC.migrate(project)
    lib = project["library"]
    t = pl["library_text"]
    lib["style_line"], lib["negative_rules"] = t["style_line"], t["negative_rules"]
    lib["locations"].update(t["locations"])
    lib["lights"].update(t["lights"])
    for a in pl["assets"]:
        x = lib["assets"].get(a["id"]) or SC.new_asset(lib, a["id"], a["type"], a["fields"].get("name"))
        SC.update_text(x, a["fields"])
        x["package_id"], x["package_status"] = a["package_id"], a["package_status"]
    scenes = project.setdefault("scenes", [])
    by_key = {s.get("package_key"): s for s in scenes if s.get("package_key")}
    next_id = max([int(s["id"]) for s in scenes if str(s.get("id")).isdigit()] or [0]) + 1
    sid_of = {}
    for sc in pl["scenes"]:
        cur = by_key.get(sc["package_key"])
        if not cur:
            cur = {"id": next_id, "package_key": sc["package_key"]}
            next_id += 1
            scenes.append(cur)
        cur.update(title=cur.get("title") or sc["title"], location=sc["location"], light=sc["light"])
        for cid in sc["clips"]:
            sid_of[cid] = cur["id"]
    SC.migrate(project)
    shots = project.setdefault("shots", [])
    by_clip = {s.get("package_clip"): s for s in shots if s.get("package_clip")}
    keep = ("takes", "approved_take", "prompt_override_v2", "status", "seed", "start_frame", "end_frame")
    for s in pl["shots"]:
        old = by_clip.get(s["package_clip"])
        if old:
            stale = (old.get("cuts") or []) != s["cuts"] and bool(old.get("takes"))
            saved = {k: old[k] for k in keep if k in old}
            old.clear()
            old.update(s, **saved)
            old["scene"] = sid_of[s["package_clip"]]
            old["takes_maybe_stale"] = stale
        else:
            shots.append(dict(s, scene=sid_of[s["package_clip"]], takes=[], approved_take=None, status="planned (director package)", seed=1))
    used = {s["package_key"] for s in pl["scenes"]}  # scenes an older import made that the package no longer has, if empty
    project["scenes"] = scenes = [sc for sc in scenes if not sc.get("package_key") or sc["package_key"] in used
                                  or any(s.get("scene") == sc["id"] for s in shots)]
    order_of = {sc["package_key"]: i for i, sc in enumerate(pl["scenes"])}  # package scenes in clip order, others first
    scenes.sort(key=lambda sc: (1, order_of[sc["package_key"]]) if sc.get("package_key") in order_of else (0, 0))
    ids = [sc["id"] for sc in scenes]
    if ids != sorted(ids):  # the film is ordered by scene id: renumber so a scene added mid-episode lands in its place
        remap = {old: i + 1 for i, old in enumerate(ids)}
        for sc in scenes:
            sc["id"] = remap[sc["id"]]
            ct = sc.get("continuity") or {}
            if ct.get("from_scene") in remap:
                ct["from_scene"] = remap[ct["from_scene"]]
        for s in shots:
            if s.get("scene") in remap:
                s["scene"] = remap[s["scene"]]
    for sc in scenes:  # scene-level characters / objects / default references from its first clip
        mine = [s for s in shots if s.get("scene") == sc["id"] and s.get("package_clip")]
        if mine:
            refs = mine[0].get("references") or []
            sc["references"] = copy.deepcopy(refs)
            sc["characters"] = [{"asset": r["asset"]} for r in refs if r["role"] == "character"]
            sc["objects"] = [r["asset"] for r in refs if r["role"] == "prop"]
    return project


# ---------------------------------------------------------------- export for the director
def status(project):
    clips, assets = [], {}
    for s in sorted(project.get("shots") or [], key=lambda x: x.get("order") or 0):
        t = next((t for t in s.get("takes") or [] if t.get("id") == s.get("approved_take")), None)
        clips.append({"id": s.get("package_clip") or s["id"], "studio_shot": s["id"], "mode_used": (t or {}).get("mode") or s.get("mode"),
                      "approved_take": {"file": t.get("path"), "seed": (t.get("settings") or {}).get("seed"), "quality": t.get("quality"),
                                        "model": t.get("model"), "settings": t.get("settings")} if t else None,
                      "rating": (t or {}).get("rating"), "notes": (t or {}).get("note") or (t or {}).get("notes"),
                      "takes": len(s.get("takes") or []), "takes_maybe_stale": bool(s.get("takes_maybe_stale"))})
    for aid, a in ((project.get("library") or {}).get("assets") or {}).items():
        v = SC.approved(a)
        assets[a.get("package_id") or aid] = {"studio_id": aid, "status": a.get("status"), "file": v and v.get("file"), "version": v and v.get("version"),
                                              "locked": a.get("locked")}
    return {"schema": "director-status/1", "title": project.get("title"), "clips": clips, "assets": assets}


def narration_rows(project):
    """[(clip id, start time in the episode, line)] in order; start time is the sum of the clip lengths before it."""
    rows, t = [], 0.0
    for s in sorted(project.get("shots") or [], key=lambda x: x.get("order") or 0):
        for line in s.get("narration") or []:
            rows.append((s.get("package_clip") or s["id"], round(t, 2), line))
        t += float(s.get("length_s") or 0)
    return rows


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(s or "episode")).strip("_") or "episode"
