"""Direct the words: the AI passes inside Edit the shot (Phase A, part 2, of 2026-11-24; plan section 25, step 5a).

The Prompter
rewrites a built prompt, and a prompt written that way drifts from the shot's fields (two sources of truth). Here the AI
writes the fields themselves, and the answer goes back into Edit the shot's boxes, unsaved: the owner reads it there,
with What H3 will read beside it, and Save the shot is the only write. Nothing here saves, queues or retries.

Two presses, one set of rules (RULES), each told the film's look (prompter.film_look: one look per film until Phase 3):
  "style"   Refine in the film's look: what happens, how it looks, the opening, the sound and the music, written in the
            film's look; with the handbook ticked, the Promptor's director handbook, read at run time from its copy
            (promptor.py: never copied into this pack).
  "direct"  Direct the shot: what happens, how it looks and the camera of each cut, and the sound when it has more to
            say. The local AI reads the craft brief in depth (craft.brief(deep=True), with the local lines, D3); a cloud
            model reads the director skill and the shot digest, D2, first (craft.direct_skill).
A move with the camera as its subject that lands in what happens or how it looks is moved to Camera with a note, never
refused: an answer may have been paid for (plan section 25.4). So is a move said as "the view", "the frame" or "the
shot" ("The view widens to show the pavilion"), and a part longer than its box, or cut off at its limit, keeps its last
whole sentence or the box's words, with a note: one part never refuses the rest (the local trial of step 5, 2026-11-27).

The AI writes words only. The app keeps: a cut's "<name> speaks" (it places a spoken line), each moment (its time and
words are the owner's), every time ("At about N seconds" is set again by pace's rule when the prompt is built), the
spoken lines and the narration, the framing and the placement, the look's own sentence and the lens."""
import copy
import json
import re

from . import compile as CP
from . import visual_refs as VR
from . import craft as CR
from . import film_direction as FD
from . import cut as CUT
from . import lint as LN
from . import pace as PC
from . import project as PR
from . import prompter as PM
from . import promptor as PT
from . import shotcheck as SC
from . import styles as STY

FIELD_MAX = 400  # the shot's sound and music hold 400 characters (project.edit_shot), how the shot opens 300
OPENS_MAX = 300
CAMERA_MAX = PR.CAMERA_CHARS  # 200
LOOK_MAX = PR.CUT_LOOK_CHARS  # 400
LOOK_SENTENCES = 3
STEPS = ("style", "direct")
STEP_WORD = {"style": "refine in the film's look", "direct": "direct the shot"}  # the spend log's words for a press
SYSTEM = ("You write the fields for one shot. Studio defaults to LTX-2.5. Describe visible action and sound "
          "in present tense, preserve continuous camera moves and leave model syntax to Studio. "
          "You are given the shot's plan and the present words of the parts you may change.")
JOB = {"style": "Rewrite the parts asked for so the shot reads clearly, concretely and fully in the film's look, with small true motions, so the clip has no gaps for the engine to guess.",
       "direct": ("Direct the shot as a film director would. Keep what happens, and say what is still left to chance in each cut: its subject and pose, how it looks "
                  "(the depth, the light, what is in the air), what the camera does, the small true motions, and the sound.")}
# The one set of rules both passes are given, word for word (plan section 25, step 5a). The music ask is the instruments,
# the tempo and the level, with no mood word (as in step 7a).
RULES = f"""The app writes everything else itself: the look's own sentence, the framing and the lens of each cut, where each person is and which way they face, each moment inside a cut, every time, the spoken lines and the narration. You write only the parts in the shape you are given.

Answer with JSON only, in the shape you are given. Rules for what you write:
- Call people and things by their names. Never write <Picture N> or <Subject N>.
- "opening" (when it is asked for): how the shot opens, as one phrase of who is where and how, such as "Mira sitting at the window, her hands in her lap".
- "shots": one entry for every camera cut, in the same order, with the same numbers. Each "description" is what is seen and what happens in that cut, in the present tense, beat by beat in the order the present words have them. It names no framing, no lens and no camera: those have their own places. A cut marked KEEP keeps its description word for word.
- "look" in each cut: how the cut looks while it stands still, in one or two sentences: its depth, its light (its source, its side, hard or soft, its colour), what is in the air, its textures. Nothing that moves, and nothing about the camera.
- "camera" in each cut (when it is asked for): what the camera does, as a short phrase with the move's name, how far, how fast, where it starts and where it stops. {CR.ONE_MOVE[0].upper() + CR.ONE_MOVE[1:]}: write it in the cut where it happens, and "static" in every other cut.
- Write no time ("At about N seconds", "after two seconds"): the app sets the times.
- Add nothing to the story: no action, event, person, animal or object that the plan does not give, and nothing the moments of a cut already say. Write no spoken words.
- No sound in a description, a look or the opening. "overall_soundscape": the sounds of the place and of the action only, each from a source the plan or the place has, at most 60 words. "non_diegetic_music" (when it is asked for): the instruments, the tempo and the level (how loud it sits under the scene), in one or two sentences, or N/A when the present music is empty."""
# The fields passes' last word (plan section 25, step 5a). The drawer's clip passes write H3's whole prompt and keep
# prompter.LAST_WORD_RICH, which asks for the framing and the lens in each description; here those have their own places.
LAST_WORD_FIELDS = ("Now answer with the JSON. Each description is one to four sentences, at most 90 words, and each look one or two sentences; "
                    "they hold no framing, no lens and no camera, which have their own places. Do not quote or explain the rules.")

# ---------------------------------------------------------------- the camera, said in the words: moved to Camera
# A sentence whose subject is the camera and whose verb is a move ("The camera slowly pushes in toward her face"), or the
# part of one after "as", "while", "and" or "then", or a lead "As the camera pans left, ...". Kept as Camera's own words,
# in the form compile says them ("pushing in slowly toward her face": "The camera is pushing in slowly toward her face."),
# with the move by its official name, its way ("in", "left") beside it and the adverb after them, so Director's check
# and the two-moves note read the move (review of 5a). "She shakes her head" and "the kite arcs" are not about the
# camera: they stay.
_ING = {"pushes": "pushing", "pulls": "pulling", "pans": "panning", "tilts": "tilting", "tracks": "tracking", "trucks": "trucking", "dollies": "dollying",
        "cranes": "craning", "arcs": "arcing", "orbits": "orbiting", "circles": "circling", "zooms": "zooming", "follows": "following", "rises": "rising",
        "lowers": "lowering", "drifts": "drifting", "glides": "gliding", "moves": "moving", "sweeps": "sweeping", "swings": "swinging", "creeps": "creeping",
        "slides": "sliding", "booms": "booming", "rolls": "rolling", "shakes": "shaking", "holds": "holding", "stays": "staying", "remains": "remaining",
        "settles": "settling", "stops": "stopping", "descends": "descending", "climbs": "climbing", "travels": "travelling", "pedestals": "pedestalling",
        "whips": "whipping", "retreats": "retreating", "lingers": "lingering", "hovers": "hovering", "keeps": "keeping", "starts": "starting", "begins": "beginning"}
_WAY = r"(?:in|out|back|left|right|up|down|forward|clockwise|counterclockwise)"
_CAM = re.compile(r"(?:^(?P<sub>(?:as|while|when)\s+)?(?:(?:then|and|now|finally),?\s+)?|(?P<join>,\s*|\s+(?:as|while|and|then|before|after)\s+))the camera\s+(?:(?P<adv>\w+ly)\s+)?"
                  r"(?P<verb>is\s+\w+ing|" + "|".join(_ING) + r"|is)\b(?P<rest>.*)$", re.I | re.S)
# The same move said with the view, the frame or the shot as its subject ("The view widens to show the pavilion", "The
# view pulls back to show one tiny figure": the local trial of step 5, Temple pond S03 and ep01 C04, with Camera static).
# Only a verb that names a move counts: "the shot holds on her face", "the frame is a painting" and "the frame fills with
# mist" stay. "Widens" is pulling back and "narrows" or "tightens" pushing in. "We" is never read ("we see her" is no move).
# A verb that also says where the eye goes in the scenery ("the view rises to the temple roof", "the view drifts into
# haze", "the frame follows the curve of the steps") is no move by its name, so it stays where it is (safety review I1).
_VIEW_WAY = {"widens": ("pulls", "back"), "narrows": ("pushes", "in"), "tightens": ("pushes", "in")}
_VIEW_MOVES = ("pushes", "pulls", "pans", "tilts", "tracks", "trucks", "dollies", "cranes", "arcs", "orbits", "zooms")
_VIEW = re.compile(r"(?:^(?P<sub>(?:as|while|when)\s+)?(?:(?:then|and|now|finally),?\s+)?|(?P<join>,\s*|\s+(?:as|while|and|then|before|after)\s+))the (?:view|frame|shot)\s+"
                   r"(?:(?P<adv>\w+ly)\s+)?(?P<verb>" + "|".join(list(_VIEW_WAY) + list(_VIEW_MOVES)) + r")\b(?P<rest>.*)$", re.I | re.S)
# "The view reveals the pavilion", "the view rises to the roof": no move is named, so it stays where it is, and a Camera
# that holds still is said. "Follows" is left alone: "the frame follows the curve of the steps" is a line in the picture.
_VIEW_REVEALS = re.compile(r"\bthe (?:view|frame|shot)\s+(?:\w+ly\s+)?(?:reveals|opens (?:up|out)|widens|narrows|rises|lowers|drifts|glides|sweeps|slides|"
                           r"booms|descends|climbs|travels|pedestals|whips|retreats|circles|moves)\b", re.I)
_HELD = re.compile(r"^\s*(?:a\s+)?(?:static|still|steady|locked|in place)\b|^\s*(?:holds|is)\s+(?:a\s+)?(?:static|still|locked)", re.I)
_STILL_VERBS = ("lingering", "hovering")  # "the camera lingers on her face": it holds
_SIDEWAYS = ("drifting", "gliding", "sliding", "moving", "sweeping", "creeping", "travelling", "dollying")


def _official(head, way):
    """A move said by a verb that is no official name -> the official one: (the -ing verb, its way)."""
    if head == "following":
        return "tracking", way
    if head in ("orbiting", "circling"):
        return "arcing", way
    if head in ("rising", "climbing") or (head == "booming" and way in ("", "up")):
        return "craning", "up"
    if head in ("lowering", "descending") or (head == "booming" and way == "down"):
        return "craning", "down"
    if head == "retreating":
        return "pulling", "back"
    if head == "swinging" and way in ("left", "right"):
        return "panning", way
    if head in _SIDEWAYS:
        return {"left": ("trucking", "left"), "right": ("trucking", "right"), "in": ("pushing", "in"), "forward": ("pushing", "in"),
                "back": ("pulling", "back"), "out": ("pulling", "back"), "up": ("craning", "up"), "down": ("craning", "down")}.get(way, (head, way))
    if head == "pushing" and not way:
        return "pushing", "in"
    if head == "pulling" and not way:
        return "pulling", "back"
    return head, way


def _move_words(verb, adv, rest):
    """Camera's words for a move: the -ing verb by its official name, its way, the adverb, then the rest."""
    v = verb.lower()
    head = v.split()[-1] if v.startswith("is ") else _ING.get(v, v)
    rest = rest.strip(" ,")
    m = re.match(r"^(?:(\w+ly)\s+)?(" + _WAY + r")\b[\s,]*", rest, re.I)
    way = ""
    if m:
        adv, way, rest = adv or m.group(1), m.group(2).lower(), rest[m.end():]
    head, way = _official(head, way)
    rest = re.sub(r"\b(and|then)\s+(" + "|".join(_ING) + r")\b", lambda x: f"{x.group(1)} {_ING[x.group(2).lower()]}", rest, flags=re.I)  # "and tilts up": "and tilting up"
    return " ".join(x for x in [head, way, adv.lower() if adv else "", rest] if x)


# "pans left and the kite rises": a clause after "and" with its own subject and verb is not the camera's. A clause that
# ends on its verb counts only with a verb of a body or a thing moving ("the pier lights" is a noun, not a clause).
_AND_ELSE = re.compile(r"\s+and\s+(?!(?i:the camera)\b)(?=(?:(?:the|a|an|his|her|their|its|one)\s+(?:\w+\s+){0,2}?\w+|she|he|they|it|[A-Z][a-z]+)\s+(?P<v>\w+(?:s|ed))\b(?P<more>\s+\w)?)")
_ALONE = {"rises", "falls", "lifts", "turns", "runs", "walks", "flies", "drifts", "sways", "flutters", "settles", "moves", "spins", "dips", "sinks", "bobs",
          "trembles", "flickers", "glows", "opens", "closes", "stands", "sits", "nods", "smiles", "laughs", "waits", "breathes", "rolls", "swings", "shakes",
          "stops", "leaves", "enters", "arrives", "looks", "watches", "listens", "kneels", "bows", "jumps", "climbs"}


def _cap(t):
    t = t.strip(" ,").rstrip(".")
    return t[0].upper() + t[1:] + "." if t else ""


def _q(t, n=90):
    """Words quoted in a note: whole, or cut at a word with "..." (page review of the trial's fixes, 6)."""
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def _split(sentence):
    """A sentence -> ([the sentences left for the words], Camera's words, held), or None when it says no camera move."""
    s = " ".join(str(sentence or "").split()).rstrip(".!")
    m = _CAM.search(s) or _VIEW.search(s)
    if not m:
        return None
    verb, adv, rest = m.group("verb"), m.group("adv"), m.group("rest")
    if verb.lower() in _VIEW_WAY:  # "the view widens to show ...": pulling back to show ...
        verb, way = _VIEW_WAY[verb.lower()]
        rest = f" {way}{rest}"
    v = verb.lower()
    if v == "is" and not _HELD.search(rest) and not CR._STATIC.search(verb + rest):
        return None  # "the camera is low, at knee height": where it is, not a move
    left = []
    if m.group("sub"):  # "As the camera pans left, Meera stands."
        rest, _, main = rest.partition(",")
        if main.strip():
            left.append(_cap(main))
    a = next((x for x in _AND_ELSE.finditer(rest) if x.group("more") or x.group("v").lower() in _ALONE), None)
    if a:
        left.append(_cap(rest[a.end():]))
        rest = rest[:a.start()]
    before = s[:m.start()].strip(" ,")
    joined = (m.group("join") or "").strip(" ,")
    if before and joined:  # "Meera sits on the parapet as the camera pans left": Meera sits on the parapet.
        left.insert(0, _cap(before))
    if CR._STATIC.search(verb + " " + rest) or _ING.get(v) in _STILL_VERBS or (v in ("is", "holds", "stays", "remains", "keeps") and _HELD.search(rest)):
        return left, "static", True
    phrase = _move_words(verb, adv, rest)
    if before and not joined:  # "As she turns, the camera pans left": the move, then when
        phrase += ", " + before[0].lower() + before[1:]
    return left, phrase, False


def camera_phrase(sentence):
    """A sentence about what the camera does -> (Camera's words, held). None when the camera is not its subject or its
    verb is no move ("The camera sees her from behind" stays where it is)."""
    got = _split(sentence)
    return (got[1], got[2]) if got else None


def _sentences(t):
    return [s for s in re.split(r"(?<=[.!?])\s+", " ".join(str(t or "").split())) if s.strip()]


def camera_out(text):
    """Words with the camera's moves taken out -> (the words left, [(the words taken out, Camera's words, held)])."""
    kept, moved = [], []
    for s in _sentences(text):
        got = _split(s)
        if not got:
            kept.append(s)
            continue
        kept += got[0]
        moved.append((s, got[1], got[2]))
    return " ".join(kept), moved


# "near 1.5 seconds" and "around 2 seconds" are times too (the local trial of step 5: cedar_halt S02's music kept one)
_TIME_SAID = re.compile(r"\b(?:at|after|by|until|for|within|near|around|about)\s+(?:about\s+|around\s+)?(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|a few)\s*(?:s|secs?|seconds?)\b", re.I)


def camera_fault(text):
    """Why words cannot be Camera's, or "": the app writes every spoken line, time, cut mark and picture (CLAUDE.md), and
    since step 5a the AI writes into Camera too (review of 5a). Its words are then not used, and it is said."""
    t = str(text or "")
    if "<d>" in t or "</d>" in t or PM._SPEECH.search(t):
        return "put words in someone's mouth"
    if PM._SHOT.search(t) or PM._ANY_STAMP.search(t) or PM._RANGE.search(t) or _TIME_SAID.search(t) or PM.TIMES.search(t):
        return "name a cut or a time"
    if PM._PICTURE.search(t) or PM._SUBJECT.search(t):
        return "name a picture"
    return ""


def _names(t):
    """The moves words name, by the self-check's names ("pushes in" and "pushing in" are both "push in")."""
    return {CR._move_name(m.group(0)) for m in CR._MOVE.finditer(str(t or "")) if not CR._STATIC.search(m.group(0))}


def _plain_words(t):
    """Words for comparing two camera phrases: lower case, the words alone, one space between."""
    return " ".join(re.findall(r"[a-z0-9']+", str(t or "").lower()))


def _with_moved(cam, moved, i, where, notes):
    """The cut's camera with the moves the words asked for: in place of a held camera, else after it while it fits. A held
    camera in the words is taken out; a move Camera already names is not said twice; words Camera cannot carry stay out."""
    moves = []
    for said, ph, held in moved:
        bad = camera_fault(said)
        if bad:
            notes.append(f"Cut {i + 1}: the AI wrote what the camera does into {where}, in words that {bad} (\"{_q(said)}\"); they were left out.")
        elif held:
            notes.append(f"Cut {i + 1}: the AI wrote that the camera holds still into {where} (\"{_q(said)}\"); it was taken out, since Camera says what the camera does.")
        else:
            notes.append(f"Cut {i + 1}: the AI wrote what the camera does into {where} (\"{_q(said)}\"); it was moved to Camera.")
            moves.append(ph)
    if not moves:
        return cam or "static"
    held = not cam or re.match(r"^(?:static|locked)", cam, re.I)
    if not held:
        has, said = _names(cam), _plain_words(cam)
        # the same move by its name, or the same words (the joint review of section 25: "tilting into a dutch angle" names
        # no move the self-check knows, and was said twice)
        again = [ph for ph in moves if (_names(ph) and _names(ph) <= has) or (_plain_words(ph) and f" {_plain_words(ph)} " in f" {said} ")]
        for ph in again:
            notes.append(f"Cut {i + 1}: Camera already says this move, so \"{ph[:60]}\" is not said twice.")
        moves = [ph for ph in moves if ph not in again]
        if not moves:
            return cam
    new = ", then ".join(moves) if held else cam.rstrip(".") + ", then " + ", then ".join(moves)
    if len(new) <= CAMERA_MAX:
        if not held or len(moves) > 1:  # kept and flagged, never refused (plan section 25.4); decision 8 is advice
            notes.append(f"Cut {i + 1}: Camera now says two moves (\"{new[:120]}\"); {CR.ONE_MOVE} is the house rule, so keep the one this cut needs.")
        return new
    if not held:
        notes.append(f"Cut {i + 1}: the move from {where} does not fit Camera's {CAMERA_MAX} characters with the camera it has, so Camera keeps its words.")
        return cam
    return _fit_phrase(new, CAMERA_MAX, f"cut {i + 1}", notes)


def _fit_phrase(text, limit, what, notes):
    """Camera's words kept to whole phrases that fit its box, and said."""
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    cut = max(t.rfind(", ", 0, limit), t.rfind("; ", 0, limit), t.rfind(". ", 0, limit))
    kept = t[:cut] if cut >= 20 else t[:limit].rsplit(" ", 1)[0]
    notes.append(f"The AI's camera for {what} was longer than Camera's {limit} characters: it is kept up to \"{kept[-40:]}\".")
    return kept.rstrip(" ,;.")


# ---------------------------------------------------------------- what the AI is given
def _people(p):
    return [it["name"] for it in p["library"].values() if it.get("kind") == "person" and it.get("name")]


def present(p, shot_id):
    """The shot's own words as Edit the shot shows them -> {opening, cuts: [{action, look, camera, keep, moments}], sound, music}."""
    sh = p["shots"][shot_id]
    who = _people(p)
    cuts = []
    for c in sh.get("cuts") or [{"action": sh.get("action") or ""}]:
        a = " ".join(str(c.get("action") or "").split())
        cuts.append({"action": a, "look": " ".join(str(c.get("look") or "").split()), "camera": " ".join(str(c.get("camera") or "").split()) or "static",
                     "keep": bool(CP._speaks(a, who)) or not a,
                     "moments": [{"at": float(m.get("at") or 0), "action": " ".join(str(m.get("action") or "").split())} for m in c.get("moments") or []]})
    return {"opening": " ".join(str(sh.get("opens") or "").split()), "cuts": cuts,
            "sound": " ".join(str(sh.get("sound") or "").split()), "music": " ".join(str(sh.get("music") or "").split())}


def why_lines(p, shot_id):
    """The owner's reasons for this shot (plan section 25, step 7b): what its scene is for, the turn, the scene's colour
    and why the shot is in the film, each when it is said. Given to Direct as the reasons to direct by; never compiled."""
    sh = p["shots"][shot_id]
    sc = next((s for s in p["scenes"] if s["id"] == sh.get("scene")), {})
    one = lambda s: " ".join(str(s or "").split())
    rows = [(f"What scene {sc.get('id')} is for", sc.get("intent")), ("The turn", sc.get("turn")), ("Its colour", sc.get("colour_note")),
            ("Why this shot", sh.get("purpose"))]
    return [f"- {k}: {one(v)}" for k, v in rows if one(v)]


WHY_HEAD = ("WHY (the director's own reasons, to direct by: let them shape what you write, and do not copy their words into any part; "
            "the app never puts them into the prompt):")


def _apply_fields(p, shot_id, fields):
    """The shot with the dialog's unsaved fields in it (a copy): what the owner is looking at is what the AI is given."""
    if not fields:
        return p
    q = copy.deepcopy(p)
    PR.edit_shot(q, shot_id, fields)
    return q


def _film_style(lib, look):
    """The style the film's look was chosen from (Story > Look and places), when its words still stand; else None."""
    return STY.find(lib, look["style"]) if look and look.get("style") and lib else None


def request(p, shot_id, base, want, guidance, step="style", handbook=None, lib=None, look=None, local=True):
    """-> (system, user, schema). Text only. Both passes are told the film's look, the one every built prompt states
    (text.style), never a shot's own Prompter style (plan section 25, step 3), and share RULES word for word.
    `handbook`: the Promptor's copy (promptor.load) for the style pass, or None. `local` False: a cloud model, sent the
    director skill with D2, so the brief leaves out D3, the local AI's digest."""
    if step not in STEPS:
        raise ValueError("choose Refine in the film's look, or Direct the shot")
    film = " ".join(str((p.get("text") or {}).get("style") or "").split())
    look = look or PM.film_look(p, lib, shot_id)
    style = _film_style(lib, look)
    mode = PM.detect(p, "clip", shot_id)
    look_rule = f"- The film's look, which the app writes itself: {film}" if film else "- The app writes the look: do not describe it."
    if film:
        look_rule += ("\n- Use this look for the opening and every cut's description, movement and lighting. "
                      "Translate conflicting medium cues from the plan into the chosen medium through concrete "
                      "textures, shading and motion. Preserve weather, season, time of day, identities, action and "
                      "staging. Do not repeat the style name or the supplied look words.")
    task = PM.TASK + "\n" + SYSTEM + " " + JOB[step] + "\n\n" + RULES + "\n" + look_rule
    if step == "style":
        ref = [PT.handbook(handbook, mode) if handbook else "", guidance, style.get("style_addon", "") if style else ""]
    else:
        photo = CR.photographic(style) if style else not CR.drawn_text(film)
        ref = [CR.brief(mode, aspect=str(p.get("aspect") or "16:9"), photo=photo, carried=bool(CUT.carry_plan(p, shot_id)), deep=True, local=local),
               f"THE LOOK, already set (the app writes it; keep to it): {film}" if film else ""]
    ref = [x for x in ref if x]
    system = "\n\n".join(([PM.REFERENCE] + ref if ref else []) + [task])
    plan = PM.shot_plan(p, shot_id)
    n = len(base["cuts"])
    words = [f"HOW THE SHOT OPENS: {base['opening']}"] if base["opening"] and step == "style" else []
    for i, c in enumerate(base["cuts"]):
        words.append(f"CUT {i + 1}{' (KEEP its description, word for word)' if c['keep'] else ''}: {PC.strip_times(c['action']) or '(empty)'}")
        words.append(f"  HOW CUT {i + 1} LOOKS: {c['look'] or '(empty)'}")
        words.append(f"  CAMERA OF CUT {i + 1}{' (the app writes it)' if step == 'style' else ''}: {c['camera']}")
        words += [f"  MOMENT inside cut {i + 1} at {m['at']:g} s (the app writes it; do not repeat it): {m['action']}" for m in c["moments"]]
    words += [f"SOUND: {base['sound']}"] + ([f"MUSIC: {base['music'] or 'N/A'}"] if step == "style" else [])
    want = " ".join(str(want or "").split())[:400]
    plain = "the same shot, said clearly and fully in the film's look" if step == "style" else "the same shot, directed with care"
    why = why_lines(p, shot_id) if step == "direct" else []  # Direct directs by the owner's reasons (step 7b); Refine rewrites in the look
    user = "\n\n".join([f"The shot has {n} camera cut{'s' if n != 1 else ''}.", PM._plan_words(plan, False, looks=False)]
                       + (["\n".join([WHY_HEAD] + why)] if why else [])
                       + ["PRESENT WORDS, part by part:\n" + "\n".join(words), f"WHAT THE DIRECTOR WANTS: {want or plain}", LAST_WORD_FIELDS])
    if step == "direct":
        system += "\n" + FD.guidance("direct", p["shots"][shot_id].get("action") or "")
        links = VR.brief(p, shot_id)
        from . import film_memory
        memory=film_memory.direction(p,shot_id)
        if memory:
            user=memory+"\n\n"+user
        if links:
            user = links + "\n\n" + user
    props = {"opening": {"type": "string", "maxLength": OPENS_MAX}} if base["opening"] and step == "style" else {}
    item = {"n": {"type": "integer"}, "description": {"type": "string", "maxLength": PM.DESC_MAX}, "look": {"type": "string", "maxLength": LOOK_MAX}}
    if step == "direct":
        item["camera"] = {"type": "string", "maxLength": CAMERA_MAX}
    props["shots"] = {"type": "array", "minItems": n, "maxItems": n, "items": {"type": "object", "properties": item, "required": list(item)}}
    # each part is asked for in its own box's length at most (the sound was asked for in 420, PM.SOUND_MAX, and fitted to
    # its 400-character box, so a cut-off 420 refused a whole answer: the local trial of step 5, Temple pond S02)
    props["overall_soundscape"] = {"type": "string", "maxLength": FIELD_MAX}
    if step == "style":
        props["non_diegetic_music"] = {"type": "string", "maxLength": PM.MUSIC_MAX}
    return system, user, {"type": "object", "properties": props, "required": list(props)}


# ---------------------------------------------------------------- what comes back
def _fit(text, limit, what, notes, box="the box"):
    """A part that is longer than its box is kept to its last whole sentence that fits, and said; never cut mid-word.
    -> None when no whole sentence fits: the caller keeps the box's own words (`box` names it in the note). One part
    never refuses the rest of an answer, which may have been paid for (the local trial of step 5, 2026-11-27)."""
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    cut = max(t.rfind(". ", 0, limit), t.rfind("! ", 0, limit), t.rfind("? ", 0, limit))
    if cut < 20:
        notes.append(f"The AI wrote {len(t)} characters for {what}, which holds {limit}, and no whole sentence of it fits, so {box} keeps its words.")
        return None
    notes.append(f"The AI's words for {what} were longer than its box ({limit} characters): they are kept up to their last whole sentence that fits.")
    return t[:cut + 1]


_ENDS = re.compile(r"[.!?][\"'”’)\]]*$")


def _cut_off(raw, cap, what, box, notes, room=None, phrase=False):
    """A part as the AI wrote it -> the part, or None when nothing whole is left of it (the caller keeps the box's words).
    `cap`: the length it was asked for in (the schema's maxLength); `room`: the box's own (cap when not given).
    A part exactly as long as its cap that does not end on a full stop was cut off there, mid-sentence or mid-word, by
    the local AI's grammar (the local trial of step 5: "...with no su", "...the banyan cano"); one longer than its box
    with no full stop (a cloud model is not held to the cap) is cut back the same way: its last whole sentence, else its
    last whole clause (up to a "; " or ", "), else nothing, and it is always said, with the true reason. A part inside
    its box that ends without a full stop is whole, as before, unless a whole sentence stands before its unfinished end
    (PM._whole's reading), which is now said too. `phrase` (Camera): a part inside its box and cap is never cut."""
    t = " ".join(str(raw or "").split())
    if not t or _ENDS.search(t):
        return t
    room = room or cap
    # the local AI's grammar stops a part at exactly its cap; a cloud model is not held to it, so a longer part is only
    # too long for its box when it is past `room` (the reviews of this unit: N4, page 3)
    at_cap = len(str(raw or "")) == cap
    over = len(t) > room
    if not (at_cap or over) and phrase:
        return t
    tail = t[-32:].split(" ", 1)[-1] if len(t) > 32 else t
    cut = max(t.rfind(". ", 0, room), t.rfind("! ", 0, room), t.rfind("? ", 0, room))
    if cut >= (20 if at_cap or over else 41):
        kept, how = t[:cut + 1], "it is kept up to its last whole sentence"
    elif not (at_cap or over):
        return t
    else:
        cut = max(t.rfind("; ", 0, room), t.rfind(", ", 0, room))
        kept, how = (t[:cut].rstrip(" ,;") + ".", "it is kept up to its last whole clause") if cut >= 20 else (None, f"nothing whole is left of it, so {box} keeps its words")
    said = (f"ran to its limit ({cap} characters) and stops mid-sentence" if at_cap
            else f"is longer than its box ({room} characters) and ends without a full stop" if over else "ends without a full stop")
    notes.append(f"The AI's text for {what} {said} (\"...{tail}\"): {how}.")
    return kept


# ---------------------------------------------------------------- the film's look, said again by the AI
# The app writes the film's look once in every prompt (text.style); a look or a description that says it again was the
# AI copying it (the local trial of step 5: Temple pond S02's "a fine canvas grain locked to the picture" in both cuts),
# and one word ("monochrome" in a colour film) can contradict it. Six words in a row shared with the film's look, or the
# chosen style's text, is a repeat; the owner's own words are never taken out.
_REPEAT_RUN = 6
_NOT_THE_LOOK = re.compile(r"\b(monochrome|black[- ]and[- ]white|greyscale|grayscale|sepia)\b", re.I)


def _runs(text, n=_REPEAT_RUN):
    w = re.findall(r"[a-z0-9']+", str(text or "").lower())
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def _shared(sentence, film):
    """The longest run of words a sentence shares with the film's look (`film`: its runs), as the sentence says them."""
    w = re.findall(r"[a-z0-9']+", str(sentence or "").lower())
    best = (0, 0)
    for i in range(len(w) - _REPEAT_RUN + 1):
        if tuple(w[i:i + _REPEAT_RUN]) in film:
            j = i + _REPEAT_RUN
            while j < len(w) and tuple(w[j - _REPEAT_RUN + 1:j + 1]) in film:
                j += 1
            best = max(best, (j - i, i))
    n, i = best
    return _q(" ".join(w[i:i + n]), 120)


def _without_the_look(text, owner, looks, i, where, notes):
    """The AI's words without a sentence that repeats the film's look, and a note for a word that contradicts it ->
    the words left ("" when nothing else was written)."""
    film = _runs(" ".join(looks))
    if not film or not text:
        return text
    mine = set(_sentences(owner))
    kept, gone = [], []
    for s in _sentences(text):
        (gone if s not in mine and _runs(s) & film else kept).append(s)
    if gone:  # the shared words are quoted, so the owner sees why (page review of the trial's fixes, 6)
        notes.append(f"Cut {i + 1}: the AI's words for {where} repeat the film's look (\"{_shared(gone[0], film)}\"), which the app writes into every prompt itself, "
                     f"so {'this sentence was' if len(gone) == 1 else 'these sentences were'} left out: \"{_q(gone[0])}\".")
    left = " ".join(kept)
    said = " ".join(looks).lower()
    odd = sorted({m.group(1).lower() for s in kept if s not in mine for m in _NOT_THE_LOOK.finditer(s) if m.group(1).lower() not in said})
    if odd:
        notes.append(f"Cut {i + 1}: {where} says {', '.join(odd)}, which the film's look does not say. Check the look before saving.")
    return left


# ---------------------------------------------------------------- what happened in the present words, and is gone
def _beat_verbs(sentence):
    """The verbs of a beat (pace.is_beat): the changes it names, its first verb and the later ones, as stems."""
    if not PC.is_beat(sentence):
        return set()
    verbs = {m.group(0).split()[0].lower() for m in CP.CHANGES.finditer(sentence)}
    v = PC._first_verb(sentence)
    if v and v not in PC.STATE_VERBS:
        verbs.add(v)
    verbs.update(PC._later_verbs(sentence))
    # "raises" -> "rais", which "raising" and "raised" start with too; "holds" -> "hold"; "reaches" -> "reach"
    return {re.sub(r"e$", "", re.sub(r"s$", "", x)) if len(x) > 3 else x for x in verbs if x}


def _lost_beats(was, now):
    """The present words' beats whose every verb is gone from the new words -> [the sentence, ...]."""
    out = []
    for s in PC._sentences(" ".join(str(was or "").split())):
        verbs = _beat_verbs(s)
        if verbs and not any(re.search(r"\b" + re.escape(v), now, re.I) for v in verbs):
            out.append(s)
    return out


def _clean_or_none(text, what, sentences, notes):
    """The prompter's one clean (PM._clean: spoken words out, no cut mark or time), or None when nothing is left of the
    AI's words but talk about the form. Every other fault is still a refusal."""
    if not text:
        return None
    try:
        return PM._clean(text, what, sentences, notes)
    except PM.Invalid as e:
        if str(e) == f"the AI left {what} empty":
            return None
        raise


def answer(p, shot_id, base, ans, notes, step="style", rich=False, looks=None):
    """The AI's answer -> the new words, in the dialog's shape: {cuts: [{action, look, camera}], sound, music, opening?}.
    Raises Invalid when it cannot be used (the wrong number of cuts, a picture named, a cut mark or a stamp in the
    sound). A part too long for its box, cut off at its limit, empty or only talk keeps the box's words, with a note.
    `looks`: the film's look and the chosen style's text, which the AI's words should not say again (text.style when
    not given)."""
    looks = [x for x in (looks if looks is not None else [(p.get("text") or {}).get("style") or ""]) if x]
    if isinstance(ans, tuple):
        ans = ans[0]
    if isinstance(ans, str):
        try:
            ans = json.loads(ans)
        except ValueError:
            raise PM.Invalid("the AI did not answer with JSON")
    if not isinstance(ans, dict):
        raise PM.Invalid("the AI did not answer in the shape asked for")
    got = ans.get("shots")
    if not isinstance(got, list) or len(got) != len(base["cuts"]):
        raise PM.Invalid(f"the AI wrote {len(got) if isinstance(got, list) else 0} cuts; this shot has {len(base['cuts'])}")
    cuts = []
    for i, (was, g) in enumerate(zip(base["cuts"], got)):
        g = g if isinstance(g, dict) else {"description": g}
        what = f"cut {i + 1}"
        moved = []
        # A part of the answer that is left empty, or holds only talk about the form, keeps the box's own words and is
        # said: the answer may have been paid for, and the rest of it is used (review of 5a; plan section 25.4)
        if was["keep"]:
            action = was["action"]
        else:
            raw = g.get("description") or g.get("action") or ""
            d = _cut_off(raw, PM.DESC_MAX, f"what happens in {what}", "What happens", notes, room=PR.ACTION_CHARS)
            said = d is None  # cut off with nothing whole left: said, and the box keeps its words
            d = PC.strip_times(d or "")
            d, m = camera_out(d)
            moved += [(x, "What happens") for x in m]
            d = _clean_or_none(d, what, PM.RICH_SENTENCES if rich else PM.DESC_SENTENCES, notes)
            d = _without_the_look(d, was["action"], looks, i, "what happens", notes) if d else d
            action = ""
            if d:
                PM._no_picture(d, what)
                action = _fit(d, PR.ACTION_CHARS, what, notes, "What happens") or ""
                said = said or not action
            if not action:
                if not said:
                    notes.append(f"Cut {i + 1}: the AI wrote nothing {'else ' if m else ''}for what happens, so What happens keeps its words.")
                action = was["action"]
            elif was["action"]:  # a beat of the present words that the new ones leave out is said, never refused (the trial: tea S01)
                lost = _lost_beats(was["action"], action + " " + " ".join(str(g.get("look") or "").split()))
                if lost:  # said plainly (the reviews of this unit: N2, page 5)
                    said_lost = " and ".join(f"\"{_q(s, 160)}\"" for s in lost[:2])
                    notes.append(f"Cut {i + 1}: the new words for what happens leave out {'this' if len(lost) == 1 else 'these'} from the present words: "
                                 + said_lost + (" " if re.search(r"[.!?]\"$", said_lost) else ". ") + "Put it back if it should still happen.")
                if len(action) * 3 < len(was["action"]) and len(was["action"]) >= 150:
                    notes.append(f"Cut {i + 1}: the new words for what happens are {len(action)} characters, under a third of the {len(was['action'])} the present "
                                 "words have: read what they leave out before you save.")
        raw = g.get("look") or ""
        lk = PC.strip_times(_cut_off(raw, LOOK_MAX, f"how {what} looks", "How it looks", notes) or "")
        lk, m = camera_out(lk)
        moved += [(x, "How it looks") for x in m]
        new = ""
        if lk:
            new = _clean_or_none(lk, f"how {what} looks", LOOK_SENTENCES, notes)
            new = _without_the_look(new, was["look"], looks, i, "how it looks", notes) if new else new
            if not new:
                notes.append(f"Cut {i + 1}: the AI's words for how it looks were only about the form, the sound or the film's look, so How it looks keeps its words.")
            else:
                if len(_sentences(lk)) > LOOK_SENTENCES and len(_sentences(new)) == LOOK_SENTENCES:
                    notes.append(f"Cut {i + 1}: the AI wrote more than {LOOK_SENTENCES} sentences for how it looks; the first three are kept.")
                PM._no_picture(new, f"how {what} looks")
                new = _fit(new, LOOK_MAX, f"how {what} looks", notes, "How it looks") or ""
        lk = new or was["look"]
        cam = was["camera"]
        if step == "direct":
            raw = " ".join(str(g.get("camera") or "").split())
            fit = _cut_off(raw, CAMERA_MAX, f"Camera in {what}", "Camera", notes, phrase=True)  # cut off at 200: its last whole phrase
            raw = "" if fit is None else (fit.rstrip(".") if fit != raw else raw)
            raw = re.sub(r"^the camera\s*:\s*", "", raw, flags=re.I)  # "The camera: push in" is said once
            bad = camera_fault(raw)
            if bad:  # the AI's camera is held to the rules its other words keep: not used, and said
                notes.append(f"Cut {i + 1}: the AI's camera would {bad} (\"{_q(raw)}\"); the app writes those itself, so Camera keeps its words.")
                raw = ""
            c0 = SC.strip_labels(raw)
            c = PC.strip_times(c0).rstrip(". ")
            if c and c0[:1].islower():  # strip_times starts a sentence with a capital; Camera's words are a phrase
                c = c[0].lower() + c[1:]
            said = camera_phrase(c) if re.match(r"^the camera\b", c, re.I) else None  # "The camera pushes in": Camera's own form
            c = said[0] if said else c
            if c:
                cam = _fit_phrase(c, CAMERA_MAX, what, notes)
        for where in ("What happens", "How it looks"):
            here = [x for x, w in moved if w == where]
            if here:
                cam = _with_moved(cam, here, i, where, notes)
        # "The view reveals the pavilion": a camera move with no name, kept where it is; a Camera that holds still is said
        shown = next((s for s in _sentences(action + " " + lk) if _VIEW_REVEALS.search(s) and s not in _sentences(was["action"] + " " + was["look"])), "")
        if shown and re.match(r"^(?:static|locked)", cam or "static", re.I):
            notes.append(f"Cut {i + 1}: the AI's words say \"{_q(shown)}\", which reads as a camera move while Camera says static. "
                         "Say the move in Camera, or say what is seen.")
        cuts.append({"action": action, "look": lk, "camera": cam})
    out = {"cuts": cuts}
    if base["opening"] and step == "style":
        o = _cut_off(ans.get("opening") or "", OPENS_MAX, "how the shot opens", "How the shot opens", notes)
        o = PC.strip_times(o or "").rstrip(".")
        PM._no_picture(o, "how the shot opens")
        out["opening"] = (_fit(o, OPENS_MAX, "how the shot opens", notes, "How the shot opens") if o else "") or base["opening"]
    sound_ai = False
    for k, f in (("sound", "overall_soundscape"), ("music", "non_diegetic_music")):
        if k == "music" and step != "style":  # Direct the shot leaves the music as it is
            out[k] = base["music"]
            continue
        box = k.title()
        v = _cut_off(ans.get(f) or "", FIELD_MAX if k == "sound" else PM.MUSIC_MAX, f"the {k}", box, notes, room=FIELD_MAX)
        if v is None:  # cut off with nothing whole left: said, and the box keeps the owner's words (not called the AI's)
            out[k] = base[k]
            continue
        if re.fullmatch(r"(?:n/?a|none)\.?", v or "", re.I):
            v = ""
        if v:
            v = PM._unspoken(v, f, notes)
            if "<d>" in v or PM._SHOT.search(v) or PM._ANY_STAMP.search(v):
                raise PM.Invalid(f"the AI wrote a cut, a time or a spoken line into the {k}")
            PM._no_picture(v, f"the {k}")
            # a time said in words ("a soft drop near 1.5 seconds"): the app sets the times, so the sentence is left out
            timed = [s for s in _sentences(v) if _TIME_SAID.search(s)]
            if timed:
                v = " ".join(s for s in _sentences(v) if s not in timed)
                notes.append(f"The AI's {k} said a time (\"{_q(timed[0])}\"); the app sets the times, so {'that sentence was' if len(timed) == 1 else 'those sentences were'} "
                             f"left out{'' if v else f' and {box} keeps its words'}.")
                if not v:
                    out[k] = base[k]
                    continue
            v = _fit(PC.strip_times(v), FIELD_MAX, f"the {k}", notes, box)
            if v is None:  # no whole sentence fits the box: it keeps the owner's words, which are not called the AI's (review, 2026-11-26)
                out[k] = base[k]
                continue
            sound_ai = sound_ai or k == "sound"
        elif k == "sound":
            v = base["sound"]
        out[k] = v
    # H3's own labels in the answer ("overall_soundscape: ...") are taken out by the one tidy and said, never refused: the
    # answer may have been paid for (Phase 2, step 1). The app writes the fields' names itself. Only the AI's own words are
    # read here: a cut kept as it was, or the shot's own Sound kept because the AI left it empty, are the owner's, for his
    # Tidy and his Save, and are never called the AI's (review, 2026-11-26).
    keep = [c["keep"] for c in base["cuts"]]
    f = {"music": out["music"] if step == "style" else "",
         "cuts": [{"action": "" if kept else c["action"], "look": c["look"] if c["look"] != was["look"] else ""} for kept, c, was in zip(keep, out["cuts"], base["cuts"])],
         **({"sound": out["sound"]} if sound_ai else {}), **({"opens": out["opening"]} if "opening" in out and out["opening"] != base["opening"] else {})}
    said = []
    if SC.tidy_writer(f, shot_id, said, "the AI's words"):
        if step == "style":
            out["music"] = f["music"]
        for c, kept, t, was in zip(out["cuts"], keep, f["cuts"], base["cuts"]):
            if not kept:
                c["action"] = t["action"]
            if c["look"] != was["look"]:
                c["look"] = t["look"]
        if "sound" in f:
            out["sound"] = f["sound"]
        if "opens" in f:
            out["opening"] = f["opens"]
        if step != "style" and f["music"]:  # Direct the shot leaves Music as it is: the music part went nowhere (review of 5a)
            said = [n.replace("; it is now in Music.", f", which was left out, since Direct the shot leaves Music as it is: '{f['music'][:160]}'") for n in said]
        elif not base["music"] and f["music"]:  # the music part had nowhere to go: this shot has no music
            said = [n.replace("; it is now in Music.", ", which was left out: this shot has no music.") for n in said]
    notes.extend(said)
    if not base["music"] and out["music"]:  # no music asked for: none is added
        out["music"] = ""
    return out


def _with_words(q, shot_id, base, words):
    """The shot (a copy) with the new words in its fields, as Save the shot would keep them."""
    sh = q["shots"][shot_id]
    # a cut imported from the old app has a framing and no size ("MS · low"): its size is read from the framing as the
    # compiler and the page read it (lint.size_of; the page's sizeOf falls back to MS), so Director's check reads the new
    # words of every imported film (the local trial of step 5: it was lost on all eight ep01 presses)
    size = lambda c: str(c.get("size") or "").upper() if str(c.get("size") or "").upper() in PR.SHOT_SIZES else (LN.size_of(c) or "MS")
    cuts = [dict(c, size=size(c), action=w["action"], look=w["look"], camera=w["camera"]) for c, w in zip(sh.get("cuts") or [], words["cuts"])]
    r = copy.deepcopy(q)
    PR.edit_shot(r, shot_id, dict({"cuts": cuts, "sound": words["sound"], "music": words["music"]}, **({"opens": words["opening"]} if "opening" in words else {})))
    return r


def _check(q, shot_id, lib):
    """Director's check (craft.review) on the prompt these fields build: advice, never a refusal. [] when it cannot be built."""
    try:
        style = _film_style(lib, PM.film_look(q, lib, shot_id))
        photo = CR.photographic(style) if style else not CR.drawn_text((q.get("text") or {}).get("style"))
        return PM.check_craft(q, "clip", shot_id, PM.built_text(q, shot_id), photo)
    except (ValueError, KeyError, TypeError):
        return []


def refine(chat, p, shot_id, lib, want="", fields=None, step="style", handbook=None, skill="", rich=False):
    """One press of Direct the words. `step`: "style" (Refine in the film's look) or "direct" (Direct the shot).
    `fields`: the dialog's unsaved fields, read first on a copy. `handbook`: the Promptor's copy, for the style pass when
    its tick is on. `skill` (a cloud model, Direct only): the director skill; the shot digest D2 is added to it here
    (craft.direct_skill), so it never reaches the style pass. `rich`: a cloud model, which may write a little more.
    -> {words: {opening?, cuts: [{action, look, camera}], sound, music}, before (the same shape), kept: [cut numbers
    whose description is kept word for word], warnings, step, check (Director's check on the new words), check_before,
    style, look}. `look` is the film's look the words were written for (prompter.film_look), `style` its name. Nothing is
    saved and nothing is queued."""
    if step not in STEPS:
        raise ValueError("choose Refine in the film's look, or Direct the shot")
    if shot_id not in p["shots"]:
        raise KeyError(shot_id)
    q = _apply_fields(p, shot_id, fields)
    base = present(q, shot_id)
    if all(c["keep"] for c in base["cuts"]) and (step == "direct" or (not base["opening"] and not base["sound"])):
        raise ValueError("there are no words in this shot to direct yet: write what happens first" if step == "direct"
                         else "there are no words in this shot to refine yet: write what happens first")
    look = PM.film_look(q, lib, shot_id)
    full = CR.direct_skill(skill) if step == "direct" else ""
    system, user, schema = request(q, shot_id, base, want, (lib.get("shared") or {}).get("guidance", ""), step=step, handbook=handbook, lib=lib, look=look, local=not full)
    notes = []
    style = _film_style(lib, look)
    looks = [look.get("words") or (q.get("text") or {}).get("style") or ""] + ([STY.film_look(style), style.get("style_addon", "")] if style else [])
    words = answer(q, shot_id, base, chat((full, system) if full else system, user, schema), notes, step=step, rich=rich, looks=looks)
    # the AI's sound and music are read too (the local trial of step 5: "No other noises intrude ..." reached the dialog unsaid)
    own = [words["sound"] if words["sound"] != base["sound"] else "", words["music"] if step == "style" and words["music"] != base["music"] else ""]
    # each word is said with the box it is in (page review of the trial's fixes, 7)
    boxes = ([(f"what happens in cut {i + 1}", c["action"]) for i, c in enumerate(words["cuts"])] + [(f"how cut {i + 1} looks", c["look"]) for i, c in enumerate(words["cuts"])]
             + [("How the shot opens", words.get("opening") or ""), ("Sound", own[0]), ("Music", own[1])])
    found = [(m.group(0).lower(), where) for where, t in boxes for m in CP.BAN.finditer(t)]
    hit = sorted({w for w, _ in found})
    if hit:
        places = "; ".join(f"{w} in {', '.join(dict.fromkeys(where for x, where in found if x == w))}" for w in hit)
        notes.append(f"The new words say what should be absent ({', '.join(hit)}): {places}. The engine has no way to avoid a thing: say what is there in its place.")
    try:
        after = _check(_with_words(q, shot_id, base, words), shot_id, lib)
    except ValueError as e:  # the new words cannot be saved as they are (Save the shot will say why): no check
        after = []
        notes.append(f"Director's check could not read the new words: {e.args[0] if e.args else e}")
    return {"connections": VR.connections(q).get(shot_id, []), "words": words, "before": {"opening": base["opening"], "cuts": [{k: c[k] for k in ("action", "look", "camera")} for c in base["cuts"]],
                                       "sound": base["sound"], "music": base["music"]},
            "kept": [i + 1 for i, c in enumerate(base["cuts"]) if c["keep"]], "warnings": notes, "step": step,
            "check": after, "check_before": _check(q, shot_id, lib), "style": look["name"], "look": look}
