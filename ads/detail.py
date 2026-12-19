"""The tiniest detail of a clip prompt: what The Red Kite taught (docs/RED_KITE_LESSONS.md), as rules.

Every lesson of The Red
Kite was a detail the engine got wrong while the words left it out, and got right once the words said it. This module
does two things, both from the project's data only:

  1. the sentences the app writes itself, word for word (the Prompter keeps them):
       - hands_sentences  one sentence for a person holding two things: which hand, the side of the frame that hand is on
                          (only when the facing says toward or away from the camera) and each thing's look (H1);
       - depth_sentences  when the place's own words put a part that spans across (a line, a rope, a railing) in a
                          nearer band than the part a person is at: what passes in front of whom (D1);
       - look_sentences   a thing the action names by its Library name gets its short look (form and colour) once (H1, M4);
       - opening_note     a clip that opens on a frame of another shot keeps that frame's size (C1);
  2. check(): a detail check, advice only, on the clip card, in lint and after a Prompter refine. Each line says what is
     missing and where to add it (Edit the shot, the Library words).

Nothing is guessed: a side, a hand, a depth or a direction comes only from the shot's words, the Library words, the
place's words or the owner's fields (Edit the shot). When it cannot be known, no sentence is written and the check asks.
Pure: reads the project dict.
"""
import re

from . import blocking as BL
from . import lint as LN
from . import links as LK
from . import project as PR

# ---------------------------------------------------------------- reading the words
_SENT = re.compile(r"(?<=[.!?])\s+")
HELD_SIDES = ("right", "left")
SPANS = re.compile(r"\b(?:line|lines|rope|ropes|railing|railings|rail|rails|fence|wire|wires|cable|cables|clothesline|washing|net|chain|banister|balustrade|curtain)\b", re.I)
_HUNG = re.compile(r"\bhung with\b|\bhanging\b|\bhangs\b", re.I)
RANK = {"foreground": 0, "middle": 1, "far_edge": 2, "far": 3}  # nearer the camera first, as the place's own words put each part
SAID_DEPTH = re.compile(r"\bbetween (?:\w+ ){0,2}and the camera\b|\bpass(?:es)? in front of\b|\bnearer (?:to )?the camera than\b|\bin front of (?:her|him|them)\b", re.I)
EACH_HAND = re.compile(r"\bone thing in each hand\b|\bin (?:his|her|their|\w+['’]s) (?:right|left) hand, on the (?:right|left) of the frame\b", re.I)
ONE_OTHER = re.compile(r"\bin one hand\b[^.;]*\bin the other\b", re.I)
_POSE_TAIL = re.compile(r",\s*(?:standing|lying|resting|sitting|hanging|leaning|propped|set|laid)\b[^,]*$", re.I)
AWAY = ("away from the camera",)
TOWARD = ("toward the camera",)
BACK_VIEWS = ("back", "three-quarter back")
_BACK_WORDS = re.compile(r"\b(?:with )?(?:his|her|their|its|\w+['’]s) back to the camera\b", re.I)
FACING_SAID = re.compile(r"\b(?:faces?|facing|turned|turns? (?:to|toward|towards)|back to the camera|three-quarter|in profile|from behind|from the front|"
                         r"toward the camera|towards the camera|away from the camera|frame (?:left|right))\b", re.I)
# fine hand work: the engine moves in close to show it when the figures are small (C1 of The Red Kite)
FINE = re.compile(r"\b(?:ties|tying|knotting|threads (?:the|a)|sews|sewing|stitches|stitching|writes|writing|pastes|pasting|smooths|smoothing|"
                  r"unbuttons|untangles|untangling)\b", re.I)
# a word that changes a thing's state in the shot's own action (present tense: an adjective such as "mended" says a state, not a change)
CHANGE = re.compile(r"\b(?:tears|rips|breaks|smashes|mends|repairs|patches|pastes|glues|soaks|spills|cracks|snaps|stains)\b|"
                    r"\bburns (?:through|up|away|down|out|a hole)\b|\bburns (?:the|a|an|his|her|its|their)\b|\bis burnt\b|"
                    r"\bpresses\b.{0,60}?\bover the (?:tear|rip|hole|crack|break)\b", re.I)
# the later shot's own words say the thing's state: no state line is needed there
STATE_SAID = re.compile(r"\b(?:glows?|glowing|burns|burning|lit|unlit|torn|ripped|broken|mended|repaired|patched|pasted|glued|wet|soaked|dry|cracked|snapped|"
                        r"stained|whole|as before)\b", re.I)
# a prompt that names another shot: the engine sees only this clip (lesson 11)
OTHER_SHOT = re.compile(r"(?<![(\[\w])S\d{2,3}\b|\bthe (?:last|previous|earlier) shot\b|\bthe shot before\b|\bwhere (?:the )?(?:last|previous) (?:shot|clip) ends\b", re.I)
WIDE = ("EWS", "WS")
SIZE_WORD = {"EWS": "an extreme wide shot", "WS": "a wide shot", "MWS": "a medium wide shot", "MS": "a medium shot", "MCU": "a medium close-up",
             "CU": "a close-up", "ECU": "an extreme close-up"}
_TAKE_FILE = re.compile(r"^(S\d+)_t(\d+)_frame(\d+)\b", re.I)
_STORY = re.compile(r",\s*(?:which|who|that|whom|whose)\b.*$", re.I)  # "..., which the child catches": story, not look
_WORD = re.compile(r"[a-z]+(?:['’][a-z]+)?", re.I)


def _sentence(s):
    s = " ".join(str(s or "").split())
    return s if not s or s[-1] in ".!?" else s + "."


def _lower_first(s):
    """The first letter in lower case, mid-sentence: not for a name ("Kesari's ...", "DJ", "McKay")."""
    return s[:1].lower() + s[1:] if s and not re.match(r"^[A-Z][a-z]*[A-Z]|^[A-Z]{2}|^[A-Z][\w-]*['’]s\b", s) else s


def _bare(name):
    """"The peepal leaf" -> "peepal leaf": a Library name as words, without its article."""
    return re.sub(r"^(?:the|a|an)\s+", "", " ".join(str(name or "").split()), flags=re.I)


def the_name(name):
    """A thing's name mid-sentence: "the small tin glue pot". A name that starts with someone's ("Kesari's shoulder cloth")
    keeps its case and takes no "the"."""
    b = _bare(name)
    if re.match(r"^[A-Z][\w-]*['’]s\b", b):
        return b
    return "the " + _lower_first(b)


def _people(p, sh):
    """[(base id, name)] of the shot's people, by character, in the shot's order."""
    out, seen = [], set()
    for u in sh.get("uses") or []:
        if u.get("role") == "person" and u.get("item") in p["library"]:
            b = PR.base_of(p, u["item"])
            if b not in seen:
                seen.add(b)
                out.append((b, " ".join(str(p["library"][b]["name"]).split())))
    return out


def _things(p, sh):
    """[(item id, base id)] of the shot's things, in the shot's order."""
    return [(u["item"], PR.base_of(p, u["item"])) for u in sh.get("uses") or [] if u.get("role") == "object" and u.get("item") in p["library"]]


def opening_words(sh):
    """The words of the shot as it opens: its `opens` and its first cut's action."""
    c0 = (sh.get("cuts") or [{}])[0]
    return " ".join(x for x in [" ".join(str(sh.get("opens") or "").split()), " ".join(str(c0.get("action") or sh.get("action") or "").split())] if x)


def all_words(sh):
    return " ".join(x for x in [" ".join(str(sh.get("opens") or "").split())] + [" ".join(str(c.get("action") or "").split()) for c in sh.get("cuts") or []] if x)


def segments(text, name, others):
    """The words said of one person: from each place the words name them to the next name of someone else or the end of
    the sentence; and a sentence that starts with he, she or they right after one that named them (and names nobody else)."""
    out = []
    sents = [s for s in _SENT.split(" ".join(str(text or "").split())) if s.strip()]
    me = re.compile(r"\b" + re.escape(name) + r"\b")
    them = [re.compile(r"\b" + re.escape(o) + r"\b") for o in others if o and o != name]
    last = None
    for s in sents:
        hits = [m.start() for m in me.finditer(s)]
        if hits:
            for at in hits:
                ends = [m.start() for rx in them for m in rx.finditer(s) if m.start() > at]
                out.append(s[at:min(ends) if ends else len(s)])
            last = name
        elif any(rx.search(s) for rx in them):
            last = None  # a sentence about someone else
        elif last == name and re.match(r"^(?:He|She|They)\b", s):
            out.append(s)
    return out


# ---------------------------------------------------------------- a thing's short look, from its Library words
def short_look(p, item_id):
    """A thing's look in one phrase, from its Library words: its form (the first sentence, without how it lies, which is the
    shot's to say) and its first colour (the first clause of the first later sentence with a colour word): "a small round
    lidless tin, wider than it is tall, with a thin flat wooden stick resting across its open rim, in dull silver tin with a
    faded sky-blue paper label". A version is looked up in its base: its state is its picture's (the shot's state sentences).
    "" when the words give no form."""
    lib = p["library"]
    if item_id not in lib:
        return ""
    b = PR.base_of(p, item_id)
    words = PR._own_text(lib[b]) or PR._own_text(lib[item_id])
    sents = [x.strip().rstrip(".") for x in _SENT.split(" ".join(str(words or "").split())) if x.strip()]
    if not sents:
        return ""
    form = _STORY.sub("", _POSE_TAIL.sub("", sents[0])).strip(" ,")
    if len(form.split()) < 2:
        return ""
    colour = next((x for x in sents[1:] if LN.COLOUR_WORDS.search(x)), "")
    colour = re.split(r",\s*", colour, maxsplit=1)[0].strip() if colour else ""
    if colour and LN.COLOUR_WORDS.search(form) and colour.lower() in form.lower():
        colour = ""
    look = _lower_first(form) + (f", in {_lower_first(colour)}" if colour else "")
    # a look that only says the name again tells the engine nothing: two words beyond the name, or a colour or a material
    named = {w.lower() for nm in (lib[item_id]["name"], lib[b]["name"]) for w in _WORD.findall(str(nm or ""))}
    extra = [w for w in _WORD.findall(look) if w.lower() not in named and w.lower() not in ("a", "an", "the", "in", "of", "with", "and")]
    if len(extra) < 2 and not any(LN.COLOUR_WORDS.fullmatch(w) or LN.MATERIAL_WORDS.fullmatch(w) for w in extra):
        return ""
    return look


# ---------------------------------------------------------------- hands
def _thing_alt(p, things):
    """{words a thing is called by (lower case): item id}: its own name and its base's, without the article."""
    out = {}
    for iid, b in things:
        for nm in (p["library"][iid]["name"], p["library"][b]["name"]):
            k = _bare(nm).lower()
            if k:
                out.setdefault(k, iid)
    return out


def _facing_first(p, sh, base):
    """How the owner's fields (or the words "with his back to the camera") have them as the shot opens: "away", "toward" or ""."""
    def first(d):
        v = (d or {}).get(base) if isinstance(d, dict) else ""
        return re.split(r"\s+then\s+", str(v or "").strip().lower())[0] if v else ""
    f, v = first(sh.get("facing")), first(sh.get("views"))
    if f in AWAY or v in BACK_VIEWS:
        return "away"
    if f in TOWARD or v == "front":
        return "toward"
    return ""


def held(p, shot_id):
    """{person base: {"right": item, "left": item}} as the shot opens: the owner's per-hand fields (Edit the shot), else
    the words ("the glue pot in his right hand and the spool in his left"; "in his left hand, the wooden thread spool").
    A hand the words do not give is not filled in."""
    sh = p["shots"][shot_id]
    lib = p["library"]
    people = _people(p, sh)
    things = _things(p, sh)
    by_base = {b: iid for iid, b in things}
    out = {}
    own = sh.get("hands") if isinstance(sh.get("hands"), dict) else {}
    for b, hands in own.items():
        if isinstance(hands, dict):
            got = {s: by_base.get(PR.base_of(p, hands[s])) or hands[s] for s in HELD_SIDES if hands.get(s) in lib}
            if got:
                out[b] = got
    alt = _thing_alt(p, things)
    if not alt:
        return out
    names = [n for _, n in people]
    things_rx = "|".join(re.escape(k) for k in sorted(alt, key=len, reverse=True))
    text = opening_words(sh)
    for b, name in people:
        if b in out:
            continue
        mine = r"(?:his|her|their|" + re.escape(name) + r"['’]s)"
        a = re.compile(r"\b(?P<thing>" + things_rx + r")\b[^.;]{0,40}?\bin " + mine + r" (?P<side>right|left)(?: hand)?\b", re.I)
        bb = re.compile(r"\bin " + mine + r" (?P<side>right|left) hand\b[,:]?\s+(?:on the (?:right|left) of the frame,\s+)?(?:the|a|an)\s+(?P<thing>" + things_rx + r")\b", re.I)
        got = {}
        for seg in segments(text, name, names):
            for rx in (bb, a):
                for m in rx.finditer(seg):
                    side, iid = m.group("side").lower(), alt.get(m.group("thing").lower())
                    if iid and side not in got and iid not in got.values():
                        got[side] = iid
        if got:
            out[b] = got
    return out


def two_held_unsided(p, shot_id):
    """[(person base, name)] of people the words have holding two things with no hand given ("in one hand ... in the other",
    "carrying the glue pot and the spool") and no per-hand field. held_things() names the two."""
    sh = p["shots"][shot_id]
    people = _people(p, sh)
    names = [n for _, n in people]
    things = _things(p, sh)
    alt = _thing_alt(p, things)
    sided = held(p, shot_id)
    out = []
    for b, name in people:
        if len(sided.get(b) or {}) == 2:
            continue
        segs = segments(opening_words(sh), name, names)
        if any(ONE_OTHER.search(s) for s in segs) and not any(EACH_HAND.search(s) for s in segs):
            out.append((b, name))
            continue
        holds = set()
        for s in segs:
            for k, iid in alt.items():
                if re.search(r"\b" + re.escape(k) + r"\b", s, re.I) and (BL.holder_of(s, [name], k) == name or re.search(r"\b(?:holds?|holding|carr(?:y|ies|ying))\b", s, re.I)):
                    holds.add(PR.base_of(p, iid))
        if len(holds) >= 2 and not any(EACH_HAND.search(s) for s in segs):
            out.append((b, name))
    return out


def held_things(p, shot_id, base):
    """The Library names (without the article) of the things the words have this person holding as the shot opens, in
    the order the words name them: for the hands advice's example."""
    sh = p["shots"][shot_id]
    people = _people(p, sh)
    name = next((n for b, n in people if b == base), None)
    if not name:
        return []
    alt = _thing_alt(p, _things(p, sh))
    found = {}
    for s in segments(opening_words(sh), name, [n for _, n in people]):
        for k, iid in alt.items():
            m = re.search(r"\b" + re.escape(k) + r"\b", s, re.I)
            if m:
                b = PR.base_of(p, iid)
                if b not in found or m.start() < found[b][0]:
                    found[b] = (m.start(), _bare(p["library"][b]["name"]))
    return [nm for _, nm in sorted(found.values())]


def hands_example(p, shot_id, base, name):
    """ such as "the glue pot in Dadu's right hand and the spool in Dadu's left", from the shot's own things; "" when the
    two cannot be named."""
    things = held_things(p, shot_id, base)
    if len(things) != 2:
        return ""
    a, b = (the_name(t) for t in things)
    return f", such as \"{a} in {name}'s right hand and {b} in {name}'s left\""


def hands_sentences(p, shot_id):
    """One sentence for each person who holds one thing in each hand, as the data gives it:
    "Dadu has one thing in each hand: in Dadu's right hand, on the right of the frame, the small tin glue pot, a small
    round lidless tin ...; in Dadu's left hand, on the left of the frame, the wooden thread spool, ...". The side of the frame
    only when the facing says away from the camera (the right hand on the frame's right) or toward it (on the frame's left).
    None when the words already say it hand by hand."""
    sh = p["shots"][shot_id]
    lib = p["library"]
    names = [n for _, n in _people(p, sh)]
    out = []
    for b, hands in held(p, shot_id).items():
        if len(hands) != 2 or hands["right"] == hands["left"] or b not in lib:
            continue
        name = " ".join(str(lib[b]["name"]).split())
        if any(EACH_HAND.search(s) for s in segments(opening_words(sh), name, names)):
            continue
        face = _facing_first(p, sh, b)
        if not face and any(_BACK_WORDS.search(s) for s in segments(opening_words(sh), name, names)):
            face = "away"
        parts = []
        for side in HELD_SIDES:
            iid = hands[side]
            frame = side if face == "away" else ("left" if side == "right" else "right") if face == "toward" else ""
            look = short_look(p, iid)
            what = the_name(lib[iid]["name"]) + (f", {look}" if look else "")
            parts.append(f"in {name}'s {side} hand" + (f", on the {frame} of the frame" if frame else "") + f", {what}")
        out.append(f"{name} has one thing in each hand: " + "; ".join(parts) + ".")
    return out


# ---------------------------------------------------------------- depth
def _place_id(p, sh):
    return next((u["item"] for u in sh.get("uses") or [] if u.get("role") == "place" and u.get("item") in p["library"]), None)


def place_parts(p, place_id):
    """{key: {"clause", "rank"}} for a place's parts, from its own words: rank 0 foreground, 1 middle, 2 the far edge, 3 far,
    or None when the words put the part in no section (a guess is never a depth)."""
    if not place_id:
        return {}
    parts = BL.parts_of(p, place_id)
    sections = {}
    for section, clause in BL._clauses(" ".join(str(PR.full_text(p, p["library"][place_id]) or "").split())):
        sections.setdefault(clause, section)
    out = {}
    for k, v in parts.items():
        clause = v.get("clause") or ""
        section = sections.get(clause, "")
        rank = None
        if section:
            rank = RANK["far_edge"] if BL._FAR_EDGE.search(clause) else RANK["far"] if section == "far" or BL._BEYOND.match(clause) else RANK.get(section)
        out[k] = {"clause": clause, "rank": rank}
    return out


def _named(parts, words):
    """The parts the words name, one per clause, the longest name the words use, in the order said -> [(key, part)]."""
    text = " " + " ".join(BL._words_of(str(words or ""))) + " "
    best = {}
    for k, v in parts.items():
        at = text.find(" " + k + " ")
        if at < 0:
            continue
        c = v["clause"]
        if c not in best or (len(k.split()), len(k)) > (len(best[c][0].split()), len(best[c][0])):
            best[c] = (k, v, at if c not in best else min(at, best[c][2]))
    return [(k, v) for k, v, _ in sorted(best.values(), key=lambda x: x[2])]


def depth_sentences(p, shot_id):
    """When the place's own words put a part that spans across (a washing line, a rope, a railing) nearer the camera than
    the part a person is at, both named in the words of that person as the shot opens: "Meera is behind the washing line:
    the washing line and what hangs on it pass in front of Meera, between Meera and the camera, and Meera is at the
    parapet, beyond it." None when the words already say what passes in front of whom, put the person in front of it,
    or when either part's band is not in the place's words."""
    sh = p["shots"][shot_id]
    parts = place_parts(p, _place_id(p, sh))
    if not parts:
        return []
    people = _people(p, sh)
    names = [n for _, n in people]
    text = opening_words(sh)
    if SAID_DEPTH.search(text):
        return []
    out = []
    for b, name in people:
        for seg in segments(text, name, names):
            hits = _named(parts, seg)
            at = next(((k, v) for k, v in hits if not SPANS.search(k) and v["rank"] is not None), None)
            if not at:
                continue
            for k, v in hits:
                if not SPANS.search(k) or v["rank"] is None or v["rank"] >= at[1]["rank"]:
                    continue
                if re.search(r"\b(?:in front of|before|on this side of|over|across|on)\s+the\s+" + re.escape(k) + r"\b", seg, re.I):
                    continue  # the words put them in front of it, or on it: not behind
                hung = bool(_HUNG.search(v["clause"]))
                out.append(f"{name} is behind the {k}: the {k}{' and what hangs on it pass' if hung else ' passes'} in front of {name}, between {name} and the camera, "
                           f"and {name} is at the {at[0]}, beyond it.")
                break
            if out and out[-1].startswith(name + " "):
                break
    return out


# ---------------------------------------------------------------- the look of each thing the action names
def look_sentences(p, shot_id, skip=()):
    """For each thing of the shot that its words name by its Library name, once: "The wooden thread spool is a short round
    wooden spool with a flat disc flange at each end, wound thick with thread, in honey-brown varnished wood with darker
    worn edges." `skip`: things already described (a hands sentence)."""
    sh = p["shots"][shot_id]
    words = all_words(sh)
    out, done = [], set(skip)
    for iid, b in _things(p, sh):
        if b in done:
            continue
        lib = p["library"]
        name = next((n for n in (lib[iid]["name"], lib[b]["name"]) if re.search(r"\b" + re.escape(_bare(n)) + r"\b", words, re.I)), None)
        if not name:
            continue
        look = short_look(p, iid)
        if not look:
            continue
        done.add(b)
        nm = the_name(name)
        out.append(f"{nm[0].upper() + nm[1:]} is {look}.")
    return out


def sentences(p, shot_id):
    """Every detail sentence the app writes for this shot's clip, in the order of a clip prompt: depth, hands, looks."""
    try:
        sh = p["shots"][shot_id]
    except KeyError:
        return []
    hands = hands_sentences(p, shot_id)
    in_hand = {PR.base_of(p, iid) for b, h in held(p, shot_id).items() for iid in h.values()} if hands else set()
    return depth_sentences(p, shot_id) + hands + look_sentences(p, shot_id, skip=in_hand)


# ---------------------------------------------------------------- opening on a frame of another shot
def opening_source(p, shot_id):
    """The shot whose take this shot's approved still is a frame of -> its id, or "". Read from the still's provenance
    (from_take, the pin's record) or the uploaded file's name ("S03_t002_frame203.png"). A shot set to open on the last
    frame of the shot before (links.opens_on_prev) opens on that shot's frame, whatever its still is."""
    if LK.opens_on_prev(p, shot_id):
        return LK.previous_shot(p, shot_id)
    st = (p["shots"][shot_id].get("still") or {})
    n = st.get("approved")
    v = next((x for x in st.get("versions") or [] if x.get("n") == n), None)
    if not v:
        return ""
    prov = v.get("provenance") or {}
    src = ((prov.get("from_take") or {}).get("shot") or "")
    if not src:
        m = _TAKE_FILE.match(str(prov.get("filename") or ""))
        src = m.group(1).upper() if m else ""
    return src if src in p["shots"] and src != shot_id else ""


def opening_size(p, shot_id):
    """The size of the frame this shot opens on, when that frame is the last of another shot whose last cut holds its
    camera: that cut's size. "" when it cannot be known (no such frame, or a camera that moves to its end)."""
    src = opening_source(p, shot_id)
    if not src:
        return ""
    last = (p["shots"][src].get("cuts") or [{}])[-1]
    cam = " ".join(str(last.get("camera") or "static").split()).lower()
    if not re.match(r"^(?:static|locked)", cam):
        return ""
    return LN.size_of(last) or ""


def opening_note(p, shot_id):
    """Advice when the shot opens on another shot's frame and its first cut names another size (C1)."""
    sh = p["shots"][shot_id]
    have = opening_size(p, shot_id)
    want = LN.size_of((sh.get("cuts") or [{}])[0]) if sh.get("cuts") else ""
    if not have or not want or have == want:
        return ""
    src = opening_source(p, shot_id)
    return (f"The first frame is the end of {src}, planned as {SIZE_WORD.get(have, have)}, and cut 1 says {SIZE_WORD.get(want, want)}. A clip that opens on a frame keeps that "
            f"frame's size, and told another size the engine cuts to it by itself. Set cut 1's Framing to the frame's size (Edit the shot), and write a change of size as a camera move.")


# ---------------------------------------------------------------- the detail check
def _quote(text, m, before=1, after=3):
    return LN._quote(text, m.start(), m.end(), before=before, after=after)


def _changes(p, shot_id):
    """{thing base: (item, the words)} of the things this shot's words change (pastes over the tear, breaks, soaks): the
    thing named last before the change, in the same sentence or the one before."""
    sh = p["shots"][shot_id]
    things = _things(p, sh)
    heads = {}
    for iid, b in things:
        for nm in (p["library"][iid]["name"], p["library"][b]["name"]):
            w = _bare(nm).split()
            if w:
                heads.setdefault(w[-1].lower(), (iid, b))
    if not heads:
        return {}
    out = {}
    sents = [s for s in _SENT.split(all_words(sh)) if s.strip()]
    for i, s in enumerate(sents):
        m = CHANGE.search(s)
        if not m:
            continue
        before = (sents[i - 1] + " " if i else "") + s[:m.start()]
        hits = [(mm.start(), heads[mm.group(1).lower()]) for mm in re.finditer(r"\b(" + "|".join(re.escape(h) for h in heads) + r")\b", before, re.I)]
        if hits:
            iid, b = max(hits)[1]
            out.setdefault(b, (iid, _quote(s, m, before=0, after=4)))
    return out


def state_lines(p, shot_id):
    """A thing whose look a shot of this scene changed earlier, shown here with the same picture as in that shot and no state."""
    from . import continuity as CT  # here: continuity reads lint, which reads this module's callers
    order = CT.scene_order(p, shot_id)
    if shot_id not in order:
        return []
    sh = p["shots"][shot_id]
    here = {b: (iid, u) for u in sh.get("uses") or [] if u.get("role") == "object" and u.get("item") in p["library"] for iid, b in [(u["item"], PR.base_of(p, u["item"]))]}
    out = []
    for b, (iid, u) in here.items():
        for src in reversed(order[:order.index(shot_id)]):
            ch = _changes(p, src).get(b)
            used = {PR.base_of(p, x["item"]): x["item"] for x in p["shots"][src].get("uses") or [] if x.get("item") in p["library"]}
            if not ch:
                if used.get(b) and used[b] != iid:
                    break  # another version in between: the change is in a picture
                continue
            head = _bare(p["library"][b]["name"]).split()[-1:] or [""]
            told = any(re.search(r"\b" + re.escape(head[0]) + r"\b", s, re.I) and STATE_SAID.search(s) for s in _SENT.split(all_words(sh)))
            if ch[0] == iid and not str(u.get("job") or "").strip() and not told:
                nm = p["library"][b]["name"]
                out.append(f"{nm} changes in {src} (\"{ch[1]}\"), and {shot_id} shows it with the same picture as there and says no state. Make a State version of it as it is "
                           f"after the change and choose it for {shot_id} (Library, then Which version), or say its state (Edit the shot, {nm}, as the shot opens).")
            break
    return out


NOT_MOVER = re.compile(r"\b(?:the|a|an|its|their|that|which|of|water|rainwater|stream|river|rain|smoke|wind|leaves|light|shadows?|"
                       r"thread|line|kite|tears|sweat|blood)\s*$", re.I)  # "the leaves", "running water", "water running": not a person going
LEAVES_PLACE = re.compile(r"^\s+(?:the\s+)?(?:frame|shot|room|house|hut|cave|courtyard|roof|rooftop|terrace|lane|street|" + "|".join(LN.PARTS_GONE_THROUGH) + r")\b", re.I)
MORE_WAYS = re.compile(r"\b(?:from|toward|towards|into|to)\s+the\s+(?:foreground|background)\b|\b(?:up|down|higher|lower|upward|downward|uphill|downhill)\b", re.I)
_PARTS_RX = "|".join(LN.PARTS_GONE_THROUGH)
# a part gone through: "up the steps", "through the door", or climbed itself ("climbs the grey concrete steps"); never
# "takes a few steps" or "steps" as a verb
GONE_THROUGH = re.compile(r"\b(?:up|down|through|across|along|into|out of)\s+(?:the\s+)?(" + _PARTS_RX + r")\b|"
                          r"\b(?:climb(?:s|ed|ing)?|descend(?:s|ed|ing)?|mount(?:s|ed|ing)?)\s+(?:the\s+)?(?:[\w-]+\s+){0,3}?(" + _PARTS_RX + r")\b", re.I)


def _sentence_at(text, at):
    start = max(text.rfind(". ", 0, at), text.rfind("! ", 0, at), text.rfind("? ", 0, at)) + 1
    ends = [x for x in (text.find(". ", at), text.find("! ", at), text.find("? ", at)) if x >= 0]
    return text[start:min(ends) + 1 if ends else len(text)]


def _person_moves(text, m, names, things=()):
    """Is the movement word at `m` said of a person: a name, or he, she or they, earlier in its sentence? Not a noun ("the
    leaves", "copper leaves", "running water"), not a thing moving ("water running", "kite climbs"), and "leaves" only as
    leaving a place ("leaves the frame"), not as letting something stay ("leaves his cloth", "leaving her face clear")."""
    start = max(text.rfind(". ", 0, m.start()), text.rfind("! ", 0, m.start()), text.rfind("? ", 0, m.start())) + 1
    before = text[start:m.start()]
    if NOT_MOVER.search(before) or LN.COLOUR_WORDS.search(before.split()[-1] if before.split() else "") or \
            any(re.search(r"\b" + re.escape(w) + r"\s*$", before, re.I) for t in things for w in t.split()[-1:]):
        return False
    after = text[m.end():]
    if re.match(r"\s+(?:water|smoke|light|rain)\b", after, re.I):
        return False
    if re.match(r"leav", m.group(0), re.I) and not LEAVES_PLACE.match(after):
        return False
    clause = re.split(r"[,;:]", before)[-1]
    person = lambda s: bool(re.search(r"\b(?:he|she|they)\b", s, re.I) or any(re.search(r"\b" + re.escape(n) + r"\b", s) for n in names))
    if re.match(r"\s*(?:its|their|the|a|an)\b", clause, re.I) and not person(clause):
        return False  # "..., its thread running up to the kite": a thing moves, not a person
    return bool(re.search(r"\b(?:he|she|they)\b", before, re.I) or any(re.search(r"\b" + re.escape(n) + r"\b", before) for n in names))


def check(p, shot_id, text=None):
    """The detail check of a clip: [(rule, sentence)], advice only. Read from the shot's data, its words, the Library words
    and the place's words; `text` (a refined prompt) is read in place of the shot's words for what the wording says."""
    sh = p["shots"][shot_id]
    lib = p["library"]
    people = _people(p, sh)
    names = [n for _, n in people]
    words = all_words(sh)
    said = " ".join(str(text or "").split()) or words
    paths = {PR.base_of(p, k): str(v or "") for k, v in (sh.get("paths") or {}).items() if k in lib}
    out = []
    # facing and view, per person: for a clip made with reference pictures (from references, or opening on the still or
    # on the last frame of the shot before, where the engine re-poses everyone from the pictures and the words). Not for a
    # first-frame clip or a carried join: the frame it starts from is the one fully referenced picture, and shows them
    refs_clip = LK.from_refs(p, shot_id) or LK.opens_on_still(p, shot_id) or LK.opens_on_prev(p, shot_id)
    for b, name in people if refs_clip and not LK.carries(p, shot_id) else []:
        if (sh.get("facing") or {}).get(b) or (sh.get("views") or {}).get(b):
            continue
        if any(FACING_SAID.search(s) for s in segments(said, name, names)):
            continue
        out.append(("detail_facing", f"{name}: which way {name} faces and how the camera sees {name} are not said. Add them in Edit the shot ({name} faces; The camera sees "
                                     f"{name} from), such as \"frame right\" and \"three-quarter\"."))
    # two things in someone's hands, with no hand given
    for b, name in two_held_unsided(p, shot_id):
        if text and re.search(r"\bright hand\b", said) and re.search(r"\bleft hand\b", said):
            continue
        out.append(("detail_hands", f"{name} holds two things and the words do not say which hand holds which. Say it in the action (Edit the shot)"
                                    f"{hands_example(p, shot_id, b, name)}: the app then writes one sentence per hand, with each thing's look and its side of the frame."))
    # movement with no direction, and a part of the place gone through whose direction the place's words do not give
    seen_parts = []
    thing_names = [_bare(lib[iid]["name"]).lower() for iid, _ in _things(p, sh)] + [_bare(lib[b]["name"]).lower() for _, b in _things(p, sh)]
    way = lambda s: bool(LN.WHICH_WAY.search(s) or MORE_WAYS.search(s))
    for i, c in enumerate(sh.get("cuts") or []):
        action = " ".join(str(c.get("action") or "").split()) if not text else said
        m = next((g for g in LN.GOES.finditer(action) if _person_moves(action, g, names, thing_names)), None)
        if not m:
            continue
        who = [b for b, n in people if re.search(r"\b" + re.escape(n) + r"\b", action)]
        if not way(action) and not any(way(paths.get(b, "")) for b in who):
            out.append(("detail_which_way", f"Cut {i + 1} has movement (\"{_quote(action, m)}\") with no direction relative to the camera or the frame. Say it in the action "
                                            "or the path (Edit the shot), such as \"away from the camera\", \"toward frame left\" or \"from left to right\"."))
        # a part counts only when a going word and its preposition name it ("up the steps"), never "takes a few steps"
        seen_parts += [(x or y).lower() for x, y in GONE_THROUGH.findall(_sentence_at(action, m.start()) + " " + " ".join(paths.get(b, "") for b in who))]
        if text:
            break
    place_id = _place_id(p, sh)
    if place_id and seen_parts:
        sc = PR.get_scene(p, sh["scene"])
        pw = " ".join([str(PR.place_text(p, place_id, sc.get("place")) or ""), str(PR.full_text(p, place_id) or "")])
        sents = re.split(r"(?<=[.!?;:])\s+", " ".join(pw.split()))
        for part in dict.fromkeys(seen_parts):
            if not any(re.search(r"\b" + part + r"\b", s, re.I) and (LN.WHICH_WAY.search(s) or re.search(r"\b(?:far|near) end\b", s, re.I)) for s in sents):
                verb = "opens" if part in ("door", "doorway", "gate") else "run" if part.endswith("s") else "runs"
                out.append(("detail_part_way", f"Someone goes through the {part} of {lib[place_id]['name']}, and its words do not say which way the {part} {verb} in its "
                                               f"picture. Add it to the place's words, from the picture's camera (Library, Edit), such as \"its steps run down toward the "
                                               f"camera, the top step at the far end of the opening\"."))
    # a thing changed earlier in the scene, with no state here
    out += [("detail_state", s) for s in state_lines(p, shot_id)]
    # fine hand work in a wide shot (C1)
    for i, c in enumerate(sh.get("cuts") or []):
        size = LN.size_of(c)
        m = FINE.search(" ".join(str(c.get("action") or "").split()))
        if size in WIDE and m:
            a = " ".join(str(c.get("action") or "").split())
            out.append(("detail_fine", f"Cut {i + 1} asks for fine hand work (\"{_quote(a, m)}\") in {SIZE_WORD[size]}, where the figures are small: the engine tends to cut "
                                       "in closer by itself to show it. Give the hand work a closer shot of its own, or shorten this shot (Edit the shot)."))
            break
    # another shot named in the words
    for where, w in [("how the shot opens", sh.get("opens"))] + [(f"cut {i + 1}", c.get("action")) for i, c in enumerate(sh.get("cuts") or [])] + \
            [("the paths", " ".join(paths.values()))] + ([("the refined wording", re.sub(r"\[Shot \d+\]", "", said))] if text else []):
        m = OTHER_SHOT.search(str(w or ""))
        if m:
            out.append(("detail_other_shot", f"The words of {where} name another shot (\"{m.group(0)}\"). The engine sees only this clip's words and pictures: say what the "
                                              "first frame shows and where everyone is instead (Edit the shot)."))
            break
    note = opening_note(p, shot_id)
    if note:
        out.append(("detail_size", note))
    return out


def lines(p, shot_id, text=None):
    """The detail check as sentences, for a card."""
    try:
        return [s for _, s in check(p, shot_id, text)]
    except (KeyError, TypeError, ValueError):
        return []
