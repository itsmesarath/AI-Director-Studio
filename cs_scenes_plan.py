"""v2 milestone 6 (pure): whole script -> scenes, change the number of scenes (merge / split), and the director's
prompt-field proposals. Nothing here saves: the server shows a preview and applies it only on the owner's click.

Script parsing reuses cs_screenplay (Fountain / FDX / plain text with INT./EXT. headings).
"""
import copy
import re

try:
    from . import cs_screenplay as SP
    from . import cs_scenes as SC
except ImportError:
    import cs_screenplay as SP
    import cs_scenes as SC

LIGHT_OF = [("FIRST LIGHT", "dawn"), ("DAWN", "dawn"), ("SUNRISE", "dawn"), ("MORNING", "morning"), ("NOON", "day"), ("DAY", "day"),
            ("AFTERNOON", "day"), ("SUNSET", "dusk"), ("DUSK", "dusk"), ("EVENING", "dusk"), ("NIGHT", "night"), ("MIDNIGHT", "night")]
AMBIENCE_WORDS = [("storm", "a storm: heavy rain driven by wind"), ("rain", "rain falling"), ("mist", "thin mist"), ("fog", "fog"),
                  ("wind", "a soft wind moving leaves and cloth"), ("dust", "dust in the air"), ("smoke", "a thin line of smoke"),
                  ("snow", "falling snow"), ("waves", "waves moving"), ("river", "the river moving")]
SFX_WORDS = [("thunder", "distant thunder"), ("storm", "rain and wind"), ("rain", "rain on stone"), ("drip", "water dripping on stone"),
             ("wind", "wind"), ("lamp", "the small hiss of the lamp"), ("fire", "a crackling fire"), ("flame", "a small flame"),
             ("footstep", "footsteps"), ("walks", "footsteps"), ("bird", "birds calling"), ("dawn", "early birds"), ("river", "the river"),
             ("waves", "waves")]


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_") or "place"


def light_key(tod, prev=None):
    t = str(tod or "").upper()
    if "CONTINUOUS" in t or "SAME" in t or "LATER" in t:
        return prev or ""
    for w, k in LIGHT_OF:
        if w in t:
            return k
    return prev or ""


def location_key(int_ext, place):
    ie = "int" if str(int_ext).upper().startswith("INT") else "ext" if str(int_ext).upper().startswith(("EXT", "EST")) else ""
    return "_".join(x for x in (_slug(place), ie) if x)


def _words_in(text, name):
    n = str(name or "").strip()
    return bool(n) and re.search(r"\b" + re.escape(n) + r"\b", text, re.I) is not None


def propose(text, library, cast_names=(), kind=None):
    """-> {"scenes": [...], "assets": [...], "total_s"} from a whole script. Preview only."""
    out = SP.script_to_outline(text, kind)
    assets = (library or {}).get("assets") or {}
    lib_chars = [a for a in assets.values() if a.get("type") == "character"]
    lib_objs = [a for a in assets.values() if a.get("type") == "object"]
    scenes, prev_light = [], None
    for i, sc in enumerate(out["scenes"], 1):
        ie, place, tod = SP.split_heading(sc.get("slug") or "")
        loc = location_key(ie, place or sc.get("title"))
        light = light_key(tod or sc.get("time_of_day"), prev_light)
        prev_light = light or prev_light
        actions = [b["text"] for b in out["beats"] if b.get("scene") == sc["id"] and b.get("kind") == "action"]
        body = " ".join(actions + [d.get("line", "") for d in sc.get("dialogue") or []])
        names = [SP._title(r.lstrip("?")) for r in sc["needs"]["cast"]]
        for n in list(cast_names) + [a.get("name") for a in lib_chars]:
            if n and _words_in(body, n) and n not in names:
                names.append(n)
        chars = []
        for n in names:
            hit = next((a["id"] for a in lib_chars if (a.get("name") or "").lower() == n.lower()), None)
            chars.append({"name": n, "asset": hit or SC.suggest_id("character", n), "exists": bool(hit)})
        objs = [{"name": a.get("name"), "asset": a["id"], "exists": True} for a in lib_objs if _words_in(body, a.get("name"))]
        scenes.append({"id": i, "title": sc.get("title") or sc.get("slug"), "slug": sc.get("slug"), "location": loc, "light": light,
                       "time_of_day": tod or "", "script_excerpt": "\n".join([sc.get("slug") or ""] + actions)[:4000],
                       "characters": chars, "objects": objs, "est_s": sc.get("target_s") or 5.0,
                       "dialogue": len(sc.get("dialogue") or []), "idea": sc.get("idea", "")})
    return {"scenes": scenes, "assets": assets_needed(scenes, library), "total_s": round(sum(s["est_s"] for s in scenes), 1),
            "title": out.get("title", "")}


def assets_needed(scenes, library):
    """Every plate (place x light), character and object the scenes need, with what the library already has."""
    assets = (library or {}).get("assets") or {}
    need, seen = [], set()

    def add(item):
        if item["id"] not in seen:
            seen.add(item["id"])
            a = assets.get(item["id"])
            item.update(exists=bool(a), approved=bool(a and SC.approved(a)))
            need.append(item)
    for s in scenes:
        if s.get("location"):
            pl = next((a for a in assets.values() if a.get("type") == "plate" and a.get("location") == s["location"] and a.get("light") == s.get("light")), None)
            pid = pl["id"] if pl else SC.suggest_id("plate", f"{s['location']}_{s.get('light') or 'any'}")
            add({"type": "plate", "id": pid, "name": f"{s['location']} / {s.get('light') or 'any light'}", "location": s["location"], "light": s.get("light", "")})
        for c in s.get("characters") or []:
            add({"type": "character", "id": c["asset"], "name": c["name"]})
        for o in s.get("objects") or []:
            add({"type": "object", "id": o["asset"], "name": o["name"]})
    return need


# ---------------------------------------------------------------- change the number of scenes
def _paras(sc):
    lines = [l for l in str(sc.get("script_excerpt") or "").split("\n") if l.strip()]
    head = lines[0] if lines and re.match(r"^(INT|EXT|EST|I/E)", lines[0], re.I) else None
    body = [l for l in lines if l is not head]
    if len(body) == 1:  # the script parser joins a scene's action lines: fall back to sentences
        body = [x.strip() for x in re.split(r"(?<=[.!?])\s+", body[0]) if x.strip()]
    return head, body


def merge(a, b):
    """b joins a (a keeps its id, place and light; b's script lines and people are added)."""
    m = copy.deepcopy(a)
    ha, pa = _paras(a)
    _hb, pb = _paras(b)
    m["script_excerpt"] = "\n".join(([ha] if ha else []) + pa + pb)
    for k in ("characters", "objects"):
        have = {x.get("asset") if isinstance(x, dict) else x for x in m.get(k) or []}
        m[k] = list(m.get(k) or []) + [x for x in b.get(k) or [] if (x.get("asset") if isinstance(x, dict) else x) not in have]
    m["est_s"] = round(float(a.get("est_s") or 0) + float(b.get("est_s") or 0), 1)
    m["title"] = a.get("title") or b.get("title")
    if not a.get("location") and b.get("location"):  # a scene with no place takes the place of the one that joins it
        m["location"], m["light"] = b["location"], a.get("light") or b.get("light", "")
    elif b.get("location") and b.get("location") != a.get("location"):
        m.setdefault("merge_notes", []).append(f"merged scene {b.get('id')} was in another place ({b.get('location')}): check the place")
    return m


def split(sc, new_id, at=None):
    """Split a scene's script lines in two (at line index `at`, default the middle). Same place and light."""
    head, paras = _paras(sc)
    if len(paras) < 2:
        raise ValueError(f"scene {sc.get('id')} has only one paragraph: nothing to split")
    at = len(paras) // 2 if at is None else max(1, min(int(at), len(paras) - 1))
    a, b = copy.deepcopy(sc), copy.deepcopy(sc)
    a["script_excerpt"] = "\n".join(([head] if head else []) + paras[:at])
    b["script_excerpt"] = "\n".join(([head] if head else []) + paras[at:])
    est = float(sc.get("est_s") or 0)
    a["est_s"], b["est_s"] = round(est * at / len(paras), 1), round(est * (len(paras) - at) / len(paras), 1)
    b.update(id=new_id, title=(sc.get("title") or "") + " (2)", references=[], continuity={"from_scene": None, "from_clip": "", "use": "none", "asset": ""})
    return a, b


def resize(scenes, n, locked=()):
    """-> (new scenes, moves {old id: new id}). Merges the shortest neighbouring pair (same place first) or splits the
    longest scene until there are n. Locked scenes are never merged away or split."""
    n = int(n)
    if n < 1:
        raise ValueError("at least one scene")
    cur = [copy.deepcopy(s) for s in scenes]
    moves = {s["id"]: s["id"] for s in cur}
    locked = set(locked)
    while len(cur) > n:
        best = None
        for i in range(len(cur) - 1):
            a, b = cur[i], cur[i + 1]
            if a["id"] in locked or b["id"] in locked:
                continue
            cost = (0 if a.get("location") and a.get("location") == b.get("location") else 1000) + float(a.get("est_s") or 0) + float(b.get("est_s") or 0)
            if best is None or cost < best[0]:
                best = (cost, i)
        if best is None:
            raise ValueError(f"cannot go down to {n} scenes: the rest are locked")
        i = best[1]
        gone = cur[i + 1]["id"]
        cur[i] = merge(cur[i], cur[i + 1])
        del cur[i + 1]
        for k, v in moves.items():
            if v == gone:
                moves[k] = cur[i]["id"]
    next_id = max([int(s["id"]) for s in scenes] or [0]) + 1
    while len(cur) < n:
        cands = [(float(s.get("est_s") or 0), i) for i, s in enumerate(cur) if s["id"] not in locked and len(_paras(s)[1]) >= 2]
        if not cands:
            raise ValueError(f"cannot go up to {n} scenes: no scene has enough script lines left to split")
        _, i = max(cands)
        a, b = split(cur[i], next_id)
        next_id += 1
        cur[i:i + 1] = [a, b]
    return cur, moves


def diff(old, new):
    """Plain list of what a change would do, for the preview."""
    o = {s["id"]: s for s in old}
    nw = {s["id"]: s for s in new}
    out = []
    for sid, s in nw.items():
        if sid not in o:
            out.append(f"new scene {sid}: {s.get('title')}")
        else:
            ch = [k for k in ("title", "location", "light", "script_excerpt") if (o[sid].get(k) or "") != (s.get(k) or "")]
            if ch:
                out.append(f"scene {sid} changes: {', '.join(ch)}")
        out.extend(f"scene {sid}: {n}" for n in s.get("merge_notes") or [] if n not in (o.get(sid) or {}).get("merge_notes", []))
    for sid, s in o.items():
        if sid not in nw:
            out.append(f"scene {sid} ({s.get('title')}) is merged into the scene before it" if s else f"scene {sid} removed")
    return out


# ---------------------------------------------------------------- director: prompt-field proposals (free, rule-based)
def fill_fields(scene, library):
    """Proposals for the scene's prompt fields from its script lines and the episode sentences. Never overwrites by itself."""
    text = str(scene.get("script_excerpt") or "").lower()
    lights = (library or {}).get("lights") or {}
    pf = {}
    if scene.get("light") and scene["light"] not in lights:
        pf["lighting"] = f"{scene.get('time_of_day') or scene['light']} light, the same for the whole shot".strip().capitalize()
    amb = [v for w, v in AMBIENCE_WORDS if w in text]
    if amb:
        pf["ambience"] = "; ".join(dict.fromkeys(amb))
    sfx = [v for w, v in SFX_WORDS if w in text]
    if sfx:
        pf["sfx"] = ", ".join(list(dict.fromkeys(sfx))[:3])
    if scene.get("light") in ("dawn", "morning") and "never to daylight" not in str((scene.get("prompt_fields") or {}).get("lighting_change", "")):
        pf["lighting_change"] = "the light may brighten slightly, never to full daylight"
    lines = [l for l in str(scene.get("script_excerpt") or "").split("\n")[1:] if l.strip()]
    if lines:
        pf["direction"] = (lines[0][:200]).rstrip(".") + "."
    return pf
