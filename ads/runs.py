"""The run flow for Library pictures: plan (a dry run), start (only with the confirm word), and collect.

The confirm word is sent by the page when you click the Make button: one click, one run. A request without it is
refused, so nothing can start a run by building a plan or a graph. The prompt on the run card can be edited before
the run; the edited wording is what the engine gets, and the run and the picture record that it was edited.

A `runner` does the actual generating: the ComfyUI runner (comfy_runner.py) or the dev stand-in. It has:
  confirm            the word that must be typed
  engines()          -> [{id, label, steps, family, max_refs, usable, why, licence, badge, est_s}]
  async start(name, job, images) -> a prompt id    (called only after the confirm has been checked here)
  status(prompt_id)  -> (pending | done | error | lost, [result files], percent or None)
                        lost: the host no longer knows the run (it was restarted, or the run was taken out of its queue)
  error(prompt_id)   -> optional: why a run failed, {type, node, message} or {interrupted: True} or None
  run_seconds(prompt_id) -> optional: how long the run itself took, or None
One confirm starts one run. Nothing here retries, and a failed run stays failed.

A run's life after the press (sync): every run that is out is looked at on its own, so one that cannot be brought in
never stops the ones after it. It is marked failed once, with the reason and where its file is. A run the host has
lost is marked failed. A finished picture is added under the project's lock (project.locked) with a fresh copy of the
project, so it cannot collide with a button pressed at the same moment.
"""
import base64
import copy
import datetime as _dt
import logging
import os
import random
import re
import tempfile
import threading

from . import blocking as BL
from . import budget as BG
from . import placeset as ST
from . import picsize as PS
from . import edit as ED
from . import links as LK
from . import project as PR
from . import sizes as SZ
from . import prompter as PM
from . import recipes as RC
from . import runlog as RL

UPLOAD_EXT = (".png", ".jpg", ".jpeg", ".webp")
UPLOAD_MAX = 40 * 1024 * 1024
_sync_lock = threading.Lock()
SEED_PICKED_MAX = 2147483647  # a seed the Studio picks is between 1 and this
SEED_MAX = 2 ** 64 - 1        # the largest seed the engines take


# ---------------------------------------------------------------- the seed: one rule for Library pictures, stills and clips
def seed_given(seed):
    """The seed a request asks for, as a whole number, or None when it gives none (absent, empty or null)."""
    if seed is None or (isinstance(seed, str) and not seed.strip()):
        return None
    try:
        if isinstance(seed, bool) or (isinstance(seed, float) and not seed.is_integer()):
            raise ValueError
        n = int(seed)
    except (TypeError, ValueError):
        raise ValueError("The seed has to be a whole number.") from None
    if n < 0:
        raise ValueError("The seed has to be a whole number, 0 or more.")
    if n > SEED_MAX:
        raise ValueError(f"The seed has to be a whole number no larger than {SEED_MAX}.")
    return n


def seed_for(body):
    """The seed of one run. A request with no seed gets a new one, picked here for this run, so making a picture, a still
    or a take again gives another one; a seed given as a number is used as it is, so a result can be repeated on purpose."""
    n = seed_given((body or {}).get("seed"))
    return random.SystemRandom().randint(1, SEED_PICKED_MAX) if n is None else n


def seed_note(seed, what, same=""):
    """What the run card says about the seed. `same` names an earlier result made with this seed, or is empty."""
    if seed is None:
        return f"A new seed is picked when the run starts, so this {what} will not repeat an earlier one."
    return f"Seed {seed}, as asked." + (f" {same}" if same else "")


def seed_echo(p, seed, inputs, width, height):
    """What the card says when the seed asked for is the one an input picture was made with, at this same size: the
    engine then starts from the same noise as that picture and may copy it, grain included (The Red Kite, 2026-11-19:
    every Make all picture was seed 1). Said, never refused: a repeat on purpose is the owner's choice. "" otherwise."""
    if seed is None:
        return ""
    for i in inputs or []:
        it = (p.get("library") or {}).get(i.get("item")) or {}
        v = next((x for x in it.get("versions") or [] if x.get("n") == i.get("n")), None) or {}
        if (v.get("provenance") or {}).get("seed") == seed and (v.get("width"), v.get("height")) == (width, height):
            return (f"Seed {seed} is the seed {it.get('name') or i.get('item')} was made with, at this same size. The engine then starts from the same noise "
                    "as that picture, and it may copy it, grain included. Leave the seed empty for a new one.")
    return ""


GRAIN_NOTE = "The sky is much grainier than Picture 1's. Compare them before approving."


def grain(path):
    """How much fine detail the top fifth of a picture has (its sky, in an outdoor frame): the mean absolute difference
    between the picture and a blurred copy of it, in grey levels. None when the file cannot be read."""
    try:
        from PIL import Image, ImageChops, ImageFilter, ImageStat
        im = Image.open(path).convert("L")
        top = im.crop((0, 0, im.width, max(1, im.height // 5)))
        if top.width > 768:  # the measure is of the picture's texture, not its size: read at one width
            top = top.resize((768, max(1, round(top.height * 768 / top.width))))
        return ImageStat.Stat(ImageChops.difference(top, top.filter(ImageFilter.GaussianBlur(2)))).mean[0]
    except Exception:
        return None


def grain_note(new_file, first_file):
    """The note a new picture gets when its top fifth is much grainier than its Picture 1's (over 4 times, and over 10).
    A note only: the state is unchanged, nothing is made again. "" otherwise."""
    a, b = grain(new_file), grain(first_file) if first_file else None
    if a is None or b is None:
        return ""
    return GRAIN_NOTE if a > 10 and a > 4 * b else ""


def _work(root, name):
    d = os.path.join(PR.folder(root, name), "cache", "work")
    os.makedirs(d, exist_ok=True)
    return d


def out_slug(name):
    """A project name as a folder name ComfyUI accepts for its output files: letters, numbers, - and _ only.
    A project may be called "graph check"; its output folder is "graph_check"."""
    return "".join(c if (c.isascii() and c.isalnum()) or c in "-_" else "_" for c in str(name)).strip("_") or "project"


PROMPT_MAX = 8000


def use_prompt(body, built):
    """The prompt a run is given: the wording typed on the run card when it differs from the built one. -> (text, edited)"""
    t = body.get("prompt")
    if not isinstance(t, str) or not t.strip() or t.strip() == str(built).strip():
        return built, False
    if len(t) > PROMPT_MAX:
        raise ValueError(f"the prompt is {len(t)} characters; keep it under {PROMPT_MAX}")
    return t.strip(), True


def prompt_for(body, built, accepted=None, in_force=None, refused=None):
    """The prompt a run is given, and where it came from. In order: the wording typed on the run card; the prompt accepted
    in the Prompter (unless the built prompt has changed since, with the plan, the Library's words or the Studio's own
    wording: then it is out of date); the prompt the app builds.
    `in_force` (a shot's clip or still: shotruns.in_force): its run card only shows the words (plan section 25, step 5b),
    so typed wording is taken only when it is the words in force (wording typed on an earlier run, still current, keeps
    working); anything else typed raises ValueError(`refused`) before anything is drawn or queued. A Library picture
    (no `in_force`) takes the wording typed on its card, as before.
    -> (text, differs from the built one, "edited" | "prompter" | "built")"""
    base = accepted["text"] if accepted and not accepted.get("stale") else built
    text, typed = use_prompt(body, base)
    if typed and in_force is not None and text.strip() != str(in_force.get("text") or "").strip():
        raise ValueError(refused or "The run card only shows the words. Change them in Edit the shot. Nothing was started.")
    if typed:
        return text, text.strip() != str(built).strip(), "edited"
    if base is not built:
        return text, text.strip() != str(built).strip(), "prompter"
    return text, False, "built"


def fit_prompt(text, family, pictures, edited):
    """The wording as the engine reads it, held against the pictures the engine is handed. -> (text, [what to know])
    MiniMax H3-Image binds a picture by <Picture N>, so a typed 'Picture 2' is sent in that form. Wording that was typed
    or brought back from an earlier run is refused when it names a picture this run does not have: it was written for
    another set of pictures. The built prompt is not checked: the app wrote it for these pictures."""
    text = RC.for_engine(text, family)
    if not edited:
        return text, []
    named = sorted({int(n) for n in re.findall(r"\bPicture (\d+)\b", text)})
    over = [n for n in named if n < 1 or n > pictures]
    if over:
        has = f"this run has {pictures} picture{'' if pictures == 1 else 's'}" if pictures else "this run is given no picture"
        raise ValueError(f"The prompt names Picture {over[0]} and {has}. Change the wording to fit the pictures, then press Make again.")
    left = [str(n) for n in range(1, pictures + 1) if n not in named]
    if not left:
        return text, []
    return text, [f"Your wording does not name Picture {' or Picture '.join(left)}. The engine is given {'it' if len(left) == 1 else 'them'} all the same, without being told what {'it is' if len(left) == 1 else 'they are'} for."]


def last_edit(root, name, kind, target_id, recipe=None):
    """Your own wording from the newest run of this thing, when that run's prompt was edited; else None."""
    for r in reversed(RL.read(root, name)):
        t = r.get("target") or {}
        if t.get("kind", "library") == kind and t.get("id") == target_id and (recipe is None or r.get("recipe") == recipe):
            return r.get("prompt_before_motion",r.get("prompt")) if r.get("prompt_edited") else None
    return None


def _abs(root, name, rel):
    return os.path.join(PR.folder(root, name), rel.replace("/", os.sep))


def dry_run(root, name, runner, item_id, recipe, parent=None, change="", angle=None, new_design=False, engine=None, box=None, keep_detail=True, refs=None, actions=None, seed=None, frame=None, placed=False, added=None, use=None):
    """Everything the run card shows. Never queues. `seed` is the seed the run would be asked for, when one is.
    `frame`, `placed` and `added` are a Location and characters picture's: how it is framed, whether Blocking's placed
    canvases are used, and who Make all added by name (recipes._plan_refs). `use`: a three-view sheet's base version
    (Make all draws it from the design it has just made; recipes._plan_turnaround)."""
    seed = seed_given(seed)
    p = PR.load(root, name)
    pl = RC.plan(p, item_id, recipe, parent=parent, change=change, angle=angle, new_design=new_design, box=box, keep_detail=keep_detail, refs=refs, actions=actions,
                 frame=frame if isinstance(frame, dict) else None, placed=placed in (True, "1", 1, "true"), added=added if isinstance(added, list) else None,
                 use=_use(use))
    engines = runner.engines()
    eid = engine or RC.pick_engine(engines, pl)
    # the list to choose from: engines that can run now, and the one in use. An engine whose model files are gone is not offered.
    offered = [e for e in engines if pl["step"] in (e.get("steps") or []) and (not pl.get("engine") or e["id"] == pl["engine"]) and (e.get("usable") or e["id"] == eid)]
    e = next((x for x in engines if x["id"] == eid), None)
    if e:
        pl["prompt"] = RC.for_engine(pl["prompt"], e.get("family"))  # the card shows the prompt exactly as it will be sent
        if pl["inputs"] and pl["finisher"] in ("paste_back", "detail", "stitch", "resize"):  # an edit: the engine sees the picture's exact shape
            bw, bh = (pl["box"][2] - pl["box"][0], pl["box"][3] - pl["box"][1]) if pl.get("box") else (pl["inputs"][0].get("width"), pl["inputs"][0].get("height"))
            if bw and bh:
                pl["pad"] = ED.canvas_for(bw, bh, grid=32 if e.get("family") in ("minimax_h3_image", "p_h3_image") else 16, **PS.canvas(p, box=bool(pl.get("box"))))
                pl["width"], pl["height"] = pl["pad"]["canvas"]
    done = BG.runs(root)  # every film's runs on this computer: the time and the memory a picture takes belong to the machine
    # advice from other runs: whatever goes wrong inside it, the card comes back without it
    minutes = BG.safe(lambda: RL.picture_minutes(done, "library", (pl["width"], pl["height"]), len(pl["inputs"]), engine=eid)) if e else None
    why = ""
    if not e:
        why = RC.unavailable_picture(engines, pl)
    elif engine and pl["step"] not in (e.get("steps") or []):  # an engine chosen by hand works only for the pictures it is listed for
        why = f"{e['label']} is not for this picture."
    elif not e.get("usable"):
        why = f"{e['label']}: {e.get('why') or 'not ready'}"
    elif pl["recipe"] != "turn" and pl["inputs"] and len(pl["inputs"]) > int(e.get("max_refs") or 1):  # a turn's pictures are the set's views: the engine gets two
        why = f"{e['label']} takes at most {e.get('max_refs')} pictures."
    before = next((v for v in reversed(p["library"][item_id]["versions"]) if seed is not None and (v.get("provenance") or {}).get("seed") == seed
                   and (v.get("provenance") or {}).get("recipe") == pl["recipe"]), None)
    same = f"Version {before['n']} of this picture was made this way with seed {seed}: with the same wording and the same pictures, the picture would be the same." if before else ""
    echo = seed_echo(p, seed, pl["inputs"], pl["width"], pl["height"])
    same = " ".join(x for x in (same, echo) if x)
    return {"plan": pl, "engine": e, "engines": offered, "minutes": minutes, "confirm": runner.confirm, "blocked": why, "seed": seed, "seed_note": seed_note(seed, "picture", same),
            "memory": BG.card(runner, done, eid, pl["width"], pl["height"], "picture") if e else None,  # what is free now; advice, never a refusal
            "names": {i["item"]: LK._name(p, i["item"]) for i in pl["inputs"]}, "last_edit": last_edit(root, name, "library", item_id, recipe=pl["recipe"]),
            "accepted": PM.accepted(p, "picture", item_id, recipe=pl["recipe"], built=pl["prompt"])}


def _use(use):
    """A three-view sheet's base version as a request gives it: a whole number, or None (the approved picture)."""
    if use is None or use == "":
        return None
    if isinstance(use, bool) or not str(use).isdigit():
        raise ValueError("the version a sheet is drawn from is a whole number")
    return int(use)


def _job(root, name, runner, body):
    """The job and its input files for a request: shared by the check and the start, so both see the same run."""
    d = dry_run(root, name, runner, body["id"], body["recipe"], parent=body.get("parent"), change=body.get("change", ""), angle=body.get("angle"),
                new_design=bool(body.get("new_design")), engine=body.get("engine"), box=body.get("box"), keep_detail=body.get("keep_detail", True) not in (False, "0", 0),
                refs=body.get("refs"), actions=body.get("actions") if isinstance(body.get("actions"), dict) else None, seed=body.get("seed"),
                frame=body.get("frame"), placed=body.get("placed"), added=body.get("added"), use=body.get("use") if body.get("recipe") == "turnaround" else None)
    if d["blocked"]:
        raise ValueError(d["blocked"])
    pl, e = d["plan"], d["engine"]
    seed = seed_for(body)  # none given: a new one for this run, for a Library picture, a still or a take alike
    prompt, edited, source = prompt_for(body, pl["prompt"], d.get("accepted"))
    if pl["recipe"] == "angle":  # Move the camera: the LoRA's own line and nothing else; typed or refined wording is never sent
        prompt, edited, source = pl["prompt"], False, "built"
    images = [_abs(root, name, i["file"]) for i in pl["inputs"]]
    # a turn of the camera hands the engine two pictures whatever the set holds: the set's view, and the place's picture
    prompt, said = fit_prompt(prompt, e.get("family"), 2 if pl["recipe"] == "turn" else len(images), edited)
    job = {"target": {"kind": "library", "id": body["id"]}, "recipe": pl["recipe"], "engine": e["id"], "licence": e.get("licence"),
           "seed": seed, "prompt": prompt, "prompt_edited": edited, "prompt_source": source, "inputs": pl["inputs"], "width": pl["width"], "height": pl["height"],
           "finisher": pl["finisher"], "box": pl["box"], "change": pl["change"], "pad": pl.get("pad"), "actions": pl.get("actions") or None, "set": pl.get("set"), "wide": pl.get("wide")}
    if pl.get("move"):  # the camera move a moved view was made from
        job["move"] = pl["move"]
    if pl.get("frame"):  # how a Location and characters picture was framed: kept with the run and with the picture it makes
        job["frame"] = pl["frame"]
    if pl.get("blocking"):  # Blocking's canvases: the place as the frame cuts it, each character and thing at its place and size
        job["placed"] = True
        images = BL.render(root, name, PR.load(root, name), body["id"], pl, _work(root, name))
    if said:
        job["prompt_notes"] = said
    if pl["recipe"] == "region" and images:  # the engine only sees the box round the painted area
        images[0] = ED.crop(images[0], tuple(pl["box"]), os.path.join(_work(root, name), f"box_{_dt.datetime.now():%H%M%S%f}.png"))
    if pl["recipe"] == "wide" and images:  # the engine is given the place's picture in the middle of a wide grey canvas
        stamp = os.path.join(_work(root, name), f"wide_{_dt.datetime.now():%H%M%S%f}")
        given, known = ST.wide_canvas(images[0], pl["width"], pl["height"], pl["wide"]["frames"], stamp + ".png", stamp + "_known.png")
        images[0] = given
        job["wide"] = dict(pl["wide"], given=given, known=known)
    if pl["finisher"] == "as_made" and images and not pl.get("blocking") and pl["recipe"] != "angle":  # placed canvases are already the output's size
        # A new picture's first picture, when its shape is not the output's, is handed over at exactly the output's size
        # (edit.first_picture): the graph would cut it to that shape about its middle, which took the head off a Face
        # close-up's figure. A picture of the output's shape, and a place, go in as they are (turn and wide have their own finishers).
        # Move the camera's place is never fitted: the graph cuts it to the model's size about its middle, as in the trial,
        # and a place on a plain ground would otherwise get bars that the model draws into the view.
        images[0] = ED.first_picture(images[0], os.path.join(_work(root, name), f"first_{_dt.datetime.now():%H%M%S%f}.png"), pl["width"], pl["height"], pl.get("first_part") or "whole")
    if pl.get("pad") and images:
        images[0] = ED.pad_to_canvas(images[0], os.path.join(_work(root, name), f"canvas_{_dt.datetime.now():%H%M%S%f}.png"), pl["pad"])
    return job, images


async def check(root, name, runner, body):
    """Ask the engine's host whether it accepts this run, without starting it. -> {valid, error}. Never queues, logs nothing."""
    if not hasattr(runner, "check"):
        return {"valid": True, "error": "", "checked": False}
    job, images = _job(root, name, runner, body)
    out = dict(await runner.check(name, job, images), checked=True)
    if job.get("prompt_notes"):  # only when there is something to say about wording you typed
        out["warnings"] = list(job["prompt_notes"])
    return out


async def start(root, name, runner, body):
    """Start one run. Refuses without the confirm word (the Make button sends it). -> the run record."""
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")
    job, images = _job(root, name, runner, body)
    mem = BG.reading(runner)  # what was free as this run started: the next run card of this size is held against it
    pid = await runner.start(name, job, images)
    return RL.start(root, name, kind="image", prompt_id=pid, **dict(job, **({"memory": mem} if mem else {})))


def _finish(root, name, run, item_kind, result_file, files=None):
    """The slow part of bringing a Library picture in, done with no project held: the result finished at full size, in a
    temporary file the caller removes. `files` is everything the run brought back: a turn of the camera brings its own
    view of the set beside the picture. -> (the temporary file, the finisher's answer, checks, the engine's own file)"""
    parent = _abs(root, name, run["inputs"][0]["file"]) if run.get("inputs") else None
    fd, tmp = tempfile.mkstemp(suffix=".png", dir=_work(root, name))
    os.close(fd)
    cut = None
    try:
        if run.get("pad"):  # cut the mirrored strip off before the result is set back onto the parent
            fd2, cut = tempfile.mkstemp(suffix=".png", dir=_work(root, name))
            os.close(fd2)
            ED.crop_content(result_file, cut, run["pad"])
        if run["finisher"] == "turn":
            result_file, given, known = ST.pick(files or [result_file])
            fin = ST.finish(result_file, given, known, tmp)
        elif run["finisher"] == "wide":
            fin = ST.finish(result_file, (run.get("wide") or {}).get("given"), (run.get("wide") or {}).get("known"), tmp)
        else:
            fin = ED.finish(run["finisher"], parent, cut or result_file, tmp, box=run.get("box"))
        checks = [fin["check"]]
        if parent and run["finisher"] not in ("as_made", "turn", "wide"):
            checks.append({"level": "info" if fin["size_kept"] else "warn",
                           "text": f"Size {fin['size'][0]} x {fin['size'][1]}" + (", the same as the parent" if fin["size_kept"] else ", which is not the parent's size")})
        if run.get("recipe") == "angle" and run.get("inputs"):  # Move the camera: kept at the size the model works at
            pw, ph = run["inputs"][0].get("width"), run["inputs"][0].get("height")
            checks.append({"level": "info", "text": f"Made at {fin['size'][0]} x {fin['size'][1]}, the size this model works at. "
                                                    f"The place's picture is {pw} x {ph}: this view is kept at its own size, as a draft."})
        if parent and run.get("recipe") == "refs":  # a composed picture's sky against its Picture 1's (the place)
            g = grain_note(tmp, parent)
            if g:
                checks.append({"level": "warn", "text": g})
        if parent and run["finisher"] in ("paste_back", "stitch") and item_kind in ("place", "object"):
            d = ED.colour_shift(tmp, parent)
            checks.append({"level": "warn" if d > 25 else "info", "text": f"Colour shift from the parent: {d:.0f}" + (" (large: check it still matches)" if d > 25 else "")})
        return tmp, fin, checks, result_file
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    finally:
        if cut and os.path.exists(cut):
            os.remove(cut)


def _add(root, p, run, tmp, fin, checks, result_file):
    """Add a finished picture to its item as a DRAFT version. Quick: it is called with the project's lock held.
    -> (version or None, note). None when the item already has this exact picture."""
    item_id = run["target"]["id"]
    sha = PR.sha256_file(tmp)
    same = next((v for v in p["library"][item_id]["versions"] if v.get("file") and v.get("sha256") == sha), None)
    if same:
        return None, f"{item_id} already has this exact picture as version {same['n']}"
    prov = {k: run.get(k) for k in ("id", "recipe", "engine", "licence", "seed", "prompt", "prompt_edited", "prompt_source", "change", "actions", "frame", "placed", "prompt_id", "box", "set", "wide", "move")}
    if run.get("made"):  # a six-panel character sheet (refsheet.py): how it was made, its panels and its quality
        prov.update({k: run.get(k) for k in ("made", "layout", "quality")})
    prov.update(finish=fin["report"], raw=result_file)
    v = PR.add_version(root, p, item_id, tmp, source="studio", provenance=prov, checks=checks)
    v["inputs"] = {"items": {i["item"]: i["sha256"] for i in run.get("inputs") or []}}
    if run.get("inputs"):
        v["parent"] = {"item": run["inputs"][0]["item"], "n": run["inputs"][0]["n"], "file": run["inputs"][0]["file"]}
    if run["finisher"] == "wide":  # the side views arrive with it, each a draft in the place's folder
        v["sides"] = [{"item": i, "n": n} for i, n in ST.add_side_views(root, p, item_id, v, _work(root, p["name"]))]
    return v, ""


def _collect(root, p, run, result_file, files=None):
    """Finish a result at full size and add it to `p` as a DRAFT version. Returns (version or None, note).
    sync() does these two steps apart, so that the slow one is over before the project's lock is taken."""
    tmp, fin, checks, raw = _finish(root, p["name"], run, p["library"][run["target"]["id"]]["kind"], result_file, files)
    try:
        return _add(root, p, run, tmp, fin, checks, raw)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ---------------------------------------------------------------- what the engine's host says about a run
# ComfyUI keeps its queue and its history in memory. These read them; comfy_runner.py calls them with the live queue.
def host_state(prompt_queue, prompt_id):
    """Where ComfyUI has a prompt -> ("pending", None) while it waits or runs, ("history", its entry) once it has ended,
    ("lost", None) when ComfyUI does not know it: it was restarted, or the prompt was taken out of its queue.
    The queue is read first and the history second. ComfyUI moves a prompt from running into the history in one step,
    so in this order a live run is always found in one of the two. The other way round, a run that ends between the
    two looks would be found in neither, and a finished clip would be written down as lost."""
    look = getattr(prompt_queue, "get_current_queue_volatile", None) or prompt_queue.get_current_queue
    running, waiting = look()
    if any(len(x) > 1 and x[1] == prompt_id for x in list(running) + list(waiting)):
        return "pending", None
    item = prompt_queue.get_history(prompt_id=prompt_id).get(prompt_id)
    return ("history", item) if item else ("lost", None)


def _messages(item):
    out = []
    for m in ((item or {}).get("status") or {}).get("messages") or []:
        if isinstance(m, (list, tuple)) and len(m) == 2 and isinstance(m[1], dict):
            out.append((str(m[0]), m[1]))
    return out


def host_error(item):
    """Why a run failed, from its history entry -> {type, node, message}, {interrupted: True}, or None when it does not say."""
    for ev, data in reversed(_messages(item)):
        if ev == "execution_error":
            return {"type": str(data.get("exception_type") or ""), "node": str(data.get("node_type") or ""),
                    "message": " ".join(str(data.get("exception_message") or "").split())[:200]}
        if ev == "execution_interrupted":
            return {"interrupted": True}
    return None


def host_seconds(item):
    """How long the run itself took, from the times ComfyUI wrote down when it started and when it ended; None if unknown."""
    at = {ev: data.get("timestamp") for ev, data in _messages(item) if isinstance(data.get("timestamp"), (int, float))}
    start = at.get("execution_start")
    end = next((at[k] for k in ("execution_success", "execution_error", "execution_interrupted") if k in at), None)
    if start is None or end is None or end < start:
        return None
    return (end - start) / 1000.0


LOST = ("ComfyUI no longer has this run: it was restarted, or the run was taken out of its queue. Nothing was retried. "
        "If the run had already finished, its file is in ComfyUI's output folder, under ai_director_studio.")
HELD_MAX = 20  # looks in a row at a finished run that could not be saved for a passing reason, before it is marked failed
_held = {}


def failure_text(run, info=None):
    """The sentence a failed run is given: what went wrong as the host tells it, and what to do about it when that is known."""
    if not info:
        return "The engine reported an error. Nothing was retried."
    if info.get("interrupted"):
        return "The run was stopped in ComfyUI before it finished. Nothing was retried."
    words = f"{info.get('type') or ''} {info.get('message') or ''}".lower()
    if "outofmemory" in words or "out of memory" in words or "allocation on device" in words:
        size = f"{run.get('width')} x {run.get('height')}"
        if (run.get("target") or {}).get("kind") == "clip":
            return f"The graphics card ran out of memory at {size}, {run.get('frames')} frames. Free the card, or choose a smaller quality or a shorter shot. Nothing was retried."
        if (run.get("target") or {}).get("kind") == "views":  # Views of this place: one clip (placeviews.py)
            return f"The graphics card ran out of memory at {size}, {run.get('frames')} frames. Free the card (close Unreal Editor), or choose Preview. Nothing was retried."
        if run.get("recipe") == "charsheet":  # a six-panel character sheet: the H3 reference model (refsheet.py)
            # Fast is the smaller of the two: offered only after a Full run, never to someone who has just pressed it
            fast = ", or choose Fast" if run.get("quality") == "full" else ""
            return f"The graphics card ran out of memory at {size}. Free the card (close Unreal Editor){fast}. Nothing was retried."
        n = 2 if run.get("recipe") == "turn" else len(run.get("inputs") or [])
        return (f"The graphics card ran out of memory at {size}" + (f" with {n} picture{'' if n == 1 else 's'}" if n else "")
                + ". Free the card, or set this film's pictures to drafts (Story, Look and places). Nothing was retried.")
    said = ": ".join(x for x in (info.get("type"), info.get("message")) if x).rstrip(". ")
    return f"The engine reported an error{' in ' + info['node'] if info.get('node') else ''}{': ' + said if said else ''}. Nothing was retried."


def _ask(runner, method, prompt_id):
    """An optional question to the runner. No answer is not an error."""
    if not hasattr(runner, method):
        return None
    try:
        return getattr(runner, method)(prompt_id)
    except Exception:
        return None


def _seconds(runner, run):
    """How long a run took: the host's own times when it has them. The clock on the wall is only the fallback, because a
    run is often looked at long after it ended (the page was closed), and these seconds feed the time on the next run card."""
    s = _ask(runner, "run_seconds", run["prompt_id"])
    if isinstance(s, (int, float)) and s > 0:
        return max(1, int(round(s)))
    return max(1, int((_dt.datetime.now() - _dt.datetime.fromisoformat(run["at"])).total_seconds()))


class LogHeld(Exception):
    """The picture or clip is in the project and saved; only its 'done' line could not be written to the run log."""


def _listed(p):
    """Every media file the project lists: Library pictures, stills, takes and their latents."""
    out = set()
    for it in (p.get("library") or {}).values():
        out.update(v.get("file") for v in it.get("versions") or [])
    for sh in (p.get("shots") or {}).values():
        out.update(v.get("file") for v in (sh.get("still") or {}).get("versions") or [])
        for v in (sh.get("layout") or {}).get("versions") or []:  # a layout and its control picture
            out.update((v.get("file"), v.get("control_file")))
        for t in sh.get("takes") or []:
            out.update((t.get("file"), t.get("latent")))
            out.update((t.get("tail") or {}).get("files") or [])  # the lossless tail frames kept beside a take
    out.discard(None)
    return out


def _take_back(root, name, p, before):
    """A save that did not happen: remove the copies this same call had just put into media. No saved project lists
    them and the engine's own file is still in its output folder, so nothing that was made is lost."""
    real = lambda x: os.path.normcase(os.path.realpath(x))
    media = real(os.path.join(PR.folder(root, name), "media"))
    for rel in _listed(p) - before:
        path = _abs(root, name, rel)
        if real(path).startswith(media + os.sep):
            try:
                os.remove(path)
            except OSError:
                pass


def _already(p, run, kind):
    """The version or take this run already put into the project (the run's id is in its provenance), or None.
    Pictures from before the id was kept, uploads and imports have none, so they never match."""
    tid = run["target"]["id"]
    if kind == "still":
        rows = ((p["shots"].get(tid) or {}).get("still") or {}).get("versions") or []
    elif kind == "clip":
        rows = (p["shots"].get(tid) or {}).get("takes") or []
    elif kind == "layout":
        rows = ((p["shots"].get(tid) or {}).get("layout") or {}).get("versions") or []
    elif kind == "views":  # Views of this place: the run's frames are versions of the place's orbit views, not of the place
        from . import placeviews as PVW
        return PVW.already(p, run)
    else:
        rows = (p["library"].get(tid) or {}).get("versions") or []
    return next((v for v in rows if run.get("id") and (v.get("provenance") or {}).get("id") == run["id"]), None)


def _bring_in(root, name, run, kind, files, latent, secs):
    """Bring one finished run into the project and write its 'done' event. The slow work comes first, with nothing held;
    then, under the project's lock: a fresh copy of the project, the new picture or clip, the save.
    A run that is in the project already (its 'done' line could not be written at an earlier look) is not added again:
    only the line is written. A save that fails takes this call's own copies back out of media, so the next look
    starts clean. -> what arrived, or None when the item already had this exact picture."""
    from . import shotruns as SR  # here, not at the top: shotruns builds on this module
    from . import placeviews as PVW
    tid = run["target"]["id"]
    from . import ltx
    sequence = kind == "clip" and run.get("segments")
    shot = kind in ("still", "clip", "layout")  # a layout belongs to its shot, as a still does: never a Library item
    views = kind == "views"  # Views of this place: one clip, cut into several draft views of the place (placeviews.py)

    def done(v):
        if views:  # the first new view and how many came in: the page opens that view, not the place
            result = {"item": v["item"], "n": v["n"], "file": v["file"], "count": v.get("count", 1)}
        else:
            result = {"shot": tid, "kind": kind, "n": v["n"], "file": v["file"]} if shot else {"item": tid, "n": v["n"], "file": v["file"]}
        try:
            RL.event(root, name, run["id"], "done", seconds=secs, result=result)
        except OSError as e:
            raise LogHeld(str(e)) from None
        if views:
            return {"item": v["item"], "n": v["n"]}
        return {"kind": kind, "shot": tid, "n": v["n"]} if shot else {"item": tid, "n": v["n"]}

    with PR.locked(root, name):
        first = PR.load(root, name)
        was = _already(first, run, kind)
        if was:
            return done(was)
    tmp, cut = None, None
    try:
        if sequence:
            outputs = ltx.inspect_outputs(run, files, SR.clip_facts)
        elif shot:
            facts = SR.clip_facts(files[0]) if kind == "clip" else None  # ffmpeg reads the clip before the lock is taken, so the hold is the copy alone
        elif views:
            cut = PVW.cut_frames(root, name, run, files[0])  # ffmpeg cuts the views out before the lock is taken
        else:
            tmp, fin, checks, raw = _finish(root, name, run, first["library"][tid]["kind"], files[0], files)
        with PR.locked(root, name):
            p = PR.load(root, name)
            before, note = _listed(p), ""
            try:
                if kind == "still":
                    v = SR.collect_still(root, p, run, files[0])
                elif kind == "layout":
                    v = SR.collect_layout(root, p, run, files)
                elif sequence:
                    v = ltx.collect(root, p, run, outputs)
                elif kind == "clip":
                    v = SR.collect_clip(root, p, run, files[0], latent, facts=facts, tail_files=[f for f in files[1:] if str(f).lower().endswith(".png")])
                elif views:
                    v = PVW.collect(root, p, run, cut, video=files[0])
                    note = "" if v else "the views are in the place's folder already"
                else:
                    v, note = _add(root, p, run, tmp, fin, checks, raw)
                if v:
                    PR.save(root, p)
            except BaseException:
                _take_back(root, name, p, before)
                raise
            if not v:
                RL.event(root, name, run["id"], "done", seconds=secs, note=note)
                return None
            return done(v)
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)
        if cut:
            PVW.drop(cut)


def _not_brought_in(run, kind, e, file):
    what = {"still": "still", "clip": "clip", "layout": "layout", "views": "clip for the views"}.get(kind, "picture")
    tid = (run.get("target") or {}).get("id")
    if isinstance(e, KeyError) and e.args and e.args[0] == tid:
        why = f"{tid} is not in the project any more"
    else:
        why = (str(e.args[0]) if isinstance(e, KeyError) and e.args else str(e)).strip().rstrip(".") or type(e).__name__
    return f"The {what} was made but could not be brought into the project: {why}. The file is still at {file}. Nothing was retried."


def sync(root, name, runner):
    """Look at every run that is still out: collect the finished, mark the failed. Safe to call often.
    Each run is looked at on its own: one that cannot be brought in is marked failed once, with the reason and where its
    file is, and the runs after it are still looked at. Nothing is started, or started again, from here.
    -> {runs, live: {run id: percent}, arrived: [{item, n}], failed: [{id, target, error}], held: [run id]}"""
    live, arrived, failed, held = {}, [], [], []
    if not _sync_lock.acquire(blocking=False):
        return {"runs": RL.read(root, name), "live": live, "arrived": arrived, "failed": failed, "held": held, "busy": True}
    try:
        log = RL.read(root, name)  # read once; again at the end only when this look wrote something to it
        out = [r for r in log if r.get("status") in ("queued", "running") and r.get("prompt_id")]
        wrote = []

        def fail(r, secs, error):
            wrote.append(r["id"])
            try:
                RL.event(root, name, r["id"], "failed", seconds=secs, error=error)
            except OSError:  # the run log itself cannot be written: this run is looked at again next time, the rest go on
                live[r["id"]] = None
                return
            failed.append({"id": r["id"], "target": r.get("target"), "error": error})

        for r in out:
            kind = (r.get("target") or {}).get("kind", "library")
            key = (os.path.normcase(os.path.abspath(PR.folder(root, name))), r["id"])
            latent = None
            try:
                if kind in ("clip", "views"):  # a views run is a clip (placeviews.py)
                    st, files, latent, pct = runner.clip_status(r["prompt_id"])
                else:
                    st, files, pct = runner.status(r["prompt_id"])
            except Exception:  # this run's state could not be read just now: it is looked at again next time, the rest go on
                live[r["id"]] = None
                continue
            if st == "pending":
                live[r["id"]] = pct
                continue
            secs = _seconds(runner, r)
            if st == "lost":
                _held.pop(key, None)
                fail(r, secs, LOST)
                continue
            if st == "error" or not files:
                _held.pop(key, None)
                fail(r, secs, failure_text(r, _ask(runner, "error", r["prompt_id"])))
                continue
            try:
                got = _bring_in(root, name, r, kind, files, latent, secs)
            except LogHeld:
                # It is in the project and saved; only the run log could not be written. Nothing is added again: the next
                # look writes the line. It is not marked failed for this, because it did arrive.
                wrote.append(r["id"])
                _held.pop(key, None)
                live[r["id"]] = pct
                held.append(r["id"])
                continue
            except (PR.Conflict, PermissionError) as e:
                # Passing: the project was saved from another program at that moment, or Windows held a file. The run stays
                # out and is brought in at the next look. Bringing a finished file in is not a generation: no engine runs again.
                _held[key] = _held.get(key, 0) + 1
                if _held[key] < HELD_MAX:
                    live[r["id"]] = pct
                    held.append(r["id"])
                    continue
                _held.pop(key, None)
                fail(r, secs, _not_brought_in(r, kind, e, files[0]))
                continue
            except Exception as e:
                _held.pop(key, None)
                fail(r, secs, _not_brought_in(r, kind, e, files[0]))
                continue
            _held.pop(key, None)
            wrote.append(r["id"])
            if got:
                arrived.append(got)
                reviews = getattr(runner,"still_reviews",None)
                if kind == "still" and reviews is not None:
                    try:
                        reviews.enqueue(name,got["shot"],got["n"])
                    except Exception:
                        # The draft is already committed. A review failure cannot fail or replay a render.
                        logging.exception("Could not schedule the local still check")
        return {"runs": RL.read(root, name) if wrote else log, "live": live, "arrived": arrived, "failed": failed, "held": held}
    finally:
        _sync_lock.release()


def making(root, name):
    """What is being made right now, by the run log -> {"library": {item ids}, "still": {shot ids}, "clip": {shot ids},
    "views": {place ids}, ...}."""
    out = {"library": set(), "still": set(), "clip": set(), "layout": set()}  # another kind ("views") is added when a run of it is out
    for r in RL.read(root, name):
        t = r.get("target") or {}
        if r.get("status") in ("queued", "running") and t.get("id"):
            out.setdefault(t.get("kind", "library"), set()).add(t["id"])
            if t.get("kind") == "clip":
                out["clip"].update(part["id"] for part in r.get("segments", []))
    return out


def not_while_making(root, name, shot_id=None, then=None):
    """Refuse a change that takes shots away (one shot, or with shot_id None the whole plan) while a still or a clip for
    one of them is being made: when it arrived it would have no shot to go to, or would land on another shot that was
    given the same number."""
    m = making(root, name)
    out = sorted(s for s in m["still"] | m["clip"] | m["layout"] if shot_id is None or s == shot_id)
    if out:
        one = len(out) == 1
        what = " and ".join(f"{s}'s {'clip' if s in m['clip'] else 'still' if s in m['still'] else 'layout'}" for s in out[:3]) + (" and more" if len(out) > 3 else "")
        raise ValueError(f"{what} {'is' if one else 'are'} being made. " + (then or f"Wait until {'it has' if one else 'they have'} arrived, then try again."))


def remove_shot(root, name, shot_id, change=None):
    """Take a shot out of the film (project.remove_shot), but not while a still or a clip for it is being made.
    `change(root, name, fn)`: how the film is loaded, changed and saved (the route's asks first: shotruns.guard)."""
    with PR.locked(root, name):
        not_while_making(root, name, shot_id, then="A shot can only be taken out before anything is made for it.")
        return (change or globals()["change"])(root, name, lambda p: PR.remove_shot(p, shot_id))


# ---------------------------------------------------------------- turning the camera: a place's set (ads/placeset.py)
def turn_card(root, name, runner, item_id, yaw, differs=None):
    """What turning the camera to `yaw` would do: the views the set has, about how much of the frame is known, the prompt.
    Nothing is saved and nothing starts."""
    p = PR.load(root, name)
    base = PR.base_of(p, item_id)
    there = ST.find_view(p, base, yaw)
    out = {"base": base, "name": p["library"][base]["name"], "yaw": ST.norm(yaw), "label": ST.label(yaw), "confirm": runner.confirm, "blocked": "", "plan": None, "engine": None,
           "views": [{"item": v["item"], "yaw": v["yaw"], "label": ST.label(v["yaw"])} for v in ST.views(p, base)],
           "exists": bool(there), "differs": (there or {}).get("differs", ""), "step": ST.STEP}
    try:
        it = ST.ensure_view(p, base, yaw, differs)  # in this copy only: p is not saved
        pl = RC.plan(p, it["id"], "turn")
    except ValueError as e:
        out["blocked"] = str(e)
        return out
    engines = runner.engines()
    e = next((x for x in engines if x["id"] == RC.pick_engine(engines, pl)), None)
    if not e:
        out["blocked"] = "No engine on this computer can make this picture yet."
    elif not e.get("usable"):
        out["blocked"] = f"{e['label']}: {e.get('why') or 'not ready'}"
    else:
        pl["prompt"] = RC.for_engine(pl["prompt"], e.get("family"))
    out.update(plan=pl, engine=e, item=it["id"], minutes=BG.safe(lambda: RL.picture_minutes(BG.runs(root), "library", (pl["width"], pl["height"]), len(pl["inputs"]), engine=e["id"])) if e else None)
    return out


async def turn(root, name, runner, body):
    """Make one new angle of a place: its Library entry is added to the place's folder if it is not there, and one run
    starts. Refuses without the confirm word, and before anything is saved when the angle cannot be made."""
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")

    def entry(p):
        it = ST.ensure_view(p, body["id"], body["yaw"], body.get("differs"))
        RC.plan(p, it["id"], "turn")
        return it["id"]
    item_id = change(root, name, entry)
    run = await start(root, name, runner, {"id": item_id, "recipe": "turn", "confirm": body["confirm"], "seed": body.get("seed"), "engine": body.get("engine")})
    return dict(run, item=item_id)


def wide_card(root, name, runner, item_id, differs=None):
    """What making a place's wide view would do. Nothing is saved and nothing starts."""
    p = PR.load(root, name)
    base = PR.base_of(p, item_id)
    there = ST.wide_of(p, base)
    out = {"base": base, "name": p["library"][base]["name"], "confirm": runner.confirm, "blocked": "", "plan": None, "engine": None,
           "exists": bool(there and there.get("versions")), "differs": (there or {}).get("differs", ""), "frames": ST.WIDE_FRAMES}
    try:
        it = ST.ensure_wide(p, base, differs)  # in this copy only: p is not saved
        pl = RC.plan(p, it["id"], "wide")
    except ValueError as e:
        out["blocked"] = str(e)
        return out
    engines = runner.engines()
    e = next((x for x in engines if x["id"] == RC.pick_engine(engines, pl)), None)
    if not e:
        out["blocked"] = "No engine on this computer can make this picture yet."
    elif not e.get("usable"):
        out["blocked"] = f"{e['label']}: {e.get('why') or 'not ready'}"
    else:
        pl["prompt"] = RC.for_engine(pl["prompt"], e.get("family"))
    out.update(plan=pl, engine=e, item=it["id"])
    return out


async def wide(root, name, runner, body):
    """Make a place's wide view: its Library entry is added to the place's folder if it is not there, and one run starts.
    Refuses without the confirm word, and before anything is saved when it cannot be made."""
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")

    def entry(p):
        it = ST.ensure_wide(p, body["id"], body.get("differs"))
        RC.plan(p, it["id"], "wide")
        return it["id"]
    item_id = change(root, name, entry)
    run = await start(root, name, runner, {"id": item_id, "recipe": "wide", "confirm": body["confirm"], "seed": body.get("seed"), "engine": body.get("engine")})
    return dict(run, item=item_id)


# ---------------------------------------------------------------- Move the camera: a place from another spot round it (ads/placeset.py)
MOVE_LEFT = "The view is added to the place's folder when you press, and stays there if the run cannot start."
SHEET_LEFT = "The sheet is added to the folder when you press, and stays there if the run cannot start."
SHEET_LABEL = "Three-view sheet"


def sheet_card(root, name, runner, item_id, use=None, p=None):
    """What making a person's or a thing's three-view sheet would do. Nothing is saved and nothing starts. `use`: the base
    version it is drawn from (None: the approved one; "pending": the design Make all would make just before it). `p`: the
    project as already read (Make all's list reads it once)."""
    p = copy.deepcopy(p) if p is not None else PR.load(root, name)
    base = PR.base_of(p, item_id)
    there = RC.sheet_of(p, base)
    out = {"base": base, "name": p["library"][base]["name"], "confirm": runner.confirm, "blocked": "", "plan": None, "engine": None,
           "exists": bool(there and there.get("versions")), "item": there["id"] if there else None, "note": SHEET_LEFT}
    try:
        it = RC.ensure_sheet(p, base)  # in this copy only: p is not saved
        pl = RC.plan(p, it["id"], "turnaround", use=use if use == "pending" else _use(use))
    except ValueError as e:
        out["blocked"] = str(e)
        return out
    engines = runner.engines()
    e = next((x for x in engines if x["id"] == RC.pick_engine(engines, pl)), None)
    if not e:
        out["blocked"] = "No engine on this computer can make this picture yet."
    elif not e.get("usable"):
        out["blocked"] = f"{e['label']}: {e.get('why') or 'not ready'}"
    else:
        pl["prompt"] = RC.for_engine(pl["prompt"], e.get("family"))
    out.update(plan=pl, engine=e, item=it["id"], minutes=BG.safe(lambda: RL.picture_minutes(BG.runs(root), "library", (pl["width"], pl["height"]), len(pl["inputs"]), engine=e["id"])) if e else None)
    return out


async def sheet(root, name, runner, body):
    """Make one three-view sheet: its Library entry is added to the folder if it is not there, and one run starts, its
    result a draft. Refuses without the confirm word, and before anything is saved when the sheet cannot be made.
    `use` in the body: the base's version to draw it from (Make all: the design it has just made), else the approved one."""
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")

    use = _use(body.get("use"))

    def entry(p):
        it = RC.ensure_sheet(p, body["id"])
        RC.plan(p, it["id"], "turnaround", use=use)
        return it["id"]
    item_id = change(root, name, entry)
    run = await start(root, name, runner, {"id": item_id, "recipe": "turnaround", "use": use, "confirm": body["confirm"], "seed": body.get("seed"), "engine": body.get("engine")})
    return dict(run, item=item_id)


def move_choices():
    """What the Move the camera dialog offers, from the one table of words (placeset.MOVE_LABELS): [[word, label]]."""
    return {k: [[w, lab[1]] for w, lab in ST.MOVE_LABELS[one].items()] for k, one in (("directions", "direction"), ("heights", "height"), ("distances", "distance"))}


def _move_body(body):
    return {k: body.get(k) for k in ("direction", "height", "distance") if body.get(k)}


def move_card(root, name, runner, item_id, move):
    """What moving the camera would do: the line the model is given, the size, the time. Nothing is saved, nothing starts."""
    p = PR.load(root, name)
    base = PR.base_of(p, item_id)
    m = RC.move_of(move)
    out = {"base": base, "name": p["library"][base]["name"], "move": m, "choices": move_choices(), "line": "", "label": "", "confirm": runner.confirm,
           "blocked": "", "plan": None, "engine": None, "exists": False, "size": None, "place_size": None, "cut_share": None, "minutes": None,
           "gpu_note": "", "memory": None, "licence": None, "item": None, "note": MOVE_LEFT}
    try:
        q = copy.deepcopy(p)  # in this copy only: nothing is saved
        view_id, existed = ST.ensure_move(q, item_id, m)
        pl = RC.plan(q, view_id, "angle")
        out.update(label=ST.move_label(m), exists=existed, item=view_id if existed else None)
    except ValueError as e:
        out["blocked"] = str(e)
        return out
    engines = runner.engines()
    e = next((x for x in engines if x["id"] == RC.pick_engine(engines, pl)), None) or next((x for x in engines if x["id"] == pl["engine"]), None)
    if not e:
        out["blocked"] = "No engine on this computer can make this picture yet."
    elif not e.get("usable"):
        out["blocked"] = f"{e['label']}: {e.get('why') or 'not ready'}"
    W, H = pl["width"], pl["height"]
    v = pl["inputs"][0]
    done = BG.runs(root)
    mins = BG.safe(lambda: RL.picture_minutes(done, "library", (W, H), 1, engine=e["id"])) if e else None
    if mins is None and e and e.get("est_s"):
        mins = float(e["est_s"]) / 60.0
    out.update(plan=pl, engine=e, line=pl["prompt"], size=[W, H], place_size=[v.get("width"), v.get("height")],
               cut_share=round(PS.cover_crop_share(v["width"], v["height"], W, H), 4) if v.get("width") and v.get("height") else None,
               minutes=mins, gpu_note=(e or {}).get("gpu_note", ""), licence=(e or {}).get("licence"),
               memory=BG.card(runner, done, e["id"], W, H, "picture") if e else None)
    return out


async def move(root, name, runner, body):
    """Move the camera: the view is added to the place's folder if it is not there, and one run starts. Refuses without the
    confirm word, and before anything is saved when the view cannot be made. An empty view left by a run that could not
    start stays: nothing is deleted."""
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")
    m = _move_body(body)

    def entry(p):
        view_id, _ = ST.ensure_move(p, body["id"], m)
        RC.plan(p, view_id, "angle")
        return view_id, PR.base_of(p, view_id)
    view_id, base = change(root, name, entry)
    run = await start(root, name, runner, {"id": view_id, "recipe": "angle", "parent": base, "confirm": body["confirm"], "seed": body.get("seed")})
    return dict(run, item=view_id)


# ---------------------------------------------------------------- Library edits that are not runs
def upload(root, name, item_id, filename, data_b64):
    ext = os.path.splitext(str(filename))[1].lower()
    if ext not in UPLOAD_EXT:
        raise ValueError("add a PNG, JPEG or WebP picture")
    raw = base64.b64decode(str(data_b64).split(",")[-1])
    if len(raw) > UPLOAD_MAX:
        raise ValueError("that picture is over 40 MB")
    PR.load(root, name)["library"][item_id]  # a look only: no such project or item is said before anything is written
    fd, tmp = tempfile.mkstemp(suffix=ext, dir=_work(root, name))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        from PIL import Image
        with Image.open(tmp) as im:
            im.verify()
        with PR.locked(root, name):  # the file is written and checked first; only load, add and save are done under the lock
            p = PR.load(root, name)
            v = PR.add_version(root, p, item_id, tmp, source="upload", provenance={"filename": os.path.basename(str(filename))})
            PR.save(root, p)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return v


def change(root, name, fn):
    """Load, change, save: for approve, lock, text and new items. The three steps are done under the project's lock, so a
    picture that arrives at the same moment (sync) waits for them, and neither change is lost."""
    with PR.locked(root, name):
        p = PR.load(root, name)
        out = fn(p)
        PR.save(root, p)
    return out


def set_text(p, item_id, fields):
    it = p["library"][item_id]
    if it.get("locked") and any(k in fields for k in ("description", "descriptions", "differs")):
        raise PermissionError(f"{it['name']} is locked; unlock it before changing its description")
    if it.get("base") and it["kind"] != "place" and isinstance(fields.get("name"), str) and fields["name"].strip() != it["name"]:
        raise ValueError(f"{it['name']} takes its name from the base of its folder. Rename the base, or take this one out of the folder first.")
    # a place's words become the owner's (they come before the film's shared words, project.own_words_first) only when this
    # Save changes them: the Edit dialog sends every box, changed or not. In an imported film only a changed description
    # does it: the camera line and the light are used in either order, and the old app's words must never come back.
    said = lambda k: " ".join(str(fields[k]).split()) if isinstance(fields.get(k), str) else None
    was = lambda k: " ".join(str(it.get(k) or "").split())
    if it["kind"] == "place" and any(said(k) and said(k) != was(k) for k in (("description",) if p.get("imported_from") else ("description",) + PR.PLACE_OWN)):
        it[PR.OWN_MARK] = True
    for k in ("name", "description", "place", "light", "differs", "sheet", "scale") + (PR.PLACE_OWN if it["kind"] == "place" else ()):
        if k in fields and isinstance(fields[k], str) and not (k in PR.PLACE_OWN and k not in it and not fields[k].strip()):  # an empty box adds nothing
            it[k] = fields[k].strip()
    if it["kind"] != "place" and it["name"]:
        for f in PR.followers(p, item_id):  # followers carry their base's name
            p["library"][f]["name"] = it["name"]
    if "sacred" in fields:  # a sacred or revered figure: true or false; null goes back to the rule by name (compile.sacred)
        if it["kind"] != "person":
            raise ValueError("only a person can be marked as a sacred figure")
        if fields["sacred"] is None or fields["sacred"] == "":
            it.pop("sacred", None)
        else:
            it["sacred"] = fields["sacred"] is True or str(fields["sacred"]).strip().lower() in ("true", "1", "yes")
    if "size_cm" in fields:  # a person's height or a thing's longest side, in centimetres; "" takes it away
        SZ.set_size(it, fields["size_cm"])
    if "measure_what" in fields or "measure_cm" in fields:  # a place's measured feature: what, and how many centimetres across
        SZ.set_measure(it, fields.get("measure_what"), fields.get("measure_cm"))
    if isinstance(fields.get("descriptions"), dict):
        it["descriptions"] = {str(k): str(v).strip() for k, v in fields["descriptions"].items() if str(v).strip()}
    if not it["name"]:
        raise ValueError("a Library item needs a name")
    return it


def new_item(p, kind, name):
    name = " ".join(str(name or "").split())
    if not name:
        raise ValueError("give it a name")
    prefix = {"place": "PL", "person": "CH", "object": "OB", "voice": "VO"}.get(kind)
    if not prefix:
        raise ValueError("choose a place, a person, an object or a voice")
    stem = prefix + "_" + "_".join("".join(c for c in w if c.isalnum()).upper() for w in name.split() if any(c.isalnum() for c in w))[:40]
    iid, n = stem, 2
    while iid in p["library"] or iid in PR.binned(p, "items"):  # an item in the bin keeps its id
        iid, n = f"{stem}_{n}", n + 1
    return PR.add_item(p, iid, kind, name)
