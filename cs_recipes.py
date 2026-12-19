"""v2 milestone 4: image RECIPES for the scene library (pure). Each recipe = a prompt from the episode's locked sentences +
the right input images. The consistency rule (plan 8.2): when an approved related image exists, the new one is made
FROM it; a text-only image is offered only when nothing related exists, and is then marked as a new design.

plan() never generates; the server turns a plan into an image-engine op (cs_image.build) behind the typed GENERATE.
"""
try:
    from . import cs_scenes as SC
except ImportError:
    import cs_scenes as SC

GREY = "Plain light-grey background, flat even light, no shadows on the background."
RECIPES = {
    #  id                 asset type    engine step  needs a parent?  label
    "master_plate":    ("plate",     "world", False, "Master plate: the place in its main light, no people"),
    "plate_variant":   ("plate",     "world", True,  "Plate variant: the same place in another light or from another angle"),
    "character_sheet": ("character", "cast",  False, "Character sheet: one figure, full body, plain grey background"),
    "character_state": ("character", "cast",  True,  "Character state: the same character changed (soaked, muddy, new costume)"),
    "face_closeup":    ("character", "cast",  True,  "Face close-up from the character sheet"),
    "object_sheet":    ("object",    "cast",  False, "Object sheet: the object alone on a plain grey background"),
    "object_variant":  ("object",    "cast",  True,  "Object variant: the same object changed (lit, broken, wet)"),
    "keyframe":        ("keyframe",  "frames", True, "Keyframe: plate + characters + objects composed (for first-frame clips)"),
    "edit":            (None,        "fix",   True,  "Edit: change one thing in an approved image and keep the rest"),
}
# recipes that change one thing in the parent: made at the parent's own size, and the unchanged parts pasted back (cs_nodrift)
KEEP_RECIPES = ("plate_variant", "object_variant", "edit")


def fit_size(w, h, max_px=1024 * 1024 * 1.05, step=16):
    """The parent's aspect at <= ~1 MP on the 16 px latent grid (no crop, so nothing shifts)."""
    w, h = int(w or 0), int(h or 0)
    if w <= 0 or h <= 0:
        return None
    k = min(1.0, (max_px / (w * h)) ** 0.5)
    return max(step, round(w * k / step) * step), max(step, round(h * k / step) * step)


def recipes_for(atype):
    return [k for k, v in RECIPES.items() if v[0] in (atype, None)]


def _approved_file(a):
    v = SC.approved(a) if a else None
    return (v["file"], v["version"]) if v else (None, None)


def _approved_size(a):
    v = SC.approved(a) if a else None
    return (v.get("width"), v.get("height")) if v else (None, None)


def related(library, asset):
    """Approved assets this one should be made from: same place for plates; same name stem for characters/objects."""
    out = []
    for o in (library.get("assets") or {}).values():
        if o["id"] == asset["id"] or o.get("type") != asset.get("type") or not SC.approved(o):
            continue
        if asset["type"] == "plate" and o.get("location") and o.get("location") == asset.get("location"):
            out.append(o["id"])
        elif asset["type"] in ("character", "object") and _stem(o["id"]) == _stem(asset["id"]):
            out.append(o["id"])
    return sorted(out)


def _stem(aid):
    """CH_KESARI_SOAKED -> KESARI ; OB_LAMP_LIT -> LAMP (first word after the prefix)."""
    parts = str(aid).split("_")
    return parts[1] if len(parts) > 1 else aid


def plan(recipe, library, asset, parent_id=None, change="", extra_inputs=(), new_design=False):
    """-> {recipe, step, prompt, inputs:[{asset, version, file}], new_design, width, height, warnings}. Raises with a plain reason."""
    if recipe not in RECIPES:
        raise ValueError(f"unknown recipe {recipe}")
    atype, step, needs_parent, _label = RECIPES[recipe]
    if atype and asset["type"] != atype:
        raise ValueError(f"{recipe} makes a {atype}, but {asset['id']} is a {asset['type']}")
    lib_assets = library.get("assets") or {}
    warnings, inputs = [], []
    rel = related(library, asset)
    if needs_parent:
        own = asset["id"] if SC.approved(asset) else None  # a variant can also be made from the asset's own approved image
        parent_id = parent_id or (asset["id"] if recipe == "edit" else (rel[0] if rel else own))
        parent = lib_assets.get(parent_id)
        f, v = _approved_file(parent)
        if not f:
            raise ValueError(f"{recipe} needs an approved parent image ({parent_id or 'none found'}): approve one first")
        inputs.append({"asset": parent_id, "version": v, "file": f})
    elif rel and not new_design:
        raise ValueError(f"{asset['id']} must be made from the approved {', '.join(rel)} so it matches (use a variant/state recipe), "
                         "or choose 'new design' if it really is a different thing")
    for aid in extra_inputs or ():
        f, v = _approved_file(lib_assets.get(aid))
        if not f:
            raise ValueError(f"{aid} has no approved image to use as an input")
        inputs.append({"asset": aid, "version": v, "file": f})
    style = (library.get("style_line") or "").strip()
    W, H = 768, 1344
    change = (change or "").strip().rstrip(".")
    if recipe == "master_plate":
        lay = (library.get("locations") or {}).get(asset.get("location"))
        light = (library.get("lights") or {}).get(asset.get("light"))
        if not lay:
            raise ValueError(f"no layout sentence for place '{asset.get('location')}': add it in Episode sentences")
        prompt = f"An empty place, no people, no animals. {lay[:1].upper() + lay[1:]}. {light or ''} {style} Wide three-quarter view, vertical 9:16."
    elif recipe == "plate_variant":
        light = (library.get("lights") or {}).get(asset.get("light")) or ""
        prompt = (f"The same place as Picture 1; keep every object where it is, same layout, same materials, no people. "
                  f"Change only: {change or 'the light'}. {light} {style}")
    elif recipe in ("character_sheet", "character_state", "face_closeup"):
        d = (asset.get("descriptions") or {})
        full = d.get("FULL") or ""
        if recipe == "character_sheet":
            if not full:
                raise ValueError(f"{asset['id']} needs its FULL description sentence first")
            prompt = f"One figure only, full body, neutral standing pose, facing the viewer: {full}. {GREY} {style}"
        elif recipe == "character_state":
            if not change:
                raise ValueError("say what changes (for example: soaked by rain, hair dripping)")
            prompt = (f"The same character as Picture 1: same face, same {'fur' if 'fur' in full else 'hair'}, same proportions and costume. "
                      f"Change only: {change}. One figure, full body, neutral pose. {GREY} {style}")
        else:
            W, H = 1024, 1024
            prompt = f"Close-up of the face of the character in Picture 1, the same face exactly, looking at the viewer. {GREY} {style}"
    elif recipe in ("object_sheet", "object_variant"):
        desc = asset.get("description") or ""
        if recipe == "object_sheet":
            if not desc:
                raise ValueError(f"{asset['id']} needs its description sentence first")
            W, H = 1024, 1024
            prompt = f"{desc[:1].upper() + desc[1:]}, alone, centred, nothing else in the picture. {GREY} {style}"
        else:
            if not change:
                raise ValueError("say what changes")
            W, H = 1024, 1024
            prompt = f"The same object as Picture 1, same shape, material and size. Change only: {change}. {GREY} {style}"
    elif recipe == "keyframe":
        prompt = (f"Put the characters and objects of the other pictures into the place in Picture 1, keeping the place exactly as it is. "
                  f"{change or ''} {style} Vertical 9:16.")
    else:  # edit
        if not change:
            raise ValueError("say the one thing to change")
        prompt = f"Edit Picture 1: {change}. Keep everything else exactly as it is."
    keep = recipe in KEEP_RECIPES and bool(inputs)
    if keep:
        fs = fit_size(*_approved_size(lib_assets.get(inputs[0]["asset"])))
        if fs:
            W, H = fs
    if not needs_parent and not rel:
        warnings.append("new design: nothing approved is related yet, so this image sets the look the next ones must follow")
    return {"recipe": recipe, "step": step, "prompt": " ".join(prompt.split()), "inputs": inputs, "new_design": not needs_parent,
            "width": W, "height": H, "keep_unchanged": keep, "warnings": warnings}


def pick_engine(engines, step, n_inputs):
    """First usable engine offered for the step that accepts this many inputs (text-only needs a non-edit engine)."""
    for e in engines:
        if step not in (e.get("steps") or []) or not e.get("usable"):
            continue
        if n_inputs == 0 and e.get("family") in ("qwen_edit", "mage_edit"):
            continue
        if n_inputs > int(e.get("max_refs") or 0) and n_inputs:
            continue
        return e["id"]
    return None
