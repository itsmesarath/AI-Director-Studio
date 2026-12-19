"""The director's craft for the Prompter, distilled from the filmmaker's cinematic-h3-director skill
(.claude/skills/cinematic-h3-director: camera, light and atmosphere, sound, H3 structure).

Three uses:
  lens_for(size)        the lens and aperture a shot size usually takes, so every cut can name one;
  brief(...)            what the local AI is told about directing a cut and writing its sound (kept short: the local
                        model has a small window, and the style and the shared guidance go in as well);
  review(text, ...)     the skill's self-check, as far as code can read it: what a prompt names and what it leaves
                        to chance. It advises; it never blocks.
Pure: text in, text out (the digests are read once from ads/craft_digest/, files of this pack).

The craft digests (plan section 25.7): short notes in the Studio's own words, written from the filmmaker's
filmmaking-fundamentals skill, which the Studio never reads at run time. D1 (craft_digest/plan.md) goes to a cloud
model after the director skill, for Plan with AI only (plan_skill); D2 (craft_digest/shot.md) goes to a cloud
model after the director skill, for Direct the shot and Direct every shot only (direct_skill); D3
(craft_digest/local.md) is in DEEP, for the local AI's direction pass only (brief(local=False) leaves it out of the
brief a cloud model reads beside the skill). Each file names the skill sections it was written
from with their SHA-256 (tests/test_ads_craft_digest.py).
"""
import os
import re

# shot size -> (focal length, aperture, how deep the focus is), the skill's auto rule
LENS = {"ECU": ("85 mm", "f/1.4", "only the eyes sharp, the background melted"),
        "CU": ("85 mm", "f/2", "the face sharp, the background soft"),
        "MCU": ("85 mm", "f/2", "the subject sharp, the surroundings soft but readable"),
        "MS": ("50 mm", "f/2.8", "the subject sharp, the surroundings still readable"),
        "MWS": ("35 mm", "f/4", "the subject sharp, the background gently soft"),
        "WS": ("35 mm", "f/8", "sharp from front to mid-distance"),
        "EWS": ("24 mm", "f/16", "sharp to the horizon")}
MOVES = ("Static Shot", "Push In", "Pull Out", "Zoom In", "Zoom Out", "Pan Left", "Pan Right", "Truck Left", "Truck Right", "Tilt Up", "Tilt Down",
         "Pedestal Up", "Pedestal Down", "Arc Shot", "Tracking Shot", "Shake Slightly", "Shake Strongly", "POV", "Roll Clockwise", "Roll Counterclockwise")

_MOVE = re.compile(r"\b(static shot|holds? (?:a )?static|(?:remains?|stays?|is) static|static camera|locked[- ]off|locked camera|push(?:es|ing)? in|pull(?:s|ing)? (?:out|back)|zoom(?:s|ing)? (?:in|out)|pan(?:s|ning)? (?:left|right)|"
                   r"truck(?:s|ing)? (?:left|right)|tilt(?:s|ing)? (?:up|down)|pedestal(?:s)? (?:up|down)|arc(?:s|ing)?\b|track(?:s|ing)?\b|cran(?:e|es|ing) (?:up|down)|"
                   r"shak(?:es|ing)|\bpov\b|roll(?:s|ing)? (?:clockwise|counterclockwise)|whip pan|handheld|dolly)", re.I)
_STATIC = re.compile(r"static shot|holds? (?:a )?static|(?:remains?|stays?|is) static|static camera|locked[- ]off|locked camera", re.I)
_LENS = re.compile(r"\b\d{2,3}\s?mm\b", re.I)
_APERTURE = re.compile(r"\bf/\d", re.I)
_DEPTH = re.compile(r"depth of field|in focus|sharp|soft(?:ly)? (?:background|focus|strokes)|crisp|blurred|bokeh|loose(?:r)? strokes|drawn (?:loosely|crisply)|softens", re.I)
_SOURCE = re.compile(r"\b(sun|sunlight|sunbeams?|daylight|sky|clouds?|overcast|window|lamp|lantern|candle|fire|firelight|embers?|moon|moonlight|lightning|torch|screen|practical|dawn|dusk|golden hour)\b", re.I)
_SHAPE = re.compile(r"\b(from (?:the )?(?:left|right|behind|above|below|side|front)|backlit|back ?light|rim(?: light)?|side ?light|key|fill|soft|hard|warm|cool|cold|low sun|"
                    r"long shadows|falloff|high-key|low-key|chiaroscuro|silhouette)\b", re.I)
_AIR = re.compile(r"\b(haze|mist|fog|dust|rain|drizzle|spray|smoke|steam|snow|embers|sparks|god rays|volumetric|pollen|motes)\b", re.I)
_EMPTY = re.compile(r"\b(beautiful|epic|stunning|masterpiece|breathtaking|amazing|gorgeous|awesome|incredible)\b", re.I)
_SPEED = re.compile(r"\b(amplitude|speed|slow(?:ly)?|fast|steady|gentle|gradual(?:ly)?)\b", re.I)
_INSTRUMENT = re.compile(r"\b(piano|strings?|cello|violin|viola|bass|drums?|percussion|flute|bansuri|sitar|tabla|tanpura|veena|guitar|harp|horn|trumpet|woodwind|oboe|clarinet|"
                         r"synth|pad|choir|voices?|bells?|drone|marimba|santoor|sarod|shehnai|mridangam|harmonium|orchestra|tempo|bpm)\b", re.I)


# Decision 8 (plan section 25.3, at its default): one camera move for the whole clip. In H3 a move asked for in one cut
# tends to carry over the whole clip (one run note; run R3 tests it), so the planner, every wording a model reads and the
# self-check say the same.
ONE_MOVE = "one camera move for the whole clip"
DIGEST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "craft_digest")
_digests = {}


def digest(name):
    """A craft digest's text ("plan": D1; "shot": D2; "local": D3), without its header (the header is for people: the skill sections it
    was written from and their hashes). "" when the pack does not carry it."""
    if name not in _digests:
        try:
            with open(os.path.join(DIGEST_DIR, name + ".md"), encoding="utf-8") as f:
                t = f.read()
        except OSError:
            t = ""
        _digests[name] = re.sub(r"\A\s*<!--.*?-->\s*", "", t, flags=re.S).strip()
    return _digests[name]


def direct_skill(skill):
    """What a cloud model reads first for Direct the shot and Direct every shot: the director skill, then the shot digest
    (D2), as one part, so it is cached with the skill and counted wherever the skill is (the price lines; `book` on Direct
    every shot's card). "" without a skill (the local AI reads D3 instead, in DEEP). A skill that carries the digest
    already (the route's, handed on to shotwords.refine by Direct every shot) gets it once, not twice."""
    if not skill:
        return ""
    d2 = digest("shot")
    if not d2 or skill.endswith(D2_HEAD + d2):
        return skill
    return f"{skill}{D2_HEAD}{d2}"


D2_HEAD = "\n\n===== The craft of one shot (the Studio's digest) =====\n"


def plan_skill(skill):
    """What a cloud model reads first for Plan with AI: the director skill, then the plan digest (D1), as one part, so it
    is cached with the skill and counted on the Plan card (step 7a). "" without a skill, as direct_skill. A skill that
    ends in D1 already gets it once, not twice."""
    if not skill:
        return ""
    d1 = digest("plan")
    if not d1 or skill.endswith(D1_HEAD + d1):
        return skill
    return f"{skill}{D1_HEAD}{d1}"


D1_HEAD = "\n\n===== The craft of planning a film (the Studio's digest) =====\n"


def lens_for(size):
    return LENS.get(str(size or "").upper())


def has_move(text):
    return bool(_MOVE.search(str(text or "")))


def lens_sentence(size, photo, text=""):
    """The lens (or, in a drawn medium, the depth) of a cut as one sentence, when `text` does not already say it. "" otherwise."""
    L = lens_for(size)
    if not L:
        return ""
    if photo:
        return "" if (_LENS.search(text) and _APERTURE.search(text)) else f"Shot on a {L[0]} lens at {L[1]}, {L[2]}."
    if _DEPTH.search(text):
        return ""
    close = str(size).upper() in ("ECU", "CU", "MCU", "MS")
    return "The background is drawn loosely and softly behind the subject." if close else "The whole frame is drawn crisply, from the foreground to the distance."


def drawn_text(look):
    """Is a look sentence (the film's own) a drawn or painted medium? Read from its words."""
    return bool(re.search(r"paint|watercolou?r|drawing|drawn|illustration|pencil|graphite|\bink\b|line art|cel\b|anime|2d animation|hand-painted|woodcut|charcoal|sketch", str(look or ""), re.I))


def photographic(style):
    """Does this style speak of lenses (a film or photo look), or is it a drawn or painted medium?"""
    if style and style.get("drawn") is not None:  # the style says so itself (styles.py)
        return not style["drawn"]
    text = " ".join(str((style or {}).get(k) or "") for k in ("style_addon", "still_image_preamble")).lower()
    return bool(re.search(r"\blens|\bmm\b|camera|photo", text)) and not re.search(r"not photoreal|not a photograph", text)


DEEP = [
    "=== MORE OF THE CRAFT ===",
    "- Staging: put the frame in depth, with something near, the subject in the middle and the world behind. In a wide shot give a ruler for scale (one small figure, a doorway). "
    "Keep screen direction: someone travelling left to right keeps doing so.",
    "- Sealing a move: its name, its direction, how far (small or large amplitude), how fast, what it starts on, what it stops on, and what stays still. A push in walks the camera "
    "closer; a zoom only enlarges. A pan turns in place; a truck slides sideways. A tilt turns up or down; a pedestal lifts the whole camera.",
    "- Light, in a gaffer's words: golden hour (warm low sun, long soft shadows); overcast (even soft daylight); soft side light (from one side, gentle falloff, a readable face); "
    "practical light (a lamp or a fire in the scene, and faces catch it); moonlight (cool, deep soft shadows, a thin rim); rim light (a thin edge of light that parts the subject "
    "from a darker ground). A face keeps a catchlight and stays readable.",
    "- Air: thin haze; dust motes in a sunbeam; rain lit from behind by a lamp; low mist that glows; steam or smoke curling up, lit from behind. One of these, the same through the shot.",
    "- A held near-quiet before something happens is a direction too: write it in the soundscape.",
]
LOCAL = digest("local")  # D3: in DEEP for a clip's direction pass only (a still has no wind-up and no settle)
if LOCAL:
    DEEP.insert(-1, LOCAL)
EXAMPLE = ("AN ANSWER THAT IS WELL DIRECTED. It shows the shape and the length to aim for. It is another film: take nothing from its story.\n"
           '{"shots": [{"n": 1, "description": "A medium wide shot at eye level of a small workshop, a workbench near the camera, the woman at the upturned wheel on the left and the man on '
           'the right. The camera holds a static shot on a 35 mm lens at f/4, both faces sharp and the shelves behind gently soft. A warm desk lamp lights them softly from the left, with cool '
           'daylight from the rain-streaked window behind. Thin haze hangs in the lamp\'s beam. She tightens the wheel; he shifts his weight."}, {"n": 2, "description": "a close-up of the '
           'man\'s face as he looks up, on an 85 mm lens at f/2. The camera pushes in with small amplitude at slow speed, stopping on his eyes. The same warm lamp from the left and cool '
           'window light behind. He folds the paper once along its crease."}], "overall_soundscape": "Rain ticks on the shop window, close. A ratchet clicks, then the soft rasp of folded '
           'paper.", "non_diegetic_music": "N/A"}')


def brief(mode, aspect="16:9", photo=True, carried=False, deep=False, local=True):
    """What the local AI is told about directing. `mode`: t2v, i2v, fl2va, ref2va or image. `deep` (the direction pass, which
    has the window to itself): more of the craft, and one answer to take the measure of. `local` False (a cloud model, sent
    the director skill with D2): D3 is left out, since it is the local AI's digest (the joint review of section 25)."""
    tall = str(aspect) in ("9:16", "4:5", "3:4", "2:3")
    out = ["=== HOW TO DIRECT A CUT ===",
           "Say once, plainly, each thing the model would otherwise guess, in this order: the framing; who or what is in it and where they stand; the one visible action; "
           "the camera; the light; what is in the air."]
    if photo:
        out.append("- Lens: name the focal length and aperture the plan gives for the cut, once (\"on a 35 mm lens at f/4\"), with what that leaves sharp and what soft.")
    else:
        out.append("- Depth: this is a drawn or painted medium, so say depth the way the medium shows it (a close shot has a loose, soft background; a wide shot is drawn crisply to the "
                   "distance) and leave lens numbers out.")
    out.append(f"- Camera: {ONE_MOVE}, in the cut where it happens, written as an action with its official name, its amplitude and its speed, where it starts and where it stops: "
               "\"The camera pushes in with small amplitude at slow speed toward her hands, stopping on a close-up.\" Every other cut, and a cut the plan says is static, holds a static shot. "
               "Official names: " + ", ".join(MOVES) + ".")
    out.append("- Light: its source, its direction, whether it is hard or soft, and its colour (\"soft overcast daylight from the left, cool, with a warm lamp behind her\"). "
               "Keep the same light in every cut of the shot unless something in the story changes it.")
    out.append("- Air: put one thing in the air and, where it should glow, light it from behind (thin haze, dust in a sunbeam, rain lit by a lamp). Keep it thin where a face must be read.")
    if mode != "image":
        out.append("- The tiniest detail, from the plan only: where each person is in the place and the frame, and their pose; what passes between the camera and "
                   "each person (a rope or a railing in front of them); which way each faces and how the camera sees them; what each hand holds and how it looks; "
                   "each thing's look and state; each movement's direction relative to the camera; the events in order, with their times. One continuous shot "
                   "unless the plan cuts. What the plan does not say stays unsaid.")
    out.append("- Life: one small true motion for each living thing (a blink, cloth or hair moving, a shift of weight), and only what the place and its weather make likely. Breath shows only in cold air.")
    if mode == "i2v":
        out.append("- This clip starts on a picture. The first cut begins from <Picture 1> and keeps what it shows (who, what they wear, where they stand, the light), then tells the path "
                   "forward: the action begins, develops, and comes to a result. Describe the motion, not the picture again, and keep the light the picture already has. "
                   "Give nobody a pose or a place in the frame that the plan does not give: the picture already shows where everyone is.")
    if mode == "fl2va":
        out.append("- This clip runs from a first picture to a last one. Spend the words on the path between them: the first state, the changes one can see, then settling into the last "
                   "picture's exact pose, framing and light at the end. Prefer one continuous shot.")
    if carried:
        out.append("- This clip carries on from the clip before as one unbroken take: keep its light, its place and its screen direction.")
    if tall:
        out.append(f"- The film is vertical ({aspect}). Tilts, pedestal moves, cranes and depth carry a tall frame better than sideways moves; where the style says 16:9, the film's {aspect} is meant.")
    elif str(aspect) != "16:9":
        out.append(f"- The film's frame is {aspect}; where the style says 16:9, the film's {aspect} is meant.")
    out.append("- A sacred or revered figure: a level camera, the face lit and readable, calm posing.")
    out.append("- Leave out words that only praise (beautiful, epic, stunning): once the style and the camera are named they add nothing.")
    if mode != "image":
        out += ["=== HOW TO WRITE THE SOUND ===",
                "- overall_soundscape: one to four sentences for the whole clip. Each sound as its source, its action and its distance (\"rain on clay roof tiles, close; a dog barking far off\"). "
                "Add the sounds of the action already written (footsteps, cloth, water). Only sounds whose source is in the plan or the place. Spoken words do not go here.",
                "- non_diegetic_music: one to three sentences that name the instruments, the tempo and how the level changes across the clip, or N/A when the scene should have only its own sound."]
    if deep:
        out += [x for x in DEEP[:-1] if x != LOCAL] if mode == "image" else [x for x in DEEP if local or x != LOCAL]
        if mode != "image" and photo:
            out.append(EXAMPLE)
    return "\n".join(out)


# ---------------------------------------------------------------- the self-check
def _which(ns):
    """[2] -> "Cut 2"; [1, 2] -> "Cuts 1 and 2"."""
    ns = [str(n) for n in ns]
    if not ns:  # asked for while building advice that will not be shown
        return "No cut"
    return f"Cut {ns[0]}" if len(ns) == 1 else "Cuts " + ", ".join(ns[:-1]) + " and " + ns[-1]


_STEMS = ("push", "pull", "zoom", "pan", "truck", "tilt", "pedestal", "arc", "track", "cran", "shak", "roll", "dolly", "handheld", "whip", "pov")


def _move_name(found):
    """A move as the self-check names it, whatever its form: "pushes in" and "pushing in" are both "push in"."""
    w = found.lower().split()
    stem = next((s for s in _STEMS if w[0].startswith(s)), w[0])
    return " ".join([{"shak": "shake", "cran": "crane"}.get(stem, stem)] + w[1:])


def _sentences(t):
    return [s for s in re.split(r"(?<=[.!?])\s+", " ".join(str(t or "").split())) if s.strip()]


def review(text, mode, cuts=None, aspect="16:9", photo=True, parsed=None):
    """The skill's checklist, read by code. -> [{key, ok, text}] in a fixed order; `ok` False is advice, never a refusal.
    `parsed` is prompter.parse(text) for a clip; `cuts` the plan's cuts (for the usual lens of each size)."""
    out = []

    def add(key, ok, good, advice):
        out.append({"key": key, "ok": bool(ok), "text": good if ok else advice})

    bodies = [(s["n"], s["body"]) for s in (parsed or {}).get("shots", [])] if mode != "image" else [(1, " ".join(str(text or "").split()))]
    whole = " ".join(b for _, b in bodies)
    size_of = {int(c.get("n", i + 1)): str(c.get("size_key") or "") for i, c in enumerate(cuts or [])}
    if photo:
        missing = [n for n, b in bodies if not (_LENS.search(b) and _APERTURE.search(b))]
        hint = ""
        if missing and lens_for(size_of.get(missing[0])):
            L = lens_for(size_of[missing[0]])
            hint = f" This framing usually takes {L[0]} at {L[1]}."
        add("lens", not missing, "Every cut names its lens and aperture." if mode != "image" else "The lens and aperture are named.",
            (f"{_which(missing) + (' names' if len(missing) == 1 else ' name') if mode != 'image' else 'The picture names'} no lens and aperture, so the focus is left to chance.{hint}"))
    else:
        missing = [n for n, b in bodies if not _DEPTH.search(b)]
        add("lens", not missing, "The depth of each cut is said in the medium's own terms.", "Nothing says what is sharp and what is soft.")
    if mode != "image":
        none = [n for n, b in bodies if not _MOVE.search(b)]
        # decision 8: one camera move for the whole clip. Only what the camera does is counted (a sentence that names the
        # camera, or a move by its own name), so "the kite arcs" is no move; a held camera is none.
        moves = []
        for n, b in bodies:
            for s in _sentences(b):
                if re.search(r"\bcamera\b|^(?:static shot|push in|pull out|zoom|pan|truck|tilt|pedestal|arc shot|tracking shot|pov)\b", s, re.I) and not _STATIC.search(s):
                    moves += [(n, _move_name(m.group(0))) for m in _MOVE.finditer(s)]
        names = list(dict.fromkeys(name for _, name in moves))
        # the speed is read in the sentences that name the move: "even, gentle light" elsewhere in the cut is no speed
        # (page review of the local trial's fixes, 2: Temple pond S03's moved "pulling back" read as paced)
        loose = [n for n, b in bodies if _MOVE.search(b) and not _STATIC.search(b) and not any(_SPEED.search(s) for s in _sentences(b) if _MOVE.search(s))]
        if none:
            add("move", False, "", f"{_which(none)} {'does' if len(none) == 1 else 'do'} not say what the camera does. Say Static Shot when it holds.")
        elif len(names) > 1:
            add("move", False, "", f"The clip asks for {len(names)} camera moves ({', '.join(names)}). In H3 a move carries over the whole clip: "
                                   f"{ONE_MOVE} reads best. Hold the other cuts still, and give the other move its own shot.")
        elif loose:
            add("move", False, "", f"The camera move in {_which(loose).lower()} has no speed or amplitude, so it runs until the clip ends. Say how far and how fast.")
        else:
            add("move", True, f"{ONE_MOVE[0].upper() + ONE_MOVE[1:]}, with its speed.", "")
    first = bodies[0][1] if bodies else ""
    add("light", _SOURCE.search(whole) and _SHAPE.search(whole), "The light has a source and a direction or quality.",
        "The light is not directed: name its source, where it comes from, and whether it is hard or soft." if not _SOURCE.search(whole)
        else "The light has a source but no direction or quality: say where it comes from and whether it is hard or soft.")
    add("air", _AIR.search(whole), "Something is in the air.", "Nothing is in the air. A thin haze, dust or rain, lit from behind, keeps the frame from looking empty.")
    empty = sorted({m.group(0).lower() for m in _EMPTY.finditer(whole)})
    if empty:
        add("words", False, "", f"These words only praise and add nothing: {', '.join(empty)}.")
    if str(aspect) != "16:9" and "16:9" in str(text):
        add("frame", False, "", f"The prompt says 16:9, and the film is {aspect}.")
    if mode != "image" and parsed:
        sc = (parsed.get("fields") or {}).get("overall_soundscape", "")
        mu = (parsed.get("fields") or {}).get("non_diegetic_music", "")
        n_sc = len(_sentences(sc))
        add("sound", sc.strip() and sc.strip().upper() != "N/A" and n_sc <= 4 and "<d>" not in sc, "The soundscape names the sounds of the place and the action.",
            "The soundscape is empty: name the sounds of the place and the action, each with its distance." if not sc.strip() or sc.strip().upper() == "N/A"
            else ("The soundscape holds a spoken line; spoken words belong in the shot." if "<d>" in sc else f"The soundscape runs to {n_sc} sentences; one to four is enough."))
        is_na = mu.strip().upper() in ("N/A", "N/A.")
        add("music", is_na or (_INSTRUMENT.search(mu) and len(_sentences(mu)) <= 3), "No score: the scene keeps its own sound." if is_na else "The score names its instruments.",
            "The score has no instruments or tempo. Name them, or write N/A for no score." if not _INSTRUMENT.search(mu) else "The score runs long; one to three sentences is enough.")
        lines = [m.group(1) for s in parsed.get("shots", []) for said in s.get("said", []) for m in re.finditer(r"<d>(.*?)</d>", said, re.S)]
        bad = []
        for l in lines:
            words = re.sub(r"^\[[^\]]*\]\s*", "", l.strip())
            if not re.match(r"^\[[A-Za-z ]+\]", l.strip()):
                bad.append("a spoken line has no [Language] tag")
            elif '"' in words or "“" in words:
                bad.append("a spoken line is in quotation marks; inside <d> only the words go")
            elif len(words.split()) > 25:
                bad.append(f"a spoken line is {len(words.split())} words; short lines are spoken best")
            elif words and words[-1] not in ".?!":
                bad.append("a spoken line does not end with . ? or !")
        if lines:
            add("lines", not bad, f"{'The spoken line is' if len(lines) == 1 else 'The spoken lines are'} in H3's form.", (bad[0][0].upper() + bad[0][1:] + ".") if bad else "")
    return out
