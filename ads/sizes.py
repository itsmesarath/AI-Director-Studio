"""Sizes: how big each character and thing really is, and how they compare.

Every reference picture fills its own frame, so the engine has no way to know that a firefly is smaller than a
fingernail or that a paper lantern is no bigger than a child's head. In the first film made with the Studio (The
Smallest Light, 2026-11-16) the lantern came back almost as big as the girl holding it and a fallen leaf as big as a
boat. This module is the one place sizes are kept and compared:

- an item has `size_cm`: a person's standing height, or a thing's longest side, in centimetres. It is set by the
  planner or by hand; without one the Studio guesses from the item's words and says it is a guess.
- `sentence()` writes, for the people and things in one frame, how big each is beside the others, in terms an image
  model follows ("about the size of Mili's head", "smaller than Mili's fingernail"). Stills and composed pictures use it.
- `chart()` is the line-up the Library shows, and `checks()` the sizes that look wrong before anything is made.

No picture is measured here: this keeps wrong sizes out of the request. Reading sizes back from a finished picture
would need a vision model, which the Studio does not have.
"""
import re

LOW, HIGH = 0.05, 5000.0  # centimetres: half a millimetre to fifty metres
STANDS = 40.0  # from this height a character is someone the others can be measured against

# how tall a child is at each age (years), in centimetres; from fifteen on, an adult
AGE_CM = {0: 55, 1: 76, 2: 87, 3: 95, 4: 102, 5: 109, 6: 115, 7: 121, 8: 127, 9: 133, 10: 138, 11: 144, 12: 150, 13: 156, 14: 162}
# Guesses from an item's own words, as whole words (a cartoon is not a cart). A character is matched against what lives;
# a thing against things first.
LIVING = [
    (r"firefl(?:y|ies)|bees?|ladybirds?|ladybugs?|fl(?:y|ies)|beetles?", 1.5), (r"ants?|fleas?|gnats?", 0.6), (r"butterfl(?:y|ies)|moths?|dragonfl(?:y|ies)", 7),
    (r"mouse|mice|frogs?|sparrows?|chicks?", 9), (r"squirrels?|parrots?|crows?|pigeons?|birds?|rats?", 22), (r"cats?|rabbits?|hens?|roosters?|owls?", 35),
    (r"dogs?|goats?|monkeys?|peacocks?", 60), (r"deer|wol(?:f|ves)|tigers?|lions?|leopards?", 100), (r"horses?|cows?|bulls?|buffalo(?:es)?|camels?", 160), (r"elephants?", 300),
    (r"giants?|demons?|dragons?", 400), (r"bab(?:y|ies)|infants?|newborns?", 55), (r"toddlers?", 85), (r"girls?|boys?|child|children|kids?", 125),
    (r"woman|women|mothers?|lad(?:y|ies)|queens?|grandmothers?|amma", 160), (r"man|men|fathers?|kings?|chiefs?|sages?|warriors?|grandfathers?|vanaras?", 172),
]
THINGS = [
    (r"coins?|beads?|rings?|seeds?|pebbles?", 2), (r"keys?|bells?|flowers?|feathers?|shells?", 7), (r"cups?|candles?|lamps?|diyas?|mango(?:es)?|apples?", 10), (r"lea(?:f|ves)", 14),
    (r"paper boats?|letters?|scrolls?|books?", 20), (r"lanterns?|pots?|balls?|bowls?|hats?|masks?", 22), (r"baskets?|bags?|drums?|flutes?|pillows?", 38),
    (r"swords?|umbrellas?|bows?|chairs?|maces?", 90), (r"staffs?|staves|spears?|bicycles?|carts?|doors?", 170), (r"boats?|chariots?|cars?|wagons?", 400),
]
_compile = lambda table: [(re.compile(r"\b(?:" + w + r")\b", re.I), cm) for w, cm in table]
_LIVING, _THINGS = _compile(LIVING), _compile(THINGS)
_YEARS = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_AGE = re.compile(r"\b" + _YEARS + r"[- ]year[- ]old", re.I)
# "a girl of ten", "aged ten". Only after a word for a child: "a king of three worlds" is not three years old.
_AGE_OF = re.compile(r"\b(?:(?:girl|boy|child|kid|lad|lass|daughter|son) of|aged?(?: of)?) " + _YEARS + r"\b", re.I)
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
# "fly" and "flies" after one of these is what someone does, not what they are: "He can fly faster than the wind"
_FLY_VERB = re.compile(r"\b(?:can|could|cannot|to|will|would|they|who|he|she|it|that|which)\s+$", re.I)


def _is_it(words, m):
    """Does this match say what the thing is? Not when it is half of a joined word (lion-hearted, Bird-keeper), not when
    it owns the next word (an elephant's keeper), and not when it is the verb to fly."""
    before, after = words[:m.start()], words[m.end():]
    if before[-1:] == "-" or after[:1] == "-":
        return False
    if after[:1] in ("'", chr(8217)) and re.match(r"s\b", after[1:]):  # 's, with a straight or a curled apostrophe
        return False
    if m.group(0).lower() in ("fly", "flies") and _FLY_VERB.search(before):
        return False
    return True

# what something is as big as, beside a person: (up to this share of the person's height, the words)
BESIDE = [(0.011, "smaller than {p}'s fingernail"), (0.022, "about the size of {p}'s fingertip"), (0.055, "about as long as {p}'s thumb"), (0.13, "about as long as {p}'s hand"),
          (0.19, "about the size of {p}'s head"), (0.25, "about as long as {p}'s forearm"), (0.38, "knee-high to {p}"), (0.56, "hip-high to {p}"), (0.68, "waist-high to {p}"),
          (0.8, "chest-high to {p}"), (0.92, "shoulder-high to {p}"), (1.12, "as tall as {p}")]
# and with nobody in the frame, beside everyday things: (up to this many centimetres, the words)
EVERYDAY = [(0.8, "a grain of rice"), (2.0, "a fingernail"), (5.0, "a thumb"), (11.0, "the palm of a hand"), (21.0, "an adult's hand"), (38.0, "a forearm"), (75.0, "an arm"),
            (125.0, "a small child"), (185.0, "an adult"), (320.0, "a doorway and a half")]


def parse(value):
    """A size as typed or as the planner gave it -> centimetres, or None. 115, "115", "115 cm", "1.15 m", "8 mm"."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        cm = float(value)
    else:
        m = re.match(r"^\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m|metres?|meters?|centimetres?|centimeters?|millimetres?|millimeters?)?\s*$", str(value), re.I)
        if not m:
            raise ValueError("A size is a number of centimetres, such as 115 (or 1.15 m, or 8 mm).")
        cm, unit = float(m.group(1).replace(",", ".")), (m.group(2) or "cm").lower()
        cm *= 0.1 if unit.startswith("mm") or unit.startswith("milli") else 100.0 if unit in ("m", "metre", "metres", "meter", "meters") else 1.0
    if not LOW <= cm <= HIGH:
        raise ValueError(f"A size between half a millimetre and fifty metres: {cm:g} cm is outside that.")
    return round(cm, 2)


def guess(item):
    """A size from the item's own name and description, or None. Only ever shown as a guess."""
    if item.get("kind") not in ("person", "object"):
        return None
    desc = str((item.get("descriptions") or {}).get("FULL") or item.get("description") or "")
    # what it IS is said first: in its name, the line for its reference picture, and the first sentence about it. Later
    # sentences are about what it wears or carries (a girl with a butterfly clip is not the size of a butterfly).
    words = ". ".join([str(item.get("name") or ""), str(item.get("sheet") or ""), re.split(r"(?<=[.!?;:])\s+", desc.strip())[0] if desc.strip() else ""])
    if item["kind"] == "person":
        m = _AGE.search(words) or _AGE_OF.search(words)
        if m:
            age = _NUM.get(m.group(1).lower()) or int(m.group(1))
            return float(AGE_CM.get(age, 167))
    for table in ([_LIVING] if item["kind"] == "person" else [_THINGS, _LIVING]):
        # each word's first use that says what the thing is (see _is_it), then the word that comes first
        found = [(m.start(), cm) for rx, cm in table for m in [next((x for x in rx.finditer(words) if _is_it(words, x)), None)] if m]
        if found:
            return float(min(found)[1])  # the word that comes first
    return 167.0 if item["kind"] == "person" else None


def of(p, item_id):
    """-> (centimetres or None, "set" | "guessed" | ""). A version in a folder is as big as its base."""
    it = p["library"].get(item_id)
    if not it:
        return None, ""
    base = p["library"].get(it.get("base") or "")
    for src in (it, base):
        if src and src.get("size_cm"):
            return float(src["size_cm"]), "set"
    g = guess(base or it)
    return (g, "guessed") if g else (None, "")


def mid(name):
    """A Library name as it reads mid-sentence: "The peepal leaf" -> "the peepal leaf" (and "A", "An"); others as they are."""
    s = str(name or "")
    return s[0].lower() + s[1:] if re.match(r"(?:The|A|An)\s", s) else s


def cm_word(cm):
    if cm < 1:
        return f"{round(cm * 10):g} mm"
    return f"{cm:.1f}".rstrip("0").rstrip(".") + " cm" if cm < 10 else f"{round(cm):g} cm"


def beside(cm, person_cm, person):
    """How big something of `cm` is beside a person: "about the size of Mili's head", "twice as tall as Mili"."""
    r = cm / person_cm
    for top, words in BESIDE:
        if r <= top:
            return words.format(p=mid(person))
    person = mid(person)
    return f"about one and a half times as tall as {person}" if r < 1.75 else f"about twice as tall as {person}" if r < 2.5 else f"about {round(r):g} times as tall as {person}"


def part(r):
    """How big the smaller of two things is beside the bigger, with nobody there: "about a tenth the size of"."""
    for least, words in ((0.4, "about half the size of"), (0.28, "about a third the size of"), (0.22, "about a quarter the size of"), (0.15, "about a fifth the size of"),
                         (0.07, "about a tenth the size of")):
        if r >= least:
            return words
    return "a tiny speck beside"


def everyday(cm):
    for top, words in EVERYDAY:
        if cm <= top:
            return f"about as big as {words}"
    return f"about {cm / 170:.1f} times as tall as an adult".replace(".0 ", " ")


def _rows(p, ids, guesses=False):
    """The sized people and things among `ids`. A guess is left out unless asked for: a guess is for the line-up to
    show and for a person to accept, never for a prompt."""
    out = []
    for i in dict.fromkeys(ids):
        it = p["library"].get(i)
        if not it or it["kind"] not in ("person", "object"):
            continue
        cm, src = of(p, i)
        if cm and (guesses or src == "set"):
            out.append({"id": i, "name": it["name"], "kind": it["kind"], "cm": cm, "source": src, "lies": lies(p, i)})
    return out


LIES = re.compile(r"\b(?:newborns?|bab(?:y|ies)|infants?|lying)\b", re.I)


def lies(p, item_id):
    """Whether a person is never seen standing: a newborn, or anyone whose reference picture shows them lying (by the
    name, the sheet, or the first sentence of the words; a version in a folder reads its base's too). Their size is a
    length, and they are no yardstick for the others."""
    it = p["library"].get(item_id) or {}
    if it.get("kind") != "person":
        return False
    base = p["library"].get(it.get("base") or "") or {}
    words = [it.get("name"), it.get("sheet") or base.get("sheet")]
    for src in (it, base):
        d = str((src.get("descriptions") or {}).get("FULL") or src.get("description") or "").strip()
        if d:
            words.append(re.split(r"(?<=[.!?])\s+", d)[0])
            break
    return bool(LIES.search(" ".join(str(w or "") for w in words)))


def _how(r):
    """tall for someone who stands, long for a small creature or a newborn, across for a thing."""
    return "across" if r["kind"] == "object" else "tall" if r["cm"] >= STANDS and not r.get("lies") else "long"


def standing_scale(p, ids):
    """Relative height at equal depth, using only confirmed sizes of standing characters."""
    rows = sorted((r for r in _rows(p, dict.fromkeys(ids)) if r["kind"] == "person"
                   and not r["lies"] and r["cm"] >= STANDS), key=lambda r: -r["cm"])
    if len(rows) < 2:
        return ""
    tallest = rows[0]
    return "At equal distance from the camera, " + " and ".join(
        f"{r['name']} is {r['cm'] / tallest['cm']:.0%} of {tallest['name']}'s standing height"
        for r in rows[1:]) + ". Keep these proportions in perspective, even when cropped."


def sentence(p, ids, alone=True, close=False):
    """For the people and things in one frame: how big each is, beside the tallest person there. "" when there is nothing
    to compare (nobody and nothing has a size that was set). Written by rule, so the same sizes always give the same words.
    `alone` False leaves out the sentence for one subject on its own (a close frame). `close` (a medium shot or closer)
    keeps people's heights against each other and gives a thing its size alone: "knee-high to Dadu" asks for the knee a
    waist-up frame should leave out (The Red Kite, 2026-11-19)."""
    rows = _rows(p, ids)
    if not rows or (len(rows) == 1 and not alone):  # in a close frame one subject alone has nothing to be measured against: its size would only pull the camera back
        return ""
    # the measure is someone who stands: a firefly is no yardstick for the leaf it hides under
    people = sorted([r for r in rows if r["kind"] == "person" and r["cm"] >= STANDS and not r["lies"]], key=lambda r: -r["cm"])
    if not people:
        # Nobody to measure against: everyday things, and each smaller one beside the biggest. Tried on the real engine
        # (2026-11-16): this puts a firefly at the right size under a leaf. It does NOT stop a thing alone on the ground
        # from being drawn too big for the ground around it, whatever is said about the frame: the engine places a thing
        # at the size of its reference picture when nobody is there to measure it.
        said = [f"{r['name']} is about {cm_word(r['cm'])} {_how(r)}, {everyday(r['cm'])}." for r in rows]
        big = max(rows, key=lambda r: r["cm"])
        said += [f"{r['name']} is {part(r['cm'] / big['cm'])} {mid(big['name'])}." for r in rows if r is not big and r["cm"] / big["cm"] < 0.75]
        return "True sizes: " + " ".join(said)
    ref = people[0]
    if len(rows) == 1:
        return f"True size: {ref['name']} is about {cm_word(ref['cm'])} {_how(ref)}, {everyday(ref['cm'])}." if ref["cm"] < 140 or ref["cm"] > 200 else ""
    said = [f"{ref['name']} is about {cm_word(ref['cm'])} {_how(ref)}."]
    for r in rows:
        if r is ref:
            continue
        if r["lies"]:  # carried or lying down: "knee-high to Kesari" would stand a newborn on the ground
            said.append(f"{r['name']} is about {cm_word(r['cm'])} long from head to foot.")
            continue
        if close and r["kind"] != "person":
            said.append(f"{r['name']} is about {cm_word(r['cm'])} {_how(r)}.")
            continue
        said.append(f"{r['name']} is about {cm_word(r['cm'])} {_how(r)}: {beside(r['cm'], ref['cm'], ref['name'])}.")
    return "True sizes, kept beside each other: " + " ".join(said)


# ---------------------------------------------------------------- a place's own measure
# A place has no size of its own, but one thing in it can: "each stepping stone, 60 cm across". Without it a child in a
# wide shot of the stream came back a twelfth of the frame high and smaller than a stone; with it she stood on a stone
# at about twice its width (The Smallest Light, 2026-11-16). Saying only how much of the frame she fills did not work.
def measure_of(p, place_id):
    """-> (what, centimetres) for a place (a version in a folder takes its base's), or None."""
    it = p["library"].get(place_id) or {}
    for src in (it, p["library"].get(it.get("base") or "") or {}):
        what = " ".join(str(src.get("measure_what") or "").split()).rstrip(".")
        if what and src.get("measure_cm"):
            return what, float(src["measure_cm"])
    return None


def _tall_as(r):
    """A person's height over a feature's width, in words."""
    if r < 0.4:
        return None
    return ("about half as tall as" if r < 0.75 else "about as tall as" if r < 1.3 else "about one and a half times as tall as" if r < 1.75 else "about twice as tall as" if r < 2.5
            else f"about {round(r):g} times as tall as")


def place_sentence(p, place_id, ids):
    """For a wide frame: the place's measured feature, and how the people who stand in the frame compare with it. "" when
    the place has no measure or nobody who stands there has a size that was set."""
    m = measure_of(p, place_id)
    people = [r for r in _rows(p, ids) if r["kind"] == "person" and r["cm"] >= STANDS and not r["lies"]]
    if not m or not people:
        return ""
    what, cm = m
    said = []
    for r in people[:3]:
        words = _tall_as(r["cm"] / cm)
        said.append(f"{r['name']} is {words} it is wide" if words else f"it is about {round(cm / r['cm']):g} times as wide as {mid(r['name'])} is tall")
    return f"In this place {what} is about {cm_word(cm)} across: " + ", and ".join(said) + "."


def set_measure(item, what=None, cm=None):
    """Set a place's measured feature: what it is ("each stepping stone") and how many centimetres across. "" clears a part."""
    if item.get("kind") != "place":
        raise ValueError("only a place has a measure: a character or a thing has a size")
    if what is not None:
        w = " ".join(str(what).split()).rstrip(".")[:80]
        if w:
            item["measure_what"] = w
        else:
            item.pop("measure_what", None)
    if cm is not None:
        v = parse(cm)
        if v is None:
            item.pop("measure_cm", None)
        else:
            item["measure_cm"] = v
    return item


def set_size(item, value):
    """Set, or with "" clear, an item's size."""
    cm = parse(value)
    if cm is None:
        item.pop("size_cm", None)
    else:
        item["size_cm"] = cm
    return item


def accept_guesses(p):
    """Set the Studio's guess as the size of every character and thing that has none. -> the ids it set."""
    done = []
    for it in p["library"].values():
        if it["kind"] in ("person", "object") and not it.get("base") and not it.get("size_cm") and not it.get("locked"):
            g = guess(it)
            if g:
                it["size_cm"] = g
                done.append(it["id"])
    return done


def chart(p):
    """The line-up: every character and thing (a folder counts once), biggest first, with its size, whether it is a guess,
    and how it compares with the reference person (the tallest person who has a size)."""
    rows = []
    for it in p["library"].values():
        if it["kind"] not in ("person", "object") or it.get("base"):
            continue
        cm, src = of(p, it["id"])
        rows.append({"id": it["id"], "name": it["name"], "kind": it["kind"], "cm": cm, "source": src, "beside": ""})
    people = sorted([r for r in rows if r["kind"] == "person" and r["cm"]], key=lambda r: -r["cm"])
    ref = people[0] if people else None
    for r in rows:
        if r["cm"]:
            r["beside"] = everyday(r["cm"]) if (not ref or r is ref) else beside(r["cm"], ref["cm"], ref["name"])
    rows.sort(key=lambda r: -(r["cm"] or 0))
    places = [{"id": it["id"], "name": it["name"], "what": (measure_of(p, it["id"]) or ("", None))[0] or str(it.get("measure_what") or ""),
               "cm": (measure_of(p, it["id"]) or ("", None))[1] or it.get("measure_cm")} for it in p["library"].values() if it["kind"] == "place" and not it.get("base")]
    return {"rows": rows, "places": places, "reference": ref["id"] if ref else None, "checks": checks(p)}


def checks(p):
    """Sizes to look at before anything is made: [{"item", "text"}]. Advice; nothing here blocks."""
    out, together = [], {}
    base = lambda i: (p["library"].get(i) or {}).get("base") or i
    for sid, sh in p["shots"].items():
        ids = list(dict.fromkeys(base(u["item"]) for u in sh.get("uses") or [] if u.get("role") in ("person", "object") and u.get("item") in p["library"]))
        for i in ids:
            together.setdefault(i, set()).update(x for x in ids if x != i)
    # a place where someone stands, with nothing in it to measure them against
    stood = {}
    for sid, sh in p["shots"].items():
        uses = [u for u in sh.get("uses") or [] if u.get("item") in p["library"]]
        if any(u.get("role") == "person" and (of(p, u["item"])[0] or 0) >= STANDS for u in uses):
            for u in uses:
                if u.get("role") == "place":
                    stood.setdefault(base(u["item"]), sid)
    for pid in stood:
        if p["library"][pid]["kind"] == "place" and not measure_of(p, pid):
            out.append({"item": pid, "text": f"{p['library'][pid]['name']} has nothing to measure people against. Name one thing in it and how wide it is "
                                             "(each stepping stone, 60 cm), or a person in a wide shot can come back far too small."})
    for it in p["library"].values():
        if it["kind"] not in ("person", "object") or it.get("base"):
            continue
        cm, src = of(p, it["id"])
        shared = together.get(it["id"])
        if not cm:
            if shared:
                out.append({"item": it["id"], "text": f"{it['name']} has no size, and is in a frame with others: the engine will guess how big it is beside them. Give its size."})
            continue
        if src == "guessed" and shared:
            out.append({"item": it["id"], "text": f"{it['name']} has no size yet, and is in a frame with others: the engine will guess how big it is beside them. "
                                                  f"The Studio's guess from its description is {cm_word(cm)}: set it, or type the right one."})
        if it["kind"] == "object" and src == "set":
            # beside the smallest person who stands in a frame with it (a firefly is no measure for a lantern)
            # (the people it shares a frame with; when it is in no shot yet, the people of the film)
            among = shared or [o["id"] for o in p["library"].values() if o["kind"] == "person" and not o.get("base")]
            near = sorted((of(p, o)[0], p["library"][o]["name"]) for o in among if p["library"][o]["kind"] == "person" and (of(p, o)[0] or 0) >= STANDS)
            if near and cm / near[0][0] >= 0.56:
                out.append({"item": it["id"], "text": f"{it['name']} at {cm_word(cm)} would be {beside(cm, near[0][0], near[0][1])} ({cm_word(near[0][0])}). Is that meant?"})
    return out
