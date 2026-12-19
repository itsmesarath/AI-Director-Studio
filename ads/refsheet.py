"""Character sheet, six panels (H3 reference): one still picture of a person or a thing, made by MiniMax H3's reference model.

Why: The reference design is the character sheet of
Mickmumpitz's public H3 workflow pack. That pack does not use H3-Image. It runs the H3 reference model (Ref2VA) as a still
engine: the shortest clip H3 makes (5 frames), told that the frame holds completely still, and keeps frame 0. The settings
here are learned from it (clipgraph.still_graph: the model, "max" reference size, the sigma shift, the sampler, the beta
schedule, the steps, 2016 x 1152: 1.5 times H3's wide 1344 x 768) and so is the layout: two rows of three panels, the whole figure at one scale
from the front, in strict profile and from behind on top, and three heads below, each with another expression. Only the
settings and the layout are taken: every word of the prompt is the Studio's own, in H3's reference fields
(.claude/skills/cinematic-h3-director/references/h3-structure.md), and it carries no ban words (compile.BAN). A test
(tests/test_ads_refsheet.py) holds the hashes of the pack's six-word phrases, so no sentence of it can come back in. Two of the
pack's own warnings are kept as rules: a finished sheet given as the reference gets its layout copied (so Picture 1 is
the person's or thing's single design picture, never a sheet or a view: recipes.sheet_from's rule, and a picture shaped
like a sheet is warned of), and numbered panels get numbers drawn in (so the panels are said in words, and the prompt
asks for plain panels with nothing written on them).

A thing has its own layout: three views of the whole thing at one scale (three-quarter, front, back) on top, and three
close-ups of its details below. A sacred figure (hard rule 10) carries the respect line, and its three heads are calm:
a neutral face, a calm one in profile and a serene one; nobody else's expressions are given to a sacred figure.

The result is a version of the same sheet item as the H3-Image three-view sheet (recipes.ensure_sheet, the folder's
"turnaround" item), so links.sheet_stands, the Next list and reference clips treat it as that sheet. Its provenance says
how it was made (`made`: "h3 reference still, six panels") and which panels it has (`layout`), and compile.sheet_panels
names the six panels for a reference clip. The H3-Image three-view sheet works as before.

The rules every run keeps (CLAUDE.md, hard rules 2 and 3, 14): the card is a dry run that saves and queues nothing; the
start is refused without the Library picture's confirm word (GENERATE), checked before anything else, and one press
starts one run through the H3 lane; nothing retries; the result is brought in by runs.sync as any Library picture is,
and arrives as a DRAFT. Make all never makes it (makeall.py): it has its own press. H3's pictures may not train other
models without MiniMax's written yes: the dialog says so.
"""
import os

from . import budget as BG
from . import clipgraph as CG
from . import compile as CP
from . import lint as LN
from . import project as PR
from . import recipes as RC
from . import runlog as RL
from . import runs as RUNS

RECIPE = "charsheet"
MADE = "h3 reference still, six panels"
LABEL = "Character sheet, six panels (H3 reference)"
QUALITIES = ("fast", "full")
LAYOUTS = {"person": "person6", "object": "thing6"}  # by kind; a person who does not stand (recipes.standing_sheet) has creature6
ALL_LAYOUTS = ("person6", "creature6", "thing6")
TRAIN = "Pictures made with MiniMax H3 may not be used to train other AI models without MiniMax's written agreement."
UNREAL = "Close Unreal Editor before pressing Full: the reference model needs most of the graphics card's memory."
FIRST = ("Picture 1 is the approved picture of the whole figure, never a sheet or a view: a finished sheet given as the reference "
         "gets its layout copied.")
FACES = {"open": ("a quiet, relaxed expression", "a warm, gentle smile", "a surprised look, the eyebrows raised"),
         "sacred": ("a calm, neutral expression", "a calm, attentive expression", "a serene, peaceful expression")}
PANELS = {"person6": ["Top left: the whole figure from the front", "Top middle: the whole figure from the side, in strict profile",
                      "Top right: the whole figure from behind", "Bottom left: the face from the front", "Bottom middle: the face side-on",
                      "Bottom right: the face turned three-quarters"],
          "creature6": ["Top left: the whole body from the front", "Top middle: the whole body from the side, in strict profile",
                        "Top right: the whole body from behind", "Bottom left: the head close, from the front", "Bottom middle: the head close, side-on",
                        "Bottom right: the head close, turned three-quarters"],
          "thing6": ["Top left: the whole thing in three-quarter view", "Top middle: the whole thing from the front", "Top right: the whole thing from behind",
                     "Bottom left: a close-up of its surface and material", "Bottom middle: a close-up of its most distinctive part",
                     "Bottom right: a close-up of where its parts meet"]}


def _base(p, item_id):
    """The person or thing a sheet is for -> its item. Refuses, in the dialog's words, anything else."""
    if item_id not in p["library"]:
        raise KeyError(item_id)
    b = p["library"][PR.base_of(p, item_id)]
    if b["kind"] not in LAYOUTS:
        raise ValueError("A character sheet is made for a person or a thing. A place has Views of this place.")
    return b


def layout_of(p, b):
    """The panels a person's or thing's sheet has: a thing's, a standing figure's, or (a creature, an animal or a newborn,
    recipes.standing_sheet false) the whole body and the head close, so a reference clip never calls a firefly's close
    views head-and-shoulders (compile.SHEET_PANELS["creature6"])."""
    if b["kind"] != "person":
        return LAYOUTS[b["kind"]]
    return "person6" if RC.standing_sheet(p, b) else "creature6"


def faces(p, b):
    """The three heads' expressions: calm ones only for a sacred figure (hard rule 10)."""
    return FACES["sacred" if CP.sacred(p, b) else "open"]


def prompt(p, base_id):
    """The sheet's prompt in H3's reference fields, in MiniMax's order: subject_definitions, summary, retention_analysis,
    detailed_description, overall_soundscape, non_diegetic_music. -> {text, fields, warnings}"""
    b = p["library"][PR.base_of(p, base_id)]
    person = b["kind"] == "person"
    words = CP._sentence(PR.full_text(p, b))
    look, _ = LN.look_for_sheet((p.get("text") or {}).get("style"))
    people = [x["name"] for x in p["library"].values() if x.get("kind") == "person"]
    who = b["name"] if person else CP._the(b["name"], people)
    warnings = []
    if person:
        f1, f2, f3 = faces(p, b)
        if RC.standing_sheet(p, b):
            top = ("Along the top, <Subject 1> head to toe three times at one scale, standing easy with the arms a little out from the sides: "
                   "facing us on the left, turned side-on in strict profile in the middle, seen from the back on the right.")
            bottom = (f"Along the bottom, <Subject 1>'s head and shoulders three times, larger and at one scale: facing us on the left with {f1}; "
                      f"side-on in the middle with {f2}; turned three-quarters on the right with {f3}.")
        else:  # a firefly, an animal or a newborn: the whole body as it holds itself, no arms and no shoulders asked for
            top = ("Along the top, the whole body of <Subject 1> three times at one scale, each as it naturally holds itself: "
                   "facing us on the left, turned side-on in strict profile in the middle, seen from the back on the right.")
            bottom = (f"Along the bottom, close views of <Subject 1>'s head three times, at one scale: facing us on the left with {f1}; "
                      f"side-on in the middle with {f2}; turned three-quarters on the right with {f3}.")
        keep = "the face, build, hair, costume, props and colours of <Picture 1>, unchanged"
        respect = CP.respect_line(p, [b], posed=True)
        if RC.sheet_group(p, b):
            warnings.append(f"{b['name']} reads as a group, and a character sheet shows one figure, so it can come back as one person.")
        if any(o["id"] == b["id"] for o in LN.unmarked(p)):
            warnings.append(LN.sacred_question(b["name"]))
    else:
        top = ("Along the top, the whole of <Subject 1> three times at one scale: turned three-quarters on the left, square from the front in the middle, "
               "square from the back on the right.")
        bottom = ("Along the bottom, three close-ups of its details at one scale: its surface and material on the left, its most distinctive part in the middle, "
                  "where its parts meet on the right.")
        keep = "the form, size relations, material, surface marks and colours of <Picture 1>, unchanged"
        respect = ""
    fields = {
        "subject_definitions": f"<Subject 1> is {who} in <Picture 1>" + (f". {words}" if words else "."),
        "summary": "[reference generation] One unmoving picture: the character sheet of <Subject 1>, six panels drawn from <Picture 1>, which sets every detail of the look.",
        "retention_analysis": f"<Subject 1> (appears in [Shot 1]): fully_preserved - {keep}.",
        "detailed_description": " ".join(x for x in [
            look,
            "[Shot 1] The camera faces the sheet square on and holds its place; the sheet and all that is drawn on it stay still from the first frame to the last.",
            "The sheet is two rows of three plain panels with nothing written on them, divided by thin dark lines, on a clean, plain light background in flat, even light.",
            top, bottom,
            "Every panel shows <Subject 1> once, from its own side, and always the one <Subject 1> of <Picture 1>.", respect] if x),
        "overall_soundscape": "Silence.",
        "non_diegetic_music": "N/A",
    }
    text = "\n".join(f"{k}: {v}" for k, v in fields.items())
    hit = sorted({m.group(0).lower() for m in CP.BAN.finditer(text)})
    if hit:  # only the film's own words can bring one in: the Studio's wording here has none
        warnings.append(f"The words say what should be absent ({', '.join(hit)}). H3 has no way to avoid a thing: say what is there in its place.")
    return {"text": text, "fields": fields, "warnings": warnings}


def _quality_offer(profs):
    return [[q, profs[q].get("label") or q.capitalize()] for q in QUALITIES if q in profs]


def profiles(runner):
    """The qualities this computer can make: none without the Ref2VA model, Full only without its turbo LoRA. Read from
    the runner's reference qualities (ComfyRunner.ref_profiles: Preview is offered only when the LoRA is there)."""
    ref = runner.ref_profiles() if hasattr(runner, "ref_profiles") else {}
    if not isinstance(ref, dict) or not ref:
        return {}
    return CG.still_profiles(turbo="preview" in ref)


def card(root, name, runner, item_id, layout=None, quality="fast"):
    """Everything the character sheet dialog shows. A dry run: nothing is saved and nothing queues.
    A reason it cannot be made now is `blocked`, in plain words; `plan` is set only when it can.
    `layout`: the panels (person6 for a standing person, creature6 for one who does not stand, thing6 for a thing); None
    takes the person's or thing's own (layout_of)."""
    p = PR.load(root, name)
    quality = str(quality or "fast").strip().lower()
    profs = profiles(runner)
    prof = profs.get(quality) if quality in QUALITIES else None
    out = {"base": None, "name": "", "kind": None, "layout": None, "label": LABEL, "panels": [], "quality": quality, "qualities": _quality_offer(profs),
           "width": int(prof["width"]) if prof else None, "height": int(prof["height"]) if prof else None, "frames": CG.STILL_FRAMES,
           "steps": int(prof["steps"]) if prof else None, "engine": f"h3_ref_still_{quality}", "prompt": "", "warnings": [], "notes": [], "minutes": None,
           "memory": None, "confirm": runner.confirm, "blocked": "", "plan": None, "ref": None, "item": None, "exists": False, "note": RUNS.SHEET_LEFT,
           "train": TRAIN, "made": MADE}
    try:
        b = _base(p, item_id)
    except ValueError as e:
        out["blocked"] = str(e)
        return out
    sh = RC.sheet_of(p, b["id"])
    want = layout_of(p, b)
    out.update(base=b["id"], name=b["name"], kind="person" if b["kind"] == "person" else "thing", layout=want, panels=list(PANELS[want]),
               item=sh["id"] if sh else None, exists=bool(sh and any(v.get("file") for v in sh.get("versions") or [])))
    if layout not in (None, "", want):
        out["blocked"] = f"A {out['kind']}'s character sheet has the {out['kind']}'s six panels." if layout in ALL_LAYOUTS else "Choose the panels from the list."
        return out
    v = RC.sheet_from(p, b["id"])  # the approved picture of the person or thing itself: never a sheet or a view (they are followers)
    if not v:
        out["blocked"] = f"{b['name']} needs an approved picture first: it is Picture 1 of the sheet."
        return out
    pr = prompt(p, b["id"])
    warnings = list(pr["warnings"])
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    if b["kind"] == "person" and w and h and w > 1.3 * h:
        warnings.insert(0, f"{b['name']}'s approved picture is wider than it is tall, as a sheet is. If it is a sheet, its layout gets copied: "
                           "approve one picture of the whole figure first.")
    out.update(prompt=pr["text"], warnings=warnings,
               ref={"k": 1, "item": b["id"], "n": v["n"], "sha256": v.get("sha256"), "file": v["file"], "width": v.get("width"), "height": v.get("height")})
    if not profs:
        out["blocked"] = "MiniMax H3's reference model (Ref2VA) is not in ComfyUI's models folder, so the sheet cannot be made here."
    elif quality not in QUALITIES:
        out["blocked"] = "Choose Fast or Full."
    elif not prof:
        out["blocked"] = "Fast needs the reference model's turbo LoRA, which is not in ComfyUI's models folder. Choose Full."
    elif (sh and sh["id"] in (RUNS.making(root, name).get("library") or set())) or _key(root, name, b["id"]) in _starting:
        out["blocked"] = f"A sheet of {b['name']} is being made already. Wait until it has arrived, then make another."
    if not prof:
        return out
    done = BG.runs(root)  # every film's runs on this computer: the time and the memory a run takes belong to the machine
    out["minutes"] = BG.safe(lambda: RL.picture_minutes(done, "library", (int(prof["width"]), int(prof["height"])), 1, engine=out["engine"]))
    out["memory"] = BG.card(runner, done, out["engine"], int(prof["width"]), int(prof["height"]), "picture")  # advice, never a refusal
    notes = [FIRST, "One still picture, the first frame of a 5-frame run of the reference model: nothing moves and there is no sound."]
    if quality == "full":
        notes.append(UNREAL)
    out["notes"] = notes
    if not out["blocked"]:
        out["plan"] = {"recipe": RECIPE, "engine": out["engine"], "width": int(prof["width"]), "height": int(prof["height"]), "layout": want, "made": MADE}
    return out


def _job(root, name, runner, body):
    """The job of one sheet, from its card: the approved picture as the one reference, at the quality's size."""
    c = card(root, name, runner, body.get("id") or "", layout=body.get("layout"), quality=body.get("quality") or "fast")
    if c["blocked"]:
        raise ValueError(c["blocked"])
    prof = profiles(runner)[c["quality"]]
    text, edited, source = RUNS.prompt_for(body, c["prompt"], None)
    r = c["ref"]
    return {"recipe": RECIPE, "engine": c["engine"], "quality": c["quality"], "seed": RUNS.seed_for(body), "prompt": text, "prompt_edited": edited,
            "prompt_source": source, "width": int(prof["width"]), "height": int(prof["height"]), "profile": prof, "frames": CG.STILL_FRAMES,
            "refs": [RUNS._abs(root, name, r["file"])], "layout": c["layout"], "made": MADE,
            # what runs._finish and runs._add read for a Library picture: kept as made, and drawn from this picture
            "inputs": [{"item": r["item"], "n": r["n"], "file": r["file"], "sha256": r["sha256"], "width": r["width"], "height": r["height"]}],
            "finisher": "as_made", "box": None, "change": "", "pad": None}


async def start(root, name, runner, body):
    """Start one six-panel sheet. Refuses without the Library picture's confirm word (the Make the sheet button sends it),
    before anything is read, built or saved; one press, one run. The sheet's Library entry is added to the folder when it
    is not there (as the three-view sheet's press does). -> the run record, with `item` the sheet."""
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")
    job = _job(root, name, runner, body)
    base = job["inputs"][0]["item"]
    # Until start_still answers (it can wait for the graphics card), the person is held here, so a second press from a
    # reopened dialog is refused like one made while the sheet is out. No await between _job's check and the hold.
    key = _key(root, name, base)
    _starting.add(key)
    try:
        sheet_id = RUNS.change(root, name, lambda p: RC.ensure_sheet(p, base)["id"])
        job["target"] = {"kind": "library", "id": sheet_id}
        mem = BG.reading(runner)  # what was free as this run started: the next card of this size is held against it
        pid = await runner.start_still(name, job)
        return dict(RL.start(root, name, kind="image", prompt_id=pid, **dict(job, **({"memory": mem} if mem else {}))), item=sheet_id)
    finally:
        _starting.discard(key)


_starting = set()  # (project folder, person or thing id) of a sheet whose start is on its way to ComfyUI (start)


def _key(root, name, base):
    return (os.path.normcase(os.path.abspath(PR.folder(root, name))), base)

