"""Kept words: an old accepted prompt's words put into Edit the shot's boxes (plan section 25, step 5c).

A prompt accepted in the Prompter before step 5 (Directed, Refined in a style, or wording kept as it was) is H3's whole
prompt: the app's own sentences and the AI's words in one text. Put its words in the boxes gives back only the AI's words,
cut by cut, for What happens, with a camera move moved to Camera (as Direct the words does, step 5a), and the sound and
the music for their boxes. Every sentence the app writes itself is taken out, since the app writes it again from the
fields and the Library and it would then be said twice: the film's look, the line on natural speed, the line that keeps
everyone shown with dignity (and a respect line), what compile._camera says of the camera, who is in the first frame
(frame_line) and who comes into view, the Library's detail sentences in every cut, the place and its light, a picture's
mark, a cut mark, a time, the framing a cut opens with. What is left goes through the one tidy of step 1 and is held to
1,000 characters a cut by whole sentences; every part left out is said in a note.

Reads only: nothing is saved here. The page puts the words in the boxes, unsaved, and Save the shot is the only write
(it asks first, as every change does, before the kept prompt stops being used). Pure: reads the project dict."""
import re

from . import compile as CP
from . import craft as CR
from . import links as LK
from . import pace as PC
from . import project as PR
from . import prompter as PM
from . import shotcheck as SC
from . import shotwords as SW
from . import styles as STY

LIMIT = PR.ACTION_CHARS  # What happens holds 1,000 characters a cut
FIELD = PR.SOUND_CHARS  # Sound and Music hold 400 each
NONE = "This shot's clip has no kept prompt: H3 already reads the words built from its fields."
STALE = ("This kept prompt was written for an earlier version of this shot, so it is not used, and its words are not put in the "
         "boxes. Read them under Kept words and copy what you want.")
PLAIN_UNREAD = ("This kept prompt is in plain paragraphs that were changed by hand, so the app cannot tell its cuts apart. "
                "Its words are shown under Kept words: copy what you want into the boxes.")
_TIME_LEAD = re.compile(r"^\s*at about \d+(?:\.\d+)? seconds?\s*(?:in\s*)?,?\s*", re.I)
_TIME_IN = re.compile(r",?\s*\bat about \d+(?:\.\d+)? seconds?\b(?:\s+in\b)?,?", re.I)
_PLACE = re.compile(r"^The place(?:, <Subject \d+>)?:", re.I)
_ENTERS = re.compile(r"\bcomes? into view\b", re.I)
_DIGNITY = re.compile(r"\bwith dignity\b", re.I)
# compile._camera's three forms ("The camera makes a slow push in.", "The camera: tilts up to the roof.", "The camera is
# drifting left.") and a reference clip's "Keep the camera locked off ..."
_APP_CAMERA = re.compile(r"^(?:The camera(?: makes an? |\s*:\s*| is (?=\w+ing\b))|Keep the camera\s+)(?P<rest>.+?)\.?$", re.I)
# a held camera sentence that goes on after its comma ("The camera holds a static shot, with the sandals sharp in the
# foreground ..."): the words after the comma are the AI's (focus, what stays soft) and stay in What happens
_HELD_ON = re.compile(r"^The camera (?:holds|stays|remains|keeps|is)\b[^,]*,\s*(?P<rest>\S.*)$", re.I)
# the AI's restatement of the app's opening ("held exactly as the opening picture sets it:"): the app says it already
_AS_OPENED = re.compile(r"^(?:held|kept|framed) exactly as the (?:opening|first) (?:picture|frame) (?:sets|shows|has|frames) it\s*[:,]\s*(?=\S)", re.I)
# an angle said after a size ("a close-up from a high angle", "a wide shot, seen from above", "a medium shot at eye level")
_ANGLE = r"(?:,?\s+(?:seen\s+)?(?:from|at)\s+(?:an?\s+)?(?:[\w'’-]+\s+){0,3}?(?:angle|level|height|view|above|below|overhead))?"
# what the app writes into Sound when the shot's Sound is empty (compile.build_clip): not the owner's words
_DEFAULT_SOUND = "The quiet ambience of the place."
_CUT_INTO = re.compile(r"^(?:the camera cuts to|then, about \d+(?:\.\d+)? seconds in, the picture cuts to)\s+", re.I)
_LEADS = ("One continuous shot at the size of the first frame", "The shot continues as one unbroken take from where the clip before ended, in ")
# what each kind of sentence is called in the note (in the order the note says them)
WHAT = {"look": "the film's look", "pace": "the line on natural speed", "anchor": "the line that starts the clip from its picture",
        "frame": "who is in the first frame", "enters": "who comes into view", "detail": "the Library's detail sentences",
        "dignity": "the line that keeps everyone shown with dignity", "framing": "the framing the cut opens with (Framing says it)",
        "camera": "what the camera does (Camera says it)", "pictures": "a picture's mark", "marks": "a cut mark or a time",
        "spoken": "a spoken line (the app writes each one)", "moments": "the moments, which keep their own boxes",
        "place": "the place and its light", "app": "other sentences the app writes from the Library, the place and the light"}


def _one(s):
    return " ".join(str(s or "").split())


def _key(s):
    return _one(s).rstrip(".!? ").lower()


def _cap(s):
    s = _one(s).lstrip(" ,;:")
    return s[:1].upper() + s[1:] if s else ""


def _sentence(s):
    s = _one(s)
    return s if not s or s[-1] in ".!?\"'" else s + "."


def _looks(p, acc):
    """The look sentences a kept prompt may open with: the film's, the one it was accepted in, every style's."""
    out = [(p.get("text") or {}).get("style"), (acc or {}).get("look")]
    try:
        out += [x.get("medium_line") for x in STY.load()["styles"]]
    except (OSError, ValueError, KeyError, TypeError):  # the styles cannot be read: the film's look and the kept one's are still known
        pass
    return [s for s in dict.fromkeys(_sentence(x) for x in out if _one(x)) if s]


def _labels(p, shot_id):
    """{item id: "<Subject n>"} for a clip from reference pictures, else None."""
    try:
        return {r["item"]: f"<Subject {r['k']}>" for r in CP.ref_plan(p, shot_id)["inputs"]} if LK.from_refs(p, shot_id) else None
    except (KeyError, ValueError, TypeError):
        return None


def _exact(p, shot_id, labels):
    """[(the app's own words, word for word, what they are)] for this shot as the app writes them now."""
    out = [(PM.ANCHOR, "anchor")] + [(s, "pace") for s in PC.PACE_SENTENCES]
    for carry in (False, True):
        out.append((CP.frame_line(p, shot_id, carry=carry), "frame"))
    if labels:
        try:
            out.append((CP.ref_frame_line(p, shot_id, labels), "frame"))
        except (KeyError, ValueError, TypeError):
            pass
    for lab in (None, labels):
        for lines in CP.enter_lines(p, shot_id, lab).values():
            out += [(s, "enters") for s in lines]
    return [(s, k) for s, k in out if _one(s)]


def _bare_text(text):
    """A built prompt as plain sentences: no alignment line, no field labels, no [Shot n] or cut stamps."""
    t = PM._FIELD.sub("\n", str(text or ""))
    t = PM._SHOT.sub(" ", t)
    t = re.sub(r"\bAt \d\d:\d\d\.\d{3},? the camera cuts to\s*", " ", t)
    return t


def _app_set(p, shot_id, form):
    """The keys of every sentence of the clip the app builds now, in that form (and the other, for a reference clip)."""
    out = set()
    for f in dict.fromkeys([form] + list(PM.FORMS)):
        try:
            if f not in PM.forms(p, shot_id):
                continue
            built = PM.built_text(p, shot_id, f)
        except (KeyError, ValueError, TypeError):
            continue
        head = PM._FIELD.search(built)
        out |= {_key(s) for s in PM._sentences(_bare_text(built[head.start():] if head else built))}
    return out


def _field_set(sh):
    """The keys of the shot's own words, sentence by sentence: what a kept prompt may hold of them is kept."""
    words = [sh.get("opens"), sh.get("action")]
    for c in sh.get("cuts") or []:
        words.append(c.get("action"))
    out = set()
    for w in words:
        out |= {_key(s) for s in PM._sentences(w)}
    return out


def _moment_set(cut):
    return {_key(s) for m in cut.get("moments") or [] for s in PM._sentences(m.get("action"))}


def _lead_off(body, cut, names, notes_of):
    """The framing a cut's words open with, taken off: the app says it from Framing ("A medium wide shot of Latha from the
    first frame: ..."; an AI's "A medium wide shot of Latha, held exactly ...")."""
    t = _one(body)
    if _CUT_INTO.match(t):  # "the camera cuts to": the app writes each cut's mark
        t = _CUT_INTO.sub("", t)
        notes_of.add("marks")
    size, framed = CP._framed(cut, names)
    tries = [re.escape(x) for x in _LEADS] + [re.escape(framed), re.escape(size)]
    sizes = "|".join(re.escape(v) for v in sorted(set(CP.SIZE_PHRASE.values()), key=len, reverse=True))
    who = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True) if n)
    tries.append(rf"(?:{sizes}){_ANGLE}(?: of (?:{who}))?" if who else rf"(?:{sizes}){_ANGLE}")
    out = None
    for rx in tries:
        m = re.match(rf"^(?:{rx})(?:,?\s+from the first frame)?\s*(?::|,)\s*(?=\S)", t, re.I)
        m = m or re.match(rf"^(?:{rx})(?:,?\s+from the first frame)?\.\s*", t, re.I)  # a framing with no words after it
        if m:
            out = t[m.end():]
            break
    if out is None:  # the AI's "A close-up from a high angle of a worn pair of sandals ...": the size and angle are Framing's
        m = re.match(rf"^(?:{sizes}){_ANGLE}\s+of\s+(?=\S)", t, re.I)
        out = t[m.end():] if m else None
    if out is None:
        return _cap(t)
    notes_of.add("framing")
    return _cap(_AS_OPENED.sub("", _one(out)))


def _camera(sentence):
    """A sentence of what the camera does -> (Camera's words, held), or None when the camera is not its subject."""
    m = _APP_CAMERA.match(_one(sentence))
    if m:  # compile._camera's "The camera makes a slow push in." and "The camera: ...", a reference clip's "Keep the camera locked off ..."
        rest = m.group("rest").strip()
        return ("static", True) if re.match(r"^(?:locked|static)", rest, re.I) or CR._STATIC.search(rest) else (rest, False)
    return None


def _cut_words(p, shot_id, i, body, cut, ctx, notes):
    """One cut's kept words -> (What happens, [(the sentence, Camera's words, held)]), and what was left out, said."""
    out_of = set()
    moved = []
    t = body
    for s, kind in ctx["exact"] + [(x, "detail") for x in PM.detail_in(p, shot_id, body)] + [(x, "look") for x in ctx["looks"]]:
        if s and s in t:
            t = t.replace(s, " ")
            out_of.add(kind)
    t = _lead_off(t, cut, ctx["names"], out_of)
    kept = []
    moments = _moment_set(cut)
    for s in PM._sentences(t):
        s = _one(s)
        if "<d>" in s or "</d>" in s:
            out_of.add("spoken")
            continue
        if PM._PICTURE.search(s) or PM._SUBJECT.search(s):
            out_of.add("pictures")
            continue
        if PM._SHOT.search(s) or PM._ANY_STAMP.search(s) or PM._RANGE.search(s):
            out_of.add("marks")
            continue
        if _DIGNITY.search(s):
            out_of.add("dignity")
            continue
        if s.startswith("In the frame:"):
            out_of.add("frame")
            continue
        if _ENTERS.search(s):
            out_of.add("enters")
            continue
        if _PLACE.match(s):
            out_of.add("place")
            continue
        if any(s.startswith(x.rstrip(".")) for x in PC.PACE_SENTENCES):
            out_of.add("pace")
            continue
        core = s
        if _TIME_LEAD.match(core) or _TIME_IN.search(core):  # a beat's time: the app times the beats itself
            core = _cap(_TIME_IN.sub("", _TIME_LEAD.sub("", core)))
            out_of.add("marks")
        if not core:
            continue
        if _key(core) in moments:
            out_of.add("moments")
            continue
        cam = _camera(core)
        got = ([], cam[0], cam[1]) if cam else SW._split(core)
        if got:
            left, phrase, held = got
            on = _HELD_ON.match(core) if held and not left else None
            if on and "camera" not in on.group("rest").lower() and not SW._split(on.group("rest")):
                left = [_sentence(_cap(on.group("rest")))]  # the camera holds still; what the AI says after the comma stays
            moved.append((core, phrase, held))
            kept += [x for x in left if x]
            continue
        if _key(core) in ctx["app"] and _key(core) not in ctx["fields"]:
            out_of.add("app")
            continue
        kept.append(_sentence(core))
    if any(h for _, _, h in moved):
        out_of.add("camera")
    said = [WHAT[k] for k in WHAT if k in out_of]
    if said:
        notes.append(f"Cut {i + 1}: left out what the app writes itself: {SC._list(said)}.")
    return " ".join(kept), moved


def _boxed(text, limit, what, notes, thousands=True):
    kept, rest = SC.fit(text, limit)
    if rest:
        n = f"{limit:,}" if thousands else str(limit)
        notes.append(f"{what} holds {n} characters, so these words were left out: \"{rest[:240]}{'...' if len(rest) > 240 else ''}\"")
    return kept


def into_boxes(p, shot_id, text=None):
    """The words of the shot's kept clip prompt (its accepted prompt, or `text`), for Edit the shot's boxes.
    -> {words: {cuts: [{action, camera}], sound, music} or None, notes: [...]}: one cut for each of the shot's cuts, in
    order; a cut the kept prompt has no words for, or one that places a spoken line ("<name> speaks"), keeps its words."""
    sh = p["shots"][shot_id]
    acc = PM.accepted(p, "clip", shot_id) or {}
    text = str(acc.get("text") or "") if text is None else str(text)
    if not text.strip():
        raise ValueError(NONE)
    present = SW.present(p, shot_id)
    cuts = sh.get("cuts") or [{"action": sh.get("action") or ""}]
    notes = []
    ctx = {"names": CP.person_names(p, sh), "exact": _exact(p, shot_id, _labels(p, shot_id)), "looks": _looks(p, acc),
           "fields": _field_set(sh)}
    form = PM.form_of(text)
    ctx["app"] = _app_set(p, shot_id, form)
    if form == "fields":
        pr = PM.parse(text, said=PM.said_sentences(p, shot_id, "fields"))
        bodies = {}
        for s in pr["shots"]:  # parse took the spoken lines and the dignity line out of each body
            bodies.setdefault(s["n"], []).append(" ".join([s["body"]] + list(s.get("keep") or [])))  # the dignity line is read again, to be said in the note
        extra = sorted(n for n in bodies if not 1 <= n <= len(cuts))
        if extra:
            notes.append(f"The kept prompt has words for cut {', '.join(map(str, extra))}, which this shot does not have: they were left out.")
        segs = [" ".join(bodies.get(i + 1, [])) for i in range(len(cuts))]
        sound, music = pr["fields"].get("overall_soundscape", ""), pr["fields"].get("non_diegetic_music", "")
        if any(sh_["said"] for sh_ in pr["shots"]):
            notes.append("The spoken lines stay in Spoken lines: the app writes each one, with its speaker.")
    else:
        slots = acc.get("slots") if _one(acc.get("text")) == _one(text) and isinstance(acc.get("slots"), dict) else None
        slots = slots or PM._plain_slots(p, shot_id, text)
        if not slots or not isinstance(slots.get("cuts"), list):
            return {"words": None, "notes": [PLAIN_UNREAD]}
        segs = [str(x or "") for x in slots["cuts"]][:len(cuts)] + [""] * max(0, len(cuts) - len(slots["cuts"]))
        sound, music = slots.get("sound") or "", slots.get("music") or ""
    out = []
    for i, c in enumerate(cuts):
        now = present["cuts"][i]
        if CP._speaks(now["action"], ctx["names"]):
            notes.append(f"Cut {i + 1} keeps its words: it places a spoken line.")
            out.append({"action": now["action"], "camera": now["camera"]})
            continue
        action, moved = _cut_words(p, shot_id, i, segs[i], c, ctx, notes)
        cam = SW._with_moved(now["camera"], moved, i, "What happens", [])
        for said, phrase, held in moved:
            bad = SW.camera_fault(said)
            if bad:
                notes.append(f"Cut {i + 1}: \"{said[:90]}\" says what the camera does in words that {bad}; it was left out.")
            elif not held and phrase in cam:
                notes.append(f"Cut {i + 1}: \"{said[:90]}\" is what the camera does: it goes to Camera.")
        got = SC.tidy_fields({"cuts": [{"action": action}]})
        action = got["fields"]["cuts"][0]["action"]
        if got["removed"]:
            notes.append(f"Cut {i + 1}: the H3 labels were taken out.")
        if not action.strip():
            notes.append(f"Cut {i + 1}: the kept prompt holds no words of its own for this cut, so What happens keeps its words.")
            action = now["action"]
        out.append({"action": _boxed(action, LIMIT, f"Cut {i + 1}'s What happens", notes), "camera": cam})
    got = SC.tidy_fields({"sound": "" if _key(sound) == _key(_DEFAULT_SOUND) else sound, "music": "" if _key(music) in ("n/a", "none", "") else music})
    sound, music = got["fields"]["sound"], got["fields"]["music"]
    if got["removed"]:
        notes.append(f"The H3 labels were taken out of {SC._list(got['removed'])}.")
    sound = _boxed(sound, FIELD, "Sound", notes, thousands=False)
    music = _boxed(music, FIELD, "Music", notes, thousands=False)
    return {"words": {"cuts": out, "sound": sound, "music": music}, "notes": notes}
