"""Plan scene: turn a one-sentence idea into a cinematic shot list. Rule-based, no network.

Shot grammar adapted from Visual Skills by Serge Shima (github.com/smixs/visual-skills),
CC BY 4.0, changes made (see cs_grammar.py and NOTICE).
"""
import math
import re

try:
    from . import cs_grammar as G
    from . import cs_camera as CAM
    from . import cs_coverage as COV
    from . import cs_prompting as PR
except ImportError:
    import cs_grammar as G
    import cs_camera as CAM
    import cs_coverage as COV
    import cs_prompting as PR

_ART = r"(?:a|an|the|some|this|that|his|her|their|my|our)"
_PREP = r"(?:in|at|on|inside|near|through|under|beside|behind|by|across|within|among|into|over)"
_VERBS = sorted({w for _, ws in G.ARC_SIGNALS for w in ws if " " not in w}, key=len, reverse=True)
_HE = {"boy", "man", "father", "king", "prince", "son", "brother", "monk", "old man", "he", "grandfather", "warrior", "sage", "god"}
_SHE = {"girl", "woman", "mother", "queen", "princess", "daughter", "sister", "she", "grandmother", "goddess"}


def _clean(t):
    return re.sub(r"\s+", " ", (t or "").strip().strip(".!?,;:")).strip()


def parse_idea(text):
    """'a boy finds an old temple in the forest' -> hero/verb/object/place (best effort)."""
    t = _clean(text)
    out = {"hero": "", "verb": "", "object": "", "place": ""}
    if not t:
        return out
    low = t.lower()
    verb_re = r"\b(" + "|".join(re.escape(v) for v in _VERBS) + r")\b"
    m = re.search(verb_re, low)
    if not m:
        # no known verb: "<hero> <verb> ..." -> take first word after a noun phrase
        m = re.match(r"^((?:" + _ART + r"\s+)?(?:\w+\s+){0,2}?\w+)\s+(\w+s)\b", low)
        if not m:
            out["hero"] = t
            return out
        vstart, vend = m.start(2), m.end(2)
    else:
        vstart, vend = m.start(1), m.end(1)
    out["verb"] = t[vstart:vend].lower()
    out["hero"] = _clean(t[:vstart])
    rest = t[vend:]
    pm = re.search(r"\s" + _PREP + r"\s+(.+)$", rest, re.I)
    if pm:
        out["object"] = _clean(rest[:pm.start()])
        out["place"] = _clean(pm.group(1))
    else:
        out["object"] = _clean(rest)
    out["object"] = re.sub(r"^(to|toward|towards|into|onto|for|up to)\s+", "", out["object"], flags=re.I)
    return out


def _definite(np_):
    """'a boy' -> 'the boy'; keeps names and 'the ...'."""
    s = _clean(np_)
    if not s:
        return s
    m = re.match(r"^(a|an|some)\s+(.+)$", s, re.I)
    if m:
        return "the " + m.group(2)
    return s


def _with_article(np_):
    s = _clean(np_)
    if not s:
        return s
    if re.match(r"^" + _ART + r"\s", s, re.I) or s[0].isupper():
        return s
    return "the " + s


def _pronouns(hero):
    words = set(re.findall(r"[a-z]+", hero.lower()))
    if words & _HE:
        return "he", "his", "him"
    if words & _SHE:
        return "she", "her", "her"
    return None


def choose_arc(verb, text=""):
    low = " " + (text or "").lower() + " "
    v = (verb or "").lower()
    for arc, words in G.ARC_SIGNALS:
        if v and v in words:
            return arc
    for arc, words in G.ARC_SIGNALS:
        for w in words:
            if re.search(r"\b" + re.escape(w) + r"\b", low):
                return arc
    return G.DEFAULT_ARC


def _cap(s):
    return s[:1].upper() + s[1:] if s else s


def _title(s):
    s = re.sub(r"^(the|a|an)\s+", "", s or "", flags=re.I)
    return _cap(s)


def _fill(text, ctx):
    try:
        return re.sub(r"\s+", " ", text.format(**ctx)).strip()
    except (KeyError, IndexError):
        return text


def fit_lengths(weights, target_s, min_s=None, max_s=None):
    """Scale rhythm weights to target_s (0.1 s), remainder on the longest; clamp to max_s."""
    tot = sum(weights) or 1.0
    raw = [w * target_s / tot for w in weights]
    out = [round(x, 1) for x in raw]
    if max_s:
        over = 0.0
        for i, x in enumerate(out):
            if x > max_s:
                over += x - max_s
                out[i] = max_s
        i = 0
        while over > 1e-6 and i < len(out):
            room = max_s - out[i]
            if room > 0:
                add = min(room, over)
                out[i] = round(out[i] + add, 1)
                over -= add
            i += 1
    diff = round(target_s - sum(out), 1)
    if abs(diff) >= 0.05:
        j = max(range(len(out)), key=lambda k: out[k])
        if not (max_s and out[j] + diff > max_s + 1e-6):
            out[j] = round(out[j] + diff, 1)
    return out


def _model(project, model_id=None):
    models = ((project or {}).get("settings") or {}).get("models") or []
    mid = model_id or (project or {}).get("default_model")
    for m in models:
        if m.get("id") == mid:
            return m
    return models[0] if models else {"id": "", "min_shot_s": 1, "max_shot_s": 60}


def _light(project, location):
    for w in (project or {}).get("world", []) or []:
        if w.get("id") == location and w.get("light_line"):
            return _clean(w["light_line"]).rstrip(".").lower()
    return "first light"


def template(arc):
    return G.TEMPLATES.get(arc) or COV.PATTERNS.get(arc)


_CLOSER = ["EWS", "WS", "MWS", "MS", "MCU", "CU"]


def plan_scene(idea, target_s, project=None, hero=None, object=None, place=None, arc=None, count=None,
               location=None, standpoint=None, cast=None, scene_id=None, model=None, id_prefix="SH", start_index=None,
               scene_ctx=None, look=None, extend=False):
    """Return {parsed, arc, template, shots, scene, notes}. Pure: does not change the project.

    scene_ctx (v3, from cs_outline.scene_context) makes the plan cast- and world-aware: who is in each
    shot, which World camera takes it, the lens, the side of the action line and the look per scene."""
    sc_cast = (scene_ctx or {}).get("cast") or []
    if scene_ctx:
        sc = scene_ctx.get("scene") or {}
        idea = idea or sc.get("idea") or sc.get("title") or sc.get("slug") or ""
        hero = hero or (sc_cast[0]["name"] if sc_cast else None)
        place = place or scene_ctx.get("location_name") or None
        if not target_s:
            target_s = sc.get("target_s") or 0
        if scene_id is None:
            scene_id = sc.get("id")
    parsed = parse_idea(idea)
    for k, v in (("hero", hero), ("object", object), ("place", place)):
        if v:
            parsed[k] = _clean(v)
    if not parsed["hero"]:
        raise ValueError("Say who the scene is about (for example: a boy).")
    if not (parsed["object"] or parsed["place"]):
        if scene_ctx or arc in COV.PATTERNS:
            parsed["place"] = parsed["place"] or "the place"
        else:
            raise ValueError("Say what they find or face, or where it happens.")
    if not template(arc):
        arc = choose_arc(parsed["verb"], idea)
        if len(sc_cast) >= 2 and arc != "conflict":
            arc = "two_hander" if len(sc_cast) == 2 else "group_three"
    tpl = template(arc)
    m = _model(project, model)
    min_s, max_s = float(m.get("min_shot_s") or 1), float(m.get("max_shot_s") or 60)
    target_s = float(target_s or 0) or 30.0
    slots = list(tpl["slots"])
    cap = max(3, int(target_s // max(min_s, 2.0)))
    want = int(count) if count else len(slots)
    if extend and want > len(slots):  # v7 director: longer scenes repeat the middle beats (pressure, reaction) up to 12 shots
        want = min(want, 12)
        mid = [s for s in slots[1:-1] if s["priority"] < 9] or slots[1:-1] or slots
        k = 0
        while len(slots) < want:
            base, rep = mid[k % len(mid)], k // len(mid) + 1
            src = dict(base, key=base["key"] + f"_x{k + 1}")
            # a repeated beat is not a copy: come closer each time, alternate the camera height, name it apart
            if src["size"] in _CLOSER:
                src["size"] = _CLOSER[min(len(_CLOSER) - 1, _CLOSER.index(src["size"]) + rep)]
            if src["angle"] == "eye" and k % 3 == 1:
                src["angle"] = "low"
            src["title"] = base["title"] + (", closer", ", closer still", ", held")[min(rep - 1, 2)]
            slots.insert(len(slots) - 1, src)
            k += 1
    else:
        want = max(3, min(want, len(slots), 9))
    if not count:
        want = min(want, cap)
    while len(slots) > want:
        drop = min((s for s in slots if s["priority"] < 9), key=lambda s: s["priority"], default=None)
        if drop is None:
            break
        slots.remove(drop)
    lengths = fit_lengths([s["weight"] for s in slots], target_s, None, max_s)

    hero_def = _definite(parsed["hero"])
    obj_a = _with_article(parsed["object"]) if parsed["object"] else _with_article(parsed["place"])
    obj = _definite(obj_a)
    plc = _with_article(parsed["place"]) if parsed["place"] else "the place"
    pr = _pronouns(hero_def)
    pron, poss, objp = pr if pr else (hero_def, hero_def + "'s", hero_def)
    ctx = {
        "hero": hero_def, "Hero": _cap(hero_def), "object": obj, "object_a": obj_a, "Object_cap": _cap(obj), "place": plc, "Place_cap": _cap(plc),
        "light": _light(project, location), "pron": pron, "Pron": _cap(pron), "poss": poss, "Poss_cap": _cap(poss),
        "obj_pron": objp, "place_title": _cap(plc), "Object_title": _cap(obj),
    }
    other = sc_cast[1]["name"] if len(sc_cast) > 1 else "the other"
    ctx.update({"other": other, "Other": _cap(other)})
    if parsed["object"] == "" and arc in COV.PATTERNS:
        ctx.update({"object": "the thing between them", "object_a": "the thing between them", "Object_title": "The thing between them"})
    existing = [s.get("id") for s in (project or {}).get("shots", [])]
    n0 = start_index if start_index is not None else len(existing)
    sid = scene_id if scene_id is not None else (max([int(s.get("scene", 0) or 0) for s in (project or {}).get("shots", [])] or [0]) + 1)
    shots, notes = [], []
    for i, (slot, L) in enumerate(zip(slots, lengths)):
        n = n0 + i + 1
        new_id = f"{id_prefix}{n:02d}"
        while new_id in existing:
            n += 1
            new_id = f"{id_prefix}{n:02d}"
        existing.append(new_id)
        size, angle, move = slot["size"], slot["angle"], slot["move"]
        framing = G.SIZES[size][2] + (", " + G.ANGLES[angle][2] if angle != "eye" else ", eye level")
        reason = _fill(slot["move_reason"], ctx)
        shot = {
            "id": new_id, "scene": sid, "order": n, "title": _fill(slot["title"], ctx), "length_s": L,
            "location": location or "", "standpoint": standpoint or "",
            "cast": [dict(c) if isinstance(c, dict) else {"id": c, "position": ""} for c in (cast or [])],
            "action": _fill(slot["action"], ctx), "camera_move": _fill(slot["camera_move"], ctx), "framing": framing, "lens": "",
            "dialogue": [], "sound": "", "light_as_seen": "",
            "purpose": f"{slot['job']}: {reason}", "cut": slot.get("cut", "cut"),
            "start_frame": "", "end_frame": "", "refs": [], "model": None, "seed": 1, "negatives": [], "prompt_notes": [],
            "prompt_override": "", "status": "planned (Plan scene)", "takes": [], "approved_take": None,
            "trim_in_s": 0, "trim_out_s": 0,
            "size": size, "angle": angle, "move": move, "move_reason": reason, "function": slot["function"], "job": slot["job"],
            "beat": _fill(slot.get("beat", ""), ctx), "emotion": slot.get("emotion", ""),
            "eye_trace": _fill(slot.get("eye_trace", ""), ctx), "composition": "",
            "final_image": _fill(slot.get("final_image", ""), ctx), "gaze": slot.get("gaze", ""), "screen_direction": "",
            "crosses_line_ok": False,
            "planner": {"source": "rules", "template": arc, "slot": slot["key"], "version": G.VERSION,
                        "suggested": ["action", "emotion", "eye_trace"]},
        }
        if L < min_s - 1e-6:
            notes.append(f"{new_id} is {L:g} s, under the model minimum {min_s:g} s: it will be generated at {min_s:g} s and trimmed.")
        shots.append(shot)
    if scene_ctx:
        notes += apply_world(shots, slots, scene_ctx, project or {})
    notes += apply_look(shots, project or {}, look)
    scene = {"id": sid, "title": _cap(_clean(idea))[:60], "idea": _clean(idea), "arc": arc, "pattern": tpl["pattern"],
             "rhythm": ", ".join(f"{x:g}" for x in lengths), "geography": "", "axis": None,
             "anchors": {"emotion": shots[-1]["emotion"] if shots else "", "motif": "", "object": obj, "break": "",
                         "final_image": shots[-1]["final_image"] if shots else ""}}
    if len(slots) < len(tpl["slots"]):
        notes.append(f"{len(tpl['slots']) - len(slots)} shot(s) left out to fit {target_s:g} s with a {min_s:g} s minimum per shot. Ask for more shots or a longer scene to keep them.")
    if scene_ctx:
        keep = scene_ctx.get("scene") or {}
        for k in ("slug", "target_s", "needs", "blocking", "look_at", "camera_side"):
            if k in keep:
                scene[k] = keep[k]
        if keep.get("axis") and not (keep["axis"] or {}).get("derived"):
            scene["axis"] = keep["axis"]
    return {"parsed": parsed, "arc": arc, "template": tpl["label"], "shots": shots, "scene": scene, "notes": notes,
            "total_s": round(sum(lengths), 2), "credit": G.CREDIT, "slots": slots}


# ------------------------------------------------------------------ prompting look (aperture, atmosphere, light)
def apply_look(shots, project, look=None):
    """Give every planned shot the look fields. Atmosphere comes from the dialog, else from the place
    (World card 'atmosphere'), else clear air. Aperture stays 'auto' (from shot size) unless set."""
    look = {k: v for k, v in (look or {}).items() if k in PR.DEFAULTS and v not in (None, "")}
    bad = [f"{k}={v}" for k, v in look.items() if not PR.valid(k, v)]
    notes = [f"Ignored unknown look setting(s): {', '.join(bad)}."] if bad else []
    look = {k: v for k, v in look.items() if PR.valid(k, v)}
    world = {w.get("id"): w for w in project.get("world", []) or []}
    for s in shots:
        o = dict(look)
        w_atm = (world.get(s.get("location")) or {}).get("atmosphere")
        if "atmosphere" not in o and w_atm and PR.valid("atmosphere", w_atm):
            o["atmosphere"] = w_atm
        PR.apply_defaults(s, o)
        notes += PR.respect_notes(project, s)
    return notes


# ------------------------------------------------------------------ v3: cast- and world-aware pass
def _who(slot, cast):
    w = slot.get("who")
    if w == "none":
        return []
    if w == "all":
        return list(cast)
    if w == "B":
        return cast[1:2] or cast[:1]
    if w == "A":
        return cast[:1]
    # grammar templates (single hero): everyone in establishing shots, the hero elsewhere
    if slot.get("function") == "establish" and slot.get("size") in ("EWS", "WS"):
        return list(cast)
    if slot.get("angle") == "pov":
        return []
    return cast[:1]


def _mean(pts):
    pts = [p for p in pts if p is not None]
    if not pts:
        return None
    return [round(sum(p[0] for p in pts) / len(pts), 2), round(sum(p[1] for p in pts) / len(pts), 2)]


def apply_world(shots, slots, ctx, project):
    """Fill who / where / lens / look for planned shots from the scene's Cast and World. Returns notes."""
    notes = []
    cast = ctx.get("cast") or []
    loc = ctx.get("location")
    axis = ctx.get("axis")
    want = ctx.get("side") or "A"
    centre = ctx.get("centre") or [0.0, 0.0]
    prev_sp = None
    virtual = 0
    for shot, slot in zip(shots, slots):
        people = _who(slot, cast)
        shot["cast"] = [{"id": c["ref"], "position": ""} for c in people]
        if slot.get("over") in ("A", "B") and len(cast) >= 2:
            sh = cast[0] if slot["over"] == "A" else cast[1]
            if all(x["id"] != sh["ref"] for x in shot["cast"]):
                # the shoulder we look past is in frame too (back to camera, soft)
                shot["cast"].append({"id": sh["ref"], "position": "foreground shoulder, back to camera"})
        shot["location"] = ctx.get("location_ref") or shot.get("location") or ""
        looks = {c["ref"]: c["look"] for c in people if c.get("look")}
        if looks:
            shot["look_refs"] = looks
        # what the camera must see, and from where
        xy_people = [c.get("xy") for c in people]
        target = _mean(xy_people)
        toward = None
        if slot.get("over") in ("A", "B") and len(cast) >= 2:
            over = cast[0] if slot["over"] == "A" else cast[1]
            toward = over.get("xy")
        if slot.get("angle") == "pov" and cast:
            hero = cast[0]
            look = (ctx.get("scene") or {}).get("look_at")
            tgt = None
            if look:
                try:
                    from . import cs_outline as O
                except ImportError:
                    import cs_outline as O
                tgt = O.landmark_xy(loc, look) or O.blocking_pos(project, ctx.get("scene"), look)
            if tgt is None and len(cast) > 1:
                tgt = cast[1].get("xy")
            target = tgt or centre
            toward = hero.get("xy")
        if target is None:
            target = _mean([c.get("xy") for c in cast]) or centre
        size = shot.get("size") or "MS"
        side_ok = want if (axis and slot.get("function") != "establish") else (want if axis else None)
        cam = CAM.choose_standpoint(loc, target, size, axis, side_ok, avoid=prev_sp if shot.get("size") and slot.get("angle") != "ots" else None) if loc else None
        if cam and toward is not None and slot.get("angle") in ("ots", "pov"):
            import math as _m
            if _m.hypot(cam["xy"][0] - toward[0], cam["xy"][1] - toward[1]) > 2.0:
                cam = None  # an over-the-shoulder needs a camera behind that shoulder
        mm, why = (CAM.lens_for(cam["distance"], size, CAM.lens_from_hfov(cam["hfov_deg"]), loc) if cam else (None, ""))
        if cam and why.startswith("needs"):
            cam = None  # too far for this size even at the longest lens this place allows: move closer instead
        if cam:
            shot["standpoint"] = cam["key"]
            shot.pop("camera", None)
            shot["needs_set_frame"] = not bool(cam.get("set_frame"))
            if why:
                notes.append(f"{shot['id']}: camera '{cam['key']}' ({cam['distance']:g} m away) is {why}.")
            prev_sp = cam["key"]
        else:
            v = CAM.virtual_camera(target, size, axis, want, toward=toward, loc=loc)
            shot["standpoint"] = ""
            shot["camera"] = {"xy": v["xy"], "heading_deg": v["heading_deg"], "hfov_deg": v["hfov_deg"], "virtual": True}
            shot["needs_set_frame"] = True
            mm = v["lens_mm"]
            virtual += 1
            prev_sp = None
        shot["lens_mm"] = int(mm)
        shot["lens"] = f"{int(mm)} mm lens"
        shot["side_of_axis"] = CAM.side_label(axis, (shot.get("camera") or {}).get("xy") or (cam or {}).get("xy") or target) if axis else ""
        shot.setdefault("planner", {})["world"] = {"target": target, "standpoint": shot.get("standpoint") or None,
                                                   "virtual": "camera" in shot, "axis": bool(axis)}
    if not loc and ctx.get("location_ref"):
        notes.append(f"{ctx['location_ref'].lstrip('?')} is not built in World yet: cameras and lenses are suggestions until it is.")
    elif virtual:
        notes.append(f"{virtual} shot(s) need a camera the World map does not have yet. Each got a suggested camera spot; capture its set frame in World before Frames.")
    if not axis and len(cast) >= 2:
        notes.append("Place the characters on the World map (Scene blocking) so the planner can keep every camera on one side of the line.")
    ph = sorted({c["ref"].lstrip("?") for c in cast if not c.get("bound")})
    if ph:
        notes.append("Waiting for Cast: " + ", ".join(ph) + ". You can plan shots now; Frames and Animate wait until they exist.")
    unlocked = [c["name"] for c in cast if c.get("bound") and not c.get("locked")]
    if unlocked:
        notes.append("Lock the look of " + ", ".join(unlocked) + " in Cast before making frames.")
    return notes
