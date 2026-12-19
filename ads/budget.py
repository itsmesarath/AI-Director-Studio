"""What a film still costs in time, and what is free on this computer before a press. Reads only: nothing here starts,
stops or changes a run, and nothing here refuses one. It advises.

Time: every project's run log on this computer is read (runlog.read_all), because how long a picture or a clip takes
belongs to the machine and not to one film. budget() adds up what is left to make: the Library pictures, the stills,
and the clips at every clip quality that has a finished run here. Where no run like it has finished, the answer is
"not known", never a guess.

Memory: the runner can say what is free right now (its memory(): the graphics card's free and total memory and the
free RAM, in bytes, or None when it cannot tell). A run writes down the reading it started with. A run card then says
what is free now, and warns when that is less than the last finished run of this engine and size started with: on this
laptop every recorded clip was made with the card to itself, and it usually is not.
"""
import math

from . import compile as CP
from . import cut as CUT
from . import links as LK
from . import picsize as PS
from . import runlog as RL

GB = 1024.0 ** 3
LESS = 0.5 * GB  # a reading this much under the last run's is "less": free memory moves by a few hundred megabytes on its own
QUALITY = {"pih3_1080": "pi-H3 1080p", "preview": "Preview", "final": "Final", "two_stage": "Final size in two stages", "preview_x2": "Preview, enlarged 2x"}
PICTURE_KINDS = ("place", "person", "object")


# ---------------------------------------------------------------- advice never stops the work
def safe(fn, default=None):
    """What `fn` answers, or `default` when anything at all goes wrong inside it. Everything in this file is advice
    worked out from logs other films wrote: a run card, the project view and a start go on without it rather than
    fail on it."""
    try:
        return fn()
    except Exception:
        return default


def runs(root):
    """Every film's runs on this computer (runlog.read_all), or none when they cannot be read."""
    return safe(lambda: RL.read_all(root), []) or []


# ---------------------------------------------------------------- memory
def reading(runner):
    """What the runner says is free now -> {"vram_free", "vram_total", "ram_free"} in bytes (a part it cannot tell is left
    out), or None. `vram_free` is what a run can have: what nobody holds, and what the engine's host holds itself and
    gives up when a run needs the room. A runner with no memory(), or one that fails, is None: never an error."""
    try:
        fn = getattr(runner, "memory", None)
        m = fn() if callable(fn) else None
        if not isinstance(m, dict):
            return None
        # a part that is not a finite number, 0 or more, is not a reading: it is left out (infinity, "a lot", True)
        out = {k: int(m[k]) for k in ("vram_free", "vram_total", "ram_free")
               if isinstance(m.get(k), (int, float)) and not isinstance(m.get(k), bool) and math.isfinite(m[k]) and m[k] >= 0}
        return out or None
    except Exception:
        return None


def _gb(b):
    return f"{b / GB:.1f}"


def free_words(m):
    """One line for a run card: what is free now."""
    parts = []
    if "vram_free" in m:
        parts.append(f"{_gb(m['vram_free'])} of {_gb(m['vram_total'])} GB on the graphics card" if m.get("vram_total") else f"{_gb(m['vram_free'])} GB on the graphics card")
    if "ram_free" in m:
        parts.append(f"{_gb(m['ram_free'])} GB of memory (RAM)")
    return ", ".join(parts)


def memory_card(now, runs, engine, width, height, what="picture"):
    """What a run card says about memory -> {"now", "free", "warn", "then"}, or None when the runner cannot tell.
    `warn` is empty unless less is free now than the last finished run of this engine and size started with (`then`,
    its reading). It is advice: a start is never refused for it."""
    if not now:
        return None
    last = RL.last_like(runs, engine, width, height) if engine and width and height else None
    then = (last or {}).get("memory") or {}
    warn = []
    a, b = now.get("vram_free"), then.get("vram_free")
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a < b - LESS:
        used = f"Other programs are using {_gb(now['vram_total'] - a)} GB of the graphics card. " if now.get("vram_total", 0) > a else ""
        warn.append(f"{used}The last {what} of this size that finished here started with {_gb(b)} GB of the card free, and {_gb(a)} GB is free now.")
    a, b = now.get("ram_free"), then.get("ram_free")
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a < b - LESS:
        warn.append(f"The last {what} of this size that finished here started with {_gb(b)} GB of memory (RAM) free, and {_gb(a)} GB is free now.")
    if warn:
        warn.append(f"Expect this {what} to be slower, or to fail. It can still be started.")
    return {"now": now, "free": free_words(now), "warn": " ".join(warn), "then": then or None}


def card(runner, runs, engine, width, height, what="picture"):
    """memory_card with the runner asked: what the dry runs call. None when anything goes wrong: the card goes on without it."""
    return safe(lambda: memory_card(reading(runner), runs, engine, width, height, what))


# ---------------------------------------------------------------- a clip longer than any that has finished
def longest_note(runs, engine, frames, quality="preview"):
    """The sentence a clip's run card gets when no clip this long has finished at this quality on this computer; "" otherwise.
    Nothing is said when no clip at all has finished at this quality: the card's time already reads "not known yet"."""
    r = RL.longest_done(runs, engine)
    if not r or int(frames) <= int(r["frames"]):
        return ""
    return (f"No clip this long has finished at this quality on this computer: the longest is {int(r['frames'])} frames ({int(r['frames']) / CUT.FPS:.1f} s), and this one is {int(frames)} ({int(frames) / CUT.FPS:.1f} s). "
            "It may run out of memory after minutes of work. "
            + ("Shorten the shot, or close other programs first." if quality == "preview" else "Shorten the shot, or try it at Preview first."))


# ---------------------------------------------------------------- what is left, and the minutes it adds up to
def clip_frames(p, shot_id):
    """How many frames this shot's clip is made at: H3's length for the shot, plus the frames it carries from the clip before."""
    sh = p["shots"][shot_id]
    lead = 0.0 if not LK.carries(p, shot_id) else CUT.CARRY_FRAMES.get(sh.get("join"), 0) / float(CUT.FPS)
    return CP.frames_for(float(sh.get("length_s") or 5) + lead)


def _qualities(runs):
    """The clip qualities with a finished run on this computer, the usual ones first."""
    seen = []
    for r in runs:
        e = str(r.get("engine") or "")
        if r.get("kind") == "clip" and r.get("status") == "done" and r.get("seconds") and e.startswith("h3_") and e[3:] not in seen:
            seen.append(e[3:])
    return [q for q in QUALITY if q in seen] + [q for q in seen if q not in QUALITY]


def still_pictures(p, shot_id):
    """How many pictures the shot's still would be given now, or None while its plan cannot be built (a Library picture
    it needs is not approved yet): then its time is not known."""
    try:
        from . import shotruns as SR, sequence as SQ
        return len(SQ.slots(SR._studio_plan(p,shot_id,None,None,CP.STILL_MAX_PICTURES)))
    except Exception:
        return None


def item_pictures(it):
    """How many pictures a Library item's next picture is made from: a picture of a character in a place, from the
    pictures its plan names; a version in a folder, from its base's picture; a design, from none."""
    refs = (it.get("refs_plan") or {}).get("refs")
    return min(4, len(refs)) if isinstance(refs, list) and refs else 1 if it.get("base") else 0


def budget(p, runs, nxt=None):
    """What is left to make and the minutes it adds up to, from the finished runs on this computer (`runs`: runlog.read_all).
    -> {"library": {left, minutes, unknown}, "stills": {left, choose, minutes, unknown},
        "clips": {left, review, frames, seconds, made_seconds, shown, qualities: [{id, label, minutes, longest, over}]},
        "rows": {"library:<id>" | "still:<shot>" | "clip:<shot>": minutes or None}}
    left: what has to be made or made again; choose / review: made, and waiting for your choice (no engine time).
    minutes: the sum of what is known; unknown: how many have no run like them to go by (a picture is timed by finished
    runs of its own kind, size and number of pictures going in: runlog.picture_minutes). A clip quality is listed only
    when a clip has finished at it here; `over` is how many of the clips left are longer than the longest that has
    (`longest`, in frames). A row's minutes for a clip are at the quality in `shown`: the one this film's newest
    finished clip was made at, else this computer's newest. One take each: a take made again is not counted.
    `seconds` is the length of film still to make: the shots' planned seconds, which is what the Cut keeps of each clip.
    `frames` and `made_seconds` are what the engine makes for it, which is more: H3 makes clips in fixed lengths, and a
    carried clip starts with frames of the clip before. The minutes are worked out from those."""
    nxt = LK.next_list(p) if nxt is None else nxt
    memo, rows = {}, {}

    def image(kind, target, pictures):
        key = (kind, target, pictures)
        if key not in memo:
            memo[key] = None if pictures is None else RL.picture_minutes(runs, target, PS.size(p, kind), pictures)
        return memo[key]

    def clip(q, frames):
        key = (q, frames)
        if key not in memo:
            memo[key] = RL.estimate_minutes(runs, "clip", f"h3_{q}", frames=frames)
        return memo[key]

    def add(group, m):
        group["left"] += 1
        if m is None:
            group["unknown"] += 1
        else:
            group["minutes"] = round(group["minutes"] + m, 2)

    lib, stills = {"left": 0, "minutes": 0.0, "unknown": 0}, {"left": 0, "choose": 0, "minutes": 0.0, "unknown": 0}
    qs = _qualities(runs)
    done = [r for r in runs if r.get("kind") == "clip" and r.get("status") == "done" and str(r.get("engine") or "").startswith("h3_") and r.get("seconds")]
    mine = [r for r in done if p.get("name") in (r.get("projects") or (r.get("project"),))]
    shown = ((mine or done)[-1]["engine"][3:]) if done else None
    todo, review, film_s = [], 0, 0.0
    for e in nxt:
        making = e["action"] in ("make", "redo", "sheet")  # a sheet: one picture of its person or thing goes in (recipes "turnaround")
        if e["kind"] == "library":
            it = p["library"][e["id"]]
            kind = it["kind"]
            if kind not in PICTURE_KINDS or not making:  # a voice card is words; a draft waits for a choice
                continue
            m = image("sheet", "library", 1) if e["action"] == "sheet" else image(kind, "library", item_pictures(it))
            rows[f"library:{e['id']}"] = m
            if not e.get("optional"):  # a picture the film does not need is not part of what the film still costs
                add(lib, m)
        elif e["kind"] == "still":
            if not making:
                stills["choose"] += 1
                continue
            m = image("still", "still", still_pictures(p, e["id"]))
            rows[f"still:{e['id']}"] = m
            add(stills, m)
        elif e["kind"] == "clip":
            if not making:
                review += 1
                continue
            f = clip_frames(p, e["id"])
            todo.append(f)
            film_s += float(p["shots"][e["id"]].get("length_s") or 5)
            rows[f"clip:{e['id']}"] = clip(shown, f) if shown else None
    qualities = []
    for q in qs:
        longest = RL.longest_done(runs, f"h3_{q}")
        known = [clip(q, f) for f in todo]
        qualities.append({"id": q, "label": QUALITY.get(q, q), "minutes": round(sum(m for m in known if m is not None), 2),
                          "longest": int(longest["frames"]) if longest else None, "over": sum(1 for f in todo if longest and f > int(longest["frames"]))})
    return {"library": lib, "stills": stills,
            "clips": {"left": len(todo), "review": review, "frames": sum(todo), "seconds": round(film_s, 1), "made_seconds": round(sum(todo) / float(CUT.FPS), 1), "shown": shown, "qualities": qualities},
            "rows": {k: (None if v is None else round(v, 2)) for k, v in rows.items()}}
