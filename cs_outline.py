"""Outline step (v3): logline, beats, scenes with the cast and places they need, ?Name placeholders,
binding placeholders to real Cast and World entries, scene blocking and the action line derived
from where the characters stand. Pure functions: nothing here writes a file or queues anything.
"""
import copy
import math
import re

try:
    from . import cs_planner as P
except ImportError:  # plain import in tests
    import cs_planner as P

PH = "?"


def is_placeholder(ref):
    return isinstance(ref, str) and ref.startswith(PH)


def ph_name(ref):
    return ref[1:].strip() if is_placeholder(ref) else str(ref or "")


def make_placeholder(name):
    name = re.sub(r"\s+", " ", str(name or "").strip().lstrip(PH)).strip()
    return PH + name if name else ""


def _slug(t):
    return re.sub(r"[^a-z0-9_]+", "_", str(t or "").lower()).strip("_")[:40]


def _norm(t):
    return re.sub(r"^(the|a|an)\s+", "", re.sub(r"\s+", " ", str(t or "").strip().lower()))


# ------------------------------------------------------------------ resolution
def resolve_cast(project, ref):
    """Cast id for a ref (an id or ?Name), or None when it is not in Cast yet."""
    if not ref:
        return None
    cast = [c for c in (project or {}).get("cast", []) or [] if isinstance(c, dict)]
    if not is_placeholder(ref):
        return ref if any(c.get("id") == ref for c in cast) else None
    n = _norm(ph_name(ref))
    for c in cast:
        if n and n in (_norm(c.get("id")), _norm(c.get("name")), _norm(c.get("flow_name", "")).lstrip("@"), _norm(_slug(c.get("name")))):
            return c.get("id")
    for c in cast:  # "Hanuman" matches a card named "Baby Hanuman" only when exactly one card contains it
        pass
    hits = [c.get("id") for c in cast if n and re.search(r"\b" + re.escape(n) + r"\b", _norm(c.get("name")))]
    return hits[0] if len(hits) == 1 else None


def resolve_location(project, ref):
    if not ref:
        return None
    world = [w for w in (project or {}).get("world", []) or [] if isinstance(w, dict)]
    if not is_placeholder(ref):
        return ref if any(w.get("id") == ref for w in world) else None
    n = _norm(ph_name(ref))
    for w in world:
        if n and n in (_norm(w.get("id")), _norm(w.get("name")), _norm(_slug(w.get("name")))):
            return w.get("id")
    hits = [w.get("id") for w in world if n and re.search(r"\b" + re.escape(n) + r"\b", _norm(w.get("name")))]
    return hits[0] if len(hits) == 1 else None


def display_name(project, ref):
    cid = resolve_cast(project, ref)
    if cid:
        for c in project.get("cast", []):
            if c.get("id") == cid:
                return c.get("name") or cid
    return ph_name(ref)


def location_name(project, ref):
    lid = resolve_location(project, ref)
    if lid:
        for w in project.get("world", []):
            if w.get("id") == lid:
                return w.get("name") or lid
    return ph_name(ref)


def _cid(c):
    return c.get("id") if isinstance(c, dict) else c


def shot_placeholders(project, shot):
    """What a shot still needs before Frames: ['cast:?Hanuman', 'location:?Cave', ...]. Empty = ready."""
    out = []
    for c in shot.get("cast", []) or []:
        ref = _cid(c)
        if ref and not resolve_cast(project, ref) or (ref and is_placeholder(ref)):
            out.append("cast:" + (ref if is_placeholder(ref) else PH + str(ref)))
    loc = shot.get("location") or ""
    if loc and (is_placeholder(loc) or not resolve_location(project, loc)):
        out.append("location:" + (loc if is_placeholder(loc) else PH + loc))
    return out


def unresolved(project):
    """Placeholders still waiting for a Cast card or a World place, with the scenes and shots that use them."""
    cast, locs = {}, {}

    def add(d, ref, where):
        name = ph_name(ref)
        e = d.setdefault(name.lower(), {"name": name, "ref": make_placeholder(name), "scenes": [], "shots": []})
        k = "shots" if where[0] == "shot" else "scenes"
        if where[1] not in e[k]:
            e[k].append(where[1])

    for sc in project.get("scenes", []) or []:
        needs = sc.get("needs") or {}
        for ref in needs.get("cast", []) or []:
            if ref and not (resolve_cast(project, ref) and not is_placeholder(ref)):
                if not resolve_cast(project, ref) or is_placeholder(ref):
                    add(cast, ref, ("scene", sc.get("id")))
        ref = needs.get("location")
        if ref and (is_placeholder(ref) or not resolve_location(project, ref)):
            add(locs, ref, ("scene", sc.get("id")))
    for s in project.get("shots", []) or []:
        for item in shot_placeholders(project, s):
            kind, ref = item.split(":", 1)
            add(cast if kind == "cast" else locs, ref, ("shot", s.get("id")))
    for d in (cast, locs):  # a placeholder that already matches a card is "ready to bind", not missing
        for e in d.values():
            e["bindable"] = bool((resolve_cast if d is cast else resolve_location)(project, e["ref"]))
    return {"cast": list(cast.values()), "locations": list(locs.values())}


def bind(project):
    """Swap every ?Name that now matches a Cast card or World place for its id. Returns (copy, changes)."""
    p = copy.deepcopy(project)
    changes = []
    for sc in p.get("scenes", []) or []:
        needs = sc.get("needs") or {}
        new = []
        for ref in needs.get("cast", []) or []:
            cid = resolve_cast(p, ref) if is_placeholder(ref) else None
            if cid:
                changes.append(f"Scene {sc.get('id')}: {ph_name(ref)} → cast {cid}")
            new.append(cid or ref)
        if needs:
            needs["cast"] = new
        ref = needs.get("location")
        if is_placeholder(ref):
            lid = resolve_location(p, ref)
            if lid:
                needs["location"] = lid
                changes.append(f"Scene {sc.get('id')}: {ph_name(ref)} → place {lid}")
        bl = sc.get("blocking") or {}
        for k in list(bl.keys()):
            if is_placeholder(k):
                cid = resolve_cast(p, k)
                if cid and cid not in bl:
                    bl[cid] = bl.pop(k)
        if is_placeholder(sc.get("look_at")):
            cid = resolve_cast(p, sc["look_at"])
            if cid:
                sc["look_at"] = cid
    for s in p.get("shots", []) or []:
        for c in s.get("cast", []) or []:
            ref = _cid(c)
            if is_placeholder(ref):
                cid = resolve_cast(p, ref)
                if cid:
                    if isinstance(c, dict):
                        c["id"] = cid
                    changes.append(f"{s.get('id')}: {ph_name(ref)} → cast {cid}")
        s["cast"] = [({"id": c, "position": ""} if isinstance(c, str) else c) for c in s.get("cast", []) or []]
        if is_placeholder(s.get("location")):
            lid = resolve_location(p, s["location"])
            if lid:
                changes.append(f"{s.get('id')}: {ph_name(s['location'])} → place {lid}")
                s["location"] = lid
        if isinstance(s.get("look_refs"), dict):
            for k in list(s["look_refs"].keys()):
                if is_placeholder(k):
                    cid = resolve_cast(p, k)
                    if cid:
                        s["look_refs"][cid] = s["look_refs"].pop(k)
    return p, changes


# ------------------------------------------------------------------ scenes, blocking, axis
def get_scene(project, scene_id):
    for sc in project.get("scenes", []) or []:
        if str(sc.get("id")) == str(scene_id):
            return sc
    return None


def get_world(project, ref):
    lid = resolve_location(project, ref)
    for w in project.get("world", []) or []:
        if w.get("id") == lid:
            return w
    return None


def blocking_pos(project, scene, ref):
    bl = (scene or {}).get("blocking") or {}
    if ref in bl:
        return list(bl[ref])
    cid = resolve_cast(project, ref)
    if cid and cid in bl:
        return list(bl[cid])
    for k, v in bl.items():
        if is_placeholder(k) and resolve_cast(project, k) and resolve_cast(project, k) == cid:
            return list(v)
        if is_placeholder(ref) and _norm(ph_name(k)) == _norm(ph_name(ref)):
            return list(v)
    return None


def landmark_xy(loc, lid):
    for lm in (loc or {}).get("landmarks", []) or []:
        if lm.get("id") == lid and lm.get("xy") is not None:
            return list(lm["xy"])
    return None


def place_centre(loc):
    pts = [lm["xy"] for lm in (loc or {}).get("landmarks", []) or [] if lm.get("xy") is not None]
    pts = [p for p in pts if math.hypot(p[0], p[1]) < 80] or pts
    if not pts:
        return [0.0, 0.0]
    return [round(sum(p[0] for p in pts) / len(pts), 2), round(sum(p[1] for p in pts) / len(pts), 2)]


def _valid_axis(ax):
    try:
        return isinstance(ax, dict) and len(ax["a"]) == 2 and len(ax["b"]) == 2 and \
            (float(ax["a"][0]), float(ax["a"][1]), float(ax["b"][0]), float(ax["b"][1])) and \
            (ax["a"][0], ax["a"][1]) != (ax["b"][0], ax["b"][1])
    except Exception:
        return False


def effective_axis(project, scene):
    """The scene's action line: a hand-drawn axis wins; otherwise the line between the first two
    characters' marks (or the first character and what they look at)."""
    if not scene:
        return None
    ax = scene.get("axis")
    if _valid_axis(ax) and not ax.get("derived"):
        return {"a": [float(ax["a"][0]), float(ax["a"][1])], "b": [float(ax["b"][0]), float(ax["b"][1])], "derived": False}
    needs = scene.get("needs") or {}
    refs = list(needs.get("cast", []) or [])
    for k in (scene.get("blocking") or {}).keys():
        if k not in refs and not any(resolve_cast(project, r) and resolve_cast(project, r) == resolve_cast(project, k) for r in refs):
            refs.append(k)
    pts = []
    for r in refs:
        xy = blocking_pos(project, scene, r)
        if xy is not None:
            pts.append((r, xy))
        if len(pts) == 2:
            break
    if len(pts) == 1 and scene.get("look_at"):
        loc = get_world(project, needs.get("location"))
        t = landmark_xy(loc, scene["look_at"]) or blocking_pos(project, scene, scene["look_at"])
        if t is not None:
            pts.append((scene["look_at"], t))
    if len(pts) == 2 and tuple(pts[0][1]) != tuple(pts[1][1]):
        return {"a": [float(pts[0][1][0]), float(pts[0][1][1])], "b": [float(pts[1][1][0]), float(pts[1][1][1])],
                "derived": True, "from": [pts[0][0], pts[1][0]]}
    if _valid_axis(ax):
        return {"a": list(ax["a"]), "b": list(ax["b"]), "derived": bool(ax.get("derived"))}
    return None


def wardrobe_for(card, scene_id):
    """The look a character wears in a scene: exact scene key, then '*'/'all'/'default', then the only entry."""
    w = (card or {}).get("wardrobe") or {}
    if not isinstance(w, dict) or not w:
        return ""
    for k in (str(scene_id), "*", "all", "default"):
        if w.get(k):
            return str(w[k]).strip()
    if len(w) == 1:
        return str(next(iter(w.values()))).strip()
    return ""


def scene_context(project, scene_id):
    """Everything the planner needs about one outline scene, with placeholders kept as ?Name."""
    sc = get_scene(project, scene_id)
    if not sc:
        return None
    needs = sc.get("needs") or {}
    refs = [r for r in needs.get("cast", []) or [] if r]
    loc_ref = needs.get("location") or ""
    loc = get_world(project, loc_ref) if loc_ref else None
    cast = []
    for r in refs:
        cid = resolve_cast(project, r)
        card = next((c for c in project.get("cast", []) if c.get("id") == cid), None) if cid else None
        cast.append({"ref": cid or (r if is_placeholder(r) else make_placeholder(r)), "bound": bool(cid), "name": display_name(project, r),
                     "locked": bool(card and card.get("identity_locked")), "look": wardrobe_for(card, sc.get("id")) if card else "",
                     "xy": blocking_pos(project, sc, r)})
    return {"scene": sc, "cast": cast, "location_ref": (loc.get("id") if loc else (loc_ref if is_placeholder(loc_ref) else make_placeholder(loc_ref) if loc_ref else "")),
            "location": loc, "location_name": location_name(project, loc_ref) if loc_ref else "", "axis": effective_axis(project, sc),
            "side": (sc.get("camera_side") or "A"), "centre": place_centre(loc)}


# ------------------------------------------------------------------ outline suggestion (rules, no network)
BEATS = [
    ("setup", "Meet {hero} in {place}."),
    ("turn", "A change: {hero} meets {object_a}."),
    ("pressure", "{Hero} struggles with {object}; the stakes rise."),
    ("peak", "The decisive moment: {hero} and {object}."),
    ("after", "After: {hero} is changed."),
]
SHAPES = {1: ["peak"], 2: ["setup", "peak"], 3: ["setup", "turn", "peak"], 4: ["setup", "turn", "pressure", "peak"],
          5: ["setup", "turn", "pressure", "peak", "after"]}
_INT = re.compile(r"\b(cave|room|house|hut|temple|palace|hall|kitchen|inside|interior|shop|car|train|office|bedroom|tavern|inn|cottage|library|cellar|attic|shrine|monastery|barn|stable)\b", re.I)


def _title_case(s):
    return " ".join(w[:1].upper() + w[1:] for w in str(s or "").split())


def name_from_np(np_):
    s = re.sub(r"^(the|a|an|some|this|that|his|her|their|my|our)\s+", "", P._clean(np_), flags=re.I)
    return _title_case(s) if s else ""


_VERB_BASE = """find meet hide search beg chase flee escape fight argue steal save protect discover enter leave return ask tell
give take follow hunt carry climb cross run walk wait watch face confront help rescue guard attack lose win build break open close
bring send call warn try want learn teach love hate betray trick challenge defeat kill wake sleep dream pray sing dance travel arrive
go come see look hear keep hold make become refuse accept plead plan prepare race sail fly leap jump fall swim ride drive catch throw
push pull lift drop sell buy trade cook eat drink write read paint play fix heal cure curse bless spare swallow sneak creep tear burst
storm rush hurry wander roam grab seize chases begs tries needs need fear dare decide promise vow beg cry scream whisper shout laugh
reach stop start finish defend obey disobey rescue lure track spy pursue capture free kidnap ambush hold""".split()


def _verb_forms(v):
    if v.endswith("y") and v[-2:-1] not in "aeiou":
        yield v[:-1] + "ies"
    elif re.search(r"(s|sh|ch|x|z|o)$", v):
        yield v + "es"
    yield v + "s"
    yield v


_VERBS = {f for v in _VERB_BASE for f in _verb_forms(v)}
_DET = {"a", "an", "the", "some", "this", "that", "these", "those", "his", "her", "their", "my", "our", "its", "your", "one", "two",
        "three", "four", "five", "several", "many", "every", "each", "no"}
_POSS = {"his", "her", "their", "my", "our", "its", "your"}
_PERSON = set("""baby son daughter child children kid mother father mom dad brother sister wife husband friend friends king queen prince
princess sage monk god goddess demon demons man woman men women boy girl boys girls guard guards soldier soldiers thief thieves hunter
hunters villager villagers teacher student master servant stranger strangers dog cat horse monkey tiger lion bird dragon witch wizard
priest priestess warrior warriors hero villain grandmother grandfather grandma grandpa uncle aunt cousin twin twins lover rival
enemy captain sailor farmer merchant traveller traveler child orphan spirit ghost giant elder elders chief ruler emperor army""".split())
_PLACE = set("""forest woods cave temple village river city town house home hut palace hall market sea ocean mountain mountains hill
hills desert field fields garden kitchen room street road bridge castle tower school shop tavern inn beach island jungle lake sky
valley shrine court courtyard camp harbour harbor station train ship boat library office ruins cliff well grove clearing battlefield
cottage farm barn stable monastery ashram fort gate gates throne cellar attic rooftop roof alley square bazaar port shore cave
storm""".split()) - {"storm"}
_PREP = {"in", "at", "inside", "into", "through", "across", "near", "on", "under", "beyond", "within", "outside", "from", "to",
         "toward", "towards", "around", "over", "by", "beside", "behind", "along", "past"}
_CLAUSE = re.compile(r"\s*(?:[,;]|\bwhile\b|\bwhen\b|\bbut\b|\bas\b|\buntil\b|\bafter\b|\bbefore\b|\band then\b|\bso that\b|\bso\b|\bbecause\b|\bmeanwhile\b)\s*", re.I)


def _toks(t):
    return re.findall(r"[A-Za-z][A-Za-z'\-]*", t or "")


def _np_back(toks, i):
    """Noun phrase ending at toks[i]: walk back over adjectives until a determiner, preposition or verb."""
    j = i
    while j - 1 >= 0 and toks[j - 1].lower() not in _DET | _PREP | _VERBS and toks[j - 1].lower() not in ("and", "or", "with"):
        j -= 1
        if i - j >= 2:
            break
    poss = j - 1 >= 0 and toks[j - 1].lower() in _POSS
    return " ".join(toks[j:i + 1]), poss


def _strip_num(name):
    return re.sub(r"^(One|Two|Three|Four|Five|Several|Many)\s+", "", name)


def _clause(text):
    toks = _toks(text)
    if not toks:
        return None
    vi = None
    for i, t in enumerate(toks):
        lw = t.lower()
        if i == 0:
            continue
        prev = toks[i - 1].lower()
        if lw in _VERBS and prev not in _DET:
            vi = i
            break
        if lw.endswith("s") and not lw.endswith("ss") and len(lw) > 3 and prev not in _DET and lw not in _PERSON | _PLACE and not t[0].isupper():
            vi = i
            break
    subj = toks[:vi] if vi else []
    rest = toks[vi + 1:] if vi else toks
    people, places = [], []
    # people: capitalised names and person nouns in the rest
    for i, t in enumerate(rest):
        lw = t.lower()
        if lw in _PERSON:
            np_, poss = _np_back(rest, i)
            people.append((name_from_np(np_), poss))
        elif t[0].isupper() and lw not in _DET and lw not in _PLACE and (i == 0 or rest[i - 1].lower() not in _PREP):
            people.append((t, False))
    # places: noun phrases after a preposition first (where it happens), then a place noun as the object
    first_prep = next((i for i, t in enumerate(rest) if t.lower() in _PREP), len(rest))
    after, before = [], []
    for i, t in enumerate(rest):
        lw = t.lower()
        if lw in _PLACE:
            np_, _ = _np_back(rest, i)
            (after if i > first_prep else before).append(name_from_np(np_))
        elif t[0].isupper() and i > 0 and rest[i - 1].lower() in _PREP and lw not in _DET:
            after.append(t)
    places = after + before
    obj_toks = []
    for t in rest:
        if t.lower() in _PREP:
            break
        obj_toks.append(t)
    obj = re.sub(r"\s*\b(every|each|one|that|this|at|by|all)\s+(morning|night|day|evening|dawn|dusk|week|year)\b.*$", "", " ".join(obj_toks), flags=re.I)
    obj_toks = obj.split()
    return {"subject": " ".join(subj), "verb": toks[vi] if vi else "", "object": " ".join(obj_toks),
            "people": people, "places": places, "text": P._clean(text)}


def analyse_logline(logline):
    """Rule-based reading of a one-line story: who, the other people, where. Best effort; everything stays editable."""
    parts = [x for x in _CLAUSE.split(P._clean(logline)) if x and x.strip()]
    clauses = [c for c in (_clause(x) for x in parts) if c]
    hero = ""
    for c in clauses:
        if c["subject"]:
            hero = _strip_num(name_from_np(c["subject"]))
            break
    if not hero and clauses:
        hero = next((n for n, _ in clauses[0]["people"]), "")
    others, family = [], []
    for k, c in enumerate(clauses):
        if k and c["subject"]:
            n = _strip_num(name_from_np(c["subject"]))
            if n and n != hero and n not in others:
                others.append(n)
        for n, poss in c["people"]:
            if not n or n == hero or n in others or n in family:
                continue
            (family if poss and k == 0 else others).append(n)
    places = []
    for c in clauses:
        for pl in c["places"]:
            if pl and pl not in places:
                places.append(pl)
    return {"hero": hero, "family": family, "others": others, "places": places, "clauses": clauses}


def suggest_outline(logline, target_s=60, scenes=3, start_id=None):
    """Rule-based beats and scene list from a one-line story. Everything is editable afterwards."""
    a = analyse_logline(logline)
    if not a["hero"]:
        raise ValueError("Say who the story is about (for example: Hanuman, a boy, the old woman).")
    n = max(1, min(int(scenes or 3), 5))
    hero, fam, oth = a["hero"], a["family"], a["others"]
    cl = a["clauses"]
    home = a["places"][0] if a["places"] else ""
    away = a["places"][1] if len(a["places"]) > 1 else home
    hero_l = ("the " + hero.lower()) if not hero[:1].isupper() or " " in hero or hero.lower() in _PERSON or hero.split()[-1].lower() in _PERSON else hero
    if hero[:1].isupper() and hero.split()[-1].lower() not in _PERSON and not any(w.lower() in _DET for w in hero.split()):
        hero_l = hero  # a proper name
    plural = hero.lower().endswith("s") and hero.split()[-1].lower() in _PERSON
    meets, faces = ("meet", "face") if plural else ("meets", "faces")
    other = oth[0] if oth else ""
    other_l = ("the " + other.lower()) if other and other.split()[-1].lower() in _PERSON else other
    second = next((c for c in cl[1:] if c["subject"]), None)
    obj = (cl[0]["object"] if cl else "") or ""

    def sent(t):
        t = re.sub(r"\s+", " ", t).strip()
        return t[:1].upper() + t[1:] + ("" if t.endswith(".") else ".")

    def first_clause():
        c = cl[0]
        return sent(re.sub(r"^(A|An|Some)\s", "The ", c["text"])) if c["subject"] else sent(f"Meet {hero_l}")
    text = {
        "setup": first_clause() if cl else sent(f"Meet {hero_l}"),
        "turn": sent("Meanwhile, " + re.sub(r"^(A|An|The)\s", lambda m: m.group(1).lower() + " ", second["text"])) if second
        else sent(f"A change: {hero_l} {meets} {other_l or P._with_article(obj) or 'something new'}"),
        "pressure": sent(f"{other_l or 'The danger'} closes in on {hero_l}") if other_l else sent(f"{hero_l} struggles; the stakes rise"),
        "peak": sent(f"The decisive moment: {hero_l} {faces} {other_l}") if other_l else sent(f"The decisive moment: {hero_l} and {P._definite(obj) if obj else 'the goal'}"),
        "after": sent(f"After: {hero_l} is changed"),
    }
    cast_for = {
        "setup": [hero] + fam,
        "turn": ([second and _strip_num(name_from_np(second["subject"]))] if second else [hero] + oth[:1]),
        "pressure": [hero] + fam + oth[:1],
        "peak": [hero] + fam + oth,
        "after": [hero] + fam,
    }
    place_for = {"setup": home, "turn": away if second else home, "pressure": home, "peak": home, "after": home}
    keys = SHAPES[n]
    per = round(float(target_s or 60) / n, 1)
    sid0 = int(start_id or 1)
    out_scenes, beats = [], []
    for i, k in enumerate(keys):
        sid = sid0 + i
        loc = place_for[k]
        slug = (("INT. " if _INT.search(loc) else "EXT. ") + loc.upper() + (" - DAY" if i < n - 1 else " - DUSK")) if loc else ""
        refs = []
        for nm in cast_for[k]:
            if nm and make_placeholder(nm) not in refs:
                refs.append(make_placeholder(nm))
        beats.append({"id": f"b{i + 1}", "text": text[k], "scene": sid, "kind": k})
        out_scenes.append({"id": sid, "title": text[k].rstrip(".")[:60], "idea": text[k], "slug": slug, "target_s": per,
                           "needs": {"cast": refs, "location": make_placeholder(loc) if loc else ""}, "blocking": {}, "look_at": "",
                           "arc": "", "pattern": "", "rhythm": "", "geography": "", "axis": None,
                           "anchors": {"emotion": "", "motif": "", "object": "", "break": "", "final_image": ""}})
    return {"logline": P._clean(logline), "beats": beats, "scenes": out_scenes,
            "parsed": {"hero": hero, "family": fam, "others": oth, "places": a["places"]},
            "cast_needed": sorted({r for sc in out_scenes for r in sc["needs"]["cast"]}),
            "locations_needed": sorted({sc["needs"]["location"] for sc in out_scenes if sc["needs"]["location"]})}
