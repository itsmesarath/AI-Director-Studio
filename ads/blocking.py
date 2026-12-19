"""Blocking: a still is shown to the engine, not only described.

H3-Image lays every picture it is given over the frame, position for position (ComfyUI's model code; plan section
19). So a place's wide picture comes back as its own wide view, a standing figure comes back standing, and sizes said
in words are mostly ignored. Blocking turns that to use:

- the frame is a rectangle on the place's own picture, the film's shape; the crop, enlarged, is Picture 1. A closer
  shot then stays in the real place.
- each character and thing in the first frame is a box in that frame: where it is and how tall. Its own picture is cut
  to the figure, scaled to the box and set on a plain canvas the size of the frame. Sizes come from the sizes module,
  so a firefly beside a child is a ninth of a leaf and a lantern the size of a head, by arithmetic.

A shot's blocking is proposed by rule (auto) from the first cut's size and words, then yours to change. It is used only
for a shot that has one. Tested on the real engine 2026-11-16: a crop of the place, a child on a stepping stone at the
right size, a leaf the size of the leaves round it.
"""
import os
import re

from . import lint as LN
from . import picsize as PS
from . import project as PR
from . import sizes as SZ

# how much of the frame's height the tallest standing person takes, by shot size (more than 1: the frame cuts them off)
SHARE = {"EWS": 0.14, "WS": 0.30, "MWS": 0.55, "MS": 1.6, "MCU": 2.4, "CU": 4.0, "ECU": 7.0}
# how much of the place's picture the frame takes (its width and its height alike); a close-up has no place picture
CROP = {"EWS": 1.0, "WS": 1.0, "MWS": 0.8, "MS": 0.5, "MCU": 0.38}
# The frame cut to the shot's size (The Red Kite S02, N4: a medium wide shot of Dadu came back wide with him small, from a
# crop of 80 per cent of the place's picture). How tall the cut's subject is in the place's own picture is worked out by
# perspective: in a picture seen from standing height the horizon is a little above its middle, and anyone standing on the
# floor is as tall in it as their feet are below the horizon, times their height over the camera's. Their feet are at the
# near edge of the part of the place the words put them at (parts_of, a guess). The frame is then cut so that they are
# this share of its height. Every number here is a guess, shown in the preview and kept only by the owner's press.
# Checked against the Red Kite's rooftop picture (2026-11-19): its horizon is at 0.45, the steps of the stair opening end
# at about 0.69 and the foot of the far parapet at about 0.56, where the middle and far-edge bands put them (0.70, 0.58).
TARGET = {"MWS": 0.75, "MS": 1.7}  # the whole figure, three quarters of the frame; cut at the waist
# A medium close-up is not cut this way: someone standing is at most (1 - HORIZON) x their height / EYE_CM of a standing
# height picture (about 0.6 for an adult), and at the chest (2.4 frames) that is a frame under MIN_CROP for anyone. It keeps
# CROP and SHARE.
EYE_CM = 155.0  # a camera at standing height: an adult's eye, in centimetres
HORIZON = 0.45  # where the horizon is in a picture seen from standing height, as a share of its height from the top
MIN_CROP = 0.30  # the smallest frame proposed, as a share of the place's picture
_STANDING_VIEW = re.compile(r"\b(?:standing height|eye[- ]level|eye height)\b", re.I)
_SIZE_WORDS = {"MWS": "a medium wide shot", "MS": "a medium shot", "MCU": "a medium close-up"}
# with nobody standing in the frame: the biggest thing's length as a share of the frame's width
FILL = {"ECU": 1.3, "CU": 0.7, "MCU": 0.5, "MS": 0.35, "MWS": 0.22, "WS": 0.12, "EWS": 0.06}
# a side of the frame, not a left foot or a right hand
_SIDE = r"\b(?:on|to|at|from|in|into) (?:the |its |frame |screen )?{0}\b|\b(?:frame|screen|camera)[- ]{0}\b|\b{0}(?:[- ]hand)? (?:of|side|edge|third|half)\b"
_LEFT, _RIGHT, _MID = re.compile(_SIDE.format("left"), re.I), re.compile(_SIDE.format("right"), re.I), re.compile(r"\b(centre|center|middle of the frame)\b", re.I)
_HELD = re.compile(r"\b(hold(?:s|ing)?|carr(?:y|ies|ying)|in (?:her|his|their) (?:hand|hands|lap|arms)|swing(?:s|ing)?)\b", re.I)
_FEET = re.compile(r"\b(foot|feet|toes?|ankles?|anklets?|shoes?|sandals?|steps? (?:down|onto|on|over))\b", re.I)
_LOW = re.compile(r"\blow\b|near the ground|just above the (?:ground|leaves|grass|water|floor)", re.I)
_AIR = re.compile(r"\b(hover(?:s|ing)?|fl(?:y|ies|ying)|float(?:s|ing)?)\b", re.I)


# Under this share of the frame's height a figure is a few pixels, and the engine cannot tell what it is: a firefly at
# its true size in a wide shot came back as a second child, and left to words alone as an invented creature. So nothing
# is drawn smaller than this, and the run card says so.
SMALLEST = 0.035
# And nothing is boxed taller than this many frames. A close-up of a ring in someone's hand put the holder at 58 frames
# tall: no dialog could save it, and enlarging a whole figure that far is a blur of one fingertip. Whoever would be
# taller gets no box: their picture stays out and the words bring them in (`out` on the blocking, and notes()).
TALLEST = 9.0
LOWEST = 9.0  # how far down a box's lower edge may be, in frames


def where(box):
    """Where a box is in the frame, in words."""
    across = "left" if box["x"] < 0.38 else "right" if box["x"] > 0.62 else ""
    mid = box["y"] - box["h"] / 2
    down = "upper" if mid < 0.4 else "lower" if mid > 0.7 else ""
    if down:
        return f"in the {down} {across or 'middle'} of the frame"
    return f"on the {across} of the frame" if across else "in the middle of the frame"


def frame_ratio(p, shot_id):
    """How many times wider than the film's own shape the shot's place picture is: 1 for an ordinary place picture, 3 for
    a place's wide view, under 1 for a picture that is narrower than the film (an upload). The frame is always the film's
    shape: on a wider picture it takes that much less of the width, on a narrower one that much less of the height."""
    sh = p["shots"][shot_id]
    return ratio_of(p, next((u["item"] for u in sh.get("uses") or [] if u.get("role") == "place"), None))


def ratio_of(p, place_id):
    """frame_ratio for a place's picture by its Library id: a shot's place, or the place of a composed picture."""
    place = p["library"].get(place_id) if place_id else None
    v = next((x for x in (place or {}).get("versions") or [] if x["n"] == place.get("approved")), None) if place else None
    if not v or not v.get("width") or not v.get("height"):
        return 1.0
    W, H = PS.size(p, "still")
    if p.get("_wide_guide"):
        W, H = max(W, H), min(W, H)
    r = (v["width"] / v["height"]) / (W / H)
    # Within two per cent it is the film's shape. Anything up to 1.2 times was once called the film's shape too, and a
    # 2:3 place picture was then squeezed by 14 per cent in every blocked still.
    return 1.0 if abs(r - 1.0) <= 0.02 else round(r, 4)


def frame_items(p, shot_id):
    """The characters and things in view when the shot starts, each as the item whose own picture shows it alone
    (a picture of a character IN a place gives way to the character's own, and so does a three-view sheet)."""
    sh = p["shots"][shot_id]
    uses = [u for u in sh.get("uses") or [] if u.get("role") in ("person", "object") and u.get("item") in p["library"]]
    if isinstance(sh.get("first"), list):
        there = {PR.base_of(p, i) for i in sh["first"] if i in p["library"]}
        uses = [u for u in uses if PR.base_of(p, u["item"]) in there]
    out = []
    for u in uses:
        it = p["library"][u["item"]]
        if (it.get("refs_plan") or it.get("turnaround")) and it.get("base") in p["library"]:
            it = p["library"][it["base"]]
        if it["id"] not in out:
            out.append(it["id"])
    return out


# a clause that goes on about the one named just before it: "Meera, seated on the parapet at the left of centre",
# "Dadu, who kneels at the right"
_GOES_ON = re.compile(r"^\s*(?:who\b|seated\b|sitting\b|kneeling\b|(?:at|on|to|in) the (?:far |near )?(?:left|right|centre|center|middle)\b)", re.I)
_SITS = re.compile(r"\b(?:sits|sitting|seated|perched)\b", re.I)
_KNEELS = re.compile(r"\b(?:kneels|kneeling|knelt|crouch(?:es|ing)?|squat(?:s|ting)?)\b", re.I)
SEAT_CM = 45.0  # a seat's height, for someone sitting: a low wall, a step, a bench (a guess, on the person's own scale)
KNEEL_SHARE, SIT_SHARE = 0.70, 0.72  # how much of their standing height someone kneeling or sitting takes


def _near(text, name):
    """The words of the first cut that are about this one: the clause that names them, and the clauses right after it
    that go on about them ("Meera, seated on the parapet at the left of centre"; "Dadu, who kneels at the right")."""
    bare = re.sub(r"^(the|a|an)\s+", "", name.lower())
    clauses = re.split(r"[,;]| and | while ", text)
    for n, clause in enumerate(clauses):
        if re.search(r"\b" + re.escape(bare) + r"\b", clause, re.I):
            span = [clause]
            for more in clauses[n + 1:]:
                if not _GOES_ON.match(more):
                    break
                span.append(more)
            return ",".join(span)
    return ""


def pose_of(text, name):
    """How the words have this one at the start: "sits", "kneels" or "" (standing, or not said). Only the words after
    their name are read: in "Kesari kneels beside the bed where Anjana sits", Anjana sits."""
    near = _near(str(text or ""), name)
    bare = re.sub(r"^(the|a|an)\s+", "", name.lower())
    m = re.search(r"\b" + re.escape(bare) + r"\b", near, re.I)
    after = near[m.end():] if m else near
    k, s_ = _KNEELS.search(after), _SITS.search(after)
    if k and (not s_ or k.start() < s_.start()):
        return "kneels"
    return "sits" if s_ else ""


_IN_OWN = r"(?:(?:right|left|both|two|cupped|open) )?(?:hand|hands|lap|arms)"
_IN_PRONOUN = re.compile(r"\bin (?:her|his|their) (" + _IN_OWN + r")\b", re.I)


def holding(text, names, thing=""):
    """Whose hands (or lap, or arms) a thing is in, and the words that say so -> (name, phrase) or ("", "").
    By name: "in the hands of Dadu", "in Dadu's hands", "in Meera's lap", "held by Dadu"; the phrase is those words.
    With `thing`, also "the red paper kite in her lap", "the glue pot in his hand": the one named last before the thing
    holds it (The Red Kite S03: "Meera sits on the parapet ... with the red paper kite in her lap"), and the phrase is
    "in Meera's lap". The words are read, never guessed: no name before the thing is no holder."""
    text = str(text or "")
    near = _near(text, thing) if thing else ""
    for n in names:
        e = re.escape(n)
        m = re.search(r"\bin the hands? of " + e + r"\b|\bin " + e + r"['’]s " + _IN_OWN + r"\b|\bheld by " + e + r"\b", near or text, re.I)
        if m:
            return n, m.group(0)
    if not thing:
        return "", ""
    bare = re.sub(r"^(the|a|an)\s+", "", str(thing).lower())
    at = re.search(r"\b" + re.escape(bare) + r"\b", text, re.I)
    if not at:
        return "", ""
    m = _IN_PRONOUN.match(re.sub(r"^[\s,]+", "", text[at.end():]))  # right after the thing: "the kite in her lap", never "... with his chin in his hands"
    if not m:
        return "", ""
    before = text[:at.start()]
    last = max(((mm.start(), n) for n in names for mm in re.finditer(r"\b" + re.escape(n) + r"\b", before, re.I)), default=None)
    if not last:
        return "", ""
    return last[1], f"in {last[1]}'s {m.group(1).lower()}"


def holder_of(text, names, thing=""):
    """Whose hands a thing is in, by the words (holding) -> the name or ""."""
    return holding(text, names, thing)[0]


def standing_picture(p, item_id):
    """Does this one's picture show them standing? Their sheet and the words of this version are read; a version made
    sitting or kneeling ("sitting on a low wall, knees bent") says so."""
    it = p["library"].get(item_id) or {}
    base = p["library"].get(it.get("base") or "") or {}
    said = " ".join(str(x or "") for x in (it.get("differs"), it.get("sheet") if not it.get("base") else "", (it.get("refs_plan") or {}).get("change")))
    if _SITS.search(said) or _KNEELS.search(said):
        return False
    return True


_STANDS = re.compile(r"\b(?:stands|standing|stood)\b", re.I)
# words after which a pose belongs to someone else: "the old man who sits beside her", "as he sits on the roof floor"
_THEIRS = r"\b(?:who|whom|whose|which|while|as (?:he|she|they|it))\b"


def pose_in(text, others=()):
    """How one person's own words have them, read whole: "kneels", "sits" or "". A composed picture's action belongs to
    one person, so a pose said behind a pronoun in a later sentence is theirs ("Meera is at ... She kneels upright").
    A pose said of someone else in those words is not ("her eyes on the old man who sits beside her", "as he sits",
    a pose right after `others`' names), and the first pose said wins, standing too ("Meera stands ..., Dadu sits")."""
    foreign = re.compile(_THEIRS + "".join(r"|\b" + re.escape(re.sub(r"^(?:the|a|an)\s+", "", str(o), flags=re.I)) + r"\b" for o in others if str(o).strip()), re.I)
    for part in re.split(r"[.;!?]", str(text or "")):
        hits = sorted((m.start(), w) for rx, w in ((_STANDS, ""), (_KNEELS, "kneels"), (_SITS, "sits")) for m in rx.finditer(part))
        for at, w in hits:
            if foreign.search(part[:at]):
                break  # what follows in this sentence is said of someone else
            return w
    return ""


def pose_notes(p, words, ids, size, place_id=None, own=None):
    """What a card says when the words seat or kneel someone whose picture shows them standing, and when the seat the
    words name is at the far edge of the place's picture in a close frame. Nothing is swapped: the version is the owner's."""
    out = []
    for i in ids:
        it = p["library"].get(i) or {}
        if it.get("kind") != "person":
            continue
        n, pose = it["name"], pose_of(words, it["name"])
        if not pose and (own or {}).get(i):  # a composed picture's action belongs to one person: all of it is read ("Meera is at ... She sits")
            pose = pose_in(own[i], [p["library"][j]["name"] for j in ids if j != i and (p["library"].get(j) or {}).get("kind") == "person"])
        if pose and standing_picture(p, i):
            what = ("a sitting version (Library, Variant: 'sitting on a low wall, knees bent, hands in the lap')" if pose == "sits"
                    else "a kneeling version (Library, Variant: 'kneeling upright, both knees on the ground')")
            out.append(f"{n} {pose} in this frame, and {n}'s picture shows {n} standing. The engine gives a standing figure back standing, and whole. "
                       f"Make {what} and choose it for this shot (Which version).")
        if pose == "sits" and place_id and str(size or "").upper() in ("MWS", "MS", "MCU", "CU"):
            seat, band = named_part(p, place_id, _near(words, n))
            if seat and band["y"] in (BANDS["far_edge"], BANDS["far"]):
                out.append(f"The {seat} in the place's picture is at its far edge. At this size, someone sitting on it would be small and far off. "
                           "Seat them on a nearer part, or make the first cut wider.")
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- where the parts of a place are in its picture
# A place's picture is seen "from the back of the roof, looking toward the town": its foreground is the bottom of the
# picture, its far side is about the middle, and its sky is the top. These bands are guesses from the words, never
# measured from the picture: a frame moved by them is proposed, and the preview shows it before anything is kept.
BANDS = {"foreground": (0.62, 1.0), "middle": (0.42, 0.70), "far_edge": (0.40, 0.58), "far": (0.0, 0.50)}
_SECTION = re.compile(r"^\s*(foreground|near|middle(?: ground)?|far(?: ground)?|background)\s*:\s*", re.I)
_FAR_EDGE = re.compile(r"\b(?:the )?far (?:side|edge|end)\b|\balong the far\b", re.I)
_BEYOND = re.compile(r"\bbeyond\b", re.I)
_PLACE_LEFT, _PLACE_RIGHT = re.compile(r"\b(?:on|to|at) the left\b|\bleft[- ]hand\b", re.I), re.compile(r"\b(?:on|to|at) the right\b|\bright[- ]hand\b", re.I)
# words that say where, how big or what colour: never the name of a part
_NOT_PART = set("""a an the and or of on in at to by with from into onto over under above below behind beside between across along beyond toward towards
its their his her one two three four some each every this that these those is are stands stand lies lie sits sit hangs hang crosses cross drops edges edge
left right middle centre center foreground background far near side top bottom front back half whole open wide low high tall small large big long short
thin thick round square flat narrow broad grey gray white black red blue green yellow brown pale dark deep faded cream ochre orange pink violet rust
knee waist overhead down up seen looking view""".split())


def _clauses(text):
    """A place's words cut into clauses, each with the section it is in (foreground, middle, far, or "")."""
    out, section = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(str(text or "").split())):
        m = _SECTION.match(sentence)
        if m:
            w = m.group(1).lower()
            section = "foreground" if w in ("foreground", "near") else "middle" if w.startswith("middle") else "far"
            sentence = sentence[m.end():]
        for clause in re.split(r"\s*;\s*", sentence):
            if clause.strip():
                out.append((section, clause.strip().rstrip(".")))
    return out


def _band(section, clause):
    """The guessed region of the place's picture a clause is about -> {"x": (x0, x1), "y": (y0, y1), "guess": True}."""
    x = (0.0, 0.5) if _PLACE_LEFT.search(clause) else (0.5, 1.0) if _PLACE_RIGHT.search(clause) else (0.0, 1.0)
    y = BANDS["far_edge"] if _FAR_EDGE.search(clause) else BANDS["far"] if section == "far" or _BEYOND.match(clause) else BANDS.get(section or "middle")
    return {"x": x, "y": y, "guess": True}


def _words_of(clause):
    return [w for w in re.findall(r"[a-z][a-z'-]*", clause.lower())]


def _keys(clause):
    """The names a clause can be called by: runs of one to three words that are not where, size or colour words.
    One word alone counts only when it is five letters or more ("parapet", not "sky")."""
    words = _words_of(clause)
    out = []
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            run = words[i:i + n]
            if any(w in _NOT_PART or "-" in w for w in run) or (n == 1 and len(run[0]) < 5):
                continue
            out.append(" ".join(run))
    return out


def parts_of(p, place_id):
    """{part words: band} for a place, read from its own words: its description's clauses (Foreground:, Middle:, Far:,
    on the left, on the right, the far side, beyond), then each `chosen` entry not already named (one that starts with
    'seen from' is the camera, not a part). A part is first named where the words first say it. Every band is a guess."""
    it = p["library"].get(place_id) or {}
    base = p["library"].get(it.get("base") or "") or {}
    desc = " ".join(str(PR.full_text(p, it) or "").split())
    chosen = [c for c in (it.get("chosen") or base.get("chosen") or []) if str(c).strip() and not str(c).strip().lower().startswith("seen from")]
    out = {}
    cl = _clauses(desc)
    # the clauses of the Foreground:, Middle: and Far: parts first: the opening sentence before them names the whole place
    # in passing ("edged by a low parapet"), and says nothing of where each part is
    for section, clause in [c for c in cl if c[0]] + [c for c in cl if not c[0]]:
        for k in _keys(clause):
            out.setdefault(k, dict(_band(section, clause), clause=clause))
    for c in chosen:
        for part in re.split(r"\s*[,;]\s*", str(c)):
            for k in _keys(part):
                out.setdefault(k, dict(_band("", part), clause=part))
    return out


def named_part(p, place_id, words):
    """The part of the place the words name -> (its words, its band), or (None, None). The longest name wins, then the one
    the words say first."""
    parts = parts_of(p, place_id) if place_id else {}
    text = " " + " ".join(_words_of(str(words or ""))) + " "
    hits = [(len(k.split()), -text.find(" " + k + " "), k) for k in parts if " " + k + " " in text]
    if not hits:
        return None, None
    k = max(hits)[2]
    return k, parts[k]


def _slide(frame, part, band, words, size):
    """Move a proposed frame (same size) toward the part of the place the opening names. -> (frame, notes)"""
    x, y, w, h = frame
    bx0, bx1 = band["x"]
    by0, by1 = band["y"]
    if bx1 - bx0 > 0.8:
        # A part as wide as the place (a parapet along the far edge): toward the side of it the words put the one who is
        # at it ("seated on the parapet at the left of centre"). Only the clause that names the part is read, and it moves
        # the frame along that part; it is never taken as the side of the place a part is on.
        at = next((c for c in re.split(r"[,;]", words) if re.search(r"\b" + re.escape(part) + r"\b", c, re.I)), "")
        side = "left" if _LEFT.search(at) and not _RIGHT.search(at) else "right" if _RIGHT.search(at) and not _LEFT.search(at) else ""
        # a point inside the part on that side, never its very edge: a frame narrower than the part (cut to the shot's size)
        # would otherwise take only its outermost strip (The Red Kite S04, "at the left of centre", got the corner of the roof)
        off = 0.15 if re.search(r"\b(?:left|right) of (?:centre|center|the middle)\b", at, re.I) else 0.25
        cx = bx0 + (bx1 - bx0) * (0.5 - off if side == "left" else 0.5 + off if side == "right" else 0.5)
    else:
        cx = (bx0 + bx1) / 2
    x = min(max(cx - w / 2, 0.0), 1.0 - w)
    far = re.search(r"\bfar\s+" + re.escape(part.split()[-1]), words, re.I) or band["y"] == BANDS["far"]
    if far:  # the far band and the sky above it fill the frame
        y = min(max(by1 + 0.1 * h - h, 0.0), 1.0 - h)
    else:  # someone at it: the band in the lower half of the frame
        y = min(max((by0 + by1) / 2 - 0.75 * h, 0.0), 1.0 - h)
    notes = [f"The frame is moved toward the {part}, by the place's words. Check it against the preview."]
    # The bands are halves of the picture at the narrowest, so a part on one side is far smaller than its band: one whose
    # band is under two thirds of the frame's width is called a small part of it (the stair opening at the right, at MWS).
    if bx1 - bx0 <= w * 2 / 3 + 1e-9:
        notes.append(f"The {part} is a small part of this frame: make the frame smaller in the Blocking dialog if the shot is about it.")
    return [round(x, 3), round(y, 3), w, h], notes


def height_in_place(p, place_id, words, name, cm):
    """How tall `name` (standing, `cm` tall) is in the place's own picture, by perspective (see TARGET).
    -> (feet, share, None): feet as a share of the picture's height from the top, share of its height; or
    (None, None, why not) in plain words."""
    it = p["library"].get(place_id) or {}
    base = p["library"].get(it.get("base") or "") or {}
    if not _STANDING_VIEW.search(str(it.get("view") or base.get("view") or "")):
        return None, None, "the place's picture does not say it is seen from standing height"
    clause = _near(str(words or ""), name)
    part, band = named_part(p, place_id, clause)
    if not part:
        depth = ("foreground" if "foreground" in clause.lower() else "middle" if re.search(r"middle (?:ground|distance)", clause, re.I) else "")
        band = {"y": BANDS[depth]} if depth else None
    if not band:  # their own clause says nothing of where: the part the words name ("At the stair opening on the right, Dadu's head ...")
        part, band = named_part(p, place_id, words)
    if not band:
        return None, None, f"the words do not say where in the place {name} is"
    feet = band["y"][1]
    if feet <= HORIZON + 0.02:
        return None, None, f"{name} is at the far edge of the place's picture"
    return feet, (feet - HORIZON) * float(cm) / EYE_CM, None


def auto(p, shot_id):
    """Propose a shot's blocking from its first cut: the frame on the place's picture, and a box for each character and
    thing. -> {"size", "frame": [x, y, w, h] | None, "boxes": {item: {"x", "y", "h", "guess"}}}. x is the centre and y the
    lower edge, as shares of the frame; h is the height as a share of the frame's height. Whoever would be more than
    TALLEST frames tall has no box, and the result then also has "out": [their ids]."""
    sh = p["shots"][shot_id]
    cut = (sh.get("cuts") or [{}])[0]
    from . import compile as CP  # here, not at the top: compile imports this module
    from . import continuity as CT
    return auto_for(p, LN.size_of(cut), str(sh.get("opens") or cut.get("action") or ""),  # the first moment, when the shot says it; else the first cut's action
                    frame_items(p, shot_id), next((u["item"] for u in sh.get("uses") or [] if u.get("role") == "place"), None),
                    # who the cut is of is read as the still's words read it: its `subject`, else the person its framing names, "CU Anjana"
                    subject=lambda standing: CP._subject(cut, standing),
                    sides=CT.stated_sides(p, shot_id))  # the side of the frame the shot gives each one, before the words' (Edit the shot)


FIT_SIZES = ("WS", "MWS", "MS")  # sizes where nobody's head may be above the top of the frame (auto_for's guard)


def auto_for(p, size, words, ids, place_id=None, subject="", own=None, sides=None):
    """auto() with its inputs given, so a frame that is not a shot's (a composed Library picture) is blocked by the same
    rule: the size, the words that place everyone, the characters and things in view, the place whose picture the frame
    is cut from, and who the frame is of (a name, or a function of the names of those who stand in it). `own`
    ({id: words}): each one's own words, read whole for their pose (a composed picture's action belongs to one person).

    A guard: at a wide, medium wide or medium size no box comes out with its top above the frame, and at a wide or
    medium wide size (the whole figure) nobody is taller than the frame. When the sizing would do that (Dadu kneeling
    beside Meera, his box's top above the frame, The Red Kite, 2026-11-19), everyone is made smaller until the tallest
    figure fits, and a note says so. `sides` ({base id: left | right}): the sides a shot gives, which come before the words'."""
    size_ = str(size or "").upper() or "WS"
    res, aim = _auto_for(p, size_, words, ids, place_id, subject, own, sides=sides), 1.0
    if size_ not in FIT_SIZES:
        return res
    whole = size_ in ("WS", "MWS")
    over = lambda r: [i for i, b in (r.get("boxes") or {}).items()
                      if p["library"][i]["kind"] == "person" and (b["y"] - b["h"] < -0.001 or (whole and b["y"] > 1.001))]
    # people only: a door, a tree or a pillar going out of the top of a wide frame is how it is, and shrinks nobody
    first = over(res)
    if not first:
        return res
    for _ in range(40):
        aim = round(aim * 0.95, 4)
        res = _auto_for(p, size_, words, ids, place_id, subject, own, aim=aim, sides=sides)
        if not over(res):
            break
    who = _names_of(p, first)
    if over(res):
        res.setdefault("notes", []).append(f"{_cap1(who)} would be cut off by the frame at this size, and the place's picture cannot be cut wider "
                                           "to make room. Make the frame bigger in the Blocking dialog, or frame the picture wider.")
    else:
        res.setdefault("notes", []).append(f"Everyone is made smaller than {dict(_SIZE_WORDS, WS='a wide shot')[size_]} asks, about {round(100 * aim)} per cent of it, "
                                           f"so that {who} {'fits' if len(first) == 1 else 'fit'} in the frame. Check it against the preview.")
    return res


def _cap1(s):
    return s[:1].upper() + s[1:]


def _names_of(p, ids):
    names = list(dict.fromkeys(SZ.mid(p["library"][i]["name"]) for i in ids))  # mid-sentence: "so that the Swarm fits"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _auto_for(p, size, words, ids, place_id=None, subject="", own=None, aim=1.0, sides=None):
    """auto_for's one pass. `aim`: the share of the size's usual figure height asked for (1.0, or less to fit the frame)."""
    words = str(words or "")
    own = own or {}
    people_ = [p["library"][i]["name"] for i in ids if p["library"][i]["kind"] == "person"]
    pose = lambda r: pose_of(words, r["name"]) or (pose_in(own[r["id"]], [n for n in people_ if n != r["name"]])
                                                   if r["kind"] == "person" and own.get(r["id"]) else "")
    rows = []
    for i in ids:
        cm, src = SZ.of(p, i)
        it = p["library"][i]
        rows.append({"id": i, "name": it["name"], "kind": it["kind"], "cm": cm or (165.0 if it["kind"] == "person" else 20.0), "guess": src != "set"})
    standing = sorted([r for r in rows if r["kind"] == "person" and r["cm"] >= SZ.STANDS], key=lambda r: -r["cm"])
    things = [r for r in rows if r["kind"] == "object"]
    # a close-up of a thing someone holds is framed on the thing: the person is only the hand that comes into the frame
    of = str(subject([r["name"] for r in standing]) if callable(subject) else subject or "").lower()
    on_thing = size in ("CU", "ECU") and bool(things) and bool(standing) and of not in {r["name"].lower() for r in standing}
    # the cut's subject: the person the cut is about, else the first person in it
    subj = next((r for r in standing if r["name"].lower() == of), None) or next((r for r in rows if r in standing), None)
    sized, frame_notes = None, []  # the frame cut to the shot's size: (feet, the frame's share of the picture, the subject)
    if size in TARGET and place_id and subj and not on_thing:
        feet, share, why = height_in_place(p, place_id, words, subj["name"], subj["cm"])
        if why:
            frame_notes.append(f"The frame is the usual share of the place's picture for this size, not cut to {subj['name']}'s height: {why}.")
        else:
            r_ = ratio_of(p, place_id)
            # someone sitting or kneeling is that much shorter than standing: the frame is cut to the figure as the words pose it
            pose_s = pose(subj)
            seen = share * (KNEEL_SHARE if pose_s == "kneels" else SIT_SHARE if pose_s == "sits" else 1.0)
            c = seen / (TARGET[size] * aim)
            top = min(1.0, r_)  # the frame is the film's shape: on a picture narrower than the film, at most its whole width
            n_ = subj["name"]
            if c < MIN_CROP:
                if feet >= BANDS["foreground"][1]:  # already as near as the place's picture has anyone: nothing nearer to put them on
                    frame_notes.append(f"{n_} is as near as the place's picture goes, and the frame stops at {round(MIN_CROP * 100)} per cent of the picture, "
                                       f"so {n_} is about {round(100 * seen / MIN_CROP)} per cent of its height, smaller than {_SIZE_WORDS[size]} asks. "
                                       "This picture cannot be cut closer: make the still from a nearer picture of the place, or frame the shot wider.")
                else:
                    frame_notes.append(f"{n_} is far off in the place's picture where the words put {n_}: the frame stops at {round(MIN_CROP * 100)} per cent of the picture, "
                                       f"so {n_} is about {round(100 * seen / MIN_CROP)} per cent of its height, smaller than {_SIZE_WORDS[size]} asks. "
                                       f"Make the frame smaller in the Blocking dialog, or put {n_} on a nearer part of the place.")
            c = round(min(top, max(MIN_CROP, c)), 4)
            sized = (feet, c, subj, pose_s)
            if not frame_notes:  # the floor's note already says how big they are
                frame_notes.append(f"The frame is cut so that {n_} is about {round(100 * seen / c)} per cent of its height, for {_SIZE_WORDS[size]}, "
                                   f"from the place's picture seen from standing height and {n_}'s height{', ' + ('sitting' if pose_s == 'sits' else 'kneeling') if pose_s else ''}: "
                                   "a guess. Check it against the preview.")
    if on_thing:
        per_cm = FILL[size] * 9 / 16 / max(r["cm"] for r in things) * aim
    elif sized:
        per_cm = (sized[0] - HORIZON) / EYE_CM / sized[1]  # the subject's share of the frame, per centimetre: the place's own scale
    elif standing:
        per_cm = SHARE[size] * aim / standing[0]["cm"]
    elif rows:
        per_cm = FILL[size] * 9 / 16 / max(r["cm"] for r in rows) * aim  # the frame is 9 wide and 16 high
    else:
        per_cm = 0
    boxes, free = {}, []
    for r in rows:
        clause = _near(words, r["name"])
        said = (sides or {}).get(PR.base_of(p, r["id"]))
        x = {"left": 0.27, "right": 0.73}[said] if said in ("left", "right") else 0.27 if _LEFT.search(clause) else 0.73 if _RIGHT.search(clause) else 0.5 if _MID.search(clause) else None
        h = round(r["cm"] * per_cm, 4)
        boxes[r["id"]] = {"x": x, "y": None, "h": h, "guess": r["guess"]}
        if x is None:
            free.append(r["id"])
    for n, i in enumerate(free, 1):  # those the words do not place stand evenly across the frame
        boxes[i]["x"] = round(n / (len(free) + 1), 3)
    ref = boxes.get(standing[0]["id"]) if standing and not on_thing else None

    def ground(clause):  # how far down the frame someone stands, from the words for depth
        return 0.94 if "foreground" in clause.lower() else 0.74 if re.search(r"middle (ground|distance)", clause, re.I) else 0.64 if re.search(r"background|far ", clause, re.I) else 0.86
    if on_thing:  # the thing in the middle of the frame; whoever holds it beside and above, so that a hand reaches it
        main = max(things, key=lambda r: r["cm"])
        m = boxes[main["id"]]
        m["x"], m["y"] = 0.5, round(0.5 + m["h"] / 2, 3)
        for r in standing:
            b = boxes[r["id"]]
            b["x"], b["y"] = 0.82, round(m["y"] - m["h"] - 0.5 * b["h"] + b["h"], 3)  # the hand is about half way down the figure
    for r in rows:
        b, clause = boxes[r["id"]], _near(words, r["name"])
        if on_thing:
            continue
        if sized and r is sized[2]:
            # the frame is cut to them: their feet go where the words put them, and lower when that would put their head
            # out of the top of the frame (a medium wide shot of someone "in the background"); the figure as posed, and
            # sitting, on a seat above the floor, is what has to fit
            k = KNEEL_SHARE if sized[3] == "kneels" else SIT_SHARE if sized[3] == "sits" else 1.0
            b["y"] = round(max(ground(clause), 0.06 + b["h"] * k + (SEAT_CM * per_cm if sized[3] == "sits" else 0.0)), 3)
        elif r in standing:
            # taller than the frame: the head is near the top and the frame cuts the rest off; unless a close-up is about the feet
            b["y"] = round(ground(clause) if b["h"] <= 1 else 0.9 if size in ("CU", "ECU") and _FEET.search(words) else 0.06 + b["h"], 3)
    stands_at = boxes[sized[2]["id"]]["y"] if sized else None  # the subject's lower edge in the frame, standing: their feet are there
    posed, floor = [], {}
    for r in standing:  # someone kneeling or sitting, by the words: a shorter box; a seat lifts its lower edge (guesses, said in the notes)
        b, pose_r = boxes[r["id"]], pose(r)
        if not pose_r or on_thing:
            continue
        whole = b["h"] <= 1 or bool(sized and r is sized[2])  # the frame's subject stands on the place's floor, wherever the frame cuts them
        b["h"] = round(b["h"] * (KNEEL_SHARE if pose_r == "kneels" else SIT_SHARE), 4)
        posed.append(f"{r['name']} {'kneels' if pose_r == 'kneels' else 'sits'}")
        if not whole:
            b["y"] = round(0.06 + b["h"], 3)
        elif pose_r == "sits":
            floor[r["id"]] = b["y"]  # the floor they sit above: what stands on the ground beside them stays on it
            b["y"] = round(b["y"] - SEAT_CM * per_cm, 3)
    held_by = {r["id"]: next((x for x in rows if x["kind"] == "person" and x["name"] == holder_of(words, [y["name"] for y in rows if y["kind"] == "person"], r["name"])), None)
               for r in things}
    for r in rows:
        b, clause = boxes[r["id"]], _near(words, r["name"])
        if b["y"] is not None:
            continue
        hand = boxes.get(held_by[r["id"]]["id"]) if held_by.get(r["id"]) and not on_thing else None
        if hand:  # in the hands the words name: at that one's hands, in front of them
            b["x"] = hand["x"]
            b["y"] = round(hand["y"] - 0.42 * hand["h"] + b["h"] / 2, 3)
        elif ref and r["kind"] == "person" and (_AIR.search(clause) or r["cm"] < SZ.STANDS):  # a small creature beside someone: in the air at their eye level
            b["y"] = round(ground(clause) - 0.05 if _LOW.search(clause) else ref["y"] - 0.85 * ref["h"] + b["h"], 3)  # or low over the ground, when the words say so
        elif ref and r["kind"] == "object" and _HELD.search(words):  # in a hand
            b["x"] = round(min(0.95, max(0.05, ref["x"] + 0.32 * ref["h"] * 9 / 16 * (1 if ref["x"] <= 0.5 else -1))), 3)
            b["y"] = round(ref["y"] - 0.42 * ref["h"] + b["h"], 3)
        elif ref:
            b["y"] = floor.get(standing[0]["id"], ref["y"])
        else:
            b["y"] = round(0.58 + b["h"] / 2, 3)  # nobody standing: a little below the middle
    if not ref and not on_thing and len(rows) > 1:  # small things and creatures beside the biggest: at its lower edge, not on top of it
        top = max(rows, key=lambda r: r["cm"])
        big = boxes[top["id"]]
        if top["id"] in free:
            big["x"] = 0.5
        for r in rows:
            b = boxes[r["id"]]
            if b is not big:
                b["x"], b["y"] = big["x"], round(big["y"] + 0.6 * b["h"], 3)
    frame, notes = None, []
    if posed:
        notes.append(f"By the words, {' and '.join(posed)}: their boxes are shorter than standing, a guess. Check them against the preview.")
    if size in CROP and place_id:
        r = ratio_of(p, place_id)
        h = sized[1] if sized else CROP[size]
        w = round(h / r, 4)  # on a wide picture the frame is narrower: it opens on the middle, the place's own view
        if w > 1:  # on a picture narrower than the film the frame is its whole width, and that much less of its height
            w, h = 1.0, round(r, 4)
        frame = [round((1 - w) / 2, 3), round(max(0.0, 0.96 - h), 3), w, h]
        part, band = named_part(p, place_id, words)
        if part and (w < 1 or h < 1):  # a frame that is the whole picture has nowhere to go
            frame, said = _slide(frame, part, band, words, size)
            notes += said
        if sized:  # up or down so that the subject's feet in the place are where their box's lower edge is in the frame
            frame[1] = round(min(max(sized[0] - stands_at * h, 0.0), 1.0 - h), 3)
    notes += frame_notes
    out = [i for i, b in boxes.items() if b["h"] > TALLEST]  # far larger than the frame: no box (see TALLEST)
    for i in out:
        del boxes[i]
    held = {}  # in the hands of someone in the frame: no box, its own picture goes in as it is (compile.held_by)
    for r in things:
        if held_by.get(r["id"]) and held_by[r["id"]]["id"] in boxes and size not in ("CU", "ECU") and r["id"] in boxes:
            del boxes[r["id"]]
            held[r["id"]] = held_by[r["id"]]["id"]
            where_ = holding(words, [held_by[r["id"]]["name"]], r["name"])[1] or f"held by {held_by[r['id']]['name']}"  # the words' phrase, never made up
            notes.append(f"{r['name']} is {where_}, by the words: it has no box, and its own picture goes in as it is.")
    for b in boxes.values():
        b["y"] = min(max(b["y"], -0.5), LOWEST)
    res = {"size": size, "frame": frame, "boxes": boxes}
    if out:
        res["out"] = out
    if held:
        res["held"] = held  # {thing: whose hands}, for a composed picture's words (recipes._plan_refs); never kept (clean)
    if notes:
        res["notes"] = notes  # what the proposal guessed from the words, for the dialog; never kept (clean)
    return res


def clean(p, shot_id, blocking):
    """A blocking as it is kept: numbers in range, boxes only for what is in the first frame. `later` holds the boxes
    of those who come in later, kept for when they are in view again; nothing draws them."""
    if not isinstance(blocking, dict):
        raise ValueError(NOT_ONE)
    num = lambda v, lo, hi, what: _num(v, lo, hi, what)
    frame = blocking.get("frame")
    if frame is not None:
        if not isinstance(frame, (list, tuple)) or len(frame) != 4:
            raise ValueError("The frame is four numbers: left, top, width, height.")
        r = frame_ratio(p, shot_id)
        x, y = num(frame[0], 0, 1, "the frame's left edge"), num(frame[1], 0, 1, "the frame's top edge")
        w = num(frame[2], round(0.1 / max(1.0, r), 4), round(min(1.0, 1 / r), 4), "the frame's width")
        h = min(1.0, w * r)  # the film's shape, whatever the picture's: on a picture of the film's shape, as much of the height as of the width
        h = 1.0 if h > 0.998 else h  # a third of the width, kept to four places, is the whole height
        frame = [round(min(x, 1 - w), 4), round(min(y, 1 - h), 4), round(w, 4), round(h, 4)]
    allowed, boxes = set(frame_items(p, shot_id)), {}
    for i, b in (blocking.get("boxes") or {}).items():
        if i in allowed and isinstance(b, dict):
            who = p["library"][i]["name"]  # the refusal names the row of the dialog it is about
            boxes[i] = {"x": round(num(b.get("x"), -0.5, 1.5, f"{who}'s place across the frame"), 4), "y": round(num(b.get("y"), -0.5, LOWEST, f"{who}'s lower edge"), 4),
                        "h": round(num(b.get("h"), 0.0005, TALLEST, f"{who}'s height"), 4), "guess": bool(b.get("guess"))}
    res = {"size": str(blocking.get("size") or ""), "frame": frame, "boxes": boxes}
    # whoever the proposal left without a box stays noted while they have none (the page sends the frame and the boxes only)
    left = blocking["out"] if "out" in blocking else (p["shots"][shot_id].get("blocking") or {}).get("out")
    out = [i for i in dict.fromkeys(left if isinstance(left, (list, tuple)) else []) if i in allowed and i not in boxes]
    if out:
        res["out"] = out
    # the boxes of those who come in later are set aside by project._trim_blocking until they are in view again: a save
    # from the page, or a new proposal, keeps them as they are (the page sends the frame and the boxes only)
    aside = (p["shots"][shot_id].get("blocking") or {}).get("later")
    there = {PR.base_of(p, u["item"]) for u in p["shots"][shot_id].get("uses") or [] if u.get("item") in p["library"]}
    later = {i: b for i, b in (aside.items() if isinstance(aside, dict) else []) if i in p["library"] and i not in allowed and PR.base_of(p, i) in there}
    if later:
        res["later"] = later
    return res


def notes(p, shot_id, blocking=None):
    """What a still's run card should say about whoever the blocking left without a box, in plain words."""
    bl = blocking if blocking is not None else p["shots"][shot_id].get("blocking") or {}
    said = []
    for i in bl.get("out") or []:
        it = p["library"].get(i)
        if not it or i in (bl.get("boxes") or {}):
            continue
        said.append(f"{it['name']} is far larger than this frame, so {it['name']}'s picture is left out: only the words bring the hand in." if it["kind"] == "person"
                    else f"{it['name']} is far larger than this frame, so its picture is left out: only the words bring it in.")
    return said


NOT_ONE = "A blocking is the frame and a box for each character and thing."


def _num(v, lo, hi, what):
    """One number of a blocking, a share of the frame (0.3). What is refused is said as the dialog shows it: its boxes are
    in per cent (30), so the limits are in per cent too. They used to be said in shares: 5155 typed into a per cent box
    was answered "between -0.5 and 1.5". A whole sentence, for the preview and for saving alike."""
    said = what[0].upper() + what[1:]
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{said} has to be a number.")
    if not lo <= v <= hi:  # also what is not a number at all (nan)
        raise ValueError(f"{said} has to be between {round(lo * 100, 2):g} and {round(hi * 100, 2):g} per cent.")
    return v


def _canopy(p, words, people, boxes, iid, grip=None):
    """Anchor a measured open umbrella above its carrier at the same depth."""
    cm, source = SZ.of(p, iid)
    if source != "set" or not cm or re.search(r"\b(?:closed|furled|folded|mounted|fixed|patio|beach)\b", words, re.I):
        return None
    phrase = re.search(r"\b(?:under|beneath|holding|holds?)\b[^.,;]{0,40}\b(?:umbrella|parasol)\b", words, re.I)
    if not phrase:
        return None
    names = {i: p["library"][i]["name"].lower() for i in people}
    before = words[:phrase.start()].lower()
    if grip and grip["conflict"]:
        return None
    owner = grip["owner"] if grip else next((i for i in people if re.search(r"\b" + re.escape(names[i]) + r"\s+(?:holds|is holding)\b", words, re.I)), None)
    if not owner:
        owner = max(people, key=lambda i: before.rfind(names[i]))
        if names[owner] not in before and len(people) > 1:
            return None
    person = boxes[owner]
    height, _ = SZ.of(p, owner)
    if not height or not 0.4 <= cm / height <= 1.15:
        return None
    # Leave headroom for the canopy while retaining relative heights.
    factor = min(1.0, (person["y"] - 0.035) / (1.29 * person["h"]))
    for box in boxes.values():
        box["h"] = round(box["h"] * factor, 4)
    span = cm * person["h"] / height
    offset = min(0.18, person["h"] * 0.28)
    x = person["x"] + (offset if person["x"] < 0.5 else -offset)
    base=person["y"] - 1.29 * person["h"] + span
    if grip and len(people)==2 and re.search(r"\b(?:hand[- ]in[- ]hand|holding hands)\b",words,re.I):
        aspect={"16:9":16/9,"1:1":1}.get(p.get("aspect"),9/16)
        toward=1 if boxes[next(i for i in people if i!=owner)]["x"]>person["x"] else -1
        x=person["x"]+toward*.115*person["h"]/aspect
        # Position the hook below a bent elbow's chest-level grip and above
        # the joined hands. Keep the canopy above the head for smaller props.
        base=person["y"]-max(.60,1.19-cm/height)*person["h"]
    boxes[iid] = dict(x=x, y=base, h=span, guess=False)
    return owner


def automatic(p, shot_id):
    """A temporary guide for staged shots. Never displace a saved layout or crop an insert."""
    sh = p["shots"][shot_id]
    if sh.get("blocking"):
        return None
    if p.get("aspect") == "16:9":
        p = dict(p, _wide_guide=True)
    size = LN.size_of((sh.get("cuts") or [{}])[0])
    if size not in (*FIT_SIZES, "EWS", "MCU"):
        return None
    ids = frame_items(p, shot_id)
    people = [i for i in ids if p["library"][i]["kind"] == "person"]
    portrait=None
    if size == "MCU" and len(people) != 2:
        from . import precision_direction
        portrait=precision_direction.portrait(sh["cuts"][0],sh.get("opens") or sh["cuts"][0].get("action") or "",len(people))
        if not portrait:
            return None
    place = next((p["library"].get(u["item"]) for u in sh.get("uses", []) if u.get("role") == "place"), None)
    if not people or not (place and place.get("approved")) or any(not p["library"][i].get("approved") for i in ids):
        return None
    proposal = auto(p, shot_id)
    if not proposal.get("frame") or not all(i in proposal["boxes"] for i in people):
        return None
    boxes = proposal["boxes"]
    if portrait and portrait["hands"]:
        # A waist-level gesture falls beyond the ordinary chest crop.
        actor=boxes[people[0]]
        if actor["h"]>1.82:
            factor=1.82/actor["h"]
            top=actor["y"]-actor["h"]
            for b in boxes.values():
                b.update(h=round(b["h"]*factor,4),y=round(top+(b["y"]-top)*factor,4))
    words = str(sh.get("opens") or sh["cuts"][0].get("action") or "")
    # People described together share a ground line. A depth phrase next to
    # only the second name otherwise leaves one partner floating.
    if len(people) == 2 and re.search(r"\b(hand in hand|side by side|arm in arm)\b", words, re.I) and size not in ("MS", "MCU"):
        a, b = [boxes[i] for i in people]
        a["y"] = b["y"] = max(a["y"], b["y"])
    if "foreground" in words.lower() and size not in ("MS", "MCU"):
        for iid in people:
            if re.search(r"\b(?:far off|in the distance)\b[^.;]{0,80}\b" + re.escape(p["library"][iid]["name"]) + r"\b", words, re.I):
                boxes[iid].update(y=0.64, h=round(boxes[iid]["h"] * 0.4, 4))
    from . import spatial
    contact=spatial.refine(p,sh,boxes,people,size)
    # Keep an uncertain prop independent rather than placing it on the road.
    overhead = {}
    for iid in ids:
        item = p["library"][iid]
        if item["kind"] == "object" and re.search(r"\b(umbrella|parasol)\b", item["name"], re.I) and re.search(
                r"\b(?:under|beneath|holding|holds?|overhead)\b", words, re.I):
            boxes.pop(iid, None)
            if size in ("WS", "MWS"):
                from . import interactions
                grip=interactions.resolve(p,shot_id,{p["library"][i]["name"]:i for i in people},
                    [p["library"][i]["name"] for i in ids if p["library"][i]["kind"]=="object"],iid,words,[],{})
                owner = _canopy(p, words, people, boxes, iid,grip)
                if owner:
                    overhead[iid] = owner
    # With a full reference budget a carried bag can share the guide,
    # leaving a separate identity photo for the overhead prop.
    if len(ids) >= 4 and size not in ("MS", "MCU"):
        for iid, owner in proposal.get("held", {}).items():
            if owner not in boxes or not re.search(r"\b(bag|case|suitcase)\b", p["library"][iid]["name"], re.I):
                continue
            person = boxes[owner]
            h, src = SZ.of(p, iid)
            height, _ = SZ.of(p, owner)
            if height and h:
                aspect={"16:9":16/9,"1:1":1}.get(p.get("aspect"),9/16)
                offset=min(.9-person["x"],.16*person["h"]/aspect)
                boxes[iid] = dict(x=round(person["x"] + offset,4), y=round(person["y"] - 0.12 * person["h"], 4),
                                  h=round(person["h"] * h / height, 4), guess=src != "set")
    guide = clean(p, shot_id, proposal)
    if contact:
        guide["contact"]=contact
    if size in ("WS","MWS") and len(people)==2 and re.search(r"\b(?:from behind|backs? to the camera|walk away from the camera)\b",words,re.I):
        from . import autonomous
        for iid in ids:
            if p["library"][iid]["kind"]!="object" or iid not in guide["boxes"]:
                continue
            carried=autonomous.luggage(p,shot_id,people,iid)
            if not carried:
                continue
            actor=guide["boxes"][carried["owner"]]
            bag=guide["boxes"][iid]
            aspect={"16:9":16/9,"1:1":1}.get(p.get("aspect"),9/16)
            direction=-1 if carried["hand"]=="left" else 1
            x=actor["x"]+direction*.19*actor["h"]/aspect
            y=actor["y"]-.43*actor["h"]+bag["h"]
            if .05<x<.95 and 0<y<=actor["y"]:
                bag.update(x=round(x,4),y=round(y,4))
                guide.setdefault("carried_props",[]).append(carried)
    if overhead:
        guide["overhead"] = overhead
    return guide


def set_blocking(p, shot_id, blocking=None, auto_it=False):
    """Keep a shot's blocking: the proposal (auto_it), yours, or none (both empty: the shot goes back to being described)."""
    sh = p["shots"][shot_id]
    if auto_it:
        sh["blocking"] = clean(p, shot_id, auto(p, shot_id))  # the proposal is kept as anything else is: numbers the dialog can save again
    elif blocking is None:
        sh.pop("blocking", None)
    else:
        sh["blocking"] = clean(p, shot_id, blocking)
    return sh.get("blocking")


# ---------------------------------------------------------------- the pictures the engine is given
def _figure_mask(im):
    """Measure the silhouette, excluding textured paper and painted margins on portrait sheets."""
    import numpy as np
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    from . import edit as ED
    box, bg = ED.figure_box(im)
    if im.height > im.width and im.width >= 128 and box and (box[3] - box[1]) >= im.height * .95:
        small = im.copy()
        small.thumbnail((384, 512))
        w, h = small.size
        rgb = np.asarray(small.filter(ImageFilter.GaussianBlur(1)), dtype=np.float32)
        edge = max(3, w // 24)
        margins = np.concatenate((rgb[:, :edge], rgb[:, -edge:]), axis=1)
        ground = np.median(margins, axis=1, keepdims=True)
        # Restrict this to sheets with consistent borders, leaving full scenes alone.
        if np.percentile(np.abs(margins - ground), 90) < 24:
            contrast = np.max(np.abs(rgb - ground), axis=2)
            threshold = np.clip(np.percentile(np.abs(margins - ground), 99) * 1.4, 30, 65)
            grey = small.convert("L").filter(ImageFilter.GaussianBlur(1))
            detail = ImageChops.subtract(grey.filter(ImageFilter.MaxFilter(5)), grey.filter(ImageFilter.MinFilter(5)))
            mask = Image.fromarray(((contrast > threshold) | (np.asarray(detail) > 60)).astype("uint8") * 255)
            mask = mask.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MaxFilter(15))
            padded = Image.new("L", (w + 2, h + 2))
            padded.paste(mask, (1, 1))
            ImageDraw.floodfill(padded, (0, 0), 128)
            matte = padded.crop((1, 1, w + 1, h + 1)).point(lambda v: 0 if v == 128 else 255)
            matte = matte.filter(ImageFilter.MinFilter(15))
            # A stray paint fleck near a corner must never set the figure's height.
            if matte.getpixel((w // 2, h // 2)):
                ImageDraw.floodfill(matte, (w // 2, h // 2), 128)
                matte = matte.point(lambda v: 255 if v == 128 else 0)
            bounds = matte.getbbox()
            if bounds and 0 < bounds[0] < w / 2 < bounds[2] < w and 0 < bounds[1] < h * .35 and h * .65 < bounds[3] <= h:
                alpha = matte.resize(im.size, Image.Resampling.BILINEAR)
                bounds = alpha.getbbox()
                return im.crop(bounds), bg, alpha.crop(bounds)
    fig = im.crop(box) if box else im
    mask = ImageChops.difference(fig, Image.new("RGB", fig.size, bg)).convert("L").point(lambda v: 255 if v > 22 else 0)
    return fig, bg, mask


def _figure(im):
    return _figure_mask(im)[:2]


def _placed(fig, kind, box, W, H):
    """Where a figure lands in a W x H frame for its box, and which part of it is inside the frame.
    -> ((width, height) of that part in the frame, the same part in the figure's own pixels, (left, top) in the frame),
    or None when none of it is in the frame. Only the part in view is ever scaled: a figure seven frames tall used to be
    enlarged whole, 18,800 px high at the full size, to show a 2,688 px window of it."""
    tall = int(max(SMALLEST, box["h"]) * H)
    s = tall / float(fig.height if kind == "person" else max(fig.width, fig.height))
    fw, fh = max(2, int(fig.width * s)), max(2, int(fig.height * s))
    left, top = int(box["x"] * W - fw / 2), int(box["y"] * H - fh)
    x0, y0, x1, y1 = max(0, left), max(0, top), min(W, left + fw), min(H, top + fh)
    if x1 <= x0 or y1 <= y0:
        return None
    kx, ky = fig.width / float(fw), fig.height / float(fh)
    part = ((x0 - left) * kx, (y0 - top) * ky, min(float(fig.width), (x1 - left) * kx), min(float(fig.height), (y1 - top) * ky))
    return (x1 - x0, y1 - y0), part, (x0, y0)


def collage(root, name, plan, W, H):
    """Blocking's collage at W x H, built as the preview (_sheet) is: the place's crop enlarged to the frame, and each
    boxed figure pasted on it through its own background's mask. -> a PIL picture."""
    from PIL import Image
    from . import pose_guide
    folder = PR.folder(root, name)
    pose = plan.get("pose")
    actors = {a["item"]: a for a in pose["actors"]} if pose else {}
    palette = {}
    sheet = Image.new("RGB", (W, H), (58, 62, 70))
    for i in plan["inputs"]:
        if i.get("crop"):
            im = Image.open(os.path.join(folder, i["file"].replace("/", os.sep))).convert("RGB")
            x, y, w, h = i["crop"]
            sheet.paste(im.crop((int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height))).resize((W, H), Image.LANCZOS), (0, 0))
    shaft = (pose or {}).get("shaft")
    # Keep the joined arms behind the pole, then wrap the gripping hand over it.
    layers = sorted(plan["inputs"], key=lambda i: i["item"] == shaft["item"]) if shaft else plan["inputs"]
    for i in layers:
        if shaft and i["item"] == shaft["item"]:
            pose_guide.paint(sheet, pose, palette, "join")
        if not i.get("box"):
            continue
        fig, bg, mask = _figure_mask(Image.open(os.path.join(folder, i["file"].replace("/", os.sep))).convert("RGB"))
        at = _placed(fig, i.get("kind"), i["box"], W, H)
        if at:
            actor = actors.get(i.get("item"))
            if actor:
                palette[i["item"]] = pose_guide.colours(fig, mask, actor)
                pose_guide.trim(mask, actor)
            sheet.paste(fig.resize(at[0], Image.LANCZOS, box=at[1]), at[2], mask.resize(at[0], box=at[1]))
    if pose:
        pose_guide.paint(sheet, pose, palette, "grip" if shaft else "join")
    return sheet


def render(root, name, p, shot_id, plan, out_dir):
    """Write the pictures for a blocked still, in the order the plan lists them, and return their paths: the place's crop
    enlarged to the frame, then each character or thing on a plain canvas, at its box. With the plan's `collage` (a tick,
    off by default): the collage at full size, then each boxed person's own Library picture as it is. A thing with no box
    (one held by someone in the frame: compile.held_by) goes in as its own picture, as it is, after them."""
    from PIL import Image
    W, H = int(plan["width"]), int(plan["height"])
    folder = PR.folder(root, name)
    paths = []
    own = lambda i: os.path.join(folder, i["file"].replace("/", os.sep))
    if plan.get("layout"):
        # painted from a layout (Draw the layout): the layout whole at the still's size, then each boxed person's and thing's
        # own picture, the place's crop for its look, and held things, in the plan's order (compile._painted_from_layout)
        from . import edit as ED
        first = ED.first_picture(os.path.join(folder, plan["layout"]["file"].replace("/", os.sep)),
                                 os.path.join(out_dir, f"layout_{shot_id}_{plan['layout']['n']}_{os.getpid()}.png"), W, H, "whole")
        for i in plan["inputs"]:
            if i.get("crop"):
                x, y, w, h = i["crop"]
                im = Image.open(own(i)).convert("RGB")
                path = os.path.join(out_dir, f"crop_{shot_id}_{os.getpid()}_{abs(hash((shot_id, str(i['crop'])))) % 100000}.png")
                im.crop((int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height))).resize((W, H), Image.LANCZOS).save(path)
                paths.append(path)
            else:
                paths.append(own(i))
        return [first] + paths
    if plan.get("collage"):
        import hashlib
        stamp = hashlib.sha256(repr((plan["inputs"],W,H,plan.get("pose"))).encode()).hexdigest()[:16]
        path = os.path.join(out_dir, f"collage_{shot_id}_{os.getpid()}_{stamp}.png")
        collage(root, name, plan, W, H).save(path)
        return ([path] + [own(i) for i in plan["inputs"] if i.get("kind") == "person" and i.get("box")]
                + [own(i) for i in plan["inputs"] if i.get("kind") == "object" and not i.get("box") and not i.get("crop")])
    for n, i in enumerate(plan["inputs"], 1):
        im = Image.open(os.path.join(folder, i["file"].replace("/", os.sep))).convert("RGB")
        if i.get("crop"):
            x, y, w, h = i["crop"]
            out = im.crop((int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height))).resize((W, H), Image.LANCZOS)
        elif i.get("box"):
            fig, bg = _figure(im)
            out = Image.new("RGB", (W, H), bg)
            at = _placed(fig, i.get("kind"), i["box"], W, H)
            if at:
                out.paste(fig.resize(at[0], Image.LANCZOS, box=at[1]), at[2])
        else:
            out = im
        path = os.path.join(out_dir, f"block_{shot_id}_{n}_{os.getpid()}_{abs(hash((shot_id, n, str(i.get('box')), str(i.get('crop'))))) % 100000}.png")
        out.save(path)
        paths.append(path)
    return paths


LAYOUT_GROW = 0.03  # a blanked person's box is grown by this share of the frame's width on every side


def layout_mask(root, name, plan, W, H, path):
    """Where the place's lines are taken out for a layout (compile.layout_plan's control.blank): black, and white over each
    blanked person's figure as Blocking places it (_placed, the collage's own geometry), grown by 3 per cent of the width.
    The Fun ControlNet then holds the place's lines everywhere but where someone stands. -> path"""
    from PIL import Image, ImageDraw
    folder = PR.folder(root, name)
    blank = set((plan.get("control") or {}).get("blank") or [])
    mask = Image.new("L", (int(W), int(H)), 0)
    draw = ImageDraw.Draw(mask)
    g = int(round(LAYOUT_GROW * W))
    for i in plan["inputs"]:
        if i["item"] not in blank or not i.get("box"):
            continue
        fig, _bg = _figure(Image.open(os.path.join(folder, i["file"].replace("/", os.sep))).convert("RGB"))
        at = _placed(fig, i.get("kind"), i["box"], int(W), int(H))
        if not at:
            continue
        (w, h), _part, (x0, y0) = at
        draw.rectangle((max(0, x0 - g), max(0, y0 - g), min(W - 1, x0 + w - 1 + g), min(H - 1, y0 + h - 1 + g)), fill=255)
    mask.save(path)
    return path


def tried(text):
    """The numbers in the Blocking dialog that are not kept yet, as the page sends them with a preview (JSON).
    -> the blocking, for set_blocking on a loaded copy that is never saved. What cannot be read is refused in the words
    saving it would be refused in; "no blocking" is not something to try (set_blocking would take the blocking away)."""
    import json
    try:
        b = json.loads(text)
    except (TypeError, ValueError):
        b = None
    if not isinstance(b, dict):
        raise ValueError(NOT_ONE)
    return b


def preview_png(root, name, p, shot_id, plan):
    """The same picture as preview(), as PNG bytes and in no file: for numbers that are being tried. A tried preview never
    takes the place of the saved blocking's, and two tries asked for at once cannot cross."""
    import io
    out = io.BytesIO()
    _sheet(root, name, p, shot_id, plan).save(out, format="PNG")
    return out.getvalue()


def preview(root, name, p, shot_id, plan, out_path):
    """One picture of the blocking for the page: the framed place with each figure laid on it where its box is."""
    _sheet(root, name, p, shot_id, plan).save(out_path)
    return out_path


def _sheet(root, name, p, shot_id, plan):
    from PIL import Image
    W, H = (768, 432) if plan.get("width",0) > plan.get("height",0) else (432, 768)
    folder = PR.folder(root, name)
    sheet = Image.new("RGB", (W, H), (58, 62, 70))
    for i in plan["inputs"]:
        im = Image.open(os.path.join(folder, i["file"].replace("/", os.sep))).convert("RGB")
        if i.get("crop"):
            x, y, w, h = i["crop"]
            sheet.paste(im.crop((int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height))).resize((W, H), Image.LANCZOS), (0, 0))
    for i in plan["inputs"]:
        if not i.get("box"):
            continue
        im = Image.open(os.path.join(folder, i["file"].replace("/", os.sep))).convert("RGB")
        fig, bg, mask = _figure_mask(im)
        at = _placed(fig, i.get("kind"), i["box"], W, H)
        if at:
            sheet.paste(fig.resize(at[0], Image.LANCZOS, box=at[1]), at[2], mask.resize(at[0], box=at[1]))
    # a thing someone holds has no box: it goes in as its own picture (compile._blocked_still), so the preview shows it
    # too, small in the lower left corner with its name, never laid on the frame as if placed there
    held = [i for i in plan["inputs"] if not i.get("box") and not i.get("crop") and i.get("kind") == "object"]
    if held:
        from PIL import ImageDraw
        draw, x0 = ImageDraw.Draw(sheet), 8
        for i in held:
            im = Image.open(os.path.join(folder, i["file"].replace("/", os.sep))).convert("RGB")
            im.thumbnail((88, 88), Image.LANCZOS)
            label = "held: " + str((p["library"].get(i["item"]) or {}).get("name") or "")
            wide = max(im.width, 6 * len(label))
            y0 = H - 8 - 14 - im.height
            draw.rectangle((x0 - 2, y0 - 2, x0 + wide + 2, H - 6), fill=(20, 20, 20))
            sheet.paste(im, (x0, y0))
            draw.text((x0, H - 8 - 12), label, fill=(240, 240, 240))
            x0 += wide + 12
    return sheet
