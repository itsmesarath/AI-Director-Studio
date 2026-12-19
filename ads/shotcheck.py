"""What in a shot's own words, or in a prompt typed over them, does not agree (Phase A of the plan of 2026-11-24).

Every check is advice in plain words: nothing here blocks a run or changes a word. Pure: reads the project only.

  - camera cuts: each later cut is a camera cut, and H3 cuts there (it follows timed shots in one prompt very well);
  - H3 labels typed or pasted into a field (overall_soundscape:, non_diegetic_music:, [Shot 1], a stamp): the app writes
    the fields, so the label would be said twice (Temple pond S01's Sound, 2026-11-24);
  - a typed prompt against the Library and the film's look: an age that is not the Library's, the film's look missing
    (Temple pond S01, takes 2 to 6: "about 24" where the Library says "about seventy");
  - Placement against the action: faces the camera while the words have them gaze or look off to a side.
"""
import copy
import re

from . import project as PR

LABELS = re.compile(r"\b(overall_soundscape|non_diegetic_music|integrated_multimodal_description|subject_definitions|retention_analysis"
                    r"|detailed_description|summary)\s*:|\[Shot \d+\]|\bAt \d\d:\d\d\.\d{3}\b|</?d>|<Picture \d+>", re.I)
_MUSIC = re.compile(r"\bnon_diegetic_music\s*:\s*", re.I)
_SOUND = re.compile(r"\boverall_soundscape\s*:\s*", re.I)

_NUMS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
         "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
         "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_AGE = re.compile(r"\b(?:of\s+)?(?:about|around|aged|age)\s+((?:\d{1,3})|(?:[a-z]+(?:[- ][a-z]+)?))\b(?:\s+years?)?", re.I)
_GAZE = re.compile(r"\b(?:gaz|look|star|glanc|peer|watch)\w*\b[^.;]{0,60}?\b(?:frame (left|right)|to the (left|right)|(away))\b", re.I)


def _num(word):
    w = str(word or "").lower().replace("-", " ").split()
    if not w:
        return None
    if w[0].isdigit():
        return int(w[0])
    if all(x in _NUMS for x in w[:2]):
        return sum(_NUMS[x] for x in w[:2])
    return _NUMS.get(w[0])


def _age(text):
    """The first age a description gives ("a village woman of about seventy" -> 70), else None."""
    for m in _AGE.finditer(str(text or "")):
        n = _num(m.group(1))
        if n is not None and 1 <= n <= 120:
            return n
    return None


def _near(text, name, span=220):
    """The words after each mention of a name, where a prompt describes that person."""
    t = str(text or "")
    return " ".join(t[m.start():m.start() + span] for m in re.finditer(re.escape(name), t))


def camera_cuts(p, shot_id):
    """One sentence when a shot has more than one camera cut, with where H3 cuts. Advice."""
    cuts = p["shots"][shot_id].get("cuts") or []
    if len(cuts) < 2:
        return []
    at = ", ".join(f"{float(c.get('start') or 0):g} s" for c in cuts[1:])
    return [f"This makes {len(cuts)} shots inside one clip: H3 cuts the camera at {at}. If it is one continuous moment, use Make it one take."]


def field_texts(sh):
    """[(field words, text)] of every field of a shot (or of the fields a dialog sends) that H3 labels can be pasted into:
    Sound, Music, the opening, each cut, how it looks and each of its moments, the narration. Spoken lines are the app's to write."""
    found = [("Sound", sh.get("sound")), ("Music", sh.get("music")), ("As the shot opens", sh.get("opens"))]
    for i, c in enumerate(sh.get("cuts") or []):
        if not isinstance(c, dict):
            continue
        found.append((f"Cut {i + 1}", c.get("action")))
        found.append((f"Cut {i + 1}, how it looks", c.get("look")))
        found += [(f"Cut {i + 1}, moment {k + 1}", m.get("action")) for k, m in enumerate(c.get("moments") or []) if isinstance(m, dict)]
    narr = sh.get("narration")
    found += [("Narration", n) for n in (narr if isinstance(narr, (list, tuple)) else [])]
    return found


def labelled_fields(p, shot_id, sh=None):
    """[(field words, sentence)] for each of the shot's fields that holds an H3 label. `sh`: the fields to read in place of
    the saved shot (a preview's request, when it cannot be read as a shot)."""
    out = []
    for where, text in field_texts(sh if sh is not None else p["shots"][shot_id]):
        hit = LABELS.search(str(text or ""))
        if hit and where not in [w for w, _ in out]:
            out.append((where, f"{where} holds the H3 label \"{hit.group(0).strip()}\". The app writes H3's fields itself, so it would be said twice. "
                              f"Keep only the words: use Tidy the fields."))
    return out


# ---------------------------------------------------------------- Tidy the fields: the one tidy (Phase 2, step 1, 2026-11-26)
# The page's Tidy the fields (web/ads/editshot_logic.js, tidyFields) does exactly this; tests/fixtures/tidy_cases.json holds
# both to one table. A person's Save refuses a label (shotruns.save_shot); the writers that are not a person (the AI's
# words, a cloud plan, the importer) take labels out with tidy_writer and say so.
FIELD_HOLDS = 400  # Sound and Music (project.edit_shot): a field of exactly this many characters was cut by the old silent limit
_ENDS = ".!?\"')"


def _list(words):
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def strip_labels(text):
    """The words with H3's labels taken out: no space before a stop or a comma, none of them left at the start."""
    y = " ".join(LABELS.sub(" ", str(text or "")).split())
    y = re.sub(r"\s+([,.;:!?])", r"\1", y)
    return re.sub(r"^[\s,.;:]+", "", y).strip()


def _finish(text):
    """Sound or music as one line ending on one full stop."""
    y = re.sub(r"[\s.]+$", "", strip_labels(text))
    return y + "." if y else ""


def _tail(text):
    """The last words of a field the old silent limit cut mid-sentence (exactly FIELD_HOLDS characters, no stop at the
    end), else ""."""
    t = " ".join(str(text or "").split())
    if len(t) != FIELD_HOLDS or t[-1] in _ENDS:
        return ""
    at = max(t.rfind(". "), t.rfind("! "), t.rfind("? "))
    return " ".join((t[at + 2:] if at >= 0 else t).split()[-6:])


def _whole(text):
    """The words up to their last whole sentence, the cut-off words after it left out -> (words, True); with no sentence
    end in them, the words as they are, with no stop added -> (words, False)."""
    t = strip_labels(text)
    at = max(t.rfind(". "), t.rfind("! "), t.rfind("? "))
    return (_finish(t[:at + 1]), True) if at >= 0 else (t, False)


def tidy_fields(f):
    """The dialog's fields with H3's labels taken out -> {fields, removed, moved, held, tail, notes}.
    `f`: {sound, music, opens, cuts: [{action, look, moments: [{action}]}], narration: [..]}; `fields` is the same shape. Sound
    and Music end on one full stop, except a box whose last words the old 400 limit cut mid-word: those get no stop, and
    the box is named, so they still read as unfinished. Any other field is changed only when it holds a label. A music
    line pasted into Sound goes to Music when Music is empty (`moved`); else it is `held` for the owner to choose (Use it
    in Music, Leave it out), never dropped unsaid, and never with the cut-off words: those are left out of it, and said
    (review, 2026-11-26: "A sof." must not reach Music by two presses). `tail`: the cut-off words, wherever they sat.
    A cut or a moment that is not an object (an old project's odd shape) is left as it is."""
    out = copy.deepcopy(f)
    removed = []
    sound, music = str(f.get("sound") or ""), str(f.get("music") or "")
    ts, tm = _tail(sound), _tail(music)
    tail = ts or tm
    if LABELS.search(sound):
        removed.append("Sound")
    if LABELS.search(music):
        removed.append("Music")
    moved, held, held_cut, held_whole = False, "", "", False
    if _MUSIC.search(sound):
        sound, extra = _MUSIC.split(sound, 1)
        cut_off = ts if extra.strip() else ""  # the cut-off words end the music part, not Sound
        ts = "" if cut_off else ts
        if not extra.strip():
            pass
        elif not music.strip():
            music, moved, tm = extra, True, cut_off
        elif cut_off:
            (held, held_whole), held_cut = _whole(extra), cut_off
        else:
            held = _finish(extra)
    out["sound"] = strip_labels(sound) if ts else _finish(sound)
    out["music"] = strip_labels(music) if tm else _finish(music)
    if LABELS.search(str(f.get("opens") or "")):
        out["opens"] = strip_labels(f.get("opens"))
        removed.append("As the shot opens")
    for i, c in enumerate(out.get("cuts") or []):
        if not isinstance(c, dict):
            continue
        if LABELS.search(str(c.get("action") or "")):
            c["action"] = strip_labels(c.get("action"))
            removed.append(f"Cut {i + 1}")
        if LABELS.search(str(c.get("look") or "")):  # How it looks (plan section 25, step 5a)
            c["look"] = strip_labels(c.get("look"))
            removed.append(f"Cut {i + 1}, how it looks")
        for k, m in enumerate(c.get("moments") or []):
            if isinstance(m, dict) and LABELS.search(str(m.get("action") or "")):
                m["action"] = strip_labels(m.get("action"))
                removed.append(f"Cut {i + 1}, moment {k + 1}")
    narr = out.get("narration") or []
    if isinstance(narr, list) and any(LABELS.search(str(n or "")) for n in narr):
        out["narration"] = [strip_labels(n) if LABELS.search(str(n or "")) else n for n in narr]
        removed.append("Narration")
    notes = [f"Removed the H3 labels from {_list(removed)}."] if removed else []
    if moved:
        notes.append("Sound also held a music line; it is now in Music.")
    if held:
        notes.append(f"Sound also held a music line: '{held}'")
    if held_cut:
        notes.append(f"Its last words were cut off ('{held_cut}') and are left out of it." if held_whole
                     else f"Its last words look cut off ('{held_cut}'): finish or remove them once it is in Music.")
    for box, t in (("Sound", ts), ("Music", tm)):
        if t:
            notes.append(f"The last words of {box} look cut off ('{t}'): finish or remove them.")
    return {"fields": out, "removed": removed, "moved": moved, "held": held, "tail": tail, "notes": notes}


def tidy(sound, music):
    """Sound and music with H3 labels taken out (tidy_fields on those two) -> (sound, music)."""
    got = tidy_fields({"sound": sound, "music": music})["fields"]
    return got["sound"], got["music"]


def tidy_writer(sh, shot_id, notes, by):
    """For a writer that is not a person (the AI's words, a cloud plan, the importer): the shot's fields (a dict of the
    shape tidy_fields reads, changed in place) with H3's labels taken out, and a note naming the shot in `notes`. A music
    line it cannot place (Music already holds words) is left out, and said. Nothing is changed, not even a full stop, when
    no field holds a label. -> True when something was taken out."""
    got = tidy_fields({k: sh.get(k) for k in ("sound", "music", "opens", "cuts", "narration") if k in sh})
    if not got["removed"]:
        return False
    for k, v in got["fields"].items():
        if k in sh:
            sh[k] = v
    notes.append(f"{shot_id}: {by} held H3 labels in {_list(got['removed'])}; they were taken out.")
    if got["moved"]:
        notes.append(f"{shot_id}: its Sound also held a music line; it is now in Music.")
    if got["held"]:
        notes.append(f"{shot_id}: its Sound also held a music line, which was left out: '{got['held']}'")
    return True


def fit(text, limit):
    """Words held to `limit` characters by whole sentences -> (kept, the rest). A cut-off sentence reads as a mistake."""
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s, ""
    kept = ""
    for part in re.split(r"(?<=[.!?])\s+", s):
        if len(kept) + len(part) + 1 > limit:
            break
        kept = (kept + " " + part).strip()
    kept = kept or s[:limit].rsplit(" ", 1)[0]
    return kept, s[len(kept):].strip()


def prompt_against(p, shot_id, text, look=""):
    """Sentences where a prompt (typed or accepted) differs from the Library and the film: each person's age, the look.
    `look` is the film's look, or a list of looks any one of which the prompt may carry (Phase 1, F4: a prompt accepted in
    a Prompter style carries that style's look, on purpose; it is not out of date for that)."""
    sh = p["shots"][shot_id]
    out = []
    for u in sh.get("uses") or []:
        it = p["library"].get(u.get("item"))
        if not it or it.get("kind") != "person":
            continue
        lib_age = _age(PR.full_text(p, it["id"]) if hasattr(PR, "full_text") else it.get("description"))
        said = _age(_near(text, it["name"]))
        if lib_age and said and abs(lib_age - said) >= 8:
            out.append(f"The prompt makes {it['name']} about {said}; the Library describes {it['name']} as about {lib_age}. "
                       f"The picture keeps the Library's {it['name']}, so the clip may not match it.")
    looks = [" ".join(str(x or "").split()).rstrip(". ") for x in (look if isinstance(look, (list, tuple)) else [look])]
    looks = [x for x in looks if x]
    said = " ".join(str(text or "").split()).lower()
    if looks and text and not any(x[:48].lower() in said for x in looks):
        out.append("The prompt does not carry the film's look, which every other clip and picture of the film uses. "
                   "It was probably written before the look changed.")
    return out


def placement_against_action(p, shot_id):
    """Sentences where Placement (which way a person faces or looks) disagrees with the shot's own words."""
    sh = p["shots"][shot_id]
    words = " ".join([str(sh.get("opens") or "")] + [str(c.get("action") or "") for c in sh.get("cuts") or []])
    out = []
    for u in sh.get("uses") or []:
        it = p["library"].get(u.get("item"))
        if not it or it.get("kind") != "person":
            continue
        base = PR.base_of(p, it["id"]) if hasattr(PR, "base_of") else it["id"]
        facing = str((sh.get("facing") or {}).get(base) or (sh.get("facing") or {}).get(it["id"]) or "")
        looks = str((sh.get("looks") or {}).get(base) or (sh.get("looks") or {}).get(it["id"]) or "")
        near = _near(words, it["name"], 400)
        g = _GAZE.search(near)
        if not g:
            continue
        side = (g.group(1) or g.group(2) or "").lower()
        if facing.lower().startswith("toward the camera"):
            out.append(f"Placement has {it['name']} face toward the camera, and the words have {it['name']} look "
                       f"{'away' if g.group(3) else 'off to frame ' + side}. The still reads both; say one.")
        if side and "frame" in looks.lower() and side not in looks.lower():
            out.append(f"Placement has {it['name']} look {looks}, and the words have {it['name']} look to frame {side}.")
    return out


def notes(p, shot_id, prompt=None, look=None):
    """All of it, as plain sentences, for the run card and for Edit the shot. `prompt`: a typed or accepted prompt to hold
    against the Library and the look (left out: only the shot's own words are checked). `look`: the look it is held
    against (the film's when left out), or a list of looks any one of which it may carry."""
    style = (p.get("text") or {}).get("style") if look is None else look
    out = camera_cuts(p, shot_id) + [s for _, s in labelled_fields(p, shot_id)] + placement_against_action(p, shot_id)
    if prompt:
        out += prompt_against(p, shot_id, prompt, style)
    return out
