"""Weather and light: the look laid on a copy of a take, after the clip (plan section 26). No model and no GPU: numpy and Pillow only.

It is loaded by its path, as rain.py is (rain_worker.py), and imports nothing of the Studio's. The server reads its registry and its
checks; the worker draws with `Look`.

Phase 1 (this file as first built, 2026-12-03) ships Time of day without night: Golden hour, Blue hour, Storm light and Brighter, with
Over the clip, grain and the dither. Everything of a later phase is listed (so the card can say "later") and refused when asked for.

What every step keeps (plan 26.4 and 26.6):
  - the maths is in linear light, through one curve (sRGB) for every take, so the same preset gives the same result on every take of
    a scene; the take's own transfer tag is recorded, never used to choose a curve;
  - the grade reads only each pixel's own colour, apart from the vignette, which reads its position: it can never leave a halo;
  - a frame is a pure function of (seed, frame number, the clean frame, the look study): nothing is carried from one frame to the next,
    so a preview of frame f is frame f of the run, byte for byte;
  - As shot with nothing on gives back the input bytes;
  - the frame is rounded to 8 bits once, at the very end.
"""
import hashlib
import json
import math

import numpy as np

LOOK_ENGINE = "2026-12-03"   # which drawing made a weather take: recorded on every one
LOOK_V = 1                   # the look study's version: a study of another version is made again
EFFECT_V = {"time": 1, "sky": 1, "lights": 1, "air": 1, "rays": 1, "reflect": 1}   # each effect's own version (rain keeps RAIN_ENGINE)
SHIPPED = 1                  # the phase this file ships: an effect or a preset of a later phase is refused when asked for
ORDER = ("time", "sky", "lights", "air", "rain", "rays", "reflect")   # the pass's order (26.6); a lamp's glow is drawn after "reflect"
MODES = ("time", "sky", "lights", "air", "rain", "rays")             # the card's mode list ("Rays and glow" is one mode)
EASES = ("even", "late", "early")
EASE_WORDS = {"even": "Even", "late": "Late", "early": "Early"}
GRADE_KEYS = ("ev", "warmth", "tint", "sat", "night", "highlights", "vignette", "grain")   # moved by strength and over the clip
HIGHLIGHTS_NO_SKY = 0.25     # "highlights kept" without the Sky layer would keep the sky bright too: it is limited to this
HIGHLIGHTS_WORDS = "Keeps the sky bright too: turn on Sky for a darker sky."
DITHER_DEFAULT = False       # the ±0.5 level dither: off until the Phase 1 bench shows it helps (decision 10)
GRAIN_LEVELS = 2.0           # grain 1 is noise of 2 levels (standard deviation) on the display values
HARD_SHADOWS = 1.5           # shadow hardness (stops per 2 px) above which the card warns. Untuned: the Phase 1 bench sets it
HARD_MEASURED = False        # until the bench on copies of real takes has set HARD_SHADOWS, the card shows no word on hard shadows
CRF = 16                     # the writer's, unchanged (rain.writer)


# ---------------------------------------------------------------- the registry
def _num(word, lo, hi, step, default, unit=""):
    return {"kind": "number", "word": word, "lo": lo, "hi": hi, "step": step, "default": default, "unit": unit}


def _switch(word, default):
    return {"kind": "switch", "word": word, "default": default}


def _choice(word, choices, default):
    return {"kind": "choice", "word": word, "choices": [{"id": c, "word": w} for c, w in choices], "default": default}


def _shape(word):
    return {"kind": "shape", "word": word, "default": None}


# ev's step is .05, not .1, so Golden hour's +.15 is a value the slider can hold.
TIME_SETTINGS = {
    "ev": _num("Exposure", -4, 1.2, 0.05, 0, "stops"),
    "warmth": _num("Warmth", -100, 100, 1, 0, "mired"),
    "tint": _num("Tint", -50, 50, 1, 0),
    "sat": _num("Colour", 0, 1.5, 0.05, 1),
    "night": _num("Night look", 0, 1, 0.05, 0),
    "highlights": _num("Highlights kept", 0, 1, 0.05, 0),
    "vignette": _num("Darker edges", 0, 1, 0.05, 0),
    "grain": _num("Grain", 0, 2, 0.05, 0),
    "strength": _num("Strength", 0, 1, 0.05, 1),
}
AS_SHOT = {k: float(TIME_SETTINGS[k]["default"]) for k in GRADE_KEYS}
LIGHT_SOURCES = (("lamp", "Oil lamp"), ("fire", "Fire"), ("bulb", "Bulb"), ("window", "Window"))
LIGHT_KELVIN = {"lamp": 1850, "fire": 1700, "bulb": 2700, "window": 3200}

REGISTRY = {
    "time": {"word": "Time of day", "phase": 1, "over_people": True, "needs": [], "per_shape": False,
             "help": "Changes the light of the whole picture, frame by frame, from its own colours. Nothing is drawn.",
             "settings": TIME_SETTINGS},
    "sky": {"word": "Sky", "phase": 2, "over_people": False, "needs": [], "per_shape": False,
            "help": "Darkens or recolours the sky, and the water that mirrors it. Only where the sky is found.",
            "settings": {"tol": _num("Sky colour range", 0.5, 2, 0.05, 1), "sky_ev": _num("Sky exposure", -2, 1, 0.1, 0, "stops"),
                         "water_follows": _switch("The water follows the sky", True)}},
    "lights": {"word": "Lights", "phase": 2, "over_people": True, "needs": ["light", "depth"], "per_shape": True,
               "help": "Lamps, fires and windows lit in this take keep their flame and light what is near them.",
               "settings": {"source": _choice("Source", LIGHT_SOURCES, "lamp"), "strength": _num("Strength", 0, 2, 0.05, 1),
                            "reach": _num("Reach", 0, 2, 0.05, 1), "glow": _num("Glow", 0, 2, 0.05, 1)}},
    "air": {"word": "Air", "phase": 3, "over_people": False, "needs": ["depth"], "per_shape": False,
            "help": "Distance haze: far things fade into the colour of the sky. Never on people.",
            "settings": {"far": _num("Far bank hidden", 0, 0.6, 0.01, 0.2), "starts_behind": _shape("Starts behind"),
                         "colour": _choice("Colour", (("sky", "As the sky"), ("neutral", "Neutral")), "sky")}},
    "rain": {"word": "Rain", "phase": 0, "over_people": False, "needs": [], "per_shape": False,
             "help": "Rain drawn from the map, as Add rain draws it. Its settings are rain's own.", "settings": {}},
    "rays": {"word": "Rays and glow", "phase": 3, "over_people": False, "needs": ["sky", "sun"], "per_shape": False,
             "help": "Rays of the sun or the moon through the leaves, and the glow round lamps.",
             "settings": {"strength": _num("Strength", 0, 2, 0.05, 1), "length": _num("Length", 0, 2, 0.05, 1)}},
    "reflect": {"word": "Lamps in the water", "phase": 3, "over_people": False, "needs": ["water", "light", "depth"], "per_shape": False,
                "help": "Lamps mirrored in the pond.", "settings": {"strength": _num("Strength", 0, 2, 0.05, 1)}},
}
SHORT_WORDS = {"sky": "sky", "lights": "lamps", "air": "haze", "rays": "rays", "reflect": "lamps in the water"}


def _preset(word, phase, needs=(), split=None, sky=None, note="", tuned=True, **settings):
    s = dict(AS_SHOT)
    s.update({k: float(v) for k, v in settings.items()})
    return {"word": word, "phase": phase, "settings": s, "split": split, "sky": sky, "needs": list(needs), "note": note, "tuned": tuned}


# Starting values tuned on Temple pond S02 t2 and S03 t3 frame 0 (26.7.1). A preset's sky part applies only when Sky is on (Phase 2).
_BLUE_SHADOWS = {"shadows": [0.85, 0.95, 1.2], "highlights": [1.0, 1.0, 1.0]}
PRESETS = {
    "as_shot": _preset("As shot", 1),
    "golden_hour": _preset("Golden hour", 1, ev=0.15, warmth=40, sat=1.1, sky={"ev": 0.0, "top": None, "low": [1.25, 1.0, 0.7]}),
    "blue_hour": _preset("Blue hour", 1, ev=-1.4, warmth=-60, sat=0.75, night=0.15, sky={"ev": 0.2, "top": [0.7, 0.8, 1.25], "low": [1.1, 0.85, 1.0]}),
    "storm_light": _preset("Storm light", 1, ev=-0.6, warmth=-15, sat=0.7, tuned=False),
    "brighter": _preset("Brighter", 1, ev=0.6, warmth=10, sat=1.05, note="Reads as an overcast day; the dusk sky stays unless Sky is on."),
    "night": _preset("Night", 2, needs=("sky",), split=_BLUE_SHADOWS, sky={"ev": -0.6, "top": None, "low": None},
                     ev=-2.6, warmth=-20, sat=0.35, night=0.6, highlights=0.5, grain=0.6, vignette=0.25),
    "moonlit_night": _preset("Moonlit night", 2, needs=("sky",), split=_BLUE_SHADOWS, sky={"ev": -0.3, "top": [1.1, 1.1, 1.2], "low": None}, tuned=False,
                             ev=-2.2, warmth=-30, sat=0.3, night=0.5, highlights=0.7, grain=0.6, vignette=0.25),
}


# The card's word on hard sun shadows (26.7.1). It names Moonlit night only once this version ships it: a preset the card cannot
# start from is never given as advice.
HARD_WORDS = ("This take has hard sun shadows; Moonlit night hides them best." if PRESETS["moonlit_night"]["phase"] <= SHIPPED
              else "This take has hard sun shadows. A time of day changes the colour of the light, not where the shadows fall.")


def registry_card():
    """What the card is told: every effect and preset, with its phase, and whether this version ships it. Plain JSON."""
    card = {"engine": LOOK_ENGINE, "look_v": LOOK_V, "effect_v": EFFECT_V, "shipped": SHIPPED, "order": list(ORDER), "modes": list(MODES),
            "eases": [{"id": e, "word": EASE_WORDS[e]} for e in EASES], "highlights_no_sky": HIGHLIGHTS_NO_SKY, "highlights_words": HIGHLIGHTS_WORDS,
            "effects": [dict(REGISTRY[k], id=k, shipped=REGISTRY[k]["phase"] <= SHIPPED) for k in ORDER],
            "presets": [dict(p, id=k, shipped=p["phase"] <= SHIPPED) for k, p in PRESETS.items()]}
    return json.loads(json.dumps(card))


# ---------------------------------------------------------------- the effects, cleaned
def _g(v):
    return f"{v:g}"


def _clean_value(word, spec, v, m):
    kind = spec["kind"]
    if kind == "number":
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not spec["lo"] <= v <= spec["hi"]:
            raise ValueError(f"{word} is a number from {_g(spec['lo'])} to {_g(spec['hi'])}.")
        return float(v)
    if kind == "switch":
        if not isinstance(v, bool):
            raise ValueError(f"{word} is on or off.")
        return v
    if kind == "choice":
        if v not in [c["id"] for c in spec["choices"]]:
            raise ValueError(f"{word} is not one of its choices.")
        return v
    if v is None:   # a shape
        return None
    if not isinstance(v, str) or (m is not None and v not in [s.get("id") for s in m.get("shapes", [])]):
        raise ValueError(f"{word} names a shape this map does not have.")
    return v


def clean_time(t, phase=SHIPPED):
    """Time of day, as the page sent it, made whole: the preset, the end of the clip, the ease and every setting (a setting left out takes
    the preset's value). Raises ValueError in a sentence."""
    word = REGISTRY["time"]["word"]
    if not isinstance(t, dict):
        raise ValueError(f"{word} could not be read.")
    for k in t:
        if k not in ("on", "preset", "to", "ease", "settings"):
            raise ValueError(f"{word} has no setting called {k}.")
    p = t.get("preset", "as_shot")
    if not isinstance(p, str) or p not in PRESETS:
        raise ValueError("Choose a time of day to start from.")
    if PRESETS[p]["phase"] > phase:
        raise ValueError(f"{PRESETS[p]['word']} is not in this version yet.")
    to = t.get("to")
    if to in (None, ""):
        to = None
    elif not isinstance(to, str) or to not in PRESETS:
        raise ValueError("Choose a time of day for the end of the clip.")
    elif PRESETS[to]["phase"] > phase:
        raise ValueError(f"{PRESETS[to]['word']} is not in this version yet.")
    if to == p:
        to = None
    ease_ = t.get("ease", "even")
    if ease_ not in EASES:
        raise ValueError("Ease is even, late or early.")
    given = t.get("settings", {})
    if given is None:
        given = {}
    if not isinstance(given, dict):
        raise ValueError(f"The settings of {word} could not be read.")
    for k in given:
        if k not in TIME_SETTINGS:
            raise ValueError(f"{word} has no setting called {k}.")
    base = dict(PRESETS[p]["settings"], strength=TIME_SETTINGS["strength"]["default"])
    s = {k: _clean_value(spec["word"], spec, given.get(k, base[k]), None) for k, spec in TIME_SETTINGS.items()}
    return {"on": True, "preset": p, "to": to, "ease": ease_, "settings": s}


def _does_nothing(t, sky_on):
    s = t["settings"]
    if s["strength"] == 0:
        return True
    for p, vals in ((t["preset"], s), (t["to"], PRESETS[t["to"]]["settings"] if t["to"] else None)):
        if p is None:
            continue
        if any(vals[k] != AS_SHOT[k] for k in GRADE_KEYS) or PRESETS[p]["split"] or (sky_on and PRESETS[p]["sky"]):
            return False
    return True


def _clean_other(k, v, m):
    reg = REGISTRY[k]
    word = reg["word"]
    for key in v:
        if key != "on" and key not in reg["settings"] and not (reg["per_shape"] and key == "shapes"):
            raise ValueError(f"{word} has no setting called {key}.")
    out = {"on": True}
    if not reg["per_shape"]:
        for key, spec in reg["settings"].items():
            out[key] = _clean_value(spec["word"], spec, v.get(key, spec["default"]), m)
        return out
    shapes = v.get("shapes", {})
    if not isinstance(shapes, dict):
        raise ValueError(f"The shapes of {word} could not be read.")
    ids = None if m is None else [s.get("id") for s in m.get("shapes", []) if s.get("kind") == "light"]
    out["shapes"] = {}
    for sid, row in shapes.items():
        if ids is not None and sid not in ids:
            raise ValueError(f"{word} names a shape this map does not have.")
        if not isinstance(row, dict):
            raise ValueError(f"{word} could not be read.")
        for key in row:
            if key not in reg["settings"]:
                raise ValueError(f"{word} has no setting called {key}.")
        out["shapes"][sid] = {key: _clean_value(spec["word"], spec, row.get(key, spec["default"]), m) for key, spec in reg["settings"].items()}
    return out


def clean_effects(e, m=None, phase=SHIPPED):
    """What to draw, as the page sent it, cleaned: only what is on, in the pass's order. A body with no effects at all is an old page,
    which meant rain: rain is on. Otherwise rain is on only when it says so, so a cleaned body cleans to itself. An effect that is on but does nothing (As shot, or strength 0) is dropped. An effect or a
    preset of a later phase is refused. `m` is the map: a setting that names a shape must name one of it. Raises ValueError in a sentence.
    Cleaning a cleaned body gives it back unchanged, except an empty one (nothing to draw), which reads as an old page: the server
    refuses nothing to draw before it could be cleaned again."""
    if e is None:
        e = {}
    if not isinstance(e, dict):
        raise ValueError("The effects could not be read.")
    for k in e:
        if k not in REGISTRY:
            raise ValueError(f"The Studio has no effect called {k}.")
    old = not e
    out = {}
    for k in ORDER:
        reg = REGISTRY[k]
        v = e.get(k, {"on": old and k == "rain"})
        if not isinstance(v, dict):
            raise ValueError(f"{reg['word']} could not be read.")
        on = v.get("on", k == "rain")
        if not isinstance(on, bool):
            raise ValueError(f"{reg['word']} is on or off.")
        if not on:
            continue
        if reg["phase"] > phase:
            raise ValueError(f"{reg['word']} is not in this version yet.")
        if k == "time":
            out[k] = clean_time(v, phase)
        elif k == "rain":
            for key in v:
                if key != "on":
                    raise ValueError(f"{reg['word']} has no setting called {key}.")
            out[k] = {"on": True}
        else:
            out[k] = _clean_other(k, v, m)
    if "time" in out and _does_nothing(out["time"], "sky" in out):
        del out["time"]
    return out


def only_rain(e):
    """True when rain is the only thing drawn: the worker then takes today's path, character for character."""
    return list(clean_effects(e)) == ["rain"]


def need_word(e):
    """The confirm word a start must carry: RAIN for rain alone (today's page and tests), WEATHER for anything else."""
    return "RAIN" if only_rain(e) else "WEATHER"


def button_word(e):
    try:
        alone = only_rain(e)
    except ValueError:
        alone = False
    return "Add rain as a new draft take" if alone else "Add as a new draft take"


def copyable(e, phase=SHIPPED):
    """For "Same look as": the settings that name no shape. A shape of another take's map means nothing on this one, so those settings
    are left out and named."""
    c = clean_effects(e, None, phase)
    out, left = {}, []
    for k in ORDER:
        if k not in c or k == "rain":
            continue
        reg = REGISTRY[k]
        if reg["per_shape"]:
            left.append(reg["word"])
            continue
        row = {}
        for key, v in c[k].items():
            spec = reg["settings"].get(key) if k != "time" else None
            if spec and spec["kind"] == "shape":
                if v is not None:
                    left.append(spec["word"])
                continue
            row[key] = v
        out[k] = row
    return {"effects": out, "left_out": left}


def _preset_word(p):
    return PRESETS[p]["word"].lower() if p in PRESETS else str(p).replace("_", " ")


def post_word(prov):
    """A take's few words: "rain" for a rain take, exactly as before; "night", "blue hour → night", "night, rain" for a weather take."""
    prov = prov if isinstance(prov, dict) else {}
    post = prov.get("post")
    has_rain = prov.get("rain") is not None
    if not isinstance(post, dict):
        return "rain" if has_rain else ""
    order = post.get("order") or []
    t = post.get("time") or {}
    a = t.get("from")
    b = t.get("to") or a
    parts = []
    if "time" in order and a:
        parts.append(_preset_word(a) if a == b else f"{_preset_word(a)} → {_preset_word(b)}")
    parts += [SHORT_WORDS[k] for k in order if k in SHORT_WORDS]
    if "rain" in order or has_rain:
        parts.append("rain")
    return ", ".join(parts)


# ---------------------------------------------------------------- the change over the clip
def ease(t, how="even"):
    if how == "late":
        return t * t
    if how == "early":
        return 1 - (1 - t) * (1 - t)
    return t * t * (3 - 2 * t)


def _lum3(v):
    return 0.2126729 * v[0] + 0.7151522 * v[1] + 0.072175 * v[2]


def _split_of(p):
    s = PRESETS[p]["split"] if p else None
    if not s:
        return None
    return {part: [c / _lum3(s[part]) for c in s[part]] for part in ("shadows", "highlights")}


def settings_at(t, f, n):
    """The grade's settings at frame f of n: from the start preset at frame 0 to the end preset at the last frame, then moved from As
    shot by the strength, each in its own units. Both ends are reached exactly. A clip of one frame is its start."""
    A = t["settings"]
    to = t.get("to")
    s = A["strength"]
    tt = 0.0
    if to is not None and n > 1:
        tt = ease(min(max(f, 0), n - 1) / (n - 1), t.get("ease", "even"))
    B = PRESETS[to]["settings"] if to is not None else None
    out = {}
    for k in GRADE_KEYS:
        v = A[k] if B is None else (1 - tt) * A[k] + tt * B[k]
        out[k] = (1 - s) * AS_SHOT[k] + s * v
    sa, sb = _split_of(t["preset"]), (_split_of(to) if to is not None else _split_of(t["preset"]))
    if sa is None and sb is None:
        out["split"] = None
    else:
        one = [1.0, 1.0, 1.0]
        out["split"] = {}
        for part in ("shadows", "highlights"):
            a = sa[part] if sa else one
            b = sb[part] if sb else one
            out["split"][part] = [(1 - s) * 1.0 + s * ((1 - tt) * a[i] + tt * b[i]) for i in range(3)]
    return out


def lamp_ramp(ev):
    """Lamps come up as it darkens (Phase 2): a lamp's strength is multiplied by this."""
    return _smooth(0.0, -2.0, ev)


def _is_as_shot(s):
    return s["split"] is None and all(s[k] == AS_SHOT[k] for k in GRADE_KEYS if k != "grain")


# ---------------------------------------------------------------- colour: tables, the locus, white balance
RGB2XYZ = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
XYZ2RGB = np.linalg.inv(RGB2XYZ)
LUMA64 = RGB2XYZ[1].copy()
LUMA = LUMA64.astype(np.float32)
BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])
WHITE_XYZ = RGB2XYZ @ np.ones(3)   # the picture's white (D65, as the sRGB matrix has it)
MIRED_D65 = 153.8                  # 10^6 / 6502 K: zero warmth


def _lin_exact(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def enc_exact(x):
    """Linear light to display levels (0 to 255), the sRGB curve, exactly."""
    x = np.clip(np.asarray(x, np.float64), 0, 1)
    return 255.0 * np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


LIN = _lin_exact(np.arange(256) / 255.0).astype(np.float32)   # display level to linear light, one entry a level
_ENC_N = 4096
_ENC_T = enc_exact(np.linspace(0, 1, _ENC_N)).astype(np.float32)
_ENC_A = _ENC_T[:-1].copy()
_ENC_D = (_ENC_T[1:] - _ENC_T[:-1]).astype(np.float32)   # in float32, so the last entry plus its step is 255 exactly


def enc(x):
    """Linear light to display levels as float32, by a 4096-entry table with interpolation (a few thousandths of a level from exact).
    Never rounded: the frame is rounded once, at the end."""
    p = np.clip(np.asarray(x, np.float32), 0, 1) * np.float32(_ENC_N - 1)
    i = np.minimum(p.astype(np.int32), _ENC_N - 2)
    return _ENC_A[i] + (p - i.astype(np.float32)) * _ENC_D[i]


def planck_xy(T):
    """CIE 1931 xy of a black body at T kelvin (Kim et al.'s cubic fit of the Planckian locus, 1667 to 25000 K)."""
    T = float(T)
    if T <= 4000:
        x = -0.2661239e9 / T ** 3 - 0.2343589e6 / T ** 2 + 0.8776956e3 / T + 0.179910
    else:
        x = -3.0258469e9 / T ** 3 + 2.1070379e6 / T ** 2 + 0.2226347e3 / T + 0.240390
    if T <= 2222:
        y = -1.1063814 * x ** 3 - 1.34811020 * x ** 2 + 2.18555832 * x - 0.20219683
    elif T <= 4000:
        y = -0.9549476 * x ** 3 - 1.37418593 * x ** 2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x ** 3 - 5.87338670 * x ** 2 + 3.75112997 * x - 0.37001483
    return x, y


def daylight_xy(T):
    """CIE xy of daylight at T kelvin (the CIE daylight locus, 4000 to 25000 K)."""
    T = float(T)
    if T <= 7000:
        x = -4.6070e9 / T ** 3 + 2.9678e6 / T ** 2 + 0.09911e3 / T + 0.244063
    else:
        x = -2.0064e9 / T ** 3 + 1.9018e6 / T ** 2 + 0.24748e3 / T + 0.237040
    return x, -3.000 * x * x + 2.870 * x - 0.275


def locus_xy(T):
    """Daylight above 5000 K, Planck below 4000 K, and between them a blend even in mired, so a slider never jumps."""
    T = float(T)
    if T >= 5000:
        return daylight_xy(T)
    if T <= 4000:
        return planck_xy(T)
    w = (1e6 / T - 200.0) / 50.0   # 0 at 5000 K, 1 at 4000 K
    d, p = daylight_xy(T), planck_xy(T)
    return (1 - w) * d[0] + w * p[0], (1 - w) * d[1] + w * p[1]


def warmth_kelvin(warmth):
    return 1e6 / (MIRED_D65 + float(warmth))


def _xyz(x, y):
    return np.array([x / y, 1.0, (1 - x - y) / y])


def kelvin_rgb(T):
    """A light's colour: Planck, to CIE xy, to linear sRGB, normalised to luminance 1 (out-of-gamut parts at 0)."""
    rgb = np.maximum(XYZ2RGB @ _xyz(*planck_xy(T)), 0)
    return rgb / float(LUMA64 @ rgb)


def wb_matrix(warmth, tint=0):
    """The white balance, one 3x3 matrix in linear RGB. The picture's white becomes the white of a light at 10^6 / (153.8 + warmth) K
    on the daylight and Planckian locus, by a Bradford adaptation; tint multiplies G by 2^(-tint/100). Normalised so white keeps Y=1.
    Zero warmth and zero tint are the identity, exactly."""
    if warmth == 0 and tint == 0:
        return np.eye(3)
    M = np.eye(3)
    if warmth != 0:
        sx, sy = WHITE_XYZ[0] / WHITE_XYZ.sum(), WHITE_XYZ[1] / WHITE_XYZ.sum()
        lx, ly = locus_xy(warmth_kelvin(warmth))
        zx, zy = locus_xy(warmth_kelvin(0))
        dst = _xyz(sx + lx - zx, sy + ly - zy)
        src = WHITE_XYZ / WHITE_XYZ[1]
        cone = np.diag((BRADFORD @ dst) / (BRADFORD @ src))
        M = XYZ2RGB @ np.linalg.inv(BRADFORD) @ cone @ BRADFORD @ RGB2XYZ
    if tint != 0:
        M = np.diag([1.0, 2.0 ** (-tint / 100.0), 1.0]) @ M
    return M / float(LUMA64 @ (M @ np.ones(3)))


# ---------------------------------------------------------------- the grade (26.7.1, steps 1 to 8)
def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _y(x):
    return LUMA[0] * x[0] + LUMA[1] * x[1] + LUMA[2] * x[2]


def _apply(M, x):
    """A 3x3 matrix on planes, written out so every pixel is worked the same way wherever it sits."""
    M = M.astype(np.float32)
    return np.stack([M[i, 0] * x[0] + M[i, 1] * x[1] + M[i, 2] * x[2] for i in range(3)])


_NIGHT_B = np.array([0.75, 0.88, 1.25])
NIGHT_B = (_NIGHT_B / float(LUMA64 @ _NIGHT_B)).astype(np.float32)
_V_WHITE = float(WHITE_XYZ[1] * (1.33 * (1 + (WHITE_XYZ[1] + WHITE_XYZ[2]) / WHITE_XYZ[0]) - 1.68))
_XYZ32 = RGB2XYZ.astype(np.float32)


def white_point(s):
    """The highest value the grade can reach from a frame in [0, 1]: the shoulder's white. 1 (no shoulder) when nothing brightens."""
    sat = s["sat"]
    satb = 0.072175 + (1 - 0.072175) * sat if sat > 1 else 1.0
    wbb = max(1.0, float(np.maximum(wb_matrix(s["warmth"], s["tint"]), 0).sum(axis=1).max()))
    splitb = max(max(v) for v in s["split"].values()) if s["split"] else 1.0
    return max(1.0, satb * wbb * 2.0 ** s["ev"] * max(1.0, splitb))


def shoulder(P, W):
    """Reinhard-extended on the largest channel above .8, with its white at W; the identity below .8, so nothing clips and the hue is
    kept. Works in place on P (3, H, W) and returns it. W of 1 or less is the identity."""
    if W <= 1:
        return P
    m = P.max(axis=0)
    hi = m > 0.8
    if not hi.any():
        return P
    mh = m[hi]
    u = (mh - np.float32(0.8)) / np.float32(0.2)
    wu = np.float32((W - 0.8) / 0.2)
    g = u * (1 + u / (wu * wu)) / (1 + u)
    P[:, hi] *= (np.float32(0.8) + np.float32(0.2) * g) / mh
    return P


_R2 = {}


def _r2(h, w):
    """Distance from the centre, squared, 1 at the corners."""
    if (h, w) not in _R2:
        cy, cx = (h - 1) / 2.0, (w - 1) / 2.0
        yy = (np.arange(h) - cy) ** 2
        xx = (np.arange(w) - cx) ** 2
        _R2[(h, w)] = ((yy[:, None] + xx[None, :]) / max(cy * cy + cx * cx, 1e-9)).astype(np.float32)
    return _R2[(h, w)]


def grade(P, s, sky=None):
    """The time-of-day grade on the clean frame P in linear light, planes (3, H, W) float32. `s` is settings_at(...). `sky` is the Sky
    layer's mask (Phase 2); without it "highlights kept" is limited to HIGHLIGHTS_NO_SKY. Returns a new array; P is not changed."""
    P = np.asarray(P, np.float32)
    Yc = _y(P)
    x = P.copy()
    if s["sat"] != 1:                                            # 1. saturation about Y
        x = Yc[None] + (P - Yc[None]) * np.float32(s["sat"])
    M = wb_matrix(s["warmth"], s["tint"])                        # 2. white balance
    if not np.array_equal(M, np.eye(3)):
        x = _apply(M, x)
    if s["ev"] != 0:                                             # 3. exposure, in stops
        x *= np.float32(2.0 ** s["ev"])
    np.maximum(x, 0, out=x)
    if s["split"]:                                               # 4. split tone (preset values only)
        w = _smooth(np.float32(0.02), np.float32(0.3), _y(x))
        for i in range(3):
            a, b = np.float32(s["split"]["shadows"][i]), np.float32(s["split"]["highlights"][i])
            x[i] *= a + w * (b - a)
    if s["night"] > 0:                                           # 5. the night look (after Thompson, Shirley and Ferwerda 2002)
        X, Yn, Z = (_XYZ32[i, 0] * x[0] + _XYZ32[i, 1] * x[1] + _XYZ32[i, 2] * x[2] for i in range(3))
        V = np.maximum(Yn * (np.float32(1.33) * (1 + (Yn + Z) / np.maximum(X, np.float32(1e-6))) - np.float32(1.68)), 0) / np.float32(_V_WHITE)
        w = np.float32(s["night"]) * (1 - _smooth(np.float32(0), np.float32(0.5), Yn))
        x = x * (1 - w)[None] + (V * w)[None] * NIGHT_B[:, None, None]
    h = s["highlights"] if sky is not None else min(s["highlights"], HIGHLIGHTS_NO_SKY)
    if h > 0:                                                    # 6. highlights kept (glints, white cloth), never the sky
        k = np.float32(h) * _smooth(np.float32(0.4), np.float32(0.8), Yc)
        if sky is not None:
            k = k * (1 - np.asarray(sky, np.float32))
        x = x + k[None] * np.maximum(0, P * np.float32(2.0 ** (s["ev"] / 2)) - x)
    np.maximum(x, 0, out=x)                                      # the toe: a clip at 0, blacks never lifted
    x = shoulder(x, white_point(s))                              # 7. the shoulder
    if s["vignette"] > 0:                                        # 8. vignette
        x *= 1 - np.float32(s["vignette"] * 0.5) * _r2(x.shape[1], x.shape[2])[None]
    return x


# ---------------------------------------------------------------- grain and the dither
def grain_noise(seed, f, h, w):
    """Grain for frame f, seeded [seed, 22, f]: the same whichever frame came before."""
    return np.random.default_rng([int(seed), 22, int(f)]).standard_normal((h, w), dtype=np.float32)


def dither_noise(seed, f, h, w):
    """A triangular dither of ±0.5 level per channel, seeded [seed, 23, f]."""
    rng = np.random.default_rng([int(seed), 23, int(f)])
    return (rng.random((h, w, 3), dtype=np.float32) - rng.random((h, w, 3), dtype=np.float32)) * np.float32(0.5)


# ---------------------------------------------------------------- the look study (read once per take)
def study_frames(n):
    """The 8 frames the study reads, spread over the take (fewer when the take has fewer)."""
    n = int(n)
    if n <= 0:
        return []
    return sorted({int(round(i * (n - 1) / 7)) for i in range(8)})


def _mask(m, h, w):
    from PIL import Image, ImageDraw
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    sx, sy = w / float(m.get("width") or w), h / float(m.get("height") or h)
    hit = False
    for s in m.get("shapes", []):
        if s.get("kind") == "ground" and len(s.get("points", [])) >= 3:
            d.polygon([(p[0] * sx, p[1] * sy) for p in s["points"]], fill=255)
            hit = True
    return (np.asarray(img) > 127) if hit else None


def shadow_hardness(rgb, m=None):
    """Edge contrast on the clean frame: the 99th percentile of the luminance step, in stops per 2 px, inside the Ground shapes (the
    lower half of the frame when there is none). A hard sun shadow is a big step over a short way."""
    rgb = np.asarray(rgb)
    h2, w2 = rgb.shape[0] // 2, rgb.shape[1] // 2
    Y = _y(LIN[rgb[:h2 * 2, :w2 * 2].transpose(2, 0, 1)])
    Y = Y.reshape(h2, 2, w2, 2).mean(axis=(1, 3))
    L2 = np.log2(Y + np.float32(1e-3))
    region = _mask(m, h2, w2) if m else None
    if region is None:
        region = np.zeros((h2, w2), bool)
        region[h2 // 2:] = True
    gx = np.abs(np.diff(L2, axis=1))[:-1]
    gy = np.abs(np.diff(L2, axis=0))[:, :-1]
    inside = region[:-1, :-1] & region[1:, :-1] & region[:-1, 1:]
    g = np.maximum(gx, gy)[inside]
    return float(np.percentile(g, 99)) if g.size >= 50 else 0.0


def study(frames_rgb, m=None):
    """What the look reads once per take: luminance percentiles over the study's frames (linear light) and the shadow hardness of the
    first. It does not depend on the seed. Phase 2 adds the sky colour and each Light's lit test; Phase 3 the haze and the waterline."""
    fr = [np.asarray(f) for f in frames_rgb]
    ys = np.concatenate([_y(LIN[f[::4, ::4].transpose(2, 0, 1)]).ravel() for f in fr])
    q = np.percentile(ys, [1, 5, 25, 50, 75, 95, 99])
    hard = shadow_hardness(fr[0], m)
    return {"v": LOOK_V, "frames": len(fr), "percentiles": {f"p{p}": round(float(v), 6) for p, v in zip((1, 5, 25, 50, 75, 95, 99), q)},
            "hardness": round(hard, 4), "hard": bool(hard >= HARD_SHADOWS)}


def study_key(map_key, depth_sha=None, masks_sha=None, transfer_tag=None):
    """The study's key: a new map, depth read, masks or transfer tag gives a new study."""
    raw = json.dumps({"v": LOOK_V, "map": map_key, "depth": depth_sha, "masks": masks_sha, "tag": transfer_tag}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def study_name(source_sha, key):
    """Its file in cache/rain/."""
    return f"look_{str(source_sha)[:12]}_{key}_v{LOOK_V}.json"


# ---------------------------------------------------------------- provenance.post (26.10)
def post_record(effects, *, source, seed, transfer_tag=None, study=None, study_key=None, look_map=None, map_sha=None, vision=None,
                checks=None, dither=DITHER_DEFAULT, phase=SHIPPED):
    c = clean_effects(effects, look_map, phase)
    order = [k for k in ORDER if k in c]
    t = c.get("time")
    when = {"from": t["preset"], "to": t["to"] or t["preset"], "ease": t["ease"]} if t else {"from": "as_shot", "to": "as_shot", "ease": "even"}
    return {"v": 1, "source": {"n": source["n"], "sha256": source["sha256"]}, "engine": LOOK_ENGINE,
            "effect_v": {k: EFFECT_V[k] for k in order if k in EFFECT_V}, "curve": "srgb", "transfer_tag": transfer_tag or "none",
            "order": order, "effects": c, "time": when, "seed": int(seed), "map": look_map, "map_sha": map_sha,
            "study": dict(study or {}, key=study_key), "vision": vision or {"depth": None, "masks": None, "used": []},
            "checks": dict(checks or {}), "out": {"crf": CRF, "dither": bool(dither)}}


# ---------------------------------------------------------------- the pass
class Look:
    """The look for one take. frame(f, clean) is a pure function of (seed, f, the clean frame, the study): no state is carried."""

    def __init__(self, effects, frames, width, height, seed=0, study=None, transfer_tag=None, dither=DITHER_DEFAULT, phase=SHIPPED):
        self.effects = clean_effects(effects, None, phase)
        self.time = self.effects.get("time")
        self.n, self.width, self.height = int(frames), int(width), int(height)
        self.seed = int(seed)
        self.study = study
        self.transfer_tag = transfer_tag   # recorded, never used to choose a curve
        self.dither = bool(dither)

    def settings(self, f):
        return settings_at(self.time, f, self.n) if self.time else None

    def frame(self, f, clean, rain=None):
        """Frame f, graded, as uint8 (H, W, 3). `rain`, when given, is called as rain(f, clean, look) with look["frame"] the graded frame
        as float32 display values, not rounded, and returns the frame with rain on it; it sees the clean frame for anything it detects."""
        clean = np.asarray(clean)
        if clean.dtype != np.uint8 or clean.shape != (self.height, self.width, 3):
            raise ValueError("The frame is not this take's size.")
        s = self.settings(f)
        grading = s is not None and not _is_as_shot(s)
        grain = s["grain"] if s else 0.0
        if not grading and grain == 0 and not self.dither and rain is None:
            return np.array(clean, np.uint8, copy=True)
        if grading:
            x = grade(LIN[clean.transpose(2, 0, 1)], s)
            D = np.ascontiguousarray(enc(x).transpose(1, 2, 0))
        else:
            D = clean.astype(np.float32)
        if rain is not None:
            D = np.asarray(rain(f, clean, {"frame": D}), np.float32)
        if grain > 0:
            D = D + np.float32(grain * GRAIN_LEVELS) * grain_noise(self.seed, f, self.height, self.width)[..., None]
        if self.dither:
            D = D + dither_noise(self.seed, f, self.height, self.width)
        return np.clip(np.rint(D), 0, 255).astype(np.uint8)
