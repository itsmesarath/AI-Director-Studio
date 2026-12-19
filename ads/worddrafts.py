"""Drafts of a shot's words (plan section 25, step 6; decision 2): what Direct every shot brings back.

Each answer the line paid for is kept here, at project level, as `word_drafts[shot id]`: a list, newest last, of
{id, at, ai, cost, built_sha, words, state, used_sha, ...}. Not in the shot: a new plan replaces the whole shots map
(story.apply_plan) and the Bin moves shots out and back, and a paid answer must outlive both. Nothing here is accepted,
saved into the shot's fields or run: the words wait in the shot's Edit the shot until the owner puts them in the boxes
and saves. A draft is never deleted. It is only marked:
- "waiting": written, not yet put in;
- "used": its words were put in and saved (`used_sha`: the build that Save made, carried on by the owner's own later
  saves of the shot, so words directed and then touched by hand stay done: `carry`);
- "set_aside": the owner pressed Set them aside;
- "unusable": the answer was paid for and could not be used (`why`, and the answer as it came, `answer`).
"Written for an earlier version" is read, never stored: the draft's `built_sha` is not the shot's build now.

A draft is done for a build when its `built_sha` or its `used_sha` is that build, set aside or not: a second press of
Direct every shot sends nothing for that shot (directall.todo). Words from Direct the shot in Edit the shot (or Direct
it again), saved, are kept the same way, as a used draft (`directed`), so the line knows that shot was directed.
A new plan, or a change made elsewhere (the Library, the film's look), is not a save of the shot: its drafts are then
written for an earlier version, and the line's card names the shot as directed before."""
import datetime as _dt
import uuid

from . import compile as CP
from . import cut as CUT
from . import prompter as PM

KEY = "word_drafts"
STATES = ("waiting", "used", "set_aside", "unusable")
NO_DRAFT = "There is no such draft of words for this shot. Open Edit the shot again."
USED = "These words were put in and saved already, so they cannot be set aside."
READ = ("the director skill", "the craft digest")  # what a draft says the model read besides the shot (label)


def build_sha(p, shot_id):
    """The SHA-256 of the clip prompt the app builds for this shot now (directall.built_now; the run card builds the
    same, tests/test_ads_phase2_pins.py). None when the shot is gone."""
    try:
        return PM._sha(CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id))["text"])
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def of(p, shot_id):
    """The drafts kept for this shot id, oldest first. Read only. An entry damaged by hand reads as no draft."""
    every = p.get(KEY)
    ds = every.get(shot_id) if isinstance(every, dict) else None
    return [d for d in ds if isinstance(d, dict)] if isinstance(ds, list) else []


def add(p, shot_id, draft):
    """Keep one draft for this shot id (the shot need not be in the film any more). -> the draft as kept."""
    d = dict(draft)
    d.setdefault("id", uuid.uuid4().hex[:12])
    d.setdefault("at", _dt.datetime.now().isoformat(timespec="seconds"))
    d.setdefault("state", "waiting")
    d.setdefault("used_sha", None)
    if not isinstance(p.get(KEY), dict):
        p[KEY] = {}
    if not isinstance(p[KEY].get(shot_id), list):
        p[KEY][shot_id] = []
    p[KEY][shot_id].append(d)
    return d


def _find(p, shot_id, draft_id):
    for d in of(p, shot_id):
        if d.get("id") == draft_id:
            return d
    return None


def done(p, shot_id, sha):
    """Whether a draft with words was written for this build, or its words, put in and saved, made it."""
    return bool(sha) and any(d.get("words") and sha in (d.get("built_sha"), d.get("used_sha")) for d in of(p, shot_id))


def set_aside(p, shot_id, draft_id):
    """Set them aside: the draft stays, marked, and the words are not offered again. -> the draft."""
    d = _find(p, shot_id, draft_id)
    if not d or not d.get("words"):
        raise ValueError(NO_DRAFT)
    if d.get("state") == "used":
        raise ValueError(USED)
    d["state"] = "set_aside"
    d["aside_at"] = _dt.datetime.now().isoformat(timespec="seconds")
    return d


def mark_used(p, shot_id, draft_id, sha):
    """Save the shot was pressed with this draft's words in the boxes: the draft is marked used with the build the save
    made. A draft that is not there (another page, an older version) is left alone: a Save is never refused for it."""
    d = _find(p, shot_id, draft_id)
    if not d or not d.get("words"):
        return None
    d["state"], d["used_sha"], d["used_at"] = "used", sha, _dt.datetime.now().isoformat(timespec="seconds")
    return d


def carry(p, shot_id, before, after):
    """The owner saved the shot by hand (no draft's words in the boxes): a draft whose words, put in and saved, made the
    build before this save carries on to the build after it. The words came from it; the owner's touch since is his.
    A new plan or a change made elsewhere never comes through here, so those leave the draft for an earlier version."""
    if not before or not after or before == after:
        return
    for d in of(p, shot_id):
        if d.get("state") == "used" and d.get("used_sha") == before:
            d["used_sha"] = after


def directed(p, shot_id, info, sha):
    """Words from Direct the shot (Edit the shot's own press, or Direct it again), saved: kept as a used draft, so the
    line knows the shot was directed. `info` is what the page sends ({ai, cost}); it names the label and nothing more.
    The words are the shot's as saved. -> the draft."""
    info = info if isinstance(info, dict) else {}
    cost = info.get("cost")
    cost = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0 else None
    sh = p["shots"][shot_id]
    words = {"cuts": [{k: c.get(k) or "" for k in ("action", "look", "camera")} for c in sh.get("cuts") or []], "sound": sh.get("sound") or ""}
    now = _dt.datetime.now().isoformat(timespec="seconds")
    return add(p, shot_id, {"ai": " ".join(str(info.get("ai") or "").split())[:80], "cost": cost, "by": "direct the shot", "read": [],
                            "built_sha": sha, "used_sha": sha, "state": "used", "used_at": now, "words": words})


def _day(at):
    try:
        t = _dt.datetime.fromisoformat(str(at))
    except ValueError:
        return ""
    return f"{t.day} {t:%b} at {t:%H:%M}"


def _money(cost):
    if cost is None:
        return "its price not known"
    return "under $0.01" if 0 < cost < 0.01 else f"about ${cost:.2f}"


def label(d):
    """"Directed by Claude Opus 5.5, with the director skill and the craft digest, on 27 Nov at 14:23, about $0.03" (the
    time tells two drafts of one day apart). An answer that could not be used was asked of the model, not directed."""
    read = [str(x) for x in d.get("read") or []]
    day = _day(d.get("at"))
    verb = "Asked of" if (d.get("state") == "unusable" or not d.get("words")) else "Directed by"
    where = " in Edit the shot" if d.get("by") == "direct the shot" else ""
    return (f"{verb} {d.get('ai') or 'the cloud AI'}{where}" + (f", with {' and '.join(read)}" if read else "")
            + (f", on {day}" if day else "") + f", {_money(d.get('cost'))}")


def status(d, sha):
    """waiting | set_aside | used | earlier (written for an earlier version, not put in) | unusable."""
    st = d.get("state") or "waiting"
    if st in ("used", "unusable"):
        return st
    if d.get("built_sha") != sha:
        return "earlier"
    return st


def listed(p, shot_id, sha):
    """Edit the shot's rows, newest first: {id, label, at, status, words, warnings, why, into, aside_ok, aside_at}.
    `into`: Put them in the boxes is offered (words written for the shot as saved, not yet used); `aside_ok`: Set them
    aside is offered (waiting)."""
    out = []
    for d in reversed(of(p, shot_id)):
        s = status(d, sha)
        out.append({"id": d.get("id"), "label": label(d), "at": d.get("at") or "", "status": s, "words": d.get("words"),
                    "warnings": list(d.get("warnings") or []), "why": d.get("why") or "", "aside_at": d.get("aside_at") or "",
                    "into": s in ("waiting", "set_aside"), "aside_ok": s == "waiting"})
    return out


def waiting(p):
    """The shots (in film order) whose newest usable draft waits for the owner, written for the shot as it is now: the
    Board stamps them "Words waiting"."""
    from . import project as PR  # here: project builds on nothing of this module, and this is read for the page only
    out = []
    if not isinstance(p.get(KEY), dict):
        return out
    for sid in PR.film_order(p):
        ds = [d for d in of(p, sid) if d.get("words")]
        if ds and (ds[-1].get("state") or "waiting") == "waiting" and ds[-1].get("built_sha") == build_sha(p, sid):
            out.append(sid)
    return out
