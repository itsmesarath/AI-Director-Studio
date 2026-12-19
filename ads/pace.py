"""Pace: why a clip looks slow, and the words that keep it at real speed.

Every take was a true 24 fps file, so it
was not playback. MiniMax H3 fills the length it is given: a shot with too little to do for its length has each beat
stretched (The Red Kite S04: 11.5 s for four small beats), words that ask for slowness ("smiles slowly") are taken at
their word, and events said only in order ("then") are spread evenly over the clip. So:
  - every clip prompt the app writes says the pace once (`sentence`), unless the shot's own words ask for slow motion;
  - a cut's action is split into its beats (`beats`): each sentence, and each "then" clause, that has someone do
    something. A sentence that only says where someone is or how something looks ("Meera sits on the parapet", "The
    mending is finished") is not a beat. Nothing is invented: a beat is words the shot already has;
  - `timed` writes "At about N seconds, ..." before each beat after the first, the times spread by the beats' words over
    the cut and ending before it does (MiniMax's own method gives each event its time);
  - `note` says, as advice, when a shot is long for what happens in it.
Pure: reads the project dict. Advice only: nothing here blocks a run.
"""
import re

from . import lint as LN

PACE = "Everyone moves at natural, real-time speed, as in live action."
# a shot whose own words ask for a slow movement keeps them; the rest of it is at real speed
PACE_BUT_SLOW = "Apart from what the words call slow, everyone moves at natural, real-time speed, as in live action."
PACE_SENTENCES = (PACE, PACE_BUT_SLOW)
SLOW_MOTION = re.compile(r"\b(?:slow[- ]?motion|slo[- ]?mo|in slow time)\b", re.I)
SLOW_WORDS = re.compile(r"\b(?:slow|slowly|slower|gently|gentle|drift(?:s|ing|ed)?|linger(?:s|ing|ed)?|unhurried(?:ly)?|leisurely|languid(?:ly)?|"
                        r"gradual(?:ly)?|lazily|lazy)\b", re.I)

# The note (advice): more than this many seconds per beat reads as slow, or one beat held longer than PACE_ONE_BEAT_S.
# The Red Kite (2026-11-20): S04 at 11.5 s for 4 beats (2.9 s each, "about 3 s" in the note's words) and S02 at 8 s for
# a climb and a stop around one short line (2.75 s each) were slow on the screen. A shot with no beat at all (everyone
# only where they are) is one held moment: it is slow past PACE_ONE_BEAT_S too.
PACE_SLOW_PER_BEAT_S = 2.5
PACE_ONE_BEAT_S = 5.0
PACE_PER_BEAT_S = 2.0  # what the note suggests per beat: a beat at natural speed
BREATH_S = 0.5  # after a spoken line
# The times written into a cut: the last beat starts at least END_GAP_S before the cut ends, and beats start at least
# MIN_GAP_S apart; a cut too short for that keeps its words untimed.
END_GAP_S, MIN_GAP_S = 1.0, 0.5

_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'“‘(])")
# a full stop after a title or an initial does not end the sentence ("Mr. Rao opens the door")
_ABBR = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Smt|Sri|Shri|Mt|Jr|Sr|Prof)|(?:^|\s)[A-Z])\.$")
_THEN = re.compile(r"(,?\s+(?:and\s+)?then\s+)", re.I)
_LEAD_THEN = re.compile(r"^then\s*,?\s+", re.I)
# a sentence about the frame itself, not about anyone in it
_ABOUT_FRAME = re.compile(r"^(?:the|this) (?:shot|frame|camera|picture|view|clip|framing)\b", re.I)
# verbs that say where someone is or how something is: a sentence whose first verb is one of these is not a beat
STATE_VERBS = {"is", "are", "was", "were", "sits", "sit", "kneels", "kneel", "stands", "stand", "lies", "lie", "stays", "stay", "rests", "rest",
               "hangs", "hang", "waits", "wait", "remains", "remain", "wears", "wear", "has", "have", "perches", "perch", "leans", "lean"}
# leans is a pose when said with "against"/"on" ("leans against the wall"); "leans toward the kite" is a movement
_POSE_LEAN = re.compile(r"\bleans? (?:against|on|back against)\b", re.I)
DETERMINERS = {"the", "a", "an", "his", "her", "their", "its", "one", "both", "only", "more", "all", "some", "this", "that", "these", "those"}
_NOT_VERBS = {"his", "hers", "its", "this", "was", "us", "as", "is", "has", "yes", "less", "across", "towards", "always", "plus", "thus",
              "perhaps", "whereas", "unless", "afterwards", "sideways", "upwards", "downwards", "glasses", "trousers", "pyjamas", "spectacles"}
# a plural subject takes a verb with no -s ("Meera and Dadu look up", "they run"): a clause that starts on one is read as a beat
_PLURAL = re.compile(r"^(?:they|we|both|the two|(?:[\w'’]+\s+){0,2}and\s+[\w'’]+)\b", re.I)
# the suggested length (note): each later verb of a beat ("picks up the spool, draws thread, ties it and pulls the knot") adds this
EXTRA_VERB_S = 0.5
# a later verb that says the line ("... catches his breath and says the line") is the line's time, counted with the speech
SPEECH_VERBS = {"says", "asks", "speaks", "calls", "whispers", "shouts", "replies", "answers", "murmurs", "sings", "adds", "tells"}


def _words(s):
    return len(str(s or "").split())


def _verb(t):
    """Does this one word read as a verb said of someone ("sets", "smooths")?"""
    return len(t) > 2 and t.endswith("s") and not t.endswith("ss") and not t.endswith("'s") and t not in _NOT_VERBS


def _first_verb(sentence):
    """The first word that reads as a verb (a state verb, or a word in -s after the subject) -> lower case, or ""."""
    raw = str(sentence).split()
    toks = [t.strip(",;:.!?\"'“”‘’()").lower() for t in raw]
    # a capitalised first word is the subject ("Meera", "The pots"); a clause after "then" starts on its verb ("holds it up")
    for i, t in enumerate(toks[1:] if raw and raw[0][:1].isupper() else toks, 1 if raw and raw[0][:1].isupper() else 0):
        if t in STATE_VERBS:
            return t
        if _verb(t):
            if i + 1 < len(toks) and toks[i + 1] in STATE_VERBS:  # "the pots are": a plural subject
                continue
            return t
    return ""


def _later_verbs(s):
    """The verbs that start a later piece of a sentence, after a comma or "and" ("..., sets the glue pot down and takes the
    kite" -> ["sets", "takes"]); state verbs are not counted."""
    later = [x.split()[0].strip(",;:.!?\"'“”‘’()").lower() for x in re.split(r",\s*(?:and\s+)?|\s+and\s+", s)[1:] if x.split()]
    return [t for t in later if _verb(t) and t not in STATE_VERBS]


# A sentence that says how the whole shot is ("the wind blows hard all the way through", "from the very first frame a
# storm rages") is not a moment in it: timing it ("At about 4 seconds, the wind blows hard all the way through") tells the
# engine to start it late (backwater_rain S01, 2026-11-21: the AI rightly moved that time, and the refine was refused).
_WHOLE_SHOT = re.compile(r"\b(?:throughout|all the way through|the whole (?:shot|clip|time|way)|for the whole|from the (?:very )?(?:first frame|start|beginning)"
                         r"|the entire (?:shot|clip)|all along|till the end|until the end|to the (?:very )?end|never stops?|keeps? going)\b", re.I)
TIMES_IN = re.compile(r"\b[Aa]t about \d+(?:\.\d+)? seconds?\b")
_TIME_LEAD = re.compile(r"\b[Aa]t about \d+(?:\.\d+)? seconds?,?\s*")


def strip_times(text):
    """A cut's words without any "At about N seconds" the app or an AI put in: what timed() reads to set them again."""
    s = " ".join(str(text or "").split())
    s = re.sub(r",\s*then,\s*at about \d+(?:\.\d+)? seconds?,\s*", ", then ", s, flags=re.I)
    s = re.sub(r"\bThen,\s*at about \d+(?:\.\d+)? seconds?,\s*", "Then ", s)
    s = _TIME_LEAD.sub(lambda m: "", s)
    s = re.sub(r"\.(\s*\.)+", ".", s)  # "threads.. A crow": a time taken out between two full stops
    s = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), s)
    return s


def is_beat(sentence):
    """Does this sentence (or clause) have someone or something do something? A sentence about the whole shot does not."""
    from . import compile as CP  # here: compile reads this module
    s = _LEAD_THEN.sub("", " ".join(str(sentence or "").split()))
    if not s or _ABOUT_FRAME.match(s) or _WHOLE_SHOT.search(s):
        return False
    if CP.CHANGES.search(s):  # "stands up", "turns", "picks up": a change, whatever the first verb
        return True
    v = _first_verb(s)
    if not v:  # no verb in -s: a fragment of a word or three ("Silence.", "right; nothing") has nobody do anything; longer
        # words without one are read as a beat ("Leaves move across the cave mouth", "one small figure moving through it")
        return _words(s) > 3 or bool(_PLURAL.match(s))
    if v in ("leans", "lean"):
        return not _POSE_LEAN.search(s)
    if v not in STATE_VERBS:
        return True
    # "Dadu kneels beside the parapet, sets the glue pot down and takes the kite": a later verb after a comma or "and"
    return bool(_later_verbs(s))


def _sentences(a):
    out = []
    for s in _SENT.split(a):
        if out and _ABBR.search(out[-1]):  # "Mr." / "J.": the same sentence goes on
            out[-1] += " " + s
        else:
            out.append(s)
    return out


def _parts(action):
    """A cut's action -> [{text, orig, beat, sep}], in order: each sentence, and each "then" clause of a sentence. `text`
    is the words without a leading "Then"; `orig` keeps it; `sep` is the words that joined a "then" clause to the clause
    before it (", then "), None for a sentence of its own. A "then" clause stays in its sentence when written out
    (`timed`): it may have no subject of its own ("looks out at the sea, then turns his head")."""
    a = " ".join(str(action or "").split())
    if not a:
        return []
    if re.search(r"[\"“”]", a):
        return [{"text": a, "orig": a, "beat": is_beat(a), "sep": None}]
    out = []
    for s in _sentences(a):
        bits = _THEN.split(s)  # [clause, separator, clause, separator, ...]
        parts = []
        for k in range(0, len(bits), 2):
            orig = bits[k].strip()
            x = _LEAD_THEN.sub("", orig)
            if not x:
                continue
            sep = bits[k - 1] if k else None
            if parts and sep and (x.split()[0].lower() in DETERMINERS or not is_beat(x)):
                # "..., then his shoulders" / "..., then right": more of the same picture, not a new beat
                parts[-1]["text"] += sep + x
                parts[-1]["orig"] += sep + orig
            else:
                parts.append({"text": x, "orig": orig, "sep": sep if parts else None})
        for x in parts:
            x["beat"] = is_beat(x["text"])
        out += parts
    return out


def beats(action):
    """A cut's action -> [(the words, is it a beat)], in order: each sentence, and each "then" clause of a sentence.
    Words in quotation marks are a line, not beats: an action that quotes words is left whole (one part)."""
    return [(x["text"], x["beat"]) for x in _parts(action)]


def count(action):
    return sum(1 for _, b in beats(action) if b)


def _end(s):
    s = s.rstrip()
    return s if s[-1:] in ".!?" else s + "."


def times(parts, t0, t1):
    """The start of each beat after the first, spread by the beats' words over [t0, t1] -> [t] (one per later beat),
    rounded to half seconds, or None when the cut is too short for them to be told apart."""
    bw = [_words(x) for x, b in parts if b]
    if len(bw) < 2:
        return None
    total, done, out = float(sum(bw)), 0, []
    for w in bw[:-1]:
        done += w
        t = round((t0 + (t1 - t0) * done / total) * 2) / 2.0
        t = max(t, (out[-1] if out else t0) + MIN_GAP_S)
        out.append(t)
    return out if out[-1] <= t1 - END_GAP_S else None


LOWER = {"the", "a", "an", "he", "she", "they", "it", "his", "her", "their", "its", "both", "everyone", "on", "in", "at", "as", "with", "from", "after"}


def _lower(s):
    """After "At about N seconds, ": a plain word loses its capital ("On the top step" -> "on the top step"); any other
    word keeps it (a name: "Meera leans")."""
    w = s.split()[0] if s.split() else ""
    return s[0].lower() + s[1:] if w.lower() in LOWER else s


def _subject_first(s):
    """Does this clause start on who does it (a name, "he", "the boy")? "very carefully takes ..." does not."""
    w = s.split()[0] if s.split() else ""
    return w[:1].isupper() or w.lower() in LOWER or w.lower() in DETERMINERS


def _at(t):
    return f"at about {t:g} second{'' if t == 1 else 's'}"


_D = re.compile(r"<d>(?:\[[^\]]*\]\s*)?(.*?)</d>", re.S)


def speech_in(sentences):
    """The speaking time of a cut's spoken sentences as the clip prompt writes them (each with its <d>words</d>), a breath
    after each; a voice from off screen is heard over what is seen and takes none of the action's time."""
    return sum(_words(m) / LN.WORDS_PER_S + BREATH_S for s in sentences or [] if "off-screen voiceover" not in s for m in _D.findall(s))


def timed(action, t0, t1, names=(), speech_s=0.0):
    """A cut's action with "At about N seconds, ..." before each beat after the first. The first beat, and what only
    says where someone is, keep their words; nothing is added that the action does not say. A beat that is a "then"
    clause keeps its place in its sentence (", then, at about N seconds, turns his head"). `speech_s`: the time the
    cut's spoken lines take after the action; the beats are spread over what is left. Untimed (the action as it was)
    when it has fewer than two beats or the cut is too short."""
    a = " ".join(str(action or "").split()).rstrip(".")
    parts = _parts(a)
    ts = times([(x["text"], x["beat"]) for x in parts], t0, t1 - max(0.0, float(speech_s or 0)))
    if not ts:
        return a
    out, k, seen = [], 0, False
    for x in parts:
        if x["beat"] and seen:
            if x["sep"] and out:
                out[-1] = _end(out[-1].rstrip(".") + x["sep"].rstrip() + f", {_at(ts[k])}, " + x["text"])
            elif x["orig"] != x["text"] and not _subject_first(x["text"]):  # "Then very carefully takes ...": no subject, so "Then" stays
                out.append(f"Then, {_at(ts[k])}, {_end(x['text'])}")
            else:
                at = _at(ts[k])
                out.append(f"{at[0].upper() + at[1:]}, {_end(_lower(x['text']))}")
            k += 1
        elif x["sep"] and out:
            out[-1] = _end(out[-1].rstrip(".") + x["sep"] + x["orig"])
        else:
            w = x["orig"]
            out.append(_end(w[0].upper() + w[1:]) if out else _end(w))
        seen = seen or x["beat"]
    return " ".join(out).rstrip(".")


def shot_words(sh):
    """What the people of the shot do, in the shot's own words: its opening, each cut's action and each path."""
    return " ".join([str(sh.get("opens") or "")] + [" ".join([str(c.get("action") or "")] + [str(m.get("action") or "") for m in c.get("moments") or []]) for c in sh.get("cuts") or []]
                    + [str(v or "") for v in (sh.get("paths") or {}).values()])


def sentence(sh):
    """The pace sentence for this shot: PACE; PACE_BUT_SLOW when its own words ask for a slow movement (they are kept);
    "" when they ask for slow motion (the whole shot is slow, and saying otherwise would fight the words)."""
    w = shot_words(sh)
    if SLOW_MOTION.search(w):
        return ""
    return PACE_BUT_SLOW if SLOW_WORDS.search(w) else PACE


def _speech_s(sh, on_screen=False):
    """The speaking time of the shot's lines, a breath after each; `on_screen`: only the lines said in view (a voice from off
    screen is heard over what is seen and takes none of the action's time)."""
    return sum(_words(l.get("text")) / LN.WORDS_PER_S + BREATH_S for l in sh.get("lines") or []
               if str(l.get("text") or "").strip() and not (on_screen and l.get("off_screen")))


def _half(x):
    return round(x * 2) / 2.0


def measure(p, shot_id):
    """-> {actions, held, beats, seconds, speech_s, per_beat, slow, suggest_s, cuts_s, asked_slow}. Each cut is at least
    one beat: a cut whose words only say where everyone is is one held moment (`held`). A "<name> speaks" cut is speaking
    time, not a beat.
      - `suggest_s`: the length at natural speed: PACE_PER_BEAT_S a beat, EXTRA_VERB_S more for each later verb of a
        beat ("picks up the spool, draws thread, ties it and pulls the knot tight"), and the lines' speaking time;
      - `cuts_s`: the shortest length that keeps the shot's cuts where they are: its last cut's start and that cut's own
        time. When it is longer than `suggest_s`, the cuts have to move for the shot to be shortened;
      - `asked_slow`: the shot's own words ask for the slowness (slow motion, or a slow word in every beat and held
        moment: "The paper boat drifts between floating lanterns"). It is not called slow then."""
    from . import compile as CP
    sh = p["shots"][shot_id]
    length = float(sh.get("length_s") or 0)
    names = CP.person_names(p, sh)
    cuts = sh.get("cuts") or []
    acts, held, extra, units, slow_units, floor = 0, 0, 0, 0, 0, 0.0
    need = []  # each cut's own time at natural speed
    for c in cuts:
        a = " ".join(str(c.get("action") or "").split()).rstrip(".")
        if not a or CP._speaks(a, names):
            need.append(None)
            continue
        bs = [x["text"] for x in _parts(a) if x["beat"]]
        own = len(bs)
        for m in c.get("moments") or []:  # a moment inside the cut is at least one beat of it, and the shot lasts past it
            ma = " ".join(str(m.get("action") or "").split()).rstrip(".")
            bs += [x["text"] for x in _parts(ma) if x["beat"]] or ([ma] if ma else [])
            floor = max(floor, float(m.get("at") or 0) + PACE_PER_BEAT_S)
        more = sum(1 for x in bs for v in _later_verbs(x) if v not in SPEECH_VERBS)
        acts += len(bs)
        held += 0 if own else 1
        extra += more
        units += len(bs) or 1
        slow_units += sum(1 for x in bs if SLOW_WORDS.search(x)) if bs else (1 if SLOW_WORDS.search(a) else 0)
        need.append(max(1, len(bs)) * PACE_PER_BEAT_S + more * EXTRA_VERB_S)
    n = acts + held
    speech = _speech_s(sh)
    free = max(0.0, length - speech)
    per = free / n if n else 0.0
    asked = bool(SLOW_MOTION.search(shot_words(sh))) or (units > 0 and slow_units == units)
    slow = bool(n) and not asked and ((n == 1 and free > PACE_ONE_BEAT_S) or (n > 1 and per > PACE_SLOW_PER_BEAT_S))
    suggest = max(LN.MIN_CLIP_S, _half(n * PACE_PER_BEAT_S + extra * EXTRA_VERB_S + speech), _half(floor))  # never shorter than its last moment and a beat
    cuts_s = suggest
    if len(cuts) > 1:
        last = need[-1]
        if last is None:  # a "speaks" cut: its line's time
            said = [l for l in sh.get("lines") or [] if str(l.get("text") or "").strip() and not l.get("off_screen")]
            last = (_words(said[-1]["text"]) / LN.WORDS_PER_S + BREATH_S) if said else PACE_PER_BEAT_S
        cuts_s = max(suggest, _half(float(cuts[-1].get("start") or 0) + last))
    return {"actions": acts, "held": held, "beats": n, "seconds": length, "speech_s": round(speech, 2), "per_beat": round(per, 2),
            "slow": slow and suggest < length, "suggest_s": suggest, "cuts_s": cuts_s, "asked_slow": asked}


def _about(x):
    return f"{int(x + 0.5)}"


def _count(n, one, many):
    return f"{n} {one if n == 1 else many}"


def note(p, shot_id):
    """The advice when a shot is long for its action, or "": "S04 is 11.5 s for 4 actions, about 3 s each: it will look
    slow. Shorten the shot to about 10.5 s, or give it more to do (Edit the shot)." When the shot's cuts start too late
    for that length, the advice says to move them earlier (shortening alone would leave a cut after the clip's end)."""
    m = measure(p, shot_id)
    if not m["slow"]:
        return ""
    what = "one action" if (m["actions"], m["held"]) == (1, 0) else " and ".join(x for x in [_count(m["actions"], "action", "actions") if m["actions"] else "",
                                     _count(m["held"], "held moment", "held moments") if m["held"] else ""] if x)
    speech = f" and about {_about(m['speech_s'])} s of speech" if m["speech_s"] >= 1 else ""
    each = "" if m["beats"] < 2 else f", leaving about {_about(m['per_beat'])} s for each" if speech else f", about {_about(m['per_beat'])} s each"
    if m["cuts_s"] <= m["suggest_s"]:
        do = f"Shorten the shot to about {m['suggest_s']:g} s"
    elif m["cuts_s"] <= m["seconds"] - 1:  # shortening alone gains a second or more; moving the cuts gains the rest
        do = f"Shorten the shot to about {m['cuts_s']:g} s, or to about {m['suggest_s']:g} s with its cuts moved earlier"
    else:
        do = f"Move its cuts earlier and shorten it to about {m['suggest_s']:g} s"
    return f"{shot_id} is {m['seconds']:g} s for {what}{speech}{each}: it will look slow. {do}, or give it more to do (Edit the shot)."
