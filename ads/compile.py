"""Compiler v2: a shot becomes the exact prompt MiniMax H3 is given, in H3's own fields. Deterministic: the same
shot always compiles to the same text, and the run card shows that text before anything runs.

Follows MiniMax's base prompt guide (read 2026-11-14, docs/VIDEO_PROMPT_WRITING_GUIDE_base_en.md in MiniMaxAI/MiniMax-H3):
  - a first-frame clip opens with the fixed line "For the target video, at 0.00 seconds into the target video,
    <Picture 1> (from [Shot 1]) is fully referenced.", a blank line, then three fields;
  - integrated_multimodal_description: [Shot 1] ... [Shot 2] At 00:05.000, the camera cuts to ...  (one cut time, never a range);
  - a speaker is "(S1)" with the id kept across the film; spoken words go inside <d>[English] ...</d>; narration is
    "says in an off-screen voiceover" followed by closed lips;
  - overall_soundscape and non_diegetic_music are always filled ("N/A" for music when there is none);
  - no lists of things to avoid: H3 has no negative prompt, and naming a thing to avoid tends to add it.
  - a clip that carries on from the clip before is given that clip's last frames as a guide, not a picture, so the
    text model sees no <Picture>: the guide's rule for that case ("T2VA has no image-alignment instruction and begins
    directly with the three core fields") applies, and every cut time moves later by the carried frames.
Also the shot's still (the approved picture a clip starts from) is planned here. Pure: reads the project dict only.

What the audit of 2026-11-16 changed (plan section 23):
  - words are written in the cut they are said in (see clip_prompt); they used to fall into the last cut;
  - the first cut names only who is in the first frame (the shot's `first`, as the still has it); someone who comes in
    later gets one fixed sentence in the cut that brings them in (frame_people, frame_line, enter_lines);
  - a cut's camera angle is said when it is not eye level (angle_of), in the clip and in the still;
  - a still says how the shot opens when the shot has `opens`, and everyone in it is shown with dignity (dignity_line);
  - a shot too long for one clip, a blocking whose place or framing has changed, and a box that is missing are said
    on the run card. Nothing here starts a run.
"""
import json
import math
import os
import re

from . import blocking as BL
from . import continuity as CT
from . import identity as IDENTITY
from . import choreography as CHOREO
from . import performance as ACTING
from . import craft as CR
from . import detail as DT
from . import pace as PC
from . import picsize as PS
from . import lint as LN
from . import links as LK
from . import project as PR
from . import sizes as SZ

ALIGN_FIRST = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced."
FPS, GRID, MIN_FRAMES, MAX_FRAMES = 24, (17, 5), 124, 362
SIZE_PHRASE = {"EWS": "an extreme wide shot", "WS": "a wide shot", "MWS": "a medium wide shot", "MS": "a medium shot", "MCU": "a medium close-up",
               "CU": "a close-up", "ECU": "an extreme close-up"}
BAN = re.compile(r"\b(no|not|never|without|don't|doesn't|avoid)\b", re.I)
NARRATOR = "Narrator"
STILL_SIZE = PS.DRAFT["still"]  # the draft size; a film's own size comes from ads/picsize.py
STILL_MAX_PICTURES = 4
# What the place's picture is for, by how close the camera is. Told to "keep its layout exactly", the engine gives back
# the place picture's own wide view for every shot: an extreme close-up of a leaf, of a foot and of a lantern all came
# back as the whole banyan tree, two of them with nobody in it (The Smallest Light, 2026-11-16).
# Then, with words that asked for a closer view, a strip of the place's picture still lay along the bottom of every
# close frame, whatever order the pictures went in: H3-Image anchors every picture it is given in the frame. Made from
# the characters and things alone, with the place and its light in words, the same close-ups came back clean. So:
# a wide shot is made from the place's picture; a closer one from who and what is in it, with the place in words.
# Each picture is told how much of it the frame keeps, in MiniMax's own words for its edit method (The Red Kite remake,
# N1 and N5, 2026-11-19): a person is fully preserved; a thing gives its look only (an attribute transfer: told to keep its
# size, an upright kite came back standing in the air); the place is fully preserved at its own wide view and partly
# preserved in a closer frame. Told to keep its layout exactly in a medium wide frame, the engine had two choices, the
# whole wide view or a new place, and took each in turn.
PLACE_WIDE = "fully preserved: keep its layout, materials and light exactly."
PLACE_NEAR = ("the camera is much closer than in Picture {n}: only the part of the place right around the subject is in view, "
              "and the rest of that picture is out of frame.")
PERSON_KEPT = "fully preserved: keep the face, proportions and costume exactly."
THING_TAKEN = "take its shape, colours and material from it; where it is and how it lies come from the words."
CLOSE_SIZES = ("MS", "MCU", "CU", "ECU")
PLACE_IN_WORDS = "Behind the subject, out of focus, is a small part of this place:"
# What fills the frame at each close size. With the whole place described, every "close-up" came back as the whole
# banyan tree with the subject standing in front of it, and a close-up of a foot as one leg cut off at the shin
# (2026-11-16). So a close frame is told what fills it, and is given the place's first sentence only.
MACRO = "This is a macro view: that one detail fills the whole frame from edge to edge, and nothing else is in view but a soft blur."
WORDS_PER_S = LN.WORDS_PER_S  # how fast words are said: the Story's own figure
AIRLOCK_S = 1.0  # in a carried clip, the first words start this long after the carried frames (they are cut off in the Cut)
DIGNITY = "shown with dignity"  # hard rule 10 as words the engine is given: said of everyone, in clips, stills and Library pictures
SPEAKS = re.compile(r"^(.+?) speaks(?:, (.+))?$")  # the rule reader's cut for a spoken line: "Kesari speaks, quietly" (read with _speaks: the name has to be a person's)
# A delivery that says the speaker is heard and not seen ("off-screen, warm and urgent"). The short forms only with their dots.
# "voice over" as two words is not one when it goes on to what the voice is raised over ("raising her voice over the
# rain", "voice over the storm, loud"): that is someone speaking up, on screen.
OFF_SCREEN = re.compile(r"\b(?:off[- ]?screen|voice-?over|voice over(?!\s+(?:the|a|an|his|her|their|its|my|your|our|this|that|these|those|all|every|each)\b))\b"
                        r"|(?<![A-Za-z.])(?:V\.O\.|O\.S\.)", re.I)
_SAYS = r"(?:speaks|says|asks|answers|replies|whispers|murmurs|calls|shouts|tells)"  # the verbs that put a line in a cut
# An action whose end is not its start. A still made from such words tends to show it already done ("she is already
# sitting", The Smallest Light S05, 2026-11-16). "sits beside the lamp" is a pose, so only "sits down" is on the list.
# Third person only for the bare verbs: "an open slope" and "close to the tree" are not actions.
CHANGES = re.compile(r"\b(sits? (?:down|up)|kneels? down|lies (?:down|back)|stands? up|gets? up|picks? up|puts? down|sets? down|enters|arrives|turns|"
                     r"steps? (?:into|out|onto|through)|comes? (?:into|out)|walks? (?:into|out)|opens|closes|lifts|reaches)\b", re.I)
_EYE_LEVEL = re.compile(r"^(?:at )?eye[- ]level\b[\s,;:.-]*", re.I)
_LED = re.compile(r"^(?:from|over|at|through|behind|above|below|under|beneath|across|along|between|inside|beside|in|on|past)\b", re.I)
_ANGLE_NOUN = re.compile(r"\b(?:angle|view|height|level|side|tilt|perspective|point of view|pov)\b", re.I)
_FROM_WHERE = re.compile(r"\b(?:above|below|behind|beneath|overhead|afar)$|\beye[- ]level\b", re.I)
# The words that make a note an angle. A note with none of them, and no word of _ANGLE_NOUN ("close on the hands",
# "two shot"), is said as it stands: "seen from a close on the hands angle" is not a sentence. "neutral", "straight on"
# and "head-on" are angles only as a whole part: "neutral expression" is a note.
_ANGLE_WORD = re.compile(r"\b(?:low|high|top[- ]down|overhead|bird['’]?s[- ]eye|worm['’]?s[- ]eye|three[- ]quarters?|frontal|front|rear|side|aerial|dutch|canted|tilt|oblique)\b"
                         r"|(?<![\w/])3/4(?![\w/])|^(?:neutral|straight[- ]on|head[- ]on)$", re.I)
_NO_ANGLE = re.compile(r"^(?:(?:at )?eye[- ]level|level)(?: angle| camera)?$", re.I)  # a level camera is how a frame is drawn anyway
_OFF_LEVEL = re.compile(r"\b(?:low|high|above|below|beneath|under|underneath|overhead|top[- ]down|bird['’]?s[- ]eye|worm['’]?s[- ]eye|aerial|tilt|tilted|dutch|canted|"
                        r"up|down|upwards?|downwards?|skyward)\b", re.I)


def _and(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


SEEN_FROM = {("MS", "sits"): "the lap", ("MS", "kneels"): "the waist", ("MCU", "sits"): "the chest", ("MCU", "kneels"): "the chest"}


def fills(size, people, things, subject="", poses=None, sides=None, opening=""):
    """What fills a close frame, and what is outside it, by name. A character's reference picture is a whole figure, and
    the engine gives the whole figure back unless it is told which part of them the frame holds. `poses` ({name: "sits" |
    "kneels" | ""}): when the cut's subject sits or kneels and the others stand, the cut line is the subject's alone, and
    the others are only partly in the frame (`sides`: {name: "left" | "right"}, the edge they are at)."""
    if size == "ECU" or not people:
        return MACRO if size in ("ECU", "CU") else "The subject fills most of the frame."
    poses, sides = poses or {}, sides or {}
    mine = poses.get(subject, "")
    if (size, mine) in SEEN_FROM and len(people) > 1 and subject in people and all(not poses.get(n) for n in people if n != subject):
        others = [n for n in people if n != subject]
        edge = lambda n: f"at its {sides[n]} edge" if sides.get(n) in ("left", "right") else "at its edge"
        part = "the feet are below the bottom edge of the frame" if mine == "sits" else "the legs are below the bottom edge of the frame"
        return (f"{_cap(subject)}, {'sitting' if mine == 'sits' else 'kneeling'}, is seen from {SEEN_FROM[(size, mine)]} up: {part}. "
                + " ".join(f"{_cap(n)} is only partly in the frame, {edge(n)}." for n in others))
    who, is_are = _and(people), "is" if len(people) == 1 else "are"
    mid_who = _and([SZ.mid(n) for n in people])  # a name mid-sentence: "the rest of the newborn", never "of The newborn"
    if size == "MS":
        return f"{_cap(who)} {is_are} seen from the waist up: the legs and feet are below the bottom edge of the frame."
    if size == "MCU":
        from . import precision_direction
        framing=precision_direction.portrait(dict(size=size),opening,len(people))
        if framing and framing["hands"]:
            return f"{_cap(who)} is seen from just above the head down to the working hands. Keep the gesture and anything held inside the bottom edge."
        return f"{_cap(who)} {is_are} seen from the chest up: everything below the chest is below the bottom edge of the frame."
    if things and subject not in people:  # a close-up of a thing someone holds
        return (f"Only {_and([SZ.mid(t) for t in things])} and the hand that holds it fill the frame; the face and the rest of {mid_who} are outside the frame.")
    return f"The face of {mid_who} fills the frame: only the head and shoulders are in view."


def _subject(cut, people):
    """Who a cut is of, for fills(): its `subject`, else the one of `people` its framing names right after the size
    ("CU Anjana", "CU the newborn, eye level"). "" when neither says: a bare "CU" over an action about a thing in
    someone's hands is that thing's close-up."""
    s = str(cut.get("subject") or "").strip()
    if s:
        return s
    m = re.match(r"\s*[A-Za-z]+\s+(.+)$", str(cut.get("framing") or ""))
    bare = lambda n: re.sub(r"^the\s+", "", " ".join(str(n).split()).lower())
    said = bare(re.split(r"\s*[,;:]\s*|\s+[-–—]\s+", m.group(1))[0]) if m else ""
    return next((n for n in people if said and bare(n) == said), "")


_WIDE_AT = re.compile(r"\s+(?:on|to|at) the (?:far )?(?:left|right)(?:[- ]hand)?(?: side)?\b|\s+along the (?:far|near|back|front) (?:edge|side|end)\b"
                      r"|\s+on the far [a-z]+\b|\s+in the (?:foreground|background|distance)\b", re.I)
# a part of the place is named by its head, the words before where it is ("the knee-high parapet" of "... with a broad flat
# top along the far edge"); a part of two things ("blue sari and white towel") only by two words of its name
_PART_HEAD = re.compile(r"\s+(?:on|in|at|to|with|along|behind|beside|by|under|over|above|below|near|across|beyond|between|of)\s", re.I)


def place_job(size, parts=(), n=1):
    """What the place's whole picture is for, for a first cut of this size ("" is taken as wide), after "Picture n is the
    place, ". At its own wide view it is fully preserved. In a medium wide frame or closer it is partially preserved: its
    materials, colours and light, and only the `parts` the shot's own words name (named_parts); never the whole list,
    which pulled a medium wide frame back to the wide view."""
    if size not in ("MWS",) + CLOSE_SIZES:
        return PLACE_WIDE
    # where a part is in the wide view ("on the right", "along the far edge") is not where a closer frame has it: only what it is
    kept = "keep its materials, colours and light" + (", and " + _and([_the(_WIDE_AT.sub("", x)) for x in parts]) if parts else "")
    closer = PLACE_NEAR.format(n=n) if size in CLOSE_SIZES else f"the camera is closer than in Picture {n}."
    return f"partially preserved: {kept}; {closer}"


def _the(name, names=()):
    """A thing's or a part's name as it reads after "is" or "and": "the red paper kite", "the stair opening on the right";
    one that starts with an article, or with someone's name, as it is (its first letter small after an article)."""
    s = " ".join(str(name or "").split())
    first = re.sub(r"['’]s$", "", s.split()[0]) if s else ""
    if not s:
        return s
    if first.lower() in ("the", "a", "an"):  # an article first: it is no one's name, even when someone is called "The Swarm"
        return s[0].lower() + s[1:]
    if first in {w for n in names for w in str(n).split()}:
        return s
    return "the " + _lower_first(s)


def named_parts(p, place, words):
    """The parts of the place the words name, as the owner chose them (the place's `chosen` entries, each cut at its commas
    and semicolons, in their order; the camera's 'seen from' entry is not a part). A part counts only when the words name
    it: by two or more words of its name ("stair opening", "water pots"), or by its head word alone ("parapet") when no
    other part shares that word and the part is one thing. One shared word ("water" of the clay water pots and the black
    water tanks) or a word of a part of two things ("towel" of the sari and towel on the washing line) names nothing:
    nothing is added by guess. -> [part words]"""
    if not place:
        return []
    base = p["library"].get(place.get("base") or "") or {}
    said = " " + " ".join(BL._words_of(str(words or ""))) + " "
    parts = []
    for c in place.get("chosen") or base.get("chosen") or []:
        if str(c).strip().lower().startswith("seen from"):
            continue
        parts += [x for x in re.split(r"\s*[,;]\s*", " ".join(str(c).split()).rstrip(".")) if x and x not in parts]
    keys = {x: BL._keys(x) for x in parts}
    out = []
    for part in parts:
        head = BL._words_of(_PART_HEAD.split(" " + part + " ", 1)[0])
        one = head[-1] if head and "and" not in head and head[-1] in keys[part] else ""
        if one and any(one in keys[o] for o in parts if o != part):
            one = ""
        if any(" " in k and " " + k + " " in said for k in keys[part]) or (one and " " + one + " " in said):
            out.append(part)
    return out


def scale_of(p, it):
    """How big this character is beside the others, as the film's words have it (a version in a folder takes its base's)."""
    return " ".join(str(it.get("scale") or (p["library"].get(it.get("base") or "") or {}).get("scale") or "").split()).rstrip(".")


def frames_for(seconds):
    """H3 lengths sit on 17k + 5 frames at 24 fps; a clip is at least 124 frames (5.2 s) and at most 362 (15.1 s)."""
    n = int(math.ceil(float(seconds) * FPS - 0.25))
    a, b = GRID
    return min(MAX_FRAMES, max(MIN_FRAMES, a * max(0, math.ceil((n - b) / a)) + b))


def _stamp(t):
    return f"{int(t // 60):02d}:{t % 60:06.3f}"


def _sentence(s):
    s = " ".join(str(s or "").split()).rstrip(". ")
    return (s[0].upper() + s[1:] + ".") if s else ""


def look_words(p, c):
    """How it looks (a cut's `look`, Edit the shot; plan section 25, step 5a): its words as a sentence, then the lens (in a
    drawn medium, the depth) the cut's size usually takes, when the words do not say it already (craft.lens_sentence,
    the sentence the Prompter's direction pass adds). "" when the box is empty: the built text is then exactly what it was
    before the box existed (the Phase 1 pin)."""
    look = " ".join(str((c or {}).get("look") or "").split())
    if not look:
        return ""
    lens = CR.lens_sentence(LN.size_of(c), not CR.drawn_text((p.get("text") or {}).get("style")), look)
    return " ".join(x for x in [_sentence(look), lens] if x)


def _lower_first(s, names=()):
    """"Rain falls" -> "rain falls" after a colon; a name ("Kesari pushes") keeps its capital, and so does a word
    written all in capitals ("POV", "OTS")."""
    s = str(s or "").strip()
    first = re.sub(r"['’]s$", "", s.split()[0].strip(",.'")) if s else ""  # "Mili's hand" begins with a name too
    return s if not s or first in names or first == "I" or (len(first) > 1 and first.isupper()) else s[0].lower() + s[1:]


def moment_sentences(cut, end, names=(), lead=0.0):
    """The moments of one camera cut (project.edit_shot): "At about 3 seconds, she closes her eyes." each, in order, with
    the cut's own beat wording (pace.timed) inside a moment that holds more than one beat. A moment is never a cut: H3
    keeps the one continuous shot and does each thing at its time. `end` is where the cut ends, in shot seconds."""
    ms = cut.get("moments") or []
    out = []
    for k, m in enumerate(ms):
        t = float(m.get("at") or 0)
        nxt = float(ms[k + 1]["at"]) if k + 1 < len(ms) else float(end)
        a = " ".join(str(m.get("action") or "").split()).rstrip(".")
        if not a:
            continue
        if not PC.TIMES_IN.search(a):
            a = PC.timed(a, t + lead, nxt + lead, names)
        at = PC._at(moment_time(t, lead))
        out.append(f"{at[0].upper() + at[1:]}, {_lower_first(a, names)}.")
    return out


def moment_time(t, lead=0.0):
    """A moment's time in the clip, on a half second (a carried clip's first frames play first: 22/24 s is not said)."""
    return round((float(t) + float(lead)) * 2) / 2


def cut_words(cut):
    """A cut's own words with the words of its moments: what it says happens, for who it names and what it shows."""
    return " ".join([str(cut.get("action") or "")] + [str(m.get("action") or "") for m in cut.get("moments") or []])


def cut_marks(cuts, lead=0.0):
    """Where H3 is told to cut the camera: one mark for each camera cut after the first, in clip seconds."""
    return [{"cut": i + 1, "at": round(float(c.get("start") or 0) + lead, 2)} for i, c in enumerate(cuts) if i]


def angle_of(cut):
    """The camera angle a plan gives a cut, when it is not eye level: the cut's own `angle`, or what follows the size in
    its `framing` ("MS, low angle" -> "low angle"; "CU, eye level, from inside the mouth" -> "from inside the mouth").
    "" for eye level, which is how a frame is drawn when nothing is said."""
    return PR.cut_angle(cut)  # one rule, kept where a shot is edited by hand (project.edit_shot keeps a cut's angle by it)


def _seen(a, names=()):
    """One part of a cut's angle -> (its words, is it an angle). A note that is not an angle is given back as it stands."""
    a = str(a or "").strip()
    whose = bool(re.match(r"^[A-Z][\w-]*['’]s\b", a)) and not re.match(r"^(?:bird|worm)", a, re.I)  # "Kesari's POV": a name's own view keeps its capital
    a = a if whose else _lower_first(a, names)
    a = re.sub(r"^OTS\b", "over the shoulder", a)
    if a.lower().startswith("seen "):
        return a, True
    if a.lower().startswith("looking "):
        return f"with the camera {a}", True
    if _LED.match(a):
        return f"seen {a}", True
    if a.lower() in ("profile", "side profile"):
        return "seen in profile", True
    if _FROM_WHERE.search(a):  # "slightly above", "overhead", "just below eye level"
        return f"seen from {a}", True
    if not _ANGLE_WORD.search(a) and not _ANGLE_NOUN.search(a):
        return a, False  # "close on the hands", "two shot": a note, not an angle
    if not re.match(r"^(a|an|the)\b", a, re.I) and not whose:  # "Kesari's POV" takes no article
        a = ("an " if a[0].lower() in "aeiou" else "a ") + a
    return (f"seen from {a}" if _ANGLE_NOUN.search(a) else f"seen from {a} angle"), True


def seen_from(cut, names=()):
    """The angle as it is said after the framing: "seen from a low angle", "seen over the shoulder". "" at eye level.
    A plan can give more than an angle there ("high angle, from behind"; "eye level, close on the hands"): each part is
    worded on its own and stays where the plan has it, so a clause keeps its noun ("from behind Mili, who stands small,
    low angle"). Only the first angle says "seen" ("seen from a high angle, from behind"); a note is said as it stands."""
    parts = [x.strip() for x in re.split(r"\s*[,;]\s*", angle_of(cut)) if x.strip() and not _NO_ANGLE.match(x.strip())]
    out, first = [], True
    for words, is_angle in (_seen(x, names) for x in parts):
        out.append(words if first or not is_angle else re.sub(r"^seen ", "", words))
        first = first and not is_angle
    return ", ".join(out)


def off_level(cut):
    """Does the cut's angle take the camera off level (low, high, overhead, tilted)? A note such as "close on the hands",
    "inside the cave" or "over the shoulder" does not."""
    return bool(_OFF_LEVEL.search(angle_of(cut)))


def _framed(cut, names=()):
    """ "a close-up of Kesari", and the angle when the plan gives one: "a close-up of Kesari, seen from a low angle"."""
    size = SIZE_PHRASE.get(LN.size_of(cut), "a shot") + (f" of {cut['subject']}" if cut.get("subject") else "")
    seen = seen_from(cut, names)
    return size, (f"{size}, {seen}" if seen else size)


def dignity_line(names, kept=""):
    """Hard rule 10 as one sentence that says what is there: "Kesari and Anjana are shown with dignity." `kept` is what
    else holds for them (in a clip: ", with the look of the first frame kept exactly"). "" when nobody is named."""
    names = [n for n in names if n]
    names = names[:1] + [SZ.mid(n) for n in names[1:]]  # "Mili and the Swarm", never "and The Swarm" mid-sentence
    return f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} {DIGNITY}{kept}." if names else ""


# ---------------------------------------------------------------- who is a sacred figure, and the sentence said of them
# One rule and one sentence, for clips, stills and Library pictures (ads/recipes.py reads both from here).
#   Who: sacred(p, item). Marked on the item (`sacred`: true or false; a version in a folder takes its base's), else by
#   name: a word of its name or id is in the film's own list (`settings.sacred`) or in the old app's list of names.
#   The sentence: respect_line(p, items). "Anjana is shown with dignity: a level camera, the face lit and readable, calm
#   posing." It says what is there; it lists nothing to avoid. A still and a Library picture carry it for the sacred
#   figures in them, because that is where the frame, the light and the pose are first fixed; anyone else's picture is
#   worded exactly as it was. A still says "a level camera" unless its cut's own angle takes the camera off level
#   (off_level: a note such as "close on the hands" does not), "the face lit and readable" unless the frame's own words
#   say the face is outside it (a hand, a held thing, one detail), and never the pose: the action is the shot's.
#   Who is sacred when the name does not say ("Child", "the newborn") is asked, never guessed: lint.unmarked.
#   A clip's closing line (clip_prompt) is older than this rule and is left as it was on every real clip: it names
#   everyone in the shot, sacred or not, because the same sentence holds the look of the first frame.
RULE_NAMES = ("hanuman", "anjana", "vayu", "kesari")  # named in the project's own rule; the full list is the old app's
_SACRED_NAMES = None


def sacred_names():
    """The names that mark a sacred figure: the list the old app keeps (web/cs/prompting_data.json, "sacred_names"),
    read once. Without that file, the four the project's rule names."""
    global _SACRED_NAMES
    if _SACRED_NAMES is None:
        names = set(RULE_NAMES)
        try:
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "cs", "prompting_data.json"), encoding="utf-8") as f:
                names.update(str(n).strip().lower() for n in json.load(f).get("sacred_names") or [] if str(n).strip())
        except (OSError, ValueError, AttributeError):
            pass
        _SACRED_NAMES = frozenset(names)
    return _SACRED_NAMES


def sacred(p, it):
    """Is this person a sacred or revered figure? Marked on the item (`sacred`: true or false; a version in a folder takes
    its base's), else named: a word of its name or id is in the film's own list (`settings.sacred`: names or item ids) or
    in sacred_names()."""
    if not it or it.get("kind") != "person":
        return False
    base = p["library"].get(it.get("base") or "") or {}
    for src in (it, base):
        if src.get("sacred") is not None:
            return bool(src["sacred"])
    own = (p.get("settings") or {}).get("sacred")
    own = {str(x).strip().lower() for x in own if str(x).strip()} if isinstance(own, (list, tuple)) else set()
    ids = {str(it.get("id") or "").lower(), str(base.get("id") or "").lower()}
    words = set(re.findall(r"[a-z]+", " ".join(str(x.get(k) or "") for x in (it, base) for k in ("id", "name")).lower()))
    return bool(words & (own | sacred_names())) or bool(ids & own)


def respect_line(p, items, level=True, posed=False, face=True):
    """The sentence a new picture carries for the sacred figures among these Library items; "" when there are none.
    `level` False leaves the camera out (the cut's own angle takes it off level); `posed` adds the calm pose (a picture
    of the character alone: in one that shows them doing something, the action is theirs); `face` False leaves the face
    out (a close frame whose own words say the face is outside it: a hand, a held thing, one detail)."""
    who = list(dict.fromkeys(it["name"] for it in items if sacred(p, it)))
    if not who:
        return ""
    how = ", ".join(x for x in ["a level camera" if level else "", (("the face" if len(who) == 1 else "each face") + " lit and readable") if face else "", "calm posing" if posed else ""] if x)
    return dignity_line(who, f": {how}" if how else "")


def _face_in(close):
    """Does a close frame, by its own sentence (fills), hold a face? Not when it is one detail, or a held thing and a hand."""
    return not (close == MACRO or close.startswith("Only "))


def frame_people(p, shot_id):
    """-> (first, later): the people of a shot who are in view when it starts, and those who come in later, as Library
    items in the shot's own order. The plan's `first` list decides, by character (another version of someone who is
    there is there too), as it does for the still. A shot whose plan has no such list has everyone in view from the start."""
    sh = p["shots"][shot_id]
    people = [p["library"][u["item"]] for u in sh.get("uses") or [] if u.get("role") == "person" and u.get("item") in p["library"]]
    if not isinstance(sh.get("first"), list):
        return people, []
    there = {PR.base_of(p, i) for i in sh["first"] if i in p["library"]}
    return [it for it in people if PR.base_of(p, it["id"]) in there], [it for it in people if PR.base_of(p, it["id"]) not in there]


def frame_things(p, shot_id):
    """-> (first, later): the things of a shot in view when it starts, and those that come in later, read as frame_people
    reads people (the plan's `first` list, by thing; a shot with no such list has every thing in view from the start)."""
    sh = p["shots"][shot_id]
    things = [p["library"][u["item"]] for u in sh.get("uses") or [] if u.get("role") == "object" and u.get("item") in p["library"]]
    if not isinstance(sh.get("first"), list):
        return things, []
    there = {PR.base_of(p, i) for i in sh["first"] if i in p["library"]}
    return [it for it in things if PR.base_of(p, it["id"]) in there], [it for it in things if PR.base_of(p, it["id"]) not in there]


def thing_job(p, shot_id, item_id):
    """What a thing is like as this shot opens (the shot's uses[].job: "its left wing is torn by a ragged rip ..."), or "".
    A shot that shows the thing and gives no state of its own takes the state an earlier shot of its scene gave, until a
    shot gives a new one or says the earlier one ends (continuity.in_force)."""
    u = next((u for u in p["shots"][shot_id].get("uses") or [] if u.get("item") == item_id), None)
    own = " ".join(str((u or {}).get("job") or "").split()).rstrip(".")
    if u and item_id in p["shots"][shot_id].get("continuity_pins",{}):
        from .sequence import state
        return state(p,shot_id,item_id)[0].rstrip(".")
    return own or (CT.carried_job(p, shot_id, item_id) if u else "")


# a thing's state that its design picture does not show: the still's card says so (a torn kite came back as a leaf-shaped hole, The Red Kite, 2026-11-19)
STATE_CHANGE = re.compile(r"\b(torn|tear|rip(?:ped)?|mended|patched|broken|cracked|snapped|bent|burnt|burned|charred|lit|unlit|wet|soaked|muddy|dirty|"
                          r"open(?:ed)?|closed|shut|empty|full|spilt|spilled|melted|frozen|crumpled|folded|unfolded)\b", re.I)


def frame_line(p, shot_id, carry=False):
    """The sentence of a clip's first cut that says who and what is in the first frame, with their locked looks, exactly
    as clip_prompt writes it ("" when nobody and nothing is). The people come first, then the things, each thing with its
    state as the shot opens when the shot gives one (uses[].job). The Prompter looks for this line in a prompt, keeps it
    from the AI and puts it back word for word, so it is built in this one place."""
    first, _ = frame_people(p, shot_id)
    things, _ = frame_things(p, shot_id)
    fallback = "as in the opening frames" if carry else "as in the first frame"
    said = [f"{it['name']}, {(PR.full_text(p, it) or fallback).rstrip('.')}" for it in first]
    for it in things:
        # A thing's Library words describe it alone and at rest ("lying flat"), and they contradicted the shot's own action
        # in the clip (a kite "lying flat" that "floats high in the sky"). A thing is said here only when the shot gives its
        # state as it opens, by its name and that state; the cuts' own words say the rest.
        job = thing_job(p, shot_id, it["id"])
        if job:
            said.append(f"{it['name']}, as the shot opens: {job}")
    return ("In the frame: " + "; ".join(said) + ".") if said else ""


def _names(cut, name):
    """Does this cut name them, in its action or as its subject?"""
    name = str(name or "").strip()
    return bool(name) and bool(re.search(r"\b" + re.escape(name) + r"\b", f"{cut_words(cut)} | {cut.get('subject') or ''}", re.I))


def person_names(p, sh=None):
    """The names a cut's words can mean a person by: the Library's people, and the speakers of the shot's own lines."""
    out = [it["name"] for it in p["library"].values() if it.get("kind") == "person"] + [l.get("speaker") for l in (sh or {}).get("lines") or []]
    return list(dict.fromkeys(" ".join(str(n).split()) for n in out if str(n or "").strip()))


def _speaks(action, names):
    """The rule reader's "<name> speaks" cut -> the match, only when <name> is one of `names`. "The three of them sit
    together, and no one speaks" and "Anjana stops him with a raised hand and speaks" are ordinary actions: they keep
    their words, and the line is placed by where it is said (_said_at)."""
    m = SPEAKS.match(" ".join(str(action or "").split()).rstrip("."))
    return m if m and m.group(1).strip().lower() in {str(n).strip().lower() for n in names} else None


def _seen_while_speaking(m, line):
    """What a "<name> speaks, <tail>" cut shows besides the speaking. The rule reader's tail is the line's own delivery
    ("Kesari speaks, quietly"), which is said with the line, so it gives "". A tail that is not the delivery ("Anjana
    speaks, her arms open", the line said "calm, firm") is what is seen, and is kept. A line with no delivery gives ""
    as it always did: there is then nothing to tell the two apart by."""
    flat = lambda s: " ".join(str(s or "").split()).strip(" .").lower()
    tail, how = " ".join(str(m.group(2) or "").split()).strip(" ."), flat((line or {}).get("delivery"))
    return tail if tail and how and flat(tail) != how else ""


def _plain(s):
    return " ".join(re.findall(r"[a-z0-9]+", str(s or "").lower().replace("'", "").replace("’", "")))


def _quotes(action, text):
    """Does the action quote these words? ("Anjana murmurs 'There it is.'", with any of the usual quote marks.)"""
    want = _plain(text)
    spans = re.findall(r"\"([^\"]+)\"|“([^”]+)”|‘(.+?)’(?![A-Za-z])|(?<![A-Za-z])'(.+?)'(?![A-Za-z])", str(action or ""))
    return bool(want) and any(f" {want} " in f" {_plain(s)} " for g in spans for s in g if s)


def _said_by(cut, who, others):
    """Do the cut's words have this speaker say something: the name, then a verb of speech, with no other person named
    between them ("Kesari looks across at her, and asks")? A possessive ("the child's head") is not a naming. When the
    action does not name the speaker and the cut is of them (its subject), a verb of speech with nobody named before
    it counts ("She leans down to the water and whispers")."""
    action = " ".join(str(cut.get("action") or "").split())
    who = str(who or "").strip()
    if not who or not action:
        return False
    named = lambda n: list(re.finditer(r"\b" + re.escape(n) + r"\b(?!['’]s\b)", action, re.I))
    other = sorted(m.start() for n in others if n.strip().lower() != who.lower() for m in named(n.strip()))
    verbs = [m.start() for m in re.finditer(r"\b" + _SAYS + r"\b", action)]
    mine = [m.end() for m in named(who)]
    if mine:
        return any(a <= v and not any(a <= o < v for o in other) for a in mine for v in verbs)
    if str(cut.get("subject") or "").strip().lower() == who.lower():
        return any(not any(o < v for o in other) for v in verbs)
    return False


def _said_at(cuts, span, line, who, others, taken=()):
    """The cut, of those in `span`, in which an on-screen line is said -> its index, or None when no cut places it.
    In this order: the first whose action quotes the line's words; the first whose words have the speaker say something;
    the first that names the speaker at all. `taken`: the cuts that already hold an earlier line of this speaker. For
    the first two tests a cut that is not among them comes first ("Mili whispers to Tara", then "Mili asks again"): a
    cut that has the speaker say one thing takes one line, when another has them speak again."""
    for n, test in enumerate((lambda c: _quotes(c.get("action"), line.get("text")), lambda c: _said_by(c, who, others), lambda c: _names(c, who))):
        hits = [j for j in span if test(cuts[j])]
        free = [j for j in hits if j not in taken] if n < 2 else hits
        if hits:
            return (free or hits)[0]
    return None


def enter_cuts(p, shot_id):
    """{item id: cut index} for the people who are not in the first frame: the first cut that names them, or None when
    no cut does. Things are left to the cuts' own words (a name with an adjective before it, "the unlit paper lantern",
    is not found by the rule for names)."""
    cuts = p["shots"][shot_id].get("cuts") or []
    return {it["id"]: next((i for i, c in enumerate(cuts) if _names(c, it["name"])), None) for it in frame_people(p, shot_id)[1]}


def enter_lines(p, shot_id, labels=None):
    """{cut index: [sentence, ...]}: for each person who comes in after the first frame, the one fixed sentence that
    gives their locked look, in the cut that first names them (the last cut when none does): "Amma comes into view:
    a woman in a green sari." Someone with no description has no sentence. Built here, like frame_line, so the Prompter
    can keep these sentences from the AI and put them back.
    `labels` ({item id: "<Subject 3>"}, a clip from reference pictures): the look is in the subject's definition, so the
    sentence names the label instead: "Amma (<Subject 3>) comes into view." """
    last = max(0, len(p["shots"][shot_id].get("cuts") or []) - 1)
    out = {}
    for iid, at in enter_cuts(p, shot_id).items():
        lab = _label_of(p, labels, iid) if labels is not None else ""
        if lab:
            out.setdefault(last if at is None else at, []).append(f"{p['library'][iid]['name']} ({lab}) comes into view.")
            continue
        look = (PR.full_text(p, iid) or "").strip().rstrip(".")
        if look:
            out.setdefault(last if at is None else at, []).append(f"{p['library'][iid]['name']} comes into view: {look}.")
    return out


def _camera(c):
    c = " ".join(str(c or "").split()).rstrip(".")
    if not c or c.lower().startswith("static") or c.lower().startswith("locked"):
        return "The camera holds a static shot."
    if re.match(r"^(slow|gentle|quick|fast|small)\b", c, re.I):
        return f"The camera makes a {c}."
    return f"The camera is {c}." if re.match(r"^\w+ing\b", c) else f"The camera: {c}."


def _spoken(text):
    """Inside <d>: the words as written, ending in . ? or !; ellipses hurt intelligibility, so they become a comma or a stop."""
    t = " ".join(str(text).split())
    t = re.sub(r"\s*(\.\.\.|…)\s*$", ".", t)
    t = re.sub(r"\s*(\.\.\.|…)\s*", ", ", t)
    return t if t[-1:] in ".?!" else t + "."


def narration_in_clips(p):
    """Is the narration said inside each clip (as it always was), or laid over the film as one sound lane? A film setting,
    `settings.narration`: "clip" (the default) or "lane". With "lane" no clip is given the narration or a narrator."""
    return (p.get("settings") or {}).get("narration") != "lane"


def speakers(p):
    """Every voice in the film gets one id, in order of first speaking, kept across all shots: {"Kesari": "S1", ...}."""
    out = {}
    in_clips = narration_in_clips(p)
    for sid in PR.film_order(p):
        sh = p["shots"][sid]
        for l in sh.get("lines") or []:
            out.setdefault(l.get("speaker") or "Voice", f"S{len(out) + 1}")
        if sh.get("narration") and in_clips:
            out.setdefault(NARRATOR, f"S{len(out) + 1}")
    return out


def _person(p, name):
    return next((it for it in p["library"].values() if it["kind"] == "person" and it["name"].strip().lower() == str(name).strip().lower()), None)


def _voice(p, name):
    """The words that describe a speaker's voice, the same in every clip: the voice card's (a Library item of kind
    "voice" named after the speaker), else the person's own voice words."""
    card = next((it for it in p["library"].values() if it["kind"] == "voice" and it["name"].strip().lower() == str(name).strip().lower()), None)
    v = " ".join(str((card or {}).get("description") or "").split()).rstrip(".")
    if not v:
        v = " ".join(str((_person(p, name) or {}).get("voice") or "").split()).rstrip(".")
    return f" with {v}" if v else ""


def _voice_as_voice(p, name):
    """The voice words of a clip from reference pictures in plain paragraphs: said as a voice ("in the voice of a man of
    seventy, low and warm"), never as one more person beside the speaker ("Dadu with A man of seventy"): such a clip has
    no first frame to hold the cast, and an old man named twice can come back as two."""
    v = _voice(p, name)[len(" with "):]
    if not v:
        return ""
    v = v[0].lower() + v[1:] if not re.match(r"^[A-Z]{2}", v) else v
    return f", in the voice of {v}," if re.match(r"^(a|an|the)\s", v, re.I) else f", in a voice {v},"


# ---------------------------------------------------------------- a clip from reference pictures (MiniMax H3's Ref2VA)
# No still and no first frame: the place's picture, each person's and each thing's go in as reference pictures, and the
# prompt says which picture is which, in Ref2VA's six fields (prompter.FIELDS["ref2va"]). The app writes the subject
# definitions, the summary and the retention lines; what each cut shows is worded as for any clip (cut times, speaker
# ids, spoken lines and the dignity line are the same code). What it gives up: the still fixes the framing and where
# everyone stands; a reference clip leaves that to the engine and the words. Asked for on 2026-11-20, after a tutorial
# made a clip this way; it goes around the still's composition faults (docs/RED_KITE_MISTAKES.md).
REF_MAX_PICTURES = LK.REF_MAX
REF_PLACE = ("It is the background of every frame of this clip, seen from where this shot's camera stands, with its layout, materials and light "
             "as the picture shows them.")
REF_PLACE_FRAMED = "<Picture {n}> shows the place as this shot frames it."
REF_PLACE_NEAR = ("The camera is much closer than in <Picture {n}>: only the part of the place right around the subject is in view, "
                  "with its materials and light.")
REF_THING = "its shape, colours and material come from the picture"
REF_RATE_MAX = 120


def ref_rate(p):
    """The film's frame-rate words for reference clips (settings.ref_rate: "animated on twos, about 12 drawings a second",
    or the owner's own words), or "" (the default: none). H3 makes every clip at 24 frames a second; a drawn look's held
    drawings are asked for in words, and the file stays at 24 (the Cut and every join count at 24)."""
    return " ".join(str((p.get("settings") or {}).get("ref_rate") or "").split())[:REF_RATE_MAX].rstrip(".")


def _label_of(p, labels, iid):
    """An item's subject label in a reference clip: its own, else its character's (another version of the same person)."""
    if not labels:
        return ""
    if iid in labels:
        return labels[iid]
    b = PR.base_of(p, iid)
    return next((lab for k, lab in labels.items() if PR.base_of(p, k) == b), "")


def ref_plan(p, shot_id, max_refs=REF_MAX_PICTURES, opening=None):
    """The pictures a clip from reference pictures is given, in order: the place (cut to the blocking's frame when the
    shot has one), then each person, then each thing (LK.ref_items), at most `max_refs`.
    -> {inputs: [{k, item, role, name, n, file, sha256, width, height, crop?, moved?}], missing: [names], warnings}.
    An item with no approved picture is listed with file None and named in `missing` (LK.clip_state blocks on it).
    `opening` (default: the shot is set to open on its still, LK.opens_on_still): the shot's approved still comes first,
    as Picture 1 with role "still" and no item (file None when there is none: LK.clip_state blocks on that), and the
    Library's pictures follow from Picture 2, one fewer of them.
    A shot set to open on the last frame of the shot before (LK.opens_on_prev) gets that frame as Picture 1 in the same
    way, with role "still", named "<shot before>'s last frame" and `from_prev` {shot, take, frame} (LK.prev_frame); its
    file is where the run card writes it (shotruns.prev_frame_file), and its sha256 is the card's to fill in."""
    on_prev = opening is None and LK.opens_on_prev(p, shot_id)
    if opening is None:
        opening = LK.opens_on_still(p, shot_id) or on_prev
    ids = LK.ref_items(p, shot_id)
    warnings = []
    if opening:
        max_refs -= 1
    if len(ids) > max_refs:
        left = [LK._name(p, i) for i in ids[max_refs:]]
        warnings.append(f"This shot uses {len(ids)} pictures and a reference clip is given {max_refs}{' beside the still' if opening else ''}: "
                        f"{', '.join(left)} {'is' if len(left) == 1 else 'are'} left to the words.")
        ids = ids[:max_refs]
    inputs, missing = [], []
    if on_prev:
        pf = LK.prev_frame(p, shot_id)
        inputs.append({"k": 1, "role": "still", "name": f"{pf['shot']}'s last frame", "n": None, "file": pf.get("file"), "sha256": None,
                       "width": pf.get("width"), "height": pf.get("height"), "from_prev": {k: pf.get(k) for k in ("shot", "take", "frame")}})
    elif opening:
        st = p["shots"][shot_id]["still"]
        v = next((x for x in st["versions"] if x["n"] == st.get("approved") and x.get("file")), None)
        inputs.append({"k": 1, "role": "still", "name": f"{shot_id}'s still", "n": v["n"] if v else None, "file": v["file"] if v else None,
                       "sha256": v["sha256"] if v else None, "width": (v or {}).get("width"), "height": (v or {}).get("height")})
    for k, iid in enumerate(ids, 2 if opening else 1):
        it = p["library"][iid]
        v = next((x for x in it["versions"] if x["n"] == it.get("approved") and x.get("file")), None)
        if not v:
            missing.append(LK._name(p, iid))
        role = it["kind"] if it["kind"] in ("place", "person") else "object"
        i = {"k": k, "item": iid, "role": role, "name": it["name"], "n": v["n"] if v else None, "file": v["file"] if v else None,
             "sha256": v["sha256"] if v else None, "width": (v or {}).get("width"), "height": (v or {}).get("height")}
        if it.get("turnaround") in ("person", "thing"):  # a three-view sheet (recipes "turnaround"): the prompt names its panels
            i["sheet"] = sheet_panels(it, v)
        if role == "place":
            fr = LK.ref_frame(p, shot_id)
            if fr and v:
                rr = BL.frame_ratio(p, shot_id)
                if fr[2] > 1 / rr + 0.005 or abs(fr[3] - min(1.0, fr[2] * rr)) > 0.01:
                    warnings.append("The place's picture has changed shape since this shot's blocking was made, so the whole picture goes in. "
                                    "Propose the blocking again to give the clip this shot's frame on it.")
                else:
                    i["crop"] = fr
            if moved_place_note(p, shot_id):
                i["moved"] = True
        inputs.append(i)
    return {"inputs": inputs, "missing": missing, "warnings": warnings}


def _appears(p, sh, it):
    """The [Shot N] marks a subject appears in: the place in every cut; a person or thing in each cut whose words or
    subject name it (and the first cut when it is in the first frame); every cut when none does."""
    return ", ".join(f"[Shot {i + 1}]" for i in _appear_at(p, sh, it))


def _appear_at(p, sh, it):
    """_appears as cut indexes (0 is [Shot 1])."""
    cuts = sh.get("cuts") or [{}]
    if it["kind"] == "place":
        at = list(range(len(cuts)))
    else:
        words = [w for w in re.findall(r"[A-Za-z]+", it["name"]) if len(w) > 2 and w.lower() not in ("the", "and", "with")]
        text = lambda c: f"{c.get('action') or ''} {c.get('subject') or ''}"
        named = lambda c: _names(c, it["name"]) or (it["kind"] != "person" and bool(words) and all(re.search(r"\b" + re.escape(w) + r"\b", text(c), re.I) for w in words))
        at = [i for i, c in enumerate(cuts) if named(c)]
        first = sh.get("first")
        in_first = not isinstance(first, list) or PR.base_of(p, it["id"]) in {PR.base_of(p, x) for x in first if x in p["library"]}
        if in_first and 0 not in at:
            at = [0] + at
        at = at or list(range(len(cuts)))
    return at


def _ref_names(p, sh, r):
    """The names a cut's words can mean a reference picture's subject by, longest first: its own name, the names of the
    shot's items of the same character or thing, and for a thing its name without its first words ("glue pot")."""
    b = PR.base_of(p, r["item"])
    names = [p["library"][r["item"]]["name"]] + [p["library"][u["item"]]["name"] for u in sh.get("uses") or []
                                                 if u.get("item") in p["library"] and PR.base_of(p, u["item"]) == b]
    if r["role"] == "object":
        for n in list(names):
            w = n.split()
            names += [" ".join(w[k:]) for k in range(1, len(w) - 1)]
    names = [" ".join(n.split()) for n in names if n and n.strip()]
    return sorted(dict.fromkeys(names), key=len, reverse=True)


def _tag_labels(text, p, sh, refs, labels, said=""):
    """A cut's sentence with each subject's label put after the first mention of its name ("the small tin glue pot
    (<Subject 3>)"), so every picture is bound to its noun where the words first name it. A label already in the
    sentence or in `said` (what the cut said before it: the frame line) is not said again."""
    for r in refs or []:
        lab = labels.get(r["item"])
        if r["role"] == "place" or not lab or lab in text or lab in said:
            continue
        for nm in _ref_names(p, sh, r):  # a plain mention before a possessive one ("Meera's right")
            m = re.search(r"\b" + re.escape(nm) + r"\b(?!['’]s\b)", text, re.I) or re.search(r"\b" + re.escape(nm) + r"\b", text, re.I)
            if m:
                text = text[:m.end()] + f" ({lab})" + text[m.end():]
                break
    return text


def _place_first(place):
    """A place's first sentence (what it is and what it is made of), for a close opening: its layout is out of view."""
    return re.split(r"(?<=[.!?])\s+", " ".join(str(place or "").split()), maxsplit=1)[0]


def _ref_fields(p, shot_id, refs, labels, dur, names):
    """The three fields the app writes for a clip from reference pictures: subject_definitions, summary, retention_analysis."""
    sh = p["shots"][shot_id]
    cuts = sh.get("cuts") or [{}]
    c0 = cuts[0]
    close = LN.size_of(c0) in CLOSE_SIZES
    who = person_names(p, sh)
    defs, keep, given = [], [], []
    for r in refs:
        it = p["library"][r["item"]]
        lab, pic = labels[r["item"]], f"<Picture {r['k']}>"
        if r["role"] == "place":
            frame = REF_PLACE_FRAMED.format(n=r["k"]) if r.get("crop") else (REF_PLACE_NEAR.format(n=r["k"]) if close else "")
            defs.append(" ".join(x for x in [f"{lab} is the place in {pic} ({it['name']}). {REF_PLACE}", frame] if x))
            how = ("partially_preserved - its materials, colours and light" if close and not r.get("crop")
                   else "fully_preserved - its layout, materials and light, as the background")
        elif r["role"] == "person":
            # A version's own pose ("In this version: sitting on a low wall") described a still. Here the definition holds
            # for the whole clip, so the look is the character's own words and the pose is said as the picture's.
            base = p["library"].get(it.get("base") or "") if not PR._own_text(it) else None
            look = (PR._own_text(base) if base else PR.full_text(p, it) or "").strip().rstrip(".")
            pose = " ".join(str(it.get("differs") or "").split()).rstrip(".") if base else ""
            who_is = SZ.mid(base["name"] if base else it["name"])
            if r.get("sheet"):  # a three-view sheet: the one person or creature, several times over, and named as such
                defs.append(f"{lab} is {who_is} in {pic}, the {_sheet_title(r)} of {who_is}: {_sheet_gives(r)}" + (f"; {_lower_first(look, names)}." if look else "."))
            else:
                defs.append(f"{lab} is {SZ.mid(it['name'])} in {pic}" + (f", {_lower_first(look, names)}." if look else ".")
                            + (f" {pic} shows {who_is} {_lower_first(pose, names)}; what {who_is} does in this clip comes from the words." if pose else ""))
            how = "fully_preserved - the face, proportions and costume"
        else:
            job = thing_job(p, shot_id, r["item"]) or thing_job(p, shot_id, next((u["item"] for u in sh.get("uses") or []
                                                                                 if PR.base_of(p, u.get("item") or "") == PR.base_of(p, r["item"])), ""))
            base = p["library"].get(it.get("base") or "") if r.get("sheet") else None
            if base:  # a three-view sheet: the one thing, several times over
                defs.append(f"{lab} is {_the(base['name'], who)} in {pic}, its {'six-panel sheet' if r['sheet'] == 'thing6' else 'sheet of ' + ('four' if r['sheet'] == 'thing4' else 'three') + ' views'} ({_sheet_gives(r)}): "
                            f"{REF_THING}" + (f"; in this shot, {job}." if job else "."))
            else:
                defs.append(f"{lab} is {_the(it['name'], who)} in {pic}: {REF_THING}" + (f"; in this shot, {job}." if job else "."))
            how = "attribute_transfer - its shape, colours and material; where it is and its state come from the words"
        keep.append(f"{lab} (appears in {_appears(p, sh, it)}): {how}.")
        if r["role"] != "place":
            given.append(lab)
    place_lab = next((labels[r["item"]] for r in refs if r["role"] == "place"), "")
    secs = f"{dur:.1f}".rstrip("0").rstrip(".")
    art = "An" if secs.split(".")[0] in ("8", "11", "18") else "A"
    size, framed = _framed(c0, names)
    # the summary names the subjects by their labels only: the framed one by its label, then who else is there as the
    # shot opens (in [Shot 1] by retention_analysis's own reading), then who comes in later
    subj = " ".join(str(c0.get("subject") or "").split())
    lead = next((labels[r["item"]] for r in refs if r["role"] != "place" and subj and subj.lower() in {n.lower() for n in _ref_names(p, sh, r)}), "")
    if lead:
        size, framed = (x.replace(f" of {subj}", f" of {lead}", 1) for x in (size, framed))
    at = {r["item"]: _appear_at(p, sh, p["library"][r["item"]]) for r in refs if r["role"] != "place"}
    opening = [labels[i] for i in at if 0 in at[i] and labels[i] != lead]
    later = [labels[i] for i in at if 0 not in at[i] and labels[i] != lead]
    opens = f"{art} {secs}-second shot" + (f" in {len(cuts)} cuts" if len(cuts) > 1 else "") + f" that opens on {framed}"
    opens += (f"{',' if framed != size else ''} in {place_lab}" if place_lab else "") + (f", with {_and(opening)}" if opening else "") + "."
    if later:
        opens += f" Later {_and(later)} {'comes' if len(later) == 1 else 'come'} into the shot."
    rate = ref_rate(p)
    summary = " ".join(x for x in ["[reference generation] " + opens, _camera(c0.get("camera")), _sentence((p.get("text") or {}).get("style")),
                                   _sentence(rate[0].upper() + rate[1:]) if rate else ""] if x)
    return {"subject_definitions": "\n".join(defs), "summary": summary, "retention_analysis": "\n".join(keep)}


def ref_frame_line(p, shot_id, labels):
    """frame_line for a clip from reference pictures: who and what is in the frame as it opens, by name and label (their
    looks are in the subject definitions): "In the frame: Dadu (<Subject 2>); Red paper kite (<Subject 4>), as the shot
    opens: torn along one wing." Built in one place, so the Prompter can keep it from the AI and put it back."""
    first, _ = frame_people(p, shot_id)
    things, _ = frame_things(p, shot_id)
    said = []
    for it in first:
        lab = _label_of(p, labels, it["id"])
        said.append(f"{it['name']} ({lab})" if lab else it["name"])
    for it in things:
        job, lab = thing_job(p, shot_id, it["id"]), _label_of(p, labels, it["id"])
        if job or lab:
            said.append(it["name"] + (f" ({lab})" if lab else "") + (f", as the shot opens: {job}" if job else ""))
    return ("In the frame: " + "; ".join(said) + ".") if said else ""


# ---------------------------------------------------------------- a reference clip as plain paragraphs (the default)
# Asked for on 2026-11-20 ("be specific, detailed when prompting"; "check how the prompting is done there, lets refer it"),
# after a reference-to-video tutorial whose prompt is plain paragraphs in a director's order. The order is that one; the
# sentences are the Studio's own. Every paragraph is built from the shot's words and fields: a facing, a view or a path is
# said only when the shot gives it (Edit the shot), never guessed, and a paragraph with nothing to say is left out.
#   1 references   each picture by its tag and what it gives (a three-view sheet's panels named)
#   2 shot         length, size, the camera held or moving, the film's look, the frame-rate words
#   3 framing      the framing against the place's picture, then the place's own words and the light
#   4 subjects     how the shot opens, each person's side of the frame, facing, view and gaze; each thing's state
#   5 movement     each path, relative to the frame and the camera
#   6 events       each cut's action in order, with the spoken lines (speaker ids) and the dignity line
#   7 camera       (after the sound) the camera and the mood, last
SHEET_PANELS = {"person": "a large head-and-shoulders close-up, a full-body front view and a full-body back view",
                "creature": "a large close view, the whole body from the front and the whole body from behind",
                "thing": "a large three-quarter view, a straight front view and a straight back view",
                "thing4": "the front, the back, the left side and the right side, each seen straight on",
                # the six-panel character sheet made with the H3 reference model (refsheet.py): two rows of three
                "person6": ("three full-body views at one scale on the top row (from the front, in strict profile and from behind) and three head-and-shoulders "
                            "close-ups on the bottom row (from the front, in profile and in three-quarter view)"),
                # a creature, an animal or a newborn (recipes.standing_sheet false): no costume, no shoulders asked for
                "creature6": ("three whole-body views at one scale on the top row (from the front, in strict profile and from behind) and three close views "
                              "of the head on the bottom row (from the front, in profile and in three-quarter view)"),
                "thing6": ("three views of the whole thing at one scale on the top row (three-quarter, front and back) and three close-ups of its details "
                           "on the bottom row")}
SIX = ("person6", "creature6", "thing6")


def _sheet_title(r):
    """What a sheet is called after its tag: the six-panel character sheet, or the three-view sheet."""
    return "six-panel character sheet" if r.get("sheet") in SIX else "three-view sheet"


def sheet_panels(it, v):
    """Which panels a sheet's version shows (a SHEET_PANELS key), read from the words it was made with, so a sheet keeps
    the panels it has when the recipe changes: a newborn's or an animal's views have no head-and-shoulders close-up, and a
    thing's sheet made before 2026-11-20 has four views. A sheet with no words on record takes its kind's."""
    prov = (v or {}).get("provenance") or {}
    if prov.get("recipe") == "charsheet":  # a six-panel character sheet (refsheet.py): the panels it was made with, else its kind's
        if it.get("turnaround") == "thing":
            return "thing6"
        return prov["layout"] if prov.get("layout") in ("person6", "creature6") else "person6"
    said = str(prov.get("prompt") or "")
    if it.get("turnaround") == "thing":
        return "thing4" if "Four views" in said else "thing"
    return "creature" if "each fitting what it is" in said else "person"


def _sheet_gives(r):
    """What a sheet's panels are, said after its tag: "a large head-and-shoulders close-up, ... of the same person"."""
    k = r.get("sheet")
    return SHEET_PANELS.get(k, SHEET_PANELS["person"]) + (" of the same person" if k in ("person", "person6") else "")
REF_PARAGRAPHS = ("references", "shot", "framing", "subjects", "movement", "events", "sound", "camera")
FACE_WORDS = {"frame left": "frame left", "frame right": "frame right", "toward the camera": "toward the camera", "away from the camera": "away from the camera"}
VIEW_WORDS = {"front": "from the front", "three-quarter": "in three-quarter view", "side": "from the side, in profile",
              "back": "from behind, the back of the head and the shoulders toward the camera",
              "three-quarter back": "in three-quarter back view, mostly the side and the back of the head"}
REF_ONE_TAKE = ("This reference clip has {n} cuts. A clip made from reference pictures holds best as one continuous shot: "
                "consider one cut, with the action told in order (Edit the shot).")


BACK_FACING, BACK_VIEWS = ("away from the camera",), ("back", "three-quarter back")


def _parts(value):
    return [x.strip().lower() for x in re.split(r"\s+then\s+", str(value or "")) if x.strip()]


def _facing_of(p, it, facing, views):
    b = PR.base_of(p, it["id"])
    get = lambda d: d.get(b) or d.get(it["id"]) or ""
    return _parts(get(facing)), _parts(get(views))


def _back_first(p, it, facing, views):
    """Do the shot's own facing or view fields put this person's back to the camera as the shot opens?"""
    f, v = _facing_of(p, it, facing, views)
    return bool((f and f[0] in BACK_FACING) or (v and v[0] in BACK_VIEWS))


def _turns_later(p, it, facing, views):
    """...and does a later part of them turn the face toward the camera (a facing or view that is not the back)?"""
    f, v = _facing_of(p, it, facing, views)
    return any(x not in BACK_FACING for x in f[1:]) or any(x not in BACK_VIEWS for x in v[1:])


def _then(value, words):
    """"away from the camera then frame left" -> "away from the camera, then frame left", each part in `words`."""
    parts = [words.get(x.strip(), x.strip()) for x in re.split(r"\s+then\s+", str(value or "")) if x.strip()]
    return ", then ".join(parts)


def _cam_of(c):
    return " ".join(str(c.get("camera") or "static").split()).rstrip(".")


def _held(c):
    """A cut whose camera does not move -> the match (its group 1: what follows "static", such as "at standing height")."""
    return re.match(r"^(?:static|locked(?: off)?)\b[\s,]*(.*)$", _cam_of(c), re.I)


_WHOLE = re.compile(r"[\s,;]*\b(?:(?:for|through)\s+)?(?:the whole (?:shot|clip|cut)|the entire (?:shot|clip|cut)|from start to (?:end|finish)|throughout)\s*$", re.I)


def _held_rest(c):
    """A held camera's own words after "static", without "for the whole shot" (the sentence that uses them says it once):
    "static, the same framing as the first frame for the whole shot" -> "the same framing as the first frame"."""
    held = _held(c)
    return _WHOLE.sub("", held.group(1).strip()).strip(" ,;") if held else ""


def _cameras(cuts, opening=False):
    """The closing camera paragraph of a reference clip in plain words. A camera move is said once, here, last; with more
    than one cut and a camera that moves in any of them, each cut's camera in order, as each cut's own plan says it.
    `opening` (the clip opens on its still): a held camera's own words after "static" are left out, since the framing
    paragraph already says the framing is the first frame's (live S04: "static, the same framing as the first frame for
    the whole shot" read "... for the whole shot for the whole shot")."""
    if all(_held(c) for c in cuts):
        rest = "" if opening else _held_rest(cuts[0])
        rest = (" " + rest if _LED.match(rest) else ", " + rest + ",") if rest else ""  # "at standing height"; ", the same framing as the first frame,"
        return f"Keep the camera locked off{rest} for the whole shot." if len(cuts) == 1 else "Keep the camera locked off in each cut."
    if len(cuts) == 1:
        return _camera(_cam_of(cuts[0]))
    parts = []
    for i, c in enumerate(cuts):
        held = _held(c)
        rest = _held_rest(c)
        how = f"the camera is locked off{(' ' if _LED.match(rest) else ', ') + rest if rest else ''}" if held else _camera(_cam_of(c)).rstrip(".")
        how = how[0].lower() + how[1:]
        parts.append(("In the first cut, " if i == 0 else f"from about {float(c.get('start') or 0):g} seconds in, ") + how)
    return "; ".join(parts) + "."


def _shot_sentence(p, sh, c0, dur, n_cuts, opening=False, look=None):
    """`look`: the sentence of the look in place of the film's own (the Prompter's plain form, prompter.assemble_plain)."""
    secs = f"{dur:.1f}".rstrip("0").rstrip(".")
    art = "An" if secs.split(".")[0] in ("8", "11", "18") else "A"
    if opening:  # the size and the angle are the first frame's (C1 of The Red Kite: told a size, the engine cut in to it)
        held = all(_held(c) for c in (sh.get("cuts") or [c0]))
        one = ", one continuous shot at the size of the first frame" if n_cuts == 1 else f" in {n_cuts} cuts, opening at the size of the first frame"
        rate = ref_rate(p)
        return " ".join(x for x in [f"Make {art.lower()} {secs}-second {'static ' if held else ''}shot{one}.", _sentence((p.get("text") or {}).get("style")) if look is None else look,
                                    _sentence(rate) if rate else "", PC.sentence(sh)] if x)
    size = re.sub(r"^(a|an) ", "", SIZE_PHRASE.get(LN.size_of(c0), "a shot"))
    cuts = sh.get("cuts") or [c0]
    held = _held(c0)
    seen = seen_from(c0)
    one = "one continuous shot" if n_cuts == 1 else f"in {n_cuts} cuts"
    if held and all(_held(c) for c in cuts):
        rest = _held_rest(c0)
        rest = (f" {rest}" if _LED.match(rest) else f", {rest}") if rest else ""  # "at standing height"; ", the same framing as the first frame"
        out = f"Make {art.lower()} {secs}-second static {size}{rest}" + (f", {seen}" if seen else "") + f", {one}."
    else:  # a camera that moves, in any cut, is said once, in the last paragraph (_cameras)
        out = f"Make {art.lower()} {secs}-second {size}" + (f", {seen}" if seen else "") + f", {one}."
    style = _sentence((p.get("text") or {}).get("style")) if look is None else look
    rate = ref_rate(p)
    return " ".join(x for x in [out, style, _sentence(rate) if rate else "", PC.sentence(sh)] if x)


def state_word(it):
    """A version's state in one to four of the owner's words, from the start of its `differs` ("mended: a long thin
    strip ..." -> "mended"), or "" when it does not start with a short one."""
    head = re.split(r"[:;,.]", " ".join(str(it.get("differs") or "").split()), maxsplit=1)[0].strip()
    return head.lower() if 1 <= len(head.split()) <= 4 else ""


def changed_things(p, shot_id, opening, refs):
    """The things given as pictures whose chosen version is not the one the still was made with (another version of the
    same thing is in the still's inputs) -> {item: state_word}. The Red Kite S04: the still is S03's last frame, made
    with the torn kite; the mended kite is chosen for S04. A still that recorded no inputs gives none."""
    st = p["shots"][shot_id]["still"]
    v = next((x for x in st["versions"] if x["n"] == (opening or {}).get("n")), None)
    items = ((v or {}).get("inputs") or {}).get("items") or {}
    had = set(items)
    bases = {PR.base_of(p, i) for i in had if i in p["library"]}

    def same_picture(r):  # a three-view sheet drawn from the very picture the still was made with: the same thing, three times
        it = p["library"][r["item"]]
        if not (r.get("sheet") and it.get("base") in items):
            return False
        sv = next((x for x in it["versions"] if x["n"] == it.get("approved")), None)
        return LK._drawn_from(sv, it["base"]) == items[it["base"]]
    return {r["item"]: state_word(p["library"][r["item"]]) for r in refs
            if r["role"] == "object" and r["item"] not in had and PR.base_of(p, r["item"]) in bases and not same_picture(r)}


PLAIN_SLOTS = ("look", "place", "light", "opening", "cuts", "sound", "music")  # the parts of the plain form whose wording the Prompter's AI may write


def _ref_plain(p, shot_id, refs, said, dur, names, place, light, people, sound, music, opening=None, words=None, used=None):
    """The paragraphs of a reference clip in the plain form -> {REF_PARAGRAPHS key: paragraph}, in that order, the empty
    ones left out. `said`: each cut's spoken sentences as clip_prompt placed them. `opening`: ref_plan's still entry when
    the clip opens on the shot's still (Picture 1, pinned at frame 0): the shot's size, angle and framing are then the
    first frame's, each other picture gives a look, and a thing whose chosen version is not the one in the still is said
    as it is now (changed_things).
    `words` (the Prompter, prompter.assemble_plain): new wording for the free parts only (PLAIN_SLOTS): the look, the place,
    the light, how the shot opens, each cut's action, the sound and the music. Every other sentence is written here as
    always, word for word. `used`, a dict, is filled with `slots` (the wording each free part has in this text) and `kept`
    (the app's own sentences of the subjects paragraph, which the AI is told not to repeat)."""
    sh = p["shots"][shot_id]
    sc = PR.get_scene(p, sh["scene"])
    cuts = sh.get("cuts") or [{}]
    given = words if isinstance(words, dict) else {}
    w = lambda k: " ".join(str(given.get(k) or "").split()) if k in given else None  # None: the part keeps the app's own wording
    slots = {}
    c0 = cuts[0]
    lib = p["library"]
    who = person_names(p, sh)
    out = {}
    # 1: each picture by its tag, and what it gives
    gives = []
    changed = changed_things(p, shot_id, opening, refs) if opening else {}
    if opening:
        gives.append(f"<Picture {opening['k']}> is the first frame: the shot opens exactly on it, and everyone and everything starts where it shows them.")
    for r in refs:
        it, tag = lib[r["item"]], f"<Picture {r['k']}>"
        if r["role"] == "place" and opening:
            gives.append(f"{tag} is the place ({it['name']}): the background of every frame.")
        elif r["role"] == "place":  # a camera that moves starts on the picture's framing and leaves it (the view test of 2026-11-24)
            gives.append(f"{tag} is the place ({it['name']}): the background of every frame and the framing "
                         + ("this shot starts from." if not all(_held(c) for c in cuts) else "of this shot."))
        elif r["role"] == "person":
            base = lib.get(it.get("base") or "")
            nm = SZ.mid(base["name"] if base else it["name"])
            if r.get("sheet") == "creature":
                gives.append(f"{tag} is the three-view sheet of {nm}, {_sheet_gives(r)}: it gives how {nm} looks close, from the front and from behind.")
            elif r.get("sheet") == "person6":
                gives.append(f"{tag} is the six-panel character sheet of {nm}, {_sheet_gives(r)}: it gives {nm}'s face, build, hair and costume from the front, the side and behind, and the face close.")
            elif r.get("sheet") == "creature6":
                gives.append(f"{tag} is the six-panel character sheet of {nm}, {_sheet_gives(r)}: it gives how {nm} looks as a whole from the front, the side and behind, and the head close.")
            elif r.get("sheet"):
                gives.append(f"{tag} is the three-view sheet of {nm}, {_sheet_gives(r)}: it gives {nm}'s face, build, hair and costume close, from the front and from behind.")
            else:
                pose = " ".join(str(it.get("differs") or "").split()).rstrip(".") if base and not PR._own_text(it) else ""
                gives.append(f"{tag} is {nm}: the face, build, hair and costume." + (f" {tag} shows {nm} {_lower_first(pose, names)}; what {nm} does in this clip comes from the words." if pose else ""))
        else:
            nm = _the(it["name"], who)
            if r.get("sheet") == "thing4":
                gives.append(f"{tag} is the sheet of {nm}, four views: {_sheet_gives(r)}: it gives its shape, colours and material from every side.")
            elif r.get("sheet") == "thing6":
                gives.append(f"{tag} is the six-panel sheet of {nm}, {_sheet_gives(r)}: it gives its shape, colours and material from the front, from behind and in three-quarter view, and its details close.")
            elif r.get("sheet"):
                gives.append(f"{tag} is the three-view sheet of {nm}, {_sheet_gives(r)}: it gives its shape, colours and material from the front, from behind and in three-quarter view.")
            elif r["item"] in changed:
                gives.append(f"{tag} is {nm} as it is now{', ' + changed[r['item']] if changed[r['item']] else ''}: its shape, colours and material.")
            else:
                gives.append(f"{tag} is {nm}: its shape, colours and material.")
    out["references"] = "Each reference picture has one job. " + " ".join(gives)
    # 2: the shot in one sentence
    look = _sentence(w("look")) if w("look") is not None else _sentence((p.get("text") or {}).get("style"))
    slots["look"] = look
    out["shot"] = _shot_sentence(p, sh, c0, dur, len(cuts), opening=bool(opening), look=look)
    # 3: the framing against the place's picture, then the place's words and its light
    place_ref = next((r for r in refs if r["role"] == "place"), None)
    frame = []

    def place_words(built):
        slots["place"] = _cap(_sentence(w("place"))) if w("place") else _sentence(built)
        return slots["place"]
    if opening:  # the framing is the first frame's, held as long as the camera is
        if all(_held(c) for c in cuts):
            frame.append("The framing is the framing of the first frame, held: the same camera position, height, direction and distance"
                         + (" from start to end." if len(cuts) == 1 else " until the first cut."))
        else:
            frame.append("The shot starts on the framing of the first frame.")
        near = LN.size_of(c0) in CLOSE_SIZES and not (place_ref or {}).get("crop")
        if place:
            frame.append("The place: " + place_words(_place_first(place) if near else place))
    elif place_ref:
        tag = f"<Picture {place_ref['k']}>"
        subj = " ".join(str(c0.get("subject") or "").split()) or (people[0]["name"] if people else "")
        size = LN.size_of(c0)
        words = " ".join([str(sh.get("opens") or "")] + [str(c.get("action") or "") for c in cuts] + [str(v) for v in (sh.get("paths") or {}).values()])
        parts = [] if place_ref.get("crop") else named_parts(p, lib[place_ref["item"]], words)
        if place_ref.get("crop"):
            frame.append(f"The framing is {tag} as this shot's frame cuts it: the same camera position, height and direction.")
        elif size in CLOSE_SIZES:
            frame.append(f"The framing follows {tag} from the same camera direction, much closer: only the part of the place right around {subj or 'the subject'} is in view"
                         + (f", with {_and([_the(x) for x in parts])}" if parts else "") + ".")
        elif size in ("WS", "EWS"):
            frame.append(f"The framing matches {tag}: the same camera position, height and direction, the place as wide as the picture shows it.")
        else:
            frame.append(f"The framing follows {tag} from the same camera position, height and direction, closer in" + (f" on {subj}" if subj else "")
                         + (f", while still showing {_and([_the(x) for x in parts])}" if parts else "") + ".")
        if not _held(c0):  # "the same camera position" for the whole clip held an arc in place: H3 pushed in instead (2026-11-24)
            frame[-1] = "At the start, " + frame[-1][0].lower() + frame[-1][1:-1] + "; from there the camera moves as the last paragraph says."
        near = size in CLOSE_SIZES and not place_ref.get("crop")
        if place:
            frame.append("The place: " + place_words(_place_first(place) if near else place))
    elif place:
        frame.append("The place: " + place_words(place))
    here = _sentence((lib.get(place_ref["item"]) or {}).get("light_here")) if place_ref else ""
    lit = " ".join(x for x in (_sentence(light), here) if x)
    if lit:
        slots["light"] = _cap(_sentence(w("light"))) if w("light") else lit
        frame.append(slots["light"])
    if frame:
        out["framing"] = " ".join(frame)
    # 4: how the shot opens, then each person as the shot gives them, then each thing's state
    subj = []
    sides = CT.stated_sides(p, shot_id)
    looks = sh.get("looks") if isinstance(sh.get("looks"), dict) else {}
    facing = sh.get("facing") if isinstance(sh.get("facing"), dict) else {}
    views = sh.get("views") if isinstance(sh.get("views"), dict) else {}
    # The respect line asks for the face lit and readable. For someone the owner's own fields put with their back to the
    # camera as the shot opens, that would contradict them: the face is asked for once it turns, when a later part turns it.
    back = [it for it in people if _back_first(p, it, facing, views)]
    front = [it for it in people if it not in back]
    resp = [respect_line(p, front, level=not off_level(c0)), respect_line(p, back, level=not off_level(c0), face=False)]
    turns = [SZ.mid(it["name"]) for it in back if sacred(p, it) and _turns_later(p, it, facing, views)]
    if turns:
        resp.append(f"{_and([n + chr(39) + 's' for n in turns])} {'face is' if len(turns) == 1 else 'faces are'} lit and readable once turned toward the camera.")
    subj += [x for x in resp if x]
    opens = " ".join(str(sh.get("opens") or "").split()).rstrip(".")
    if opens:
        slots["opening"] = w("opening").rstrip(".") if w("opening") else opens
        subj.append(f"As the shot opens: {_lower_first(slots['opening'], names)}.")
    for it in people:
        b = PR.base_of(p, it["id"])
        get = lambda d: d.get(b) or d.get(it["id"]) or ""
        nm = SZ.mid(lib[b]["name"])
        bits = []
        if sides.get(b):
            bits.append(f"is on the {sides[b]} of the frame")
        if get(facing):
            bits.append("faces " + _then(get(facing), FACE_WORDS))
        if get(looks):
            bits.append("looks " + " ".join(str(get(looks)).split()).rstrip("."))
        line = (f"{nm} " + _and(bits) + ".") if bits else ""
        if get(views):
            line += (" " if line else "") + f"The camera sees {nm} " + _then(get(views), VIEW_WORDS) + "."
        if line:
            subj.append(line)
    for it in frame_things(p, shot_id)[0] + frame_things(p, shot_id)[1]:
        job = thing_job(p, shot_id, it["id"])
        if job:
            subj.append(f"{_the(it['name'], who)[0].upper() + _the(it['name'], who)[1:]}, as the shot opens: {job}.")
    for r in refs:  # opening on the still: a thing chosen in another version than the still shows is said as it is now.
        # Frame 0 is the still, pinned (clipgraph.open_on_still), so it shows the thing as it was: the words cannot ask for
        # the new version from the first moment (review of e49df2f), only after the first frame.
        if r["item"] in changed:
            nm = _the(lib[r["item"]]["name"], who)
            nm = nm[0].upper() + nm[1:]
            word = changed[r["item"]]
            subj.append(f"{nm} is the {word} one in <Picture {r['k']}> after the first frame, which shows it as it was." if word
                        else f"{nm} is as <Picture {r['k']}> shows it after the first frame, which shows it as it was.")
    subj += DT.sentences(p, shot_id)  # the tiniest detail (The Red Kite): what passes in front of whom, each hand, each thing's look
    own = [x for x in subj if not x.startswith("As the shot opens: ")]  # the app's own subjects sentences, given to the AI as kept
    if subj:
        out["subjects"] = " ".join(subj)
    # 5: how each one moves, relative to the frame and the camera
    moves = []
    for iid, path in (sh.get("paths") or {}).items():
        if iid not in lib or not str(path or "").strip():
            continue
        it = lib[iid]
        nm = SZ.mid(it["name"]) if it["kind"] == "person" else _the(it["name"], who)
        path = " ".join(str(path).split()).rstrip(".")
        s = path if path.lower().startswith(nm.lower()) else f"{nm} {path}"
        moves.append(s[0].upper() + s[1:] + ".")
    if moves:
        out["movement"] = " ".join(moves)
    # 6: the events in order, each cut's action with its spoken lines; the dignity line last
    enters = {}
    for iid, at in enter_cuts(p, shot_id).items():
        enters.setdefault(len(cuts) - 1 if at is None else at, []).append(f"{lib[iid]['name']} comes into view.")
    events = []
    new_cuts = given.get("cuts") if isinstance(given.get("cuts"), list) and len(given.get("cuts")) == len(cuts) else None
    slots["cuts"] = []
    for i, c in enumerate(cuts):
        action = " ".join(str(c.get("action") or "").split()).rstrip(".")
        m = _speaks(action, who)
        if m:
            action = _seen_while_speaking(m, next((l for l in sh.get("lines") or [] if not l.get("off_screen")), None))
        t0 = float(c.get("start") or 0) if i else 0.0
        t1 = min(dur, float(cuts[i + 1].get("start") or dur)) if i + 1 < len(cuts) else dur
        ms = c.get("moments") or []
        cut_end, t1 = t1, (float(ms[0]["at"]) if ms else t1)  # the cut's own beats fill the time before its first moment
        if new_cuts is not None:  # the Prompter's wording of this cut: kept with the app's times when it kept them; when the
            action = " ".join(str(new_cuts[i] or "").split()).rstrip(".")  # AI changed them, prompter.assemble_plain took them out,
            if not PC.TIMES_IN.search(action):  # and they are set again here by the same rule as the built prompt's
                action = PC.timed(action, t0, t1, names, speech_s=PC.speech_in(said[i]))
        elif not PC.TIMES_IN.search(action):  # "At about N seconds, ..." before each beat after the first, over the time the cut's spoken lines leave
            action = PC.timed(action, t0, t1, names, speech_s=PC.speech_in(said[i]))
        slots["cuts"].append(action)
        if i == 0:
            first = [_sentence(action)] if action else []
        else:
            t = float(c.get("start") or 0)
            _, framed = _framed(c, names)
            first = [f"Then, about {t:g} seconds in, the picture cuts to {framed}" + (f": {_lower_first(action, names)}." if action else ".")]
        lw = look_words(p, c)
        cue = " ".join(filter(None, (CHOREO.words(p, sh, i), ACTING.words(p, sh, i))))
        events.append(" ".join(first + moment_sentences(c, cut_end, names) + ([cue] if cue else []) + enters.get(i, []) + ([lw] if lw else []) + list(said[i])))
    if people:
        held = [it["name"] for it in people if any(PR.base_of(p, r["item"]) == PR.base_of(p, it["id"]) for r in refs)]
        kept = ("" if not held else ", with the look of the reference picture kept exactly" if len(people) == 1 else ", with the look of their reference pictures kept exactly" if len(held) == len(people)
                else f", {' and '.join(held)} with the look of {'their' if len(held) > 1 else 'the'} reference picture{'s' if len(held) > 1 else ''} kept exactly")
        events.append(dignity_line([it["name"] for it in people], kept))
    events.append(IDENTITY.words(p, shot_id))
    events = [e for e in events if e]
    if events:
        out["events"] = " ".join(events)
    if w("sound"):
        sound = _cap(_sentence(w("sound")))
    if w("music") is not None:
        music = _cap(_sentence(w("music")))
    slots["sound"], slots["music"] = sound, music or ""
    out["sound"] = " ".join(x for x in [sound, f"Music: {music}" if music else ""] if x)
    # 7: the camera and the mood, last
    last = _cameras(cuts, opening=bool(opening))
    mood = " ".join(str(sh.get("mood") or sc.get("mood") or "").split()).rstrip(".")
    out["camera"] = last + (f" The mood is {_lower_first(mood, names)}." if mood else "")
    if used is not None:
        used.update(slots=slots, kept=own)
    return {k: out[k] for k in REF_PARAGRAPHS if out.get(k)}


def opening_continuity(p, sh, cut):
    """Keep opening proportions and any explicit handedness local to the first cut."""
    from . import spatial
    ids = sh.get("first")
    if ids is None:
        ids = [u["item"] for u in sh.get("uses",[]) if u.get("role") in ("person","object")]
    scale = SZ.standing_scale(p, ids)
    guidance=spatial.guidance(p,sh,ids)
    if not scale and not guidance:
        return ""
    notes = list(filter(None,[scale,guidance]))
    people = [p["library"][i]["name"] for i in ids if p["library"].get(i, {}).get("kind") == "person"]
    for iid in ids:
        it = p["library"].get(iid, {})
        if it.get("kind") == "object" and sh.get("opens"):
            _, hand = BL.holding(sh["opens"], people, it["name"])
            if hand:
                notes.append(f"At the opening, {it['name']} is {hand}.")
    if str(cut.get("camera", "")).lower() == "static":
        notes.append("The camera stays locked at the starting distance and angle throughout this cut.")
    return " ".join(notes)


def clip_prompt(p, shot_id, carry=None, refs=None, form=None, words=None):
    """-> {mode, text, fields, speakers, frames, seconds, warnings, missing_s, said_in, said}. `text` is exactly what H3 is given.
    `carry` (cut.carry_plan) makes it the prompt of a clip that continues the clip before: longer by the carried frames.

    Where the words are said. Nothing is stored about it, so it is decided here, by rule, each time:
      - a cut written as "<name> speaks" (the rule reader's; <name> a person of the Library or a speaker of this shot)
        takes the next line that is spoken on screen, as it always did. What follows the comma is the line's delivery
        ("Kesari speaks, quietly") and is said with the line; when it is something else ("Anjana speaks, her arms
        open") it is what is seen, and the cut keeps it;
      - any other line stays between the lines around it (from the cut of the line before it to the cut of the next
        line that has one) and goes, of those cuts, into the first whose action quotes its words; else the first whose
        words have the speaker say something ("Kesari looks across at her, and asks"), in both cases a cut that has
        not already taken an earlier line of that speaker before one that has; else the first whose action or
        subject names the speaker; when no cut does, into the cut of the line before it ([Shot 1] for the first line),
        with a warning;
      - a line from off screen (a script's V.O. or O.S.; `off_screen` on the line) is never a "speaks" cut's: it is heard
        over the first of those cuts in which nobody speaks on screen (else the first such cut after them), and is
        worded as a voiceover; where nobody speaks on screen in that cut, those in view keep their lips closed, as
        under narration. A speaker who is not one of the shot's people goes, of those quiet cuts, to the first that
        names them ("Amma's voice calls from the village"), when one does;
      - two lines in one cut are written in the script's order;
      - narration goes into the first cut in which nobody speaks and that leaves time to hear it, else into [Shot 1].
    `said_in` lists where each landed ([{cut, speaker, by}]); `said` is the spoken sentences of each cut exactly as they
    are written (the Prompter keeps them whole); `missing_s` is how much of the shot one clip cannot hold.

    `refs` (ref_plan's inputs) makes it the prompt of a clip from reference pictures (mode "reference"): no alignment
    line, Ref2VA's six fields, the subjects by label. Left out, a shot set to start from reference pictures
    (LK.from_refs) gets it from ref_plan, so every reader of a shot's clip prompt sees the one the run is given.

    `form` (the Prompter: its handbook tick chooses it): None builds the form the film is set to (PR.ref_form). For a
    reference clip that does not open on a frame, "plain" or "sections" ("fields" is the same) builds that form whatever
    the film is set to. A clip that opens on a frame is written as plain paragraphs only, and a clip from a first frame or
    one that carries on in MiniMax's fields only ("fields"): asking for the other form raises ValueError. `words` (the
    plain form only, _ref_plain): new wording for its free parts; a plain result also carries `slots` (each free part's
    wording) and `kept`. Every result carries `form`: "plain" or "sections" for a reference clip, "fields" for the others."""
    sh = p["shots"][shot_id]
    if carry:
        refs = None
    elif refs is None and (LK.from_refs(p, shot_id) or LK.opens_on_still(p, shot_id) or LK.opens_on_prev(p, shot_id)):
        refs = ref_plan(p, shot_id)["inputs"]
    opening = next((r for r in refs or [] if r.get("role") == "still"), None)  # references, opening on the still (ref_plan)
    if opening:
        refs = [r for r in refs if r is not opening]
    if form not in (None, "plain", "sections", "fields"):
        raise ValueError(f"A clip prompt is written as plain paragraphs or in MiniMax's fields, not {form!r}.")
    if refs and opening and form in ("sections", "fields"):
        raise ValueError("A clip that opens on a frame is written as plain paragraphs only.")
    if not refs and form in ("plain", "sections"):
        raise ValueError("A clip from a first frame, or one that carries on, is written in MiniMax H3's fields only.")
    chosen = ("sections" if form == "fields" else form) or PR.ref_form(p)
    slot_words = words  # (the name `words` is taken below, for the words said in each cut)
    labels = {r["item"]: f"<Subject {r['k']}>" for r in refs} if refs else None
    sc = PR.get_scene(p, sh["scene"])
    text = p.get("text") or {}
    ids = speakers(p)
    lead = float(carry["frames"]) / FPS if carry else 0.0  # the carried frames play first; they are cut off in the Cut
    length = float(sh.get("length_s") or 5)
    frames = frames_for(length + lead)
    dur = frames / float(FPS)
    cuts = sh.get("cuts") or [{"start": 0, "end": sh.get("length_s") or 5, "size": "MS", "framing": "MS", "camera": "static", "action": sh.get("action") or sh.get("title") or ""}]
    lines = list(sh.get("lines") or [])
    warnings = []
    # a shot longer than one clip can hold is made short: say so, with the numbers (frames_for clamps without a word)
    missing = round(length + lead - MAX_FRAMES / float(FPS), 2) if int(math.ceil((length + lead) * FPS - 0.25)) > MAX_FRAMES else 0.0
    if missing < 0.1:
        missing = 0.0
    else:
        needs = f"{length + lead:.1f} s ({length:g} s and the {lead:.1f} s carried from the clip before)" if carry else f"{length:g} s"
        warnings.append(f"This shot needs {needs} and one clip holds {MAX_FRAMES / float(FPS):.1f} s: the last {missing:.1f} s of the shot would be missing. "
                        "Shorten the shot, or split it in two.")
    first, later = frame_people(p, shot_id)
    people = [p["library"][u["item"]] for u in sh.get("uses") or [] if u.get("role") == "person" and u.get("item") in p["library"]]
    names = {w for it in p["library"].values() for w in it["name"].split()}
    place = (text.get("places") or {}).get(sc.get("place")) or ""
    if refs:  # a reference clip has no still to carry the place: its words are read as a still reads them, the place's own first
        place_it = next((p["library"][r["item"]] for r in refs if r.get("role") == "place" and r.get("item") in p["library"]), None)
        place = (PR.place_text(p, place_it, sc.get("place")) if place_it else "") or place
    light = (text.get("lights") or {}).get(sc.get("light")) or ""
    enters = enter_lines(p, shot_id, labels)
    count = lambda s: len(str(s or "").split())
    start = lambda i: lead + (float(cuts[i].get("start") or 0) if i else (AIRLOCK_S if carry else 0.0))  # a carried clip's first words wait (airlock)

    plain = bool(refs) and (bool(opening) or chosen == "plain")

    def says(l, fallback):
        who = l.get("speaker") or fallback
        how = " says in an off-screen voiceover" if l.get("off_screen") else " says"
        if plain:
            return who, f"{who} ({ids.get(who, 'S1')}){_voice_as_voice(p, who)}{how}" + (f", {l['delivery']}" if l.get("delivery") else "") + f": <d>[English] {_spoken(l['text'])}</d>"
        return who, f"{who}{_voice(p, who)} ({ids.get(who, 'S1')}){how}" + (f", {l['delivery']}" if l.get("delivery") else "") + f": <d>[English] {_spoken(l['text'])}</d>"

    # said[i]: the spoken sentences of cut i, each [the sentence, is it heard from off screen, its place in the shot's lines]
    bodies, said, words, placed = [], [[] for _ in cuts], [0] * len(cuts), []
    cut_of = [None] * len(lines)  # the cut each line is said in
    who_can = person_names(p, sh)
    on_screen = lambda j: any(not x[1] for x in said[j])

    def put(k, at, who, sentence, by):
        cut_of[k] = at
        said[at].append([sentence, bool(lines[k].get("off_screen")), k])
        words[at] += count(lines[k].get("text"))
        placed.append((at, k, {"cut": at + 1, "speaker": who, "by": by}))

    for i, c in enumerate(cuts):
        size, framed = _framed(c, names)  # "a close-up of Kesari", and its angle when the plan gives one
        action = " ".join(str(c.get("action") or "").split()).rstrip(".")
        m = _speaks(action, who_can)
        seen = next((k for k, l in enumerate(lines) if cut_of[k] is None and not l.get("off_screen")), None)  # a voice from off screen is not this cut's to show speaking
        if m and seen is not None:
            put(seen, i, *says(lines[seen], m.group(1)), "speaks")
            action = _seen_while_speaking(m, lines[seen])
        if i == 0:
            anchor = [_sentence(text.get("style"))] if text.get("style") else []
            anchor.append(PC.sentence(sh))  # natural speed: H3 stretches what it is given to fill the clip
            if len(cuts) == 1 and not carry and not PC.TIMES_IN.search(action):  # words that already carry their times keep them
                ms0 = c.get("moments") or []
                if ms0:  # the cut's own beats fill the time before its first moment
                    action = PC.timed(action, 0.0, float(ms0[0]["at"]), names)
                else:
                    action = PC.timed(action, 0.0, min(dur, length), names, speech_s=PC._speech_s(sh, on_screen=True))  # one cut: every line in view is said in it
            if carry:
                anchor.append(f"The shot continues as one unbroken take from where the clip before ended, in {framed}" + (f": {_lower_first(action, names)}." if action else "."))
            elif refs:  # no first frame: who is in the frame by label first, then the framing; each picture's noun is labelled where it is first named
                said0 = ref_frame_line(p, shot_id, labels)
                anchor.append(said0)
                anchor.append(_tag_labels(f"{framed[0].upper() + framed[1:]}" + (f": {_lower_first(action, names)}." if action else "."), p, sh, refs, labels, said0))
            elif len(cuts) == 1 and DT.opening_source(p, shot_id):  # the first frame is another shot's last: its size, never another (C1 of The Red Kite)
                anchor.append("One continuous shot at the size of the first frame" + (f": {_lower_first(action, names)}." if action else "."))
            else:
                anchor.append(f"{framed[0].upper() + framed[1:]}{',' if framed != size else ''} from the first frame" + (f": {_lower_first(action, names)}." if action else "."))
            if refs:
                # hard rule 10: with no still, the clip is where a sacred figure's frame is first fixed (as a still does it)
                anchor.append(respect_line(p, people, level=not off_level(c)))
            else:
                anchor.append(frame_line(p, shot_id, carry=bool(carry)))  # who is in the first frame; someone who comes in later is not
            anchor += enters.get(0, [])
            anchor += moment_sentences(c, float(cuts[1].get("start") or length) if len(cuts) > 1 else length, names, lead)  # after who is in the frame
            for x in DT.sentences(p, shot_id):  # the tiniest detail (The Red Kite): what passes in front of whom, each hand, each thing's look
                anchor.append(_tag_labels(x, p, sh, refs, labels, " ".join(a for a in anchor if a)) if refs else x)  # a picture's label where its noun is first named
            anchor.append(look_words(p, c))  # How it looks: what is seen standing still, before the place ("" when empty)
            place_ref = next((r for r in refs or [] if r["role"] == "place"), None)
            if place and place_ref:  # the place by its label; a close opening with no frame on the picture sees only its materials, not its layout
                near = LN.size_of(c) in CLOSE_SIZES and not place_ref.get("crop")
                anchor.append(f"The place, {labels[place_ref['item']]}: " + _sentence(_place_first(place) if near else place))
            elif place:
                anchor.append("The place: " + _sentence(place))
            if light:
                anchor.append(_sentence(light))
            body = " ".join(x for x in anchor if x)
        else:
            t = float(c.get("start") or 0) + lead
            if t >= dur:
                warnings.append(f"Cut {i + 1} starts at {t:g} s, after the clip ends ({dur:.1f} s).")
            said_i = f"the camera cuts to {framed}" + (f": {_lower_first(action, names)}." if action else ".")
            if refs:
                said_i = _tag_labels(said_i, p, sh, refs, labels)
            ends = float(cuts[i + 1].get("start") or length) if i + 1 < len(cuts) else length
            lw = look_words(p, c)
            body = " ".join([f"At {_stamp(t)}, {said_i}"] + moment_sentences(c, ends, names, lead) + enters.get(i, []) + ([lw] if lw else []))
        cue = " ".join(filter(None, (CHOREO.words(p, sh, i, lead), ACTING.words(p, sh, i, lead))))
        bodies.append(body + (" " + cue if cue else "") + " " + _camera(c.get("camera")))
    for k, l in enumerate(lines):  # a line no "speaks" cut took: said where the cuts' words put it, never in the last cut by default
        if cut_of[k] is not None:
            continue
        who, sentence = says(l, "Voice")
        # it stays between the lines around it: from the cut of the line before it, to the cut of the next line that has one
        floor = next((cut_of[j] for j in range(k - 1, -1, -1) if cut_of[j] is not None), 0)
        top = max(floor, next((cut_of[j] for j in range(k + 1, len(lines)) if cut_of[j] is not None), len(cuts) - 1))
        span = range(floor, top + 1)
        if l.get("off_screen"):  # heard, not seen: over the first of those cuts in which nobody speaks on screen
            quiet = [j for j in span if not on_screen(j)]
            # someone who is not one of the shot's people is only heard: the quiet cut that names them is where the plan has them heard
            unseen = str(who).strip().lower() not in {it["name"].strip().lower() for it in people}
            at = next((j for j in quiet if unseen and _names(cuts[j], who)), quiet[0] if quiet else None)
            if at is None:
                at = next((j for j in range(top + 1, len(cuts)) if not on_screen(j)), floor)
            put(k, at, who, sentence, "off_screen")
            continue
        taken = {cut_of[j] for j in range(k) if cut_of[j] is not None and not lines[j].get("off_screen") and (lines[j].get("speaker") or "Voice") == who}
        at = _said_at(cuts, span, l, who, who_can, taken)
        if at is None and len(cuts) > 1:
            words_said = _spoken(l["text"])
            words_said = words_said if len(words_said) <= 60 else words_said[:57].rstrip() + "..."
            if OFF_SCREEN.search(str(l.get("delivery") or "")):  # the delivery says the speaker is not seen: naming them in a cut would put them in the picture
                warnings.append(f"The line \"{words_said}\" is written into cut {floor + 1} as speech on screen. If {who} is heard and not seen, mark the line as from off screen: "
                                f"{str(who).upper()} (V.O.): words (Edit the shot).")
            else:
                warnings.append(f"No cut of this shot names {who}, so the line \"{words_said}\" is written into cut {floor + 1}. To have it said in another cut, "
                                f"name {who} in that cut's action or make {who} its subject (Edit the shot).")
        put(k, floor if at is None else at, who, sentence, "default" if at is None else "named")
    said_in = [d for _, _, d in sorted(placed, key=lambda x: x[:2])]  # by cut, and inside a cut in the script's order
    narration = list(sh.get("narration") or []) if narration_in_clips(p) else []
    if narration:
        need = sum(count(n) for n in narration) / WORDS_PER_S
        at = next((i for i in range(len(cuts)) if not said[i] and start(i) + need <= lead + length + 0.5), 0)
        for n in narration:
            said[at].append([f"A narrator{_voice(p, NARRATOR) or ' with a calm, warm voice'} ({ids.get(NARRATOR, 'S1')}) says in an off-screen voiceover: "
                             f"<d>[English] {_spoken(n)}</d> while everyone on screen keeps their lips completely closed.", True, len(lines)])
            words[at] += count(n)
        said_in.append({"cut": at + 1, "speaker": NARRATOR, "by": "narration"})
    t, end = 0.0, min(dur, lead + length)  # the words, one after the other from the cut each is said in: do they end inside the shot?
    for i in range(len(cuts)):
        if not words[i]:
            continue
        t = max(t, start(i)) + words[i] / WORDS_PER_S
        if t > end + 0.5:
            warnings.append(f"The words of cut {i + 1} would end at about {t - lead:.1f} s, and the shot is {end - lead:g} s long. Shorten the words, or give the shot more time.")
            break
    # a voice from off screen, over a cut where nobody speaks on screen: whoever is in view keeps their lips closed (as under narration)
    closed = " while everyone on screen keeps their lips completely closed."
    said = [[s + closed if off and people and not on_screen(j) and not s.endswith(closed) else s for s, off, _ in sorted(said[j], key=lambda x: x[2])] for j in range(len(cuts))]
    if carry and said and said[0]:
        # The airlock: the carried frames play first and are cut off in the Cut, so words said inside them are lost. The
        # first words of a carried clip wait about a second after them, and the hold is a small movement, not a freeze.
        # Written into the spoken sentence itself, so the Prompter keeps it whole with the line. Said as what is there, not
        # as what is not; a frame with nobody in view is not asked for a breath and a glance (it would invite a figure).
        s0 = said[0][0]
        hold = (f"For the first {lead + AIRLOCK_S:.1f} seconds there is only the sound of the place while whoever is in view takes a small breath and a glance, still moving a little; then "
                if first else f"For the first {lead + AIRLOCK_S:.1f} seconds only the place moves, with its own sound; then ")
        said[0][0] = hold + (s0[0].lower() + s0[1:] if s0.startswith("A narrator") else s0)
    parts = [f"[Shot {i + 1}] " + " ".join([body] + said[i]) for i, body in enumerate(bodies)]
    for iid, at in enter_cuts(p, shot_id).items():
        if at is None:
            nm = p["library"][iid]["name"]
            what = f"has {nm} come into view in the last cut" if (PR.full_text(p, iid) or "").strip() else f"does not say when {nm} comes in"
            warnings.append(f"{nm} is not in the first frame of this shot and no cut names {nm}, so the prompt {what}. "
                            f"Name {nm} in the action of the cut where {nm} comes in (Edit the shot).")
    if people and refs:  # hard rule 10; each person's reference picture fixes their look
        held = [it["name"] for it in people if _label_of(p, labels, it["id"])]
        kept = ("" if not held else ", with the look of the reference picture kept exactly" if len(people) == 1 else ", with the look of their reference pictures kept exactly" if len(held) == len(people)
                else f", {' and '.join(held)} with the look of {'their' if len(held) > 1 else 'the'} reference picture{'s' if len(held) > 1 else ''} kept exactly")
        parts[-1] += " " + dignity_line([it["name"] for it in people], kept)
    elif people:  # hard rule 10; the first frame fixes the look of those who are in it
        whose = "opening frames" if carry else "first frame"
        kept = "" if not first else f", with the look of the {whose} kept exactly" if not later else f", {' and '.join(it['name'] for it in first)} with the look of the {whose} kept exactly"
        parts[-1] += " " + dignity_line([it["name"] for it in people], kept)
    memory = IDENTITY.words(p, shot_id)
    if memory:
        parts[-1] += " " + memory
    sound = _sentence(sh.get("sound")) or "The quiet ambience of the place."
    music = _sentence(sh.get("music")) or "N/A"
    form = ("plain" if opening else chosen) if refs else "fields"  # a clip opening on its still is always plain paragraphs
    used = {}
    if refs and form == "plain":  # plain paragraphs in a director's order (_ref_plain); the film can choose MiniMax's sections
        fields = _ref_plain(p, shot_id, refs, said, dur, names, place, light, people, _sentence(sh.get("sound")) or "The quiet ambience of the place.", _sentence(sh.get("music")),
                            opening=opening, words=slot_words, used=used)
        full = "\n\n".join(fields.values())
        if len(cuts) > 1:
            warnings.append(REF_ONE_TAKE.format(n=len(cuts)))
    elif refs:  # Ref2VA's six fields, in MiniMax's order (prompter.FIELDS["ref2va"]); no alignment line
        fields = dict(_ref_fields(p, shot_id, refs, labels, dur, names), detailed_description=" ".join(parts), overall_soundscape=sound, non_diegetic_music=music)
        full = "\n".join(f"{k}: {v}" for k, v in fields.items())
    else:
        fields = {"integrated_multimodal_description": " ".join(parts), "overall_soundscape": sound, "non_diegetic_music": music}
        body = "\n".join(f"{k}: {v}" for k, v in fields.items())
        full = body if carry else ALIGN_FIRST + "\n\n" + body
    outside = re.sub(r"<d>.*?</d>", "", " ".join(fields.values()))
    hit = sorted({m.group(0).lower() for m in BAN.finditer(outside)})
    if hit:
        warnings.append(f"The prompt says what should be absent ({', '.join(hit)}). H3 has no way to avoid a thing: say what is there in its place.")
    mode = "carry" if carry else "reference_opening" if refs and opening else "reference" if refs else "first_frame"
    return {"mode": mode, "text": full, "fields": fields, "alignment": ALIGN_FIRST if mode == "first_frame" else "", "speakers": {k: v for k, v in ids.items() if f"({v})" in full},
            "frames": frames, "seconds": round(dur, 2), "warnings": warnings, "missing_s": missing, "said_in": said_in, "said": said, "form": form, **used,
            "cut_marks": cut_marks(cuts, lead),
            **({"refs": [{k: r.get(k) for k in ("k", "item", "role", "name", "n", "file", "sha256", "crop", "moved", "sheet", "from_prev") if r.get(k) is not None}
                                       for r in ([opening] if opening else []) + refs]} if refs else {})}


# ---------------------------------------------------------------- the shot's still
def _opening(sh, names=()):
    """-> (what the still shows, a warning or ""). The shot's `opens`, when it has one: one sentence for the first moment,
    before anything moves. Else the first cut's action, which is the clip's motion: a still made from it can show the
    action finished, so an action that ends somewhere else than it starts is flagged. `names`: the Library's people
    (the speakers of the shot's own lines are added here), for telling "<name> speaks" from "no one speaks"."""
    opens = " ".join(str(sh.get("opens") or "").split()).rstrip(".")
    if opens:
        return opens, ""
    c = (sh.get("cuts") or [{}])[0]
    action = " ".join(str(c.get("action") or sh.get("action") or sh.get("title") or "").split()).rstrip(".")
    m = _speaks(action, list(names) + [l.get("speaker") for l in sh.get("lines") or [] if l.get("speaker")])
    if m:  # "Kesari speaks" is heard, not seen: the still shows who the shot is of, and what else that cut shows ("..., her arms open")
        return _seen_while_speaking(m, next((l for l in sh.get("lines") or [] if not l.get("off_screen")), None)), ""  # by the line that cut takes in the clip
    if CHANGES.search(action):
        return action, (f"The frame is described by the first cut's action, \"{action}\". A still made from those words can show the action already done, "
                        "and the clip then has nowhere to go. Say how the shot opens in Edit the shot, As the shot opens: one sentence on what is seen before anything moves.")
    return action, ""


def _state_note(p, it, job):
    """The still card's line when a thing is changed in this shot (its job) and the picture chosen for it is its design,
    which shows it whole. Nothing is swapped: the version is the owner's to make and choose."""
    if not job or not STATE_CHANGE.search(job) or it.get("base"):
        return []
    v = next((x for x in it.get("versions") or [] if x["n"] == it.get("approved")), None) or {}
    if (v.get("provenance") or {}).get("recipe") not in (None, "design"):
        return []
    return [f"{it['name']} is changed in this shot ({job}), and its picture shows it whole. Make a version in that state (Library, State) and choose it for this shot (Which version)."]


def _named_not_given(p, opening, given):
    """A warning for each Library person the opening words name whose picture is not among the still's. Nobody is added
    to a shot by rule: who is in it is the owner's (Edit the shot)."""
    from . import recipes as RC  # here, not at the top: recipes asks this module for the respect line
    return [f"The opening words name {p['library'][i]['name']}, who is not among this shot's pictures, so the engine will draw its own {p['library'][i]['name']}. "
            f"Add {p['library'][i]['name']} to the shot (Edit the shot, Who is in it) or take the name out of the words." for i in RC.people_named(p, opening, skip=given)]


def _place_words(p, place, sc, words):
    """The words a close still takes its place sentence from (project.place_text): the Library item's own first when
    project.own_words_first says so (a film the Studio made; in an imported film, words the planner or the owner wrote);
    any other keeps the order it had, the film's shared words for the scene's place first, then the item's."""
    if place and PR.own_words_first(place, p):
        return " ".join(str(PR.place_text(p, place, sc.get("place"))).split())
    return " ".join(str((words.get("places") or {}).get(sc.get("place")) or (PR.full_text(p, place) if place else "")).split())


def _two_descriptions(p, place, sc, near):
    """A close still takes the first sentence of the place's words (_place_words). When the Library's words and the film's
    shared words are both there and differ, the card says which was used."""
    if not place:
        return ""
    own, shared = " ".join(PR.full_text(p, place).split()), " ".join(str(((p.get("text") or {}).get("places") or {}).get(sc.get("place")) or "").split())
    if not own or not shared or own.rstrip(".") == shared.rstrip("."):
        return ""
    where = f"the Library's (Edit {LK._name(p, place['id'])})" if PR.own_words_first(place, p) else "the film's shared words (Story, Look and places)"
    return (f"This place has two descriptions. This still takes its sentence about the place from {where}: \"{near}\" "
            "If that is not what should be behind the subject, change the first sentence there.")


def _poses(words, names, stated=None):
    """{name: "sits" | "kneels" | ""} and {name: "left" | "right"} for the people the words name (blocking.pose_of, its sides).
    `stated` ({name: side}): the sides the shot gives (Edit the shot, Side of the frame), which come before the words'."""
    poses = {n: BL.pose_of(words, n) for n in names}
    sides = {}
    for n in names:
        if (stated or {}).get(n):
            sides[n] = stated[n]
            continue
        near = BL._near(str(words or ""), n)
        if BL._LEFT.search(near) and not BL._RIGHT.search(near):
            sides[n] = "left"
        elif BL._RIGHT.search(near) and not BL._LEFT.search(near):
            sides[n] = "right"
    return poses, sides


def _stated(p, shot_id):
    """{name: left | right}: the sides of the frame the shot gives its people (continuity.stated_sides)."""
    return {p["library"][b]["name"]: side for b, side in CT.stated_sides(p, shot_id).items()}


def kept_parts(p, place, crop=None):
    """The sentence that names the parts of the place its picture shows, from the same camera (MiniMax's edit method:
    name what stays). The place's `chosen` entries in their order (one that starts with 'seen from' is the camera), or
    else its words' position clauses. With a crop (Blocking's frame), nothing: the crop shows its parts."""
    if not place:
        return ""
    base = p["library"].get(place.get("base") or "") or {}
    chosen = [" ".join(str(c).split()).rstrip(".") for c in (place.get("chosen") or base.get("chosen") or []) if str(c).strip() and not str(c).strip().lower().startswith("seen from")]
    if not chosen:
        chosen = [c for sec, c in BL._clauses(PR.full_text(p, place)) if sec]
    if crop:
        # Which parts a crop holds would come from the bands blocking.parts_of guesses from the words, never measured and
        # never shown to the owner: a guess is not written into a prompt. The crop itself shows them.
        return ""
    return f"Kept from this place, as its picture shows it, from the same camera: {'; '.join(chosen)}." if chosen else ""


def _measure_seen(p, place_id, opening, crop=None):
    """Is the place's measured thing in this frame: named in the opening words, or (with a crop) its band inside it?"""
    m = SZ.measure_of(p, place_id) if place_id else None
    if not m:
        return False
    keys = [k for k in BL._keys(m[0]) if len(k.split()) > 1] or BL._keys(m[0])
    said = " " + " ".join(BL._words_of(opening)) + " "
    if any(" " + k + " " in said for k in keys):
        return True
    if crop:
        parts = BL.parts_of(p, place_id)
        x, y, w, h = [float(v) for v in crop]
        return any(k in parts and parts[k]["x"][0] >= x and parts[k]["x"][1] <= x + w and parts[k]["y"][0] >= y and parts[k]["y"][1] <= y + h for k in keys)
    return False


_EYE_HEIGHT = re.compile(r"\b(?:standing height|eye[- ]level|eye height)\b", re.I)
ANGLE_KEPT = ("The place's picture is seen from standing height, and the still keeps it. The clip starts from the still, so it opens at that height too. "
              "For a low angle, make a turned view of the place first (Library, Turn the camera, not yet tried), or make the cut eye level (Edit the shot).")
# a sacred figure in the shot: one way to go, eye level, as the respect note says (the page review of the section 25 fixes, 2)
ANGLE_KEPT_REVERED = ("The place's picture is seen from standing height, and the still keeps it. The clip starts from the still, so it opens at that height too. "
                      "For a revered figure, make the cut eye level (Edit the shot).")
BLOCK_FIRST = ("This frame is on one part of the place, and the place's picture is its wide view: the engine keeps the whole view or redraws the place. "
               "Block this shot first (Blocking): the place is cut to this frame, and each person stands where the words put them.")


def _keeps_height(p, place, cut):
    """Is the place's picture seen from standing height while the cut asks for a low or high camera? Then a still made
    from that picture keeps its height whatever the words say (The Red Kite S02: asked for a low angle, the engine drew a
    new place)."""
    if not place or not off_level(cut):
        return False
    base = p["library"].get(place.get("base") or "") or {}
    return bool(_EYE_HEIGHT.search(str(place.get("view") or base.get("view") or "")))


def _not_partly(present, close):
    """The 'clearly in the frame' sentences, less those of anyone the close frame's line has only partly in it (The Red
    Kite S03 said both of Dadu)."""
    partly = set(re.findall(r"(?:^|\.\s)([^.]+?) is only partly in the frame", close or ""))
    # and of anyone it puts outside the frame: "the face and the rest of Mili and the Swarm are outside the frame"
    for out in re.findall(r"\bthe rest of (.+?) (?:is|are) outside the frame", close or ""):
        partly.update(n for n in re.split(r", | and ", out) if n)
    return [s for s in present if not any(s.lower().startswith(n.lower() + " is clearly in the frame") for n in partly)]


def _cap(s):
    """A name that opens a sentence: "the newborn" -> "The newborn"; "Meera" as it is."""
    s = str(s or "")
    return s[:1].upper() + s[1:]


def shown_sentence(kind, name, names=()):
    """The sentence after "Picture n " for a picture laid at its place and size on a canvas of its own (SHOWN_PERSON,
    SHOWN_THING): a name that opens a sentence has its capital; a thing reads as it does in thing_sentence."""
    if kind == "person":
        return SHOWN_PERSON.format(n=SZ.mid(name), N=_cap(name))
    return SHOWN_THING.format(n=_the(name, names))


def _frame_sentence(size, action, names):
    """ "The frame is a medium wide shot of Dadu." and then what it shows, as its own sentence (the camera apart from the action)."""
    action = str(action or "").strip()
    return f"The frame is {size}." + (f" {action[0].upper() + action[1:]}." if action else "")


def still_plan(p, shot_id, collage=False, layout=None, max_refs=STILL_MAX_PICTURES, automatic=False):
    guide = BL.automatic(p, shot_id) if automatic and layout is None else None
    if guide:
        # A run card, check and render must all see the same temporary shot.
        shot = dict(p["shots"][shot_id], blocking=guide, _automatic=True)
        p = dict(p, shots={**p["shots"], shot_id: shot}, _wide_guide=p.get("aspect") == "16:9")
        collage = True
    plan = _still_plan(p, shot_id, collage, layout, max_refs)
    if guide:
        plan["automatic"] = True
        if guide.get("contact"):
            plan["contact"]=guide["contact"]
        if guide.get("carried_props"):
            plan["carried_props"]=guide["carried_props"]
        if guide.get("overhead"):
            plan["overhead"]=guide["overhead"]
        for iid, owner in guide.get("overhead", {}).items():
            plan["prompt"] += (f" In Picture 1, {p['library'][owner]['name']} is holding the {p['library'][iid]['name']}. "
                               "Bend the carrier's elbow and raise the hand to grip the shaft at chest height.")
        # A separate prop reference supplies appearance, not its contact
        # with the cast. State the connection when the opening calls for it.
        opening = str(shot.get("opens") or shot["cuts"][0].get("action") or "")
        if (guide["size"] in ("WS", "MWS", "MS") and
                re.search(r"\b(?:under|beneath|holding|holds?)\b[^.]{0,60}\b(?:umbrella|parasol)\b", opening, re.I) and
                not re.search(r"\b(?:closed|furled|folded|mounted|fixed|patio|beach)\b", opening, re.I)):
            plan["prompt"] += (" Show the open canopy above the head of the sheltered person. "
                               "A continuous shaft connects the canopy to the handle, with the carrier's fingers visibly wrapped around it.")
    # Match the pi-H3 widescreen canvas for free compositions. Blocking and
    # painted layouts have their own fixed reference coordinates.
    if p.get("aspect") == "16:9" and (guide or not plan.get("collage")) and not plan.get("layout"):
        plan["width"], plan["height"] = max(plan["width"], plan["height"]), min(plan["width"], plan["height"])
        plan["prompt"] = plan["prompt"].replace("One film frame, vertical 9:16.", "One widescreen film frame, horizontal 16:9.", 1)
    memory = IDENTITY.words(p, shot_id, plan["inputs"])
    if memory:
        has_person = any(p["library"][iid]["kind"] == "person" for iid in IDENTITY.active(p,shot_id,plan["inputs"]))
        plan["prompt"] += (" " + memory + (" Use the character portrait for appearance only. " if has_person else " ")
                           + "Show only features visible from this camera angle. "
                           "Extend the scene to all four edges in a full-bleed frame.")
    if p.get("art_direction") and not (p["shots"][shot_id].get("prompter",{}).get("still") or {}).get("accepted"):
        from . import art_direction
        words=art_direction.guidance(p,shot_id)
        if words:
            plan["art_direction"]=words
            plan["prompt"]+=" "+words
    return plan


def _still_plan(p, shot_id, collage=False, layout=None, max_refs=STILL_MAX_PICTURES):
    """The picture a clip starts from, made from the approved Library pictures the shot uses (the place first).
    -> {prompt, inputs, width, height, finisher, step, warnings}. Raises ValueError when a picture it needs is not approved.
    `collage` (a tick on a blocked still's card, off by default): Picture 1 is Blocking's collage at full size.
    `layout` (n, a tick on a blocked still's card): Picture 1 is the shot's layout n (Draw the layout); whether it still
    fits the shot is checked by shotruns (layout_stale), which has the files."""
    sh = p["shots"][shot_id]
    if layout not in (None, "", 0):
        if collage:
            raise ValueError("Choose the collage or the layout as Picture 1, not both.")
        try:
            n = int(layout)
        except (TypeError, ValueError):
            raise ValueError(f"There is no layout {layout} for this shot.") from None
        if not next((v for v in (sh.get("layout") or {}).get("versions") or [] if v.get("n") == n), None):
            raise ValueError(f"There is no layout {n} for this shot.")
        layout = n
    else:
        layout = None
    st = LK.still_state(p, shot_id)
    if st["blocked_by"]:
        raise ValueError("Before this still can be made: " + "; ".join(st["blocked_by"]) + ".")
    bl = sh.get("blocking")
    # a blocking that holds nothing but the boxes of those who come in later (project._trim_blocking keeps them for when
    # they are in view again) places nothing in this first frame: the still is described in words
    if bl and not (bl.get("later") and not bl.get("frame") and not bl.get("boxes") and not bl.get("out")):
        return _blocked_still(p, shot_id, collage=collage, layout=layout, max_refs=max_refs)
    if layout is not None:
        raise ValueError(LAYOUT_STALE.format(n=layout))
    order = {"place": 0, "person": 1, "object": 2}
    uses = sorted([u for u in sh.get("uses") or [] if u.get("role") in order], key=lambda u: order[u["role"]])
    if not uses:
        raise ValueError("This shot has no Library pictures yet. Add the place and who is in it.")
    if isinstance(sh.get("first"), list):  # the plan says who and what is in the first frame: someone who comes in later is not in the still
        there = {PR.base_of(p, i) for i in sh["first"] if i in p["library"]}  # by character: another version of someone who is there is there too
        uses = [u for u in uses if u["role"] == "place" or PR.base_of(p, u["item"]) in there]
    first_size = LN.size_of((sh.get("cuts") or [{}])[0])
    place_id = next((u["item"] for u in uses if u["role"] == "place"), None)
    # a closer shot is made without the place's picture (see CLOSE_SIZES): the place and its light go in as words
    where, close, two = "", "", ""  # close: what fills a close frame, as the prompt says it
    detail = ""
    if first_size in CLOSE_SIZES and any(u["role"] != "place" for u in uses):
        sc, words = PR.get_scene(p, sh["scene"]), p.get("text") or {}
        pl = next((p["library"][u["item"]] for u in uses if u["role"] == "place"), None)
        lay = _place_words(p, pl, sc, words)
        if lay:
            near = _sentence(re.split(r"(?<=[.!?])\s+", lay)[0])  # the first sentence says what the place is; the rest is its far corners
            two = _two_descriptions(p, pl, sc, near)
            uses = [u for u in uses if u["role"] != "place"]
            names = lambda role: list(dict.fromkeys(p["library"][u["item"]]["name"] for u in uses[:STILL_MAX_PICTURES] if u["role"] == role))
            c0 = (sh.get("cuts") or [{}])[0]
            poses, sides = _poses(sh.get("opens") or c0.get("action") or "", names("person"), _stated(p, shot_id))
            opening = str(sh.get("opens") or c0.get("action") or "")
            close = fills(first_size, names("person"), names("object"), _subject(c0, names("person")), poses=poses, sides=sides, opening=opening)
            # A through-window two-shot has two depths. A generic portrait
            # instruction would pull the distant figure into the foreground.
            if re.search(r"\bthrough (?:the )?(?:glass|window)\b", opening, re.I) and len(names("person")) == 2:
                close = ("Separate the near subject from the much smaller distant subject through the window. "
                         "The window frame and glass visibly divide the two spaces.")
                if "bus" in str(c0.get("action") or "").lower() and "seat" in opening.lower():
                    close += " Camera inside the bus beside the seated passenger. The roadside is visible only beyond the glass."
                if "under" in opening.lower() and "umbrella" in opening.lower():
                    close += " The person outside grips the umbrella shaft in one hand."
            if first_size in ("CU", "ECU") and re.search(
                    r"^(?:close (?:on|up of) [^,.]{0,80}\b(?:shoulder|sleeve|hands?|boots?)\b|"
                    r"[^,.]{0,80}['’]s [^,.]{0,36}\b(?:hands?|boots?|shoes?)\b|"
                    r"[^.]{0,64}\bpuddle(?: water)? fills the frame\b)", opening, re.I):
                close = "Only the described detail fills the frame. " + (
                    "Show the people only as reflections." if "reflection" in opening.lower() else "Keep heads outside the crop.")
                worn = ""
                if (re.search(r"\b(?:boots|shoes)\b", opening, re.I) and
                        re.search(r"\b(?:stand|stands|step|steps|walking|worn|paving)\b", opening, re.I) and
                        not re.search(r"\b(?:empty|abandoned|unworn|discarded)\b", opening, re.I)):
                    worn = "The footwear is being worn. Two lower legs in socks enter from the top of the frame, down into the footwear. Crop just below the knees."
                angle = str(c0.get("framing") or "").partition(",")[2].strip()
                detail = " ".join(x for x in [
                    "One full-bleed film frame. Extreme close-up insert.",
                    _sentence(angle), _sentence(opening), worn, close,
                    "The background is a soft blur.",
                    look_words(p, c0),
                    _sentence(words.get("style"))] if x)
            where = " ".join(x for x in [close, PLACE_IN_WORDS, near, _sentence((words.get("lights") or {}).get(sc.get("light")))] if x)
    warnings = [two] if where and two else []
    if len(uses) > STILL_MAX_PICTURES:
        warnings.append(f"This shot uses {len(uses)} pictures; the first {STILL_MAX_PICTURES} go in (the place, then people, then objects).")
        uses = uses[:STILL_MAX_PICTURES]
    inputs, jobs = [], []
    opening = _opening(sh, person_names(p, sh))[0]  # the words the place's named parts are read from
    for n, u in enumerate(uses, 1):
        it = p["library"][u["item"]]
        if it.get("turnaround") and it.get("base") in p["library"]:
            # a three-view sheet shows its person or thing several times over, and H3-Image lays every picture over the
            # frame by its position: a still made from it would draw them all. A still takes the one picture of them alone.
            warnings.append(f"{p['library'][it['base']]['name']}'s three-view sheet is for clips made from reference pictures. "
                            f"This still uses {p['library'][it['base']]['name']}'s own picture.")
            it = p["library"][it["base"]]
        elif u["role"] == "person" and it.get("refs_plan") and (p["library"].get(it.get("base") or "") or {}).get("approved"):
            # A picture of the character IN a place brings that place in a second time, wide or close (The Red Kite S01 and
            # S04, 2026-11-19; the run notes, 2026-11-16): the character's own picture is used whenever it is approved.
            warnings.append(f"{it['name']} is a picture of {p['library'][it['base']]['name']} in the place. This still uses {p['library'][it['base']]['name']}'s own picture, "
                            "so the place comes in once, from its own picture.")
            it = p["library"][it["base"]]
        v = next((x for x in it["versions"] if x["n"] == it["approved"]), None)
        if not v:
            raise ValueError(f"Before this still can be made: {LK._name(p, it['id'])} has no approved picture.")
        inputs.append({"item": it["id"], "n": v["n"], "file": v["file"], "sha256": v["sha256"], "width": v.get("width"), "height": v.get("height")})
        if u["role"] == "person" and it.get("refs_plan") and place_id and not where:
            # said, and nothing is changed: what a composed picture is for in a wide still is the owner's to decide, from real pictures
            warnings.append(f"{LK._name(p, it['id'])} is a picture of {it['name']} in a place, and it goes in as {it['name']}'s picture. The engine can bring that whole frame with it. "
                            f"If the still comes back as that picture, choose {it['name']}'s own picture for this shot (Edit the shot).")
        if u["role"] == "place":
            jobs.append(f"Picture {n} is the place, {place_job(first_size, named_parts(p, it, opening), n)}")
            if first_size not in CLOSE_SIZES and first_size != "MWS":  # the parts it keeps, from the same camera, in a wide frame only:
                jobs.append(kept_parts(p, it))  # a closer frame asked to keep every part goes back to the wide view
        elif u["role"] == "person":
            big = scale_of(p, it) if SZ.of(p, it["id"])[1] != "set" else ""  # words of your own about its scale, when it has no size in centimetres
            jobs.append(f"Picture {n} is {SZ.mid(it['name'])}, {PERSON_KEPT} Take only the character, in the pose of this shot, lit by the place."
                        + (f" In this film {SZ.mid(it['name'])} is {big}." if big else ""))
        else:
            job = thing_job(p, shot_id, u["item"])
            jobs.append(f"Picture {n} is {_the(it['name'], person_names(p, sh))}: {THING_TAKEN}" + (f" In this shot, {job}." if job else ""))
            warnings += _state_note(p, it, job)
    cuts = sh.get("cuts") or [{}]
    c = cuts[0]
    style = _sentence((p.get("text") or {}).get("style"))
    names = {w for it in p["library"].values() for w in it["name"].split()}
    place_it = p["library"].get(place_id) if place_id else None
    level_kept = bool(place_it) and not where and _keeps_height(p, place_it, c)
    size = _framed(c, names)[0 if level_kept else 1]  # with the angle, when the plan gives one and the place's picture can be seen from it
    if detail:
        if not re.search(r"\bclose on\b",size,re.I):
            size = re.sub(r" of [^,]+", " of the following detail", size, count=1)
        jobs = [j.replace("keep the face, proportions and costume exactly", "match only the visible features and clothing") for j in jobs]
    if level_kept:
        warnings.append(ANGLE_KEPT_REVERED if LN.revered_in(p, shot_id) else ANGLE_KEPT)
    who_can = person_names(p, sh)
    action, moves = _opening(sh, who_can)
    if place_id and not where and first_size in ("MWS", "MS", "MCU") and any(u["role"] == "person" for u in uses):
        warnings.append(BLOCK_FIRST)  # nothing is blocked unasked
    # Everyone in the shot is named as being in the frame. A still whose wording left a person out, or did not say where
    # they are, came back as the empty place (2026-11-15), because the place is told to stay exactly as it is.
    present = []
    stated = CT.stated_sides(p, shot_id)  # a side Edit the shot gives, which the words do not contradict (accepted by the owner: no guess)
    for u in uses:
        if u["role"] != "person":
            continue
        who = p["library"][u["item"]]["name"]
        b = PR.base_of(p, u["item"])
        on = f", on the {stated[b]} of the frame" if b in stated and not CT.words_side(p, shot_id, b) else ""
        said = action if re.search(r"\b" + re.escape(who) + r"\b", action, re.I) or str(c.get("subject") or "").lower() == who.lower() else ""
        if not said:  # the first cut is not about them: take what they do from the first cut that is
            later = next((" ".join(str(x.get("action") or "").split()).rstrip(".") for x in cuts[1:]
                          if re.search(r"\b" + re.escape(who) + r"\b", str(x.get("action") or ""), re.I) and not _speaks(x.get("action"), who_can)), "")
            later = re.sub(r",?\s+and\s+" + _SAYS + r"\b[^,;]*$", "", later)  # what is seen of them, not that they speak: the still is before the line
            present.append(f"{_cap(who)} is clearly in the frame{on}" + (f": {_lower_first(later, names)}." if later else "."))
            said = later
        else:
            present.append(f"{_cap(who)} is clearly in the frame{on}.")
        if not on and not LN.PLACED.search(said):
            warnings.append(f"The wording does not say where {who} is in the frame. Say it in the prompt below (for example: on the doorstep, small in the frame). "
                            f"A still that leaves it out can come back without {who}.")
    # (someone of the shot who comes in later is the shot's already: only a person the shot does not list is said)
    warnings += _named_not_given(p, action, [i["item"] for i in inputs] + [u["item"] for u in sh.get("uses") or [] if u.get("item") in p["library"]])
    asks = LN.people_in_look((p.get("text") or {}).get("style")) if not present else []
    if asks:
        warnings.append(f"The film's look says \"{asks[0]}\" and nobody is in this shot. That word can add a person: reword the look (Story, Look and places) or take it out of the prompt below.")
    if moves:
        warnings.append(moves)
    warnings += LN.respect_notes(p, shot_id, first_only=True)  # advice only: a tilted frame, or a figure underfoot, in the still's cut, with a sacred figure
    warnings += CT.carry_notes(p, shot_id)  # a state carried from an earlier shot of the scene: said, so it can be ended
    warnings += [CT.side_note(p, shot_id, *x) for x in CT.side_conflicts(p, shot_id)]  # a side of the frame the words contradict
    # hard rule 10: the sacred figures in the frame (see respect_line). It stands with the sentences about the pictures,
    # before "The frame is", which the Prompter keeps as they are. A still with no sacred figure is worded as it always was.
    # It asks for a level camera unless the cut's own angle takes the camera off level, and for a readable face unless
    # the frame's own words say the face is outside it.
    respect = respect_line(p, [p["library"][u["item"]] for u in uses if u["role"] == "person"], level=not off_level(c), face=_face_in(close))
    present = _not_partly(present, close if where else "") + CT.eyeline_sentences(p, shot_id)  # where each one looks, when the shot says it
    warnings += BL.pose_notes(p, action, [u["item"] for u in uses if u["role"] == "person"], first_size, None)
    measured = place_id and not where and _measure_seen(p, place_id, action)  # a measure of something out of view only brings it in (S04's stairs)
    prompt = " ".join(x for x in ["One film frame, vertical 9:16.", " ".join(j for j in jobs if j), respect,
                                  SZ.sentence(p, [i["item"] for i in inputs], alone=not where, close=first_size in CLOSE_SIZES),
                                  SZ.place_sentence(p, place_id, [i["item"] for i in inputs]) if measured else "",
                                  _frame_sentence(size, action, names), " ".join(present), look_words(p, c), where, style] if x)
    W, H = PS.size(p, "still")
    return {"recipe": "still", "label": "The shot's still", "prompt": prompt, "inputs": inputs, "width": W, "height": H,
            "reference_lines": [j for j in jobs if j],
            **({"detail_prompt": detail} if detail else {}),
            "finisher": "as_made", "step": "frames", "engine": None, "box": None, "change": "", "new_design": False, "warnings": warnings}


SHOWN_PERSON = ("shows {n} exactly where {n} is in the frame and at the size {n} has in it: keep {n} at that place and that size, in the pose of this shot. "
                "{N} is " + PERSON_KEPT + " Only the plain background of that picture is replaced.")
SHOWN_THING = ("shows {n} exactly where it is in the frame and at the size it has in it: keep it at that place and that size, and keep its shape, material and colours. "
               "Only the plain background of that picture is replaced.")


# Blocking's collage as a composition reference (MiniMax's edit method for a layout given as Picture 1): what is taken from
# it is where everything is; its rough, pasted look is not the frame's. The figures in it are pasted cut-outs, so the people
# come in again, each as their own picture, fully preserved.
COLLAGE_FIRST = ("Picture 1 is the composition reference for this frame: take the viewpoint, the framing, and each figure's place, size and depth from it. "
                 "Its cut-out edges and pasted look are ignored. The place in Picture 1 is partially preserved: keep its materials, colours and light. "
                 "The target is one finished frame in the film's look, in the composition of Picture 1, the figures lit by the place's light, with contact shadows where they touch the ground.")


# A layout drawn by Qwen Image 2.1 (Draw the layout) as the composition reference: everything about where people are and
# how big, and what hides them, is taken from it; how it is painted is not, because its faces, costumes and the place are
# rough. They come from the other pictures.
LAYOUT_FIRST = ("Picture 1 is the composition reference for this frame: take the viewpoint, the framing, where each figure is, how big, "
                "and what hides them from it. How it is painted is ignored: the faces, costumes and the place come from the other pictures.")
# the same, when the still has no room for the place's own crop: the place's look is then taken from the layout itself
LAYOUT_FIRST_PLACE = ("Picture 1 is the composition reference for this frame: take the viewpoint, the framing, where each figure is, how big, "
                      "and what hides them from it, and the place's materials, colours and light. How its figures are painted is ignored: "
                      "the faces and costumes come from the other pictures.")
LAYOUT_STALE = "Layout {n} was drawn before the blocking or a picture in it was changed: draw a new one, or untick Paint from the layout."
PLACE_LOOK = "partially preserved: keep its materials, colours and light."
# Blocking proposes sizes for a camera at standing height; a picture of a place made by Move the camera can be low, high or close
MOVED_PLACE = ("This picture of the place was taken from a moved camera (low, high or close): the sizes Blocking proposes assume a camera at standing height. "
               "Check the preview.")


def moved_place_note(p, shot_id):
    """MOVED_PLACE when the shot's place is a view made by Move the camera; "" otherwise. For the still card and Blocking."""
    sh = p["shots"][shot_id]
    place = next((p["library"][u["item"]] for u in sh.get("uses") or [] if u.get("role") == "place" and u.get("item") in p["library"]), None)
    cam = (place or {}).get("camera")
    return MOVED_PLACE if isinstance(cam, dict) and cam.get("move") else ""


def held_by(p, words, thing, people, size=""):
    """The person in the frame whose hands the words put this thing in ("in the hands of Dadu", "in Dadu's hands"),
    or "". `people`: the names of those in the frame. A close-up of a held thing is framed on the thing, which keeps
    its own place in the frame (blocking.auto_for): no holder is read there."""
    if str(size or "").upper() in ("CU", "ECU"):
        return ""
    return BL.holder_of(str(words or ""), list(people), thing)


def thing_sentence(n, name, job="", holder="", names=(), words=""):
    """'Picture n is the red paper kite: take its shape, colours and material from it; where it is and how it lies come
    from the words.' (an attribute transfer), then, when it is in someone's hands, where the words put it in their own
    words ("It is in Meera's lap.", "It is in the hands of Dadu."), and its state. When the words hold no such phrase,
    nothing is said of where it is held: a phrase is never made up ("in Mili's hands" of a lantern in her lap)."""
    s = f"Picture {n} is {_the(name, names)}: " + THING_TAKEN
    said = BL.holding(words, [holder], name)[1] if holder else ""
    if said:
        s += f" It is {said}."
    return s + (f" In this shot, {job}." if job else "")


def _blocked_still(p, shot_id, collage=False, layout_words=False, layout=None, max_refs=STILL_MAX_PICTURES):
    """A still from a shot's blocking (ads/blocking.py): Picture 1 is the place as the shot frames it, and each character
    and thing is a picture that shows it where it stands and at the size it has. The words say what it does; the
    pictures say where and how big.
    `layout_words`: the plan for Draw the layout (layout_plan) wants this one's respect, presence, frame and style; only the
    jobs of the pictures are worded for it. `layout` (n): the still is painted from the shot's layout n as Picture 1."""
    sh = p["shots"][shot_id]
    bl = sh["blocking"]

    def approved(it):
        v = next((x for x in it["versions"] if x["n"] == it["approved"]), None)
        if not v:
            raise ValueError(f"Before this still can be made: {LK._name(p, it['id'])} has no approved picture.")
        return {"item": it["id"], "n": v["n"], "file": v["file"], "sha256": v["sha256"], "width": v.get("width"), "height": v.get("height"), "kind": it["kind"]}

    inputs, jobs, present, warnings, people, things = [], [], [], [], [], []  # people: those the frame cuts off
    left_out = [i for i in bl.get("out") or [] if i in p["library"] and i not in (bl.get("boxes") or {})]  # far larger than the frame: no box, no picture (blocking.auto)
    place = next((p["library"][u["item"]] for u in sh.get("uses") or [] if u.get("role") == "place" and u.get("item") in p["library"]), None)
    if bl.get("frame") and place:
        # The frame is a share of the place's picture as it was when the blocking was made. On a picture of another
        # shape (the place swapped for its wide view, or back) the same numbers cut a region that is then squeezed.
        r, (w, h) = BL.frame_ratio(p, shot_id), (float(bl["frame"][2]), float(bl["frame"][3]))
        if w > 1 / r + 0.005 or abs(h - min(1.0, w * r)) > 0.01:
            raise ValueError("The place's picture has changed shape since this shot's blocking was made, so the frame no longer fits it. Propose the blocking again (the still's panel, Blocking).")
        inputs.append(dict(approved(place), crop=list(bl["frame"])))
        jobs.append(f"Picture 1 is the place as this shot frames it, {PLACE_WIDE}")
        jobs.append(kept_parts(p, place, crop=bl["frame"]))
    in_frame = BL.frame_items(p, shot_id)
    boxes = bl.get("boxes") or {}
    c = (sh.get("cuts") or [{}])[0]
    action, moves = _opening(sh, person_names(p, sh))
    # A thing the words put in the hands of someone in the frame has no box: laid on a canvas of its own at the holder's
    # hands, an upright kite came back standing in the air between them (The Red Kite S04, N5). Its plain picture gives its look.
    standing = [p["library"][i]["name"] for i in in_frame if p["library"][i]["kind"] == "person" and i not in left_out]
    hands = {i: held_by(p, action, p["library"][i]["name"], standing, LN.size_of(c)) for i in in_frame if p["library"][i]["kind"] == "object"}
    held = []  # the plain pictures of held things, after the others
    composite = bool(collage and bl.get("frame") and place and not layout)
    for iid in in_frame:
        it = p["library"][iid]
        if sh.get("_automatic") and it["kind"] == "object" and iid not in boxes and iid not in left_out:
            held.append(iid)
            continue
        if sh.get("_automatic") and iid in boxes and hands.get(iid):
            hands[iid] = ""
        if hands.get(iid):
            held.append(iid)
            if boxes.get(iid):  # a box kept from before the words put it in someone's hands: the still's inputs change, and the card says why
                said = BL.holding(action, [hands[iid]], it["name"])[1] or f"held by {hands[iid]}"
                warnings.append(f"The words put {_the(it['name'], standing)} {said}, so its box in this shot's blocking is not used: the box is kept in the blocking, "
                                f"and the plain picture of {_the(it['name'], standing)} goes in.")
            continue
        box = boxes.get(iid)
        if not box:  # another version of the same character or thing was chosen for the shot since: it stands where that one stood
            box = next((b for k, b in boxes.items() if k not in in_frame and k in p["library"] and PR.base_of(p, k) == PR.base_of(p, iid)), None)
        if not box and iid in left_out:
            continue  # said once, below, in the blocking's own words
        if not box:
            warnings.append(f"{it['name']} has no box in this shot's blocking, so no picture of {it['name']} goes in. Propose the blocking again (the still's panel, Blocking).")
            continue
        if not composite and len(inputs) >= STILL_MAX_PICTURES:
            warnings.append(f"The engine takes {STILL_MAX_PICTURES} pictures; {it['name']} is left to the words.")
            continue
        inputs.append(dict(approved(it), box={k: box[k] for k in ("x", "y", "h")}))
        if it["kind"] == "person":
            jobs.append(f"Picture {len(inputs)} " + shown_sentence("person", it["name"]))
            present.append(f"{_cap(it['name'])} is very small in this frame, {BL.where(box)}." if box["h"] < BL.SMALLEST else f"{_cap(it['name'])} is clearly in the frame.")
            if box["h"] > 1:
                people.append(it["name"])
        else:
            job = thing_job(p, shot_id, iid) or thing_job(p, shot_id, next((u["item"] for u in sh.get("uses") or [] if PR.base_of(p, u.get("item") or "") == PR.base_of(p, iid)), ""))
            jobs.append(f"Picture {len(inputs)} " + shown_sentence("object", it["name"], person_names(p, sh)) + (f" In this shot, {job}." if job else ""))
            warnings += _state_note(p, it, job)
            things.append(it["name"])
        if box["h"] < BL.SMALLEST:
            warnings.append(f"{it['name']} would be only a few pixels high in this frame, too small for the engine to read: {it['name']} is shown at the smallest size a picture can carry, a little bigger than true.")
        if box.get("guess"):
            warnings.append(f"{it['name']} is placed at a guessed size. Set the real size (Library, Sizes), then propose the blocking again.")
    for iid in held:
        it = p["library"][iid]
        if composite and sum(i.get("kind") != "object" or not i.get("box") for i in inputs) >= max_refs:
            warnings.append(f"{it['name']} is described in the prompt. The collage and identity references fill all {max_refs} inputs.")
            continue
        if not composite and len(inputs) >= STILL_MAX_PICTURES:
            warnings.append(f"The engine takes {STILL_MAX_PICTURES} pictures; {it['name']} is left to the words.")
            continue
        inputs.append(approved(it))
        job = thing_job(p, shot_id, iid) or thing_job(p, shot_id, next((u["item"] for u in sh.get("uses") or [] if PR.base_of(p, u.get("item") or "") == PR.base_of(p, iid)), ""))
        jobs.append(thing_sentence(len(inputs), it["name"], job, hands[iid], person_names(p, sh), action))
        warnings += _state_note(p, it, job)
        things.append(it["name"])
    if not inputs:
        raise ValueError("This shot's blocking has nothing in it. Propose it again, or remove it.")
    names = {w for it in p["library"].values() for w in it["name"].split()}
    level_kept = bool(bl.get("frame") and place) and _keeps_height(p, place, c)
    size = _framed(c, names)[0 if level_kept else 1]  # with the angle, when the plan gives one and the place's crop can be seen from it
    if level_kept:
        warnings.append(ANGLE_KEPT_REVERED if LN.revered_in(p, shot_id) else ANGLE_KEPT)
    if moves:
        warnings.append(moves)
    warnings += _named_not_given(p, action, [i["item"] for i in inputs] + [u["item"] for u in sh.get("uses") or [] if u.get("item") in p["library"]])
    made_for, now = str(bl.get("size") or "").upper(), LN.size_of(c)
    if made_for in SIZE_PHRASE and now and made_for != now:  # the boxes and the frame were worked out for another framing
        warnings.append(f"This blocking was made for {SIZE_PHRASE[made_for]} and the first cut is now {SIZE_PHRASE[now]}. Propose the blocking again, or check its preview.")
    warnings += BL.notes(p, shot_id)  # whoever is far larger than this frame has no picture in it: the run card says so
    # someone the words seat or kneel whose picture shows them standing; a seat at the far edge of the place in a close frame
    warnings += BL.pose_notes(p, action, [i["item"] for i in inputs], LN.size_of(c), place["id"] if place else None)
    warnings += LN.respect_notes(p, shot_id, first_only=True)  # advice only: a tilted frame, or a figure underfoot, in the still's cut, with a sacred figure
    warnings += CT.carry_notes(p, shot_id)  # a state carried from an earlier shot of the scene: said, so it can be ended
    warnings += [CT.side_note(p, shot_id, *x) for x in CT.side_conflicts(p, shot_id)]  # a side of the frame the words contradict
    holders = [p["library"][i]["name"] for i in left_out if p["library"][i]["kind"] == "person"]  # only their hand comes into the frame
    # a figure the frame cuts off is also said in words: which part of them the frame holds, and what is outside it
    poses, sides = _poses(action, people + holders, _stated(p, shot_id))
    close = fills(LN.size_of(c), people + holders, things, _subject(c, people + holders), poses=poses, sides=sides, opening=action) if (people or holders) and LN.size_of(c) in CLOSE_SIZES else ""
    present = _not_partly(present, close) + CT.eyeline_sentences(p, shot_id)  # where each one looks, when the shot says it
    respect = respect_line(p, [p["library"][i] for i in in_frame if p["library"][i]["kind"] == "person" and i not in left_out],
                           level=not off_level(c), face=_face_in(close))  # hard rule 10 (see respect_line)
    where = ""
    if not (bl.get("frame") and place):  # a close frame has no place picture: the place and its light are in words
        sc, words = PR.get_scene(p, sh["scene"]), p.get("text") or {}
        lay = _place_words(p, place, sc, words)
        if lay:
            two = _two_descriptions(p, place, sc, _sentence(re.split(r"(?<=[.!?])\s+", lay)[0]))
            if two:
                warnings.append(two)
            where = " ".join(x for x in ["The ground, and what is behind out of focus, belong to this place:", _sentence(re.split(r"(?<=[.!?])\s+", lay)[0]),
                                         _sentence((words.get("lights") or {}).get(sc.get("light")))] if x)
    W, H = PS.size(p, "still")
    moved = moved_place_note(p, shot_id)
    if moved:
        warnings.append(moved)
    if layout_words:
        return {"inputs": inputs, "present": present, "respect": respect, "frame": _frame_sentence(size, action, names), "close": close, "where": where,
                "style": _sentence((p.get("text") or {}).get("style")), "warnings": warnings, "place": place, "blocking": bl, "action": action, "hands": hands}
    if layout is not None:
        return _painted_from_layout(p, shot_id, layout, inputs, hands, action, respect, size, names, close, present, where, warnings, place, max_refs)
    use_collage = bool(collage) and bool(bl.get("frame") and place)
    if collage and not use_collage:
        warnings.append("A collage needs the place's picture cut to this frame: this blocking has no frame, so the still is made as usual.")
    if use_collage:
        # Blocking's collage at full size is Picture 1 (blocking.render), then each person's own picture: everyone's place in
        # pixels, their face and costume from their own picture. The recorded inputs are the same items as without it.
        # A held thing goes in after them as its plain picture (blocking.render, in this same order).
        jobs = [COLLAGE_FIRST]
        shown = [i for i in inputs if i.get("kind") == "person" and i.get("box")]
        jobs += [f"Picture {k} is {SZ.mid(p['library'][i['item']]['name'])}, {PERSON_KEPT}" for k, i in enumerate(shown, 2)]
        for k, i in enumerate([i for i in inputs if i.get("kind") == "object" and not i.get("box")], 2 + len(shown)):
            jobs.append(thing_sentence(k, p["library"][i["item"]]["name"], thing_job(p, shot_id, i["item"]), hands.get(i["item"], ""), person_names(p, sh), action))
    prompt = " ".join(x for x in ["One film frame, vertical 9:16.", " ".join(j for j in jobs if j), respect,
                                  SZ.sentence(p, [i["item"] for i in inputs], alone=False, close=LN.size_of(c) in CLOSE_SIZES),
                                  _frame_sentence(size, action, names), close, " ".join(present), look_words(p, (sh.get("cuts") or [{}])[0]), where,
                                  _sentence((p.get("text") or {}).get("style"))] if x)
    out = {"recipe": "still", "label": "The shot's still, blocked", "prompt": prompt, "inputs": inputs, "width": W, "height": H, "finisher": "as_made", "step": "frames",
           "reference_lines": [j for j in jobs if j],
           "engine": None, "box": None, "change": "", "new_design": False, "warnings": warnings, "blocking": bl}
    if use_collage:
        out["collage"] = True
    return out


def _painted_from_layout(p, shot_id, n, inputs, hands, action, respect, size, names, close, present, where, warnings, place, max_refs):
    """A blocked still painted from the shot's layout n: Picture 1 is the layout (where everyone is, how big), then each
    boxed person's own picture (face and costume), each boxed thing's, the place's crop (its look), and held things.
    At most `max_refs` pictures: held things go first, then the place's crop, then boxed things; people are never left out."""
    sh = p["shots"][shot_id]
    v = next(x for x in (sh.get("layout") or {}).get("versions") or [] if x.get("n") == n)
    if not (sh["blocking"].get("frame") and place):
        raise ValueError(LAYOUT_STALE.format(n=n))
    persons = [i for i in inputs if i.get("kind") == "person" and i.get("box")]
    things = [i for i in inputs if i.get("kind") == "object" and i.get("box")]
    crop = [i for i in inputs if i.get("crop")]
    held = [i for i in inputs if i.get("kind") == "object" and not i.get("box") and not i.get("crop")]
    if 1 + len(persons) > max_refs:
        raise ValueError(f"Too many people for one still: {max_refs} pictures at most.")
    lib = p["library"]
    count = lambda: 1 + len(persons) + len(things) + len(crop) + len(held)
    while count() > max_refs and held:
        i = held.pop()
        warnings.append(f"{lib[i['item']]['name']} is left out: {max_refs} pictures at most.")
    if count() > max_refs and crop:
        crop = []
        warnings.append(f"The place goes in through the layout only: {max_refs} pictures at most.")
    while count() > max_refs and things:
        i = things.pop()
        warnings.append(f"{lib[i['item']]['name']} is left out: {max_refs} pictures at most.")
    jobs, kept = [LAYOUT_FIRST if crop else LAYOUT_FIRST_PLACE], []
    for i in persons + things + crop + held:
        k = len(kept) + 2
        if i in persons:
            jobs.append(f"Picture {k} is {SZ.mid(lib[i['item']]['name'])}, {PERSON_KEPT}")
        elif i in crop:
            jobs.append(f"Picture {k} is the place, {PLACE_LOOK}")
        else:
            jobs.append(thing_sentence(k, lib[i["item"]]["name"], thing_job(p, shot_id, i["item"]), hands.get(i["item"], "") if i in held else "", person_names(p, sh), action))
        kept.append(i)
    prompt = " ".join(x for x in ["One film frame, vertical 9:16.", " ".join(jobs), respect,
                                  SZ.sentence(p, [i["item"] for i in kept], alone=False, close=size in CLOSE_SIZES),
                                  _frame_sentence(size, action, names), close, " ".join(present), look_words(p, (sh.get("cuts") or [{}])[0]), where,
                                  _sentence((p.get("text") or {}).get("style"))] if x)
    W, H = PS.size(p, "still")
    labels = [f"Layout {n} (composition reference)"] + [LK._name(p, i["item"]) + (" (the place, its look)" if i.get("crop") else "") for i in kept]
    return {"recipe": "still", "label": "The shot's still, painted from a layout", "prompt": prompt, "inputs": kept, "width": W, "height": H, "finisher": "as_made",
            "step": "frames", "engine": None, "box": None, "change": "", "new_design": False, "warnings": warnings, "blocking": sh["blocking"],
            "layout": {"n": n, "file": v["file"], "sha256": v["sha256"]}, "pictures": labels}


LAYOUT_ENGINE = "qwen_image_2_1"
LAYOUT_MAX = 4  # the place, then up to three people


# L1 (The Red Kite S02, 2026-11-20): "Dadu's white head and shoulders are just rising above the waist-high wall" was drawn
# as a whole figure sized by his box, small and far off. The part of a figure the words show, and its share of a
# standing figure's height (a head is about a seventh of it; head and shoulders about a quarter to a third).
_SEEN_PARTS = ((re.compile(r"\bhead and shoulders\b", re.I), "the head and shoulders", 0.3),
               (re.compile(r"\bhead and chest\b|\bfrom the chest up\b", re.I), "the head and chest", 0.4),
               (re.compile(r"\bfrom the waist up\b|\bupper body\b", re.I), "the upper body", 0.5),
               (re.compile(r"\b(?:only|just) (?:his|her|their|the) head\b|\bhead (?:peeks|peeking|pokes|poking|appears)\b", re.I), "the head", 0.15))
_HALF_HIDDEN = re.compile(r"\b(?:ris(?:e|es|ing)|climb(?:s|ing)?|peek(?:s|ing)?|peer(?:s|ing)?|emerg(?:e|es|ing)|hidden|half[- ]hidden)\b", re.I)
_HIDER = re.compile(r"\b(?:above|over|behind|beyond)\s+(the\s+[^,.;]+?)(?=\s+(?:from|with|as|while|and|to|at)\b|[,.;]|$)", re.I)


def partly_seen(words, name):
    """-> (the part in view, its share of a standing figure, what hides the rest) when this one's own words show only
    part of them behind or above something ("Dadu's head and shoulders are rising above the waist-high wall"), else None.
    Nothing is guessed: no part named, or nothing named that hides the rest, gives None."""
    text = str(words or "")
    bare = re.sub(r"^(the|a|an)\s+", "", str(name).lower())
    hit = [m for m in re.finditer(r"\b" + re.escape(bare) + r"\b", text, re.I)]
    if not hit:
        return None
    own = re.split(r"(?<=[.;!?])\s+", text[hit[0].start():])[0]  # from the name to the end of its sentence
    seen = next(((label, share) for rx, label, share in _SEEN_PARTS if rx.search(own)), None)
    hider = _HIDER.search(own)
    if not seen or not hider or not (_HALF_HIDDEN.search(own) or "only" in own.lower()):
        return None
    return seen[0], seen[1], " ".join(hider.group(1).split())


def layout_plan(p, shot_id):
    """Draw the layout: a rough picture that puts each boxed person in the place, from the blocking's frame and boxes
    (Qwen Image 2.1 + Fun ControlNet). Image 1 is the place as the frame cuts it, then each boxed person's own picture.
    Things are neither drawn nor blanked. Raises ValueError with a plain sentence when it cannot be drawn."""
    sh = p["shots"][shot_id]
    bl = sh.get("blocking")
    if not bl or (bl.get("later") and not bl.get("frame") and not bl.get("boxes")):
        raise ValueError("Block this shot first: the layout is drawn from the blocking's frame and boxes.")
    place = next((p["library"][u["item"]] for u in sh.get("uses") or [] if u.get("role") == "place" and u.get("item") in p["library"]), None)
    if not bl.get("frame") or not place:
        raise ValueError("This frame is close and the place goes in as words, so there are no lines to draw from. Make the still from its words.")
    st = LK.still_state(p, shot_id)
    if st["blocked_by"]:
        raise ValueError("Before this still can be made: " + "; ".join(st["blocked_by"]) + ".")
    b = _blocked_still(p, shot_id, layout_words=True)
    persons = [i for i in b["inputs"] if i.get("kind") == "person" and i.get("box")]
    if not persons:
        raise ValueError("Nobody in this frame has a box: the layout places people in the place. Give them boxes in Blocking.")
    warnings = list(b["warnings"])
    lib = p["library"]
    for i in persons[LAYOUT_MAX - 1:]:
        warnings.append(f"{lib[i['item']]['name']} is left out of the layout: {LAYOUT_MAX} pictures at most.")
    persons = persons[:LAYOUT_MAX - 1]
    for i in b["inputs"]:
        if i.get("kind") == "object" and i.get("box"):
            warnings.append(f"{lib[i['item']]['name']} has a box but is not drawn in the layout: the still brings it in from its own picture.")
    crop = next(i for i in b["inputs"] if i.get("crop"))
    W, H = PS.layout_size(p)
    sw, shh = PS.size(p, "still")
    size = LN.size_of((sh.get("cuts") or [{}])[0])
    sc = PR.get_scene(p, sh["scene"])
    light = " ".join(str(((p.get("text") or {}).get("lights") or {}).get(sc.get("light") or place.get("light")) or "").split()).rstrip(".")
    where_in = place["name"].split(",")[0].strip()
    opening = (f"{_cap(SIZE_PHRASE[size])} in {where_in}" if size in SIZE_PHRASE else f"A frame in {where_in}") + (f", {light[:1].lower() + light[1:]}." if light else ".")
    c0 = (sh.get("cuts") or [{}])[0]
    words = " ".join(x for x in [str(sh.get("opens") or ""), str(c0.get("action") or "")] if x)
    jobs = ["Image 1 is the place as the frame sees it."]
    for k, i in enumerate(persons, 2):
        nm = lib[i["item"]]["name"]
        part = partly_seen(words, nm)
        if part:  # L1: a figure the words half hide is sized by the part in view, and what hides the rest is said
            seen, share, hider = part
            jobs.append(f"Image {k} is {SZ.mid(nm)}. Only {seen} of {SZ.mid(nm)} {'are' if ' and ' in seen else 'is'} in view, {BL.where(i['box'])}: "
                        f"the rest of {SZ.mid(nm)} is hidden by {hider}. The part in view is about {max(1, round(100 * max(BL.SMALLEST, i['box']['h']) * share))}% of the frame's height.")
        else:
            jobs.append(f"Image {k} is {SZ.mid(nm)}. {_cap(nm)} is {BL.where(i['box'])}, about {max(1, round(100 * max(BL.SMALLEST, i['box']['h'])))}% of the frame's height.")
    prompt = " ".join(x for x in [f"One film frame, {PS.shape_words(sw, shh)} ({W} x {H}).", opening, " ".join(jobs), b["frame"], " ".join(b["present"]),
                                  b["respect"], b["style"]] if x)
    return {"recipe": "layout", "label": "Draw the layout", "engine": LAYOUT_ENGINE, "finisher": "as_made", "step": "layout", "inputs": [crop] + persons,
            "width": int(W), "height": int(H), "prompt": " ".join(prompt.split()), "control": {"kind": "canny", "blank": [i["item"] for i in persons]},
            "blocking": bl, "blocking_key": PR.blocking_key(p, shot_id), "warnings": warnings, "box": None, "change": "", "new_design": False}
