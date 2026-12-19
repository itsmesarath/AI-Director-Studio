"""v2 milestone 1: scene fields and the per-episode image LIBRARY (place -> objects -> characters), pure logic.

Plan: docs/STUDIO_SCENE_REFERENCE_PROMPT_v2.md. Each scene is one place at one time and owns its reference images.
Images live in project["library"]["assets"][<id>] as versioned records: a new version never replaces an old one,
only an explicit approve/reject changes a status, and a LOCKED asset keeps its approved version until it is unlocked.
Consistency rule (consistent-environments skill): new images are made FROM approved ones, so every version records
the asset versions it was made from (provenance.inputs).

migrate() is additive (never removes or renames a key, never changes a value). Files are written by the server.
"""
import copy
import re

ASSET_TYPES = ("plate", "object", "character", "continuity", "keyframe", "style")
STATUSES = ("to_generate", "draft", "approved", "rejected")
SOURCES = ("studio_local", "studio_api", "upload", "import", "take_frame")
ROLE_OF = {"plate": "location", "object": "prop", "character": "character", "continuity": "continuity", "style": "style", "keyframe": "keyframe"}
PREFIX = {"plate": "PL_", "object": "OB_", "character": "CH_", "continuity": "CT_", "keyframe": "KF_", "style": "ST_"}
FRAMINGS = ("FULL", "CLOSE", "WIDE", "HANDS", "SKY")  # SKY: a figure seen in the sky (director packages use it)
ID_RE = re.compile(r"[A-Z][A-Z0-9_]{1,63}")

LIBRARY_DEFAULTS = {"assets": {}, "style_line": "", "locations": {}, "lights": {}, "negative_rules": ""}
SCENE_V2_DEFAULTS = {
    "script_excerpt": "", "location": "", "light": "", "time_of_day": "",
    "characters": [],          # [{"asset": "CH_ANJANA", "state": "dry"}]
    "objects": [],             # ["OB_LAMP"]
    "references": [],          # ordered [{"slot", "asset", "version", "role", "note"}]; built by slots() in milestone 2
    "prompt_fields": {"lighting": "", "lighting_change": "", "ambience": "", "direction": "", "sfx": ""},
    "continuity": {"from_scene": None, "from_clip": "", "use": "none", "asset": ""},  # use: none | reference | start_frame
    "notes": "",
    "locked": False,           # a locked scene is never merged away or split when the scene count changes
}
# image rules from the plan (4.1); people/figure detection comes later, these need only the size
MIN_SIDE, MAX_SIDE, MIN_RATIO, MAX_RATIO = 256, 5760, 0.4, 2.5


def _fresh(v):
    return copy.deepcopy(v)


def migrate(project):
    lib = project.setdefault("library", {})
    if isinstance(lib, dict):
        for k, v in LIBRARY_DEFAULTS.items():
            lib.setdefault(k, _fresh(v))
    for sc in project.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        for k, v in SCENE_V2_DEFAULTS.items():
            sc.setdefault(k, _fresh(v))
        for k, v in SCENE_V2_DEFAULTS["prompt_fields"].items():
            sc["prompt_fields"].setdefault(k, v)
        for k, v in SCENE_V2_DEFAULTS["continuity"].items():
            sc["continuity"].setdefault(k, v)
    return project


# ---------------------------------------------------------------- assets
def check_id(asset_id, atype):
    if atype not in ASSET_TYPES:
        raise ValueError(f"unknown asset type '{atype}' (one of {', '.join(ASSET_TYPES)})")
    if not ID_RE.fullmatch(str(asset_id or "")):
        raise ValueError(f"asset id '{asset_id}' must be capitals, digits and _ (for example {PREFIX[atype]}CAVE_INT_NIGHT)")
    if not str(asset_id).startswith(PREFIX[atype]):
        raise ValueError(f"a {atype} id starts with {PREFIX[atype]} (got {asset_id})")
    return asset_id


def suggest_id(atype, name):
    s = re.sub(r"[^A-Z0-9]+", "_", str(name or "").upper()).strip("_") or "NEW"
    return (s if s.startswith(PREFIX[atype]) else PREFIX[atype] + s)[:64]


TEXT_FIELDS = {"plate": ("location", "light"), "object": ("description",), "character": ("state", "descriptions"),
               "continuity": ("from_scene", "from_shot", "from_take"), "keyframe": ("shot",), "style": ()}


def new_asset(library, asset_id, atype, name, **fields):
    check_id(asset_id, atype)
    assets = library.setdefault("assets", {})
    if asset_id in assets:
        raise ValueError(f"{asset_id} already exists")
    a = {"id": asset_id, "type": atype, "name": name or asset_id, "status": "to_generate", "versions": [],
         "approved_version": None, "locked": False, "notes": []}
    if atype == "character":
        a.update(state="", descriptions={f: "" for f in FRAMINGS}, files={})
    update_text(a, fields)
    assets[asset_id] = a
    return a


def update_text(asset, fields):
    """Only the text fields of the asset's type (and name). Images, statuses and locks never change here."""
    allowed = set(TEXT_FIELDS.get(asset["type"], ())) | {"name"}
    for k, v in (fields or {}).items():
        if k not in allowed:
            continue
        if k == "descriptions":
            d = asset.setdefault("descriptions", {})
            for f, txt in (v or {}).items():
                if f in FRAMINGS:
                    d[f] = str(txt or "").strip()
        else:
            asset[k] = v
    return asset


def get_asset(library, asset_id):
    a = (library.get("assets") or {}).get(asset_id)
    if not a:
        raise KeyError(f"asset {asset_id} is not in the library")
    return a


def add_version(asset, file_token, sha256, width, height, source, provenance=None, face_token=None):
    """Append a new draft version. Never replaces one; refuses an identical file already stored."""
    if source not in SOURCES:
        raise ValueError(f"unknown source {source}")
    for v in asset["versions"]:
        if v.get("sha256") == sha256:
            raise ValueError(f"{asset['id']} already has this exact image as version {v['version']}")
    n = max([v["version"] for v in asset["versions"]] or [0]) + 1
    v = {"version": n, "file": file_token, "sha256": sha256, "width": int(width), "height": int(height), "source": source,
         "status": "draft", "provenance": dict(provenance or {}), "checks": image_checks(asset["type"], width, height), "notes": []}
    if face_token:
        v["face"] = face_token
    asset["versions"].append(v)
    if asset["status"] == "to_generate":
        asset["status"] = "draft"
    return v


def _version(asset, n):
    for v in asset["versions"]:
        if v["version"] == int(n):
            return v
    raise KeyError(f"{asset['id']} has no version {n}")


def set_status(asset, version, status, by="owner", note="", when=""):
    """Explicit approve / reject of one version. Approving makes it the asset's approved version, unless locked."""
    if status not in ("approved", "rejected", "draft"):
        raise ValueError("status must be approved, rejected or draft")
    v = _version(asset, version)
    if asset.get("locked") and (status == "approved" and asset.get("approved_version") != v["version"]
                                or asset.get("approved_version") == v["version"] and status != "approved"):
        raise PermissionError(f"{asset['id']} is locked on version {asset['approved_version']}: unlock it first")
    if status == "approved" and any(c["level"] == "block" for c in v.get("checks", [])):
        raise ValueError(f"{asset['id']} v{v['version']} breaks an image rule: " + "; ".join(c["text"] for c in v["checks"] if c["level"] == "block"))
    v["status"] = status
    v["notes"].append({"by": by, "when": when, "status": status, "note": note})
    if status == "approved":
        for o in asset["versions"]:
            if o is not v and o["status"] == "approved":
                o["status"] = "draft"  # one approved version at a time; the old one is kept
        asset["approved_version"] = v["version"]
    elif asset.get("approved_version") == v["version"]:
        asset["approved_version"] = None
    asset["status"] = "approved" if asset.get("approved_version") else ("draft" if asset["versions"] else "to_generate")
    return v


def set_lock(asset, locked, by="owner", when=""):
    if locked and not asset.get("approved_version"):
        raise ValueError(f"{asset['id']}: approve a version before locking")
    asset["locked"] = bool(locked)
    asset["notes"].append({"by": by, "when": when, "lock": bool(locked), "version": asset.get("approved_version")})
    return asset


def approved(asset):
    """The approved version record, or None. Only approved versions may go into a video run."""
    n = asset.get("approved_version")
    return next((v for v in asset["versions"] if v["version"] == n and v["status"] == "approved"), None)


def image_checks(atype, w, h):
    out = []
    w, h = int(w or 0), int(h or 0)
    if min(w, h) < MIN_SIDE or max(w, h) > MAX_SIDE:
        out.append({"level": "block", "text": f"each side must be {MIN_SIDE}-{MAX_SIDE} px (is {w}x{h})"})
    r = (w / h) if h else 0
    if not (MIN_RATIO <= r <= MAX_RATIO):
        out.append({"level": "block", "text": f"width/height must be {MIN_RATIO}-{MAX_RATIO} (is {r:.2f})"})
    if atype in ("plate", "keyframe", "continuity") and h and abs(r - 9 / 16) > 0.02:
        out.append({"level": "warn", "text": f"not 9:16 (is {w}x{h}); pad or crop it to the film's shape"})
    if atype == "plate":
        out.append({"level": "info", "text": "check by eye: no people in a plate"})
    if atype == "character":
        out.append({"level": "info", "text": "check by eye: one figure, full body, plain grey background, flat light"})
    if min(w, h) and min(w, h) < 768:
        out.append({"level": "warn", "text": "small image; details will be soft"})
    return out


# ---------------------------------------------------------------- import index (Higgsfield exports etc.)
INDEX_COLUMNS = ("file", "id", "type", "name", "prompt", "model", "reference_images", "seed", "state", "location", "light", "description")


def plan_import(rows, existing):
    """rows: dicts from a CSV/JSON index (or one per file with only 'file'). Returns [{file, id, type, name, action, provenance, fields}].
    action: new | version | skip (+ reason). Nothing is written here."""
    out = []
    for r in rows:
        f = str(r.get("file") or "").strip()
        t = str(r.get("type") or "").strip().lower() or _type_from_name(f)
        name = str(r.get("name") or "").strip() or re.sub(r"\.[a-z]+$", "", f.replace("\\", "/").split("/")[-1], flags=re.I)
        aid = str(r.get("id") or "").strip().upper() or (suggest_id(t, name) if t in ASSET_TYPES else "")
        item = {"file": f, "id": aid, "type": t, "name": name,
                "provenance": {k: r.get(k) for k in ("prompt", "model", "reference_images", "seed") if r.get(k) not in (None, "")},
                "fields": {k: r.get(k) for k in ("state", "location", "light", "description") if r.get(k) not in (None, "")}}
        if not f:
            item.update(action="skip", reason="no file")
        elif t not in ASSET_TYPES:
            item.update(action="skip", reason="type unknown: say plate, object, character, keyframe or style")
        else:
            try:
                check_id(aid, t)
                ex = existing.get(aid)
                if ex and ex.get("type") != t:
                    item.update(action="skip", reason=f"{aid} exists as a {ex.get('type')}")
                else:
                    item["action"] = "version" if ex else "new"
            except ValueError as e:
                item.update(action="skip", reason=str(e))
        out.append(item)
    return out


def _type_from_name(f):
    b = f.replace("\\", "/").split("/")[-1].upper()
    for t, p in PREFIX.items():
        if b.startswith(p):
            return t
    return ""


# ---------------------------------------------------------------- continuity between scenes
def previous_clip(project, scene_id, ordered_shots):
    """The last shot of the scene BEFORE scene_id that has an APPROVED take: (shot, take) or (None, None)."""
    order = [sc.get("id") for sc in project.get("scenes") or []]
    if scene_id not in order:
        raise KeyError(f"scene {scene_id} not found")
    i = order.index(scene_id)
    for prev in reversed(order[:i]):
        shots = [s for s in ordered_shots if s.get("scene") == prev]
        for s in reversed(shots):
            aid = s.get("approved_take")
            t = next((t for t in s.get("takes") or [] if t.get("id") == aid and t.get("path")), None)
            if t and not t.get("nc_test"):
                return s, t
        if shots:
            return None, None  # the scene right before has clips but none approved: don't skip over it
    return None, None


def continuity_id(scene_id):
    return f"CT_SCENE_{re.sub(r'[^A-Z0-9]+', '_', str(scene_id).upper())}"


def default_continuity_use(prev_scene, scene):
    """As a reference when the place stays the same, off when it changes (plan 8.1)."""
    if not prev_scene:
        return "none"
    same = (prev_scene.get("location") or "") == (scene.get("location") or "") and scene.get("location")
    return "reference" if same else "none"


def scene_readiness(scene, library):
    """Blocking problems and warnings for a scene's images (slots and prompt checks come with milestone 2)."""
    block, warn = [], []
    need = [("place", scene.get("location") and _plate_for(scene, library))]
    for a in scene.get("objects") or []:
        need.append((a, a))
    for c in scene.get("characters") or []:
        need.append((c.get("asset"), c.get("asset")))
    if not scene.get("location"):
        block.append("no place set for this scene")
    for label, aid in need:
        if not aid:
            if label == "place" and scene.get("location"):
                block.append(f"no plate for {scene.get('location')} / {scene.get('light') or 'any light'} yet")
            continue
        a = (library.get("assets") or {}).get(aid)
        if not a:
            block.append(f"{aid} is not in the library")
        elif not approved(a):
            block.append(f"{aid} has no approved image ({a.get('status')})")
        elif not a.get("locked"):
            warn.append(f"{aid} is approved but not locked")
    ct = scene.get("continuity") or {}
    if ct.get("use") in ("reference", "start_frame") and not ct.get("asset"):
        block.append("continuity is on but no frame from the previous scene has been taken yet")
    return {"ready": not block, "block": block, "warn": warn}


def _plate_for(scene, library):
    loc, light = scene.get("location"), scene.get("light")
    best = None
    for a in (library.get("assets") or {}).values():
        if a.get("type") == "plate" and a.get("location") == loc:
            if a.get("light") == light:
                return a["id"]
            best = best or a["id"]
    return best
