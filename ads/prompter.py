"""The Prompter: refine one shot's prompt in a chosen style with the local AI, and keep what you accept.

Written for this Studio, not copied from ComfyUI-MiniMax-H3-Promptor (GPL-3.0). That pack's director handbook (how to
stage and join shots, its camera words, its note for each mode) is read from a copy of it at run time (promptor.py)
and given to the local AI with the rest; the style files are the filmmaker's own. What is different here: the local AI writes the visual wording only. The parts that
must not drift are taken from the prompt as it stands and put back by this code: the alignment line, the field
names in MiniMax H3's official order, [Shot N] and each cut's single time, every spoken line with its speaker id,
and the line that keeps a figure shown with dignity. So a refined prompt cannot lose a cut or change a word that is said.

Two forms (the filmmaker, 2026-11-20: the handbook's tick decides the form Refine writes). "fields": MiniMax H3's own fields in
MiniMax's order, the handbook's way. "plain": the plain paragraphs a reference clip is written in (compile._ref_plain),
where the AI writes the free parts only (the look, the place, the light, how the shot opens, each cut's action, the
sound, the music) and compile writes every other sentence. A reference clip has both; a clip that opens on a frame is
plain only; a clip from a first frame, or one that carries on, is in the fields only (forms()).

Refining never queues anything: it returns text. Accepting writes that text to the shot (or the Library item), with a
history that can be stepped back. Pure: reads and changes the project dict; `chat` is the local AI call, passed in.
"""
import datetime as _dt
import hashlib
import json
import re

from . import compile as CP
from . import craft as CR
from . import film_direction as FD
from . import detail as DT
from . import cut as CUT
from . import links as LK
from . import pace as PC
from . import project as PR
from . import promptor as PT
from . import styles as STY

MODEL = "qwen3.5:9b"
MODES = ("t2v", "i2v", "fl2va", "ref2va")
MODE_WORD = {"t2v": "T2V: from words alone", "i2v": "I2V: from a first frame", "fl2va": "FL2VA: first and last frame", "ref2va": "Ref2VA: from reference pictures",
             "image": "A still picture"}
FIELDS = {"ref2va": ("subject_definitions", "summary", "retention_analysis", "detailed_description", "overall_soundscape", "non_diegetic_music")}
FIELDS.update({m: ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music") for m in ("t2v", "i2v", "fl2va")})
ALL_FIELDS = tuple(dict.fromkeys(FIELDS["ref2va"] + FIELDS["i2v"]))
HISTORY_MAX = 20  # the earlier prompts the drawer shows at first (newest first); Show older shows the rest. None is ever trimmed away (Phase 2, step 2)
# Accept on an answer written for an earlier build of the shot (Phase 1, F3): refused, and nothing is kept. It used to be
# kept and said to be in use, while it was out of date at once and the built prompt ran. Said by what was pressed: an AI's
# answer is written again; wording kept as it is (Keep this wording) is read again against the shot as it is now.
OLD_BUILD = ("This answer was written for an earlier version of this shot: the shot was changed after it was written, so it would not be used. "
             "Refine again to write it for the shot as it is now. Nothing was kept.")
OLD_BUILD_DIRECTED = ("This answer was written for an earlier version of this shot: the shot was changed after it was written, so it would not be used. "
                      "Direct the shot again to write it for the shot as it is now. Nothing was kept.")
OLD_BUILD_EDITED = ("The shot was changed after the Prompter read it, so this wording was read against an earlier version of the shot. "
                    "The Prompter now shows the shot as it is: read the wording again before you keep it. Nothing was kept.")
# a prompt written by hand in Edit the shot (plan section 25, step 5b)
OLD_BUILD_HAND = ("The shot was changed after Edit the shot read it, so this wording was written against an earlier version of the shot. "
                  "Open Edit the shot again, read the prompt as it is now, then use your wording. Nothing was kept.")
OLD_WORD = {"directed": OLD_BUILD_DIRECTED, "edited": OLD_BUILD_EDITED, "hand": OLD_BUILD_HAND}


class OldBuild(ValueError):
    """Accept refused: the wording came from a build of the shot the app no longer makes (OLD_BUILD and its kin)."""

ANSWER_TOKENS = 1400  # an answer is 300 to 500 tokens (more in reference mode); one that runs on past it is cut short
PASS_OUT = 2000  # what one pass's price counts coming back from a cloud model (its own thinking is billed as tokens out); the tokens sent are counted from the request itself
DESC_SENTENCES = 5  # a cut is two to four sentences; a fifth is allowed, the rest is the model running on
DESC_MAX, SOUND_MAX, MUSIC_MAX, REF_MAX = 800, 420, 320, 700  # characters; given to the local AI as maxLength, so a field cannot run on
TEMPERATURE = 0.3
REFERENCE = ("=== REFERENCE ===\nWhat follows is reference for you: the craft of directing a cut, the director's handbook, the shared rules and the one style. "
             "Use it to choose your words. Never quote it, repeat it or explain it in your answer.")
TASK = "=== YOUR TASK ==="
LAST_WORD = ("Now answer with the JSON. Each description is two to four sentences, at most 90 words, and holds only what is seen in that cut. "
             "Do not quote or explain the rules.")
# for a cloud model, which reads the whole director skill and holds a longer answer together. Read only by the drawer's
# clip passes, which write H3's whole prompt; Edit the shot's passes write fields, and ask for no framing, lens or camera
# in a description (shotwords.LAST_WORD_FIELDS). Decision 8: one camera move for the whole clip (craft.ONE_MOVE).
LAST_WORD_RICH = ("Now answer with the JSON. Each description is four to seven sentences, at most 170 words, and holds only what is seen in that cut: the framing and lens, "
                  f"the camera ({CR.ONE_MOVE}: in the cut where it happens, with where it starts, where it ends and how fast; every other cut holds a static shot), "
                  "the light (source, direction, quality, colour), what is in the air, where each "
                  "person is and what they do, and one small true motion. Do not quote or explain the rules.")
RICH_SENTENCES = 8
_TALK = re.compile(r"\b(the plan|style profile|the app\b|the rules|handbook|in every cut|unless something in the story|soundscape|non-diegetic|as required|if visible|if appropriate)", re.I)
ANCHOR = "The shot begins from <Picture 1>, keeping who and what it shows, where they stand and its light."
ALIGN_PICTURES = "How the reference pictures align with the target video"  # how MiniMax's alignment line for more than one picture begins (its own prompt format)
_NAMES_FIELD = re.compile(r"overall_soundscape|non_diegetic_music|integrated_multimodal_description|subject_definitions|retention_analysis|detailed_description", re.I)
LOOK_BY_APP = ("The app opens the first cut with the style's own opening line, so do not write a sentence that only states the look. Begin every description with the framing.")
LOOK_BY_YOU = "The first description opens with one sentence that states the look of the style profile, then the frame."
STEPS = ("style", "direct")  # the two passes: Refine in the style; Direct the shot
JOB = {"style": "Rewrite the visual wording so the shot reads clearly and fully in the one style of the reference.",
       "direct": ("Direct the shot as a film director would. Keep what happens and keep the look. Say what is still left to chance: where things stand in depth, "
                  "the camera's one move with its amplitude and speed, the light, what is in the air, the small true motions, the sound.")}
KEEP_LOOK = {"style": "Keep the look to the one style of the reference. Where the present prompt names another look, the style replaces it.",
             "direct": "The look is already set and the app writes it. Change nothing about the medium or the style."}
WHO_BY_APP = ("The app writes each character's locked look into the first cut itself. Call characters by their names; do not describe their face, hair or clothes, "
              "and give them only the place and pose the plan gives.")
WHO_BY_YOU = "Each named character is described once, in the first description, with their locked look exactly as the plan gives it."
TEXT_MAX = 8000
# The tiniest detail (the filmmaker, 2026-11-20, after The Red Kite: docs/RED_KITE_LESSONS.md). The order a cut is told in, each
# point taken only from the plan or the present prompt; the app's own detail sentences (detail.sentences) are kept from
# the model and put back word for word.
DETAIL = ("Describe each cut to the tiniest detail the plan gives, in this order: where each person is in the place and in the frame, and their pose; what is "
          "between the camera and each person (what passes in front of whom); which way each person faces and how the camera sees them; what each hand holds "
          "and how that thing looks; each thing's look and its state; each movement with its direction relative to the camera (toward it, away from it, frame "
          "left, frame right); the events in order, keeping every \"At about N seconds\" as it is; the camera last. Take each detail from the plan or the present "
          "prompt; where neither says it, leave it unsaid. Never name another shot: the clip is made from its own words alone.")
TIMES = re.compile(r"\b[Aa]t about \d+(?:\.\d+)? seconds?\b")
FORMS = ("fields", "plain")  # the two forms a clip's prompt is written in: MiniMax H3's fields, or plain paragraphs
FORM_WORD = {"fields": "in MiniMax H3's fields", "plain": "in plain paragraphs"}
FORM_ONLY = {"opening": "This clip opens on a frame and is written in plain paragraphs only.",
             "first_frame": "This clip is written in MiniMax H3's fields only: the Studio has no plain form for a clip from a first frame.",
             "carry": "This clip is written in MiniMax H3's fields only: the Studio has no plain form for a clip that carries on."}

_FIELD = re.compile(r"^(" + "|".join(ALL_FIELDS) + r"):[ \t]*", re.M)
_SHOT = re.compile(r"\[Shot (\d+)\]")
_STAMP = re.compile(r"^At (\d\d):(\d\d\.\d{3}),? the camera cuts to\s*", re.I)
_ANY_STAMP = re.compile(r"\b\d\d:\d\d\.\d{3}\b")
_SAID = re.compile(r"(?:^|(?<=[.!?>] ))([^.!?<>]*<d>.*?</d>(?: while everyone on screen keeps their lips completely closed\.)?)", re.S)
_KEEP = re.compile(r"(?:^|(?<=[.!?>] ))([^.!?<>]*\bshown with dignity\b[^.!?<>]*\.)")
_RANGE = re.compile(r"\[\s*\d+(?:\.\d+)?\s*s?\s*[-\u2013\u2014]\s*\d+(?:\.\d+)?\s*s?\s*\]|\bfrom \d+(?:\.\d+)?\s*(?:s|sec|seconds)? to \d+(?:\.\d+)?\s*(?:s|sec|seconds)\b"
                    r"|\d\d:\d\d(?:\.\d+)?\s*[-\u2013\u2014]\s*\d\d:\d\d", re.I)
_PICTURE = re.compile(r"<?Picture \d+>?")
_PICTURE_N = re.compile(r"<?Picture (\d+)>?")
_SUBJECT = re.compile(r"<Subject \d+>")
PICTURES = {"t2v": 0, "i2v": 1, "fl2va": 2}  # how many pictures a clip of this mode is given; reference mode names its own
_IN_FRAME = re.compile(r"\bis clearly in the frame\b")
# The sentences of a still that the app writes by rule, found necessary on real pictures (2026-11-16): what fills a close
# frame (compile.fills), the place given in words behind a close subject, the ground of a blocked close frame, and a
# figure too small to carry as a picture. A style or a direction pass leaves them as they are.
_BY_RULE = re.compile(r"^(?:" + re.escape(CP.PLACE_IN_WORDS) + r"|The ground, and what is behind out of focus, belong to this place:|" + re.escape(CP.MACRO) + r"$"
                      r"|The subject fills most of the frame\.$|.+ (?:is|are) seen from the (?:waist|chest) up: .+ the bottom edge of the frame\.$"
                      r"|Only .+ fill the frame; the face and the rest of .+ are outside the frame\.$|The face of .+ fills the frame: only the head and shoulders are in view\.$)"
                      r"|\bis very small in this frame\b")
# Words in quotation marks after a verb of speech are a spoken line: H3 voices them, and a line the script does not have
# is not the model's to add. Quotation marks alone are left: they are also how words on a sign are written.
_QUOTED = re.compile("\"[^\"]*\"|\u201c[^\u201d]*\u201d|\u00ab[^\u00bb]*\u00bb|\u2018[^\u2019]*\u2019(?![A-Za-z])|(?<![A-Za-z])'(?:[^']|(?<=[A-Za-z])'(?=[A-Za-z]))*'(?![A-Za-z])")
_SENTENCE_END = re.compile("(?<=[.!?])\\s+|(?<=\x00[\"'\u201d\u2019\u00bb])\\s+(?=[A-Z])")
_SPEECH = re.compile(r"\b(?:says?|said|saying|whispers?|whispered|whispering|calls?|called|calling|shouts?|shouted|shouting|answers?|answered|answering|asks?|asked|asking"
                     r"|repl(?:y|ies|ied|ying)|murmurs?|murmured|murmuring|cr(?:y|ies|ied|ying)|yells?|yelled|yelling)\b"
                     "(?:[^\"'\u201c\u201d\u2018\u2019\u00ab.!?]|(?<=[A-Za-z])['\u2019](?=[A-Za-z])){0,80}?(?:[\"\u201c\u00ab\u2018]|(?<![A-Za-z])')\\s*\\w", re.I)


class Invalid(ValueError):
    """The AI's answer (the local one, or a cloud model) broke a rule; nothing was changed."""


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def _sha(text):
    return hashlib.sha256(" ".join(str(text or "").split()).encode("utf-8")).hexdigest()[:16]


def _sentence(s):
    s = " ".join(str(s or "").split())
    return s if not s or s[-1] in ".!?" else s + "."


def _sentences(text):
    """A text as sentences, with words in quotation marks kept in the sentence they are said in."""
    text = " ".join(str(text or "").split())
    masked = _QUOTED.sub(lambda m: re.sub(r"[.!?]", "\x00", m.group(0)), text)  # same length: a full stop inside quotes ends no sentence
    out, at = [], 0
    for m in _SENTENCE_END.finditer(masked):
        out.append(text[at:m.start()])
        at = m.end()
    out.append(text[at:])
    return [s for s in out if s.strip()]


# ---------------------------------------------------------------- reading a prompt in H3's field form
def said_sentences(p, shot_id, form=None):
    """Every spoken and narration sentence of this shot's clip exactly as the app writes it (compile.clip_prompt): who
    says it, in what voice, the speaker id and the words. parse() and check() are given these, so a voice card or a
    name with a full stop in it ("about six. High and quick", "Dr. Rao") is kept whole. Only sentences that really
    are in the built prompt are returned; [] for a shot with no words. `form` ("fields" or "plain"): as the app builds
    that form (the two put the speaker id and the voice in a different order); None: the form the film is set to."""
    try:
        sh = p["shots"][shot_id]
        built = build(p, shot_id, form)
    except (KeyError, ValueError, TypeError):
        return []
    given = built.get("said")  # when compile.clip_prompt lists its own spoken sentences (per cut), those are used
    if given:
        return list(dict.fromkeys(str(s) for cut in given for s in ([cut] if isinstance(cut, str) else cut or []) if str(s).strip()))
    ids, out = CP.speakers(p), []
    speaking = [m.group(1) for m in (re.match(r"^(.+?) speaks(?:, (.+))?$", " ".join(str(c.get("action") or "").split()).rstrip(".")) for c in sh.get("cuts") or []) if m]
    for l in sh.get("lines") or []:
        how = f", {l['delivery']}" if l.get("delivery") else ""
        for who in ([l["speaker"]] if l.get("speaker") else speaking + ["Voice"]):
            out.append(f"{who}{CP._voice(p, who)} ({ids.get(who, 'S1')}) says{how}: <d>[English] {CP._spoken(l.get('text') or '')}</d>")
    for n in sh.get("narration") or []:
        out.append(f"A narrator{CP._voice(p, CP.NARRATOR) or ' with a calm, warm voice'} ({ids.get(CP.NARRATOR, 'S1')}) says in an off-screen voiceover: "
                   f"<d>[English] {CP._spoken(n)}</d> while everyone on screen keeps their lips completely closed.")
    return [s for s in dict.fromkeys(out) if s in built["text"]]


def _spoken_in(seg, known):
    """The spoken sentences of one cut -> (the cut with them blanked out, the sentences in order).
    `known` are the sentences as the app built them: each is taken whole. What is left is read by pattern, for a prompt
    edited by hand. A sentence the pattern clipped at a full stop inside the speaker's name or voice (a prompt accepted
    before the app knew its own sentences) is mended: the built sentence it is the end of takes its place."""
    rest, hits = seg, []
    for s in sorted(set(known or ()), key=len, reverse=True):
        i = rest.find(s)
        while i >= 0:
            hits.append((i, s))
            rest = rest[:i] + " " * len(s) + rest[i + len(s):]
            i = rest.find(s, i + len(s))
    whole = {s for _, s in hits}
    for m in list(_SAID.finditer(rest)):
        s = m.group(1).strip()
        full = next((k for k in known or () if k not in whole and k != s and k.endswith(s)), None)
        if full:
            whole.add(full)
        hits.append((m.start(1), full or s))
        rest = rest[:m.start(1)] + " " * len(m.group(1)) + rest[m.end(1):]
    return rest, [s for _, s in sorted(hits, key=lambda h: h[0])]


def parse(text, said=None):
    """-> {head, fields {name: value}, desc_field, shots [{n, stamp, seconds, body, said [..], keep [..]}]}.
    `head` is what stands before the first field (the alignment line). Raises ValueError when there are no fields.
    `said` (said_sentences): the spoken sentences as the app built them, kept whole wherever they stand."""
    text = str(text or "").strip()
    hits = list(_FIELD.finditer(text))
    if not hits:
        raise ValueError("This prompt is not in H3's field form (integrated_multimodal_description: ...). Go back to the built prompt first.")
    fields = {}
    for i, m in enumerate(hits):
        fields[m.group(1)] = text[m.end():hits[i + 1].start() if i + 1 < len(hits) else len(text)].strip()
    desc_field = "detailed_description" if "detailed_description" in fields else "integrated_multimodal_description"
    desc = fields.get(desc_field, "")
    marks = list(_SHOT.finditer(desc))
    segs = [(int(m.group(1)), desc[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(desc)].strip()) for i, m in enumerate(marks)] or [(1, desc)]
    shots = []
    for n, seg in segs:
        st = _STAMP.match(seg)
        rest, spoken = _spoken_in(seg, said)
        keep = [m.group(1).strip() for m in _KEEP.finditer(rest)]
        body = rest[st.end():] if st else rest
        for s in keep:
            body = body.replace(s, " ")
        shots.append({"n": n, "stamp": f"{st.group(1)}:{st.group(2)}" if st else None, "seconds": (int(st.group(1)) * 60 + float(st.group(2))) if st else 0.0,
                      "body": " ".join(body.split()), "said": spoken, "keep": keep})
    return {"head": text[:hits[0].start()].strip(), "fields": fields, "desc_field": desc_field, "shots": shots}


def check(text, mode, seconds=None, original=None, said=None):
    """What is wrong with a prompt as an H3 prompt in this mode: [] when nothing is. With `original`, also what was lost
    from it; with `said` (said_sentences), each spoken sentence is compared whole: who says it and in what voice, not only the words."""
    out = []
    try:
        pr = parse(text)
    except ValueError as e:
        return [str(e)]
    want = FIELDS[mode]
    have = [f for f in pr["fields"]]
    for f in want:
        if not pr["fields"].get(f, "").strip():
            out.append(f"the field {f} is missing or empty")
    if [f for f in have if f in want] != [f for f in want if f in have]:
        out.append("the fields are out of H3's order: " + ", ".join(want))
    extra = [f for f in have if f not in want]
    if extra:
        out.append(f"{', '.join(extra)} {'is' if len(extra) == 1 else 'are'} not a field of this mode")
    if pr["desc_field"] != ("detailed_description" if mode == "ref2va" else "integrated_multimodal_description"):
        out.append("the shots are in the wrong field for this mode")
    if [s["n"] for s in pr["shots"]] != list(range(1, len(pr["shots"]) + 1)):
        out.append("the shots are not numbered [Shot 1], [Shot 2], ... in order")
    last = 0.0
    for s in pr["shots"][1:]:
        if not s["stamp"]:
            out.append(f"[Shot {s['n']}] has no cut time: write it as \"At 00:05.000, the camera cuts to ...\"")
            continue
        if s["seconds"] <= last:
            out.append(f"the cut time of [Shot {s['n']}] ({s['stamp']}) is not later than the cut before it")
        if seconds and s["seconds"] >= float(seconds):
            out.append(f"the cut time of [Shot {s['n']}] ({s['stamp']}) is after the clip ends ({float(seconds):.1f} s)")
        last = s["seconds"]
    if _RANGE.search(pr["fields"].get(pr["desc_field"], "")):
        out.append("a cut is timed as a range; H3 takes one point in time for each cut")
    if original:
        try:
            was = parse(original, said=said)
        except ValueError:
            was = None
        if was:
            if len(was["shots"]) != len(pr["shots"]) or [s["stamp"] for s in was["shots"]] != [s["stamp"] for s in pr["shots"]]:
                out.append("the cuts or their times differ from the prompt this came from")
            for s in was["shots"]:
                for sentence in s["said"]:
                    lines = re.findall(r"<d>.*?</d>", sentence, re.S)
                    gone = [line for line in lines if line not in text]
                    for line in gone:
                        out.append(f"a spoken line was lost or changed: {line[:60]}")
                    if not gone and sentence not in text:  # the words are there; who says them, or in what voice, is not as the app wrote it
                        out.append(f"the words before a spoken line (who says it, and in what voice) were lost or changed: {sentence.split('<d>')[0].strip()[:80]}")
    return out


# ---------------------------------------------------------------- what the local AI is asked
SYSTEM = """You refine prompts for MiniMax H3, a model that makes a film clip together with its sound. You are given one shot: its plan, its present prompt and what the director wants. @@JOB@@

You change wording only. Who is in the shot, what they do, the place, the order and number of the cuts, and every spoken word are fixed by the plan. The app adds the cut numbers, the cut times and the spoken lines itself: leave them out.

Answer with JSON only, in the shape you are given. Rules for what you write:
- "shots": one entry for every cut of the plan, in the same order, with the same numbers.
- Each "description" is one to four sentences in the present tense: the framing and what is seen, the action, the camera (use the plan's camera words), then the light. It contains only what is seen.
- @@LOOK@@
- For every cut after the first, the description begins with the framing as a noun phrase, such as "a medium close-up of Mira, who looks down at the boat".
- @@WHO@@
- Say what is there. Describe an empty place as a pure environment plate with the whole frame given to the setting.
- @@DETAIL@@
- The plan's PLACE and LIGHT say what the place and the light are; the style says how they are drawn or photographed. Where the style's example light or place differs from the plan's, the plan's stands.
- Add nothing to the story: no action, event, person, animal or object that the plan does not give, and nothing that happens after the cut ends.
- A description holds only what is seen in that cut. The sound goes in its own two answers below and is never named inside a description.
- "overall_soundscape": the sounds of the place and of the action only, each from a source the plan or the place has. "non_diegetic_music": a short score note (instruments, tempo, feeling), or N/A.
- @@KEEPLOOK@@"""

SYSTEM_REF = """
- "subject_definitions": one line for each named character, object or place, as "<Subject 1> is the girl in <Picture 2>, " followed by the locked look from the plan. Number the pictures in the order the plan lists them.
- "summary": begins with "[reference generation]", then one or two sentences on what happens in the clip and which picture gives what.
- "retention_analysis": one line for each subject, as "<Subject 1> (appears in [Shot 1], [Shot 2]): fully_preserved - " followed by what stays exactly as defined (face, costume, the place's layout and light). No speaker ids here.
- In the descriptions, name each subject by its label (<Subject 1>) and restate its locked look where it first appears."""

# A clip the Studio makes from reference pictures (compile.clip_prompt with refs): the app writes the three reference
# fields and the sentence of who is in the frame, and keeps them; the AI writes the visual wording of the cuts only.
SYSTEM_REF_APP = """
- The app writes subject_definitions, summary and retention_analysis itself, and the sentence that says who is in the frame. Call each character and thing by its name."""
APP_REF_FIELDS = ("subject_definitions", "summary", "retention_analysis")

SYSTEM_IMAGE = """You refine a prompt for a still-picture model. You are given the wording that may change, the sentences the app keeps as they are, and what the director wants. @@JOB@@

Answer with JSON only: {"description": "..."}. Rules:
- One to five sentences in the present tense. Keep what is in the picture, its framing, pose, view and background exactly as the present wording gives them; change the look and add what the style needs.
- A still has no camera move: give the framing and the angle only.
- @@LOOK@@
- Say what is there. Describe an empty place as a pure environment plate with the whole frame given to the setting.
- Do not repeat the kept sentences, and do not mention pictures by number.
- @@KEEPLOOK@@"""


def clip_kind(p, shot_id):
    """How compile.clip_prompt builds this shot's clip: "carry", "opening" (references, opening on the still or on the
    shot before's last frame), "reference" or "first_frame"."""
    if CUT.carry_plan(p, shot_id):
        return "carry"
    if LK.opens_on_still(p, shot_id) or LK.opens_on_prev(p, shot_id):
        return "opening"
    return "reference" if LK.from_refs(p, shot_id) else "first_frame"


def forms(p, shot_id):
    """The forms this clip's prompt can be written in (compile builds each): both for a reference clip, plain paragraphs
    only for one that opens on a frame, MiniMax H3's fields only for a clip from a first frame or one that carries on."""
    return {"reference": FORMS, "opening": ("plain",)}.get(clip_kind(p, shot_id), ("fields",))


def form_of(text):
    """The form a prompt is in: "fields" when it has MiniMax H3's field names, else "plain"."""
    return "fields" if _FIELD.search(str(text or "")) else "plain"


def form_default(p, shot_id):
    """The form the Prompter's tick starts at: for a reference clip the film's setting (MiniMax sections = the fields),
    for any other clip the one form it has."""
    have = forms(p, shot_id)
    if len(have) > 1:
        return "fields" if PR.ref_form(p) == "sections" else "plain"
    return have[0]


def build(p, shot_id, form=None):
    """compile.clip_prompt of this shot in a Prompter form ("fields" or "plain"; None: the form the film is set to). Only a
    reference clip has two; for any other clip the form is its own. One function, so every reader builds the same text."""
    compile_form = None
    if form in FORMS and forms(p, shot_id) == FORMS:
        compile_form = "sections" if form == "fields" else "plain"
    return CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id), form=compile_form)


def built_text(p, shot_id, form=None):
    """The prompt the app builds for this clip in that form."""
    return build(p, shot_id, form)["text"]


def detect(p, kind, target_id):
    """The mode the Studio will run this as: a still picture, a clip from a first frame, or a clip that carries on (no first frame)."""
    if kind != "clip":
        return "image"
    if CUT.carry_plan(p, target_id):
        return "t2v"
    return "ref2va" if LK.from_refs(p, target_id) or LK.opens_on_still(p, target_id) or LK.opens_on_prev(p, target_id) else "i2v"


def retimer(p, shot_id):
    """(cut index, new wording) -> the wording with its beat times set by the app, as compile sets them for the built
    prompt (pace.timed over the time each cut's spoken lines leave): an AI's own times are taken out first. None when the
    shot cannot be read (the wording is then kept as written)."""
    try:
        sh = p["shots"][shot_id]
        carry = CUT.carry_plan(p, shot_id)
        built = CP.clip_prompt(p, shot_id, carry=carry)
    except (KeyError, ValueError, TypeError):
        return None
    cuts = sh.get("cuts") or []
    dur = float(built.get("seconds") or sh.get("length_s") or 0)
    names = {w for it in p["library"].values() for w in str(it.get("name") or "").split()}
    said = built.get("said") or []

    def f(i, words):
        if not cuts or i >= len(cuts) or not dur:
            return words
        t0 = float(cuts[i].get("start") or 0) if i else 0.0
        t1 = min(dur, float(cuts[i + 1].get("start") or dur)) if i + 1 < len(cuts) else dur
        speech = PC._speech_s(sh, on_screen=True) if len(cuts) == 1 else PC.speech_in(said[i] if i < len(said) else [])
        ms = cuts[i].get("moments") or []
        if ms:
            return _keep_moments(PC.strip_times(words).rstrip("."), ms, float(carry["frames"]) / CP.FPS if carry else 0.0, names)
        out = PC.timed(PC.strip_times(words).rstrip("."), t0, t1, names, speech_s=speech)
        return out if out.endswith((".", "!", "?")) else out + "."
    return f


def _keep_moments(text, moments, lead, names):
    """A cut's new wording with each of its moments at the owner's time again: the moment's words are found by their
    first words and given "At about N seconds, "; a moment the AI left out is said as the app writes it."""
    out = text
    for m in moments:
        words = " ".join(str(m.get("action") or "").split()).rstrip(".")
        key = " ".join(words.split()[:3]).lower()
        at = PC._at(CP.moment_time(m.get("at") or 0, lead))
        k = out.lower().find(key) if key else -1
        if k < 0:
            out = out.rstrip(". ") + f". {at[0].upper() + at[1:]}, {CP._lower_first(words, names)}"
            continue
        start = out[:k].rstrip()
        lead_in = (at[0].upper() + at[1:]) if (not start or start.endswith((".", "!", "?"))) else at
        out = out[:k] + f"{lead_in}, " + CP._lower_first(out[k:], names)
    return out if out.endswith((".", "!", "?")) else out + "."


def shot_plan(p, shot_id):
    """The shot as the plan has it, for the local AI and for the panel."""
    sh = p["shots"][shot_id]
    sc = PR.get_scene(p, sh["scene"])
    text = p.get("text") or {}
    ids = CP.speakers(p)
    uses = [u for u in sh.get("uses") or [] if u.get("item") in p["library"]]
    cuts = sh.get("cuts") or [{"start": 0, "size": "MS", "camera": "static", "action": sh.get("action") or sh.get("title") or ""}]
    return {"shot": shot_id, "seconds": float(sh.get("length_s") or 0),
            "opens": " ".join(str(sh.get("opens") or "").split()).rstrip("."),  # how the shot opens, when the plan says: what its still shows
            "cuts": [{"n": i + 1, "at_s": float(c.get("start") or 0), "size": CP.SIZE_PHRASE.get(CP.LN.size_of(c), "a shot"), "size_key": CP.LN.size_of(c), "camera": str(c.get("camera") or "static"),
                      "angle": CP.angle_of(c),  # the plan's camera angle, when it is not eye level
                      # the plan's own lens when it has one; else the lens and aperture this framing usually takes (the director skill's rule)
                      "lens": str(c.get("lens") or "") or (lambda L: f"{L[0]} at {L[1]} ({L[2]})" if L else "")(CR.lens_for(CP.LN.size_of(c))),
                      "subject": str(c.get("subject") or ""), "action": " ".join(str(c.get("action") or "").split())} for i, c in enumerate(cuts)],
            "aspect": str(p.get("aspect") or "16:9"),
            "dialogue": [{"speaker": l.get("speaker"), "id": ids.get(l.get("speaker"), ""), "delivery": l.get("delivery") or "", "text": l.get("text")} for l in sh.get("lines") or []],
            "narration": list(sh.get("narration") or []),
            "characters": [{"name": p["library"][u["item"]]["name"], "look": PR.full_text(p, u["item"]),
                            "starts": next((" ".join(str(c.get("action") or "").split()).rstrip(".") for c in cuts
                                            if (re.search(r"\b" + re.escape(p["library"][u["item"]]["name"]) + r"\b", str(c.get("action") or ""), re.I)
                                                or str(c.get("subject") or "").strip().lower() == p["library"][u["item"]]["name"].strip().lower())  # "She sets the boat ...": the cut is about her
                                            and str(c.get("action") or "").strip() and not re.match(r"^.+? speaks(, .+)?$", str(c.get("action") or ""))), "")}
                           for u in uses if u.get("role") == "person"],
            "place": (text.get("places") or {}).get(sc.get("place")) or "", "light": (text.get("lights") or {}).get(sc.get("light")) or "",
            "references": [{"role": u.get("role"), "name": LK._name(p, u["item"]), "job": u.get("job") or ""} for u in uses],
            "sound": sh.get("sound") or "", "music": sh.get("music") or ""}


def _schema(mode, n, own=False):
    if mode == "image":
        return {"type": "object", "properties": {"description": {"type": "string", "maxLength": DESC_MAX + 200}}, "required": ["description"]}
    props = {"shots": {"type": "array", "minItems": n, "maxItems": n, "items": {"type": "object", "properties": {"n": {"type": "integer"}, "description": {"type": "string", "maxLength": DESC_MAX}},
                                                                             "required": ["n", "description"]}},
             "overall_soundscape": {"type": "string", "maxLength": SOUND_MAX}, "non_diegetic_music": {"type": "string", "maxLength": MUSIC_MAX}}
    if mode == "ref2va" and not own:
        props.update({k: {"type": "string", "maxLength": REF_MAX} for k in ("subject_definitions", "summary", "retention_analysis")})
    return {"type": "object", "properties": props, "required": list(props)}


def _plan_words(plan, photo=True, first_only=False, looks=True):
    """`first_only`: a still shows the first cut alone. `looks` False: the app writes the locked looks itself, so they are not shown."""
    out = [f"SHOT {plan['shot']}, {plan['seconds']:g} seconds. The film's frame is {plan.get('aspect') or '16:9'}."]
    for c in plan["cuts"][:1 if first_only else None]:
        # a still shows the shot's first moment: how it opens, when the plan says so, in place of the first cut's action (which is the clip's motion)
        action = plan.get("opens") if first_only and plan.get("opens") else c["action"]
        out.append(f"CUT {c['n']} (at {c['at_s']:g} s): {c['size']}" + (f" of {c['subject']}" if c["subject"] else "") + (f"; angle: {c['angle']}" if c.get("angle") else "")
                   + f"; camera: {c['camera']}" + (f"; lens: {c['lens']}" if c["lens"] and photo else "") + (f"; action: {action}" if action else ""))
    for ch in plan["characters"]:
        where = f" When the shot starts: {ch['starts']}." if ch.get("starts") else ""
        out.append((f"CHARACTER {ch['name']}, locked look: {ch['look'] or 'as in the reference picture'}." if looks
                    else f"CHARACTER {ch['name']} (the app writes the locked look: use the name only).") + where)
    if plan["place"]:
        out.append(f"PLACE: {plan['place']}")
    if plan["light"]:
        out.append(f"LIGHT: {plan['light']}")
    if plan["references"]:
        out.append("REFERENCE PICTURES: " + "; ".join(f"{r['name']} ({r['role']})" for r in plan["references"]))
    if first_only:
        return "\n".join(out)
    for l in plan["dialogue"]:
        out.append(f"SPOKEN (kept by the app, do not write it): {l['speaker']}: {l['text']}")
    for n in plan["narration"]:
        out.append(f"NARRATION (kept by the app, do not write it): {n}")
    if plan["sound"]:
        out.append(f"SOUND IN THE PLAN: {plan['sound']}")
    return "\n".join(out)


def detail_in(p, shot_id, body):
    """The app's detail sentences (detail.sentences) exactly as they stand in this cut's words: in a clip from reference
    pictures a picture's label may follow a noun ("the wooden thread spool (<Subject 5>)")."""
    out = []
    for x in DT.sentences(p, shot_id):
        rx = "".join(r"(?: \(<Subject \d+>\))?" + re.escape(ch) if ch in " ,:;." else re.escape(ch) for ch in x)
        m = re.search(rx, body)
        if m:
            out.append(m.group(0))
    return out


def request(p, kind, target_id, prompt, style, variant, mode, want, guidance, handbook="", step="style", known=(), rich=False, said=None, keep=None, look=None, local=True):
    """-> (system, user, schema, parsed). What one pass sends to the local AI. Builds text only.
    `said` (a clip): the spoken sentences as the app built them (said_sentences); `keep` (a still): more sentences to
    leave word for word, beside the ones parse_image knows. `local` False: a cloud model, sent the director skill, so the
    craft brief leaves out D3 (the local AI's digest).

    Two passes, each with a short prompt of its own (a small model loses the thread when it is given everything at once):
      "style"   puts the shot into the chosen style: the Promptor's handbook, the shared rules and the one style;
      "direct"  keeps the look and directs the shot: the director's craft (the filmmaker's skill), in more depth.
    `known` is [(a look sentence, drawn or None)]: the opening lines of the styles, so one that is already in the prompt
    is recognised, kept out of what the model sees, and put back by the app.
    `look` (Direct the shot on a shot's clip or still): the film's look, which every built prompt states (film_look). It is
    the look the pass keeps, whatever look the wording in the box was written in (plan section 25, step 3)."""
    if step not in STEPS:
        raise ValueError("choose Refine in the style, or Direct the shot")
    if step == "style" and not style:
        raise ValueError("choose a style first")
    want = " ".join(str(want or "").split())[:400]
    aspect = str(p.get("aspect") or "16:9")
    old_look = _sentence((p.get("text") or {}).get("style"))
    looks = {k: d for k, d in ([(old_look, None)] + list(known)) if k}
    job = {"@@JOB@@": JOB[step], "@@KEEPLOOK@@": KEEP_LOOK[step]}

    def fill(text, extra):
        for k, v in {**job, **extra}.items():
            text = text.replace(k, v)
        return text

    def settle(found):
        """The opening line the app will write, and whether the medium is photographic."""
        if step == "style":
            return style.get("medium_line") or "", CR.photographic(style)
        if look:  # one look per film: the film's, the one H3 is told
            drawn = looks.get(look)
            return look, not (CR.drawn_text(look) if drawn is None else drawn)
        medium = found[0] if found else ((style or {}).get("medium_line") or "")
        drawn = looks.get(medium) if found else None
        if drawn is None:
            drawn = CR.drawn_text(medium) if found else (bool(style.get("drawn")) if style else False)
        return medium, not drawn

    if kind == "clip":
        if mode not in MODES:
            raise ValueError("choose T2V, I2V, FL2VA or Ref2VA")
        pr = parse(prompt, said=said)
        plan = shot_plan(p, target_id)
        body0 = pr["shots"][0]["body"]
        pr["look"] = ""
        # who is in the first frame, with their locked looks, exactly as the app wrote it: built in one place (compile.frame_line),
        # so a shot whose first frame leaves someone out is found too
        lines = [CP.frame_line(p, target_id, carry=c) for c in (False, True)]
        # a clip from reference pictures as the app built it: its three reference fields and its frame sentence are the app's
        pr["own"] = mode == "ref2va" and all(pr["fields"].get(f, "").strip() for f in APP_REF_FIELDS) and LK.from_refs(p, target_id)
        labels = {r["item"]: f"<Subject {r['k']}>" for r in CP.ref_plan(p, target_id)["inputs"]} if pr["own"] else None
        if labels:
            lines.append(CP.ref_frame_line(p, target_id, labels))
        for line in lines:
            if line and line in body0:
                pr["look"] = line
        # and the fixed sentence that brings in someone who is not in the first frame ("Amma comes into view: ..."), cut by cut
        enters = CP.enter_lines(p, target_id, labels)
        for i, s in enumerate(pr["shots"]):
            s["enter"] = [x for x in enters.get(i, []) if x in s["body"]]
        found = [k for k in looks if k in body0]
        pr["medium"], pr["photo"] = settle(found)
        pr["pace"] = next((x for x in PC.PACE_SENTENCES if x in body0), "")  # the app's pace sentence (pace.sentence): kept, word for word
        pr["detail"] = detail_in(p, target_id, body0)  # the app's detail sentences (hands, depth, looks): kept, word for word
        for s in pr["shots"]:
            shown = s["body"]
            for gone in [pr["look"], ANCHOR, pr["pace"]] + found + s["enter"] + (pr["detail"] if s is pr["shots"][0] else []):  # what the app writes itself is not shown to the model, and is put back once
                if gone:
                    shown = shown.replace(gone, " ")
            s["shown"] = " ".join(shown.split())
        by_app = (bool(pr["look"]) or (not any(lines) and any(s["enter"] for s in pr["shots"]))) and (mode != "ref2va" or pr["own"])
        rules = fill(SYSTEM, {"@@LOOK@@": LOOK_BY_APP if (pr["medium"] or step == "direct") else LOOK_BY_YOU, "@@WHO@@": WHO_BY_APP if by_app else WHO_BY_YOU, "@@DETAIL@@": DETAIL}) + (
            (SYSTEM_REF_APP if pr["own"] else SYSTEM_REF) if mode == "ref2va" else "")
        # the reference first, the task last: a small model follows what it read last, and quoted the rules back when the task came first
        if step == "style":
            ref = [handbook, guidance, STY.prompt_text(style, variant, "style_addon")]
        else:
            ref = [CR.brief(mode, aspect=aspect, photo=pr["photo"], carried=bool(CUT.carry_plan(p, target_id)), deep=True, local=local),
                   f"THE LOOK, already set (the app writes it; keep to it): {pr['medium']}" if pr["medium"] else ""]
        system = "\n\n".join(x for x in [REFERENCE] + ref + [TASK + "\n" + rules] if x)
        user = "\n\n".join([f"MODE: {mode.upper()} ({MODE_WORD[mode]}). The clip has {len(pr['shots'])} cut{'s' if len(pr['shots']) != 1 else ''}.",
                            _plan_words(plan, pr["photo"] and step == "direct", looks=not by_app),
                            "PRESENT PROMPT, cut by cut:\n" + "\n".join(f"{s['n']}. {s['shown']}" for s in pr["shots"]),
                            *(["DETAIL THE APP WRITES INTO CUT 1 ITSELF, word for word (do not repeat it, and keep to it):\n" + "\n".join(pr["detail"])] if pr["detail"] else []),
                            f"PRESENT SOUND: {pr['fields'].get('overall_soundscape', '')}\nPRESENT MUSIC: {pr['fields'].get('non_diegetic_music', '')}",
                            f"WHAT THE DIRECTOR WANTS: {want or ('the same shot, in this style' if step == 'style' else 'the same shot, directed with care')}", LAST_WORD_RICH if rich else LAST_WORD])
        if step == "direct":
            system += "\n" + FD.guidance("direct", p["shots"][target_id].get("action") or "")
            user = "\n\n".join(filter(None, (FD.direct_context(p, target_id), user)))
        return system, user, _schema(mode, len(pr["shots"]), pr["own"]), pr
    pr = parse_image(prompt, keep=keep)
    found = [k for k in looks if k in pr["free"] + pr["front"]]  # a look the app wrote in an earlier pass sits among the kept sentences
    pr["front"] = [s for s in pr["front"] if s not in looks]
    if any(s not in looks for s in pr["free"]):
        pr["free"] = [s for s in pr["free"] if s not in looks]
    pr["medium"], pr["photo"] = settle(found)
    rules = fill(SYSTEM_IMAGE, {"@@LOOK@@": LOOK_BY_APP if (pr["medium"] or step == "direct") else LOOK_BY_YOU})
    if step == "style":
        ref = [STY.prompt_text(style, variant, "still_image_preamble") or STY.prompt_text(style, variant, "style_addon")]
    else:
        ref = [CR.brief("image", aspect=aspect, photo=pr["photo"], deep=True), f"THE LOOK, already set (the app writes it; keep to it): {pr['medium']}" if pr["medium"] else ""]
    system = "\n\n".join(x for x in [REFERENCE] + ref + [TASK + "\n" + rules] if x)
    plan = _plan_words(shot_plan(p, target_id), pr["photo"] and step == "direct", first_only=True) if kind == "still" else f"LIBRARY PICTURE: {LK._name(p, target_id)} ({p['library'][target_id]['kind']})"
    user = "\n\n".join([plan, "SENTENCES THE APP KEEPS (do not repeat them):\n" + ("\n".join(pr["front"] + pr["tail"]) or "none"),
                        "WORDING YOU MAY CHANGE:\n" + " ".join(pr["free"]),
                        f"WHAT THE DIRECTOR WANTS: {want or ('the same picture, in this style' if step == 'style' else 'the same picture, directed with care')}",
                        ("Now answer with the JSON. The description is three to seven sentences, at most 170 words, and holds only what is seen: the framing and lens, the light, the air, "
                         "where each person is and what they do. Do not quote or explain the rules.") if rich else
                        "Now answer with the JSON. The description is one to five sentences, at most 110 words, and holds only what is seen. Do not quote or explain the rules."])
    if step == "direct":
        system += "\n" + FD.guidance("image")
    return system, user, _schema("image", 1), pr


# ---------------------------------------------------------------- stills
def parse_image(prompt, keep=None):
    """A picture prompt as sentences: `front` and `tail` are kept as they are (they say what each input picture is for,
    who must be in the frame, and what the app wrote by rule for a close or blocked frame: see _BY_RULE); `free` is the
    wording a style may change. `keep`: more sentences to leave as they are, word for word.
    The kept sentences of `tail` are written back after the new description, in the order they had."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(str(prompt or "").split())) if s.strip()]
    last_pic = max((i for i, s in enumerate(sents) if _PICTURE.search(s)), default=-1)
    # a still says what each picture is for, then "The frame is ...": everything before that sentence is about the pictures
    frame = next((i for i, s in enumerate(sents) if i > last_pic and s.startswith("The frame is")), None)
    cut = frame if frame is not None and last_pic >= 0 else last_pic + 1
    front = sents[:cut]
    rest = sents[cut:]
    given = {" ".join(str(k).split()) for k in keep or () if str(k).strip()}
    kept = lambda s: bool(_IN_FRAME.search(s) or _BY_RULE.search(s) or s in given or CP.DIGNITY in s)  # hard rule 10's sentence is never the model's to reword
    tail = [s for s in rest if kept(s)]
    free = [s for s in rest if not kept(s)]
    if not free:
        raise ValueError("This prompt only says what to keep or change in the pictures it is given, so there is nothing for a style to rewrite. "
                         "A style belongs on a new design, or on the still of a shot.")
    return {"front": front, "free": free, "tail": tail}


# ---------------------------------------------------------------- putting the answer back together
def _unspoken(text, what, notes=None):
    """The text without any sentence that puts words in someone's mouth (a verb of speech, then words in quotation
    marks). H3 voices quoted words, so such a sentence would add a line, and perhaps a speaker, that the script does
    not have. Raises Invalid when nothing else was written. A sentence left out is said in `notes`."""
    sents = _sentences(text)
    kept = [s for s in sents if not _SPEECH.search(s)]
    if len(kept) == len(sents):
        return " ".join(str(text or "").split())
    if not kept:
        raise Invalid(f"the AI wrote spoken words into {what} and nothing else; spoken lines come from the plan, and the app adds them")
    if notes is not None:
        n = len(sents) - len(kept)
        notes.append(f"{n} sentence{'s' if n != 1 else ''} of {what} put words in quotation marks into someone's mouth and {'were' if n != 1 else 'was'} left out. "
                     "Spoken lines come from the plan: add the line to the shot if it should be said.")
    return " ".join(kept)


def _only_its_pictures(text, mode, what):
    """A clip is given the pictures of its mode and no others: one that is named and is not there cannot be followed."""
    if mode not in PICTURES:
        return
    if _SUBJECT.search(text):
        raise Invalid(f"the AI named a subject by number in {what}; only reference mode has numbered subjects")
    over = sorted({int(n) for n in _PICTURE_N.findall(text) if int(n) > PICTURES[mode]})
    if over:
        has = ("a clip made from words alone has no picture", "this clip has one picture, its first frame (<Picture 1>)", "this clip has two pictures, its first and last frame")[PICTURES[mode]]
        raise Invalid(f"the AI named Picture {over[0]} in {what}; {has}")


def _clean(desc, what, sentences=DESC_SENTENCES, notes=None):
    d = " ".join(str(desc or "").split())
    d = re.sub(r"^\[Shot \d+\]\s*", "", d)
    d = _STAMP.sub("", d)
    d = _whole(d)
    if d:
        d = _unspoken(d, what, notes)
    # the sound has its own fields, and the rules are not part of the picture: a sentence that names either is the model talking about the form
    kept = []
    for s in _sentences(d):
        if _NAMES_FIELD.search(s) or _TALK.search(s) or s in kept:  # talk about the form, or a sentence said twice
            continue
        kept.append(s)
    d = " ".join(kept[:sentences])
    d = re.sub(r"\s*\bN/A\.?$", "", d).strip()
    if not d:
        raise Invalid(f"the AI left {what} empty")
    if "<d>" in d or "</d>" in d:
        raise Invalid(f"the AI wrote a spoken line into {what}; spoken lines are the app's to add")
    if _SHOT.search(d) or _ANY_STAMP.search(d) or _RANGE.search(d):
        raise Invalid(f"the AI wrote a cut mark or a time into {what}; cut times are the app's to add")
    if len(d) > 1400:
        raise Invalid(f"the AI wrote {len(d)} characters for {what}; a cut is one to four sentences")
    return _sentence(d)


def _whole(text):
    """A field that was cut off at its length limit ends mid-sentence: keep it up to its last whole sentence."""
    t = " ".join(str(text or "").split())
    if not t or t[-1] in ".!?":
        return t
    cut = max(t.rfind(". "), t.rfind("! "), t.rfind("? "))
    return t[:cut + 1] if cut > 40 else t


def assemble(pr, mode, answer, seconds=None, medium="", cuts=None, photo=True, lens=True, sentences=DESC_SENTENCES, notes=None, retime=None):
    """The local AI's answer + the parts kept from the present prompt -> the prompt text, in H3's fields for this mode.
    `seconds` is the clip's length, for the first-and-last-frame alignment line. The app adds what must not be left to
    chance: `medium`, the style's opening line; for a clip from its first frame, the sentence that anchors it to that
    picture; and for each cut of the plan (`cuts`), its camera and its lens or depth when the answer does not say them.
    What the app left out of the answer (a sentence of invented speech) is said in `notes`, a list, when one is given."""
    if not isinstance(answer, dict):
        raise Invalid("the AI did not answer in the shape asked for")
    got = answer.get("shots")
    if not isinstance(got, list) or len(got) != len(pr["shots"]):
        raise Invalid(f"the AI wrote {len(got) if isinstance(got, list) else 0} cuts; this shot has {len(pr['shots'])}")
    parts = []
    for s, g in zip(pr["shots"], got):
        d = _clean((g or {}).get("description") if isinstance(g, dict) else g, f"cut {s['n']}", sentences, notes)
        _only_its_pictures(d, mode, f"cut {s['n']}")
        if retime and TIMES.findall(d) != TIMES.findall(s["body"]):  # the beat times are the app's: when the AI's differ from the cut it
            d = retime(pr["shots"].index(s), d)  # was given, they are set again by pace's rule on the new wording (`retimer`)
        first = s is pr["shots"][0]
        cut = cuts[pr["shots"].index(s)] if cuts and len(cuts) == len(pr["shots"]) else None  # only when the prompt still has the plan's cuts
        more = []
        if cut:
            if not CR.has_move(d):
                more.append(CP._camera(cut.get("camera")))
            if lens:
                more.append(CR.lens_sentence(cut.get("size_key"), photo, d))
        lead = [medium] if first and medium else []
        if first and pr.get("pace") and medium:  # with the look; with no look of the app's, after the model's own first description, which opens with it
            lead.append(pr["pace"])
        if first and mode == "i2v" and "<Picture 1>" not in d:
            lead.append(ANCHOR)
        if first and pr.get("look") and (mode != "ref2va" or pr.get("own")):
            lead.append(pr["look"])  # the locked looks, word for word as the app built them
        if s["n"] > 1 and not s["stamp"]:
            raise ValueError(f"[Shot {s['n']}] of the present prompt has no cut time. Go back to the built prompt, or write it as \"At 00:05.000, the camera cuts to ...\".")
        if s["stamp"]:
            if re.match(r"^(a|an|the)\b", d, re.I):
                d = f"At {s['stamp']}, the camera cuts to {d[0].lower() + d[1:]}"
            else:
                d = f"At {s['stamp']}, the camera cuts to the next shot. {d[0].upper() + d[1:]}"
        else:
            d = d[0].upper() + d[1:]
        came = (s.get("enter") or []) if mode != "ref2va" or pr.get("own") else []  # whoever comes into view in this cut, with their locked look, word for word
        after = [pr["pace"]] if first and pr.get("pace") and not medium else []
        detail = list(pr.get("detail") or []) if first else []  # the app's hands, depth and look sentences, word for word
        parts.append(" ".join([f"[Shot {s['n']}]"] + lead + [d] + after + came + detail + [x for x in more if x] + s["said"] + s["keep"]))
    fields = {}
    for f in FIELDS[mode]:
        if f in ("integrated_multimodal_description", "detailed_description"):
            fields[f] = " ".join(parts)
        elif pr.get("own") and f in APP_REF_FIELDS:  # the app's own words for the pictures, word for word
            fields[f] = pr["fields"][f]
        else:
            v = _whole(answer.get(f))
            if v and f in ("overall_soundscape", "non_diegetic_music"):  # a voice that says quoted words in the sound is a spoken line too
                v = _unspoken(v, f, notes)
            if not v and f == "non_diegetic_music":
                v = "N/A"
            if not v:
                v = pr["fields"].get(f, "")
            if not v:
                raise Invalid(f"the AI left {f} empty")
            if "<d>" in v or _SHOT.search(v):
                raise Invalid(f"the AI wrote a cut or a spoken line into {f}")
            if f in ("overall_soundscape", "non_diegetic_music"):
                _only_its_pictures(v, mode, f)
                if TIMES.findall(v) and TIMES.findall(v) != TIMES.findall(str(pr["fields"].get(f) or "")):
                    v = PC.strip_times(v)  # the beat times are the app's, in the cuts: an AI's time here is taken out, not paid for twice
            fields[f] = v if v == "N/A" else _sentence(v[0].upper() + v[1:])
    body = "\n".join(f"{k}: {v}" for k, v in fields.items())
    if mode == "i2v":  # a clip from its first frame: always MiniMax's own line
        head = CP.ALIGN_FIRST
    elif mode == "fl2va":  # first and last frame: both pictures tied to their times, the last to the last shot at the clip's end
        head = (ALIGN_PICTURES + " \u2014 Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; "
                f"Picture 2 (from Shot {pr['shots'][-1]['n']}) aligns with the {float(seconds or 0):.2f}-second mark of the target video.")
    else:  # from words alone, and reference mode: no alignment line
        head = ""
    return (head + "\n\n" + body) if head else body, fields


def assemble_image(pr, answer, medium="", extra=""):
    if not isinstance(answer, dict):
        raise Invalid("the AI did not answer in the shape asked for")
    d = _whole(answer.get("description"))
    if not d:
        raise Invalid("the AI left the description empty")
    if _PICTURE.search(d):
        raise Invalid("the AI named a picture by number; the app keeps those sentences itself")
    if len(d) > 2400:
        raise Invalid(f"the AI wrote {len(d)} characters; a picture is one to five sentences")
    d = " ".join(s for s in re.split(r"(?<=[.!?])\s+", d) if not _NAMES_FIELD.search(s) and not _TALK.search(s)) or d
    return " ".join(pr["front"] + ([medium] if medium else []) + [_sentence(d[0].upper() + d[1:])] + ([extra] if extra else []) + pr["tail"])


# ---------------------------------------------------------------- the plain form (a clip from reference pictures)
SYSTEM_PLAIN = """You rewrite the visual wording of a clip that MiniMax H3 makes from reference pictures, written as plain paragraphs. You are given one shot: its plan, the present wording of the parts you may change, the sentences the app writes itself, and what the director wants. @@JOB@@

The app writes what each picture is for, the shot sentence with the look and the pace, the framing against the place's picture, where each person is and which way they face, the respect sentence, the detail sentences, who moves where, each cut's lead-in, the spoken lines and the camera paragraph. You write only the parts below.

Answer with JSON only, in the shape you are given. Rules for what you write:
- Call people and things by their names. Never write <Picture N> or <Subject N>: the app says what each picture is for.
- "place": the place as this shot sees it. "light": the light and the weather. Take both from the plan's PLACE and LIGHT and the present wording; the style says how they are drawn or photographed.
- "opening" (when it is asked for): how the shot opens, as one phrase of who is where and how, such as "Mira sitting at the window, her hands in her lap".
- "shots": one entry for every cut of the plan, in the same order, with the same numbers. Each "description" is what is seen and what happens in that cut, in the present tense, beat by beat in the order the present wording has them.
- Keep every "At about N seconds" exactly as it is, in its place, before the same beat. Write no other time.
- Add nothing to the story: no action, event, person, animal or object that the plan does not give, and nothing that happens after the cut ends. Write no spoken words: the app adds every spoken line.
- No sound in a description, the place, the light or the opening. "overall_soundscape": the sounds of the place and of the action only, each from a source the plan or the place has. "non_diegetic_music": a short score note (instruments, tempo, feeling), or N/A.
- Do not repeat the sentences the app writes itself, and do not write a sentence that only states the look: the app writes the look.
- @@KEEPLOOK@@"""
LAST_WORD_PLAIN = ("Now answer with the JSON. Each description keeps every beat of the present wording, in its order, and holds only what is seen in that cut. "
                   "Do not quote or explain the rules.")
_PLAIN_PARTS = (("place", "PLACE", "the place"), ("light", "LIGHT", "the light"), ("opening", "HOW THE SHOT OPENS", "how the shot opens"))


def _plain_slots(p, shot_id, prompt, slots=None):
    """The free parts of a plain prompt, when the app can tell them from its own sentences: the slots given (the page
    sends back the ones of the answer it shows), the accepted prompt's, or the built prompt's, whichever rebuilds the
    text exactly. None for plain wording changed by hand."""
    prompt = str(prompt or "").strip()
    acc = slot(p, "clip", shot_id).get("accepted") or {}
    tries = [slots if isinstance(slots, dict) else None, acc.get("slots") if str(acc.get("text") or "").strip() == prompt else None, {}]
    for words in tries:
        if words is None:
            continue
        try:
            b = CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id), form="plain", words=words or None)
        except (KeyError, ValueError, TypeError):
            return None
        if b["text"].strip() == prompt:
            return b["slots"]
    return None


def request_plain(p, shot_id, slots, style, variant, want, guidance, handbook="", step="style", rich=False, photo=True, look="", local=True):
    """-> (system, user, schema). What one pass sends to the AI for a clip written as plain paragraphs: the free parts
    (`slots`, compile._ref_plain) and nothing else; the app's own sentences are listed so they are not repeated."""
    if step not in STEPS:
        raise ValueError("choose Refine in the style, or Direct the shot")
    if step == "style" and not style:
        raise ValueError("choose a style first")
    want = " ".join(str(want or "").split())[:400]
    aspect = str(p.get("aspect") or "16:9")
    b = CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id), form="plain", words=slots)
    rules = SYSTEM_PLAIN.replace("@@JOB@@", JOB[step]).replace("@@KEEPLOOK@@", KEEP_LOOK[step])
    if step == "style":
        ref = [handbook, guidance, STY.prompt_text(style, variant, "style_addon")]
    else:
        ref = [CR.brief("ref2va", aspect=aspect, photo=photo, carried=False, deep=True, local=local)]
    system = "\n\n".join(x for x in [REFERENCE] + ref + [TASK + "\n" + rules] if x)
    plan = shot_plan(p, shot_id)
    n = len(slots["cuts"])
    present = [f"{label}: {slots[k]}" for k, label, _ in _PLAIN_PARTS if k in slots]
    present += [f"CUT {i + 1}: {_sentence(c)}" for i, c in enumerate(slots["cuts"])]
    present += [f"SOUND: {slots.get('sound') or ''}", f"MUSIC: {slots.get('music') or 'N/A'}"]
    user = "\n\n".join([f"MODE: REF2VA ({MODE_WORD['ref2va']}), written as plain paragraphs. The clip has {n} cut{'s' if n != 1 else ''}.",
                         _plan_words(plan, photo and step == "direct", looks=False),
                         "PRESENT WORDING, part by part:\n" + "\n".join(present),
                         *(["THE APP WRITES THESE ITSELF, word for word (do not repeat them, and keep to them):\n" + "\n".join(b["kept"])] if b.get("kept") else []),
                         *([f"THE LOOK, already set (the app writes it; keep to it): {look}"] if look else []),
                         f"WHAT THE DIRECTOR WANTS: {want or ('the same shot, in this style' if step == 'style' else 'the same shot, directed with care')}",
                         LAST_WORD_RICH if rich else LAST_WORD_PLAIN])
    if step == "direct":
        system += "\n" + FD.guidance("direct", p["shots"][shot_id].get("action") or "")
        user = "\n\n".join(filter(None, (FD.direct_context(p, shot_id), user)))
    props = {k: {"type": "string", "maxLength": max(DESC_MAX, len(slots[k]) + 200)} for k, _, _ in _PLAIN_PARTS if k in slots}
    props["shots"] = {"type": "array", "minItems": n, "maxItems": n, "items": {"type": "object", "properties": {
        "n": {"type": "integer"}, "description": {"type": "string", "maxLength": max([DESC_MAX] + [len(c) + 200 for c in slots["cuts"]])}}, "required": ["n", "description"]}}
    props["overall_soundscape"] = {"type": "string", "maxLength": max(SOUND_MAX, len(slots.get("sound") or "") + 100)}
    props["non_diegetic_music"] = {"type": "string", "maxLength": MUSIC_MAX}
    return system, user, {"type": "object", "properties": props, "required": list(props)}


def _no_picture(text, what):
    if _PICTURE.search(text) or _SUBJECT.search(text):
        raise Invalid(f"the AI named a picture in {what}; the app says what each picture is for")


def _ended(text, limit):
    """A part that stops without a full stop well inside its length limit was not cut off: it is a whole sentence (so
    _whole keeps its last words). One that reaches the limit is read as cut off."""
    t = " ".join(str(text or "").split())
    return t + "." if t and t[-1] not in ".!?" and len(t) < limit - 40 else t


def assemble_plain(p, shot_id, answer, base, look, notes=None, sentences=RICH_SENTENCES):
    """The AI's answer for the free parts + the app's own sentences -> (the prompt in plain paragraphs, its slots).
    `base`: the slots of the prompt it came from; `look`: the look sentence the app writes. compile writes the text."""
    if not isinstance(answer, dict):
        raise Invalid("the AI did not answer in the shape asked for")
    new = {"look": look}
    for k, _, what in _PLAIN_PARTS:
        if k in base:
            v = _clean(_ended(answer.get(k), max(DESC_MAX, len(base[k]) + 200)), what, max(sentences, len(_sentences(base[k])) + 1), notes)
            _no_picture(v, what)
            if TIMES.findall(v) != TIMES.findall(base[k]):
                v = PC.strip_times(v)  # the beat times are the app's, in the cuts
            new[k] = v[0].upper() + v[1:]
    got = answer.get("shots")
    if not isinstance(got, list) or len(got) != len(base["cuts"]):
        raise Invalid(f"the AI wrote {len(got) if isinstance(got, list) else 0} cuts; this shot has {len(base['cuts'])}")
    cuts = []
    for i, (was, g) in enumerate(zip(base["cuts"], got)):
        what = f"cut {i + 1}"
        d = _clean(_ended((g or {}).get("description") if isinstance(g, dict) else g, max([DESC_MAX] + [len(c) + 200 for c in base["cuts"]])), what,
                   max(sentences, len(_sentences(was)) + 1), notes)
        _no_picture(d, what)
        if TIMES.findall(d) != TIMES.findall(was):  # the AI changed the beat times: taken out here, set again by compile (pace's rule)
            d = PC.strip_times(d)
        cuts.append((d[0].upper() + d[1:] if i == 0 else d).rstrip("."))
    new["cuts"] = cuts
    for k, field in (("sound", "overall_soundscape"), ("music", "non_diegetic_music")):
        v = _whole(answer.get(field))
        if v and re.fullmatch(r"(?:n/?a|none)\.?", v, re.I):
            v = ""
        if v:
            v = _unspoken(v, field, notes)
            if "<d>" in v or _SHOT.search(v) or _ANY_STAMP.search(v):
                raise Invalid(f"the AI wrote a cut, a time or a spoken line into {field}")
            _no_picture(v, field)
            if TIMES.findall(v) != TIMES.findall(base.get(k) or ""):
                v = PC.strip_times(v)  # the beat times are the app's, in the cuts
        elif k == "sound":
            v = base.get("sound") or ""
        new[k] = v
    b = CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id), form="plain", words=new)
    return b["text"].strip(), b["slots"]


def check_plain(p, shot_id, text, slots=None):
    """What is wrong with a prompt in plain paragraphs for this clip: [] when nothing is. The refusal net after a refine,
    and the warnings when one is accepted: the text is the app's paragraphs with these free parts, every spoken sentence
    is in it whole, and so is the sentence that keeps everyone shown with dignity, and every paragraph the app writes."""
    text = str(text or "").strip()
    out = []
    try:
        built = CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id), form="plain")
        b = CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id), form="plain", words=slots if isinstance(slots, dict) else None)
    except ValueError as e:
        return [str(e)]
    if b["text"].strip() != text:
        out.append("the wording is not the Studio's plain paragraphs as it writes them: a sentence the app writes was changed, moved or left out")
    for s in dict.fromkeys(x for cut in b.get("said") or [] for x in cut):
        if s not in text:
            out.append(f"a spoken line was lost or changed: {s[:80]}")
    if CP.DIGNITY in built["text"] and CP.DIGNITY not in text:
        out.append("the sentence that keeps everyone in the shot shown with dignity was lost")
    for k in built["fields"]:
        if k not in b["fields"]:
            out.append(f"the {k} paragraph is missing")
    return out


def _source(p, target_id, prompt, form, slots, mode, runs_as):
    """Which form a clip's refine writes, and what it starts from. -> {form, note, source, slots, started_from, warning, built_sha}.
    `form` is the form asked for (the handbook's tick: "fields" ticked, "plain" not), or None to keep the prompt's own.
    `built_sha`: the hash of the app's build of the shot in that form as it stands now, at the refine. Accept stores it, so
    a shot changed between the refine and the accept leaves the accepted wording out of date."""
    out = _source_of(p, target_id, prompt, form, slots, mode, runs_as)
    try:
        out["built_sha"] = _sha(built_text(p, target_id, out["form"]))
    except (KeyError, ValueError, TypeError):
        out["built_sha"] = None
    return out


def _source_of(p, target_id, prompt, form, slots, mode, runs_as):
    offered = forms(p, target_id)
    have = form_of(prompt)
    if mode != runs_as:  # another H3 mode, to copy: only the fields have modes
        if have != "fields":
            raise ValueError(f"A {mode.upper()} prompt is written in MiniMax H3's fields, and this wording is in plain paragraphs. Choose Auto as the H3 mode to refine it.")
        return {"form": "fields", "note": "", "source": prompt, "slots": None, "started_from": "box", "warning": ""}
    want = form if form in offered else (offered[0] if len(offered) == 1 else have)
    note = FORM_ONLY.get(clip_kind(p, target_id), "") if form in FORMS and form != want else ""
    if have == want and want == "fields":
        return {"form": want, "note": note, "source": prompt, "slots": None, "started_from": "box", "warning": ""}
    if have == want:
        found = _plain_slots(p, target_id, prompt, slots)
        if found is not None:
            return {"form": want, "note": note, "source": prompt, "slots": found, "started_from": "box", "warning": ""}
        b = build(p, target_id, "plain")
        return {"form": want, "note": note, "source": b["text"].strip(), "slots": b["slots"], "started_from": "built",
                "warning": "The plain paragraphs in the box were changed by hand, and the app cannot tell its own sentences from yours in them: "
                           "Refine started from the Studio's built prompt in plain paragraphs."}
    b = build(p, target_id, want)
    return {"form": want, "note": note, "source": b["text"].strip(), "slots": b.get("slots") if want == "plain" else None, "started_from": "built",
            "warning": f"Refine started from the Studio's built prompt {FORM_WORD[want]}: the wording in the box was {FORM_WORD[have]}."}


def refine(chat, p, kind, target_id, prompt, lib, style_slug="", variant="", mode="", want="", pack=None, step="style", skill="", rich=False, form=None, slots=None):
    """One pass over a prompt: `step` "style" (Refine in the style) or "direct" (Direct the shot). `chat(system, user, schema)`
    is the local AI; `pack` is the Promptor copy (promptor.load), or None to leave its handbook out of the style pass.
    `form` (a clip): "fields" or "plain", the form the refined prompt is written in (the handbook's tick; None keeps the
    prompt's own form, as Direct the shot does); a clip that has one form only is written in it, and `form_note` says so.
    When the box holds the other form, the refine starts from the app's own build of the shot in the wanted form.
    `slots` (plain): the free parts of the prompt in the box, as an earlier answer gave them.
    -> {refined, original, step, mode, runs_as, fits, style, variant, warnings, handbook, craft, craft_before, form,
    form_word, form_note, started_from, slots (plain)}. Nothing is saved and nothing is queued."""
    if kind not in ("clip", "still", "picture"):
        raise ValueError("the Prompter works on a clip, a still or a Library picture")
    prompt = str(prompt or "").strip()
    if not prompt:
        raise ValueError("there is no prompt to refine yet")
    if len(prompt) > TEXT_MAX:
        raise ValueError(f"the prompt is {len(prompt)} characters; keep it under {TEXT_MAX}")
    # Direct the shot on a shot's clip or still writes for the film's look, the one every prompt states, not for the style
    # the drawer had chosen (plan section 25, step 3: one look per film until Phase 3). Refine in the style keeps its style.
    film = film_look(p, lib, target_id) if step == "direct" and kind in ("clip", "still") else None
    if film:
        style_slug, variant = film["style"], film["variant"]
    style = STY.find(lib, style_slug) if style_slug else None
    v = STY.variant_of(style, variant) if style and variant else None
    look = (_sentence(film["words"]) or (style or {}).get("medium_line") or "") if film else None
    runs_as = detect(p, kind, target_id)
    mode = (mode or runs_as) if kind == "clip" else "image"
    book = PT.handbook(pack, mode) if kind == "clip" and step == "style" else ""  # the handbook is about film shots, and belongs to the style pass
    known = [(s["medium_line"], bool(s.get("drawn"))) for s in lib["styles"] if s.get("medium_line")]
    src = _source(p, target_id, prompt, form, slots, mode, runs_as) if kind == "clip" else None
    if src:
        prompt = src["source"]  # the diff, the beat times and the checks compare like with like
        if src["form"] == "plain":
            out = _refine_plain(chat, p, target_id, src, lib, style, v, want, book, step, skill, rich, runs_as, look=look)
            return dict(out, look=film) if film else out
    # what the app wrote by rule is given to the reader of the prompt, so it is taken whole and put back whole:
    # for a clip its spoken sentences (who, in what voice, the id, the words); for a still any sentences its plan lists to keep
    said = said_sentences(p, target_id, "fields") if kind == "clip" else []
    keep = []
    if kind == "still":
        try:
            keep = list(CP.still_plan(p, target_id).get("keep") or [])
        except (ValueError, KeyError):
            keep = []
    system, user, schema, pr = request(p, kind, target_id, prompt, style, (v or {}).get("key", ""), mode, want, (lib.get("shared") or {}).get("guidance", ""),
                                       handbook=book, step=step, known=known, rich=rich, said=said, keep=keep, look=look, local=not skill)
    # `skill` (a cloud model only): the whole director skill, sent first as the part that does not change from shot to shot
    ans = chat((skill, system) if skill else system, user, schema)
    if isinstance(ans, tuple):
        ans = ans[0]
    if isinstance(ans, str):
        try:
            ans = json.loads(ans)
        except ValueError:
            raise Invalid("the AI did not answer with JSON")
    warnings = []
    aspect, photo = str(p.get("aspect") or "16:9"), pr["photo"]
    if kind == "clip":
        seconds = CP.clip_prompt(p, target_id, carry=CUT.carry_plan(p, target_id))["seconds"]
        # the lens for each framing (or the depth, in a drawn medium) is direction: the app adds it in the direction pass
        refined, _ = assemble(pr, mode, ans, seconds=seconds, medium=pr["medium"], cuts=shot_plan(p, target_id)["cuts"], photo=photo, lens=step == "direct", sentences=RICH_SENTENCES if rich else DESC_SENTENCES,
                              notes=warnings, retime=retimer(p, target_id))
        # the beats' times are the app's (pace.timed): the engine fills the length it is given, and idles without them.
        # Cut by cut, each time as it was: none dropped, moved or added (review of 966fff5)
        was_t = [TIMES.findall(s["body"]) for s in parse(prompt, said)["shots"]]
        now_t = [TIMES.findall(s["body"]) for s in parse(refined, said)["shots"]]
        if was_t != now_t:  # the app set them again for the new sentences (retimer): said, never refused (a paid answer is kept)
            warnings.append("The beat times (\"At about N seconds\") were set again by the Studio for the new wording.")
        bad = check(refined, mode, seconds=seconds, original=prompt, said=said)
        bad = [b for b in bad if "after the clip ends" not in b] if bad else bad  # a late cut is the plan's fault, and its own warning
        if bad:
            raise Invalid("the refined prompt did not hold H3's form: " + "; ".join(bad))
        outside = re.sub(r"<d>.*?</d>", "", refined)
    else:
        size = shot_plan(p, target_id)["cuts"][0]["size_key"] if kind == "still" and step == "direct" else ""
        refined = assemble_image(pr, ans, medium=pr["medium"],
                                 extra=CR.lens_sentence(size, photo, " ".join(str((ans or {}).get("description") or "").split())) if size and isinstance(ans, dict) else "")
        outside = refined
    if aspect != "16:9" and "16:9" in refined:  # the styles are written for 16:9; this film is not
        refined = refined.replace("16:9", aspect)
        outside = outside.replace("16:9", aspect)
    hit = sorted({m.group(0).lower() for m in CP.BAN.finditer(outside)})
    if hit:
        warnings.append(f"The refined wording says what should be absent ({', '.join(hit)}). The engine has no way to avoid a thing: say what is there in its place.")
    if kind == "clip" and mode == "i2v" and step == "style":
        # a clip follows its first frame: words in another look fight the picture (seen in the first real refines, 2026-11-15)
        made_in = (slot(p, "still", target_id).get("accepted") or {}).get("style")
        film_words = " ".join(str((p.get("text") or {}).get("style") or "").split())
        if made_in and made_in != style["slug"]:
            other = next((s["name"] for s in lib["styles"] if s["slug"] == made_in), made_in)
            warnings.append(f"This clip starts on its still, and the still's prompt was refined in another style ({other}). A clip follows its first frame: use the same style for both.")
        elif not made_in and film_words:
            warnings.append(f"This clip starts on its still, which was made in the film's own look (\"{film_words[:90]}\"). Where {style['name']} looks different from that, the words will fight "
                            "the picture: refine and remake the still in this style first.")
    if step == "style" and kind in ("clip", "still") and style and style["slug"] != film_look(p, lib)["style"]:
        # one look per film (plan section 25, step 3): this pass still writes in the style picked until step 5 makes it
        # Refine in the film's look, so its answer says what accepting it does
        warnings.append(NOT_FILM_LOOK.format(name=style["name"]))
    if kind == "clip" and mode != runs_as:
        warnings.append(f"The Studio makes this shot as {runs_as.upper()}. A {mode.upper()} prompt can be copied, but not accepted for this shot.")
    return {"refined": refined, "original": prompt, "step": step, "mode": mode, "runs_as": runs_as, "fits": mode == runs_as, "style": style["slug"] if style else "",
            **({"look": film} if film else {}),  # the look a direct pass wrote for, named on the page
            **({"form": "fields", "form_word": FORM_WORD["fields"], "form_note": src["note"], "started_from": src["started_from"],
                "start_note": src["warning"], "built_sha": src["built_sha"]} if src else {}),
            "variant": (v or {}).get("key", ""), "want": " ".join(str(want or "").split())[:400], "warnings": warnings, "handbook": bool(book),
            # the director's check (craft.review), before and after: what each names and what it leaves to chance
            "craft": check_craft(p, kind, target_id, refined, photo, mode), "craft_before": check_craft(p, kind, target_id, prompt, photo, mode),
            # the detail check (detail.check) of the new wording and of the wording before: what each still leaves to the engine's guess
            **({"detail": DT.lines(p, target_id, refined), "detail_before": DT.lines(p, target_id, prompt)} if kind == "clip" else {})}


def _refine_plain(chat, p, target_id, src, lib, style, v, want, book, step, skill, rich, runs_as, look=None):
    """refine() for a clip written as plain paragraphs: the AI writes the free parts, compile writes the rest.
    `look`: the film's look, which a direct pass keeps (refine)."""
    base = src["slots"]
    if step == "style":
        look = _sentence(style.get("medium_line")) or base.get("look") or ""
        photo = CR.photographic(style)
    else:
        look = look or base.get("look") or ""
        photo = not CR.drawn_text(look) if look else True
    system, user, schema = request_plain(p, target_id, base, style, (v or {}).get("key", ""), want, (lib.get("shared") or {}).get("guidance", ""),
                                         handbook=book, step=step, rich=rich, photo=photo, look=look, local=not skill)
    ans = chat((skill, system) if skill else system, user, schema)
    if isinstance(ans, tuple):
        ans = ans[0]
    if isinstance(ans, str):
        try:
            ans = json.loads(ans)
        except ValueError:
            raise Invalid("the AI did not answer with JSON")
    warnings = []  # where the refine started from is said apart (start_note): it is about this pass, not about the wording kept
    refined, slots = assemble_plain(p, target_id, ans, base, look, notes=warnings, sentences=RICH_SENTENCES)
    bad = check_plain(p, target_id, refined, slots)
    if bad:
        raise Invalid("the refined prompt did not hold the plain form: " + "; ".join(bad))
    aspect = str(p.get("aspect") or "16:9")
    if aspect != "16:9" and "16:9" in refined:  # the styles are written for 16:9; this film is not
        refined = refined.replace("16:9", aspect)
    outside = re.sub(r"<d>.*?</d>", "", refined)
    hit = sorted({m.group(0).lower() for m in CP.BAN.finditer(outside)})
    if hit:
        warnings.append(f"The refined wording says what should be absent ({', '.join(hit)}). The engine has no way to avoid a thing: say what is there in its place.")
    if step == "style" and style and style["slug"] != film_look(p, lib)["style"]:
        warnings.append(NOT_FILM_LOOK.format(name=style["name"]))  # as refine() says it for the fields form
    original = src["source"]
    return {"refined": refined, "original": original, "step": step, "mode": runs_as, "runs_as": runs_as, "fits": True, "style": style["slug"] if style else "",
            "form": "plain", "form_word": FORM_WORD["plain"], "form_note": src["note"], "started_from": src["started_from"], "slots": slots,
            "start_note": src["warning"], "built_sha": src["built_sha"],
            "variant": (v or {}).get("key", ""), "want": " ".join(str(want or "").split())[:400], "warnings": warnings, "handbook": bool(book),
            "craft": check_craft(p, "clip", target_id, refined, photo, runs_as), "craft_before": check_craft(p, "clip", target_id, original, photo, runs_as),
            "detail": DT.lines(p, target_id, refined), "detail_before": DT.lines(p, target_id, original)}


def check_craft(p, kind, target_id, text, photo=True, mode=None):
    """The director's check on a prompt of this shot or item. [] when the text cannot be read as that kind of prompt."""
    aspect = str(p.get("aspect") or "16:9")
    if kind != "clip":
        return CR.review(text, "image", aspect=aspect, photo=photo)
    try:
        pr = parse(text)
    except ValueError:  # plain paragraphs: the whole text is read as one cut's words (the camera is said once, last)
        try:
            if "plain" not in forms(p, target_id):  # a clip that is written in the fields only has no plain reading
                return []
            sl = _plain_slots(p, target_id, text) or build(p, target_id, "plain").get("slots") or {}
        except (KeyError, ValueError, TypeError):
            return []
        pr = {"shots": [{"n": 1, "body": " ".join(str(text or "").split()), "said": re.findall(r"<d>.*?</d>", str(text or ""), re.S)}],
              "fields": {"overall_soundscape": sl.get("sound") or "", "non_diegetic_music": sl.get("music") or "N/A"}}  # the sound paragraph's two parts
        return CR.review(text, mode or detect(p, kind, target_id), cuts=shot_plan(p, target_id)["cuts"][:1], aspect=aspect, photo=photo, parsed=pr)
    return CR.review(text, mode or detect(p, kind, target_id), cuts=shot_plan(p, target_id)["cuts"], aspect=aspect, photo=photo, parsed=pr)


# ---------------------------------------------------------------- what is kept: the style chosen and the accepted prompt
def _holder(p, kind, target_id):
    if kind in ("clip", "still"):
        return p["shots"][target_id]
    if kind == "picture":
        return p["library"][target_id]
    raise ValueError("the Prompter works on a clip, a still or a Library picture")


def _key(kind, recipe=None):
    return f"picture:{recipe or 'design'}" if kind == "picture" else kind


def slot(p, kind, target_id, recipe=None, create=False):
    h = _holder(p, kind, target_id)
    pm = h.setdefault("prompter", {}) if create else (h.get("prompter") or {})
    return pm.setdefault(_key(kind, recipe), {"accepted": None, "history": []}) if create else (pm.get(_key(kind, recipe)) or {"accepted": None, "history": []})


def accepted(p, kind, target_id, recipe=None, built=None):
    """The accepted prompt for this thing, or None. With `built` (the prompt as the app builds it now), says whether it
    is out of date (`stale`): the built prompt is not the one it was accepted against. That happens when the plan
    changes, when the Library's or the film's words change, and when the Studio's own wording of a prompt changes.
    For a clip the built prompt is the app's own build in the accepted prompt's form (built_text), whatever `built` says:
    a prompt accepted in plain paragraphs on a film set to MiniMax sections is compared with the plain build."""
    a = slot(p, kind, target_id, recipe).get("accepted")
    if not a:
        return None
    out = dict(a)
    if kind == "clip":
        out["form"] = a.get("form") or form_of(a.get("text"))
    out["stale"] = stale_of(p, kind, target_id, a, built=built)
    return out


def stale_of(p, kind, target_id, a, built=None):
    """Whether a prompt kept for this thing (the accepted one, or one in its history: a prompt set aside, step 5c) was
    accepted against a build other than the app's now. The same rule as accepted(): for a clip, the app's own build in
    the prompt's form; else `built`, and with no `built` it cannot be told (False)."""
    if kind == "clip":
        try:
            built = built_text(p, target_id, a.get("form") or form_of(a.get("text")))
        except (KeyError, ValueError, TypeError):
            pass
    return bool(built is not None and a.get("built_sha") and a["built_sha"] != _sha(built))


def accept(p, kind, target_id, text, recipe=None, built=None, meta=None, old_ok=False, now=None):
    """Write a prompt to the shot (or item). The one before it goes into the history, which is never trimmed. Wording that
    came from an earlier build of a clip is refused (OldBuild), unless `old_ok`: Direct every shot keeps a paid answer in
    its slot, marked out of date, as it did before Phase 1, so a charged answer is never thrown away (the line says it is
    not used). A still is refused the same way when `now` (the still prompts the app builds for the shot now, one per way
    its card can be ticked: shotruns.still_builds) is given and the build the wording was read against is not one of them."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("there is nothing to accept")
    if len(text) > TEXT_MAX:
        raise ValueError(f"the prompt is {len(text)} characters; keep it under {TEXT_MAX}")
    meta = dict(meta or {})
    runs_as = detect(p, kind, target_id)
    warnings = []
    form, keep = None, None
    if kind == "clip":
        if (meta.get("mode") or runs_as) != runs_as:
            raise ValueError(f"The Studio makes this shot as {runs_as.upper()}. A {str(meta.get('mode')).upper()} prompt can be copied, but it cannot be this shot's prompt.")
        form = meta.get("form") if meta.get("form") in FORMS else form_of(text)
        if form_of(text) != form:
            raise ValueError(f"This wording is {FORM_WORD[form_of(text)]}, not {FORM_WORD[form]}.")
        offered = forms(p, target_id)
        if form not in offered:
            raise ValueError(f"This clip is written {FORM_WORD[offered[0]]} only: a prompt {FORM_WORD[form]} cannot be its prompt.")
        # The built prompt it is accepted against is the one the wording came from, in this form (review of 966fff5): the
        # refine's `built_sha` (meta), else the page's built prompt when it is in this form ("Keep this wording", Direct every
        # shot), else the app's own build now. The warnings below are read against the build as it is now.
        given = meta.get("built_sha") if isinstance(meta.get("built_sha"), str) and re.fullmatch(r"[0-9a-f]{8,128}", meta.get("built_sha")) else None
        if given is None and isinstance(built, str) and built.strip() and form_of(built) == form:
            given = _sha(built)
        built_now = None
        try:
            built = built_now = built_text(p, target_id, form)
        except (KeyError, ValueError, TypeError):
            pass
        if given is not None and built_now is not None and given != _sha(built_now) and not old_ok:
            # the wording came from a build the app no longer makes: it would be out of date at once
            raise OldBuild(OLD_WORD.get(meta.get("source"), OLD_BUILD))
        if given is None and built is not None:
            given = _sha(built)
        if form == "fields":
            warnings = check(text, runs_as, original=built, said=said_sentences(p, target_id, "fields"))
        else:
            keep = _plain_slots(p, target_id, text, meta.get("slots"))
            warnings = check_plain(p, target_id, text, keep)
    if kind == "still" and now and not old_ok and isinstance(built, str) and built.strip() and _sha(built) not in {_sha(x) for x in now}:
        # the still was changed after the drawer read it (Phase 2, step 2): the wording would be out of date at once
        raise OldBuild(OLD_WORD.get(meta.get("source"), OLD_BUILD))
    s = slot(p, kind, target_id, recipe, create=True)
    if s["accepted"]:
        s["history"] = s["history"] + [s["accepted"]]  # every earlier prompt is kept: Undo reaches each one (it was cut at 20)
    sha = given if kind == "clip" else (_sha(built) if built is not None else None)
    s["accepted"] = {"text": text, "at": _now(), "built_sha": sha, "mode": runs_as,
                     **{k: meta.get(k) or "" for k in ("style", "variant", "want", "source")}}
    # who wrote it and in which look (Phase 1): the source line names it ("Directed by <model>", "Refined in Ink wash"), and the
    # run card's check holds the wording against the look of the style it was written in, not only the film's
    for k in ("by", "style_name", "look"):
        if isinstance(meta.get(k), str) and meta[k].strip():
            s["accepted"][k] = " ".join(meta[k].split())[:300]
    if form:
        s["accepted"]["form"] = form
    if keep:
        s["accepted"]["slots"] = keep
    said_of_it = [str(w) for w in meta.get("warnings") or [] if str(w).strip()][:12]
    if said_of_it:  # what the refine said about this wording (a word for what should be absent, a sentence left out) stays with it
        s["accepted"]["warnings"] = said_of_it
    state = accepted(p, kind, target_id, recipe, built)  # the real state, read the way the run reads it: never said fresh when it is not
    return {"accepted": dict(s["accepted"], stale=bool(state and state["stale"])), "history": list(s["history"]), "warnings": warnings}


# Use the fields instead (plan section 25, step 5c): a shot's kept prompt is put into its history, marked `set_aside` with
# the time, and H3 reads the words built from the fields. Undo brings it back.
ASIDE_SHOTS_ONLY = "Only a shot's clip or still prompt is set aside: Use the fields instead is in Edit the shot, under Kept words."
NOTHING_ASIDE = "There is no kept prompt to set aside: H3 already reads the words built from the fields. Nothing was changed."
ASIDE_MOVED = ("The kept prompt changed after this page read it (another tab, or Direct every shot). Read Kept words again, "
               "then press again. Nothing was changed.")


class Moved(ValueError):
    """Use the fields instead was pressed on a kept prompt that is no longer the one in the slot."""


def set_aside(p, kind, target_id, at=None):
    """Use the fields instead: the accepted prompt goes into the history, marked set aside, and none is accepted, so H3
    reads the words built from the fields. `at`: when the prompt the page showed was accepted; another one is refused
    (Moved). Undo brings it back. Nothing is deleted."""
    if kind not in ("clip", "still"):
        raise ValueError(ASIDE_SHOTS_ONLY)
    s = slot(p, kind, target_id, create=True)
    a = s["accepted"]
    if not a:
        raise ValueError(NOTHING_ASIDE)
    if at is not None and str(a.get("at") or "") != str(at):
        raise Moved(ASIDE_MOVED)
    s["history"] = s["history"] + [dict(a, set_aside=_now())]
    s["accepted"] = None
    return {"accepted": None, "history": list(s["history"])}


def undo(p, kind, target_id, recipe=None):
    """Step back: the accepted prompt before this one, or the built prompt when there is none before it. A prompt set
    aside (Use the fields instead, step 5c) is a step of its own: with nothing accepted, Undo brings it back; with a
    prompt accepted after it, Undo goes back to the fields, which were in force before that one, and the next Undo
    brings the set-aside prompt back.
    The prompt Undo takes out of use is kept in the history, marked `undone` with the time (the joint review of section
    25: it was dropped, your own wording with it): Write the prompt by hand offers it back (undone_by_hand). A prompt
    marked undone is not a step Undo goes back to."""
    s = slot(p, kind, target_id, recipe, create=True)
    hist = s["history"]
    steps = [i for i, h in enumerate(hist) if not h.get("undone")]  # the prompts Undo can go back to, oldest first
    top = steps[-1] if steps else None
    aside = top is not None and bool(hist[top].get("set_aside"))
    if not s["accepted"]:
        if not aside:
            raise ValueError("there is nothing to undo: this uses the built prompt")
        back = dict(hist.pop(top))
        back.pop("set_aside", None)
        s["accepted"] = back
    else:
        out = dict(s["accepted"], undone=_now())
        if aside:
            s["accepted"] = None
        else:
            s["accepted"] = hist.pop(top) if top is not None else None
        hist.append(out)
    return {"accepted": s["accepted"], "history": list(s["history"])}


def undone_by_hand(p, kind, target_id):
    """Your wording written by hand that Undo my wording took out, the newest -> the entry, or None. Only while no
    wording of yours by hand is in force for it. A prompt of another kind undone after it does not hide it (the reviews of
    the section 25 fixes: it was kept and could not be reached); older undone wording stays in the history, for the record."""
    s = slot(p, kind, target_id)
    acc = s.get("accepted")
    if acc and acc.get("source") == "hand":
        return None
    hist = s.get("history") or []
    return next((h for h in reversed(hist) if h.get("undone") and h.get("source") == "hand"), None)


def style_for(p, kind=None, target_id=None):
    """-> {style, variant, from}: the shot's (or item's) own choice, else the film's, else none. The film's is the one
    chosen in the Prompter, else the style chosen as the film's look (Story > Look and places: settings.style)."""
    own = (_holder(p, kind, target_id).get("prompter") or {}).get("style") if kind and target_id else None
    if own and own.get("slug"):
        return {"style": own["slug"], "variant": own.get("variant") or "", "from": "own"}
    st = p.get("settings") or {}
    film = (st.get("prompter") or {}).get("style") or ({"slug": st["style"], "variant": st.get("style_variant") or ""} if st.get("style") else {})
    return {"style": film.get("slug") or "", "variant": film.get("variant") or "", "from": "film" if film.get("slug") else ""}


OWN_STYLE_NOTE = ("This shot had its own Prompter style, {name}. Its words now follow the film's look, which is what H3 is told; "
                  "a look per shot waits for Phase 3.")
OWN_WORDS_NOTE = " The words accepted for its {kind} were refined in {name}: they stay until new words are accepted."
NOT_FILM_LOOK = ("Refined in {name}, not in the film's look (Story, Look and places). Accepted, these words put {name}'s look into what H3 "
                 "reads; Direct the shot writes for the film's look.")


def film_look(p, lib=None, shot_id=None):
    """The film's look, the one every built prompt states (compile reads text.style): what the AI passes that write a
    shot's words are told (plan section 25, step 3: one look per film until Phase 3).
    -> {style, variant, name, words, note}. `style` and `variant`: the style chosen in Story > Look and places
    (settings.style), when the styles know it; `name`: that style's name, or ""
    when the film's look is its own words; `words`: text.style. `note` (a shot): when the shot was given a Prompter style
    of its own that is not the film's, the one sentence that says its words now follow the film's look. The shot's own
    choice is kept, unused."""
    st = p.get("settings") or {}
    words = " ".join(str((p.get("text") or {}).get("style") or "").split())
    styles = {s["slug"]: s for s in (lib or {}).get("styles") or []}
    style = styles.get(st.get("style") or "")
    if style and " ".join(STY.film_look(style).split()) != words:
        style = None  # the look words were edited in Story after the style was chosen: they are the film's own now, not that style's
    v = STY.variant_of(style, st.get("style_variant") or "") if style and st.get("style_variant") else None
    name = style["name"] if style else ""  # the lighting is where the Prompter starts; the look words are the style's, whatever the lighting
    note = ""
    own = (((p.get("shots") or {}).get(shot_id) or {}).get("prompter") or {}).get("style") if shot_id else None
    named = lambda slug, key: (lambda o: (STY.variant_of(o, key) or {}).get("name") if o and key else (o or {}).get("name"))(styles.get(slug)) or slug.replace("_", " ")
    if own and own.get("slug") and own["slug"] != (style or {}).get("slug", ""):
        note = OWN_STYLE_NOTE.format(name=named(own["slug"], own.get("variant") or ""))
        # words accepted earlier in another style are what runs until new words are accepted: said, so the note is not
        # read as if they had changed (review of step 3)
        held = {}  # the name of the style -> the kinds whose accepted words were refined in it
        for kind in ("still", "clip"):
            acc = accepted(p, kind, shot_id) if shot_id in (p.get("shots") or {}) else None
            if acc and acc.get("style") and acc["style"] != (style or {}).get("slug", ""):
                held.setdefault(named(acc["style"], acc.get("variant") or ""), []).append(kind)
        for nm, kinds in held.items():
            note += OWN_WORDS_NOTE.format(kind=" and its ".join(kinds), name=nm)
    return {"style": style["slug"] if style else "", "variant": (v or {}).get("key", ""), "name": name, "words": words, "note": note}


def set_style(p, slug, variant="", kind=None, target_id=None):
    """Choose the style for the whole film (no target), or for one shot or item. An empty slug on a target follows the film again."""
    rec = {"slug": str(slug or ""), "variant": str(variant or "")}
    if kind and target_id:
        pm = _holder(p, kind, target_id).setdefault("prompter", {})
        if rec["slug"]:
            pm["style"] = rec
        else:
            pm.pop("style", None)
    else:
        p.setdefault("settings", {}).setdefault("prompter", {})["style"] = rec
    return style_for(p, kind, target_id)


def info(p, kind, target_id, recipe=None, built=None, lib=None):
    """What the panel shows when it opens."""
    runs_as = detect(p, kind, target_id)
    s = slot(p, kind, target_id, recipe)
    acc = accepted(p, kind, target_id, recipe, built)
    now = acc["text"] if acc and not acc["stale"] else built
    slug = style_for(p, kind, target_id)["style"]
    style = next((x for x in (lib or {}).get("styles", []) if x["slug"] == slug), None)
    craft = check_craft(p, kind, target_id, now, CR.photographic(style) if style else True) if now else []
    if kind == "clip":
        try:
            offered, start, fk = list(forms(p, target_id)), form_default(p, target_id), clip_kind(p, target_id)
        except (KeyError, ValueError, TypeError):
            offered, start, fk = [], "", ""
    return {"kind": kind, "id": target_id, "runs_as": runs_as, "modes": [[m, MODE_WORD[m]] for m in MODES] if kind == "clip" else [], "mode_word": MODE_WORD[runs_as],
            **({"forms": offered, "form_default": start, "form_kind": fk, "form_words": FORM_WORD} if kind == "clip" else {}),
            "style": style_for(p, kind, target_id), "film_style": style_for(p), "accepted": accepted(p, kind, target_id, recipe, built),
            "history": list(reversed(s.get("history") or [])), "plan": shot_plan(p, target_id) if kind in ("clip", "still") else None, "craft": craft}
