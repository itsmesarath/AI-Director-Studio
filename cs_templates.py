"""Templates gallery (v3): scene shapes and starter outlines as small JSON files.

Pack templates live in templates/; your own go in user/default/continuity_studio/templates/.
Applying a template only adds Outline scenes with ?Name placeholders (the app does it in memory,
so Undo works). Nothing is generated.
"""
import copy
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REQUIRED = {"id", "label", "kind"}


def _load_dir(d, source):
    out = []
    if not d or not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                t = json.load(f)
            if not REQUIRED <= set(t) or t["kind"] not in ("scene", "outline"):
                continue
            t["source"] = source
            out.append(t)
        except Exception:
            continue
    return out


def list_templates(user_dir=None):
    pack = _load_dir(os.path.join(HERE, "templates"), "pack")
    mine = _load_dir(user_dir, "yours")
    ids = {t["id"] for t in pack}
    return pack + [t for t in mine if t["id"] not in ids]


def _fill(text, names):
    return re.sub(r"\{(A|B|place)\}", lambda m: names.get(m.group(1), m.group(0)), text or "")


def instantiate(t, start_id, cast_names=None, place=None, place_label=None):
    """Outline scenes for a template. cast_names maps template placeholders (?Hero) to your names."""
    cast_names = cast_names or {}
    cast_labels = {}  # cast id -> display name, when a slot is bound to an existing Cast card
    if isinstance(cast_names.get("_labels"), dict):
        cast_labels = cast_names.pop("_labels")
    t = copy.deepcopy(t)
    scenes = t.get("scenes") if t["kind"] == "outline" else [t]
    out = []
    sid = int(start_id)
    for sc in scenes:
        needs = sc.get("needs") or {"cast": [], "location": ""}
        rename = {r: (cast_names.get(r) or r) for r in needs.get("cast", [])}
        rename = {k: (v if v.startswith("?") or v in cast_labels else "?" + v) for k, v in rename.items()}
        loc = needs.get("location") or ""
        if place:
            loc = place
        cast = [rename[r] for r in needs.get("cast", [])]
        label = lambda r: (cast_labels.get(r) or r.lstrip("?"))
        names = {"A": label(cast[0]) if cast else "the hero", "B": label(cast[1]) if len(cast) > 1 else "the other",
                 "place": "the " + (place_label or loc.lstrip("?")).lower() if loc else "the place"}
        blocking = {rename.get(k, k): v for k, v in (sc.get("blocking") or {}).items()}
        out.append({"id": sid, "slug": sc.get("slug") or "", "title": _fill(sc.get("idea") or t.get("label"), names)[:60],
                    "idea": _fill(sc.get("idea") or "", names), "target_s": sc.get("target_s") or t.get("target_s"),
                    "needs": {"cast": cast, "location": loc}, "blocking": blocking, "look_at": "",
                    "plan_with": sc.get("coverage") or t.get("coverage") or "", "template": t["id"]})
        sid += 1
    return {"scenes": out, "logline": t.get("logline", ""), "lens_profile": t.get("lens_profile")}
