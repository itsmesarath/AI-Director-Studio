"""Prompt helpers for shots: depth of field (aperture), atmosphere + backlight, light presets and a
prompt formula that puts the parts in a sensible order for image, image-edit and video models.

Rules only, no network. Data lives in web/cs/prompting_data.json (the browser reads the same file).
Defaults keep old projects unchanged: a shot saved before v6 has no "aperture" field and gets no focus
words (missing = "off"); planned and new shots get "auto". "none" atmosphere and an empty light preset add nothing.
"""
import json
import os
import re

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(_HERE, "web", "cs", "prompting_data.json")
with open(DATA_PATH, encoding="utf-8") as _f:
    DATA = json.load(_f)

APERTURES = {a["value"]: a for a in DATA["apertures"]}
ATMOSPHERES = {a["value"]: a for a in DATA["atmospheres"]}
LIGHTS = {a["value"]: a for a in DATA["lights"]}
ORDERS = DATA["orders"]
DEFAULTS = {"aperture": "auto", "atmosphere": "none", "backlight": False, "light_preset": ""}
SHOT_FIELDS = tuple(DEFAULTS)


def vocab():
    return {"apertures": DATA["apertures"], "atmospheres": DATA["atmospheres"], "lights": DATA["lights"],
            "auto_aperture": DATA["auto_aperture"], "auto_establishing": DATA["auto_establishing"],
            "orders": {k: v["label"] for k, v in ORDERS.items()}, "version": DATA["version"]}


def apply_defaults(shot, overrides=None):
    """Fill the four look fields (only where missing) and apply valid overrides. Returns the shot."""
    for k, v in DEFAULTS.items():
        shot.setdefault(k, v)
    for k, v in (overrides or {}).items():
        if k in DEFAULTS and v is not None and valid(k, v):
            shot[k] = bool(v) if k == "backlight" else v
    return shot


def valid(key, value):
    if key == "aperture":
        return value in APERTURES
    if key == "atmosphere":
        return value in ATMOSPHERES
    if key == "light_preset":
        return value in LIGHTS
    if key == "backlight":
        return isinstance(value, bool) or value in (0, 1, "true", "false")
    return False


# ------------------------------------------------------------------ depth of field
def resolve_aperture(shot):
    """-> (f-stop or None, 'auto' | 'manual' | 'off'). Auto follows the shot size; establishing wides go to f/16."""
    a = (shot or {}).get("aperture") or "off"  # missing = shot from before v6: unchanged prompt
    if a == "off":
        return None, "off"
    if a != "auto" and a in APERTURES:
        return a, "manual"
    size = (shot or {}).get("size") or ""
    if not size:
        return None, "auto"
    if (shot or {}).get("function") == "establish" and size in ("WS", "EWS"):
        return DATA["auto_establishing"], "auto"
    return DATA["auto_aperture"].get(size), "auto"


def dof_phrase(shot):
    f, _ = resolve_aperture(shot)
    return APERTURES[f]["phrase"] if f else ""


# ------------------------------------------------------------------ atmosphere and light
def atmosphere_phrase(shot, has_people=False):
    s = shot or {}
    key = s.get("atmosphere") or "none"
    back = bool(s.get("backlight"))
    a = ATMOSPHERES.get(key) or ATMOSPHERES["none"]
    if key == "none" or "phrase" not in a:
        return DATA["backlight_alone"] if back else ""
    p = a["backlit"] if back else a["phrase"]
    if has_people and key in ("smoke", "incense", "mist", "thin_haze"):
        p += ", " + DATA["faces_clear"]
    return p


def light_phrase(shot):
    lp = LIGHTS.get((shot or {}).get("light_preset") or "")
    return (lp or {}).get("phrase", "")


# ------------------------------------------------------------------ respect for sacred figures
def _cast_cards(project, shot):
    out = []
    for c in (shot or {}).get("cast", []) or []:
        cid = c["id"] if isinstance(c, dict) else c
        card = next((x for x in (project or {}).get("cast", []) if x.get("id") == cid), None)
        out.append(card or {"id": cid, "name": str(cid).lstrip("?")})
    return out


def is_sacred(project, card):
    if card.get("sacred") is not None:
        return bool(card["sacred"])
    extra = [str(x).lower() for x in (((project or {}).get("settings") or {}).get("sacred_cast") or [])]
    words = set(re.findall(r"[a-z]+", f"{card.get('id', '')} {card.get('name', '')}".lower()))
    return bool(words & (set(DATA["sacred_names"]) | set(extra))) or str(card.get("id", "")).lower() in extra


def sacred_in_shot(project, shot):
    return [c.get("name") or c.get("id") for c in _cast_cards(project, shot) if is_sacred(project, c)]


def respect_notes(project, shot):
    who = sacred_in_shot(project, shot)
    if not who:
        return []
    notes = []
    sid = (shot or {}).get("id", "")
    lp = LIGHTS.get(shot.get("light_preset") or "") or {}
    if lp.get("sacred_note"):
        notes.append(f"{sid}: {lp['sacred_note']} ({', '.join(who)})")
    ang = DATA["sacred_risky_angles"].get(shot.get("angle") or "")
    if ang:
        notes.append(f"{sid}: {ang} ({', '.join(who)})")
    return notes


# ------------------------------------------------------------------ one look line per shot
def look(project, shot):
    """Everything the look settings add, plus beginner notes. Pure."""
    s = shot or {}
    has_people = bool(s.get("cast"))
    f, src = resolve_aperture(s)
    parts = {"dof": dof_phrase(s), "light": light_phrase(s), "atmosphere": atmosphere_phrase(s, has_people)}
    sacred = sacred_in_shot(project, s)
    respect = DATA["respect_line"] if sacred and (parts["light"] or parts["atmosphere"]) else ""
    line = ", ".join(x for x in (parts["light"], parts["atmosphere"], respect) if x)
    return {"aperture": f, "aperture_source": src, "dof": parts["dof"], "light": parts["light"],
            "atmosphere": parts["atmosphere"], "respect": respect, "line": line,
            "notes": respect_notes(project, s), "sacred": sacred}


def summary(shot):
    """Short label for cards and the plan table, e.g. 'f/2.8 · thin haze, backlit'."""
    f, src = resolve_aperture(shot)
    bits = []
    if f:
        bits.append(f + (" auto" if src == "auto" else ""))
    a = (shot or {}).get("atmosphere") or "none"
    if a != "none":
        bits.append(ATMOSPHERES.get(a, {}).get("label", a).lower() + (", backlit" if shot.get("backlight") else ""))
    elif shot.get("backlight"):
        bits.append("backlit")
    lp = (shot or {}).get("light_preset")
    if lp and lp in LIGHTS:
        bits.append(LIGHTS[lp]["label"].lower())
    return " · ".join(bits)


# ------------------------------------------------------------------ prompt formula
def _sentence(x):
    x = re.sub(r"\s+", " ", (x or "").strip())
    if not x:
        return ""
    x = x[0].upper() + x[1:]
    return x if x[-1] in ".!?\"" else x + "."


def formula(fields, target="image"):
    """Join the named parts in the order that suits the target ('image', 'edit', 'video').
    Unknown or empty parts are skipped; each part becomes one sentence."""
    order = ORDERS.get(target, ORDERS["image"])["order"]
    out = []
    for k in order:
        v = fields.get(k)
        if isinstance(v, (list, tuple)):
            v = "; ".join(x for x in v if x)
        if not v:
            continue
        if k == "never":
            out.append("Never: " + v.strip().rstrip(".") + ".")
        else:
            out.append(_sentence(v))
    return "\n".join(out)


def shot_fields(project, shot):
    """The named parts of one shot, from locked project data (same words every time)."""
    p, s = project or {}, shot or {}
    loc = next((w for w in p.get("world", []) or [] if w.get("id") == s.get("location")), None) or {}
    sp = (loc.get("standpoints") or {}).get(s.get("standpoint") or "", {})
    cards = _cast_cards(p, s)
    subject = [f"{c.get('name', c.get('id'))}: {(c.get('identity_line') or '').strip()}".strip().rstrip(":") for c in cards]
    lk = look(p, s)
    light = s.get("light_as_seen") or loc.get("light_line", "")
    light = ", ".join(x for x in (light.strip().rstrip("."), lk["light"]) if x)
    framing = s.get("framing") or ""
    lens = ", ".join(x for x in (s.get("lens") or "", lk["dof"]) if x)
    never = [n for c in cards for n in (c.get("never_changes") or [])] + list(loc.get("never_changes") or []) + list(s.get("negatives") or [])
    snd = "; ".join(x.strip().rstrip(".") for x in (loc.get("ambient_sound") or "", s.get("sound") or "") if x and x.strip())
    atm = ", ".join(x for x in (lk["atmosphere"], lk["respect"]) if x)
    return {
        "style": p.get("style_line", ""), "framing": framing,
        "camera": ", ".join(x for x in (framing, s.get("camera_move") or "") if x),
        "subject": subject, "action": s.get("action", ""),
        "setting": sp.get("fixed_description") or loc.get("fixed_description", ""),
        "light": ("Light: " + light) if light else "", "atmosphere": atm, "lens": lens,
        "audio": ("Audio: " + snd) if snd else "",
        "keep": ((p.get("settings") or {}).get("keep_line") or ""),
        "never": "; ".join(never),
        "instruction": "Keep the background of image 1 exactly; add only the characters" if cards else "Keep image 1",
    }


def formula_prompts(project, shot):
    f = shot_fields(project, shot)
    return {t: formula(f, t) for t in ORDERS}
