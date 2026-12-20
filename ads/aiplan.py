"""Plan the film with the AI chosen in Settings.

One request: the script goes in with the director skill; a JSON plan comes back (the look, the places, the people and
things with their descriptions, composed pictures such as "Kesari traversing the forest", the scenes and their shots).
to_plan() turns the answer into the same plan the rule planner gives (story.propose), held to the same limits, so
the page shows it the same way and story.apply_plan saves it the same way. Nothing here saves or queues: propose()
asks and returns; only Use this plan writes.

The AI plans; the app keeps the rules. Cut counts, shot lengths, the half-second grid, time to hear the words, the
sizes it may use and every id are set here, and each thing the app had to correct is said in the plan's notes.

A plan is paid for, so its answer is kept (the last part of this file): plan_and_hold() writes the AI's answer into
the project's folder (ai_plan_held.json, beside project.json) the moment it arrives, before anything else is done
with it. It is there after a reload, a Cancel or a restart, until Use this plan (apply_held) or Throw it away (drop).
Neither deletes it: the file is moved into the project's ai_plans folder. No key is ever in it.
"""
import contextlib
import datetime as _dt
import hashlib
import json
import os
import re
import threading
import time
import uuid

from . import compile as CP
from . import craft as CR
from . import film_direction as FD
from . import lint as LN
from . import project as PR
from . import recipes as RC
from . import shotcheck as SC
from . import sizes as SZ
from . import story as ST

SIZES = tuple(CR.LENS)
SKILL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "director_skill")
SKILL_PAGES = ("SKILL.md", "references/camera.md", "references/lighting.md", "references/sound.md", "references/h3-structure.md", "references/styles.md", "references/examples.md")
# Room for a film's plan AND the model's thinking about it, which counts towards the same limit. The first real plan
# (2026-11-15, Claude Sonnet 5.5) was cut off at 32,000. A limit is a ceiling, not a cost: only what is written is paid for.
# The model's own limit is used when it is lower.
PLAN_TOKENS = 100000
_skill = {}


def skill_text(folder=None, pages=SKILL_PAGES):
    """the filmmaker's director skill as one text, for a cloud model to read whole. "" when the pack does not carry it."""
    folder = folder or SKILL_DIR
    key = (folder, pages)
    if key not in _skill:
        parts = []
        for rel in pages:
            try:
                with open(os.path.join(folder, *rel.split("/")), encoding="utf-8") as f:
                    t = f.read()
            except OSError:
                continue
            t = re.sub(r"\A---\n.*?\n---\n", "", t, flags=re.S).strip()  # the skill's front matter is for the tool that loads it
            if t:
                parts.append(f"===== {rel} =====\n{t}")
        _skill[key] = ("THE DIRECTOR'S SKILL (the house way of directing a MiniMax H3 picture or clip; follow it):\n\n" + "\n\n".join(parts)) if parts else ""
    return _skill[key]


def _obj(props):
    return {"type": "object", "properties": props, "required": list(props)}


_S, _L = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
_N = {"type": "number"}
SCHEMA = _obj({
    "title": _S, "look": _S,
    "lights": {"type": "array", "items": _obj({"light": _S, "words": _S})},
    "places": {"type": "array", "items": _obj({"name": _S, "measure_what": _S, "measure_cm": _N, "what": _S, "view": _S, "near": _S, "middle": _S, "far": _S,
                                               "lights": {"type": "array", "items": _obj({"light": _S, "here": _S})}, "chosen": _L})},
    "people": {"type": "array", "items": _obj({"name": _S, "sheet": _S, "size_cm": _N, "body": _S, "face": _S, "hair": _S, "wears": _L, "mark": _S, "short": _S, "chosen": _L, "voice": _S})},
    "things": {"type": "array", "items": _obj({"name": _S, "size_cm": _N, "form": _S, "made_of": _S, "colour": _S, "details": _S, "chosen": _L})},
    "pictures": {"type": "array", "items": _obj({"label": _S, "place": _S, "light": _S, "size": {"type": "string", "enum": list(SIZES)}, "angle": _S, "camera": _S,
                                                 "people": {"type": "array", "items": _obj({"name": _S, "where": _S, "facing": _S, "pose": _S})},
                                                 "things": {"type": "array", "items": _obj({"name": _S, "where": _S})}, "light_here": _S})},
    "scenes": {"type": "array", "items": _obj({"title": _S, "place": _S, "light": _S, "intent": _S, "turn": _S, "shots": {"type": "array", "items": _obj({
        "title": _S, "people": _L, "things": _L, "first_frame": _L, "opens": _S, "picture": _S,
        "things_state": {"type": "array", "items": _obj({"name": _S, "state": _S, "ends": {"type": "boolean"}})},
        "sides": {"type": "array", "items": _obj({"name": _S, "side": {"type": "string", "enum": ["left", "right"]}})},
        "looks": {"type": "array", "items": _obj({"name": _S, "at": _S})}, "crosses_line": {"type": "boolean"},
        "facing": {"type": "array", "items": _obj({"name": _S, "facing": _S, "view": _S})},
        "paths": {"type": "array", "items": _obj({"name": _S, "path": _S})},
        "direction": _obj({"landmark": _S, "exit": _S, "check": _S,
                           "transition": {"type": "string", "enum": list(FD.TRANSITIONS)}}),
        "cuts": {"type": "array", "items": _obj({"seconds": _N, "size": {"type": "string", "enum": list(SIZES)},
            "angle": _S, "camera": _S, "subject": _S, "action": _S,
            "moments": {"type": "array", "items": _obj({"at": _N, "action": _S})}})},
        "speaker": _S, "lines": _L, "delivery": _S, "narration": _L, "sound": _S, "music": _S, "purpose": _S})}})},
})
SCHEMA["x_in_words"] = True  # providers.IN_WORDS: too large for Claude to enforce as an output format (refused 2026-11-19); asked for in words, read by to_plan

# The four worked examples the planner is shown: invented, from no film. Each is one JSON object of the answer's own
# shape (a test reads them back through to_plan), and each keeps the brief's own rules (lint.words_notes finds nothing).
EXAMPLE_PERSON = r'''{"name": "Ilse", "sheet": "One woman, full body, standing, arms a little away from the body, facing the viewer", "size_cm": 164,
 "body": "A woman of about sixty, tall and lean, with long arms and big rope-scarred hands. Her skin is pale and weathered red across the cheeks and the backs of the hands.",
 "face": "A long narrow face with a strong jaw. Pale grey eyes under straight fair brows, a thin bent nose, a wide thin-lipped mouth, and small flat ears.",
 "hair": "Short straw-white hair, cut straight at the neck and pushed back under her cap.",
 "wears": ["a navy blue knitted wool cap, close-fitting, with the edge turned up once above the brows", "a long yellow oilskin coat, stiff and shiny, buttoned to the throat with four black horn toggles", "a thick cream wool jumper whose rolled collar shows above the coat", "dark brown corduroy trousers, worn smooth at the knees, tucked into the boots", "black rubber sea boots to the knee, scuffed grey at the toes; bare hands with a plain steel ring on the left"],
 "mark": "A small blue anchor tattooed on the back of the left hand.",
 "short": "A tall, lean white-haired woman of sixty with a weathered red face, in a yellow oilskin coat and a navy wool cap.",
 "chosen": ["age about sixty", "yellow oilskin coat with horn toggles", "steel ring on the left hand", "anchor tattoo on the left hand"], "voice": "A woman in her sixties, low and dry, unhurried, a little hoarse."}'''
EXAMPLE_PLACE = r'''{"name": "Stone Quay", "measure_what": "the stone steps down to the boats", "measure_cm": 150,
 "what": "A short harbour quay of grey granite blocks, with stone steps down to the boats and a small stone hut.",
 "view": "Wide view from the end of the quay at standing height, the whole quay in frame",
 "near": "Rough grey granite blocks, dark in the joints and patched with yellow lichen. On the left two black iron mooring bollards stand in a row; on the right lies a coil of thick brown hemp rope.",
 "middle": "Halfway along, on the right, worn granite steps go down to green harbour water beside a knee-high iron rail. On the left stands a small hut of whitewashed stone with a grey slate roof and one red wooden door; a stack of waist-high wooden fish crates leans against its wall.",
 "far": "Beyond the end of the quay lies a grey-green harbour with three small wooden boats at anchor, then a low headland of dark rock and a wide pale sky.",
 "lights": [{"light": "morning", "here": "Sunlight comes from the right over the hut's roof and lies across the granite and the bollards; the steps and the foot of the hut's wall are in cool shade."},
            {"light": "dusk", "here": "Low orange light comes from the far end of the harbour, behind the boats, and warms the hut's door and the crates; the steps and the near granite are in deep violet shade."}],
 "chosen": ["seen from the end of the quay", "bollards on the left, rope on the right", "red door on the hut"]}'''
EXAMPLE_THING = r'''{"name": "tin lantern", "size_cm": 30,
 "form": "One square hand lantern with four glass sides in a tin frame, a cone-shaped top and a wire carrying ring, standing upright.",
 "made_of": "Thin pressed tinplate soldered at the corners, four clear glass panes, and a ring of bent steel wire.",
 "colour": "Dull silver tin, darkened to grey at the corners, with a faint rust-brown bloom along the base.",
 "details": "A ring of small punched holes runs round the top; one pane has a thin crack across a corner; the wire ring is bent a little to one side.",
 "chosen": ["ring of punched holes", "one cracked pane"]}'''
EXAMPLE_PICTURE = r'''{"label": "on the quay", "place": "Stone Quay", "light": "morning", "size": "MWS", "angle": "eye level", "camera": "at the end of the quay, looking along it to the hut and the steps",
 "people": [{"name": "Ilse", "where": "at the right of centre, in the middle distance, beside the top of the stone steps", "facing": "turned three-quarters to the left", "pose": "She stands with a coil of rope over her left shoulder, her right hand raised to shade her eyes, looking out over the harbour."}],
 "things": [{"name": "tin lantern", "where": "on the granite at her feet, to her left, standing upright, unlit"}],
 "light_here": "Sunlight from the right falls on her right shoulder and cheek and on the lantern's top; her left side is in soft shade."}'''
EXAMPLES = ("\n\nEXAMPLES (invented, from no film: copy the FORM, never the content).\nA person:\n" + EXAMPLE_PERSON + "\nA place:\n" + EXAMPLE_PLACE
            + "\nA thing:\n" + EXAMPLE_THING + "\nA composed picture:\n" + EXAMPLE_PICTURE)

RULES = f"""YOUR JOB: plan a short film from the script below, as its director. Answer with one JSON object.

THE FILM IS MADE LIKE THIS, so plan for it:
- Every place, person and thing gets ONE reference picture in a Library, made by a picture engine from the words you write. Every shot's
  first frame is then made from those pictures, and the clip is generated from that frame. What you describe once is what
  stays the same in every shot.
- A SHOT is one generated clip. It holds 1 to {ST.MAX_CUTS} cuts and lasts at most {int(ST.MAX_SHOT_S)} seconds in all. A cut is one camera set-up.
- One action, or one spoken line, per cut. One speaker per shot. Speech is timed at {ST.WORDS_PER_S} words a second: give a shot time to hear its words.
- The video engine fills the whole length it is given: a shot longer than its action comes out in slow motion. Length each shot to its
  action at natural, real-time speed: about 2 to 3 seconds per beat (a look or a smile about 2, a climb or a knot tied about 3), and a
  line's speaking time plus a breath. Write each movement at its real speed; say "slowly" (or gently, drifting) only when slowness is the point.
- A new scene starts when the place or the light changes.

HOW TO WRITE FOR THE PICTURE ENGINE. What you write for a place, a person or a thing is put into a picture prompt word for word,
and each text is read WITHOUT the others. So:
- Write what a painter would need: concrete nouns, exact colours, materials, shapes, and what is where. Every garment, ornament
  and object has a colour and a material.
- The engine draws every thing it reads. It cannot leave something out because it is told to. Say what IS there in its place:
  "his head is bare", "her hands are empty", "an open hillside under a wide sky".
- Each text stands alone: it never points at another entry ("the same chamber", "as before") and never compares ("paler than the others").
- Leave out the story (who gives what to whom, what happens next), feelings and character ("protective", "a calm presence": those
  belong in a cut's action or in delivery), similes, sizes in centimetres (they go in size_cm and measure_cm; in words, say a height against a person: knee-high, waist-high), and
  anything temporary (mud, a candle that is lit). The description of a person names no other person. The description of a thing
  names no person at all.
- The script may carry its own notes on a character or a place. They are facts to use, not the description: keep every fact that
  can be seen, drop its moods and its production notes, and turn each "no ..." into what is there.
- Where the script is silent, CHOOSE: one concrete value for every part asked for below, fitting the script, the period and, for a
  sacred or traditional figure, the way that figure is known. List each thing you chose in that item's "chosen" (short phrases:
  "dhoti to the shins", "shelf on the right at knee height"), so the director sees your choices before any picture is made.
- Fill every field. The lengths given are what a good picture needs; shorter gives a vaguer picture.

WHAT TO WRITE.
- look: ONE sentence that is added to EVERY picture, including one character alone on a plain grey background and one object
  alone. So it says only how the film is MADE: the medium (for example stylised 3D animation, or hand-painted 2D), the shape
  language, and how surfaces and edges are rendered. The time of day, light, glow, shadow, palette, lens, frame shape, people
  and places are written in lights and in places, never here.
- lights: one entry for each light the film is seen in. light (one word: dawn, morning, day, dusk, night, storm ...); words (one
  or two sentences: the light of that time WHEREVER the film goes: its source, its direction, its quality and colour, and the
  colour it gives to shadows and to bright accents). It must be true in every place that has this light, so it speaks of the
  sky and the air only; what it falls on in one place is written in that place.
- places: each place ONCE. name (short); measure_what and measure_cm (ONE thing in the place that people stand on or beside, and
  how wide it really is in centimetres: "each stepping stone", 60; "the doorway", 90); then:
  what (12 to 20 words: what the place is and what it is made of. No camera: this sentence also goes into close shots);
  view (one line: how its reference picture shows it and from where: "Wide view from the gate at standing height, the whole yard in frame");
  near (25 to 40 words: the ground in front as that view sees it: its material and colour, and one or two things on it, each said
  to be on the left or the right);
  middle (30 to 50 words: the fixed things people use in the shots, such as a shelf, a ledge, a step, a path: each with where it
  is, how high against a person (knee-high, waist-high), its material and colour; and the walls or edges and what is overhead);
  far (20 to 35 words: the opening, the horizon, the sky's shape, what is furthest);
  lights (one entry for each light this place is seen in: light, one of your lights; here, 20 to 35 words: where that light comes
  from IN THIS PLACE, what it falls on and what stays in shadow);
  chosen. what, near, middle and far hold no hour, no light and no named character: they are true at any hour. Whatever is part
  of the scenery in every shot (a swarm of fireflies high in the trees, a crowd far off) goes in middle or far. Every surface a
  character sits, stands or leans on in your shots must be there with its position, because every frame is cut from this picture.
- people: ONLY single characters whose face and costume must look the same in every shot. A swarm, a crowd, a flock or a herd
  is NOT a character: put it in a place or in a cut's action. For each: name as the script has it;
  sheet (one line: what the reference picture shows and from where, chosen for how the character is seen in the film. An adult or
  a child who walks: "One woman, full body, standing, arms a little away from the body, facing the viewer". An animal or
  creature: say what it is, "One firefly, its whole body filling the frame, wings half open, seen from the side and a little
  above". A newborn, or anyone always carried: "One newborn, whole body, lying in its wrap, turned toward the viewer, seen level
  from the side");
  size_cm (a number: real standing height, or for an animal its body length, or for a newborn its length head to foot. Every
  reference picture fills its frame, so this is the only way the film knows a firefly from a horse: a six-year-old 115, a woman
  160, a man 172, a newborn 50, a firefly 1.5);
  body (25 to 40 words: what they are and their age; height and build; skin or fur: its colour, and where it changes);
  face (25 to 40 words: the shape of the face; eyes and brow; nose or muzzle; mouth; ears);
  hair (10 to 20 words: hair or head fur: colour, length, how it is worn);
  wears (a list, top to bottom, one entry for each garment and each ornament, 8 to 20 words each: what it is, its colour, its
  cloth or metal, how it is worn, its border or mark; then one entry for the hands and feet: "bare feet, broad and brown, with pale hard soles", "flat brown leather sandals, worn thin at the heel");
  mark (8 to 15 words: the one lasting detail they are known by; and a tail, wings or other feature if they have one);
  short (15 to 25 words: what they are known by from across a room: colouring, hair, the main garment with its colour. Used when
  they share a picture with others);
  chosen; voice (one sentence: age, pitch, pace, grain) for anyone who speaks, else "".
  Describe the WHOLE character, also what a wrap or a held pose would hide, even one the film shows only in part.
- things: only objects the story turns on and that are seen in more than one shot. Name a thing by what it is ("folded cloth
  pad"), never by its owner or its use. Something a person wears in their reference picture is part of that person; it is a
  thing only if it leaves them, and then both texts use the same colour and cloth words. For each: name;
  size_cm (a number: its longest side in centimetres, as it really is: a paper lantern 20, a sword 90);
  form (15 to 25 words: its overall shape and proportions, lying or standing as it is when set down);
  made_of (10 to 20 words: the material and how thick or thin it is);
  colour (8 to 15 words: its colours and finish);
  details (10 to 25 words: its parts, how they join, its markings);
  chosen. The object is alone and at rest.
- pictures: composed reference pictures of people in a place, made once and used by TWO OR MORE shots that open on the same people
  in the same place and pose. A frame only one shot opens on is that shot's own still: leave it out. Leave the list empty when no
  two shots share an opening. For each: label (two to four words, such as "at the cave mouth");
  place and light (one of your places in one of its lights); size (one of the cut sizes; a wide one, EWS, WS or MWS, is best: a closer
  frame is made as a shot's own first frame); angle (eye level, low angle, high angle ...; for a sacred or revered figure, eye level); camera (one phrase: where the camera stands and what it looks toward:
  "inside the cave, looking out through its mouth to the hills");
  people (EVERYONE who is seen in it, the main person first; for each: name, exactly as in your people; where: a phrase starting
  with at, on, in, by or beside: "at the left of the frame, in the middle distance, beside the well's stone rim". For someone next to a raised thing (a wall, a parapet, a step, a bed), say whether they are in front of it, behind it or on
  top of it, what they touch (knees on the roof floor, back against the wall), and where their head is against another person's:
  "kneeling on the roof floor in front of the parapet, his head level with Meera's shoulder". Call everyone by name in each
  sentence, never "his" or "her" for someone named later.
  facing: one of
  "facing the camera", "turned three-quarters to the left", "turned three-quarters to the right", "in profile, facing left",
  "in profile, facing right", "back to the camera"; pose: one sentence on body, hands and gaze, as a held pose, starting with
  She, He, It or They);
  things (the things seen in it, so the SAME lantern or sword is in the picture and not a new one: name, exactly as in your
  things; where: in whose hand or on what, and the state it is in at that moment, such as "unlit". A word such as dark or black
  recolours the thing itself: say "unlit", not "dark");
  light_here (one sentence: where the light falls in THIS frame: from which side, on whom).
  A picture can hold the place and three more pictures in all, people and things together. Whoever your words name must be in
  people or things; someone who is not listed must not be named. When one person holds another (a mother with a newborn), list both.
- scenes, in film order: title, place and light (one of your places in one of its lights); intent (one sentence: what the scene
  is for, what the audience should feel or learn by its end); turn (a few words: the beat where the scene changes, or "" when it
  holds one note); shots. The intent and the turn are for the director: they are never put into a prompt.
- shots: title (a few words); people and things (names from your lists that are SEEN in this shot); first_frame (the names,
  from those, that are in view the moment the shot starts: someone who walks or reaches in later is left out); opens (one sentence
  in the present tense: what is seen at the very first moment, BEFORE the first cut's action happens: who is where, and in what
  pose. The first frame is a picture of this, and the clip then moves on from it: for "Mili sits down on the step", opens is
  "Mili stands in front of the step, on the left, one hand on the rail". "" when the first cut's action is a pose that does not
  change); picture (the label of a composed
  picture this shot opens on, only when another shot opens on it too, else ""); things_state (for each thing whose state at
  the start of this shot differs from its Library picture (torn, mended, lit, wet): name, and state, one phrase on what the
  changed surface looks like: its shape, size, colour and edges, such as "its left wing torn by a ragged rip about a hand long,
  the torn edges pale pink and frayed", and ends false; [] when every thing is as its picture shows it. A state holds in the later shots of the
  scene until a shot gives a new one: say it once, in the shot where it starts. When a thing is back to how its picture shows it, give it in
  that shot with state "" and ends true. A close cut on a detail that is small
  in the first frame (a tear, a knot, a hand on a latch) is its own shot, so its first frame shows it);
  sides (for each person in view as the shot starts who is not in the middle: name, and side, left or right of the frame. Keep each
  person on the same side through a scene: the camera stays on one side of the line between them); looks (for each person in view whose
  gaze matters: name, and at: "toward" and a person's name, "frame left", "frame right", or "down at" and a thing); crosses_line (true
  only for a shot whose camera crosses that line on purpose, else false); facing (for each person in view: name; facing, one of
  "frame left", "frame right", "toward the camera", "away from the camera", or several joined by "then" when they turn, such as
  "away from the camera then frame left"; and view, how the camera sees them: "front", "three-quarter", "side", "back" or
  "three-quarter back", joined by "then" the same way. Say it from the place's picture: someone who climbs stairs that run
  down toward the camera climbs away from it, back to the camera. [] when nobody's facing matters); paths (for each person or
  thing that moves: name, and path, a few words on the way it goes relative to the frame and the camera, such as "climbs the
  steps away from the camera, then turns to frame left"; [] when nothing moves); cuts; speaker and lines (what is said aloud in this shot, word for word from the script;
  "" and [] when nobody speaks); delivery (how it is said, a few words, or ""); narration (lines a narrator says over the picture);
  sound (the place's own sound: two or three sources, near and far, as one sentence); music (the score in one sentence: its
  instrument, tempo and level, how loud it sits under the scene; "" for none); purpose (one sentence: why this shot is in the
  film: whether it changes the feeling, moves the action or raises the pressure. It is for the director and is never put into a
  prompt, so no cut repeats it).
- cuts: seconds (2 to 8, in halves); size (one of {", ".join(SIZES)}); angle (eye level, low angle, high angle, over the shoulder ...; for a sacred or revered figure, eye level, with the frame level);
  camera (ONE move, sealed: its name, direction, how far and how fast, such as "push in, ending on a medium close-up", or
  "static"); subject (the one person the cut is about, or ""); action (one sentence in the present tense: who does what).
  THE FIRST CUT of every shot is what the first frame is made from: its action must say WHERE each person is in the frame
  (left, right, foreground, middle distance, on the doorstep ...) as well as what they do. For someone next to a raised thing (a wall, a parapet, a step, a bed), say whether they are in front of it, behind it or on
  top of it, what they touch (knees on the roof floor, back against the wall), and where their head is against another person's:
  "kneeling on the roof floor in front of the parapet, his head level with Meera's shoulder". Call everyone by name in each
  sentence, never "his" or "her" for someone named later. Call each person
  and thing by the exact name in your lists, every time.
THE TINIEST DETAIL (what the first finished film taught): the engine guesses whatever the words leave out, so each shot's words say,
  plainly: each person's place in the place and the frame, and their pose; where a rope, a line, a railing or a table lines up with
  someone, which is nearer the camera ("behind the washing line: the rope passes in front of her, between her and the camera"); for
  someone holding two things, which hand holds which ("the glue pot in his right hand and the spool in his left"); each thing's
  look when it is first named, not its name alone; each movement's direction relative to the camera, and in the place's words the
  direction of any part someone moves through, seen from the place picture's camera ("its steps run down toward the camera, the top
  step at the far end of the opening"). A cut is one continuous shot: a change of framing is a new cut. Where someone is at the end
  of a shot is where they are at the start of the next, unless the action moves them. Fine hand work (tying a knot, pasting a strip)
  gets a close shot of its own, never a wide one where the figures are small. A shot's words never name another shot: say what is
  seen instead.

DIRECTING: choose each size and move for what the audience should feel or learn, never for show. Establish the place before
the action. Vary the size from cut to cut. Hold the screen direction. Give the film one held, still moment. Keep to the script:
add no event, no person and no line that is not in it; you may choose what the camera sees and how, and you must choose what the
script leaves unsaid about how a person, place or thing looks.
RESPECT: gods, sages and sacred figures are shown with dignity, with their known iconography: a calm bearing, a level camera,
the face lit and readable, modest dress. A sacred child is shown whole, as a child, with a calm face.""" + EXAMPLES


def card_tokens(text):
    """A guess at the answer's length for the cost card: the plan, the descriptions and the thinking before them.
    A ceiling for the card, never a charge: only what is written is paid for."""
    return min(PLAN_TOKENS, 15000 + 20 * len(str(text or "").split()))


def request(p, text, skill=None):
    """-> (system, user, schema). `system` is (the skill, the rules): the skill is the long unchanging part, and it ends
    in the plan digest D1 (craft.plan_skill, step 7a), so the digest is cached with it and counted on the Plan card."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("there is nothing to plan yet: paste a script first")
    skill = CR.plan_skill(skill_text() if skill is None else skill)
    lib = p["library"]
    have = [f"- {it['name']} ({it['kind']}{', ' + str(it.get('light')).lower() if it['kind'] == 'place' and it.get('light') else ''})"
            + (f": {PR.full_text(p, it)}" if PR.full_text(p, it) else "") for it in lib.values() if it["kind"] != "voice" and not it.get("base")]
    look = " ".join(str((p.get("text") or {}).get("style") or "").split())
    medium = " ".join(str((p.get("settings") or {}).get("style_medium") or "").split()) if (p.get("settings") or {}).get("style") else ""
    user = "\n\n".join(x for x in [
        f"THE FRAME: {p.get('aspect') or '9:16'}, {p.get('fps') or 24} frames a second.",
        f"THE FILM'S LOOK IS ALREADY SET (repeat it as look, word for word): {look}" if look else "",
        f"THE FILM'S STYLE (chosen in Story; the look, the places and the lights you write are in this medium): {medium}" if medium else "",
        ("ALREADY IN THE LIBRARY (use these names for the same place, person or thing; for one that has a description give its name, and for a place its lights, and leave its other fields empty):\n" + "\n".join(have)) if have else "",
        _said_why(p),
        FD.plan_brief(text),
        "THE SCRIPT:\n" + text, FD.closing_brief(text), "Now answer with the JSON plan."] if x)
    return ((skill, RULES) if skill else RULES), user, SCHEMA


def _said_why(p):
    """What the owner has said each scene and shot of the film as it is now is for (plan section 25, step 7b), for the plan
    to keep where the script still has that scene or shot. "" when nothing is said. Never put into a prompt."""
    one = lambda s: " ".join(str(s or "").split())
    rows = []
    for sc in p.get("scenes") or []:
        parts = [f"{k} {one(sc.get(f))}" for k, f in (("what it is for:", "intent"), ("the turn:", "turn"), ("its colour:", "colour_note")) if one(sc.get(f))]
        if parts:
            rows.append(f"- Scene {sc['id']}{', ' + one(sc.get('title')) if one(sc.get('title')) else ''}, " + "; ".join(parts))
        for sid in [s for s in sc.get("shots") or [] if s in (p.get("shots") or {})]:
            sh = p["shots"][sid]
            if one(sh.get("purpose")):
                rows.append(f"- {sid}: {one(sh.get('purpose'))} (the shot: {one(sh.get('title') or sh.get('action'))[:80]})")
    if not rows:
        return ""
    return ("WHAT THE DIRECTOR HAS SAID EACH SCENE AND SHOT IS FOR (the film as it is now; keep to it where the script still has that "
            "scene or shot, in intent, turn and purpose; it is never put into a prompt):\n" + "\n".join(rows))


def _words(s, limit=None, cut=None):
    """The words on one line, held to `limit` characters by whole sentences. With `cut` (a list), what did not fit is
    appended to it, so the caller can say what was left out: a plan is paid for, and nothing of it is dropped unsaid."""
    s = " ".join(str(s or "").split())
    if limit and len(s) > limit:  # whole sentences that fit; a cut-off sentence reads as a mistake
        kept = ""
        for part in re.split(r"(?<=[.!?])\s+", s):
            if len(kept) + len(part) + 1 > limit:
                break
            kept = (kept + " " + part).strip()
        kept = kept or s[:limit].rsplit(" ", 1)[0]
        if cut is not None:
            cut.append(s[len(kept):].strip())
        s = kept
    return s


def _measure(given):
    """{"measure_what", "measure_cm"} from the plan's place, or {} when it gave no usable measure."""
    what = _words(given.get("measure_what"), 80).rstrip(".")
    try:
        cm = SZ.parse(given.get("measure_cm")) if given.get("measure_cm") not in (None, "", 0) else None
    except ValueError:
        cm = None
    return {"measure_what": what, "measure_cm": cm} if what and cm else {}


def _size(given, name, notes):
    """{"size_cm": n} from the plan's number, or {} with a note when it gave none or one that cannot be a size."""
    try:
        cm = SZ.parse(given.get("size_cm")) if given.get("size_cm") not in (None, "", 0) else None
    except ValueError:
        cm = None
    if cm is None:
        notes.append(f"The plan gives no size for {name}: the Studio guesses it from the description until you set it (Library, Sizes)")
        return {}
    return {"size_cm": cm}


def _label_key(label):
    return "_".join("".join(c for c in w if c.isalnum()).upper() for w in str(label).split() if any(c.isalnum() for c in w))[:32]


# ---------------------------------------------------------------- the answer's fields, put together as the words a picture is made from
# The planner writes a description in parts, so none is forgotten; the Library keeps one text, in a fixed order, so the
# owner edits one box. The parts are not kept apart: once the text is edited they would disagree with it.
PERSON_PARTS = (("body", "body"), ("face", "face"), ("hair", "hair"), ("wears", "clothing"), ("mark", "mark"), ("short", "one-line description"))
PLACE_PARTS = (("what", "sentence on what it is"), ("view", "camera line"), ("near", "foreground"), ("middle", "middle ground"), ("far", "far ground"))
THING_PARTS = (("form", "shape"), ("made_of", "material"), ("colour", "colour"), ("details", "details"))
CHOSEN_MAX, CHOSEN_CHARS = 8, 160


def _sent(s, lead=""):
    """One part as a sentence of its own: "Foreground: A floor of swept earth." """
    s = _words(s).rstrip(".;, ")
    return (lead + s[0].upper() + s[1:] + ".") if s else ""


def _new_shape(given, parts):
    return any(k in given for k, _ in parts)


def _missing(given, parts):
    """The parts of a description the plan left empty, by the names the notes use."""
    return [word for k, word in parts if not ([x for x in (given.get(k) or []) if _words(x)] if isinstance(given.get(k), list) else _words(given.get(k)))]


def _wears(given):
    return [_words(x).rstrip(".;, ") for x in (given.get("wears") if isinstance(given.get("wears"), list) else [given.get("wears")]) if _words(x)]


def _person_words(given):
    """-> (FULL, SHORT) from the plan's parts, in the order a figure is read: body, face, hair, what they wear, the mark."""
    wears = _wears(given)
    full = " ".join(x for x in [_sent(given.get("body")), _sent(given.get("face")), _sent(given.get("hair")), ("Wears " + "; ".join(wears) + ".") if wears else "", _sent(given.get("mark"))] if x)
    return full, _words(given.get("short"), 300)


def _place_words(given):
    """A place's layout, true at any hour. Its first sentence says what the place is and nothing else: that sentence also
    goes into close stills (compile.still_plan), so the camera line (`view`) is kept apart, on the item."""
    return " ".join(x for x in [_sent(given.get("what")), _sent(given.get("near"), "Foreground: "), _sent(given.get("middle"), "Middle: "), _sent(given.get("far"), "Far: ")] if x)


def _thing_words(given):
    return " ".join(x for x in [_sent(given.get("form")), _sent(given.get("made_of")), _sent(given.get("colour")), _sent(given.get("details"))] if x)


def _chosen(given):
    got = given.get("chosen")
    return [_words(x)[:CHOSEN_CHARS] for x in (got if isinstance(got, list) else []) if _words(x)][:CHOSEN_MAX]


def _and(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def to_plan(p, ans, text, by=""):
    """The AI's answer as a plan in story.propose's shape, held to the planner's limits. Changes nothing.
    An answer in the first brief's shape (a `description` for each item, a place once for each light, a picture `of` one
    person `doing` something) is read as it always was, so a plan that was paid for and is still held opens."""
    if not isinstance(ans, dict) or not isinstance(ans.get("scenes"), list) or not ans["scenes"]:
        raise ValueError("The AI's plan has no scenes in it. Nothing was changed.")
    lib, notes, items_new = p["library"], [], {}
    arr = lambda k: [x for x in (ans.get(k) or []) if isinstance(x, dict)]
    by_name = {}
    for it in sorted(lib.values(), key=lambda it: bool(it.get("base"))):
        if it["kind"] in ("person", "object"):
            by_name.setdefault((it["kind"], it["name"].strip().lower()), it["id"])
    chosen, checked = {}, []  # what the planner chose where the script was silent; the new-shape items whose words are read (lint.words_notes)

    def need(item_id, kind, name, **fields):
        if item_id not in lib and item_id not in items_new:
            items_new[item_id] = dict(id=item_id, kind=kind, name=name, **fields)
        return item_id

    def kept(words, limit, name):
        """The plan's words for one item, held to `limit`; what did not fit is said, never dropped unsaid."""
        cut = []
        out = _words(words, limit, cut)
        if cut and cut[0]:
            notes.append(f"The plan's words for {name} were {len(_words(words))} characters; the end did not fit and is left out: \"{' '.join(cut[0].split()[:12])}...\"")
        return out

    def gaps(given, parts, name, known):
        gone = _missing(given, parts)
        if gone and not known:
            notes.append(f"The plan gives {name} no {_and(gone)}" if len(gone) < len(parts) else f"The plan gives {name} no description")

    def in_lib(key, light):
        return next((it["id"] for it in lib.values() if it["kind"] == "place" and not it.get("base") and it.get("place") == key and str(it.get("light", "")).lower() == light), None)

    def known_place(key):
        return bool(str(((p.get("text") or {}).get("places") or {}).get(key) or "").strip()) or any(it["kind"] == "place" and it.get("place") == key and PR.full_text(p, it) for it in lib.values())

    # ---- places: the layout once, and an item for each light it is seen in
    places, describe, layouts = {}, {}, {}

    def place_item(lay, light, here=""):
        """The Library item for a place in one light: the one that is there, else a new one with the layout's words."""
        iid = in_lib(lay["key"], light)
        # `own_words` marks words the second brief planned: they come before the film's shared words (project.own_words_first)
        fields = dict({k: v for k, v in (("description", lay["words"]), ("light_here", here), ("chosen", lay["chosen"])) if v}, view=lay["view"], own_words=True)
        if not iid:
            iid = need(f"PL_{lay['key']}_{light.upper()}", "place", f"{lay['name']}, {light}", place=lay["key"], light=light.upper(), **fields, **lay["measure"])
            if iid in items_new and iid not in checked:
                checked.append(iid)
        elif fields.get("description") and not PR.full_text(p, iid):
            describe[iid] = {k: v for k, v in fields.items() if k != "chosen"}  # an item that is there and has no words yet takes the plan's
        return iid

    for pl in arr("places"):
        name = ST._title(_words(pl.get("name"))) or "Place"
        key = ST._key(name) or "PLACE"
        if not _new_shape(pl, PLACE_PARTS) and not isinstance(pl.get("lights"), list):  # the first brief's shape: one entry for each light
            light = ST._light_of(str(pl.get("light") or ""), None)
            iid = in_lib(key, light) or need(f"PL_{key}_{light.upper()}", "place", f"{name}, {light}", place=key, light=light.upper(), description=_words(pl.get("description"), PR.WORDS_MAX), **_measure(pl))
            if iid in lib and _words(pl.get("description")) and not PR.full_text(p, iid):
                describe[iid] = _words(pl.get("description"), PR.WORDS_MAX)  # an item that is there and has no words yet takes the plan's
            places[(name.lower(), light)] = {"id": iid, "key": key, "light": light, "name": name, "words": _words(pl.get("description"), PR.WORDS_MAX), "light_words": _words(pl.get("light_words"), PR.WORDS_MAX)}
            continue
        if name.lower() in layouts:
            notes.append(f"The plan describes {name} twice: the first description is kept")
            continue
        lay = layouts[name.lower()] = {"key": key, "name": name, "words": kept(_place_words(pl), PR.DESC_MAX["place"], name), "view": _words(pl.get("view"), 200).rstrip(".:"),
                                       "measure": _measure(pl), "chosen": _chosen(pl)}
        gaps(pl, PLACE_PARTS, name, known_place(key))
        if lay["chosen"]:
            chosen[name] = lay["chosen"]
        for lt in [x for x in (pl.get("lights") or []) if isinstance(x, dict)]:
            light = ST._light_of(str(lt.get("light") or ""), None)
            if (name.lower(), light) in places:
                notes.append(f"The plan describes {name} in {light} light twice: the first is kept")
                continue
            places[(name.lower(), light)] = {"id": place_item(lay, light, _words(lt.get("here"), 400)), "key": key, "light": light, "name": name, "words": lay["words"], "light_words": ""}

    def place_of(name, light, where):
        name, light = ST._title(_words(name)) or "Place", ST._light_of(str(light or ""), None)
        lay = layouts.get(name.lower())
        if lay and (name.lower(), light) not in places:
            # a place the plan described, in a light it gave no entry for: the layout is true at any hour, so the item is made with it
            places[(name.lower(), light)] = {"id": place_item(lay, light), "key": lay["key"], "light": light, "name": name, "words": lay["words"], "light_words": ""}
            notes.append(f"{where} is set in {name} in {light} light, and the plan does not say how that light falls there: {name}, {light} is added with the place's layout "
                         f"(Edit {name}, {light}, The light here)")
        got = places.get((name.lower(), light)) or next((v for (n, _), v in places.items() if n == name.lower()), None)
        if got and got["light"] != light and (name.lower(), light) not in places:
            notes.append(f"{where} asks for {name} in {light} light, which is not among the places: {got['name']}, {got['light']} is used")
        if not got:
            key = ST._key(name) or "PLACE"
            got = {"id": need(f"PL_{key}_{light.upper()}", "place", f"{name}, {light}", place=key, light=light.upper()), "key": key, "light": light, "name": name, "words": "", "light_words": ""}
            places[(name.lower(), light)] = got
            notes.append(f"{where} is set in {name}, {light}, which the plan did not describe: it was added without a description")
        return got

    # ---- people (with a voice for those who speak) and things
    people, voices = {}, {}
    for who in arr("people"):
        name = ST._title(_words(who.get("name")))
        if not name:
            continue
        sheet, scale = _words(who.get("sheet"), 200).rstrip(".:"), _words(who.get("scale"), 160).rstrip(".")
        have = by_name.get(("person", name.lower()))
        if _new_shape(who, PERSON_PARTS):
            full, short = _person_words(who)
            desc = kept(full, PR.DESC_MAX["person"], name)
            words = {k: v for k, v in (("FULL", desc), ("SHORT", short)) if v}
            gaps(who, PERSON_PARTS, name, bool(have and PR.full_text(p, have)))
            if _chosen(who):
                chosen[name] = _chosen(who)
        else:
            desc = _words(who.get("description"), PR.WORDS_MAX)
            words = {"FULL": desc} if desc else {}
        people[name.lower()] = have or need(f"CH_{ST._key(name)}", "person", name, descriptions=dict(words), **({"sheet": sheet} if sheet else {}), **({"scale": scale} if scale else {}),
                                            **({"chosen": _chosen(who)} if _chosen(who) else {}), **_size(who, name, notes))
        if _new_shape(who, PERSON_PARTS) and people[name.lower()] in items_new and people[name.lower()] not in checked:
            checked.append(people[name.lower()])
        if LN.GROUP_WORDS.search(name + " " + desc):
            notes.append(f"{name} reads as a group, not one character. A reference picture of a group does not hold from shot to shot: describe it in the place's words "
                         "(Story, Look and places) and take it out of the shots, or it can come back as a person")
        if people[name.lower()] in lib and desc and not PR.full_text(p, people[name.lower()]):
            describe[people[name.lower()]] = dict(words) if _new_shape(who, PERSON_PARTS) else desc
        if _words(who.get("voice")):
            voices[name] = _words(who.get("voice"), 400)
    things = {}
    for th in arr("things"):
        name = _words(th.get("name"))
        if not name:
            continue
        shown = name[:1].upper() + name[1:]
        have = by_name.get(("object", name.lower()))
        if _new_shape(th, THING_PARTS):
            desc = kept(_thing_words(th), PR.DESC_MAX["object"], shown)
            gaps(th, THING_PARTS, shown, bool(have and PR.full_text(p, have)))
            if _chosen(th):
                chosen[shown] = _chosen(th)
        else:
            desc = _words(th.get("description"), PR.WORDS_MAX)
        things[name.lower()] = have or need(f"OB_{ST._key(name)}", "object", shown, description=desc, **({"chosen": _chosen(th)} if _chosen(th) else {}), **_size(th, name, notes))
        if _new_shape(th, THING_PARTS) and things[name.lower()] in items_new and things[name.lower()] not in checked:
            checked.append(things[name.lower()])
        if things[name.lower()] in lib and desc and not PR.full_text(p, things[name.lower()]):
            describe[things[name.lower()]] = {"description": desc} if _new_shape(th, THING_PARTS) else desc

    def person(name, where):
        name = ST._title(_words(name))
        if name.lower() not in people:
            people[name.lower()] = by_name.get(("person", name.lower())) or need(f"CH_{ST._key(name)}", "person", name, descriptions={})
            notes.append(f"{where} shows {name}, who is not among the plan's people: added without a description")
        return people[name.lower()]

    def shown_name(iid):
        return (lib.get(iid) or items_new.get(iid) or {}).get("name") or iid

    def thing_in(words, skip):
        return [tid for name, tid in things.items() if tid not in skip and re.search(r"\b" + re.escape(re.sub(r"^(the|a|an)\s+", "", name)) + r"\b", words.lower())]

    # ---- composed pictures: a version in the main person's folder, made from the location and everyone and everything seen in it.
    # One is made only for an opening two or more shots share: a frame one shot opens on is that shot's own still (The Red
    # Kite, 2026-11-19: two one-shot composed pictures held S01's and S04's stills until they were approved).
    opened_by, n_open = {}, 0
    for sc in [s for s in ans.get("scenes") or [] if isinstance(s, dict)]:
        for sh in [s for s in (sc.get("shots") or []) if isinstance(s, dict)]:
            if not any(isinstance(c, dict) and _words(c.get("action")) for c in (sh.get("cuts") or [])):
                continue  # left out below, and not counted in the shots' numbers
            n_open += 1
            if _words(sh.get("picture")):
                opened_by.setdefault(_words(sh.get("picture")).lower(), []).append(f"S{n_open:02d}")
    pictures = {}
    for pc in arr("pictures"):
        label = _words(pc.get("label"))
        if not label or not _label_key(label):
            continue
        shared = opened_by.get(label.lower()) or []
        if len(shared) < 2:
            notes.append(f"'{label}' is the first frame of {shared[0]} only: it is made as that shot's still, not as a Library picture." if shared
                         else f"'{label}' is the first frame of no shot: it is not made.")
            continue
        if "of" in pc or "doing" in pc:  # the first brief's shape: one person, and what they are doing
            of, doing = ST._title(_words(pc.get("of"))), _words(pc.get("doing"), 400)
            if not of or not doing:
                continue
            base, where = person(of, f"The picture \"{label}\""), place_of(pc.get("place"), pc.get("light"), f"The picture \"{label}\"")
            iid = f"{base}_{_label_key(label)}"
            if iid in lib:
                pictures[label.lower()] = (iid, base)
                continue
            # the things seen in it go in as pictures too: the ones the plan lists, and any it names in what the character is doing
            held = [things[t.lower()] for t in [_words(x) for x in (pc.get("things") or [])] if t.lower() in things]
            held += thing_in(doing, held)
            need(iid, "person", of, base=base, label=label, differs=doing, refs_plan={"refs": [where["id"], base] + held[:2], "actions": {base: doing}, "change": ""})
            pictures[label.lower()] = (iid, base)
            continue
        cast = [x for x in (pc.get("people") or []) if isinstance(x, dict) and ST._title(_words(x.get("name")))]
        if not cast:
            continue
        said = f"The picture \"{label}\""
        who = [(person(x.get("name"), said), x) for x in cast]  # everyone listed, the main person first
        base, where = who[0][0], place_of(pc.get("place"), pc.get("light"), said)
        iid = f"{base}_{_label_key(label)}"
        if iid in lib:
            pictures[label.lower()] = (iid, base)
            continue
        actions, listed = {}, []
        for pid, x in who:
            if pid in listed:
                continue
            listed.append(pid)
            n, at, facing, pose = shown_name(pid), _words(x.get("where")).rstrip(".,; "), _words(x.get("facing")).rstrip(".,; "), _words(x.get("pose")).rstrip(". ")
            at = re.sub(r"^" + re.escape(n) + r"\s+(?:is\s+)?", "", at, flags=re.I)
            first = ", ".join(y for y in [at, facing] if y)
            # a whole sentence the code writes, so the prompt reads "Ilse is at the right of centre, turned three-quarters to the left. She stands ..."
            line = " ".join(y for y in [f"{n} is {first}." if first else "", (pose if first else re.sub(r"^(She|He|It|They)\b", n, pose)) + "." if pose else ""] if y)
            if line:
                actions[pid] = _words(line, 600).rstrip(".")
        for x in [x for x in (pc.get("things") or []) if isinstance(x, dict)]:
            tid = things.get(_words(x.get("name")).lower())
            if tid and tid not in listed:
                listed.append(tid)
                if _words(x.get("where")):
                    actions[tid] = _words(x.get("where"), 300).rstrip(".")
        # the place, then the people, then the things, while four pictures fit. A person is never cut by rule (that one can be
        # a sacred figure): one who does not fit waits, with their line kept, and the owner chooses who goes in (`waits`).
        is_thing = set(things.values())
        ppl, objs = [i for i in listed if i not in is_thing], [i for i in listed if i in is_thing]
        refs = [where["id"]] + ppl[:RC.REFS_MAX - 1]
        refs += objs[:max(0, RC.REFS_MAX - len(refs))]
        waits = ppl[RC.REFS_MAX - 1:]
        words = " ".join([str(v) for v in actions.values()] + [_words(pc.get("light_here"))])
        names = dict({n: i for (k, n), i in by_name.items() if k == "person"}, **people)
        for n, pid in names.items():  # someone the words name and the lists leave out: their picture goes in while there is room
            if pid in listed or not re.search(r"\b" + re.escape(n) + r"\b", words, re.I):
                continue
            listed.append(pid)
            out = next((t for t in reversed(refs) if t in is_thing), None) if len(refs) >= RC.REFS_MAX else None
            if out:  # a person comes before a thing: the thing is left to the words (below), never the person
                refs.remove(out)
            if len(refs) < RC.REFS_MAX:
                refs.append(pid)
                notes.append(f"{said} names {shown_name(pid)} without listing them: {shown_name(pid)}'s picture is added")
            else:
                waits.append(pid)
        refs +=thing_in(words, listed)[:max(0, RC.REFS_MAX - len(refs))]
        size = str(pc.get("size") or "").upper()
        frame = {k: v for k, v in (("size", size if size in SIZES else ""), ("angle", _words(pc.get("angle"), 80)), ("camera", _words(pc.get("camera"), 200).rstrip(".")),
                                   ("light", _words(pc.get("light_here"), 300).rstrip("."))) if v}
        # A thing the plan lists and that does not fit is left to the words, as the note says: where it is stays in the
        # frame's words, and Make all does not wait for it (makeall.entry_for reads `left`). A person who does not fit is
        # never left out by rule (that one can be a sacred figure): their line stays in `actions`, they are in `waits`, and
        # Make all and the run card refuse until the owner chooses who goes in (makeall.entry_for, recipes._plan_refs).
        left = [i for i in dict.fromkeys(listed + thing_in(words, listed)) if i not in refs and i in is_thing]
        if waits or left:
            low = lambda i: shown_name(i)[:1].lower() + shown_name(i)[1:]
            notes.append(f"{said} has {len(refs) + len(waits) + len(left)} pictures to give, and four go into one picture"
                         + (f": {_and([shown_name(i) for i in waits])} {'waits' if len(waits) == 1 else 'wait'} for you to choose who goes in, and the picture is not made "
                            "until you do (open it in the Library, Location and characters)" if waits else "")
                         + (("; " if waits else ": ") + f"{_and([low(i) for i in left])} {'is' if len(left) == 1 else 'are'} left to the words" if left else ""))
        change = " ".join(f"{shown_name(i)} is {actions[i][0].lower() + actions[i][1:]}." for i in left if actions.get(i))
        change = change[:1].upper() + change[1:]
        need(iid, "person", shown_name(base), base=base, label=label, differs=_words(actions.get(base), 400),
             refs_plan=dict({"refs": refs, "actions": {k: v for k, v in actions.items() if k in refs or k in waits}, "change": change}, **({"waits": waits} if waits else {}),
                            **({"left": left} if left else {}), **({"frame": frame} if frame else {})))
        pictures[label.lower()] = (iid, base)

    # ---- scenes and shots, held to the planner's limits
    scenes, n_shot, place_words, light_words = [], 0, {}, {}
    for lt in arr("lights"):  # the film's words for each light, the same wherever that light is seen
        if _words(lt.get("words")):
            light_words.setdefault(ST._light_of(str(lt.get("light") or ""), None).upper(), _words(lt.get("words"), PR.WORDS_MAX))
    in_look = LN.scene_in_look(ans.get("look"))
    if in_look and not str((p.get("text") or {}).get("style") or "").strip():
        notes.append(f"The look names {', '.join(in_look[:5])}. A look goes into every picture: those parts are left out of a picture of one character or object on plain grey, "
                     "and are better moved to the words for each light and place (Story, Look and places)")
    marks = FD.shot_marks(text)
    proposed = [s for s in ans["scenes"] if isinstance(s, dict)]
    raw_count = sum(len(sc.get("shots") or []) for sc in proposed)
    if marks and len(marks) != raw_count:
        notes.append(f"Your shot list has {len(marks)} shots. The Director returned {raw_count}. Check the timings and joins.")
        marks = []
    for si, sc in enumerate(proposed, 1):
        where = place_of(sc.get("place"), sc.get("light"), f"Scene {si}")
        if where["words"]:
            place_words.setdefault(where["key"], where["words"])
        if where["light_words"]:
            light_words.setdefault(where["light"].upper(), where["light_words"])
        out_shots = []
        for sh in [s for s in (sc.get("shots") or []) if isinstance(s, dict)]:
            n_shot += 1
            sid = f"S{n_shot:02d}"
            raw = [c for c in (sh.get("cuts") or []) if isinstance(c, dict) and _words(c.get("action"))]
            if not raw:
                notes.append(f"{sid} came with no cut that says what happens: it was left out")
                marks = []  # the remaining shot numbers no longer line up
                n_shot -= 1
                continue
            if len(raw) > ST.MAX_CUTS:
                notes.append(f"{sid} came with {len(raw)} cuts: the first {ST.MAX_CUTS} are kept (a shot holds {ST.MAX_CUTS})")
                raw = raw[:ST.MAX_CUTS]
            seen = [ST._title(_words(n)) for n in (sh.get("people") or []) if _words(n)]
            mark = marks[n_shot-1] if marks else None
            cuts, at = [], 0.0
            for n_cut, c in enumerate(raw, 1):
                lost = []
                action = _words(c.get("action"), PR.ACTION_CHARS, lost).rstrip(".")
                if lost:  # a paid plan: what did not fit is said, never dropped unsaid
                    notes.append(f"{sid}, cut {n_cut}: its action was {len(_words(c.get('action')))} characters and a cut holds {PR.ACTION_CHARS}; "
                                 f"the end did not fit and is left out: \"{' '.join(lost[0].split()[:12])}...\"")
                try:
                    secs = ST._half(float(c.get("seconds") or 4), 2.0, 8.0)
                except (TypeError, ValueError):
                    secs = 4.0
                if mark and len(raw) == 1 and 2 <= mark.seconds <= 8:
                    secs = mark.seconds
                size = str(c.get("size") or "").upper()
                if size not in SIZES:
                    size = "MS"
                subject = ST._title(_words(c.get("subject")))
                cuts.append({"start": at, "end": at + secs, "size": size, "framing": f"{size}, {_words(c.get('angle')) or 'eye level'}", "camera": _words(c.get("camera"), 200) or "static",
                             "action": action, "subject": subject if subject in seen else ""})
                at += secs
            if at > ST.MAX_SHOT_S:  # too long: every cut gives up its share, down to two seconds each
                over, start = at - ST.MAX_SHOT_S, 0.0
                for c in reversed(cuts):
                    cut = min(over, max(0.0, (c["end"] - c["start"]) - 2.0))
                    c["end"] -= cut
                    over -= cut
                for c in cuts:
                    length = c["end"] - c["start"]
                    c["start"], c["end"] = start, start + length
                    start += length
                notes.append(f"{sid} was {at:g} s: it is shortened to {start:g} s (a shot lasts at most {int(ST.MAX_SHOT_S)})")
                at = start
            speaker = ST._title(_words(sh.get("speaker")))
            said = [_words(x) for x in (sh.get("lines") or []) if _words(x)]
            narr = [_words(x) for x in (sh.get("narration") or []) if _words(x)]
            if speaker.upper() in ST.NARRATORS:
                narr, said, speaker = narr + said, [], ""
            if said and not speaker:
                notes.append(f"{sid} has words and nobody to say them: they are kept as narration")
                narr, said = narr + said, []
            words = sum(len(x.split()) for x in said + narr)
            short = ST._half(words / ST.WORDS_PER_S + 0.5 - at, 0, 60) if words else 0
            if short > 0:
                room = min(short, ST.MAX_SHOT_S - at)
                cuts[-1]["end"] += room
                at += room
                if room < short:
                    notes.append(f"{sid} has {words} words to hear and only {at:g} s: split the line across two shots, or shorten it")
            uses = [{"item": where["id"], "role": "place", "job": ""}]
            pic = pictures.get(_words(sh.get("picture")).lower())
            for n in seen:
                iid = person(n, sid)  # the person's own picture, also when the shot opens like a composed picture (`from_picture`)
                if not any(u["item"] == iid for u in uses):
                    uses.append({"item": iid, "role": "person", "job": ""})
            states = {_words(x.get("name")).lower(): _words(x.get("state"), 300).rstrip(".") for x in (sh.get("things_state") or []) if isinstance(x, dict) and _words(x.get("state"))}
            # a thing back to how its picture shows it: the state an earlier shot gave ends here (continuity.in_force)
            ends = {_words(x.get("name")).lower() for x in (sh.get("things_state") or []) if isinstance(x, dict) and x.get("ends") is True and not _words(x.get("state"))}
            for n in [_words(x) for x in (sh.get("things") or []) if _words(x)]:
                if n.lower() in things and not any(u["item"] == things[n.lower()] for u in uses):
                    # the thing's state as the shot opens, when it differs from its picture: the still and the clip say it (compile.thing_job)
                    uses.append(dict({"item": things[n.lower()], "role": "object", "job": states.get(n.lower(), "")}, **({"exit": True} if n.lower() in ends else {})))
            # the sides of the frame and the looks: by the people's ids, for those seen in this shot; anything else is left out
            seen_ids = {people[n.lower()] for n in seen if n.lower() in people}
            sides, looks = {}, {}
            for x in [x for x in (sh.get("sides") or []) if isinstance(x, dict)]:
                pid, side = people.get(ST._title(_words(x.get("name"))).lower()), str(x.get("side") or "").strip().lower()
                if pid in seen_ids and side in ("left", "right"):
                    sides[pid] = side
            for x in [x for x in (sh.get("looks") or []) if isinstance(x, dict)]:
                pid, gaze = people.get(ST._title(_words(x.get("name"))).lower()), _words(x.get("at"), 80).rstrip(".")  # never `at`: that is the shot's length so far
                if pid in seen_ids and gaze:
                    looks[pid] = gaze
            # which way each person faces and how the camera sees them; how a person or thing moves. A word not offered is left out.
            facing, views, paths = {}, {}, {}
            for x in [x for x in (sh.get("facing") or []) if isinstance(x, dict)]:
                pid = people.get(ST._title(_words(x.get("name"))).lower())
                if pid not in seen_ids:
                    continue
                for k, allowed, into in (("facing", PR.FACINGS, facing), ("view", PR.VIEWS, views)):
                    try:
                        parts = PR.facing_parts(_words(x.get(k), 80), allowed, k)
                    except ValueError:
                        continue
                    if parts:
                        into[pid] = " then ".join(parts)
            for x in [x for x in (sh.get("paths") or []) if isinstance(x, dict)]:
                n = _words(x.get("name"))
                iid = people.get(ST._title(n).lower()) if people.get(ST._title(n).lower()) in seen_ids else things.get(n.lower()) if any(u["item"] == things.get(n.lower()) for u in uses) else None
                path = _words(x.get("path"), PR.PATH_CHARS).rstrip(".")
                if iid and path:
                    paths[iid] = path
            lost_sound, lost_music = [], []
            first = cuts[0]["action"]
            # who and what is in view when the shot starts: the plan's list; else whoever the first cut names (the one rule: story.first_frame)
            in_first = ST.first_frame(p, {"cuts": cuts, "uses": uses}, listed=sh.get("first_frame"), names={i: it.get("name", "") for i, it in items_new.items()})
            title = _words(sh.get("title"), 60) or ((first[:57] + "...") if len(first) > 60 else first)
            opens = _words(sh.get("opens"), 300).rstrip(".")  # how the shot opens: what the still shows (compile._opening)
            delivery = _words(sh.get("delivery"), 80)
            off = bool(said) and bool(CP.OFF_SCREEN.search(delivery))  # "off-screen, warm and urgent": the speaker is heard and not seen
            if off:
                notes.append(f"{sid}: {speaker}'s line{'s are' if len(said) > 1 else ' is'} read as a voice from off screen, as {'their' if len(said) > 1 else 'its'} delivery says.")
            lost_why = []
            purpose = _words(sh.get("purpose"), PR.WHY_CHARS, lost_why)  # why the shot is in the film (step 7b): its own field, never an action
            if lost_why:
                notes.append(f"{sid}: its purpose was {len(_words(sh.get('purpose')))} characters and holds {PR.WHY_CHARS}; "
                             f"the end did not fit and is left out: \"{' '.join(lost_why[0].split()[:12])}...\"")
            out_shots.append({"id": sid, "scene": str(si), "title": title, "action": ". ".join(c["action"] for c in cuts) + ".", "length_s": at, "mode": "first_frame", "cuts": cuts, "uses": uses, "first": in_first,
                              **({"purpose": purpose} if purpose else {}),
                              **({"opens": opens} if opens else {}), **({"from_picture": pic[0]} if pic else {}),
                              **({"sides": sides} if sides else {}), **({"looks": looks} if looks else {}), **({"crosses_line": True} if sh.get("crosses_line") is True else {}),
                              **({"facing": facing} if facing else {}), **({"views": views} if views else {}), **({"paths": paths} if paths else {}),
                              "lines": [dict({"speaker": speaker, "text": t, "delivery": delivery}, **({"off_screen": True} if off else {})) for t in said], "narration": narr,
                              "sound": _words(sh.get("sound"), 300, lost_sound), "music": _words(sh.get("music"), 300, lost_music), "join": "cut"})
            if mark and mark.seconds != at:
                notes.append(f"{sid} requests {mark.seconds:g} s but its cuts and dialogue use {at:g} s.")
            previous = out_shots[-2] if len(out_shots) > 1 else None
            if not previous and mark and mark.transition and scenes and scenes[-1]["shots"]:
                prior = scenes[-1]
                if prior["place"] == where["key"] and prior["light"] == where["light"].upper():
                    previous = prior["shots"][-1]
            FD.attach(out_shots[-1], sh, raw, previous, notes, mark)
            for what, lost in (("sound", lost_sound), ("music", lost_music)):  # a paid plan: what did not fit is said, never dropped unsaid
                if lost:
                    notes.append(f"{sid}: its {what} was {len(_words(sh.get(what)))} characters and a plan's {what} holds 300; "
                                 f"the end did not fit and is left out: \"{' '.join(lost[0].split()[:12])}...\"")
            # H3's own labels in the plan's words are taken out by the one tidy, and said (Phase 2, step 1)
            if SC.tidy_writer(out_shots[-1], sid, notes, "the plan"):
                out_shots[-1]["action"] = ". ".join(c["action"].rstrip(".") for c in out_shots[-1]["cuts"]) + "."
            if SC.LABELS.search(out_shots[-1]["title"]):  # a title made from a labelled first cut, or one the plan wrote
                out_shots[-1]["title"] = SC.strip_labels(out_shots[-1]["title"]) or sid
        if not out_shots:
            notes.append(f"Scene {si} came with no shot")
        why = {}
        for k, what in (("intent", "what it is for"), ("turn", "its turn")):  # what the scene is for and its turn (step 7b): the owner's to change in Story
            lost = []
            v = _words(sc.get(k), PR.WHY_CHARS, lost)
            if lost:
                notes.append(f"Scene {si}: {what} was {len(_words(sc.get(k)))} characters and holds {PR.WHY_CHARS}; the end did not fit and is left out: "
                             f"\"{' '.join(lost[0].split()[:12])}...\"")
            if v:
                why[k] = v
        scenes.append({"id": str(si), "title": _words(sc.get("title"), 60) or where["name"], "place": where["key"], "light": where["light"].upper(), "heading": "", **why,
                       "lines": "\n".join(f"{s['id']}: {s['action']}" for s in out_shots), "shots": out_shots})
    all_shots = [s for sc in scenes for s in sc["shots"]]
    if not all_shots:
        raise ValueError("The AI's plan has no shot in it. Nothing was changed.")
    FD.duration_note(text, sum(s["length_s"] for s in all_shots), notes)
    used = {u["item"] for s in all_shots for u in s["uses"]} | {i for it in items_new.values() for i in (it.get("refs_plan") or {}).get("refs", [])}
    for iid in [i for i, it in items_new.items() if i not in used and not it.get("base")]:
        notes.append(f"{items_new[iid]['name']} is described and no shot shows it: it is added to the Library all the same")
    if checked:  # the new descriptions, read as a picture's brief (lint.words_notes): advice in the plan's notes, before Use this plan
        lights = dict(light_words, **{k: v for k, v in ((p.get("text") or {}).get("lights") or {}).items() if str(v or "").strip()})
        q = {"library": dict(lib, **{i: dict({"description": "", "descriptions": {}}, **it) for i, it in items_new.items() if not it.get("base")}), "text": {"lights": lights, "places": {}}}
        told = set()
        for iid in checked:
            it = items_new[iid]
            for n in LN.words_notes(q, iid):
                once = (it.get("place") or iid, n["rule"]) if n["rule"] not in ("hour", "light") else (iid, n["rule"])
                if once not in told:  # a place's layout is one text for every light: what is said of it is said once
                    told.add(once)
                    notes.append(n["text"] if it["name"] in n["text"] else f"{it['name']}: {n['text']}")
    return {"title": _words(ans.get("title"), 80), "scenes": scenes, "items_new": list(items_new.values()), "look": _words(ans.get("look"), PR.WORDS_MAX),
            "place_words": place_words, "light_words": light_words, "voices": voices, "describe": describe, "chosen": chosen, "by": by,
            "totals": {"scenes": len(scenes), "shots": len(all_shots), "cuts": sum(len(s["cuts"]) for s in all_shots),
                       "seconds": sum(s["length_s"] for s in all_shots), "lines": sum(len(s["lines"]) for s in all_shots)},
            "replaces": {"scenes": len(p["scenes"]), "shots": len(p["shots"]), "notes": PR.why_count(p)}, "blocked": ST.made_work(p), "notes": notes}


def apply(p, plan, text):
    """Save the AI's plan: the scenes, shots and Library items as story.apply_plan saves any plan, then the words the plan
    has for items that had none, and a voice card for each speaker with the voice the plan describes."""
    from . import voices as VO
    out = ST.apply_plan(p, plan, text)
    for iid, desc in (plan.get("describe") or {}).items():
        it = p["library"].get(iid)
        if it and not it.get("locked") and not PR.full_text(p, it):  # an item with words is never touched: they are the owner's
            if isinstance(desc, dict):  # the plan's fields: each goes where there is nothing yet, and a field that is filled is left alone
                have = it.setdefault("descriptions", {}) if it["kind"] == "person" else it
                for k in (("FULL", "SHORT") if it["kind"] == "person" else ("description", "view", "light_here")):
                    if desc.get(k) and not str(have.get(k) or "").strip():
                        have[k] = desc[k]
                if it["kind"] == "place" and desc.get("own_words"):  # the words are the second brief's now: they come first (project.own_words_first)
                    it[PR.OWN_MARK] = True
            elif it["kind"] == "person":
                it.setdefault("descriptions", {})["FULL"] = desc
            else:
                it["description"] = desc
    for iid in VO.ensure(p):
        said = (plan.get("voices") or {}).get(p["library"][iid]["name"])
        if said:
            p["library"][iid]["description"] = said
    return out


def propose(chat, p, text, by="", skill=None):
    """Ask the chosen AI for the plan. One paid request. Returns the plan; saves nothing, and keeps nothing:
    a server uses plan_and_hold(), so the answer that was paid for is not lost."""
    system, user, schema = request(p, text, skill)
    ans = chat(system, user, schema)
    if isinstance(ans, tuple):
        ans = ans[0]
    return to_plan(p, ans, text, by=by)


# ---------------------------------------------------------------- a paid plan is kept until it is used or thrown away
HELD = "ai_plan_held.json"  # in the project's folder, beside project.json: the answer that waits
SET_ASIDE = "ai_plans"  # a folder there: answers that were used, thrown away, replaced or could not be used. Nothing is deleted.
HELD_SCHEMA = "ai_director_studio/held_plan/1"
_SPENT_KEYS = ("at", "what", "provider", "provider_name", "model", "asked", "name", "usage", "cost", "seconds")  # what is kept of the spend line: never a key
_planning, _planning_lock = set(), threading.Lock()
# A paid answer that could not be written to the project's folder (the folder held by another program, the disk full).
# It is kept here, in this server's memory, so it can still be shown and used; a restart loses it.
_unwritten = {}


def _key(root, name):
    return (os.path.abspath(str(root)), str(name))


def _held_path(root, name):
    return os.path.join(PR.folder(root, name), HELD)


def _when(at):
    """"2026-11-16T14:02:10" -> "16 November 2026 at 14:02"."""
    try:
        d = _dt.datetime.strptime(str(at)[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return str(at or "an earlier day")
    return f"{d.day} {d:%B %Y} at {d:%H:%M}"


def _paid(ai):
    cost = (ai or {}).get("cost")
    return "" if cost is None else ("under $0.01" if 0 < cost < 0.01 else f"about ${cost:.2f}")


def _waiting_words(rec):
    """The one sentence the Story page says about a plan that waits."""
    by = ", ".join(x for x in [rec.get("by") or "", _paid(rec.get("ai"))] if x)
    intro = "A local plan from" if (rec.get("ai") or {}).get("provider") == "local" else "A plan you paid for on"
    return (f"{intro} {_when(rec.get('at'))}" + (f" ({by})" if by else "") + " is waiting."
            + (" It could not be written to the project's folder, so it is kept only until the Studio is restarted. Use it now." if rec.get("unwritten") else ""))


def _on_disk(root, name):
    """The held record as it is on disk, or None when there is none (or it cannot be read: it is then left where it is)."""
    try:
        with open(_held_path(root, name), encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and rec.get("token") and "answer" in rec else None


def _blocked(root, name):
    """Is there a held file that the system will not let be opened (another program has it)? What is in it is then
    not known: it may be a plan that was paid for."""
    try:
        with open(_held_path(root, name), encoding="utf-8"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _read_held(root, name):
    """The plan that waits: the answer this server could not write (the newest one paid for, so an older file never
    hides it), else the held file."""
    return _unwritten.get(_key(root, name)) or _on_disk(root, name)


def _aside_path(root, name, rec, why):
    folder = os.path.join(PR.folder(root, name), SET_ASIDE)
    os.makedirs(folder, exist_ok=True)
    stem = f"plan_{_dt.datetime.now():%Y%m%d_%H%M%S}_{str(rec.get('token') or 'unread')[:12]}_{why}"
    dst, n = os.path.join(folder, stem + ".json"), 1
    while os.path.exists(dst):  # never over another answer
        n += 1
        dst = os.path.join(folder, f"{stem}_{n}.json")
    return dst


def _set_aside(root, name, why):
    """Move the held file into the project's ai_plans folder under a dated name. -> where it went (inside the project), or None.
    An answer kept only in memory is the one that waits, so it goes first: it leaves the memory and is written there,
    when it can be. A held file under it stays where it is, and waits again."""
    src = _held_path(root, name)
    rec = _on_disk(root, name)
    if _key(root, name) in _unwritten:
        mem = _unwritten.pop(_key(root, name))
        try:
            dst = _aside_path(root, name, mem, why)
            with open(dst, "w", encoding="utf-8", newline="\n") as f:
                json.dump({k: v for k, v in mem.items() if k != "unwritten"}, f, ensure_ascii=False, indent=1)
            return f"{SET_ASIDE}/{os.path.basename(dst)}"
        except OSError:
            return None
    if not os.path.isfile(src):
        return None
    dst = _aside_path(root, name, rec or {}, why)
    os.replace(src, dst)
    return f"{SET_ASIDE}/{os.path.basename(dst)}"


def hold(root, name, text, answer, by="", ai=None):
    """Keep the AI's answer in the project's folder until it is used or thrown away. Written through a temporary file,
    so a half-written answer never stands in for a whole one. An answer already held is moved aside first, never
    written over. `ai` is the spend line of the request (providers.Cloud.last): only what it used and cost is kept.
    When the file cannot be written (the folder is held, the disk is full) the answer is kept in this server's memory
    and the record says `unwritten`: it was paid for, so it is still shown and can still be used. -> the record."""
    if not PR.exists(root, name):
        raise ValueError(f"There is no project called {name}.")
    try:
        _set_aside(root, name, "replaced")
        if os.path.isfile(_held_path(root, name)):  # an answer in memory went first: the file under it goes too, and is never written over
            _set_aside(root, name, "replaced")
        clear = True
    except OSError:
        clear = False  # what is there cannot be moved, and is never written over: the new answer is kept in memory
    text = str(text or "")
    rec = {"schema": HELD_SCHEMA, "token": uuid.uuid4().hex[:12], "at": _dt.datetime.now().isoformat(timespec="seconds"), "project": name, "by": str(by or ""),
           "ai": {k: (ai or {}).get(k) for k in _SPENT_KEYS if (ai or {}).get(k) is not None},
           "script": text, "script_sha": hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:16], "answer": answer}
    path = _held_path(root, name)
    tmp = path + ".tmp"
    for i in range(PR.TRIES if clear else 0):  # a local write tried again when the file is held for a moment: never a request
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
            _unwritten.pop(_key(root, name), None)
            return rec
        except OSError:
            if i < PR.TRIES - 1:
                time.sleep(PR.TRY_S)
    rec["unwritten"] = True
    _unwritten[_key(root, name)] = rec
    return rec


def held(root, name, text=None):
    """The plan that waits for this project, or None. Reads only.
    -> {token, at, by, ai, script, words, same_script, plan, problem}. `plan` is built again from the kept answer
    against the project as it is now (its Library may have changed since), so it is what Use this plan will save;
    `problem` says why when it cannot be built. `words` is the sentence for the page. With `text` (the script in the
    box now), `same_script` says whether the plan was written for it."""
    rec = _read_held(root, name)
    if not rec:
        return None
    out = {"token": rec["token"], "at": rec.get("at"), "by": rec.get("by") or "", "ai": rec.get("ai") or {}, "script": rec.get("script") or "",
           "words": _waiting_words(rec), "same_script": None, "plan": None, "problem": ""}
    if text is not None:
        out["same_script"] = hashlib.sha256(" ".join(str(text).split()).encode("utf-8")).hexdigest()[:16] == rec.get("script_sha")
        if not out["same_script"]:
            out["words"] += " It was written for another script than the one in the box."
    try:
        out["plan"] = to_plan(PR.load(root, name), rec["answer"], out["script"], by=out["by"])
    except (ValueError, KeyError, TypeError) as e:
        out["problem"] = f"The kept answer cannot be turned into a plan: {e}"
    return out


def script_sha(text):
    """A script's mark, with runs of spaces and line ends counted as one: the same script gives the same mark."""
    return hashlib.sha256(" ".join(str(text or "").split()).encode("utf-8")).hexdigest()[:16]


def waiting(root, name, text=None):
    """Is a paid plan waiting for this project? A light look for the page's header and the cost card: the plan itself
    is not built (held() does that). -> {token, at, by, ai, words, same_script} or None."""
    rec = _read_held(root, name)
    if not rec:
        return None
    out = {"token": rec["token"], "at": rec.get("at"), "by": rec.get("by") or "", "ai": rec.get("ai") or {}, "words": _waiting_words(rec), "same_script": None}
    if text is not None:
        out["same_script"] = script_sha(text) == rec.get("script_sha")
        if not out["same_script"]:
            out["words"] += " It was written for another script than the one in the box."
    return out


def is_planning(root, name):
    """Is a plan being written for this project right now (a paid request is out)?"""
    with _planning_lock:
        return (os.path.abspath(str(root)), str(name)) in _planning


def drop(root, name, token=None, why="thrown_away"):
    """Throw the waiting plan away (or, after Use this plan, put it by). The file is moved into the project's ai_plans
    folder, not deleted. With `token`, only that plan. -> {"kept_as": where it is now} or None when nothing was held."""
    rec = _read_held(root, name)
    if token and rec and rec["token"] != token:
        raise ValueError("That is not the plan that is held now. Look at the Story page again.")
    kept = _set_aside(root, name, why)
    return {"kept_as": kept} if kept else None


def apply_held(root, name, token, change):
    """Use this plan: the kept answer is turned into a plan against the project as it is now and saved, then the kept
    file is put by. `change(fn)` loads the project, runs fn(p) and saves it (runs.change for this project). No request
    is sent: the answer is already paid for."""
    rec = _read_held(root, name)
    if not rec or rec["token"] != token:
        raise ValueError("That plan is no longer held (it was used or thrown away, or another plan was made since). Look at the Story page again.")
    out = change(lambda p: apply(p, to_plan(p, rec["answer"], rec.get("script") or "", by=rec.get("by") or ""), rec.get("script") or ""))
    try:
        _set_aside(root, name, "used")
    except OSError:
        pass  # the plan is saved; the kept file stays where it is and can be thrown away
    return out


@contextlib.contextmanager
def planning(root, name):
    """One plan at a time for a project: a second request while the first is being written would be paid for too."""
    key = (os.path.abspath(str(root)), str(name))
    with _planning_lock:
        if key in _planning:
            raise ValueError("This film is already being planned. Wait for that plan: a second request would be paid for as well.")
        _planning.add(key)
    try:
        yield
    finally:
        with _planning_lock:
            _planning.discard(key)


def plan_and_hold(chat, root, name, text, by="", skill=None, spent=None):
    """Plan with AI, from one press: one paid request, and its answer is in the project's folder before anything else
    is done with it. `chat(system, user, schema)` is the paid call; `spent()` gives its spend line afterwards
    (providers.Cloud.last), for the record. Saves nothing to the project.
    Refused before anything is sent, so nothing is charged, when: the film is already being planned; a paid plan is
    waiting (use it or throw it away first), or the file that would hold one cannot be opened; shots already have
    stills or clips, so a new plan could not be saved.
    -> {"plan", "token", "at", "words"}: the plan as story.propose gives one, the token Use this plan sends back, when
    it was written, and the sentence held() has for it."""
    with planning(root, name):
        p = PR.load(root, name)
        waiting = _read_held(root, name)
        if waiting:
            raise ValueError(f"{_waiting_words(waiting)} Use it, or throw it away, before paying for another.")
        if _blocked(root, name):  # a file is there and cannot be opened: it may be a paid plan, so nothing is sent over it
            raise ValueError("A plan you paid for may be waiting in the project's folder, and Windows will not let the Studio read that file just now "
                             "(another program may have it open). Nothing was sent to the AI. Close whatever has the project folder open, then try again.")
        blocked = ST.made_work(p)
        if blocked:
            raise ValueError(f"{blocked} Nothing was sent to the AI.")
        system, user, schema = request(p, text, skill)
        ans = chat(system, user, schema)
        if isinstance(ans, tuple):
            ans = ans[0]
        receipt = spent() if spent else None
        if (receipt or {}).get("provider") == "local":
            by = receipt["model"]
        rec = hold(root, name, text, ans, by=by, ai=receipt)
        try:
            plan = to_plan(PR.load(root, name), ans, text, by=by)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            kept = _set_aside(root, name, "not_usable")  # it does not wait: there is nothing in it to use
            paid = _paid(rec["ai"])
            why = str(e) if isinstance(e, ValueError) else "The AI's plan is not in the shape that was asked for. Nothing was changed."
            where = f"The AI's answer is kept in the project's folder ({kept}) so it can be looked at." if kept else "The AI's answer could not be written to the project's folder, so it is not kept."
            raise ValueError(f"{why} The request was still charged{' (' + paid + ')' if paid else ''}. {where}")
        return {"plan": plan, "token": rec["token"], "at": rec["at"], "words": _waiting_words(rec)}
