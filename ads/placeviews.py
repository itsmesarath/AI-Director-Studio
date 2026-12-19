"""Views of this place: one MiniMax H3 reference clip that walks the camera half way round a place, cut into four views.

Why: the view test of 2026-11-24 (docs/STUDIO_RUN_NOTES.md, takes 1 to 8, on a copy of Tea Estate). One Ref2VA clip
with the place's approved picture as Picture 1 and the camera's place said at about every second ("At about 5 seconds,
the camera is about 90 degrees round") gave five views of one gazebo from different sides, the gazebo the same in every
one. Turn the camera pans where the camera stands, and Move the camera draws the whole place again; this keeps the place
because every view is a frame of one shot. What the test also showed, and what this keeps:
  - reference mode does not open on the picture (takes 5 and 8), so the 0-degree frame is not kept: it is not the
    place's picture, and pinning it as frame 0 blended two pictures (take 6). The views are 45, 90, 135 and 180 degrees.
  - a time said "At 00:03.000" is H3's way of cutting the camera; "At about 3 seconds" is used, never the stamp.
  - the angles are the ones asked for. H3 may turn less, or rise: every view arrives as a draft, for the owner to judge.
  - a Preview frame is about 0.5 MP and softer than a picture made here: each view says so on its own version.

The rules every run keeps (CLAUDE.md, hard rules 2 and 3): the card is a dry run that saves and queues nothing; the
start is refused without the clip's confirm word (QUEUE), and one press starts one clip; nothing retries. The clip is
brought in by runs.sync like any other run (target kind "views"): its frames are cut out with ffmpeg, with nothing
held, then added under the project's lock as DRAFT versions of the place's orbit views. Nothing is approved here.

An orbit view is a follower of the place with `camera = {"orbit": {"side", "deg"}}`. It never has camera.yaw (that
would put it in Turn the camera's set, placeset.views, which assumes the camera turned where it stood) and never
camera.move (Move the camera's). It is found again by its camera, never by its id. Each version records the place's
picture it was made from (`inputs.items`), so the Library marks it needs redoing when the place's picture changes.

The prompt is the Studio's own wording, modelled on take 8's and on compile.py's reference sentences. No ban lists.
"""
import os

from . import budget as BG
from . import compile as CP
from . import cut as CUT
from . import links as LK
from . import pin as PIN
from . import project as PR
from . import recipes as RC
from . import runlog as RL
from . import runs as RUNS
from . import shotruns as SR

ANGLES = (45, 90, 135, 180)   # the views kept, in degrees round the place; 0 is not kept (reference mode does not open on the picture)
SECONDS = 10.1                # take 8's length: 243 frames on H3's grid
DEG_PER_SECOND = 18           # half way round in ten seconds, as the prompt says
SIDES = ("right", "left")
QUALITIES = ("preview", "final")
RECIPE = "orbit"
KIND = "views"                # the run's target kind (runs.sync, runs._bring_in)
UNREAL = "Close Unreal Editor before pressing: a clip needs nearly all of the graphics card's memory."
HONEST = ("The angles are the ones asked for. H3 may turn less than that, or rise and look down a little, as it did in the view test. "
          "Each view arrives as a draft, for you to look at and approve.")
SEEN = {45: "the front-{side} corner", 90: "the {side} side", 135: "the back-{side} corner", 180: "the back"}


def frames():
    """The clip's length in frames: 10.1 s on H3's 17k+5 grid (243)."""
    return CP.frames_for(SECONDS)


def frame_for(deg, total=None):
    """The frame that shows `deg` degrees round, at 18 degrees a second and 24 frames a second; never past the last frame
    of a clip of `total` frames (the clip's real count, read with ffprobe)."""
    f = int(round(float(deg) / DEG_PER_SECOND * CP.FPS))
    return max(0, min(f, int(total) - 1)) if total else f


def orbit_label(side, deg):
    """An orbit view's label, the end of its name: "orbit right, about 90 degrees"."""
    return f"orbit {side}, about {int(deg)} degrees"


def angle_label(side, deg):
    """What the dialog says of one view: "About 90 degrees round to the right: the right side"."""
    return f"About {int(deg)} degrees round to the {side}: {SEEN[int(deg)].format(side=side)}"


def orbit_of(it):
    """An item's orbit {side, deg}, or None when it is not an orbit view."""
    c = (it or {}).get("camera")
    return c.get("orbit") if isinstance(c, dict) and isinstance(c.get("orbit"), dict) else None


def find_orbit(p, base_id, side, deg):
    """The orbit view of this place for this side and angle, or None. Matched by its camera, never by its id."""
    base = PR.base_of(p, base_id)
    want = {"side": side, "deg": int(deg)}
    return next((it for it in p["library"].values() if it.get("base") == base and orbit_of(it)
                 and {"side": orbit_of(it).get("side"), "deg": int(orbit_of(it).get("deg") or 0)} == want), None)


def ensure_orbit(p, base_id, side, deg):
    """The Library item for this place seen from `deg` degrees round to `side`: the one that exists, or a new follower in
    the place's folder (camera.orbit, the place's light). -> the item. The place itself only; never a view of it."""
    _place(p, base_id)
    base = PR.base_of(p, base_id)
    it = find_orbit(p, base, side, deg)
    if it:
        return it
    it = PR.add_follower(p, base, orbit_label(side, deg), "")
    it["camera"] = {"orbit": {"side": side, "deg": int(deg)}}
    if p["library"][base].get("light"):
        it.setdefault("light", p["library"][base]["light"])
    return it


def _place(p, item_id):
    """The place a views run is for -> its item. Refuses, in the dialog's words, anything that is not a place's own picture."""
    if item_id not in p["library"]:
        raise KeyError(item_id)
    asked = p["library"][item_id]
    b = p["library"][PR.base_of(p, item_id)]
    if b["kind"] != "place":
        raise ValueError("Views of this place are made of a place. A person or a thing has its three-view sheet.")
    if asked.get("base") and (asked.get("camera") or asked.get("wide")):
        raise ValueError("Make the views from the place itself, not from one of its views.")
    return b


def _approved(it):
    return next((v for v in it.get("versions") or [] if v.get("n") == it.get("approved") and v.get("file")), None)


def place_words(p, it):
    """The place's words in force, as its design picture reads them (recipes, design of a place): the item's own first in a
    film the Studio made; in an imported film the shared words, so an old app's leftover words never come back."""
    text = p.get("text") or {}
    if PR.own_words_first(it, p):
        return PR.place_text(p, it)
    return str((text.get("places") or {}).get(it.get("place")) or it.get("description") or "").strip()


def _seconds_sentence(n, side):
    """Where the camera is at about `n` seconds, and what is seen from there."""
    deg = n * DEG_PER_SECOND
    when = f"At about {n} second{'' if n == 1 else 's'}, the camera is about {deg} degrees round"
    seen = {1: "and the background begins to slide past behind the place",
            2: f"and more of the place's {side} side comes into view",
            3: f"looking at the place's front-{side} corner",
            4: f"and the place's {side} side fills more of the view than its front",
            5: f"level with the place's {side} side",
            6: "and the back of the place begins to come into view",
            7: f"looking at its back-{side} corner",
            8: f"and the back of the place fills more of the view than its {side} side",
            9: "nearly behind the place"}
    if n == 10:
        return (f"{when}, looking at the back of the place from the side opposite the start, the place still in the middle of the frame "
                "and the same size as at the start.")
    return f"{when}, {seen[n]}."


def prompt(p, base_id, side):
    """The clip's prompt for this place, in plain paragraphs, in the order of a reference clip (compile._ref_plain):
    references, the shot, where it begins and the place, the frozen moment and the camera, the sound. -> {text, warnings, named}"""
    it = p["library"][PR.base_of(p, base_id)]
    text = p.get("text") or {}
    words = place_words(p, it)
    light = CP._sentence((text.get("lights") or {}).get(it.get("light")))
    here = CP._sentence(it.get("light_here"))
    look = CP._sentence(text.get("style"))
    rate = CP.ref_rate(p)
    refs = f"Each reference picture has one job. <Picture 1> is the place ({it['name']}): the background of every frame, and the shot begins from it."
    shot = " ".join(x for x in (f"Make a {SECONDS:g}-second wide shot, one continuous shot.", look, CP._sentence(rate)) if x)
    begins = " ".join(x for x in ("The shot begins from <Picture 1>, at its camera position, height and direction, with the place as wide as the picture shows it.",
                                  ("The place: " + CP._sentence(words)) if words.strip() else "", light, here) if x)
    # the place's name goes to H3 too (Picture 1's job), so a place called after someone ("Anjana's hut") is read for
    # people as its words are: a sacred figure named either way carries the respect line (hard rule 10)
    named = RC.people_named(p, " ".join([str(it.get("name") or ""), words, str(it.get("light_here") or "")]))
    respect = CP.respect_line(p, [p["library"][i] for i in named])
    move = " ".join(x for x in [
        "One frozen moment: the place holds still, and only the camera moves. Only the place itself is in view.",
        f"The camera makes one continuous Arc Shot to the {side} around the place, half way round it, at slow, even speed, at the eye level of <Picture 1> "
        "and at the same distance the whole time, keeping the place in the middle of the frame at the same size.",
        "The camera starts on the view of <Picture 1>."] + [_seconds_sentence(n, side) for n in range(1, 11)] + [respect] if x)
    sound = "The quiet ambience of the place."
    out = "\n\n".join([refs, shot, begins, move, sound])
    warnings = []
    hit = sorted({m.group(0).lower() for m in CP.BAN.finditer(out)})
    if hit:  # only the film's own words can bring one in: the Studio's wording here has none
        warnings.append(f"The place's or the film's words say what should be absent ({', '.join(hit)}). H3 has no way to avoid a thing: say what is there in its place.")
    if named:
        who = ", ".join(LK._name(p, i) for i in named)
        warnings.append(f"The place's name or words name {who}, so the clip may draw them too, though only the place is asked for. "
                        "Take the name out of the place's name and words if the views should show the place alone."
                        + (" A sacred figure among them is shown as the film's respect line says: it is in the prompt." if respect else ""))
    return {"text": out, "warnings": warnings, "named": named}


def existing(p, base_id, side=None):
    """The orbit views this place has, by angle -> [{deg, side, item, name, versions}]."""
    base = PR.base_of(p, base_id)
    out = []
    for it in p["library"].values():
        o = orbit_of(it)
        if it.get("base") == base and o and (side is None or o.get("side") == side):
            out.append({"deg": int(o.get("deg") or 0), "side": o.get("side"), "item": it["id"], "name": LK._name(p, it["id"]),
                        "versions": sum(1 for v in it.get("versions") or [] if v.get("file"))})
    return sorted(out, key=lambda x: (x["side"] or "", x["deg"]))


def _quality_offer(profs):
    return [[q, (profs[q].get("label") or q.capitalize())] for q in QUALITIES if q in profs]


def card(root, name, runner, item_id, side="right", quality="preview"):
    """Everything the Views of this place dialog shows. A dry run: nothing is saved and nothing queues.
    A reason it cannot be made now is `blocked`, in plain words; `plan` is set only when it can."""
    p = PR.load(root, name)
    if item_id not in p["library"]:
        raise KeyError(item_id)
    base = PR.base_of(p, item_id)
    b = p["library"][base]
    side = str(side or "right").strip().lower()
    quality = str(quality or "preview").strip().lower()
    n = frames()
    engine = f"h3_ref_{quality}"
    profs = runner.ref_profiles() if hasattr(runner, "ref_profiles") else {}
    profs = profs if isinstance(profs, dict) else {}
    prof = profs.get(quality) if quality in QUALITIES else None
    out = {"base": base, "name": b["name"], "side": side, "quality": quality, "qualities": _quality_offer(profs),
           "angles": [{"deg": d, "frame": frame_for(d, n), "label": angle_label(side if side in SIDES else "right", d)} for d in ANGLES],
           "frames": n, "seconds": SECONDS, "width": int(prof["width"]) if prof else None, "height": int(prof["height"]) if prof else None,
           "engine": engine, "prompt": "", "warnings": [], "minutes": None, "memory": None, "notes": [], "exists": [],
           "confirm": getattr(runner, "clip_confirm", "QUEUE"), "blocked": "", "plan": None, "ref": None}
    try:
        _place(p, item_id)
    except ValueError as e:
        out["blocked"] = str(e)
        return out
    if side not in SIDES:
        out["blocked"] = "Choose which way the camera goes round the place: to the right or to the left."
        return out
    v = _approved(b)
    if not v:
        out["blocked"] = f"{b['name']} needs an approved picture first: it is Picture 1, the view the camera starts from."
        return out
    pr = prompt(p, base, side)
    out.update(prompt=pr["text"], warnings=pr["warnings"], exists=existing(p, base, side),
               ref={"k": 1, "item": base, "n": v["n"], "sha256": v.get("sha256"), "file": v["file"], "width": v.get("width"), "height": v.get("height")})
    if not profs:
        out["blocked"] = "MiniMax H3's reference model (Ref2VA) is not in ComfyUI's models folder, so the views cannot be made here."
    elif quality not in QUALITIES:
        out["blocked"] = "Choose Preview or Final."
    elif not prof:
        out["blocked"] = (f"{quality.capitalize()} needs the reference model's turbo LoRA, which is not in ComfyUI's models folder. Choose Final."
                          if quality == "preview" else f"{quality.capitalize()} is not offered on this computer. Choose Preview.")
    elif not CUT.find_ffmpeg():
        out["blocked"] = "ffmpeg was not found on this computer. The views are cut out of the clip with it, so the clip is not started without it."
    elif base in (RUNS.making(root, name).get(KIND) or set()) or _key(root, name, base) in _starting:
        out["blocked"] = f"Views of {b['name']} are being made already. Wait until they have arrived, then make more."
    if not prof:
        return out
    done = BG.runs(root)  # every film's runs on this computer: the time and the memory a clip takes belong to the machine
    out["minutes"] = BG.safe(lambda: RL.estimate_minutes(done, kind="clip", engine=engine, frames=n))
    out["memory"] = BG.card(runner, done, engine, int(prof["width"]), int(prof["height"]), "clip")  # advice, never a refusal
    notes = []
    low = BG.safe(lambda: SR.low_memory_note(BG.reading(runner)), "")
    if low:
        notes.append(low)
    long = BG.safe(lambda: BG.longest_note(done, engine, n, quality), "")
    if long:
        notes.append(long)
    notes += [UNREAL, HONEST]
    if quality == "preview":
        notes.append(f"At Preview each view is {int(prof['width'])} x {int(prof['height'])}, about 0.5 MP: softer than a picture made here.")
    out["notes"] = notes
    if not out["blocked"]:
        out["plan"] = {"recipe": RECIPE, "engine": engine, "frames": n, "angles": [{"deg": a["deg"], "frame": a["frame"]} for a in out["angles"]]}
    return out


def _job(root, name, runner, body):
    """The job of one views clip, from its card: the place's approved picture as the one reference, no first frame,
    nothing pinned at frame 0 (take 6), no tail."""
    c = card(root, name, runner, body.get("id") or "", side=body.get("side") or "right", quality=body.get("quality") or "preview")
    if c["blocked"]:
        raise ValueError(c["blocked"])
    prof = (runner.ref_profiles() or {})[c["quality"]]
    text, edited, source = RUNS.prompt_for(body, c["prompt"], None)
    r = c["ref"]
    return {"target": {"kind": KIND, "id": c["base"]}, "engine": c["engine"], "quality": c["quality"], "seed": RUNS.seed_for(body),
            "prompt": text, "prompt_edited": edited, "prompt_source": source, "frames": c["frames"], "clip_seconds": SECONDS,
            "width": int(prof["width"]), "height": int(prof["height"]), "profile": prof,
            "refs": [RUNS._abs(root, name, r["file"])], "ref_inputs": [{"k": 1, "item": r["item"], "n": r["n"], "sha256": r["sha256"], "file": r["file"]}],
            "side": c["side"], "angles": c["plan"]["angles"]}


async def start(root, name, runner, body):
    """Start one views clip. Refuses without the clip's confirm word (the Make the views button sends it); one press, one
    clip; a second views run for the same place is refused while one is out. -> the run record, with `item` the place."""
    word = getattr(runner, "clip_confirm", "QUEUE")
    if body.get("confirm") != word:
        raise PermissionError("this run was not confirmed: the request must carry " + word)
    job = _job(root, name, runner, body)
    # The run log has no line for this clip until start_clip answers, and that can wait minutes for the graphics card
    # (another H3 job holds the lane). Until then the place is held here, so a second press from a reopened dialog is
    # refused like one made while the clip is out. No await between _job's check and the hold: nothing slips between.
    key = _key(root, name, job["target"]["id"])
    _starting.add(key)
    try:
        mem = BG.reading(runner)  # what was free as this clip started: the next card of this size is held against it
        pid = await runner.start_clip(name, job, None)
        return dict(RL.start(root, name, kind="clip", prompt_id=pid, **dict(job, **({"memory": mem} if mem else {}))), item=job["target"]["id"])
    finally:
        _starting.discard(key)


_starting = set()  # (project folder, place id) of a views clip whose start is on its way to ComfyUI (start)


def _key(root, name, base):
    return (os.path.normcase(os.path.abspath(PR.folder(root, name))), base)


# ---------------------------------------------------------------- bringing the clip in (runs.sync)
def cut_frames(root, name, run, video):
    """Cut each angle's frame out of the finished clip, into the project's work folder, with nothing held.
    -> [(deg, png path, frame)]. The caller removes the files. Refuses in a sentence when ffmpeg cannot read the clip, or
    when the clip is too short for the angles: a view is never filed under an angle its frame did not reach."""
    ff = CUT.find_ffmpeg()
    if not ff:
        raise RuntimeError("ffmpeg was not found on this computer, so the views could not be cut out of the clip")
    angles = [int(a["deg"]) for a in run.get("angles") or [{"deg": d} for d in ANGLES]]
    # The count is read with ffprobe, which sits beside ffmpeg. Without it the run's own length stands (H3 makes the
    # frames it was asked for); a frame past the clip's end is then refused by ffmpeg itself (PIN.grab).
    facts = CUT.probe(video, ff)
    total = int((facts or {}).get("frames") or 0) or int(run.get("frames") or frames())
    need = max(frame_for(d) for d in angles) + 1 if angles else 0
    if total < need:
        raise RuntimeError(f"the clip has {total} frames, fewer than the {need} the views need, so no view was added")
    out = []
    try:
        for deg in angles:
            f = frame_for(deg, total)
            dst = os.path.join(RUNS._work(root, name), f"views_{run.get('id')}_{deg}.png")
            try:
                PIN.grab(video, f, dst, ff)
            except RuntimeError:
                raise RuntimeError(f"ffmpeg could not take frame {f} (about {deg} degrees) out of the clip") from None
            out.append((deg, dst, f))
    except BaseException:
        drop(out)
        raise
    return out


def drop(cut):
    """Remove the work files cut_frames wrote."""
    for x in cut or []:
        try:
            if os.path.exists(x[1]):
                os.remove(x[1])
        except OSError:
            pass


def _check(v, deg, side, f):
    w, h = v.get("width") or 0, v.get("height") or 0
    mp = (w * h) / 1e6 if w and h else 0
    return {"level": "info", "text": f"A frame of an H3 clip, cut at about {f / CP.FPS:.1f} s (frame {f})" + (f", {w} x {h}, about {mp:.1f} MP" if mp else "")
                                     + f": softer than a picture made here. About {deg} degrees round to the {side} is the angle asked for; H3 may have turned less."}


def collect(root, p, run, frames, video=None):
    """Add each cut frame as a DRAFT version of its orbit view, in the place's folder. Quick: called with the project's lock
    held. An exact copy already there is skipped. Nothing is approved. -> the first new version (a copy, with `item` and
    `count`), or None when every frame was there already."""
    base = run["target"]["id"]
    if base not in p["library"]:
        raise KeyError(base)
    side = run.get("side") or "right"
    ref = (run.get("ref_inputs") or [{}])[0]
    new = []
    for deg, png, f in frames:
        view = ensure_orbit(p, base, side, deg)
        prov = {"id": run.get("id"), "recipe": RECIPE, "engine": run.get("engine"), "quality": run.get("quality"), "seed": run.get("seed"),
                "prompt": run.get("prompt"), "prompt_edited": run.get("prompt_edited"), "prompt_source": run.get("prompt_source"), "prompt_id": run.get("prompt_id"),
                "side": side, "deg": int(deg), "frame": int(f), "seconds": round(int(f) / CP.FPS, 3), "raw": video}
        try:
            v = PR.add_version(root, p, view["id"], png, source="studio", provenance=prov)
        except ValueError:
            continue  # this exact frame is there already
        v["checks"] = [_check(v, int(deg), side, int(f))]
        # the place's picture it was made from, as the run recorded it: when the place's approved picture is another one
        # now (it changed while the clip ran, or later), the view says it needs redoing (links.item_state)
        v["inputs"] = {"items": {base: ref.get("sha256")}}
        v["parent"] = {"item": base, "n": ref.get("n"), "file": ref.get("file")}
        new.append((view["id"], v))
    if not new:
        return None
    return dict(new[0][1], item=new[0][0], count=len(new))


def already(p, run):
    """The views this run already put into the project (the run's id is in their provenance) -> the first, as collect
    answers (with `item` and `count`), or None."""
    base = run["target"]["id"]
    found = []
    for it in p["library"].values():
        if it.get("base") == base and orbit_of(it):
            found += [(it["id"], v) for v in it.get("versions") or [] if run.get("id") and (v.get("provenance") or {}).get("id") == run["id"]]
    if not found:
        return None
    return dict(found[0][1], item=found[0][0], count=len(found))
