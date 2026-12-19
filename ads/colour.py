"""Colour match per scene, for the Cut and the export. No engine: ffmpeg reads a few frames, arithmetic does the rest.

Clips of one scene made in separate runs drift a little in colour and brightness. For each kept clip this measures
the average colour and contrast of the frames that play; a scene can then be matched to one of its clips: every other
clip in the scene is moved part of the way (the strength) toward that clip's average, with a straight line per colour
channel (out = a * value + b). The move is kept gentle: the contrast change and the shift are both limited, and a
difference too small to see is left alone. It is off until you turn it on for a scene, because two shots of one scene
can rightly differ (a wide shot of a dark cave, a close-up of a lamp).

Weather and light (plan 26.11). A clip's time key is "as_shot", the preset it holds over the whole clip ("blue_hour"), or a key of its
own when it changes over the clip ("golden_hour>blue_hour"). A take whose time is as shot (rain alone, or a lamp or a haze without a
time) is measured on its clean source, as rain is: measured on itself, the match's gain would partly undo a haze. A graded take is
measured on itself, and is matched only to a reference graded alike: a clip whose time key differs from the reference clip's, or that
changes over the clip, gets the identity line and a sentence that says why (the limits below would pull a night halfway back to dusk).
"""
import json
import os

from . import cut as CUT
from . import project as PR

SAMPLES = 8
GAIN = (0.85, 1.18)   # the most a channel's contrast is changed
OFFSET = 24.0         # the most a channel is shifted, of 255
SMALL = 1.5           # an average difference below this is left alone
DEFAULT_STRENGTH = 0.5


def measure(path, in_f, out_f, ffmpeg=None):
    """Average colour and contrast of a clip between two frames: {"mean": [r, g, b], "std": [r, g, b]} (0-255), or None."""
    ff = ffmpeg or CUT.find_ffmpeg()
    n = max(1, int(out_f) - int(in_f))
    if not ff or not os.path.isfile(path):
        return None
    vf = f"trim=start_frame={int(in_f)}:end_frame={int(out_f)},setpts=PTS-STARTPTS,fps={SAMPLES * CUT.FPS / n:.5f},scale=64:-2,format=rgb24"
    r = CUT._run([ff, "-v", "error", "-i", path, "-vf", vf, "-frames:v", str(SAMPLES), "-an", "-f", "rawvideo", "-"], timeout=120)
    raw = r.stdout
    if r.returncode != 0 or len(raw) < 3:
        return None
    mean, std = [], []
    for c in range(3):
        ch = raw[c::3]
        m = sum(ch) / len(ch)
        mean.append(round(m, 3))
        std.append(round(max(0.0, sum(x * x for x in ch) / len(ch) - m * m) ** 0.5, 3))
    return {"mean": mean, "std": std}


def time_key(t):
    """The time of day a take holds: "as_shot" for a clean take, a rain take, or a weather take with no time drawn; the preset it holds;
    or "<from>><to>" for one that changes over the clip."""
    post = ((t or {}).get("provenance") or {}).get("post")
    if not isinstance(post, dict) or "time" not in (post.get("order") or []):
        return "as_shot"
    tm = post.get("time") if isinstance(post.get("time"), dict) else {}
    a = str(tm.get("from") or "as_shot")
    b = str(tm.get("to") or a)
    return a if a == b else f"{a}>{b}"


def changes(key):
    """Does a clip with this time key change over the clip?"""
    return ">" in str(key)


def _time_words(key):
    return " to ".join(str(k).replace("_", " ") for k in str(key).split(">"))


def measured(root, name, p, el):
    """{shot: measurement} for every kept video clip in the edit list. Each is read once and kept in the project's cache."""
    folder = PR.folder(root, name)
    cache = os.path.join(folder, "cache", "colour")
    out = {}
    for c in el["clips"]:
        if not c["video"]:
            continue
        t = CUT.kept(p, c["shot"])
        k = time_key(t)
        if k == "as_shot":   # rain or a haze would skew the colour measured: its clean source is measured when it is there
            t = CUT.engine_take(p, c["shot"], t) or t
        f = os.path.join(cache, f"{t['sha256'][:12]}_{c['in_f']}_{c['out_f']}.json")
        m = None
        if os.path.isfile(f):
            try:
                with open(f, encoding="utf-8") as fh:
                    m = json.load(fh)
            except (OSError, ValueError):
                m = None
        if m is None:
            m = measure(os.path.join(folder, t["file"]), c["in_f"], c["out_f"])
            if m:
                os.makedirs(cache, exist_ok=True)
                with open(f, "w", encoding="utf-8") as fh:
                    json.dump(m, fh)
        if m:
            out[c["shot"]] = dict(m, time=k)
    return out


def settings(p):
    return (p.get("cut") or {}).get("colour") or {}


def set_scene(p, scene_id, on=None, ref=None, strength=None):
    """Turn the match on or off for a scene, choose the clip it is matched to, set how far the others move (0 to 1)."""
    sc = PR.get_scene(p, scene_id)
    s = p.setdefault("cut", {}).setdefault("colour", {}).setdefault(sc["id"], {"on": False, "ref": None, "strength": DEFAULT_STRENGTH})
    if on is not None:
        s["on"] = bool(on)
    if ref is not None:
        if ref and ref not in sc["shots"]:
            raise ValueError(f"{ref} is not in scene {sc['id']}")
        s["ref"] = ref or None
    if strength is not None:
        k = float(strength)
        if not 0 <= k <= 1:
            raise ValueError("the strength is between 0 and 100 %")
        s["strength"] = round(k, 2)
    return s


def line(clip, ref, strength):
    """The straight line per channel that moves `clip` toward `ref`: ([a_r, a_g, a_b], [b_r, b_g, b_b]) for out = a * value + b.

    The line turns about the clip's own average, so the contrast change leaves the average where it was, and the
    shift (the part that is limited) is what moves it: the average lands on clip + shift whatever the contrast does.
    Limiting b as a whole also cut off the part of it that undoes the gain, and a bright clip went past its target."""
    a, b = [], []
    for c in range(3):
        g = ref["std"][c] / clip["std"][c] if clip["std"][c] >= 1 and ref["std"][c] >= 1 else 1.0
        g = min(GAIN[1], max(GAIN[0], g))
        gain = round(1 + strength * (g - 1), 4)
        shift = min(OFFSET, max(-OFFSET, strength * (ref["mean"][c] - clip["mean"][c])))
        a.append(gain)
        b.append(round(clip["mean"][c] * (1 - gain) + shift, 3))
    return a, b


def chains(el):
    """The carried chains in the edit list: {shot: the shot its chain starts with}, for every clip that really carries
    on from the clip before it (its join plays as motion, or motion and sound). A chain stays inside one scene."""
    out, head, prev = {}, None, None
    for c in el["clips"]:
        if prev is not None and c.get("join", "cut") != "cut" and c["scene"] == prev["scene"]:
            out[c["shot"]] = head
        else:
            head = c["shot"]
        prev = c
    return out


def plan(p, el, ms):
    """What the match does to each kept clip. -> {"scenes": {scene: {on, ref, strength, clips}}, "clips": {shot: {...}}}
    A clip entry: ref (the clip it is compared with), is_ref, diff [r, g, b] (its average minus the ref's), delta (their
    mean size), apply (the export changes it), a, b (the line).

    Clips joined by a carried join are one unbroken take, so they move together: a clip that carries on takes the line
    of the clip its chain starts with (`chain` on its entry names that clip), and a chain that holds the clip the scene
    is matched to is left as it is, all of it. Otherwise the colour would step on the frame where the join is."""
    st = settings(p)
    scenes, clips = {}, {}
    tk = lambda x: (ms.get(x) or {}).get("time", "as_shot")
    by_scene = {}
    heads = chains(el)
    for c in el["clips"]:
        by_scene.setdefault(c["scene"], []).append(c["shot"])
    for sid, shots in by_scene.items():
        s = st.get(sid) or {}
        have = [x for x in shots if x in ms]
        ref = s.get("ref") if s.get("ref") in have else (have[0] if have else None)
        k = float(s.get("strength", DEFAULT_STRENGTH))
        scenes[sid] = {"on": bool(s.get("on")), "ref": ref, "strength": k, "clips": shots}
        for x in shots:
            if x not in ms or not ref:
                clips[x] = {"ref": ref, "is_ref": False, "diff": None, "delta": None, "apply": False}
                continue
            diff = [round(ms[x]["mean"][c] - ms[ref]["mean"][c], 1) for c in range(3)]
            delta = round(sum(abs(d) for d in diff) / 3, 1)
            e = {"ref": ref, "is_ref": x == ref, "diff": diff, "delta": delta, "apply": False}
            if tk(x) != "as_shot":
                e["time"] = tk(x)
            why = "" if x == ref else unlike(p, sid, x, tk(x), ref, tk(ref))
            if why:
                e["why"] = why   # a time of day of its own: the identity line
            elif x != ref and bool(s.get("on")) and k > 0 and delta >= SMALL:
                e["a"], e["b"] = line(ms[x], ms[ref], k)
                e["apply"] = True
            clips[x] = e
    for x, head in heads.items():
        e, members = clips[x], [head] + [y for y, hd in heads.items() if hd == head]
        e["chain"] = head
        e.pop("a", None), e.pop("b", None)
        e["apply"] = False
        if any(clips[y].get("is_ref") for y in members):
            clips[head].pop("a", None), clips[head].pop("b", None)
            clips[head]["apply"] = False
        elif clips[head]["apply"] and not e.get("why"):   # a carried clip graded unlike the reference keeps the identity line
            e.update(a=list(clips[head]["a"]), b=list(clips[head]["b"]), apply=True)
    return {"scenes": scenes, "clips": clips}


def unlike(p, scene_id, x, kx, ref, kr):
    """Why clip `x` is not matched to `ref` because of its time of day, in a sentence for the Cut, or "" when it may be matched."""
    if not changes(kx) and kx == kr:
        return ""
    if kr == "as_shot":
        try:
            light = str(PR.get_scene(p, scene_id).get("light") or "").lower()
        except Exception:
            light = ""
        theirs = light or "as shot"
    elif changes(kr):
        theirs = _time_words(kr)
    else:
        theirs = "graded to " + _time_words(kr)
    a = kx.split(">")
    if changes(kx):
        return f"{x} changes from {_time_words(a[0])} to {_time_words(a[1])} over the clip: not matched to {ref}."
    if kx == "as_shot":
        return f"{x} is not graded: not matched to {ref} ({theirs})."
    return f"{x} is graded to {_time_words(kx)}: not matched to {ref} ({theirs})."


def corrections(root, name, p, el):
    """{shot: (a, b)} for the clips the export changes."""
    pl = plan(p, el, measured(root, name, p, el))
    return {x: (e["a"], e["b"]) for x, e in pl["clips"].items() if e["apply"]}


def filter_for(a, b):
    """The ffmpeg filter for one clip's line."""
    return "lutrgb=" + ":".join(f"{ch}='clip(val*{a[i]:g}+{b[i]:g},0,255)'" for i, ch in enumerate("rgb"))


# ---------------------------------------------------------------- CIELAB, for the drift readings in Look at the take
# Our own code: sRGB (D65) to CIELAB by the published formulas. A step of lightness is in L* (0 to 100); a step of
# colour is the distance in the a*-b* plane, so a change of brightness alone is not counted as a change of colour.
_M = ((0.4124564, 0.3575761, 0.1804375), (0.2126729, 0.7151522, 0.0721750), (0.0193339, 0.1191920, 0.9503041))
_WHITE = (0.95047, 1.0, 1.08883)


def lab_mean(rgb):
    """The average CIELAB of a picture (an H x W x 3 array of 0-255 sRGB) -> [L, a, b], each rounded to 0.01."""
    import numpy as np
    c = np.asarray(rgb, dtype=np.float64).reshape(-1, 3) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = lin @ np.asarray(_M).T / np.asarray(_WHITE)
    e = 216 / 24389
    f = np.where(xyz > e, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    lab = np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], axis=1).mean(axis=0)
    return [round(float(x), 2) for x in lab]


def lab_step(a, b):
    """From one average CIELAB to another -> (the change in lightness, b minus a; the size of the change in colour)."""
    return round(float(b[0]) - float(a[0]), 2), round(((float(b[1]) - float(a[1])) ** 2 + (float(b[2]) - float(a[2])) ** 2) ** 0.5, 2)


def drift_words(a, b):
    """Which way the colour moved from `a` to `b` (average CIELAB), in plain words: "toward blue", "toward yellow and
    red", ... The larger of the two moves comes first; a move under a third of the larger one is not said."""
    da, db = float(b[1]) - float(a[1]), float(b[2]) - float(a[2])
    parts = [(abs(db), "toward yellow" if db > 0 else "toward blue"), (abs(da), "toward red" if da > 0 else "toward green")]
    parts.sort(key=lambda x: -x[0])
    said = [w for size, w in parts if size >= max(0.5, parts[0][0] / 3)]
    return " and ".join(said[:1] + [w.replace("toward ", "") for w in said[1:]]) if said else "a little"
