"""Review with the craft's eyes (plan section 25, step 8): the Look for list and the score sheet, page text for a person.

Both come from digest D4 (craft_digest/review.md), written in the Studio's words from the filmmaker's filmmaking-fundamentals
skill (its after-run checklist and its critique rubric). D4 is shown in review mode and sent to no model: this module is
its one reader, and nothing here builds a prompt or a request.

A score sheet is kept as a dated note at project level, `score_sheets[scene id]`: a list, newest last, of
{id, at, title, scores, fixes, note}. Not in the scene, so a new plan (which replaces the scenes) and the Bin leave the
notes where they are; `title` says what the scene was called when it was scored. Additive: a project made before has no
`score_sheets` and opens as it was. A sheet is never replaced or deleted, and a score changes no state: a take, a still
and a clip are kept or rejected only by the owner's own press. "A score is advice: a person decides."
"""
import datetime as _dt
import re
import uuid

from . import craft as CR
from . import project as PR

KEY = "score_sheets"
# the Look for lines, in D4's order; each is also a reason a take can be rejected for (shotruns.REASONS)
LOOK = ("face", "shape", "hands", "people", "physics", "sides", "camera", "end", "feeling", "colour", "sound")
# the score sheet's ten lines, in D4's order
LINES = ("intent", "geography", "shots", "cuts", "staging", "payoff", "light", "pacing", "continuity", "artefacts")
FLOOR, HIGHER = 3, {"continuity": 4, "artefacts": 4}  # the skill's pass rule; D4 says it in words (a test holds them equal)
ADVICE = "A score is advice: a person decides."
FIX_CHARS, NOTE_CHARS = 200, 400


def _parts():
    """D4 cut into its parts by their capital headings -> {heading: [paragraphs]}."""
    parts, now = {}, None
    for para in re.split(r"\n\s*\n", CR.digest("review")):
        para = para.strip()
        if para and para == para.upper() and re.search(r"[A-Z]", para) and "\n" not in para:
            now = para
            parts[now] = []
        elif para and now:
            parts[now].append(para)
    return parts


def page():
    """What review mode shows: the Look for list (with the words before and after it) and the score sheet (its words,
    the ten lines with what 1, 3 and 5 look like, the pass rule and the advice). Read from D4 each time it is asked for."""
    parts = _parts()
    look = parts.get("LOOK FOR") or []
    items = [m for para in look for m in re.findall(r"^- ([^:\n]+): (.+)$", para, re.M)]
    plain = [para for para in look if not para.startswith("- ")]
    sheet = parts.get("THE SCORE SHEET") or []
    rows = [m for para in sheet for m in re.findall(r"^- (.+?) \| (.+?) \| (.+?) \| (.+)$", para, re.M)]
    words = [para for para in sheet if not para.startswith("- ")]
    if len(items) != len(LOOK) or len(rows) != len(LINES):
        raise ValueError("The review digest could not be read: the pack's craft_digest/review.md is not as this Studio expects.")
    rule = next((para for para in words if para.startswith("Passes when")), "")
    return {"intro": plain[0] if plain else "", "after": plain[1] if len(plain) > 1 else "",
            "look_for": [{"id": i, "label": label, "text": text} for i, (label, text) in zip(LOOK, items)],
            "sheet": {"intro": words[0] if words and not words[0].startswith("Passes when") else "",
                      "lines": [{"id": i, "area": area, "at": {"1": one, "3": three, "5": five}} for i, (area, one, three, five) in zip(LINES, rows)],
                      "pass": {"floor": FLOOR, "higher": dict(HIGHER), "text": rule},
                      "advice": ADVICE}}


def _areas():
    return {x["id"]: x["area"] for x in page()["sheet"]["lines"]}


def _line(value, what, most):
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{what} is one line of words" if what != "The note" else "The note is words")
    s = " ".join(str(value or "").split())
    if len(s) > most:
        raise ValueError(f"{what} is {len(s)} characters; it holds {most}. Shorten it.")
    return s


def add(p, scene_id, scores, fixes=None, note=""):
    """Keep one score sheet for a scene, as a dated note. Every line is scored with a whole number from 1 to 5; a fix
    (one line, for any line of the sheet) and a note are optional. Everything is checked before anything is written.
    -> the sheet as kept. Changes nothing else in the project."""
    sc = PR.get_scene(p, scene_id)  # KeyError: no such scene
    areas = _areas()
    if not isinstance(scores, dict):
        raise ValueError("The scores could not be read.")
    if fixes is not None and not isinstance(fixes, dict):
        raise ValueError("The fixes could not be read.")
    for k in list(scores) + list(fixes or {}):
        if k not in areas:
            raise ValueError(f"The sheet has no line called {k}.")
    missing = [areas[k] for k in LINES if k not in scores]
    if missing:
        raise ValueError(f"Score every line first: {' and '.join([', '.join(missing[:-1]), missing[-1]] if len(missing) > 1 else missing)} "
                         f"{'have' if len(missing) > 1 else 'has'} no score yet.")
    for k in LINES:
        v = scores[k]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
            raise ValueError(f"A score is a whole number from 1 to 5: {areas[k]} has "
                             + (f'"{v}", which is words.' if isinstance(v, str) else f"{v}."))
    said = {k: _line(v, f"The fix for {areas[k]}", FIX_CHARS) for k, v in (fixes or {}).items()}
    entry = {"id": uuid.uuid4().hex[:12], "at": _dt.datetime.now().isoformat(timespec="seconds"), "title": sc.get("title") or "",
             "scores": {k: scores[k] for k in LINES}, "fixes": {k: said[k] for k in LINES if said.get(k)},
             "note": _line(note, "The note", NOTE_CHARS)}
    if not isinstance(p.get(KEY), dict):
        p[KEY] = {}
    if not isinstance(p[KEY].get(sc["id"]), list):
        p[KEY][sc["id"]] = []
    p[KEY][sc["id"]].append(entry)
    return entry


def of(p, scene_id):
    """The sheets kept for this scene id, oldest first. Read only. An entry damaged by hand reads as no sheet."""
    every = p.get(KEY)
    ds = every.get(str(scene_id)) if isinstance(every, dict) else None
    return [d for d in ds if isinstance(d, dict) and isinstance(d.get("scores"), dict)] if isinstance(ds, list) else []
