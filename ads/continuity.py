"""Continuity from shot to shot inside a scene: what state a thing or a person is in from one shot on, which side of
the frame each person is on and where they look, and the advice lines that read them. Pure: reads the project dict.

State carried forward (plan 2026-11-20, 1.1). A thing's state as a shot opens (the shot's uses[].job: "its left wing
torn by a ragged rip") holds in the later shots of the scene that show the thing and give no state of their own, until
a shot gives a new one or says the earlier one ends (uses[].exit, a tick on Edit the shot). So "torn" is written once,
at the shot where it tears, and every later still and clip of that scene says it. A version chosen for a shot (the torn
kite, Dadu kneeling) is a picture: it is never swapped in by rule. Which version can carry it to the later shots of the
scene (project.swap_use, onward), and a later shot that goes back to the Library picture with nothing that says the
change ended is said (state_notes). Nothing here writes.

The axis (1.2). A shot may say which side of the frame each person is on (`sides` {item: left|right}), where each one
looks (`looks` {item: words}), and that it crosses the line on purpose (`crosses_line`). Where a shot says no side,
the words of its first moment are read (as Blocking reads them). Advice only: nothing here blocks a run.

The craft notes (plan section 25, steps 4 and 7b) read the filmmaking skill's "before you make it" checks from the
fields. `no_purpose` (a shot that does not say why it is in the film) is a port of the old app's three_jobs check
(cs_lint.py), itself the three-jobs rule of Visual Skills by Serge Shima (CC BY 4.0, https://github.com/smixs/visual-skills;
credited in NOTICE): every shot changes the emotion, moves the action or raises the pressure. Reworded for the Studio.
"""
import logging
import re

from . import project as PR

SIDES = ("left", "right")
SIZE_STEPS = ("EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU")
SIZE_WORD = {"EWS": "an extreme wide shot", "WS": "a wide shot", "MWS": "a medium wide shot", "MS": "a medium shot", "MCU": "a medium close-up",
             "CU": "a close-up", "ECU": "an extreme close-up"}
OVER_SHOULDER = re.compile(r"\b(?:over[- ]the[- ]shoulder|over \w+(?:'s)? shoulder|OTS)\b", re.I)
LOOK_SIDE = re.compile(r"\b(?:frame|screen)[- ](left|right)\b|\b(?:to|toward|towards) the (left|right)\b", re.I)
LOOK_TOWARD = re.compile(r"^\s*(?:looks?\s+)?(?:toward|towards|at)\s+(.+?)\s*$", re.I)
LOOK_DOWN = re.compile(r"^\s*(?:looks?\s+)?down at\s+(.+?)\s*$", re.I)
LOOK_MAX = 80


def _clean(s, n=None):
    s = " ".join(str(s or "").split()).rstrip(".")
    return s[:n] if n else s


def scene_order(p, shot_id):
    """The shots of this shot's scene, in film order."""
    sc = p["shots"][shot_id]["scene"]
    return [s for s in PR.film_order(p) if p["shots"][s]["scene"] == sc]


# ---------------------------------------------------------------- state carried forward
def in_force(p):
    """-> {shot id: {base id: {"item", "job", "from", "carried", "reverted"}}} for the people and things of every shot.
    `item`: the version the shot uses; `job`: the state its words give as the shot opens, its own or carried; `from`: the
    shot where that state was said; `carried`: the job comes from an earlier shot; `reverted`: the version that was in
    force when this shot went back to the Library picture with nothing to say the change ended (else "").
    A version that shows someone placed in a place (`refs_plan`) is a picture for its shot, not a state: it counts as the
    Library picture. A person's version (Dadu kneeling) is a pose for its shot unless Which version chose it "From this
    shot on" (the use's `onward`, project.swap_use); only then is a later shot back at the Library picture said. A thing's
    version (the torn kite) is a state of the thing."""
    from .sequence import tag, reset
    out, state = {}, {}
    epoch = 0
    prior = "continuous"
    lib = p["library"]
    for sid in PR.film_order(p):
        sh = p["shots"][sid]
        transition=tag(sh)
        if reset(prior,transition):
            epoch+=1
        prior=transition
        here = out.setdefault(sid, {})
        for u in sh.get("uses") or []:
            iid = u.get("item")
            if u.get("role") not in ("person", "object") or iid not in lib:
                continue
            b = PR.base_of(p, iid)
            if lib[iid].get("refs_plan"):
                iid = b  # someone placed in a place: a picture for this shot, not a state
            own = _clean(u.get("job"))
            key = (sh["scene"], epoch, b)
            was = state.get(key)
            if was and not was["job"] and was["item"] == b:
                was = None  # the Library picture with no words: nothing is in force
            if was and not was["job"] and u.get("role") == "person" and not was["onward"]:
                was = None  # a person's pose version for its own shot: nothing carries from it
            cur = {"item": iid, "job": own, "from": sid, "carried": False, "reverted": "",
                   "onward": bool(u.get("onward")) or bool(was and iid == was["item"] and was["onward"] and not u.get("exit"))}
            if was and not u.get("exit"):
                if own:
                    pass  # a new state, said here
                elif iid != b and iid != was["item"]:
                    pass  # another version chosen here: its picture is the state
                else:
                    cur.update(job=was["job"], carried=bool(was["job"]), **({"from": was["from"]} if iid == was["item"] or was["job"] else {}))
                    if iid == b and was["item"] != b:
                        cur["reverted"] = was["item"]
            here[b] = cur
            # after a revert the Library picture is in force: the line is said once, on the first shot that went back
            state[key] = {"item": cur["item"], "job": cur["job"], "from": cur["from"], "onward": cur["onward"]}
    return out


def carried_job(p, shot_id, item_id):
    """The state a thing (or person) is in as this shot opens when the shot gives none and an earlier shot of the scene
    did; else ""."""
    if item_id not in p["library"]:
        return ""
    got = (in_force(p).get(shot_id) or {}).get(PR.base_of(p, item_id)) or {}
    return got.get("job") or "" if got.get("carried") else ""


def carry_notes(p, shot_id):
    """The still's and the clip's card lines for the states this shot carries from an earlier shot. Advice only."""
    from . import links as LK
    out = []
    for b, st in (in_force(p).get(shot_id) or {}).items():
        if st["carried"] and st["job"]:
            name = LK._name(p, b)
            out.append(f"{name[:1].upper() + name[1:]} is carried from {st['from']} as it was there: {st['job']}. If it has changed back, tick The earlier state ends here "
                       f"for {name} (Edit the shot).")
    return out


def state_notes(p):
    """[(shot id, rule, text)]: a later shot that goes back to the Library picture of someone or something whose chosen
    version (torn, kneeling, soaked) is in force from an earlier shot of the scene, with nothing that says it ended."""
    from . import links as LK
    out = []
    force = in_force(p)
    for sid, here in force.items():
        for b, st in here.items():
            if not st["reverted"]:
                continue
            v, base = LK._name(p, st["reverted"]), LK._name(p, b)
            came = next((s for s in scene_order(p, sid) if (force.get(s) or {}).get(b, {}).get("item") == st["reverted"]), "an earlier shot")
            out.append((sid, "state_revert", f"{sid} shows {base} as the Library picture, and from {came} on it was {v}. Has it changed back? If not, choose {v} "
                                             f"for {sid} (Which version); if it has, tick The earlier state ends here for {base} (Edit the shot)."))
    return out


# ---------------------------------------------------------------- sides and looks
def _first_words(sh):
    c = (sh.get("cuts") or [{}])[0]
    return str(sh.get("opens") or c.get("action") or "")


def _said_sides(p, shot_id):
    """{base id: left | right} as Edit the shot gives it (`sides`), whatever the words say."""
    sh = p["shots"][shot_id]
    got = sh.get("sides") if isinstance(sh.get("sides"), dict) else {}
    out = {}
    for iid, side in got.items():
        if iid in p["library"] and str(side).lower() in SIDES:
            out[PR.base_of(p, iid)] = str(side).lower()
    return out


def words_side(p, shot_id, base_id):
    """The side of the frame the words of the shot's first moment put this one on (Blocking's reading), or ""."""
    from . import blocking as BL  # here: blocking imports compile, which imports this module
    near = BL._near(_first_words(p["shots"][shot_id]), p["library"][base_id]["name"])
    if BL._LEFT.search(near) and not BL._RIGHT.search(near):
        return "left"
    if BL._RIGHT.search(near) and not BL._LEFT.search(near):
        return "right"
    return ""


def side_conflicts(p, shot_id):
    """[(base id, the words' side, the side Edit the shot gives)] where the two disagree. Until they agree the words'
    side is used (the still is made from the words), and side_notes says so."""
    out = []
    for b, side in _said_sides(p, shot_id).items():
        w = words_side(p, shot_id, b)
        if w and w != side:
            out.append((b, w, side))
    return out


def stated_sides(p, shot_id):
    """{base id: left | right} as the shot says it (`sides`), for the people and things it uses, less a side the shot's
    own words contradict (side_conflicts)."""
    off = {b for b, _, _ in side_conflicts(p, shot_id)}
    return {b: s for b, s in _said_sides(p, shot_id).items() if b not in off}


def side_note(p, shot_id, b, w, side):
    name = p["library"][b]["name"]
    return (f"{shot_id}'s words put {name} on the {w}; Side of the frame says {side}. The words' side is used until they agree: "
            f"change one (Edit the shot).")


def side_notes(p):
    """[(shot id, rule, text)]: a side of the frame that the shot's own words contradict."""
    return [(sid, "side_words", side_note(p, sid, b, w, s)) for sid in PR.film_order(p) for b, w, s in side_conflicts(p, sid)]


def in_view(p, shot_id, kind="person"):
    """The base ids of the people (or things) in view when the shot starts, in the shot's order."""
    sh = p["shots"][shot_id]
    lib = p["library"]
    there = {PR.base_of(p, i) for i in sh["first"] if i in lib} if isinstance(sh.get("first"), list) else None
    return list(dict.fromkeys(PR.base_of(p, u["item"]) for u in sh.get("uses") or [] if u.get("role") == kind and u.get("item") in lib
                              and (there is None or PR.base_of(p, u["item"]) in there)))


def sides_of(p, shot_id):
    """{base id: left | right} for the people in view as the shot opens: the shot's own `sides`, else the side the words
    of its first moment put them on (Blocking's reading). Someone the words do not place has no side."""
    said = stated_sides(p, shot_id)
    out = {}
    for b in in_view(p, shot_id):
        side = said.get(b) or words_side(p, shot_id, b)
        if side:
            out[b] = side
    return out


def scene_sides(p, shot_id):
    """{base id: side} as the line stands at this shot: each person's side in the latest shot of the scene up to this one
    that places them (a shot that crosses the line on purpose starts a new line)."""
    out = {}
    for s in scene_order(p, shot_id):
        if p["shots"][s].get("crosses_line"):
            out = {}
        out.update(sides_of(p, s))
        if s == shot_id:
            break
    return out


def look_of(p, shot_id, base_id):
    """-> (frame side or "", whom or what they look at or "", the words) for one person's look in this shot, or None."""
    sh = p["shots"][shot_id]
    looks = sh.get("looks") if isinstance(sh.get("looks"), dict) else {}
    words = next((_clean(v, LOOK_MAX) for k, v in looks.items() if k in p["library"] and PR.base_of(p, k) == base_id and _clean(v)), "")
    if not words:
        return None
    m = LOOK_SIDE.search(words)
    if m:
        return (m.group(1) or m.group(2)).lower(), "", words
    down = LOOK_DOWN.match(words)
    if down:
        return "", down.group(1), words
    to = LOOK_TOWARD.match(words)
    if not to:
        return "", "", words
    target = to.group(1)
    lib = p["library"]
    other = next((i for i, it in lib.items() if it.get("kind") == "person" and not it.get("base") and it["name"].strip().lower() == target.strip().lower()), None)
    if not other or other == base_id:
        return "", target, words
    line = scene_sides(p, shot_id)
    mine, theirs = line.get(base_id), line.get(other)
    if mine and theirs and mine != theirs:
        return theirs, lib[other]["name"], words
    if mine and not theirs:  # the other is off frame: they are across the line, on the other side
        return ("right" if mine == "left" else "left"), lib[other]["name"], words
    return "", lib[other]["name"], words


def eyeline_sentences(p, shot_id, names_in=None):
    """The still's words for where each person in view looks: "Meera looks toward frame right, at Dadu." Only for a
    look the shot gives (`looks`); [] otherwise, so a still with no look reads as it always did."""
    lib = p["library"]
    out = []
    for b in in_view(p, shot_id):
        got = look_of(p, shot_id, b)
        if not got:
            continue
        side, whom, words = got
        n = lib[b]["name"]
        n = n[:1].upper() + n[1:]
        if names_in is not None and lib[b]["name"] not in names_in:
            continue
        if side and whom:
            there = whom in [lib[x]["name"] for x in in_view(p, shot_id)]
            out.append(f"{n} looks toward frame {side}, {'at' if there else 'toward where'} {whom}{'' if there else ' is, out of the frame'}.")
        elif side:
            out.append(f"{n} looks toward frame {side}.")
        elif whom and LOOK_DOWN.match(words):
            out.append(f"{n} looks down at {whom}.")
        elif whom:
            out.append(f"{n} looks at {whom}.")
        else:
            rest = re.sub(r"^looks?\s+", "", words, flags=re.I)
            out.append(f"{n} looks {rest}.")
    return out + facing_sentences(p, shot_id, names_in)


STILL_FACE = {"frame left": "faces frame left", "frame right": "faces frame right", "toward the camera": "faces the camera", "away from the camera": "faces away from the camera"}
STILL_VIEW = {"front": "from the front", "three-quarter": "in three-quarter view", "side": "from the side, in profile", "back": "from behind",
              "three-quarter back": "in three-quarter back view"}


def facing_sentences(p, shot_id, names_in=None):
    """The still's words for which way each person in view faces and how the camera sees them, as the shot opens: the
    first of the shot's `facing` and `views` (Edit the shot; "away from the camera then frame left" opens away from it).
    [] when the shot gives neither, so a still reads as it always did."""
    sh = p["shots"][shot_id]
    lib = p["library"]
    facing = sh.get("facing") if isinstance(sh.get("facing"), dict) else {}
    views = sh.get("views") if isinstance(sh.get("views"), dict) else {}
    if not facing and not views:
        return []
    first = lambda d, b: re.split(r"\s+then\s+", str(next((v for k, v in d.items() if k in lib and PR.base_of(p, k) == b), "") or ""))[0].strip()
    out = []
    for b in in_view(p, shot_id):
        n = lib[b]["name"]
        if names_in is not None and n not in names_in:
            continue
        f, v = STILL_FACE.get(first(facing, b), ""), STILL_VIEW.get(first(views, b), "")
        if f or v:
            n = n[:1].upper() + n[1:]
            out.append(f"{n} {f}, seen {v}." if f and v else f"{n} {f}." if f else f"{n} is seen {v}.")
    return out


def axis_notes(p):
    """[(shot id, rule, text)]: two people on opposite sides from one shot of a scene to the next with no mark that the
    cut crosses the line on purpose. Words where there is no map: the sides a shot says, else its words'."""
    lib = p["library"]
    out = []
    for sc in p["scenes"]:
        line = {}  # base id -> (side, shot id where it was set)
        for sid in [s for s in sc["shots"] if s in p["shots"]]:
            sh = p["shots"][sid]
            sides = sides_of(p, sid)
            if sh.get("crosses_line"):
                line = {}
            told = False
            names = list(sides)  # in the shot's own order: the person said first is the one the line names
            pairs = [(a, b) for k, a in enumerate(names) for b in names[k + 1:] if sides[a] != sides[b]]
            for a, b in pairs:
                if told or a not in line or b not in line or line[a][0] == line[b][0]:
                    continue
                if line[a][0] != sides[a]:
                    n = lib[a]["name"]
                    out.append((sid, "line_crossed", f"{n} is on the {line[a][0]} in {line[a][1]} and on the {sides[a]} in {sid}: the line is crossed. "
                                                     f"Keep {n} on the {line[a][0]} (Edit the shot, Side of the frame), or tick Crosses the line on purpose if the cut means it."))
                    told = True
            for b_, side in sides.items():
                line[b_] = (side, sid)
    return out


def _angle(cut):
    return PR.cut_angle(cut).lower()


def _a(words):
    return ("an " if words[:1] in "aeiou" else "a ") + words if not words.startswith(("a ", "an ", "the ")) else words


def _subject_of(p, cut, people):
    s = _clean(cut.get("subject"))
    if s:
        return s
    act = str(cut.get("action") or "")
    return next((n for n in people if re.search(r"\b" + re.escape(n) + r"\b", act, re.I)), "")


def coverage_notes(p):
    """[(shot id, rule, text)]: a cut over one person's shoulder in a scene that has no reverse (a cut over a shoulder onto
    someone else). Our own idea from the old app's coverage check (cs_coverage.gaps), on the Studio's cuts.
    Said only of a conversation's setup: the cut is onto a person, the shot has two people or more, and it is not a
    close-up or an insert (a close-up over a shoulder onto hands, a shot over a head onto the sun, need no reverse)."""
    from . import lint as LN
    lib = p["library"]
    people = [it["name"] for it in lib.values() if it.get("kind") == "person" and not it.get("base")]
    lower = {n.lower(): n for n in people}
    out = []
    for sc in p["scenes"]:
        ots = []
        for sid in [s for s in sc["shots"] if s in p["shots"]]:
            sh = p["shots"][sid]
            two = len({PR.base_of(p, u["item"]) for u in sh.get("uses") or [] if u.get("role") == "person" and u.get("item") in lib}) >= 2
            for i, c in enumerate(sh.get("cuts") or []):
                if OVER_SHOULDER.search(_angle(c) + " " + str(c.get("framing") or "")):
                    onto = _subject_of(p, c, people)
                    setup = two and onto.lower() in lower and LN.size_of(c) not in ("CU", "ECU", "INS")
                    ots.append((sid, i, lower.get(onto.lower(), onto), setup))
        for sid, i, onto, setup in ots:
            if not setup or any(o[2] and o[2] != onto for o in ots):
                continue
            who = f" onto {onto}" if onto else ""
            out.append((sid, "no_reverse", f"Cut {i + 1} of {sid} looks over one shoulder{who}, and scene {sc['id']} has no reverse shot. "
                                           f"Add the reverse: over {onto + chr(39) + 's' if onto else 'the other'} shoulder onto the other person, from the same side of the line."))
    return out


def small_change_notes(p):
    """[(shot id, rule, text)]: two cuts in a row of one subject, one size apart and from the same angle and side: less
    than about 30 degrees of change, which reads as a jump. In words, as there is no camera map: the angle the cut
    gives, eye level when it gives none. The same size twice is lint's jump_cut."""
    from . import lint as LN
    out = []
    lib = p["library"]
    people = [it["name"] for it in lib.values() if it.get("kind") == "person" and not it.get("base")]
    for sc in p["scenes"]:
        prev = None  # (shot id, cut index, cut)
        for sid in [s for s in sc["shots"] if s in p["shots"]]:
            sh = p["shots"][sid]
            if sh.get("join", "cut") != "cut":
                prev = None  # a carried join is one take, not a cut
            for i, c in enumerate(sh.get("cuts") or []):
                if prev:
                    a, b = LN.size_of(prev[2]), LN.size_of(c)
                    sa, sb = _subject_of(p, prev[2], people), _subject_of(p, c, people)
                    if (a and b and sa and sa == sb and abs(SIZE_STEPS.index(a) - SIZE_STEPS.index(b)) == 1 and _angle(c) and _angle(prev[2]) == _angle(c)
                            and "over" not in _angle(c)):
                        where = f"Cuts {prev[1] + 1} and {i + 1} of {sid}" if prev[0] == sid else f"The end of {prev[0]} and the start of {sid}"
                        out.append((sid, "small_change", f"{where} go from {SIZE_WORD[a]} to {SIZE_WORD[b]} of {sa}, both from {_a(_angle(c))}. A change this small reads as a jump: "
                                                         "move the camera round by about 30 degrees (three-quarters, over the shoulder, a high angle) or change the size by two steps (Edit the shot)."))
                prev = (sid, i, c)
    return out


def eyeline_notes(p):
    """[(shot id, rule, text)]: two shots in a row of a scene, each of one person, who look toward the same side of the
    frame: they will not seem to look at each other. Only looks the shots give."""
    lib = p["library"]
    out = []
    for sc in p["scenes"]:
        prev = None
        for sid in [s for s in sc["shots"] if s in p["shots"]]:
            who = in_view(p, sid)
            look = look_of(p, sid, who[0]) if len(who) == 1 else None
            if look and look[0] and prev and prev[1] != who[0] and prev[2] == look[0]:
                out.append((sid, "eyeline", f"In {prev[0]} and {sid} {lib[prev[1]]['name']} and {lib[who[0]]['name']} both look toward frame {look[0]}: they will not seem to look "
                                            f"at each other. Have one of them look toward frame {'right' if look[0] == 'left' else 'left'} (Edit the shot, Looks)."))
            prev = (sid, who[0], look[0]) if look and look[0] else None
    return out


# ---------------------------------------------------------------- the craft notes (plan section 25, step 4)
# The filmmaking skill's "before you make it" checks, as far as code can read them from the fields. Each is "info": it
# says what it sees and the fix, never blocks a run and never changes a prompt. The owner can quiet one for one shot
# ("Not for this shot", the shot's `quiet` list, project.set_quiet).
CRAFT = ("opens_close", "two_moves", "enters", "all_close", "one_speed", "screen_direction", "no_subject", "no_purpose")
CLOSE = ("MCU", "CU", "ECU")
SAME_SPEED_S, SAME_SPEED_SHOTS = 0.5, 4
# How a camera is moved, not a second move: handheld and a shake ride on the main move (the old app's secondary moves),
# and POV is where the camera is, not how it moves.
RIDES = ("handheld", "shake", "POV")
_MOVE_STEMS = ("whip pan", "push", "pull", "zoom", "pan", "truck", "tilt", "pedestal", "arc", "track", "crane", "shak", "pov", "roll", "dolly", "handheld")
_MOVE_WAYS = {"in": "in", "out": "out", "back": "out", "left": "left", "right": "right", "up": "up", "down": "down", "clockwise": "clockwise",
              "counterclockwise": "counterclockwise"}
_DOLLY_WAY = re.compile(r"(?:ing|s)?\s+(in|out|back)\b", re.I)
_MOVE_NAME = {"push": "push in", "pull": "pull out", "shak": "shake", "track": "tracking", "arc": "arc", "pov": "POV", "dolly": "dolly", "handheld": "handheld"}


def moves(words):
    """The camera moves a Camera box asks for, each once, in order: "pushes in, then tilts up" -> ["push in", "tilt up"].
    A static camera is no move. Read with the Prompter's own list of moves (craft._MOVE)."""
    from . import craft as CR  # here: craft is the Prompter's
    out = []
    for m in CR._MOVE.finditer(str(words or "")):
        said = re.sub(r"^craning", "crane", m.group(0).lower())  # "craning up" (a move Direct the words moved to Camera) is a crane up
        if CR._STATIC.fullmatch(said):
            continue
        stem = next((s for s in _MOVE_STEMS if said.startswith(s)), said.split()[0])
        way = next((_MOVE_WAYS[w] for w in said.split()[1:] if w in _MOVE_WAYS), "")
        if stem == "dolly":  # a dolly in is a push in, a dolly out or back a pull out (the move list says the dolly alone)
            on = _DOLLY_WAY.match(str(words)[m.end():])
            stem = {"in": "push", "out": "pull", "back": "pull"}.get(on.group(1).lower(), "dolly") if on else "dolly"
        name = f"{stem} {way}" if way and stem not in ("push", "pull") else _MOVE_NAME.get(stem, stem)
        if name not in out:
            out.append(name)
    return out


def _scenes(p):
    """[(scene, [its shot ids in film order])]."""
    return [(sc, [s for s in sc["shots"] if s in p["shots"]]) for sc in p["scenes"]]


def _size(cut):
    from . import lint as LN  # here: lint reads this module
    return LN.size_of(cut)


def _names(p, bases):
    names = [p["library"][b]["name"] for b in bases]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def opens_close_notes(p):
    """A scene whose first shot opens closer than a medium wide: a close frame comes before the place."""
    out = []
    for sc, ids in _scenes(p):
        cuts = (p["shots"][ids[0]].get("cuts") or []) if ids else []
        size = _size(cuts[0]) if cuts else ""
        if size and SIZE_STEPS.index(size) > SIZE_STEPS.index("MWS"):
            out.append((ids[0], "opens_close", f"{ids[0]} opens scene {sc['id']} in {SIZE_WORD[size]}, so a close frame comes before the place. Open it on a medium wide shot "
                                               "or wider, or add a wide shot before it, so the place is seen first (Edit the shot, Framing)."))
    return out


def two_moves_notes(p):
    """A shot whose Camera boxes ask for two different moves: H3 tends to carry a move over the whole clip. Read from the
    Camera boxes only, so "she shakes her head" in the action never counts."""
    out = []
    for sid in PR.film_order(p):
        said = []  # (move, cut number)
        for i, c in enumerate(p["shots"][sid].get("cuts") or []):
            for mv in moves(c.get("camera")):
                if mv not in RIDES and mv not in [x for x, _ in said]:
                    said.append((mv, i + 1))
        if len(said) >= 2:
            by_cut = {}
            for mv, n in said:
                by_cut.setdefault(n, []).append(mv)
            which = "; ".join(f"cut {n}: {' and '.join(mvs)}" for n, mvs in by_cut.items())
            out.append((sid, "two_moves", f"The camera of {sid} asks for {len(said)} moves in one clip ({which}). H3 tends to carry a move over the whole clip: keep "
                                          "one move, and give the other its own shot (Edit the shot, Camera)."))
    return out


def enters_notes(p):
    """Someone who is not in the first frame of a clip that starts on its still: the still holds no picture of them, so
    the clip draws them from words only."""
    from . import links as LK  # here: links reads this module
    out = []
    lib = p["library"]
    for sid in PR.film_order(p):
        sh = p["shots"][sid]
        if not isinstance(sh.get("first"), list) or LK.clip_from(p, sid) != "still" or LK.carries(p, sid):
            continue
        there = {PR.base_of(p, i) for i in sh["first"] if i in lib}
        later = list(dict.fromkeys(PR.base_of(p, u["item"]) for u in sh.get("uses") or [] if u.get("role") == "person" and u.get("item") in lib
                                   and PR.base_of(p, u["item"]) not in there))
        if later:
            many = len(later) > 1
            out.append((sid, "enters", f"{_names(p, later)} {'come' if many else 'comes'} into {sid} after its first frame. The clip starts on the still, which does not "
                                       f"hold {'them' if many else 'that person'}, so {'they are' if many else 'the entrance is'} drawn from words only. Give the entrance its "
                                       "own clip, or have them in view from the start (Who is in it), or make the clip from reference pictures (the shot's Clip section, The clip starts)."))
    return out


def all_close_notes(p):
    """A scene in which every cut is a medium close-up or closer: nothing is kept for the peak, and the place is never seen."""
    out = []
    for sc, ids in _scenes(p):
        sizes = [s for s in (_size(c) for x in ids for c in p["shots"][x].get("cuts") or []) if s]
        if len(sizes) >= 2 and all(s in CLOSE for s in sizes):
            out.append((ids[0], "all_close", f"Every cut of scene {sc['id']} is a medium close-up or closer. Keep the closest frame for the peak, and pull one "
                                             "shot wider so the place and the people in it are seen (Edit the shot, Framing)."))
    return out


def one_speed_notes(p):
    """Four or more shots of a scene within half a second of one length: the scene has one pace."""
    out = []
    for sc, ids in _scenes(p):
        lens = sorted((float(p["shots"][s].get("length_s") or 0), k) for k, s in enumerate(ids))
        best = []
        for i in range(len(lens)):
            run = [x for x in lens[i:] if x[0] - lens[i][0] <= SAME_SPEED_S]
            if len(run) > len(best):
                best = run
        if len(best) >= SAME_SPEED_SHOTS:
            these = [ids[k] for k in sorted(k for _, k in best)]
            mid = sorted(n for n, _ in best)[len(best) // 2]
            out.append((these[0], "one_speed", f"{len(these)} shots of scene {sc['id']} ({', '.join(these)}) run about {mid:g} s each, so the scene has one pace. "
                                               "Let a quiet beat run longer, or a quick reaction run shorter (Edit the shot, Length)."))
    return out


_FROM_TO = re.compile(r"\b(left|right) to (?:the )?(left|right)\b", re.I)
_FROM = re.compile(r"\bfrom (?:the )?(?:(?:frame|screen)[- ])?(left|right)\b", re.I)
_TOWARD = re.compile(r"\b(?:frame|screen)[- ](left|right)\b|\b(?:to|toward|towards|into) the (left|right)\b", re.I)
_OTHER = {"left": "right", "right": "left"}


def path_way(words):
    """Which way along the frame a path goes: "left" or "right", or "" when it does not say or says both. "From left to
    right" and "from frame left" go right; "toward frame left" goes left."""
    w = str(words or "")
    ways = {m.group(2).lower() for m in _FROM_TO.finditer(w)}
    w = _FROM_TO.sub(" ", w)
    ways |= {_OTHER[m.group(1).lower()] for m in _FROM.finditer(w)}
    w = _FROM.sub(" ", w)
    ways |= {(m.group(1) or m.group(2)).lower() for m in _TOWARD.finditer(w)}
    return ways.pop() if len(ways) == 1 else ""


def _way_of(p, shot_id, base, end):
    """-> (way, "goes" | "faces") for one person in one shot: the path's way, else which side of the frame they face
    (the first of the shot's `facing` as it opens, the last as it ends). ("", "") when neither says."""
    sh = p["shots"][shot_id]
    lib = p["library"]
    pick = lambda d: next((str(v) for k, v in (d if isinstance(d, dict) else {}).items() if k in lib and PR.base_of(p, k) == base), "")
    way = path_way(pick(sh.get("paths")))
    if way:
        return way, "goes"
    parts = [x.strip() for x in re.split(r"\s+then\s+", pick(sh.get("facing"))) if x.strip()]
    face = (parts[-1] if end else parts[0]) if parts else ""
    return (face.split()[-1], "faces") if face in ("frame left", "frame right") else ("", "")


def screen_direction_notes(p):
    """Someone who goes (or faces) toward one side of the frame in a shot and toward the other in the next shot of the
    scene, with no mark that the cut crosses the line on purpose: it reads as a turn back. A port of the old app's v7
    director check (cs_director.py, screen_direction l_to_r against r_to_l, cleared by crosses_line_ok) onto the
    Studio's paths and facing, cleared by `crosses_line`."""
    out = []
    lib = p["library"]
    people = lambda s: [PR.base_of(p, u["item"]) for u in p["shots"][s].get("uses") or [] if u.get("role") == "person" and u.get("item") in lib]
    for sc, ids in _scenes(p):
        for prev, sid in zip(ids, ids[1:]):
            if p["shots"][sid].get("crosses_line"):
                continue
            for b in dict.fromkeys(x for x in people(sid) if x in people(prev)):
                (was, how_was), (now, how_now) = _way_of(p, prev, b, True), _way_of(p, sid, b, False)
                if was and now and was != now:
                    n = lib[b]["name"]
                    out.append((sid, "screen_direction", f"{n} {how_was} toward frame {was} in {prev} and {how_now} toward frame {now} in {sid}, and {sid} does not cross the "
                                                         f"line. The cut reads as a turn back: keep {n} going toward frame {was}, or tick Crosses the line on purpose if the "
                                                         "cut means it (Edit the shot)."))
                    break
    return out


# Words that say the cut is about everyone in it: a two-shot ("the two of them", "both") is about them all, not nobody.
_ALL_OF_THEM = re.compile(r"\b(?:both|the two of them|the pair|all of them|everyone|each other|together)\b", re.I)


def no_subject_notes(p):
    """A cut that is about nobody (no subject, its words name nobody and do not say "both" or "the two of them") with
    two people or more in view: H3 chooses whom the camera is on. The first cut reads who is in view as the shot starts;
    a later cut, everyone in the shot. One note a shot, naming its cuts, so one press quiets it."""
    out = []
    lib = p["library"]
    for sid in PR.film_order(p):
        sh = p["shots"][sid]
        start = in_view(p, sid)
        everyone = list(dict.fromkeys(PR.base_of(p, u["item"]) for u in sh.get("uses") or [] if u.get("role") == "person" and u.get("item") in lib))
        names = [lib[b]["name"] for b in everyone]
        bare = []  # (cut number, people in view)
        for i, c in enumerate(sh.get("cuts") or []):
            seen = start if i == 0 else everyone
            if len(seen) >= 2 and not _subject_of(p, c, names) and not _ALL_OF_THEM.search(str(c.get("action") or "")):
                bare.append((i + 1, len(seen)))
        if bare:
            many = max(n for _, n in bare)
            which = (f"Cut {bare[0][0]} of {sid} is" if len(bare) == 1 else
                     f"Cuts {', '.join(str(k) for k, _ in bare[:-1])} and {bare[-1][0]} of {sid} are")
            out.append((sid, "no_subject", f"{which} about nobody by name, and {many} people are in view: H3 chooses whom the camera is on. "
                                           f"Name who {'the cut is' if len(bare) == 1 else 'each cut is'} about in its words (Edit the shot, What happens)."))
    return out


def says_why(p, sc):
    """Whether a scene has begun to say why (step 7b): its intent or its turn, or a purpose on one of its shots. A colour
    note is not a reason."""
    return (any(str(sc.get(k) or "").strip() for k in ("intent", "turn"))
            or any(str((p["shots"].get(sid) or {}).get("purpose") or "").strip() for sid in sc.get("shots") or []))


def no_purpose_notes(p):
    """A shot that does not say why it is in the film (plan section 25, step 7b). A port of the old app's three_jobs
    (cs_lint.py), after the three-jobs rule of Visual Skills by Serge Shima (CC BY 4.0): a shot changes the emotion,
    moves the action or raises the pressure. Said only in a scene that has begun to say why (says_why): the old app's
    planner wrote a purpose for every shot (cs_planner.py, cs_director.py), so its check spoke of the shots left out;
    the Studio's rule planner writes none, so a film made before this step would get the note on every shot, and one
    note written in one scene would put it on every shot of the film (the page review of 2026-11-27)."""
    asking = {sid for sc in p["scenes"] if says_why(p, sc) for sid in sc.get("shots") or []}
    return [(sid, "no_purpose", f"{sid} has no purpose yet. Say why it is in the film: whether it changes the feeling, moves the action or raises the pressure "
                                "(Edit the shot, Why this shot).")
            for sid in PR.film_order(p) if sid in asking and not str(p["shots"][sid].get("purpose") or "").strip()]


def craft_notes(p):
    """[(shot id, rule, text)]: every craft note of the film, quieted or not (lint leaves out the quieted ones)."""
    return (opens_close_notes(p) + two_moves_notes(p) + enters_notes(p) + all_close_notes(p) + one_speed_notes(p) + screen_direction_notes(p)
            + no_subject_notes(p) + no_purpose_notes(p))


def safe_craft_notes(p):
    """craft_notes, for the film's checks and Edit the shot: advice never stops anything, so a note that cannot read an
    odd shot is left out (and said in the server's log) instead of stopping the film from opening or the preview."""
    try:
        return craft_notes(p)
    except Exception as e:  # noqa: BLE001 - any fault in advice code must stay harmless
        logging.getLogger(__name__).warning("the craft notes were left out: %s: %s", type(e).__name__, e)
        return []


def quiet_of(p, shot_id):
    """The craft notes the owner quieted for this shot ("Not for this shot")."""
    q = p["shots"][shot_id].get("quiet")
    return [r for r in q if r in CRAFT] if isinstance(q, list) else []
