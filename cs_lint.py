"""Continuity checks between neighbouring shots (zero cost, advice only; never blocks).

180-degree line, screen direction, 30-degree / jump cut, size jump, eyeline, one move per
shot, plus plan-level notes (three-jobs rule after Visual Skills by Serge Shima, CC BY 4.0).
Map convention (same as the camera planner): x metres east, y metres north, heading 0 = north.
"""
import math

try:
    from . import cs_grammar as G
    from . import cs_schema as SC
    from . import cs_outline as O
    from . import cs_coverage as COV
except ImportError:
    import cs_grammar as G
    import cs_schema as SC
    import cs_outline as O
    import cs_coverage as COV

PAIR_CUTS = {"cut", "match cut"}
STEP = {k: v[3] for k, v in G.SIZES.items()}
_BIG_MOVES = {"crane_up", "crane_down", "orbit", "aerial_glide", "dolly_zoom"}


def _item(sev, rule, msg, shots, fix=""):
    return {"severity": sev, "rule": rule, "message": msg, "shots": list(shots), "fix": fix}


def ordered(project):
    return sorted([s for s in project.get("shots", []) if isinstance(s, dict)],
                  key=lambda s: (float(s.get("scene", 0) or 0), float(s.get("order", 0) or 0)))


def camera_of(project, shot):
    """{xy, heading_deg, hfov_deg} for a shot, from shot.camera or its standpoint; None if unknown."""
    cam = shot.get("camera")
    if isinstance(cam, dict) and cam.get("xy") is not None and cam.get("heading_deg") is not None:
        return {"xy": [float(cam["xy"][0]), float(cam["xy"][1])], "heading_deg": float(cam["heading_deg"]),
                "hfov_deg": float(cam.get("hfov_deg") or 54), "standpoint": None}
    for w in project.get("world", []) or []:
        if w.get("id") == shot.get("location"):
            sp = (w.get("standpoints") or {}).get(shot.get("standpoint") or "")
            if sp and sp.get("xy") is not None and sp.get("heading_deg") is not None:
                return {"xy": [float(sp["xy"][0]), float(sp["xy"][1])], "heading_deg": float(sp["heading_deg"]),
                        "hfov_deg": float(sp.get("hfov_deg") or 54), "standpoint": shot.get("standpoint")}
    return None


def _scene(project, sid):
    for sc in project.get("scenes", []) or []:
        if str(sc.get("id")) == str(sid):
            return sc
    return {}


def _side(axis, xy):
    (ax, ay), (bx, by) = axis["a"], axis["b"]
    c = (bx - ax) * (xy[1] - ay) - (by - ay) * (xy[0] - ax)
    return c


def _dist_to_line(axis, xy):
    (ax, ay), (bx, by) = axis["a"], axis["b"]
    L = math.hypot(bx - ax, by - ay) or 1e-9
    return abs(_side(axis, xy)) / L


def _axis_heading(axis):
    (ax, ay), (bx, by) = axis["a"], axis["b"]
    return math.degrees(math.atan2(bx - ax, by - ay)) % 360


def _ang(a, b):
    return abs((a - b + 180) % 360 - 180)


def _neutral(axis, cam):
    if _dist_to_line(axis, cam["xy"]) <= 0.5:
        return True
    h = _axis_heading(axis)
    return min(_ang(cam["heading_deg"], h), _ang(cam["heading_deg"], (h + 180) % 360)) <= 15


def _move(shot):
    m = shot.get("move") or ""
    return m or SC.move_from_text(shot.get("camera_move"))


def check_pair(project, a, b):
    items = []
    ids = (a.get("id"), b.get("id"))
    ca, cb = camera_of(project, a), camera_of(project, b)
    sc = _scene(project, b.get("scene"))
    axis = O.effective_axis(project, sc) if sc else None
    same_side = None
    # 1. 180-degree line
    if axis and ca and cb:
        sa, sb = _side(axis, ca["xy"]), _side(axis, cb["xy"])
        same_side = (sa >= 0) == (sb >= 0)
        if not same_side and not (a.get("crosses_line_ok") or b.get("crosses_line_ok")) and not (_neutral(axis, ca) or _neutral(axis, cb)):
            items.append(_item("warn", "line_180", f"{ids[0]} → {ids[1]} crosses the action line: left and right swap on screen.", ids,
                               "Keep both cameras on one side, put a neutral shot between them, or tick 'line cross is fine'."))
    # 2. screen direction
    da, db = a.get("screen_direction") or "", b.get("screen_direction") or ""
    if {da, db} == {"l_to_r", "r_to_l"} and same_side is not False and not ({a.get("function"), b.get("function")} & {"reveal"}) \
            and "pov" not in (a.get("angle"), b.get("angle")):
        items.append(_item("warn", "screen_direction", f"Movement flips from {'left-to-right' if da == 'l_to_r' else 'right-to-left'} to "
                           f"{'left-to-right' if db == 'l_to_r' else 'right-to-left'} between {ids[0]} and {ids[1]}.", ids,
                           "If the character did not turn around, keep the same direction."))
    # 3. 30-degree rule / jump cut
    za, zb = a.get("size") or SC.size_from_text(a.get("framing")), b.get("size") or SC.size_from_text(b.get("framing"))
    if za in STEP and zb in STEP and ca and cb and a.get("angle", "") == b.get("angle", "") and a.get("angle") != "pov":
        same_pos = (ca.get("standpoint") and ca.get("standpoint") == cb.get("standpoint")) or \
            math.hypot(ca["xy"][0] - cb["xy"][0], ca["xy"][1] - cb["xy"][1]) <= 1.0
        if same_pos and _ang(ca["heading_deg"], cb["heading_deg"]) < 30 and abs(STEP[za] - STEP[zb]) < 2:
            items.append(_item("warn", "jump_cut", f"{ids[0]} → {ids[1]} is a jump cut: same camera and nearly the same size.", ids,
                               "Change the angle by 30° or more, or the size by two steps (for example medium → close-up)."))
    # 4. size jump
    if za in STEP and zb in STEP and "INSERT" not in (za, zb) and "pov" not in (a.get("angle"), b.get("angle")) \
            and abs(STEP[za] - STEP[zb]) >= 5:
        items.append(_item("info", "size_jump", f"Big jump from {G.SIZES[za][0].lower()} to {G.SIZES[zb][0].lower()} ({ids[0]} → {ids[1]}).", ids,
                           "Fine for a shock cut; otherwise add a middle size between them."))
    # 5. eyeline
    if b.get("angle") == "pov" or (b.get("function") == "reveal" and b.get("angle") == "pov"):
        if (a.get("gaze") or "none") == "none":
            items.append(_item("warn", "eyeline", f"{ids[1]} is a point-of-view shot; set where the character looks in {ids[0]}.", ids,
                               "In the shot before, set 'Looks toward' so the cut reads as their eyes."))
    if a.get("function") == "reaction" and b.get("function") == "reaction":
        ga, gb = a.get("gaze"), b.get("gaze")
        ca_ids = {c.get("id") if isinstance(c, dict) else c for c in a.get("cast", [])}
        cb_ids = {c.get("id") if isinstance(c, dict) else c for c in b.get("cast", [])}
        if ga and gb and ga == gb and ga in ("frame_left", "frame_right") and ca_ids and cb_ids and ca_ids != cb_ids:
            items.append(_item("warn", "eyeline", f"In {ids[0]} and {ids[1]} both characters look {ga.replace('frame_', 'frame ')}; they will not seem to look at each other.", ids,
                               "Make one look frame left and the other frame right."))
    # 6. look (wardrobe) changes inside a scene
    la, lb = a.get("look_refs") or {}, b.get("look_refs") or {}
    for k in set(la) & set(lb):
        if (la[k] or "").strip().lower() != (lb[k] or "").strip().lower() and not b.get("look_change_ok"):
            items.append(_item("warn", "look", f"{O.display_name(project, k)} changes clothes between {ids[0]} and {ids[1]}.", ids,
                               "Use the scene's look from Cast in both shots, or tick 'look change is fine' if it is on purpose."))
    # 7. lens jump on the same subject at the same size
    try:
        ma, mb = float(a.get("lens_mm") or 0), float(b.get("lens_mm") or 0)
    except Exception:
        ma = mb = 0
    if ma and mb and max(ma, mb) / min(ma, mb) >= 2.0 and za and za == zb:
        ca_ids = [c.get("id") if isinstance(c, dict) else c for c in a.get("cast", [])]
        cb_ids = [c.get("id") if isinstance(c, dict) else c for c in b.get("cast", [])]
        if ca_ids and ca_ids == cb_ids:
            items.append(_item("info", "lens_jump", f"{ids[0]} → {ids[1]}: same size but the lens jumps from {ma:g} mm to {mb:g} mm; the background will change scale.", ids,
                               "Keep the lens close, or change the size as well."))
    return items


def check_world(project, s):
    """v3: placeholders, suggested cameras, unlocked identities. Advice only."""
    items = []
    sid = s.get("id")
    ph = O.shot_placeholders(project, s)
    if ph:
        names = ", ".join(x.split(":", 1)[1].lstrip("?") for x in ph)
        items.append(_item("info", "placeholder", f"{sid} waits for {names}. Add them in Cast or World; Frames and Animate wait until then.", [sid],
                           "Open Cast or World and use Create on the chip."))
    if isinstance(s.get("camera"), dict) and s["camera"].get("virtual"):
        items.append(_item("info", "needs_set_frame", f"{sid} uses a suggested camera spot that the World map does not have yet.", [sid],
                           "In World, add a camera at the suggested spot and capture its set frame."))
    for c in s.get("cast", []) or []:
        cid = c.get("id") if isinstance(c, dict) else c
        rid = O.resolve_cast(project, cid)
        card = next((x for x in project.get("cast", []) or [] if x.get("id") == rid), None) if rid else None
        if card is not None and not card.get("identity_locked") and s.get("look_refs"):
            items.append(_item("info", "identity_unlocked", f"{sid}: {card.get('name') or rid}'s look is not locked yet.", [sid], "Lock the identity line in Cast."))
    return items


def check_shot(project, s, model=None):
    items = []
    sid = s.get("id")
    words = SC.moves_in_text(s.get("camera_move"))
    moving = [w for w in words if w != "static"]
    major = [w for w in moving if w not in G.SECONDARY_MOVES]
    if len(major) >= 2 or len(moving) >= 3:
        items.append(_item("warn", "one_move", f"{sid} asks for {len(moving)} camera moves ({', '.join(G.MOVES[m][0].lower() for m in moving)}).", [sid],
                           "Pick one main camera move per shot."))
    mv = _move(s)
    if mv and mv not in ("static", "custom"):
        if not (s.get("move_reason") or "").strip():
            items.append(_item("warn", "move_reason", f"{sid} moves the camera ({G.MOVES.get(mv, (mv,))[0].lower()}) without a reason.", [sid],
                               "Say what changed: the camera moves because something happened."))
        try:
            L = float(s.get("length_s") or 0)
        except Exception:
            L = 0
        if 0 < L < 3:
            items.append(_item("warn", "move_short", f"{sid} is {L:g} s long; a camera move needs time to read.", [sid], "Keep the camera still or make the shot longer."))
        tested = (model or {}).get("tested_moves")
        if tested and mv not in tested:
            items.append(_item("info", "move_untested", f"{sid}: {model.get('id')} was tested only with {', '.join(tested)} here.", [sid], "Try a draft first."))
    if s.get("angle") == "pov" and mv in _BIG_MOVES:
        items.append(_item("warn", "eyeline", f"{sid} is a point of view but the camera {G.MOVES[mv][0].lower()}s.", [sid],
                           "A point of view moves like a person: push in or keep still."))
    if s.get("generate", True) and s.get("cut") not in ("hold",) and not (s.get("purpose") or s.get("job")):
        items.append(_item("info", "three_jobs", f"{sid} has no purpose yet.", [sid],
                           "Say whether it changes the emotion, moves the action or raises the pressure."))
    return items


def lint(project, model_lookup=None):
    shots = ordered(project)
    models = {m.get("id"): m for m in ((project.get("settings") or {}).get("models") or [])}
    items = []
    for s in shots:
        items += check_shot(project, s, models.get(s.get("model") or project.get("default_model")))
        items += check_world(project, s)
    for a, b in zip(shots, shots[1:]):
        if a.get("scene") != b.get("scene") or a.get("location") != b.get("location"):
            continue
        if (a.get("cut") or "cut") not in PAIR_CUTS:
            continue
        items += check_pair(project, a, b)
    # last shot of each scene needs a final image (only for planned scenes)
    by_scene = {}
    for s in shots:
        by_scene.setdefault(s.get("scene"), []).append(s)
    for sid, ss in by_scene.items():
        last = ss[-1]
        sc = _scene(project, sid)
        if sc.get("idea") and not (last.get("final_image") or "").strip():
            items.append(_item("info", "final_image", f"Scene {sid} ends on {last.get('id')} without a final image.", [last.get("id")],
                               "Write the last image the viewer should keep."))
        if any(s.get("move") or s.get("size") for s in ss) and not O.effective_axis(project, sc):
            if any(camera_of(project, s) for s in ss) and len(ss) > 1:
                items.append(_item("info", "line_180", f"Scene {sid}: place the characters on the World map (Scene blocking) to check the 180° rule.", [s.get("id") for s in ss[:1]], ""))
    items += COV.gaps(project)
    return items
