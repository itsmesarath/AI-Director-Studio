"""Continuity and plan warnings for the Story and the Board. Advice only: nothing here blocks a run.

Each warning: {level: warn | info, shot, rule, text}. The text says what is wrong and what to do, in plain words.
Pure: reads the project dict.
"""
import re

from . import project as PR

MAX_CLIP_S, MIN_CLIP_S, MAX_CUTS, WORDS_PER_S, MAX_CHAIN = 15.0, 3.0, 3, 2.5, 4
# A carried clip: the carried frames (up to 1.6 s), a second before the first words, and a settled end. About 4 s of a
# carried shot is quiet; SETTLE_S is how long before its end the shot before a carried join should be done.
CARRY_QUIET_S, SETTLE_S = 4.0, 1.0
SIZE_WORD = {"EWS": "extreme wide shots", "WS": "wide shots", "MWS": "medium wide shots", "MS": "medium shots", "MCU": "medium close-ups", "CU": "close-ups", "ECU": "extreme close-ups"}


# Words in the film's look that ask for people. In a picture of a place they tend to add one (found 2026-11-15: a look
# ending "flat cel-shaded figures" put a stranger into an empty pond twice).
PEOPLE_WORDS = re.compile(r"\b(figures?|characters?|people|persons?|men|women|man|woman|boys?|girls?)\b", re.I)
# Words that say where somebody is. A still whose wording has none of them for a person can come back without the person.
PLACED = re.compile(r"\b(on|at|beside|by|under|behind|near|in front of|next to|foreground|background|doorway|doorstep|inside|outside|left|right|centre|center|middle|bank|edge)\b", re.I)


# Words that belong to one scene (its light, its palette, the lens, the frame) and not to how the film is made. A look
# is added to every picture; on one character or one object on plain grey these words fight "flat even light" and tint
# the thing itself (2026-11-16: a cream leaf came back indigo and green with amber lights on it).
SCENE_WORDS = re.compile(r"\b(night(?:time)?|midnight|day(?:light|time)?|dawn|dusk|sunset|sunrise|twilight|moon\w*|sun(?:light|lit|beams?)?|lit by|lighting|backlit|backlight|"
                         r"rim light|key light|fill light|light quality|diffused light|glow\w*|shadows?|volumetric|palette|lens|depth of field|bokeh|macro|9:16|16:9|frame|vertical|wide shot|close-up)\b", re.I)


# A Library "person" that is really many: a reference picture of it is framed as one standing figure and comes back as a person.
GROUP_WORDS = re.compile(r"\b(swarm|crowd|flock|herd|pack of|hundreds|thousands|dozens|villagers|soldiers|army)\b", re.I)


def scene_in_look(style):
    """The words in the film's look that describe a scene, in the order found: ["night", "palette", "lit by"]."""
    out = []
    for m in SCENE_WORDS.finditer(str(style or "")):
        if m.group(0).lower() not in out:
            out.append(m.group(0).lower())
    return out


def look_for_sheet(style):
    """The look for a picture of one character or one object on plain grey: the parts of it that name a scene's light,
    palette, lens or frame are left out. -> (the look, the words that were left out). Unchanged when nothing in it is
    about a scene, or when nothing would be left."""
    s = " ".join(str(style or "").split()).rstrip(".")
    parts = re.split(r"\s*[,;]\s+", s)
    keep = [re.sub(r"^and\s+", "", c) for c in parts if not SCENE_WORDS.search(c)]
    if not s or not keep or len(keep) == len(parts):
        return (s + "." if s else ""), []
    return ", ".join(keep) + ".", scene_in_look(s)


def people_in_look(style):
    """The words in the film's look that ask for people, in the order found: ["figures"]."""
    out = []
    for m in PEOPLE_WORDS.finditer(str(style or "")):
        if m.group(0).lower() not in out:
            out.append(m.group(0).lower())
    return out


def size_of(cut):
    """A cut's shot size: its own field, or the first word of its framing ("WS, eye level", "CU - three-quarter")."""
    s = str(cut.get("size") or "").upper()
    if s in SIZE_WORD:
        return s
    m = re.match(r"\s*([A-Za-z]+)", str(cut.get("framing") or ""))
    return m.group(1).upper() if m and m.group(1).upper() in SIZE_WORD else ""


# Respect for sacred figures (the project's rule: no mocking, sexualised, grotesque or underfoot framing). A still is
# where the frame is fixed, so a first cut that reads as a tilted frame, or that puts the figure under someone's feet,
# is said: on the shot, and on its still's run card. The tilted frame is the one angle the old app's list holds
# (web/cs/prompting_data.json, sacred_risky_angles); since the skill's correction (plan section 25.8, decision 6) a camera
# below or above the figure's eye level is said too: a figure a community reveres gets a level frame at their eye level.
# Kneeling at someone's feet is devotion, so it is not flagged. Every cut is read, with its Camera and How it looks (the
# words Direct, Kept words and Direct every shot write). Advice only: it never blocks.
TILTED = re.compile(r"\b(dutch(?: tilt| angle)?|tilted|canted|skewed)\b", re.I)
# a camera below or above eye level, said in words (Camera, How it looks, What happens); the cut's own angle is read by
# ANGLE_OFF_EYE. "Firelight from below" is light, not the camera, so a bare "from below" is not read in the words.
OFF_EYE = re.compile(r"\b(?:low|high)[- ]angles?\b|\b(?:worm|bird)['’]?s[- ]eye\b", re.I)
# the cut's own angle (its framing field) below or above eye level. Lint's own reading, not compile.off_level's, which
# also takes any "up", "down" or "under" and so read "eye level, looking down at the pond" as off level (the safety
# review of the section 25 fixes, N3); off_level stays as it is, since the still's built words follow it.
ANGLE_OFF_EYE = re.compile(r"(?<![-\w])(?:low|high)\b|\b(?:overhead|aerial)\b|\btop[- ]down\b|\b(?:worm|bird)['’]?s?[- ]eye\b|"
                           r"\bfrom (?:below|above)\b|\b(?:below|above) (?:the )?eye[- ]level\b", re.I)
UNDERFOOT = re.compile(r"\b(underfoot|under (?:his|her|their|its|the|\w+'s) (?:foot|feet|heel|boot|boots)|trampl\w+|trodden|stepp?ed on|steps on)\b", re.I)


def unmarked(p):
    """The people nobody has said are sacred figures, or are not, in a film that has one: the Library's own people (not
    the versions in their folders, which take their base's answer) with no `sacred` mark, whom the names do not show
    as sacred. A film whose hero is listed as "Child" or "the newborn" is read wrongly by name alone, and the code
    cannot know it: it asks. [] for a film with no sacred figure, which is asked nothing."""
    from . import compile as CP  # here, not at the top: compile builds on this module
    people = [it for it in p["library"].values() if it.get("kind") == "person"]
    if not any(CP.sacred(p, it) for it in people):
        return []
    return [it for it in people if not it.get("base") and it.get("sacred") is None and not CP.sacred(p, it)]


def sacred_question(name):
    """The one sentence that asks. Only the person at the Studio can answer it: no code sets the mark."""
    return (f"{name[:1].upper() + name[1:]} is not marked as a sacred figure, or as not one, and the name does not say. If {name} is a sacred or revered figure, choose Yes in the Library "
            f"(Edit {name}, A sacred or revered figure): stills and pictures of {name} then say so. If not, choose No.")


def revered_in(p, shot_id):
    """The names of the sacred figures in a shot (compile.sacred), in the order the shot uses them."""
    from . import compile as CP  # here, not at the top: compile builds on this module
    lib = p["library"]
    return list(dict.fromkeys(lib[u["item"]]["name"] for u in p["shots"][shot_id].get("uses") or [] if u.get("item") in lib and CP.sacred(p, lib[u["item"]])))


def respect_notes(p, shot_id, asked=None, first_only=False):
    """What to look at before a still of a sacred figure is made; [] when the shot has none or nothing reads as a risk.
    It also asks, of each person in the shot whom nobody has marked either way (unmarked): are they a sacred figure?
    Advice only: nothing here blocks, and a Yes or a No in the Library ends the question. `asked`: the ids already
    asked about (lint passes one set for the film, so each person is asked about once, on the first shot they are in);
    without it the question is on every shot they are in (the still's run card). `first_only`: the still's run card,
    which is made from the first cut alone, reads that cut only (the page review of the section 25 fixes, 4)."""
    from . import compile as CP  # here, not at the top: compile builds on this module
    sh = p["shots"][shot_id]
    lib = p["library"]
    ask = []
    in_shot = {PR.base_of(p, u["item"]) for u in sh.get("uses") or [] if u.get("item") in lib}
    for it in unmarked(p):
        if it["id"] in in_shot and (asked is None or it["id"] not in asked):
            ask.append(sacred_question(it["name"]))
            if asked is not None:
                asked.add(it["id"])
    who = revered_in(p, shot_id)
    cuts = (sh.get("cuts") or [])[:1 if first_only else None]
    if not who or not cuts:
        return ask
    names = who[0] if len(who) == 1 else ", ".join(who[:-1]) + " and " + who[-1]
    # every cut is read, not only the first (Phase 2, step 1): a tilt or an underfoot frame in cut 3 is in the clip too.
    # The opening belongs to the first cut: the still and the clip's first frame show it.
    # Camera and How it looks are read too (the joint review of section 25, R1): Direct moves a camera sentence into Camera,
    # and the AI writes How it looks, so a tilt or an underfoot frame can sit there and nowhere else.
    # the angle as the plan gave it, also in the old app's "MS · low" (PR.planned_angle: advice only, the build is not
    # read from it; the local trial of step 5 found the low angles on Kesari in the imported ep01 unread)
    words = [" ".join(str(x or "") for x in (PR.planned_angle(c), CP.cut_words(c), c.get("camera"), c.get("look"), sh.get("opens") if i == 0 else ""))
             for i, c in enumerate(cuts)]
    # the cut's own angle below or above eye level (low, high, overhead; a low dutch angle is both), words that say so, or
    # the camera looking up or down at the figure by name
    at = re.compile(r"\blooking (?:up|down) (?:at|on|to|towards?) (?:" + "|".join(re.escape(n) for n in who) + r")\b", re.I)
    off_eye = [bool(ANGLE_OFF_EYE.search(PR.planned_angle(c)) or OFF_EYE.search(w) or at.search(w)) for c, w in zip(cuts, words)]

    def which(rule):
        hit = [i + 1 for i, w in enumerate(words) if (off_eye[i] if rule is OFF_EYE else rule.search(w))]
        if not hit:
            return ""
        if hit == [1]:
            return "its first cut reads"
        return f"its cut {hit[0]} reads" if len(hit) == 1 else f"its cuts {', '.join(map(str, hit[:-1]))} and {hit[-1]} read"

    out = []
    if which(TILTED):
        out.append(f"{shot_id} shows {names}, and {which(TILTED)} as a tilted frame. A tilted frame reads as unease: for a revered figure keep the frame level.")
    if which(OFF_EYE):
        # an angle read only from a framing imported from the old app is not told to H3 and Edit the shot shows none, so
        # the note says where it is (page review of the local trial's fixes, 1)
        old = [c.get("framing") for c, w, off in zip(cuts, words, off_eye) if off and not CP.angle_of(c) and ANGLE_OFF_EYE.search(PR.planned_angle(c))
               and not OFF_EYE.search(" ".join(str(x or "") for x in (CP.cut_words(c), c.get("camera"), c.get("look")))) and not at.search(w)]
        where = (f" The angle is only in the framing imported from the old app (\"{old[0]}\"): H3 is not told it, Edit the shot shows no angle, "
                 "and Save the shot keeps the cut at eye level." if old else "")
        out.append(f"{shot_id} shows {names}, and {which(OFF_EYE)} as a camera below or above their eye level. For a revered figure keep the camera at eye level: "
                   "carry the feeling through pose, distance and hands (Edit the shot)." + where)
    if which(UNDERFOOT):
        out.append(f"{shot_id} shows {names}, and {which(UNDERFOOT)} as someone under another's feet. A sacred figure is never shown underfoot: change the action or the angle (Edit the shot).")
    return out + ask


ONE = {"MS": "a medium shot", "MCU": "a medium close-up", "CU": "a close-up"}


def two_shot_heights(p, shot_id):
    """A first cut at MS, MCU or CU with two or more people in view, one sitting or kneeling and another standing: no frame
    from the waist up holds both faces, and the engine widens it (The Red Kite S03, 2026-11-19). Advice only: the size is
    the owner's. -> the sentence, or ""."""
    from . import blocking as BL  # here: blocking reads this module
    sh = p["shots"][shot_id]
    cuts = sh.get("cuts") or []
    if not cuts or size_of(cuts[0]) not in ("MS", "MCU", "CU"):
        return ""
    lib = p["library"]
    there = {PR.base_of(p, i) for i in sh["first"] if i in lib} if isinstance(sh.get("first"), list) else None
    people = list(dict.fromkeys(lib[u["item"]]["name"] for u in sh.get("uses") or [] if u.get("role") == "person" and u.get("item") in lib
                                and (there is None or PR.base_of(p, u["item"]) in there)))
    if len(people) < 2:
        return ""
    words = str(sh.get("opens") or cuts[0].get("action") or "")
    poses = {n: BL.pose_of(words, n) for n in people}
    low = next((n for n in people if poses[n]), None)
    up = next((n for n in people if not poses[n]), None)
    if not low or not up:
        return ""
    return (f"{low} {poses[low]} and {up} stands in {ONE[size_of(cuts[0])]}. {low}'s head is at about {up}'s waist, so a frame from the waist up "
            f"cannot hold both faces, and the engine widens it. Make the first cut a medium wide shot, or frame it on {low} with only {up}'s hand in view (Edit the shot).")


def graded_light_note(p, shot_id):
    """Advice, never a block: the shot's kept take is graded (Weather and light) to an end time that says another light than its
    scene's, when the scene's light is an hour. -> the sentence, or ""."""
    from . import colour as COL  # here: colour reads the cut, which no other rule needs
    sh = p["shots"][shot_id]
    t = next((x for x in sh.get("takes") or [] if x.get("n") == sh.get("kept")), None) if sh.get("kept") is not None else None
    end = COL.time_key(t).split(">")[-1]
    says = TIME_LIGHT.get(end)
    try:
        sc = PR.get_scene(p, sh["scene"])
    except Exception:
        return ""
    light = str(sc.get("light") or "").upper()
    if not says or light not in set(HOURS.values()) or says == light:
        return ""
    return f"{shot_id}'s kept take is graded to {end.replace('_', ' ')}; scene {sc['id']} is {light}."


def lint(p):
    out = []
    add = lambda level, shot, rule, text: out.append({"level": level, "shot": shot, "rule": rule, "text": text})
    order = PR.film_order(p)
    lib = p["library"]
    people = {it["id"]: it["name"] for it in lib.values() if it["kind"] == "person"}
    prev = None  # (shot id, scene, last cut)
    chain = 0
    from . import pace as PC  # here: pace reads this module
    asked = set()  # the people already asked about (is this a sacred figure?): once each, on the first shot they are in
    for sid in order:
        sh = p["shots"][sid]
        cuts = sh.get("cuts") or []
        length = float(sh.get("length_s") or 0)
        if length > MAX_CLIP_S:
            add("warn", sid, "length", f"{sid} is {length:g} s, longer than one clip can be ({MAX_CLIP_S:g} s). Split it in two.")
        elif 0 < length < MIN_CLIP_S:
            add("info", sid, "length", f"{sid} is {length:g} s, very short for a clip. Join it to a neighbour or give it more time.")
        slow = PC.note(p, sid)  # long for its action: H3 stretches each beat to fill the clip
        if slow:
            add("info", sid, "pace", slow)
        if len(cuts) > MAX_CUTS:
            add("info", sid, "cuts", f"{sid} has {len(cuts)} cuts in one clip. More than {MAX_CUTS} often come out rushed.")
        speakers = list(dict.fromkeys(l.get("speaker") for l in sh.get("lines") or [] if l.get("speaker")))
        if len(speakers) > 1:
            add("warn", sid, "speakers", f"{sid} has lines for {' and '.join(speakers)}. Give each speaker their own shot.")
        words = sum(len(str(l.get("text", "")).split()) for l in sh.get("lines") or []) + sum(len(str(n).split()) for n in sh.get("narration") or [])
        if words and length and words / WORDS_PER_S > length + 0.5:
            add("warn", sid, "line_time", f"The words in {sid} need about {words / WORDS_PER_S:.0f} s and the shot is {length:g} s. Lengthen the shot or shorten the line.")
        uses = sh.get("uses") or []
        for u in uses:
            if u.get("item") not in lib:
                add("warn", sid, "missing_item", f"{sid} uses {u.get('item')}, which is not in the Library.")
        if not any(u.get("role") == "place" for u in uses):
            add("warn", sid, "no_place", f"{sid} has no place picture. Add the place it happens in.")
        text = " ".join(" ".join([str(c.get("action") or "")] + [str(m.get("action") or "") for m in c.get("moments") or []]) for c in cuts) + " " + str(sh.get("action") or "")  # each cut with its moments
        used = {u.get("item") for u in uses}
        for iid, name in people.items():
            if iid not in used and re.search(r"\b" + re.escape(name) + r"\b", text, re.I) and not any(lib[x]["name"].lower() == name.lower() for x in used if x in lib):
                add("warn", sid, "person_not_in", f"{name} is named in {sid} but their picture does not go in. Add {name} to the shot.")
        carried = sh.get("join", "cut") != "cut" and prev is not None
        if carried and prev[1] != sh["scene"]:
            add("warn", sid, "carry_scene", f"{sid} carries on from {prev[0]}, which is in another scene. A carried join continues one moment in one place: make this join a cut.")
        elif carried and cuts and prev[2] is not None and size_of(cuts[0]) and size_of(prev[2]) and size_of(cuts[0]) != size_of(prev[2]):
            add("warn", sid, "carry_framing", f"{sid} carries on from {prev[0]} with no cut, but it starts as {SIZE_WORD[size_of(cuts[0])]} and {prev[0]} ends as {SIZE_WORD[size_of(prev[2])]}. "
                                              f"Start {sid} on the framing {prev[0]} ends on, or make this join a cut.")
        if carried and prev[1] == sh["scene"]:
            # the airlock (compile.clip_prompt): a carried clip's first words wait for the carried frames and about a second more
            if words and length and words / WORDS_PER_S + CARRY_QUIET_S > length + 0.5:
                add("warn", sid, "carry_words", f"{sid} carries on from {prev[0]}: its first words wait for the carried frames and about a second more, and it should end settled. "
                                                f"Its words need about {words / WORDS_PER_S:.0f} s, and with about {CARRY_QUIET_S:g} s of quiet that is {words / WORDS_PER_S + CARRY_QUIET_S:.0f} s; "
                                                f"the shot is {length:g} s. Shorten the words, give the shot more time, or make this join a cut.")
            unsettled = settled_note(p, prev[0], sid)
            if unsettled:
                add("info", prev[0], "land_settled", unsettled)
        last = None
        for i, c in enumerate(cuts):
            if not str(c.get("action") or "").strip():
                add("info", sid, "empty_cut", f"Cut {i + 1} of {sid} has no action yet.")
            sz = size_of(c)
            before = last if last is not None else (prev[2] if prev and prev[1] == sh["scene"] and not carried else None)
            same_subject = str(before.get("subject") or "") == str(c.get("subject") or "") if before is not None else False  # a shot and its reverse shot are not a jump
            if before is not None and sz and size_of(before) == sz and sz not in ("WS", "EWS") and same_subject:
                where = f"cuts {i} and {i + 1} of {sid}" if last is not None else f"the end of {prev[0]} and the start of {sid}"
                add("warn", sid, "jump_cut", f"{where[0].upper() + where[1:]} are both {SIZE_WORD[sz]}. The cut will jump: make one wider or closer.")
            last = c
        mixed = two_shot_heights(p, sid)
        if mixed:
            add("warn", sid, "two_shot_heights", mixed)
        for said in respect_notes(p, sid, asked):
            add("info", sid, "respect", said)
        graded = graded_light_note(p, sid)
        if graded:
            add("info", sid, "graded_light", graded)
        chain = chain + 1 if sh.get("join", "cut") != "cut" else 0
        if chain == MAX_CHAIN:
            add("warn", sid, "chain", f"{sid} is the {MAX_CHAIN + 1}th clip in a row that carries on from the one before. Picture and sound drift over a long chain: make this one a cut.")
        for at, said in [("how the shot opens", sh.get("opens"))] + [(f"cut {i + 1}", c.get("action")) for i, c in enumerate(cuts)] + \
                [(f"the state of {lib[u['item']]['name']}", u.get("job")) for u in uses if u.get("item") in lib and u.get("job")]:
            m = LEANS.search(str(said or ""))
            if m:
                add("warn", sid, "leans", f"The words of {at} in {sid} point at something the engine cannot see (\"{_quote(str(said), m.start(), m.end(), before=0)}\"). "
                                          "Each still and each clip is made from its own words alone: say what is there (Edit the shot).")
                break
        given = set()
        if p["shots"][sid].get("clip_from") == "references" and sh.get("join", "cut") == "cut":  # a reference clip (links.from_refs; a carried join wins) has no still to fix which way anyone goes: the words have to say it
            for rule, said in direction_notes(p, sid):
                add("info", sid, rule, said)
                given.add(rule)
        from . import detail as DT  # here: detail reads this module
        for rule, said in DT.check(p, sid):  # the detail check (The Red Kite): advice, never a block
            if rule.replace("detail_", "") not in given:
                add("info", sid, rule, said)
        prev = (sid, sh["scene"], cuts[-1] if cuts else None)
    from . import continuity as CT  # here: continuity reads this module
    for sid, rule, text in CT.state_notes(p) + CT.side_notes(p) + CT.axis_notes(p) + CT.coverage_notes(p) + CT.small_change_notes(p) + CT.eyeline_notes(p):
        add("info" if rule in ("small_change", "no_reverse", "state_revert") else "warn", sid, rule, text)
    # the craft notes (plan section 25, step 4): advice with its fix, each one the owner can quiet for one shot
    for sid, rule, text in CT.safe_craft_notes(p):
        if rule not in CT.quiet_of(p, sid):
            out.append({"level": "info", "shot": sid, "rule": rule, "text": text, "craft": True})
    return out


# ---------------------------------------------------------------- which way: movement and the place's parts (reference clips)
# The Red Kite's first reference clip (2026-11-20): the place's picture has its steps running down toward the camera, so
# Dadu climbing up goes away from it, back to the camera; nothing in the words said so, and he came up facing it. A clip
# from reference pictures has no still to fix this: the words have to say which way. Advice only, never a block.
GOES = re.compile(r"\b(?:climb(?:s|ed|ing)?|comes? (?:up|down|in|out)|coming (?:up|down|in|out)|goes (?:up|down)|going (?:up|down)|walk(?:s|ed|ing)?|"
                  r"run(?:s|ning)?|enter(?:s|ed|ing)?|leav(?:es|ing)|drive(?:s|n)?|driving|cross(?:es|ed|ing)|turn(?:s|ed|ing)?)\b", re.I)
WHICH_WAY = re.compile(r"\b(?:(?:toward|towards|to|into|facing|from)\s+(?:the\s+)?(?:frame|screen)\s+(?:left|right)|"
                       r"(?:toward|towards|away from|into|past|at|to)\s+(?:the\s+)?camera|(?:his|her|their|its|\w+['’]s)\s+back\s+to\s+(?:the\s+)?camera|"
                       r"left to right|right to left|(?:to|toward|towards)\s+(?:the\s+|his\s+|her\s+|their\s+|its\s+)?(?:left|right)|"
                       r"(?:out of|into|across)\s+(?:the\s+)?frame|frame\s+(?:left|right))\b", re.I)
PARTS_GONE_THROUGH = ("stairs", "steps", "staircase", "door", "doorway", "gate", "path", "road", "ladder")
_PART = re.compile(r"\b(" + "|".join(PARTS_GONE_THROUGH) + r")\b", re.I)


def direction_notes(p, shot_id):
    """[(rule, sentence)]: a cut whose action moves someone or something (climbs, walks, turns ...) with no way relative to
    the frame or the camera in its words, or in the path of whoever it names (Edit the shot); and a part of the place they
    go through (steps, a door, a road ...) whose place words do not say which way it runs in the place's picture."""
    from . import links as LK  # here: links reads this module
    sh = p["shots"][shot_id]
    lib = p["library"]
    paths = {k: str(v) for k, v in (sh.get("paths") or {}).items() if k in lib}
    out = []
    parts_seen = []
    for i, c in enumerate(sh.get("cuts") or []):
        action = " ".join(str(c.get("action") or "").split())
        m = GOES.search(action)
        if not m:
            continue
        named = [k for k in paths if re.search(r"\b" + re.escape(lib[k]["name"]) + r"\b", action + " " + str(c.get("subject") or ""), re.I)]
        if not WHICH_WAY.search(action) and not any(WHICH_WAY.search(paths[k]) for k in named):
            out.append(("which_way", f"Cut {i + 1} of {shot_id} has movement (\"{_quote(action, m.start(), m.end(), before=1, after=3)}\") with no way relative to the frame or the camera. "
                                     "A clip from reference pictures has no still to fix it: say it in the action or in the path (Edit the shot), such as "
                                     "\"away from the camera\", \"toward frame left\" or \"from left to right\"."))
        parts_seen += [x.lower() for x in _PART.findall(action + " " + " ".join(paths[k] for k in named))]
    place = next((lib[u["item"]] for u in sh.get("uses") or [] if u.get("role") == "place" and u.get("item") in lib), None)
    if place and parts_seen:
        sc = PR.get_scene(p, sh["scene"])
        words = " ".join([str(((p.get("text") or {}).get("places") or {}).get(sc.get("place")) or ""), PR.full_text(p, place)])
        sentences = re.split(r"(?<=[.!?;:])\s+", " ".join(words.split()))
        for part in dict.fromkeys(parts_seen):
            if not any(re.search(r"\b" + part + r"\b", s, re.I) and WHICH_WAY.search(s) for s in sentences):
                verb = "open" if part in ("door", "doorway", "gate") else "run" if part.endswith("s") else "runs"
                verb = "opens" if verb == "open" else verb
                out.append(("part_way", f"In {shot_id} someone goes through the {part} of {LK._name(p, place['id'])}, and its words do not say which way the {part} {verb} in its picture. "
                                        f"Say it in the place's words, from the picture's camera, such as \"the {part} {verb} toward the camera\" (Library, Edit)."))
    return out


# a last cut that is still moving: a carried join would start inside the movement
MOVING = re.compile(r"\b(?:runs?|running|walks?|walking|climbs?|climbing|jumps?|jumping|falls?|falling|turns?|turning|rises?|rising|lifts?|lifting|reaches?|reaching|"
                    r"spins?|spinning|throws?|throwing|swings?|swinging|crosses|crossing|dips?|climbs into|starts? to|begins? to)\b", re.I)


def settled_note(p, shot_id, next_id):
    """The shot before a carried join should end settled: its last cut not in the middle of an action, and its words done
    about a second before its end. -> the advice sentence, or ""."""
    sh = p["shots"][shot_id]
    cuts = sh.get("cuts") or []
    length = float(sh.get("length_s") or 0)
    last = cuts[-1] if cuts else {}
    why = []
    m = MOVING.search(str(last.get("action") or ""))
    if m:
        why.append(f"its last cut is still moving (\"{_quote(str(last.get('action')), m.start(), m.end(), before=1, after=2)}\")")
    words = sum(len(str(l.get("text", "")).split()) for l in sh.get("lines") or []) + sum(len(str(n).split()) for n in sh.get("narration") or [])
    if words and length and words / WORDS_PER_S > length - SETTLE_S:
        why.append("its words run to its last second")
    if not why:
        return ""
    return (f"{next_id} carries on from the last frames of {shot_id}, and {' and '.join(why)}. End {shot_id} settled: the movement done and the words finished about "
            f"{SETTLE_S:g} s before the end, so the join carries a held moment, not the middle of an action or a line (Edit the shot).")


def by_shot(warnings):
    out = {}
    for w in warnings:
        out.setdefault(w["shot"], []).append(w)
    return out


# ---------------------------------------------------------------- a Library description, read as a picture's brief
# What a description needs before a picture is made from it: advice, one sentence each, quoting the words it means.
# Nothing here writes, rewrites or blocks: the words are the owner's, and so is the mending (the Library's Edit).
THIN = {"person": 40, "place": 40, "object": 25}  # under this many words a picture is mostly the engine's guess
COLOUR_WORDS = re.compile(r"\b(red|orange|yellow|green|blue|purple|violet|pink|brown|black|white|grey|gray|golden|gold|silver|cream|ivory|tan|beige|ochre|amber|crimson|scarlet|maroon|"
                          r"indigo|turquoise|teal|saffron|bronze|copper|russet|tawny|olive|navy|rust|peach|rose|lilac|mauve|khaki|charcoal|sand|sandy|chestnut|auburn|"
                          r"vermilion|magenta|emerald|jade|umber|sienna|terracotta)\b", re.I)
MATERIAL_WORDS = re.compile(r"\b(cotton|silk|wool|woollen|linen|leather|jute|hemp|velvet|satin|muslin|canvas|felt|fur|hide|wood|wooden|bamboo|cane|stone|clay|terracotta|ceramic|"
                            r"porcelain|glass|paper|metal|iron|steel|brass|bronze|copper|gold|silver|tin|bone|ivory|shell|beads?|straw|reeds?|rope|wax|plastic|rubber|pearls?|"
                            r"feathers?|wicker|rattan|khadi|denim|lace|gauze|bark|horn|coral|enamel|lacquer|tweed|chiffon|brocade)\b", re.I)
UNSEEN = re.compile(r"\b(dignified|protective|compassionate|attentive|curious|noble|wise|brave|loving|presence)\b", re.I)
# Words that point at something the engine cannot see: another description, another shot, clip or scene, a box of a
# layout. Each picture and each clip is made from its own words alone (our own patterns, 2026-11-20).
LEANS = re.compile(r"^\s*the same\b|\bas before\b|\bas (?:it was |they were |he was |she was )?(?:earlier|previously)\b"
                   r"|\b(?:previous|prior|preceding|last|next|following|earlier) (?:clip|shot|scene|take)s?\b"
                   r"|\b(?:as|like) (?:in|at) (?:the )?(?:first|last|earlier|previous|opening|other) (?:shot|clip|scene|cut|still|frame)\b"
                   r"|\b(?:in|from|as in|like in|since) S\d{2}\b|\bbox(?:es)? ?\d+\b|\bshot \d+\b", re.I)
HOURS = {"night": "NIGHT", "midnight": "NIGHT", "dawn": "DAWN", "sunrise": "DAWN", "morning": "MORNING", "noon": "DAY", "midday": "DAY", "afternoon": "DAY",
         "dusk": "DUSK", "sunset": "DUSK", "twilight": "DUSK", "evening": "DUSK"}
_HOUR = re.compile(r"\b(" + "|".join(HOURS) + r")\b", re.I)
# Weather and light (plan 26.11): the scene light a kept take's end time says. Golden hour and storm light say none: they sit in more
# than one hour. scene.light and the film's light words are the owner's and are never written; lint only says when they differ.
TIME_LIGHT = {"night": "NIGHT", "moonlit_night": "NIGHT", "blue_hour": "DUSK", "brighter": "DAY"}
# the parts of ONE place: a film's words for a light that speak of them are true in that place only
PLACE_NOUNS = ("mouth", "entrance", "floor", "canopy", "interior", "wall", "water", "window", "door", "roof", "trunk")


def _quote(text, start, end, before=1, after=3):
    """The words round a match, inside its own clause: `before` words before it and up to `after` words after."""
    left = re.split(r"[,.;:!?]", text[:start])[-1].split()
    rest = re.split(r"[,.;:!?]", text[end:])[0]
    tail = re.match(r"\S*", rest).group(0)  # what is joined to the match with no space: the 's of "Anjana's"
    return " ".join((left[-before:] if before else []) + [text[start:end] + tail] + rest[len(tail):].split()[:after])


def _listed(words):
    words = list(dict.fromkeys(words))
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def words_notes(p, item):
    """What to look at in one Library item's description before a picture is made from it.
    -> [{"rule", "text", "where"}]: `where` is the item's id (the Library's Edit is where it is mended). [] for an item
    with no words: a picture that was uploaded needs none, and a design without words is refused by its recipe."""
    it = p["library"][item] if isinstance(item, str) else item
    kind = it.get("kind")
    if kind not in THIN:
        return []
    text = " ".join(str(PR.place_text(p, it) if kind == "place" else PR.full_text(p, it)).split())
    if not text:
        return []
    name, out = it["name"], []
    add = lambda rule, said: out.append({"rule": rule, "text": said, "where": it["id"]})
    n = len(text.split())
    if n < THIN[kind]:
        need = {"person": "about 100 to 200: age and build, skin or fur, face, hair, each piece of clothing with its colour and cloth, and the one mark",
                "place": "about 110 to 150: what it is, the ground in front, the fixed things in the middle with where each is, and what is far",
                "object": "about 40 to 80: its shape, what it is made of, its colour and finish, its parts and markings"}[kind]
        add("thin", f"{name} is described in {n} words. A picture needs {need}. What the words leave out, the engine makes up, and makes up differently each time.")
    if kind != "place":
        if not COLOUR_WORDS.search(text):
            add("colour", f"The words for {name} name no colour. Say the colour of each part: the engine chooses its own otherwise.")
        if not MATERIAL_WORDS.search(text):
            add("material", f"The words for {name} name no material (which cloth, metal, wood or stone). Say what each part is made of.")
    from . import compile as CP  # here, not at the top: compile builds on this module
    m = CP.BAN.search(text)
    if m:
        add("absent", f"The words say what is not there (\"{_quote(text, m.start(), m.end())}\"). The engine draws what is named: say what is there instead.")
    if kind == "person":
        seen = [x.group(0).lower() for x in UNSEEN.finditer(text)]
        if seen:
            quoted = _listed(['"' + w + '"' for w in seen])  # outside the f-string: a backslash in one is refused before Python 3.12
            add("unseen", f"{quoted} cannot be seen in a picture; such words belong in a shot's action or delivery. Say what shows it: the eyes, the mouth, how they stand.")
    if kind != "place":
        mine = PR.base_of(p, it["id"])
        others = list(dict.fromkeys(o["name"].strip() for o in p["library"].values() if o.get("kind") == "person" and PR.base_of(p, o["id"]) != mine and o["name"].strip()
                                    and o["name"].strip().lower() != name.strip().lower()))
        hits = sorted((x.start(), x.end()) for o in others for x in re.finditer(r"\b" + re.escape(o) + r"\b", text, re.I))
        own = [o for o in others if kind == "object" and re.search(r"\b" + re.escape(o) + r"\b", name, re.I)]
        if hits:
            span = text[hits[0][0]:hits[-1][1]]
            said = span if len(hits) > 1 and len(span.split()) <= 12 else _quote(text, hits[0][0], hits[0][1], before=0, after=2)
            add("story", f"These words tell the story (\"{said}\"). A name in them can bring that person into the picture: say what it looks like.")
        elif own:
            add("story", f"The name \"{name}\" holds {_listed(own)}'s name. A name in a thing's words can bring that person into the picture: name the thing by what it is.")
    m = LEANS.search(text)
    if m:
        whole = {"place": "the place", "person": "them", "object": "the thing"}[kind]
        add("leans", f"The words lean on another description (\"{_quote(text, m.start(), m.end(), before=0)}\"). Each picture is made from its own words alone: describe {whole} whole here.")
    if kind == "place":
        light = str(it.get("light") or "").upper()
        # only for a light that is an hour: a light called FOREST or STORM says nothing about the time of day
        wrong = [x for x in _HOUR.finditer(text) if light in set(HOURS.values()) and HOURS[x.group(0).lower()] != light]
        if wrong:
            x = wrong[0]
            add("hour", f"{name} is seen in {light.lower()} light, and its words say \"{_quote(text, x.start(), x.end(), before=2, after=0)}\". "
                        "Keep the hour out of the place's words: they are true at any hour, and the light has its own box (The light here).")
        lit = " ".join(str(((p.get("text") or {}).get("lights") or {}).get(it.get("light")) or "").split())
        gone = [w for w in PLACE_NOUNS if re.search(r"\b" + w + r"s?\b", lit, re.I) and not re.search(r"\b" + w + r"s?\b", text, re.I)]
        if gone:
            add("light", f"The film's words for {light.lower()} speak of \"the {gone[0]}\", which {name} does not have: keep a light's words to its source, direction and colour "
                         "(Story, Look and places), and put how it falls here in The light here.")
    return out


def library_notes(p):
    """words_notes for the whole Library -> {item id: [notes]} for the items that have any (the Library's own places,
    people and things: a version in a folder takes its base's words), and under "" the one note about the film's look."""
    out = {}
    look = scene_in_look((p.get("text") or {}).get("style"))
    if look:
        out[""] = [{"rule": "look", "where": "look", "text": f"The film's look names {_listed(look[:6])}. A look goes into every picture and can colour it against its own light: "
                                                             "keep the look to how the film is made (Story, Look and places)."}]
    for iid, it in p["library"].items():
        if it.get("kind") in THIN and not it.get("base"):
            notes = words_notes(p, it)
            if notes:
                out[iid] = notes
    return out
