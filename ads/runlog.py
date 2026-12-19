"""The run log: one line per event in runs.jsonl, appended and never rewritten.

A run is started (what went in, engine, seed, size, the exact prompt) and then gets events: queued, running, done,
failed, cancelled. Reading folds the events into one record per run. Past runs give the minutes shown on a run card;
when there is no past run of that kind the answer is None, never a guess. Logging a run does not start one.
"""
import datetime as _dt
import json
import math
import os
import statistics
import time
import uuid

from . import project as PR

STATUSES = ("queued", "running", "done", "failed", "cancelled")


def _path(root, name):
    return os.path.join(PR.folder(root, name), "runs.jsonl")


def _append(root, name, rec):
    os.makedirs(PR.folder(root, name), exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    for i in range(PR.TRIES):  # Windows refuses the file for the moment another program has it: the same line, tried again
        try:
            with PR.locked(root, name), open(_path(root, name), "a+b") as f:
                # Preserve a torn final record, but never join the next event to it.
                prefix = b""
                if f.seek(0, os.SEEK_END):
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        prefix = b"\n"
                f.write(prefix + line.encode("utf-8"))
            return rec
        except PermissionError:
            if i == PR.TRIES - 1:
                raise
            time.sleep(PR.TRY_S)


def start(root, name, kind, target, engine, **fields):
    """kind: image | clip | sound. target: {"kind": library|still|clip, "id": ...}. Returns the run record."""
    rec = dict(fields, ev="start", id=uuid.uuid4().hex[:12], at=_dt.datetime.now().isoformat(timespec="seconds"),
               kind=kind, target=target, engine=engine, status="queued")
    return _append(root, name, rec)


def event(root, name, run_id, status, **fields):
    if status not in STATUSES:
        raise ValueError(f"unknown run status {status}: use one of {', '.join(STATUSES)}")
    return _append(root, name, dict(fields, ev="event", id=run_id, at=_dt.datetime.now().isoformat(timespec="seconds"), status=status))


def read(root, name):
    """All runs, oldest first, each with its latest status and the fields its events added."""
    return _fold(_path(root, name))


def _fold(path):
    """One log as runs. A line is read by itself: one that is not an object, or cannot be parsed for any reason (torn by
    a crash, bytes that are not text, brackets nested past what the parser takes), is skipped, and the lines round it
    still count."""
    runs, order = {}, []
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except (ValueError, RecursionError):
                continue  # a half-written last line after a crash is skipped, not fatal
            if not isinstance(e, dict) or not isinstance(e.get("id"), str):
                continue
            if e.get("ev") == "start":
                if e["id"] in runs:
                    continue  # a repeated start cannot reset progress or duplicate the run
                runs[e["id"]] = {k: v for k, v in e.items() if k != "ev"}
                order.append(e["id"])
            elif e.get("ev") == "event" and e["id"] in runs:
                runs[e["id"]].update({k: v for k, v in e.items() if k not in ("ev", "id", "at")}, updated=e.get("at"))
    return [runs[i] for i in order]


_all = {}      # run log file -> (its size, its time, its runs): a log is folded again only when it has changed
_failed = {}   # run log file -> when a read of it last failed: it is tried again, but not at every look
RETRY_S = 0.5  # how long a log that could not be read is left alone before the next try
_clock = time.monotonic
NUMBERS = ("seconds", "frames", "width", "height")


def _shaped(r):
    """Is this a run the estimates can count? Its target is an object and what it holds as numbers are finite numbers.
    Every film's log is read for every film's cards: a run of another shape counts for nothing, anywhere."""
    if not isinstance(r.get("target"), dict):
        return False
    return all(k not in r or r[k] is None or (isinstance(r[k], (int, float)) and not isinstance(r[k], bool) and math.isfinite(r[k])) for k in NUMBERS)


def read_all(root):
    """The runs of every project in the folder, oldest first by the time each started, each with `project`.
    The time a run takes and the memory it needs belong to this computer, not to one film: a new film has minutes on
    its run cards from the first press, because the films before it were made here too.
    It never raises. The project view asks for it often, so each log is read once and again only when it has changed.
    A log that cannot be read just now (another program holds it) is left out this time and read again at the next
    ask after a short pause, with what was last read from it standing in meanwhile: a failed read is never kept as
    the answer. Only runs of the right shape are handed on (_shaped). A run is counted once, by its id: a copy of a
    film brings its run log with it, and the same runs twice would weigh twice in every estimate (`projects` names
    every folder that holds the run). The runs are for reading: do not change them."""
    out, seen = [], {}
    try:
        names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    except OSError:
        names = []
    for n in names:
        path = os.path.join(root, n, "runs.jsonl")
        try:
            st = os.stat(path)
        except OSError:  # no log in this folder
            continue
        was = _all.get(path)
        if not was or was[:2] != (st.st_size, st.st_mtime_ns):
            if path not in _failed or _clock() - _failed[path] >= RETRY_S:
                try:
                    was = _all[path] = (st.st_size, st.st_mtime_ns, [dict(r, project=n) for r in _fold(path) if _shaped(r)])
                    _failed.pop(path, None)
                except Exception:  # not this film's trouble, and not for keeps: tried again after the pause
                    _failed[path] = _clock()
        for r in (was[2] if was else []):
            first = seen.get(r["id"])
            if first is None:
                seen[r["id"]] = r = dict(r, projects=(n,))
                out.append(r)
            elif n not in first["projects"]:
                first["projects"] += (n,)
    try:
        return sorted(out, key=lambda r: str(r.get("at") or ""))
    except Exception:
        return out


def _num(x):
    """A number a run wrote down, when it is one, finite and above nothing; else None. A log is read as it is found: a
    line that holds words where a number belongs counts for nothing, and does not stop a run card or the project view."""
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x > 0 else None


def _target(r):
    t = r.get("target")
    return t.get("kind", "library") if isinstance(t, dict) else None


def _done(runs, kind, engine=None):
    return [r for r in runs if r.get("status") == "done" and r.get("kind") == kind and (engine is None or r.get("engine") == engine) and _num(r.get("seconds"))]


def estimate_minutes(runs, kind, engine, frames=None):
    """Minutes a run like this took before on this machine (median of finished runs), scaled by length for clips. None if unknown.
    For a clip. A picture is timed by picture_minutes: what it costs depends on its size and on how many pictures go in."""
    done = _done(runs, kind, engine)
    if not done:
        return None
    if frames and all(_num(r.get("frames")) for r in done):
        return statistics.median(r["seconds"] / r["frames"] for r in done) * frames / 60.0
    return statistics.median(r["seconds"] for r in done) / 60.0


def pictures_in(r):
    """Prefer the submitted files over the number of sources in a composite."""
    order=(r.get("evidence") or {}).get("order") if isinstance(r.get("evidence"),dict) else None
    if isinstance(order,list):
        return len(order)
    return len(r.get("inputs") or []) if isinstance(r.get("inputs") or [], (list, tuple)) else 0


def picture_minutes(runs, target, size, pictures, engine=None):
    """Minutes a picture like this took before on this machine, or None when no run like it has finished here.
    Like it: the same kind of thing (`target`: still, or library), the same size, and the same number of pictures going
    in. A still made from four pictures takes more than twice as long as one made from one, and four times as long as
    a design from none, so a run of another kind, another size or another number of pictures is no guide: then the
    time is not known, which is better than a wrong minute. (The nearest number of pictures used to be borrowed: the
    first full-size still to finish would then have set the minute on every other still's card.)
    `engine` None: the engine of the newest such run that is not a six-panel character sheet. A six-panel character sheet (recipe "charsheet",
    refsheet.py) is a Library picture of one picture in, and its Fast size is a draft three-view sheet's, but another engine
    makes it: it is timed only when its own engine is asked for, so it never sets the minutes of an H3-Image picture."""
    try:
        w, h = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        return None
    done = [r for r in _done(runs, "image", engine) if _target(r) == target and (r.get("width"), r.get("height")) == (w, h)
            and (engine is not None or r.get("recipe") != "charsheet")]
    if done and engine is None:
        done = [r for r in done if r.get("engine") == done[-1].get("engine")]
    if not done:
        return None
    want = int(pictures or 0)
    same = [r["seconds"] for r in done if pictures_in(r) == want]
    return statistics.median(same) / 60.0 if same else None


def longest_done(runs, engine):
    """The longest clip that has finished with this engine (a clip quality, h3_<quality>): its run, or None.
    A longer clip than that has never been through this computer's memory at that quality."""
    done = [r for r in runs if r.get("status") == "done" and r.get("kind") == "clip" and r.get("engine") == engine and _num(r.get("frames"))]
    return max(done, key=lambda r: r["frames"]) if done else None


def last_like(runs, engine, width, height):
    """The newest finished run of this engine at this size that wrote down the memory it started with, or None."""
    for r in reversed(runs):
        if (r.get("status") == "done" and r.get("engine") == engine and (r.get("width"), r.get("height")) == (int(width), int(height))
                and isinstance(r.get("memory"), dict)):
            return r
    return None
