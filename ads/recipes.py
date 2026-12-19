"""Recipes: how each kind of Library picture is made. A recipe turns "what do you want" into the exact prompt, the
approved pictures that go in, the size, and which finisher puts the result back at full size (edit.py).

A new picture of something that already has an approved relative is made FROM that relative, so it matches.
Prompts say what should be there; they carry no lists of things to avoid. Pure: reads the project dict only.
"""
import re

from . import picsize as PS
from . import edit as ED
from . import links as LK
from . import lint as LN
from . import project as PR
from . import sizes as SZ

GREY = "Plain mid-grey background, flat even light."
RECIPES = {
    #            kinds                         parent  finisher      step     label
    "design":  (("place", "person", "object"), False, "as_made",    None,    "Design: a new picture from its description"),
    "variant": (("place", "person", "object"), True,  "paste_back", "fix",   "Variant: change one thing and keep the rest"),
    "state":   (("person", "object"),          True,  "paste_back", "cast",  "State: the same one, changed (soaked, muddy, lit)"),
    "relight": (("place", "object", "person"), True,  "detail",     "world", "Relight: the same picture in another light"),
    # a place seen from another spot round it, lower, higher or closer: Move the camera, from its own dialog (ads/placeset.py)
    "angle":   (("place",),                    True,  "as_made",    "move",  "Move the camera: this place from another spot round it"),
    "face":    (("person",),                   True,  "as_made",    "cast",  "Face close-up from the full picture"),
    "region":  (("place", "person", "object"), True,  "stitch",     "fix",   "Region fix: repaint one painted area"),
    # a new picture made from several approved Library pictures, each with its job: the place fixed, a person in it, a thing
    "refs":    (("place", "person", "object"), False, "as_made",    "frames", "Location and characters: a picture of them together"),
    # a place seen from where the camera stood, turned: what the set has seen is drawn exactly, the rest is new (ads/placeset.py)
    "turn":    (("place",),                    True,  "turn",       "world",  "Turn the camera: this place from where the camera stands, turned"),
    # a place three frames wide, its own picture in the middle: the side views made in the same run as each other
    "wide":    (("place",),                    True,  "wide",       "world",  "The wide view: this place with what lies to its left and right"),
    # a person's or a thing's views on one sheet, made from its own picture, for clips made from reference pictures
    "turnaround": (("person", "object"),       True,  "as_made",    "cast",   "Three-view sheet: the same one close, from the front and from behind"),
}
OWN_PANEL = ("turn", "wide", "angle", "turnaround")  # started from their own dialogs, not listed among a picture's recipes
REFS_MAX = 4  # as a shot's still: the place first, then the people, then the things
DESIGN_STEP = {"place": "world", "person": "cast", "object": "cast"}
DESIGN_SIZE = PS.DRAFT  # the draft size; a film's own size comes from ads/picsize.py
# the camera-angle LoRA's own words: direction, height, distance
ANGLE_DIRS = ("front", "front-right quarter", "right side", "back-right quarter", "back", "back-left quarter", "left side", "front-left quarter")
ANGLE_HEIGHTS = ("low-angle", "eye-level", "elevated", "high-angle")
ANGLE_DISTANCES = ("close-up", "medium shot", "wide shot")
MOVE_DIRS = ANGLE_DIRS[1:]  # straight in front is where the place's own picture was taken from: the model gives it back
ANGLE_ENGINE = "qwen_edit_2511_angles"
FRONT = ("Straight in front is where the place's own picture was taken from: the model gives the same picture back. "
         "Choose another direction.")


def recipes_for(kind):
    return [k for k, v in RECIPES.items() if kind in v[0] and k not in OWN_PANEL]


SHEET = "One figure, full body, neutral standing pose, facing the viewer"
# Who the default sheet is wrong for: a newborn, or an animal (sizes.LIVING, up to the elephant). Told to be one standing
# figure, a firefly came back as a person (2026-11-16); a newborn in a wrap is the same case.
_CARRIED = ("newborn", "newborns", "baby", "babies", "infant", "infants")
_NOT_STANDING = re.compile(r"\b(?:newborns?|bab(?:y|ies)|infants?|" + "|".join(w for w, _ in SZ.LIVING[:10]) + r")\b", re.I)


def sheet_line(p, it, short=False):
    """How this character's reference picture shows it: the item's own line (a follower takes its base's), else a standing
    person. A firefly, a horse or a swarm told to be "one figure, full body, standing" comes back as a person (2026-11-16)."""
    own = " ".join(str(it.get("sheet") or (p["library"].get(it.get("base") or "") or {}).get("sheet") or "").split()).rstrip(".:")
    return own or ("One figure, full body" if short else SHEET)


def _sentence(s):
    s = " ".join(str(s or "").split()).rstrip(".")
    return (s[0].upper() + s[1:] + ".") if s else ""


def _approved(p, item_id):
    it = p["library"].get(item_id)
    if not it:
        return None
    return next((v for v in it["versions"] if v["n"] == it.get("approved") and v.get("file")), None)


GRID = 32  # MiniMax H3-Image works on a 32 px grid, and it is the Studio's picture engine


def _fit(p, w, h):
    """The size a new picture takes from the picture it follows (its parent, or the place among its references): that
    picture's shape at the film's picture size, on the engine's grid. A draft film used to round to 16 px: a 1080 x 1920
    upload gave 784 x 1392, the engine made 768 x 1376, and the result was 16 px smaller than the job said."""
    return ED.fit_size(w, h, **dict(PS.fit(p), step=GRID))


# ---------------------------------------------------------------- respect for sacred figures
# The film's rule: a sacred or revered figure is shown with dignity. A Library picture is where the frame, the light and
# the pose of a character are first fixed, so it says so, as one positive sentence (the director's craft, ads/craft.py:
# "a level camera, the face lit and readable, calm posing"); no list of things to avoid.
# Who is sacred, and the sentence, are in ads/compile.py (sacred, respect_line): one rule and one wording for clips,
# stills and Library pictures. They are asked for late, as scale_of is: compile builds on this module's neighbours.
def sacred_names():
    """The names that mark a sacred figure (compile.sacred_names)."""
    from . import compile as CP
    return CP.sacred_names()


def sacred(p, it):
    """Is this person a sacred or revered figure? (compile.sacred)"""
    from . import compile as CP
    return CP.sacred(p, it)


def respect(p, items, posed=True):
    """The sentence a new picture carries for the sacred figures among these Library items; "" when there are none.
    `posed` False leaves the pose out: the picture shows them doing something, and says what. (compile.respect_line)"""
    from . import compile as CP
    return CP.respect_line(p, items, level=True, posed=posed)


def relatives(p, item_id):
    """Approved items this one should be made from: the same place for places; the same name for people and objects."""
    it = p["library"][item_id]
    out = []
    for o in p["library"].values():
        if o["id"] == item_id or o["kind"] != it["kind"] or not _approved(p, o["id"]):
            continue
        if it["kind"] == "place" and it.get("place") and o.get("place") == it.get("place"):
            out.append(o["id"])
        elif it["kind"] != "place" and o["name"].strip().lower() == it["name"].strip().lower():
            out.append(o["id"])
        elif PR.base_of(p, o["id"]) == PR.base_of(p, item_id):  # the same folder
            out.append(o["id"])
    b = it.get("base")
    if b in out:  # a follower is made from its base first
        out = [b] + [o for o in out if o != b]
    return out


def move_of(angle):
    """A camera move as it is kept: {direction, height, distance}, each the angle LoRA's own words, with the defaults."""
    a = dict(angle or {})
    return {"direction": a.get("direction") or "front-right quarter", "height": a.get("height") or "eye-level", "distance": a.get("distance") or "medium shot"}


def angle_words(angle):
    """The one line the angle LoRA is given (as in the trial of 2026-11-19): "<sks> front-left quarter view low-angle shot close-up"."""
    m = move_of(angle)
    d, h, dist = m["direction"], m["height"], m["distance"]
    if d not in ANGLE_DIRS or h not in ANGLE_HEIGHTS or dist not in ANGLE_DISTANCES:
        raise ValueError("choose the angle from the lists: direction, height and distance")
    if d == "front":
        raise ValueError(FRONT)
    return f"<sks> {d} view {h} shot {dist}"


def _plan_move(p, it, parent=None):
    """Move the camera: the place's own approved picture, seen from the spot the view's camera.move names. The prompt is
    the LoRA's line and nothing else; the parent is always the place itself, never the view's own picture."""
    move = (it.get("camera") or {}).get("move") if isinstance(it.get("camera"), dict) else None
    if not move:
        raise ValueError("A new angle is made from the place: press Move the camera.")
    base = PR.base_of(p, it["id"])
    if parent and parent != base:
        raise ValueError("A moved view is always made from the place's own approved picture.")
    v = _approved(p, base)
    if not v:
        raise ValueError(f"{LK._name(p, base)} needs an approved picture first.")
    prompt = angle_words(move)
    W, H = PS.kontext_size(v.get("width") or 768, v.get("height") or 1344)
    return {"recipe": "angle", "label": RECIPES["angle"][4], "prompt": prompt,
            "inputs": [{"item": base, "n": v["n"], "file": v["file"], "sha256": v["sha256"], "width": v.get("width"), "height": v.get("height")}],
            "width": int(W), "height": int(H), "finisher": "as_made", "step": "move", "engine": ANGLE_ENGINE, "box": None, "change": "",
            "new_design": False, "warnings": [], "move": move_of(move)}


def _doing(name, action):
    """One character's line, from their own box: "leaping from branch to branch" -> "Kesari is leaping from branch to branch." """
    a = " ".join(str(action or "").split()).rstrip(".")
    if not a:
        return ""
    if re.match(r"^" + re.escape(name) + r"\b", a, re.I):
        s = a[0].upper() + a[1:]
    elif re.match(r"^(is|are|has|have)\b", a, re.I):
        s = f"{name} {a[0].lower() + a[1:]}"
    elif re.match(r"^\w+ing\b", a) or re.match(r"^(in|on|at|under|over|above|below|behind|beside|near|between|among|across|along|by|inside|outside|far|high|low|small|close)\b", a, re.I):
        s = f"{name} is {a[0].lower() + a[1:]}"  # "leaping ..." and "in the middle distance, leaping ..." both want a verb
    else:
        s = f"{name} {a[0].lower() + a[1:]}"
    return s + "."


def CP_scale(p, it):
    """compile.scale_of, asked for late: compile builds on this module's neighbours."""
    from . import compile as CP
    return CP.scale_of(p, it)


def _bare(name):
    return re.sub(r"^(the|a|an)\s+", "", " ".join(str(name or "").lower().split()))


def things_named(p, text, skip=()):
    """The Library's things (not versions in a folder) whose name is in these words and that are not in `skip`. A thing that
    is named and not handed to the engine as a picture is invented afresh: Mili came back holding another lantern (2026-11-16)."""
    low = " ".join(str(text or "").lower().split())
    return [o["id"] for o in p["library"].values() if o["kind"] == "object" and not o.get("base") and o["id"] not in skip
            and _bare(o["name"]) and re.search(r"\b" + re.escape(_bare(o["name"])) + r"\b", low)]


def people_named(p, text, skip=()):
    """The Library's people (not versions in a folder) whose name is in these words, by whole word, capitals not counted,
    and who are not already there: no one whose base is the base of anything in `skip`. Someone who is named and not
    handed to the engine as a picture is invented afresh: "the child against her shoulder, Kesari beside her" was made
    from the place and Anjana alone (hanuman, 2026-11-15)."""
    low = " ".join(str(text or "").split())
    there = {PR.base_of(p, s) for s in skip if s in p["library"]}
    return [o["id"] for o in p["library"].values() if o["kind"] == "person" and not o.get("base") and o["id"] not in there
            and o["name"].strip() and re.search(r"\b" + re.escape(o["name"].strip()) + r"\b", low, re.I)]


PLACE_BY_DEFAULT = False  # Blocking's placed canvases for a composed picture: a tick on its run card, never Make all's choice, until real pictures say otherwise
DRAFT_PX = 3_500_000      # a reference under this is a draft: H3-Image holds a face and a costume best from about 4 megapixels
_LEVEL = re.compile(r"^(?:(?:at )?eye[- ]level|level)(?: angle| camera)?$", re.I)


def _names(names):
    names = list(dict.fromkeys(names))
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _is_held(name, own, lines):
    """Whether someone is the one held by another, never the one who holds, and never because they hold a thing.
    Their own words say it of them ("in Anjana's arms", "against her shoulder", "is carried") and hold no holding verb
    ("Anjana holds Child against her left shoulder" is said by the one who holds); or the frame's words say it of their
    name: "Child in Anjana's arms", "the child against her shoulder", "holding Child", "Child is carried". A thing held
    ("a torch held high", "firewood carried on his back") says nothing of who holds it. A name followed by 's is the one
    who holds ("in Anjana's arms" holds the child, not Anjana)."""
    own = " ".join(str(own or "").split())
    if own and not HOLDING.search(own):  # a clause of their own words that opens with it: "in Anjana's arms", "Child is carried"
        opens = r"(?:" + re.escape(name) + r"\s+)?(?:(?:is|being|lies|lying|rests|resting|sleeps|sleeping|asleep|safe|nestled|tucked)\s+){0,2}(?:" + HELD.pattern + "|" + PASSIVE + ")"
        if any(re.match(opens, c.strip(), re.I) for c in re.split(r"[,;.]", own)):
            return True
    n = re.escape(name)
    said = " ".join(str(lines or "").split())
    return any(re.search(x, said, re.I) for x in (
        # the name, at most two resting words ("Child, asleep"), then where the one held is. "Anjana rocks Child in her
        # arms" is read through "rocks Child" by no pattern here, so Anjana keeps her box
        r"\b" + n + r"\b(?!'s)(?:\s+(?:is|being|lies|lying|rests|resting|sleeps|sleeping|asleep|safe|nestled|tucked|wrapped)){0,2}\s+" + HELD.pattern,
        r"\b" + n + r"\b(?!'s)\s+(?:(?:is|being)\s+)*" + PASSIVE,                      # "Child is carried", "Child held by Anjana"
        HOLDING.pattern + r"\s+(?:(?:the|her|his|their|baby|little|infant|newborn)\s+){0,2}" + n + r"\b(?!'s)"))  # "holding Child"


HOLDING = re.compile(r"\b(?:hold(?:s|ing)?|cradl(?:es|ing)|carr(?:ies|ying))\b", re.I)
PASSIVE = r"(?:held|carried|cradled)\b"  # said of the one held, right after their name: "Child is carried"


def _placed_by_name(name, lines):
    """Whether the words of the whole frame place someone by their name: a place word after the name in the clause that
    holds it ("the child against her shoulder, Kesari beside her at the right" places the child and Kesari, though only
    Anjana's line says it). A place word before the name is said of someone else: "Mili smiles at Tara" places Mili."""
    lines = str(lines or "")
    for m in re.finditer(r"\b" + re.escape(name) + r"\b", lines, re.I):
        if re.search(r"\b(?:at|to|toward|towards|beside|behind|near|with|over|past|from|of)\s+(?:the\s+)?$", lines[:m.start()], re.I):
            continue  # "Mili smiles at Tara": the place word is said of Mili, not of Tara
        start = max(lines.rfind(c, 0, m.start()) for c in ",;.") + 1
        ends = [i for i in (lines.find(c, m.end()) for c in ",;.") if i >= 0]
        end = min(ends) if ends else len(lines)
        if not lines[m.end():end].strip() and end < len(lines) and lines[end] == ",":  # "Kesari, at the right of the frame, faces her"
            more = [i for i in (lines.find(c, end + 1) for c in ",;.") if i >= 0]
            end = min(more) if more else len(lines)
        clause = lines[start:end]  # the clause the name is in, before and after it: "Beside the shelf at the right stands Kesari"
        if LN.PLACED.search(clause) or HELD.search(lines[m.end():end]):
            return True
    return False


# someone held by another is where the one who holds them is: "the child against her shoulder", "in Kesari's arms"
HELD = re.compile(r"\b(?:against (?:her|his|their|\w+'s)(?: \w+)? (?:shoulder|chest|breast)|in (?:her|his|their|\w+'s) arms?|in the crook of)", re.I)


def _clause(text, start, end):
    """The clause round a match: from the comma, semicolon or full stop before it to the one after it."""
    a = max(text.rfind(c, 0, start) for c in ",;.")
    ends = [i for i in (text.find(c, end) for c in ",;.") if i >= 0]
    return text[a + 1:min(ends) if ends else len(text)]


def waits_sentence(p, waits, card=False):
    """What Make all and the run card say of the people a plan put in a picture who did not fit in four pictures."""
    names = _names([LK._name(p, i) for i in waits])
    one = len(dict.fromkeys(waits)) == 1
    return (f"The plan puts {names} in this picture too, and four pictures go into one picture. " + (
        f"Choose who goes in: tick {names} in place of someone, or say in the words where {'they are' if not one else names + ' is'}." if card
        else "Open it and choose who goes in (Location and characters)."))


def name_in(p, item_id):
    """An item's name as it reads inside a sentence: a thing's with its first letter small ("the words name the paper
    lantern"), as a cut's action is written mid-sentence (compile._lower_first); a person's as it is."""
    from . import compile as CP
    n = LK._name(p, item_id)
    return CP._lower_first(n) if (p["library"].get(item_id) or {}).get("kind") == "object" else n


def _short(p, o):
    """A person's one-line description (the Library's "In one line"): their own, or their base's. Never made from the full one."""
    for src in (o, p["library"].get(o.get("base") or "") or {}):
        s = " ".join(str((src.get("descriptions") or {}).get("SHORT") or "").split()).rstrip(".")
        if s:
            return s
    return ""


def _plan_refs(p, it, refs, change, style, actions=None, frame=None, placed=False, added=None):
    """A picture of `it` made from other Library pictures (`refs`: item ids), in the wording a shot's still uses, so the engine
    and the Prompter read it the same way: what each picture is for, then what the frame shows, then who must be in it.
    `actions` is {item id: what that character is doing in the picture} (for a thing: where it is); `change` is the frame as
    a whole, and may be empty when every character has an action. `frame` is {size, angle, camera, light}: how close the
    camera is, where it stands, and the light of this frame. `placed` hands the engine Blocking's canvases: each one at its
    place and its size (ads/blocking.py). `added`: the ids Make all put in because the words name them."""
    from . import blocking as BL
    from . import compile as CP
    actions = {k: " ".join(str(v or "").split()).rstrip(".") for k, v in (actions or {}).items() if str(v or "").strip()}
    frame = {k: " ".join(str(v or "").split()).rstrip(".") for k, v in (frame if isinstance(frame, dict) else {}).items() if k in ("size", "angle", "camera", "light") and str(v or "").strip()}
    size = frame.get("size", "").upper()
    if size and size not in CP.SIZE_PHRASE:
        raise ValueError("Choose the frame's size from the list (EWS, WS, MWS, MS, MCU, CU or ECU), or leave it empty.")
    if size:
        frame["size"] = size
    ids = [r for r in dict.fromkeys(refs or []) if r]
    if not ids:
        raise ValueError("Choose the Library pictures this one is made from: the place, and who or what is in it.")
    order = {"place": 0, "person": 1, "object": 2}
    got = []
    for r in ids:
        o = p["library"].get(r)
        if not o and r in PR.binned(p, "items"):
            raise ValueError(f"{LK._name(p, r)} is in the bin. Restore it, or choose who goes in without it.")
        if not o or o["kind"] not in order:
            raise ValueError(f"{r} is not a picture in the Library")
        if r == it["id"]:
            raise ValueError(f"{LK._name(p, r)} cannot be its own reference. To change this picture itself, use Variant.")
        v = _approved(p, r)
        if not v:
            raise ValueError(f"{LK._name(p, r)} has no approved picture yet, so it cannot be a reference.")
        got.append((o, v))
    got.sort(key=lambda x: order[x[0]["kind"]])  # the place first, then the people, then the things; a stable sort keeps your order within each
    if len(got) > REFS_MAX:
        raise ValueError(f"At most {REFS_MAX} references go into one picture: the place, then the people and the things.")
    if sum(o["kind"] == "place" for o, _ in got) > 1:
        raise ValueError("One place at a time: a picture has one location. Take one of the places out.")
    change = " ".join(str(change or "").split()).rstrip(".")
    lines = " ".join([change] + list(actions.values()))
    # the same words with a full stop after each line: a held or place phrase in one line is never read as said of a name
    # at the end of the line before it (Kesari's "he nods" then the Child's "in Anjana's arms")
    said = ". ".join(x.rstrip(". ") for x in [change] + list(actions.values()) if x)
    # someone the plan put in this picture who did not fit (aiplan.to_plan, `waits`) is never left out unsaid: they go in as
    # a picture, or the owner's own words say where they are (then the engine draws them, as the card says below)
    waits = [i for i in (it.get("refs_plan") or {}).get("waits") or [] if i in p["library"] and i not in ids
             and not re.search(r"\b" + re.escape(p["library"][i]["name"]) + r"\b", " ".join([lines, frame.get("light", "")]), re.I)]
    if waits:
        raise ValueError(waits_sentence(p, waits, card=True))
    for o, _ in got:  # every character says what they are doing: in their own box, or by name in the line about the frame or in someone else's
        if o["kind"] == "person" and not actions.get(o["id"]) and not re.search(r"\b" + re.escape(o["name"]) + r"\b", lines, re.I):
            raise ValueError(f"Say what {o['name']} is doing in the picture: fill in the box under {LK._name(p, o['id'])}.")
    if not change and not any(actions.get(o["id"]) for o, _ in got):
        raise ValueError("Say what the picture shows: who is where, and what they are doing.")
    place_o, place = next(((o, v) for o, v in got if o["kind"] == "place"), (None, None))
    people = [o for o, _ in got if o["kind"] == "person"]
    # ---- Blocking's placed canvases (a tick on the run card): the place as the frame cuts it, and each one at its place and size
    bl = None
    # someone carried or lying (a newborn in her arms) has no box of their own: a box stands them on the ground between
    # the others. Their picture goes in whole, and the words say whose arms they are in.
    carried = {o["id"] for o in people if SZ.lies(p, o["id"]) or _is_held(o["name"], actions.get(o["id"]), said)}
    # the words Blocking reads: each one's own line, with their name ("Mili is sitting ... the paper lantern in her lap")
    bwords = " ".join(_doing(o["name"], actions[o["id"]]) if o["kind"] == "person" else f"{o['name']} is {actions[o['id']]}" for o, _ in got
                      if o["kind"] != "place" and o["id"] not in carried and actions.get(o["id"])) or change
    if placed and place_o and size not in CP.CLOSE_SIZES:
        # each action belongs to one person: their pose is read from the whole of it ("Meera is at ... She kneels upright")
        bl = BL.auto_for(p, size, bwords, [o["id"] for o, _ in got if o["kind"] != "place" and o["id"] not in carried], place_o["id"],
                         subject=next((o["name"] for o in people if o["id"] not in carried), ""),
                         own={o["id"]: actions[o["id"]] for o in people if o["id"] not in carried and actions.get(o["id"])})
    who, words_w, size_w, placing = [], [], [], []  # the warnings, in the order a run card reads them: who is in the picture, then the words, then sizes
    inputs, jobs, present = [], [], []
    # a thing in the hands of someone placed in the frame has no box (blocking.auto_for): its own picture, and the words say whose hands
    hands = (bl or {}).get("held") or {}
    holder = lambda o: p["library"][hands[o["id"]]]["name"] if o["id"] in hands else ""
    for n, (o, v) in enumerate(got, 1):
        one = {"item": o["id"], "n": v["n"], "file": v["file"], "sha256": v["sha256"], "width": v.get("width"), "height": v.get("height")}
        box = (bl.get("boxes") or {}).get(o["id"]) if bl else None
        if o["kind"] == "place":
            if bl and bl.get("frame"):
                one["crop"] = list(bl["frame"])
                jobs.append(f"Picture {n} is the place as this picture frames it, {CP.PLACE_WIDE}")
            else:  # partly kept in a frame closer than its own view: its look, and the parts the words name (compile.place_job)
                jobs.append(f"Picture {n} is the place, {CP.place_job(size, CP.named_parts(p, o, said), n)}")
        elif box:
            one.update(box={k: box[k] for k in ("x", "y", "h")}, kind=o["kind"])
            jobs.append(f"Picture {n} " + CP.shown_sentence(o["kind"], o["name"], [x["name"] for x in people]).replace("in the pose of this shot", "in the pose described below"))
            placing.append(f"{o['name']} is placed {BL.where(box)}, {max(1, round(100 * box['h']))} per cent of the frame's height.")
            if box.get("guess"):
                size_w.append(f"{o['name']} is placed at a guessed size. Set the real size (Library, Sizes) first.")
        elif o["kind"] == "person":
            big = CP_scale(p, o) if SZ.of(p, o["id"])[1] != "set" else ""
            jobs.append(f"Picture {n} is {SZ.mid(o['name'])}, {CP.PERSON_KEPT} Take only the character from this picture, in the pose described below, lit by the place."
                        + (f" In this film {SZ.mid(o['name'])} is {big}." if big else ""))
        else:
            # where it is held, in the words Blocking read when it found the holder: never a phrase it did not find
            jobs.append(CP.thing_sentence(n, o["name"], holder=holder(o), names=[x["name"] for x in people], words=bwords))
        if bl and o["id"] in carried:
            size_w.append(f"{o['name']} is carried or lying down, so {o['name']} is not placed: the picture of {o['name']} goes in whole.")
        elif bl and o["kind"] != "place" and not box and not holder(o):
            size_w.append(f"{o['name']} would be far larger than this frame, so {o['name']} is not placed: the picture of {o['name']} goes in whole.")
        if o["kind"] == "person":
            present.append(f"{CP._cap(o['name'])} is clearly in the frame.")
        inputs.append(one)
    # ---- who is in the picture
    given = [o["id"] for o, _ in got]
    for pid in [i for i in (added or []) if i in given]:
        who.append(f"{p['library'][pid]['name']}'s picture was added because the words name {name_in(p, pid)}.")  # a thing's name small mid-sentence
    told = " ".join([lines, frame.get("light", "")])
    for pid in people_named(p, told, skip=given):
        n = p["library"][pid]["name"]
        who.append(f"The words name {n}, who is not one of the pictures this is made from, so the engine will draw its own {n}. Tick {n} under People"
                   + (", or take the name out of the words." if _approved(p, pid) else f" once a picture of {n} is approved."))
    for tid in things_named(p, lines, skip=set(given)):
        # with four pictures in, a tick is refused (REFS_MAX): the advice is one that can be followed
        who.append(f"The words name {name_in(p, tid)}, which is in the Library and is not one of the pictures this is made from, so the engine will invent its own. "
                   + ("Four pictures are already in: take one out to add it, or leave it to the words." if len(got) >= REFS_MAX
                      else "Tick it under Things." if _approved(p, tid) else "Approve a picture of it, then tick it under Things."))
    asked = {PR.base_of(p, o["id"]) for o in people}
    for o in LN.unmarked(p):  # a person nobody has marked either way, in a film with a sacred figure: asked, never guessed
        if o["id"] in asked:
            who.append(LN.sacred_question(o["name"]))
    if not place_o and (people or len(got) > 1):
        who.append("No place is among the references, so the background is the engine's to invent. Add the place to fix the location.")
    asks = LN.people_in_look((p.get("text") or {}).get("style")) if not people else []
    if asks:
        who.append(f"The film's look says \"{asks[0]}\" and nobody is among the references. That word can add a person: reword the look (Story, Look and places) or take it out of the prompt below.")
    # ---- the words
    lost = [o["name"] for o in people if not LN.PLACED.search(actions.get(o["id"]) or change) and not _placed_by_name(o["name"], said)]
    if lost:
        words_w.append(f"The wording does not say where {' or '.join(dict.fromkeys(lost))} is in the frame. Say it (for example: at the edge of the pond, small in the frame). "
                       "A picture that leaves it out can come back without them.")
    # someone the words seat or kneel whose picture shows them standing; a seat at the far edge of the place in a close frame (The Red Kite, M2 and M7)
    words_w += BL.pose_notes(p, said, [o["id"] for o in people], size, place_o["id"] if place_o else None, own=actions)
    if not size:
        words_w.append("Say how close the camera is: choose a size under The frame.")
    elif size in CP.CLOSE_SIZES and place_o:
        words_w.append("A close frame is better made as the shot's still: the place's picture brings its wide view with it.")
    if size in ("MWS",) + CP.CLOSE_SIZES and place_o and not (bl and bl.get("frame")):
        # The Red Kite (2026-11-19): a medium wide frame from the place's whole wide picture put Dadu on top of the parapet,
        # where its layout had room. A crop of the place's picture keeps a closer frame in the real place (Blocking).
        view = " ".join(str(place_o.get("view") or (p["library"].get(place_o.get("base") or "") or {}).get("view") or "").split()).rstrip(".")
        if not view or frame.get("camera", "").lower() != view.lower():
            words_w.append(f"This frame is closer than the place's own picture ({(view[:1].lower() + view[1:]) if view else 'its wide view'}), and that picture goes in whole. "
                           "The engine brings back its wide view and draws people where its layout has room. Tick 'Place each one at its size (Blocking)' to cut the place to this frame.")
    bare = [o["name"] for o in people if not _short(p, o)]
    if bare:
        one = len(dict.fromkeys(bare)) == 1
        words_w.append((f"{bare[0]} has no one-line description, so only the picture says who {bare[0]} is" if one else f"{_names(bare)} have no one-line description, so only their pictures say who they are")
                       + f": Edit {bare[0]}, In one line.")
    in_look = LN.scene_in_look(style)
    if in_look:
        words_w.append(f"The film's look names {_names(in_look[:6])}. It goes into this picture whole and can colour it against its own light: "
                       "keep the look to how the film is made (Story, Look and places).")
    # ---- sizes
    for o, v in got:
        if o["kind"] != "place" and SZ.of(p, o["id"])[1] != "set" and not ((bl or {}).get("boxes") or {}).get(o["id"]):
            size_w.append(f"No size is set for {o['name']}, so the picture cannot be told how big {o['name']} is beside the others: Library, Sizes.")
        if o["kind"] == "person" and v.get("width") and v.get("height") and v["width"] * v["height"] < DRAFT_PX:
            size_w.append(f"{o['name']}'s picture is a draft ({v['width']} x {v['height']}). Faces and costume hold better from a full-size picture: make it again at full size first.")
    said = [change[0].upper() + change[1:] + "."] if change else []
    for o, _ in got:
        if actions.get(o["id"]):
            said.append(_doing(o["name"], actions[o["id"]]) if o["kind"] == "person" else f"{o['name']} is {actions[o['id']][0].lower() + actions[o['id']][1:]}." if o["kind"] == "object"
                        else actions[o["id"]][0].upper() + actions[o["id"]][1:] + ".")
    if bl:
        W, H = PS.size(p, "still")  # the frame Blocking cuts from the place's picture is the film's shape
    elif place:
        W, H = _fit(p, place.get("width"), place.get("height")) or PS.size(p, it["kind"])
    else:
        W, H = PS.size(p, it["kind"])
    sw, sh = PS.size(p, "still")
    upright = str(p.get("aspect") or "9:16") == "9:16" and abs((W / float(H)) / (sw / float(sh)) - 1.0) <= 0.02  # the shape is said only when it is true
    if size:
        angle = frame.get("angle", "")
        framed = f"The frame is {CP.SIZE_PHRASE[size]}" + (f", {angle}" if angle and not _LEVEL.match(angle) else "") + (f": {frame['camera']}" if frame.get("camera") else "") + "."
    else:
        framed = "The frame is this:" if said else ""
        if frame.get("camera"):
            said.append(f"The camera is {frame['camera']}.")
    shorts = [f"{o['name']}: {_short(p, o)}." for o in people if _short(p, o)]
    light = f"The light in this frame: {frame['light']}." if frame.get("light") else ""
    if not light and not place_o:
        own = _sentence(((p.get("text") or {}).get("lights") or {}).get(it.get("light"))) if it.get("light") else ""
        light = f"The light: {own}" if own else ""
    ids_in = [i["item"] for i in inputs]
    prompt = " ".join(x for x in ["One film frame" + (", vertical 9:16" if upright else "") + ".", " ".join(jobs), respect(p, [o for o, _ in got], posed=False), SZ.sentence(p, ids_in),
                                  SZ.place_sentence(p, place_o["id"], ids_in) if place_o else "", framed, " ".join(said), " ".join(present), " ".join(shorts), light, style] if x)
    out = {"recipe": "refs", "label": RECIPES["refs"][4], "prompt": " ".join(prompt.split()), "inputs": inputs, "width": int(W), "height": int(H),
           "finisher": "as_made", "step": "frames", "engine": None, "box": None, "change": change, "actions": {i["item"]: actions[i["item"]] for i in inputs if actions.get(i["item"])},
           "new_design": False, "warnings": who + words_w + size_w, "frame": frame or None}
    if bl:
        out.update(blocking=bl, placing=placing)
    return out


# ---------------------------------------------------------------- a three-view sheet (for clips made from reference pictures)
# A person on one sheet as the filmmaker's picture shows it (2026-11-20): a large head-and-shoulders close-up on the left, the
# whole figure from the front in the middle and from behind on the right, the same face, hair, costume and props in each.
# A thing the same way: a large three-quarter view, then straight from the front and from behind. A reference clip of a
# shot that has not chosen another version uses the approved sheet (links.ref_items), and its prompt names the panels
# (compile._ref_plain). Stills, Blocking and composed pictures keep the single picture: H3-Image lays every picture over
# the frame, and a sheet would come back as three people. The internal key stays "turnaround" (the first name of it).
SHEET_KINDS = {"person": "person", "object": "thing"}
SHEET_CLEAN = "A clean sheet with only the three drawings on it"
_STANDS = re.compile(r"\bstand(?:s|ing)?\b", re.I)


def sheet_of(p, base_id):
    """The three-view sheet in this person's or thing's folder, or None."""
    base = PR.base_of(p, base_id)
    return next((it for it in p["library"].values() if it.get("base") == base and it.get("turnaround")), None)


def ensure_sheet(p, item_id):
    """The Library item for a three-view sheet: the one in the folder, or a new version in it, marked as a sheet."""
    base = PR.base_of(p, item_id)
    b = p["library"][base]
    if b["kind"] not in SHEET_KINDS:
        raise ValueError("A three-view sheet is made for a person or a thing")
    it = sheet_of(p, base)
    if not it:
        it = PR.add_follower(p, base, "turnaround sheet", "")  # the id keeps the first name: CH_MEERA_TURNAROUND_SHEET
        it["turnaround"] = SHEET_KINDS[b["kind"]]
    return it


def not_standing(p, it):
    """When a person's reference picture keeps the default line (one standing figure) and the words describe a newborn or
    an animal: (the word, how the picture is better shown). None otherwise, and for a group (sheet_group)."""
    if it.get("kind") != "person" or sheet_line(p, it) != SHEET or sheet_group(p, it):
        return None
    m = _NOT_STANDING.search(". ".join([it["name"], re.split(r"(?<=[.!?;:])\s+", PR.full_text(p, it).strip())[0]]))
    if not m:
        return None
    w = m.group(0).lower()
    return w, ("One newborn, whole body, lying in its wrap, turned toward the viewer, seen level from the side" if w in _CARRIED
               else f"One {w}, its whole body filling the frame, seen from the side")


def sheet_group(p, it):
    """Whether a person's words read as a group (a swarm, a crowd, villagers) and nothing says how its picture shows them:
    a three-view sheet of "the one in Picture 1" would make one figure of it, so the film setting does not ask for one."""
    base = p["library"].get(it.get("base") or "") or it
    return base.get("kind") == "person" and sheet_line(p, base) == SHEET and bool(LN.GROUP_WORDS.search(base["name"] + " " + PR.full_text(p, base)))


def standing_sheet(p, base):
    """Whether a person's sheet shows them standing (arms a little away from the body): the default sheet line and words
    that do not describe a newborn or an animal, or a line of their own that stands them. A firefly, a horse or a
    newborn gets the three views without the arms."""
    line = sheet_line(p, base)
    if line != SHEET:
        return bool(_STANDS.search(line))
    return not _NOT_STANDING.search(". ".join([base["name"], re.split(r"(?<=[.!?;:])\s+", PR.full_text(p, base).strip())[0]]))


def sheet_from(p, base_id, use=None):
    """The picture of the person or thing a sheet is drawn from: version `use` (Make all: the design it has just made),
    else the approved one. -> the version, or None."""
    it = p["library"][base_id]
    if use is not None:
        return next((v for v in it["versions"] if v["n"] == use and v.get("file")), None)
    return _approved(p, base_id)


def sheet_made_from(p, base_id, sha):
    """Whether the folder's sheet has a version drawn from the picture with this sha256."""
    sh = sheet_of(p, base_id)
    return bool(sh and sha and any(((v.get("inputs") or {}).get("items") or {}).get(sh["base"]) == sha for v in sh["versions"] if v.get("file")))


def _plan_turnaround(p, it, use=None):
    """What a run of the three-view sheet would do: the base's own picture as Picture 1 (its approved one, or version
    `use`), H3-Image (step cast). The words are the base's description as its design used them, so the sheet does not
    rest on Picture 1 alone. `use` "pending": the design Make all is about to make (for its list only: no file yet)."""
    if not it.get("base") or it.get("turnaround") not in SHEET_KINDS.values():
        raise ValueError("A three-view sheet is started from a person or a thing: open it and press Make the three-view sheet")
    base = p["library"][it["base"]]
    if use == "pending":
        W0, H0 = PS.size(p, base["kind"])
        v = {"n": None, "file": None, "sha256": None, "width": W0, "height": H0}
    else:
        v = sheet_from(p, base["id"], use)
    if not v:
        raise ValueError(f"{base['name']} needs an approved picture first: it is Picture 1 of the sheet" if use is None
                         else f"{base['name']} has no version {use} to draw the sheet from")
    from . import compile as CP
    look, _ = LN.look_for_sheet((p.get("text") or {}).get("style"))
    full = _sentence(PR.full_text(p, base))
    warnings = []
    if it["turnaround"] == "person":
        if standing_sheet(p, base):
            views = ("Three views side by side on one sheet: on the left a large head-and-shoulders close-up; in the middle a full-body front view, "
                     "standing with the arms held a little away from the body; on the right a full-body back view in the same pose.")
            opening = "A three-view character sheet of the one in Picture 1, with the same face, hair, costume and props in every view."
        else:  # a firefly, an animal or a newborn: the views fit what it is, and no arms are asked for
            ns = not_standing(p, base)
            # the default line stands a figure up: a newborn or an animal left on it is shown as the design's advice says
            how = ns[1] if ns else sheet_line(p, base)
            views = (f"How it is shown: {_sentence(how)} Three views side by side on one sheet, each fitting what it is: "
                     "on the left a large close view, in the middle the whole body from the front, on the right the whole body from behind.")
            opening = "A three-view sheet of the one in Picture 1, the same in every view."
            if ns:
                warnings.append(f"{base['name']}'s reference picture keeps the line for one standing figure, and the words describe {'an' if ns[0][0] in 'aeiou' else 'a'} {ns[0]}, "
                                f"so this sheet says \"{ns[1]}\". To say it in your own words: Edit {base['name']}, How the reference picture shows them.")
        if sheet_group(p, base):
            warnings.append(f"{base['name']} reads as a group, and a three-view sheet shows one figure, so it can come back as one person. "
                            "A group is better described in its place's words (Story, Look and places). To keep it, say how the picture shows it: "
                            f"Edit {base['name']}, How the reference picture shows them.")
        if any(o["id"] == base["id"] for o in LN.unmarked(p)):
            warnings.append(LN.sacred_question(base["name"]))
        prompt = f"{opening} {full} {views} {respect(p, [base])} {SHEET_CLEAN}, on a plain warm off-white background, in flat even light. {look}"
    else:
        people = [x["name"] for x in p["library"].values() if x.get("kind") == "person"]
        prompt = (f"A three-view model sheet of {CP._the(base['name'], people)} in Picture 1, with the same shape, proportions, material and colours in every view. "
                  f"{full} Three views of the whole thing side by side on one sheet: on the left a large three-quarter view; in the middle a straight front view; "
                  f"on the right a straight back view, the same size as the front view. {SHEET_CLEAN}, on a plain light background, in flat even light. {look}")
    W, H = PS.size(p, "sheet")
    return {"recipe": "turnaround", "label": RECIPES["turnaround"][4], "prompt": " ".join(prompt.split()),
            "inputs": [{"item": base["id"], "n": v["n"], "file": v["file"], "sha256": v["sha256"], "width": v.get("width"), "height": v.get("height")}],
            "width": int(W), "height": int(H), "finisher": "as_made", "step": "cast", "engine": None, "box": None, "change": "", "new_design": False,
            "warnings": warnings,  # only what is to be looked at in the words: what the sheet is for is said in `about`
            "about": f"The sheet arrives as a draft in {base['name']}'s folder. Once it is approved, clips made from reference pictures use it in place of "
                     f"{base['name']}'s picture, unless a shot chooses another version (Which version). Stills keep the single picture."}


def plan(p, item_id, recipe, parent=None, change="", angle=None, new_design=False, box=None, keep_detail=True, refs=None, actions=None, frame=None, placed=False, added=None, use=None):
    """-> {recipe, label, prompt, inputs: [{item, n, file, sha256, width, height}], width, height, finisher, step, engine, warnings}.
    Raises ValueError with a plain reason when the recipe cannot be used yet. `use`: a three-view sheet's base version
    (Make all draws it from the design it has just made); every other recipe ignores it."""
    if recipe not in RECIPES:
        raise ValueError(f"unknown recipe {recipe}")
    kinds, needs_parent, finisher, step, label = RECIPES[recipe]
    it = p["library"][item_id]
    if recipe == "angle":  # a moved view of a place, and nothing else: started from its own dialog
        return _plan_move(p, it, parent)
    if it["kind"] not in kinds:
        raise ValueError(f"{label.split(':')[0]} is not for a {it['kind']}")
    text = p.get("text") or {}
    style = _sentence(text.get("style"))
    if recipe == "refs":
        return _plan_refs(p, it, refs, change, style, actions, frame=frame, placed=placed, added=added)
    if recipe in ("turn", "wide"):
        from . import placeset as ST
        return (ST.plan if recipe == "turn" else ST.plan_wide)(p, it, text.get("style"))
    if recipe == "turnaround":
        return _plan_turnaround(p, it, use)
    change = " ".join(str(change or "").split()).rstrip(".")
    rel = relatives(p, item_id)
    inputs, warnings, engine, first_part = [], [], None, ""
    base = it.get("base") if it.get("base") in rel else None
    if base and not change and recipe in ("variant", "state"):
        change = " ".join(str(it.get("differs") or "").split()).rstrip(".")  # what is different about this follower
    if needs_parent:
        # a follower starts from its base while it has no picture of its own, or when the base's picture has moved on
        from_base = base and recipe in ("variant", "state", "relight") and (not _approved(p, item_id) or LK.item_state(p, item_id)["state"] == "needs_redoing")
        pid = parent or (base if from_base else (item_id if _approved(p, item_id) else (rel[0] if rel else None)))
        v = _approved(p, pid) if pid else None
        if not v:
            raise ValueError(f"{label.split(':')[0]} starts from an approved picture, and {LK._name(p, pid) if pid else LK._name(p, item_id)} has none yet. "
                             "Make a design first, or add your own picture.")
        inputs.append({"item": pid, "n": v["n"], "file": v["file"], "sha256": v["sha256"], "width": v.get("width"), "height": v.get("height")})
        W, H = _fit(p, v.get("width"), v.get("height")) or PS.size(p, it["kind"])
    else:
        if rel and not new_design:
            raise ValueError(f"{LK._name(p, item_id)} should be made from {', '.join(LK._name(p, r) for r in rel)} so they match: use Variant, State or Relight. "
                             "Tick 'a new design' only if it really is a different thing.")
        W, H = PS.size(p, it["kind"])
        step = DESIGN_STEP[it["kind"]]
        if not rel and not any(o["kind"] == it["kind"] and o["id"] != item_id and _approved(p, o["id"]) for o in p["library"].values()):
            warnings.append("This is the first picture of its kind here, so it sets the look the next ones follow.")

    if recipe == "design":
        if it["kind"] == "place":
            # the item's own words first (the box the Library's Edit shows), else the film's shared words for the place: the
            # two dawn places of a film planned in one night's words were briefed "under a clear night sky" (hanuman, 2026-11-15)
            # in an imported film only once the planner or the owner wrote them (project.own_words_first): ep01_v3's imported
            # place would bring back the old app's ban list
            first = PR.own_words_first(it, p)
            lay = _sentence(PR.place_text(p, it) if first else (text.get("places", {}).get(it.get("place")) or it.get("description")))
            if not lay:
                raise ValueError(f"{LK._name(p, item_id)} needs a description of the place first")
            light = _sentence(text.get("lights", {}).get(it.get("light")))
            here = _sentence(it.get("light_here"))  # how that light falls in THIS place: the film's sentence for a light is true wherever it is seen
            view = " ".join(str(it.get("view") or "").split()).rstrip(".") or "Wide three-quarter view"  # the camera line is the item's own, as a person's sheet is
            # says what IS in view. "An empty place with nobody in it" named people, and a named thing tends to appear.
            prompt = f"{lay} {light} {here} Only the place itself is in view. {style} {view}, vertical 9:16."
            own, shared = " ".join(PR.full_text(p, it).split()), " ".join(str(text.get("places", {}).get(it.get("place")) or "").split())
            if own and shared and own.rstrip(".") != shared.rstrip("."):
                other = shared if first else own
                warnings.append("This place has two descriptions. " + (f"This picture uses the Library's (Edit {LK._name(p, item_id)}). The film's shared words (Story, Look and places) say: "
                                                                        if first else f"This picture uses the film's shared words (Story, Look and places). The Library's (Edit {LK._name(p, item_id)}) say: ")
                                + f"\"{' '.join(other.split()[:20])}{'...' if len(other.split()) > 20 else ''}\"")
            in_look = LN.scene_in_look(text.get("style"))
            if in_look:  # places, stills and clips keep the whole look (2026-11-16): it is said, and never cut by rule
                warnings.append(f"The film's look names {_names(in_look[:6])}. It goes into this picture whole and can colour it against its own light: "
                                "keep the look to how the film is made (Story, Look and places).")
            if not SZ.measure_of(p, item_id):
                warnings.append(f"No measure is set in {LK._name(p, item_id)}, so people cannot be drawn to scale in it: Library, Sizes.")
            asks = LN.people_in_look(text.get("style"))
            if asks:
                warnings.append(f"The film's look says \"{asks[0]}\". In a picture of a place that can add a person. "
                                "Reword the look so it describes the drawing only (Story, Look and places), or take the word out of the prompt below.")
        elif it["kind"] == "person":
            full = PR.full_text(p, it)
            if not full:
                raise ValueError(f"{LK._name(p, item_id)} needs a description first")
            look, left = LN.look_for_sheet(text.get("style"))
            prompt = f"{sheet_line(p, it)}: {_sentence(full)} {respect(p, [it])} {GREY} {look}".strip()
            if sheet_line(p, it) == SHEET and LN.GROUP_WORDS.search(it["name"] + " " + full):
                warnings.append(f"{LK._name(p, item_id)} reads as a group, and this picture is framed as one standing figure, so it can come back as a person. "
                                "A group is better described in its place's words (Story, Look and places) than kept as a character. "
                                "To keep it here, say how the picture shows it: Edit, How the reference picture shows them.")
        else:
            if not PR.full_text(p, it):
                raise ValueError(f"{LK._name(p, item_id)} needs a description first")
            look, left = LN.look_for_sheet(text.get("style"))
            prompt = f"{_sentence(PR.full_text(p, it))} The object alone, centred. {GREY} {look}".strip()
        if p.get("art_direction") and not (it.get("prompter",{}).get("picture:design") or {}).get("accepted"):
            from . import art_direction
            board=art_direction.approved(p)
            if board:
                prompt+=" "+_sentence(board["texture"])
                design=p["art_direction"].get("development",{}).get("designs",{}).get(item_id)
                if design and not it.get("locked") and not it.get("approved"):
                    prompt+=" Material treatment within the given design and colours. "+_sentence(design)
        if it["kind"] != "place" and left:
            warnings.append(f"The film's look also names {', '.join(left[:5])}. Those parts are left out of this picture: it is one thing on plain grey in flat light, "
                            "and a scene's light or palette would tint the thing itself. They belong in the words for each light and place (Story, Look and places).")
        if it["kind"] != "place":  # said before the press, and written nowhere: the words, the sheet, the size, and whether this is a sacred figure
            warnings += [n["text"] for n in LN.words_notes(p, it)]
            ns = not_standing(p, it)
            if ns:
                w, eg = ns
                warnings.append(f"This picture is framed as one standing figure, and the words describe {'an' if w[0] in 'aeiou' else 'a'} {w}. Say how the reference picture shows them: "
                                f"Edit {LK._name(p, item_id)}, How the reference picture shows them (for example: {eg}).")
            cm, src = SZ.of(p, item_id)
            if src != "set":
                warnings.append(f"No size is set for {LK._name(p, item_id)}; " + (f"the Studio's guess is {cm:g} cm and is in no picture until you accept or change it: Library, Sizes."
                                                                                   if cm else "set it so pictures can show how big it is beside the others: Library, Sizes."))
            if it["kind"] == "person" and any(o["id"] == PR.base_of(p, item_id) for o in LN.unmarked(p)):
                warnings.append(LN.sacred_question(it["name"]))
    elif recipe == "variant":
        if not change:
            raise ValueError("say the one thing that changes")
        prompt = f"The same picture as Picture 1 with one change: {change}. Everything else stays exactly as it is."
    elif recipe == "state":
        if not change:
            raise ValueError("say what changes (for example: soaked by rain, fur dark and flattened)")
        who = "character" if it["kind"] == "person" else "object"
        sheet = sheet_line(p, it, short=True) if it["kind"] == "person" else ""
        from . import blocking as BL  # imported here, as in _plan_refs (blocking imports this module)
        if sheet and (BL._SITS.search(change) or BL._KNEELS.search(change)):
            # a sitting or kneeling version is not told to stand: the sheet's pose clauses go (The Red Kite, 2026-11-19, N2)
            sheet = ", ".join(c for c in sheet.split(",") if not re.search(r"\b(standing|stands|arms a little away)\b", c, re.I)).strip(" ,")
        # a person keeps the face and costume; a thing has neither, and is kept by its shape, material and colours (N6)
        kept = "the same face, proportions and costume" if it["kind"] == "person" else "the same shape, proportions, material and colours"
        prompt = (f"The same {who} as Picture 1: {kept}. One change: {change}. "
                  f"{sheet + '. ' if sheet else ''}{GREY}")
    elif recipe == "relight":
        light = change or (text.get("lights", {}).get(it.get("light")) or "").rstrip(".") or (" ".join(str(it.get("differs") or "").split()).rstrip(".") if base else "")
        if not light:
            raise ValueError("say the new light (for example: soft dawn, cool and low from the left)")
        prompt = f"Relight Picture 1: {light}. Every object, shape and position stays exactly as it is; only the light and colour change."
        if not keep_detail:
            # The detail finisher takes the fine detail from the parent, and rain, snow or fog ARE fine detail: it put the
            # rain back into a morning relight (2026-11-15). This one keeps the picture as the engine made it, at the parent's size.
            finisher = "resize"
    elif recipe == "face":
        prompt = f"A close-up of the face of the character in Picture 1, the same face exactly, looking at the viewer. {respect(p, [it])} {GREY}"
        W, H = PS.size(p, "face")
        # The parent is a whole figure and this picture is square. The graph would cut the figure to a square about its
        # middle, and the head is above that: so the run gives the engine the head and shoulders (edit.first_picture).
        first_part = "head"
    else:  # region
        if not change:
            raise ValueError("say what the painted area should become")
        if not box:
            raise ValueError("paint the area to change first")
        prompt = f"Edit Picture 1: {change}. Everything around it stays as it is."
        W, H = ED.fit_size(box[2] - box[0], box[3] - box[1], **PS.fit(p, box=True))
    out = {"recipe": recipe, "label": label, "prompt": " ".join(prompt.split()), "inputs": inputs, "width": int(W), "height": int(H),
           "finisher": finisher, "step": step, "engine": engine, "box": list(box) if box else None, "change": change,
           "new_design": not needs_parent, "warnings": warnings}
    if first_part:  # which part of the first picture the engine is given, when its shape is not the output's (edit.first_picture)
        out["first_part"] = first_part
    return out


def for_engine(prompt, family):
    """MiniMax H3-Image names its pictures <Picture 1>, <Picture 2>; the other engines read plain 'Picture 1'."""
    import re
    if family in ("minimax_h3_image", "p_h3_image"):
        return re.sub(r"(?<!<)\bPicture (\d+)\b(?!>)", r"<Picture \1>", prompt)
    return prompt


def picture_count(pl):
    """Count the files blocking.render sends, including a composite as one file."""
    inputs = pl.get("inputs") or []
    if pl.get("collage"):
        return 1 + len(pl.get("support") or []) + int(bool(pl.get("anchor"))) + sum(bool(i.get("box")) if i.get("kind") == "person" else
                       i.get("kind") == "object" and not i.get("box") for i in inputs)
    return len(inputs)+len(pl.get("support") or [])


def unavailable_picture(engines, pl):
    count = picture_count(pl)
    ready = [e for e in engines if e.get("usable") and pl["step"] in e.get("steps", [])]
    if ready and count > max(int(e.get("max_refs") or 1) for e in ready):
        best = max(ready, key=lambda e: int(e.get("max_refs") or 1))
        return (f"This frame needs {count} reference pictures. {best['label']} supports "
                f"{best.get('max_refs') or 1}. Review the opening frame or choose a compatible engine.")
    for engine in engines:
        if (engine["id"] == "ideogram_46_dev" and not engine.get("usable") and engine.get("why")
                and pl["step"] in engine.get("steps", []) and not pl.get("engine")):
            return "Ideogram 4.6 Dev: " + engine["why"]
    return "No engine on this computer can make this picture yet."


def pick_engine(engines, pl):
    """The engine for a plan: the one a recipe names, else the first usable one offered for its step that can take
    its inputs (a text-only design needs an engine that works without a picture)."""
    if pl.get("engine"):
        return next((e["id"] for e in engines if e["id"] == pl["engine"]), None)
    # MiniMax H3-Image first when it is installed and authorized (the owner's choice, 2026-11-14); then the bake-off's order
    order = {"world": ("minimax_h3_image", "flux2_klein_4b", "qwen_edit_2511"), "cast": ("minimax_h3_image", "qwen_edit_2511", "flux2_klein_4b"),
             "fix": ("minimax_h3_image", "qwen_edit_2511", "mage_flow_edit_turbo"), "frames": ("minimax_h3_image", "qwen_edit_2511", "flux2_klein_4b")}
    usable = [e for e in engines if e.get("usable") and pl["step"] in (e.get("steps") or [])]
    if not pl["inputs"]:
        usable = [e for e in usable if e.get("family") not in ("qwen_edit", "mage_edit")]
    usable = [e for e in usable if picture_count(pl) <= int(e.get("max_refs") or 1)]
    for want in order.get(pl["step"], ()):  # the bake-off's choice first
        if any(e["id"] == want for e in usable):
            return want
    return usable[0]["id"] if usable else None
