"""Bring a film that an earlier Studio planned up to date.

Three things were added to a plan on 2026-11-16, after the first film showed what goes wrong without them, and they
were only ever written when a plan was saved. A film planned before that has none of them, and a new plan is refused
once a shot has a still:
  - `first` on a shot: who is in view when it starts. Without it a still is asked to hold everyone the shot lists,
    people who come in later too.
  - `sheet` on a person: how the reference picture shows them. Without it a swarm or a crowd is framed as one standing
    figure and comes back as a person.
  - `size_cm` on a person or a thing. Without it nothing says a lantern is smaller than the child who carries it.

proposal(p) only reads: the shots with no list and the list the rule gives each (story.first_frame, the rule a plan is
written with), the people that read as a group, the people and things with no size. apply(p, choices) writes what was
chosen, and only words: nothing is made, queued or removed. A size the Studio guessed is written only when its own
tick is on: a guess never reaches a prompt unseen.

The rule reads names. It cannot tell "Anjana holding the baby" or "cradling a small cream bundle" from a shot the
newborn is not in: on the imported Hanuman episode it would have taken the newborn out of the first frame of five
shots and the clay lamp out of one. So a list that takes anyone out of view is never chosen by default: by default
every shot keeps everyone in view, which changes nothing that is made, and each shorter list is shown with who would
come in later, by name, for the owner to tick one by one.
"""
import copy

from . import VERSION
from . import links as LK
from . import lint as LN
from . import project as PR
from . import recipes as RC
from . import sizes as SZ
from . import story as ST

GROUP_SHEET = "The whole group together in one frame, seen from a little way off"  # proposed, and yours to change, for a person that reads as a group
SHEET_MAX = 200


def _everyone(p, sh):
    return [u["item"] for u in sh.get("uses") or [] if u.get("role") in PR.IN_A_SHOT and u.get("item") in p["library"]]


def _shots(p):
    """The shots that keep no first-frame list, in film order, each with the list the rule gives: whoever the shot's own
    sentence for its first moment (`opens`) or its first cut names. A shot that carries on from the clip before is left
    out: it has no still, and starts on that clip's last frames.
    `changes`: the rule's list is shorter than everyone (see the note at the top: never chosen by default).
    `sure` is False when those words name nobody though the shot has people or things: the rule would start the shot
    on the place alone, which is right for "Rain falls through the canopy" and wrong for "She smiles"."""
    out = []
    for sid in PR.film_order(p):
        sh = p["shots"][sid]
        if isinstance(sh.get("first"), list) or LK.carries(p, sid):
            continue
        everyone = _everyone(p, sh)
        first = [i for i in ST.first_frame(p, sh, opens=True) if i in everyone]
        cut = (sh.get("cuts") or [{}])[0]
        out.append({"id": sid, "scene": sh.get("scene"), "title": sh.get("title") or "", "opening": " ".join(str(cut.get("action") or sh.get("action") or "").split()),
                    "opens": " ".join(str(sh.get("opens") or "").split()),
                    "everyone": everyone, "first": first, "later": [i for i in everyone if i not in first],
                    "changes": len(first) < len(everyone), "sure": bool(first) or not everyone})
    return out


def _groups(p):
    """The people that read as a group (lint.GROUP_WORDS) and whose reference picture is still framed as one standing figure."""
    out = []
    for it in p["library"].values():
        if it["kind"] != "person" or it.get("base"):
            continue
        m = LN.GROUP_WORDS.search(it["name"] + " " + PR.full_text(p, it))
        if m and RC.sheet_line(p, it) == RC.SHEET:
            out.append({"id": it["id"], "name": it["name"], "word": m.group(0).lower(), "line": GROUP_SHEET})
    return out


def _sizes(p):
    """The people and things with no size of their own (a folder counts once): which have a guess, and which have none."""
    rows = []
    for it in p["library"].values():
        if it["kind"] in PR.IN_A_SHOT and not it.get("base"):
            cm, src = SZ.of(p, it["id"])
            if src != "set":
                rows.append({"id": it["id"], "name": it["name"], "cm": cm, "locked": bool(it.get("locked"))})
    # a locked item is not given a guess by one press (sizes.accept_guesses): it is said, and set in Library > Sizes
    return {"count": len(rows), "names": [r["name"] for r in rows],
            "guesses": [dict(r, word=SZ.cm_word(r["cm"])) for r in rows if r["cm"]], "none": [r["name"] for r in rows if not r["cm"]]}


def default_choices(prop):
    """What one press does when nothing is ticked in the dialog: every shot is settled with everyone in view, as now
    (where the rule's list is everyone that is also the rule's list), no sheet line and no guessed size. Nothing that
    is made changes. A list that would take someone out of view is only ever written on a tick of its own."""
    return {"first": {s["id"]: s["everyone"] for s in prop["shots"]}, "sheets": {}, "sizes": False}


def _stands(p, sid):
    """Does the shot's still stand, and does its kept clip? -> (bool, bool)"""
    return LK.still_state(p, sid)["state"] == "approved", LK.clip_state(p, sid)["state"] == "approved"


def _redo(p, first):
    """The shots whose approved still, and the shots whose kept clip, would read Needs redoing with these lists: it
    was made with someone in view who would now come in later. -> ([shot ids: the still], [shot ids: the kept clip]).
    Worked out on a copy of each shot; the project is not changed."""
    stills, clips = [], []
    for sid, ids in first.items():
        if sid not in p["shots"]:
            continue
        was = _stands(p, sid)
        if not any(was):
            continue
        q = dict(p, shots=dict(p["shots"], **{sid: copy.deepcopy(p["shots"][sid])}))
        PR.set_first(q, sid, ids)
        if was[0] and LK.still_state(q, sid)["state"] == "needs_redoing":
            stills.append(sid)
        if was[1] and LK.clip_state(q, sid)["state"] == "needs_redoing":
            clips.append(sid)
    return stills, clips


def seen(p):
    """Was this film's proposal answered by this Studio: brought up to date, or left as it is?"""
    return ((p.get("settings") or {}).get("upgrade") or {}).get("seen") == VERSION


def brief(p):
    """What every read of a project carries (api.view): how much there is to bring up to date, and whether to say so
    when the film is opened. `offer`: the plan was saved by an earlier Studio (story.apply_plan stamps `planned_with`),
    there is something to do, and nobody has answered yet. Light: no still is looked at here.
    `planned_with`: the Studio that saved this film's plan (its version), or None for a film planned before plans were
    stamped or brought in from the old app. `planned_here`: this Studio planned it, so the page does not say "an earlier
    Studio" of a film planned today (the rule planner writes no first-frame list and no size: there is still something
    to settle, and it is this Studio's own plan)."""
    shots, groups, sizes = _shots(p), _groups(p), _sizes(p)
    count = len(shots) + len(groups) + sizes["count"]
    return {"count": count, "shots": len(shots), "changes": sum(s["changes"] for s in shots), "sheets": len(groups), "sizes": sizes["count"],
            "made_with": p.get("made_with"), "planned_with": p.get("planned_with") or None, "planned_here": p.get("planned_with") == VERSION, "seen": seen(p), "offer": bool(count) and bool(p["shots"]) and not p.get("planned_with") and not seen(p)}


def proposal(p):
    """Everything there is to bring up to date, for the dialog. Reads only.
    -> {shots: [{id, scene, title, opening, opens, everyone, first, later, changes, sure}], sheets: [{id, name, word, line}],
        sizes: {count, names, guesses: [{id, name, cm, locked, word}], none: [names]}, redo: [shot ids], redo_clips: [shot ids],
        names: {id: name}} and
    what brief() gives, with its three counts replaced by these lists (`count`, `changes`, `offer`, `seen`, `planned_with`,
    `planned_here` stay).
    `redo`: the shots whose approved still would read Needs redoing if the shot took the rule's list; `redo_clips`: the
    shots whose kept clip would. The dialog counts those among the shots that are ticked."""
    out = brief(p)
    shots = _shots(p)
    out.update(shots=shots, sheets=_groups(p), sizes=_sizes(p), names={i: LK._name(p, i) for s in shots for i in s["everyone"]})
    out["redo"], out["redo_clips"] = _redo(p, {s["id"]: s["first"] for s in shots if s["changes"]})
    return out


def apply(p, choices):
    """Write what was chosen. choices: {"first": {shot id: [Library ids]}, "sheets": {person id: the line},
    "sizes": True to accept the Studio's guesses, "leave": True to change nothing and not be asked again}.
    Everything is checked first: when one part is wrong nothing is written. Words only.
    A size is the guess the dialog listed: the guesses are accepted before a sheet line is written, because a guess
    reads the item's words, its sheet line among them, and a line changed in the dialog would give a size nobody saw.
    -> {first: [shot ids], sheets: [ids], sizes: [ids], redo: [shot ids whose approved still now reads Needs redoing],
        redo_clips: [shot ids whose kept clip now reads Needs redoing], left}.
    (The route adds `backup`: the dated copy of the film as it was before the press.)"""
    if not isinstance(choices, dict):
        raise ValueError("What to bring up to date could not be read. Open Bring this film up to date again. Nothing was changed.")
    q = copy.deepcopy(p)
    done = {"first": [], "sheets": [], "sizes": [], "redo": [], "redo_clips": [], "left": bool(choices.get("leave"))}
    if not done["left"]:
        first = choices.get("first") or {}
        if not isinstance(first, dict) or not isinstance(choices.get("sheets") or {}, dict):
            raise ValueError("What to bring up to date could not be read. Open Bring this film up to date again.")
        was = {sid: _stands(q, sid) for sid in first if sid in q["shots"]}
        for sid, ids in first.items():
            if sid not in q["shots"]:
                raise KeyError(f"{sid} is not a shot of this film")
            if isinstance(q["shots"][sid].get("first"), list):
                raise ValueError(f"{sid} already says who is in view when it starts. Change it on the Board, under Who is in it. Nothing was changed.")
            if not isinstance(ids, (list, tuple)):
                raise ValueError(f"Who is in view when {sid} starts has to be a list. Nothing was changed.")
            PR.set_first(q, sid, ids)
            done["first"].append(sid)
        done["redo"] = [sid for sid in done["first"] if was[sid][0] and LK.still_state(q, sid)["state"] == "needs_redoing"]
        done["redo_clips"] = [sid for sid in done["first"] if was[sid][1] and LK.clip_state(q, sid)["state"] == "needs_redoing"]
        if choices.get("sizes") is True:  # before the sheet lines: the guess the dialog listed (see above)
            done["sizes"] = SZ.accept_guesses(q)
        for iid, line in (choices.get("sheets") or {}).items():
            it = q["library"].get(iid)
            if not it:
                raise KeyError(f"{iid} is not in the Library")
            if it["kind"] != "person":
                raise ValueError(f"{it['name']} is not a person: only a person's reference picture has such a line.")
            if not isinstance(line, str):
                raise ValueError(f"The line for {it['name']} has to be words. Nothing was changed.")
            line = " ".join(line.split()).rstrip(".:")[:SHEET_MAX]
            if line:
                it["sheet"] = line
                done["sheets"].append(iid)
    q.setdefault("settings", {})["upgrade"] = {"seen": VERSION, "at": PR._now()}
    p.clear()
    p.update(q)
    return done
