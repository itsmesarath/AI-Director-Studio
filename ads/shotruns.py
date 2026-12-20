"""Runs for a shot: its still (a picture, confirm word GENERATE) and its clip (a video, confirm word QUEUE).

Same rules as Library runs (runs.py): a dry run for the run card that never queues, a start that refuses without the
confirm word, one run per confirm, nothing retried. The page sends the word when the Make button is clicked. A request that
gives no seed gets a new one for that run (seed_for), so a still or a take made again is another picture; a seed given as a
number is used as it is. A clip is made from the shot's approved still as its first frame,
with the prompt compile.py writes. (A take can carry a latent file when a runner gives one; the ComfyUI runner does not,
because ComfyUI's SaveLatent cannot store H3's picture-and-sound latent.)
A shot whose join is Carry motion (or motion and sound) uses no still: the last frames of the clip before are cut out
(cut.make_tail, no engine) and pinned at the start of the new clip; they are trimmed off again in the Cut.

The runner adds, for clips:  clip_confirm, clip_profiles() -> {preview: {...}, final: {...}},
async check_clip(name, job, first_frame, tail=None), async start_clip(name, job, first_frame, tail=None) -> prompt id
(first_frame is None and tail is the file of carried frames when the clip continues the one before),
clip_status(prompt_id) -> (pending | done | error, [video file], latent file or None, percent or None).
"""
from . import motion_guide as MG
import asyncio
import copy
import datetime as _dt
import os
import threading
import tempfile

from . import blocking as BL
from . import visual_refs as VR
from . import image_direction
from . import budget as BG
from . import clipgraph as CG
from . import ltx, ltx_graph as LG
from . import compile as CP
from . import continuity as CT
from . import detail as DT
from . import cut as CUT
from . import edit as ED
from . import links as LK
from . import pace as PC
from . import project as PR
from . import identity as IDENTITY
from . import sequence as SQ
from . import predictive as PD
from . import sizes as SZ
from . import prompter as PM
from . import recipes as RC
from . import runlog as RL
from . import runs as RUNS
from . import shotcheck as SC
from . import styles as STY
from . import worddrafts as WD

QUALITIES = ("preview", "final")
# The seed's rule lives in runs.py, where Library pictures use it too: a request with no seed gets a new one for that run.
SEED_PICKED_MAX, SEED_MAX = RUNS.SEED_PICKED_MAX, RUNS.SEED_MAX
seed_given, seed_for, _seed_note = RUNS.seed_given, RUNS.seed_for, RUNS.seed_note


def _approved_still(p, shot_id):
    st = p["shots"][shot_id]["still"]
    return next((v for v in st["versions"] if v["n"] == st.get("approved") and v.get("file")), None)


# ---------------------------------------------------------------- the still
def opens_like(p, shot_id):
    """The still card's line for a shot that opens like a composed Library picture (`from_picture`, aiplan.to_plan). Only
    said: the still is made from the shot's own pictures, and nothing else reads it. "" when there is none."""
    it = p["library"].get(p["shots"][shot_id].get("from_picture") or "")
    if not it:
        return ""
    words = " ".join(str(it.get("differs") or it.get("name") or "").split()[:12]).rstrip(".,;:")
    return f"This shot opens like \"{words}\", a Library picture: compare the still with it."


def _studio_plan(p, shot_id, collage, layout, limit, engines=(), engine=None):
    """Unspecified framing follows the scene. Explicit choices always win."""
    versions = p["shots"][shot_id].get("still", {}).get("versions") or []
    prior = (versions[-1].get("provenance") or {}) if versions else {}
    if collage is None and prior.get("prompt_edited") and not prior.get("auto_blocking"):
        collage = False
    plan = CP.still_plan(p, shot_id, collage=collage in (True, 1, "1", "true"),
                         automatic=collage is None, layout=layout, max_refs=limit)
    if (plan.get("automatic") or plan.get("detail_prompt")) and PM.slot(p, "still", shot_id).get("accepted"):
        ordinary = CP.still_plan(p, shot_id, max_refs=limit)
        # A manual prompt is accepted against the wording on the engine's actual card.
        chosen = engine or RC.pick_engine(engines,ordinary)
        family = next((e.get("family") for e in engines if e["id"]==chosen),None)
        rendered = RC.for_engine(ordinary["prompt"],family) if family else ordinary["prompt"]
        if not PM.accepted(p, "still", shot_id, built=rendered)["stale"]:
            return ordinary
    if (plan.get("detail_prompt") and collage is None and
            (engine or RC.pick_engine(engines, plan)) == "ideogram_46_dev"):
        VR.insert(p, shot_id, plan)
    if plan.get("automatic") and (engine or RC.pick_engine(engines, plan)) == "ideogram_46_dev":
        count = RC.picture_count(plan)
        capacity = next((e.get("max_refs") for e in engines if e["id"] == "ideogram_46_dev"), limit)
        anchor = VR.match_frame(p, shot_id) if count < min(4, limit, int(capacity or limit)) else None
        if anchor:
            plan["anchor"] = anchor
            plan["prompt"] += (f" Image {count+1} is the approved scene reference. Match its clothing, "
                               "prop materials, light and weather. Use the new shot's camera and staging.")
    return plan


def still_dry_run(root, name, runner, shot_id, engine=None, seed=None, collage=None, layout=None):
    """Everything the still's run card shows. Never queues. `seed` is the seed the run would be asked for, when one is.
    `collage`: None uses automatic framing, False opts out, True uses the saved blocking.
    `layout` (n): the still is painted from the shot's layout n (Paint from the layout); refused when that layout no
    longer fits the shot (layout_stale)."""
    seed = seed_given(seed)
    p = PR.load(root, name)
    engines = runner.engines()
    h3 = next((x for x in engines if x["id"] == (engine or "minimax_h3_image")), None)
    pl = _studio_plan(p, shot_id, collage, layout if layout not in ("", None) else None,
                      int((h3 or {}).get("max_refs") or CP.STILL_MAX_PICTURES), engines, engine)
    if pl.get("layout"):
        lv = next(v for v in p["shots"][shot_id]["layout"]["versions"] if v["n"] == pl["layout"]["n"])
        if layout_stale(root, p, shot_id, lv):
            raise ValueError(CP.LAYOUT_STALE.format(n=lv["n"]))
    like = opens_like(p, shot_id)
    if like:
        pl["warnings"] = list(pl.get("warnings") or []) + [like]
    eid = engine or RC.pick_engine(engines, pl)
    e = next((x for x in engines if x["id"] == eid), None)
    if e:
        pl["prompt"] = RC.for_engine(pl["prompt"], e.get("family"))
    why = ""
    if not e:
        why = RC.unavailable_picture(engines, pl)
    elif engine and pl["step"] not in (e.get("steps") or []):  # an engine chosen by hand works only for the pictures it is listed for
        why = f"{e['label']} is not for this picture."
    elif not e.get("usable"):
        why = f"{e['label']}: {e.get('why') or 'not ready'}"
    elif RC.picture_count(pl) > int(e.get("max_refs") or 1) and not pl.get("layout"):
        why = f"{e['label']} takes at most {e.get('max_refs')} pictures; this shot uses {RC.picture_count(pl)}."
    before = next((v for v in reversed(p["shots"][shot_id]["still"]["versions"]) if seed is not None and (v.get("provenance") or {}).get("seed") == seed), None)
    same = f"Version {before['n']} of this still was made with seed {seed}: with the same wording and the same pictures, the picture would be the same." if before else ""
    same = " ".join(x for x in (same, RUNS.seed_echo(p, seed, pl["inputs"], pl["width"], pl["height"])) if x)
    # the list to choose from, as for a Library picture (runs.dry_run): engines that can run now, and the one in use
    offered = [x for x in engines if pl["step"] in (x.get("steps") or []) and (x.get("usable") or x["id"] == eid)]
    done = BG.runs(root)  # every film's runs on this computer: the time and the memory a still takes belong to the machine
    f = in_force(root, name, p, "still", shot_id, pl["prompt"])  # the one answer to "which words will the engine read" (Phase 1)
    states=PD.flow(p)
    if e and e.get("family")=="ideogram46" and f["source"]=="built":
        PD.support(p,shot_id,pl,int(e.get("max_refs") or 1),states)
    prediction=PD.report(p,shot_id,plan=pl,source=f["source"],engine=eid,states=states)
    pl["standing_scale"] = "" if pl.get("insert") else SZ.standing_scale(p, [i["item"] for i in pl["inputs"] if i.get("item") in p["library"]])
    if f["source"]=="built" and not pl.get("insert"):
        from . import spatial
        words=spatial.guidance(p,p["shots"][shot_id],BL.frame_items(p,shot_id))
        pl["standing_scale"]=" ".join(filter(None,[pl["standing_scale"],words]))
    if prediction["guidance"] and e and e.get("family")=="ideogram46":
        pl["standing_scale"]=" ".join(filter(None,[pl["standing_scale"],prediction["guidance"]]))
    supplied = {i["item"] for i in pl["inputs"]}
    pl["unreferenced"] = [p["library"][i]["name"] for i in BL.frame_items(p, shot_id) if i not in supplied]
    if e and e.get("family")=="ideogram46" and f["source"]=="built" and not why:
        from . import accessories
        if not pl.get("insert"):
            pl["accessories"] = accessories.designs(p,[i["item"] for i in pl["inputs"]],p["shots"][shot_id].get("opens") or "",prediction["visual_states"])
        pl["interaction"]=prediction["interaction"]
        if prediction.get("pose"):
            pl["pose"] = prediction["pose"]
        from . import scene_memory
        cue=scene_memory.guidance(root,p,shot_id,pl.get("insert"))
        if cue:
            pl["scene_guidance"]=cue
        pl["image_direction"] = image_direction.build(p, shot_id, pl)
    return {"prediction":prediction,"seed": seed, "seed_note": _seed_note(seed, "still", same), "plan": pl, "engine": e, "engines": offered, "last_edit": RUNS.last_edit(root, name, "still", shot_id),
            "last_edit_stale": (not f["typed"]["current"]) if f["typed"] else None, "in_force": f,
            "accepted": PM.accepted(p, "still", shot_id, built=pl["prompt"]),
            # advice from other runs: whatever goes wrong inside it, the card comes back without it
            "minutes": BG.safe(lambda: RL.picture_minutes(done, "still", (pl["width"], pl["height"]), len(SQ.slots(pl)), engine=eid)) if e else None, "confirm": runner.confirm, "blocked": why,
            "memory": BG.card(runner, done, eid, pl["width"], pl["height"], "still") if e else None,  # what is free now; advice, never a refusal
            "names": {i["item"]: LK._name(p, i["item"]) for i in pl["inputs"]}}


def _still_job(root, name, runner, body, start=False):
    d = still_dry_run(root, name, runner, body["id"], engine=body.get("engine"), seed=body.get("seed"), collage=body.get("collage"), layout=body.get("layout"))
    if d["blocked"]:
        raise ValueError(d["blocked"])
    pl, e = d["plan"], d["engine"]
    if start:
        PD.guard(d,body)
    if body.get("require_inputs") and pl.get("unreferenced"):
        raise ValueError("Review missing frame references: "+", ".join(pl["unreferenced"]))
    if start or body.get("require_inputs"):
        for ref in pl["inputs"]:
            VR.verified(root,name,ref)
    held_to_card(body, pl["prompt"], d.get("accepted"))  # before anything is drawn or queued
    p = PR.load(root, name)
    prompt, edited, source = RUNS.prompt_for(body, pl["prompt"], d.get("accepted"), in_force=d["in_force"], refused=CARD_READ_ONLY)
    if edited or source != "built":
        pl.pop("pose", None)
        if pl.get("support"):
            pl["support"]=[r for r in pl["support"] if not r.get("identity_view")]
    job = {"target": {"kind": "still", "id": body["id"]}, "recipe": "still", "engine": e["id"], "licence": e.get("licence"), "seed": seed_for(body),
           "prompt": prompt, "prompt_edited": edited, "prompt_source": source, "inputs": pl["inputs"], "width": pl["width"], "height": pl["height"], "finisher": "as_made", "box": None, "change": "", "pad": None,
           "prompt_built_sha": PM._sha(pl["prompt"]),  # what the app built then, as a clip run keeps it: typed wording is out of date once that changes (F10)
           # `inputs` is the pictures the engine is given, which can be fewer than the shot uses; `uses` is every item the shot uses now (links._still_reasons)
           "uses": LK.still_inputs(p, body["id"])["uses"]}
    if pl.get("blocking"):  # the blocking it was made for, so a later change to it says this still needs redoing (links._still_reasons)
        job["blocking_key"] = PR.blocking_key(p, body["id"])
        job["collage"] = bool(pl.get("collage"))
        if pl.get("automatic"):
            job["auto_blocking"] = pl["blocking"]
    if pl.get("layout"):
        job["layout"] = {"n": pl["layout"]["n"], "sha256": pl["layout"]["sha256"]}
    if pl.get("insert"):
        job["detail"] = True
        images = [VR.image_path(root, name, pl, k, RUNS._work(root, name)) for k in range(len(pl["inputs"]))]
    elif pl.get("blocking"):  # the pictures the engine is given are made from the blocking: the place's crop, and each figure on its canvas
        images = BL.render(root, name, p, body["id"], pl, RUNS._work(root, name))
    else:
        images = [RUNS._abs(root, name, i["file"]) for i in pl["inputs"]]
        if images:  # a first picture of another shape than the still (a close still that starts with a thing) goes in whole, not cut about its middle
            images[0] = ED.first_picture(images[0], os.path.join(RUNS._work(root, name), f"first_{_dt.datetime.now():%H%M%S%f}.png"), pl["width"], pl["height"], "whole")
    if pl.get("anchor"):
        job["anchor"] = pl["anchor"]
        images.append(VR.verified(root, name, pl["anchor"]))
    for ref in pl.get("support",[]):
        if ref.get("identity_view"):
            from . import character_identity
            current=character_identity.active(p["library"][ref["item"]],ref["identity_view"])
            if not current or current["sha256"]!=ref["sha256"] or current["n"]!=ref["n"]:
                raise PR.Conflict("The character view changed. Reopen this shot.")
            job.setdefault("identity_views",[]).append({k:ref[k] for k in ("item","identity_view","sha256","n")})
        images.append(VR.reference_image(root,name,ref,RUNS._work(root,name)))
    job["evidence"] = SQ.record(p,body["id"],pl,images)
    from .film_memory import treatment
    job["evidence"]["treatment"]=treatment(p,body["id"])
    if d.get("prediction"):
        job["evidence"]["prediction"]=d["prediction"]["key"]
        if d["prediction"].get("lessons"):
            job["evidence"]["lessons"]=d["prediction"]["lessons"]
    # wording that was typed or brought back is held against the pictures the engine is really handed (counted after a blocking has made them)
    job["prompt"], said = RUNS.fit_prompt(prompt, e.get("family"), len(images), edited)
    if e.get("family") == "ideogram46":
        job["compose_frame"] = True
        job["standing_scale"] = pl.get("standing_scale", "")
        direction = pl.get("image_direction")
        if direction and source == "built" and not edited:
            if len(direction["roles"]) != len(images):
                raise ValueError("The reference order changed. Refresh the shot before rendering.")
            job["ideogram_caption"] = direction["caption"]
            job["evidence"]["caption_sha"] = PM._sha(direction["caption"])
            if d["prediction"].get("visual_states"):
                job["evidence"]["visual_states"] = d["prediction"]["visual_states"]
            if pl.get("accessories"):
                job["evidence"]["accessories"] = pl["accessories"]
            if pl.get("pose"):
                job["evidence"]["pose"] = pl["pose"]
            if d["prediction"].get("interaction"):
                job["evidence"]["interaction"]=d["prediction"]["interaction"]
    IDENTITY.record(job, p, body["id"], pl["inputs"])
    if said:
        job["prompt_notes"] = said
    return job, images


async def check_still(root, name, runner, body, prepare=None):
    """Ask the engine's host whether it accepts this still. `prepare(fn, *args)`, when given, builds the job off the
    event loop (the routes pass their executor); the host is asked on the loop."""
    if not hasattr(runner, "check"):
        return {"valid": True, "error": "", "checked": False}
    job, images = await prepare(_still_job, root, name, runner, body) if prepare else _still_job(root, name, runner, body)
    out = dict(await runner.check(name, job, images), checked=True)
    if job.get("prompt_notes"):  # only when there is something to say about wording you typed
        out["warnings"] = list(job["prompt_notes"])
    return out


async def start_still(root, name, runner, body, before_start=None,optimization=None):
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")
    if before_start:
        import asyncio
        job, images = await asyncio.to_thread(_still_job, root, name, runner, body, True)
        if not job.get("ideogram_caption"):
            raise ValueError("Check the automatic Ideogram caption before continuing.")
        if optimization is not None:
            from . import shot_optimizer
            shot_optimizer.apply(job,optimization)
        check = await runner.check(name, job, images)
        if not check.get("valid"):
            raise ValueError(check.get("error") or "This still graph is unavailable.")
        await before_start()
    else:
        job, images = _still_job(root, name, runner, body, start=True)
    mem = BG.reading(runner)  # what was free as this run started: the next run card of this size is held against it
    pid = await runner.start(name, job, images)
    return RL.start(root, name, kind="image", prompt_id=pid, **dict(job, **({"memory": mem} if mem else {})))


def revision_job(root, name, runner, body):
    p = PR.load(root, name)
    if p.get("rev") != body.get("rev") or p.get("created") != body.get("created"):
        raise PR.Conflict("The project changed. Refresh and check the still before editing.")
    sid = body["id"]
    sh = p["shots"][sid]
    parent = next((v for v in sh["still"]["versions"] if v["n"] == body.get("n") and v["sha256"] == body.get("sha256")), None)
    if not parent:
        raise ValueError("Select an existing still version to edit.")
    text = str(body.get("change") or "").strip()
    if not 1 <= len(text) <= 1600:
        raise ValueError("Describe one change in 1 to 1600 characters.")
    e = next((x for x in runner.engines() if x["id"] == "ideogram_46_dev" and x.get("usable")), None)
    if not e:
        raise ValueError("Ideogram 4.6 Dev is unavailable. Check the image service in Settings.")
    refs = body.get("refs") or []
    if not isinstance(refs, list) or len(refs) > min(3, int(e["max_refs"]) - 1):
        raise ValueError("Choose up to three supporting references.")
    choices = VR.connections(p)[sid]
    images = [VR.verified(root, name, parent)]
    jobs = ["Edit image 1. " + text.rstrip(".") + "."]
    inputs, sources, seen = [], [], set()
    dependencies = copy.deepcopy(parent.get("inputs") or {})
    for k, key in enumerate(refs, 2):
        row = next((r for r in choices if r["id"] == key), None)
        if not row and isinstance(key,str) and key in (sh.get("continuity_pins") or {}):
            pinned=IDENTITY.reference(p,key)
            if pinned["sha256"]!=sh["continuity_pins"][key]["sha256"]:
                raise PR.Conflict("The pinned reference changed. Review the current approval.")
            row=dict(id=key,n=pinned["n"],name=p["library"][key]["name"],role="continuity pin",crop="")
        crop = ""
        if row and row["n"]:
            v = IDENTITY.reference(p, key)
            inputs.append(dict(item=key, **{a: v[a] for a in ("n", "file", "sha256")}))
            label = row["name"] + " (" + row["role"] + ")"
            if body.get("detail_refs") is True:
                crop = row["crop"]
                if crop:
                    label += ", specifically the " + " ".join(reversed(crop.split("_"))).replace("hands", "hand")
        else:
            v = next((r["source"] for r in choices if r["source"] and "shot:" + r["source"]["id"] == key), None)
            if not v:
                raise ValueError("Use a linked approved reference from this project.")
            label = "continuity with shot " + v["id"]
            dependencies.setdefault("matches", {})[v["id"]] = v["sha256"]
        if v["sha256"] in seen:
            raise ValueError("Select each reference only once.")
        seen.add(v["sha256"])
        images.append(VR.reference_image(root, name, dict(v, detail=crop,region=row.get("region")), RUNS._work(root, name)) if crop
                      else VR.verified(root, name, v))
        jobs.append(f"Use image {k} only as a reference for {label}.")
        sources.append(dict(key=key, n=v["n"], sha256=v["sha256"], **({"detail": crop,"region":row.get("region")} if crop else {})))
    jobs.append("Keep everything outside the requested change in image 1. Preserve identity, scale, camera, light and palette except where the edit explicitly changes them.")
    revision = dict(parent=parent["n"], sha256=parent["sha256"], change=text, references=sources,
                    dependencies=dependencies)
    job = dict(target=dict(kind="still", id=sid), recipe="still", engine=e["id"], licence=e.get("licence"),
               prompt=" ".join(jobs), prompt_edited=False, prompt_source="revision", seed=seed_for(body),
               inputs=inputs, width=parent["width"], height=parent["height"], revision=revision,
               finisher="as_made", snapback=True)
    job["evidence"] = SQ.record(p,sid,job,images)
    from .film_memory import treatment
    job["evidence"]["treatment"]=treatment(p,sid)
    return job, images


async def revise_still(root, name, runner, body, before_start=None, quality_target=None,portrait_crop=None,guide=None,adaptive_strength=1.):
    if body.get("confirm") != runner.confirm:
        raise PermissionError("This image edit was not confirmed. Confirm the edit first.")
    RUNS.not_while_making(root, name, body["id"])
    job, images = revision_job(root, name, runner, body)
    if guide is not None:
        from . import spatial_edit
        if not before_start or portrait_crop is not None:
            raise ValueError("Confirm the spatial edit preview first.")
        cross_mask=None
        if "cross" in guide:
            from . import cross_shot
            cross_mask=await asyncio.to_thread(cross_shot.attach,root,name,runner,job,images,guide)
        await asyncio.to_thread(spatial_edit.prepare,root,name,job,images,guide,cross_mask,adaptive_strength)
    if portrait_crop is not None:
        if len(images)!=1 or not before_start:
            raise ValueError("Verify the framing review before cropping.")
        job["revision"]["portrait_crop"]=portrait_crop
        job.update(prompt_source="portrait_crop",prompt=job["revision"]["change"])
    if quality_target:
        job["revision"]["quality_target"]=quality_target
    check = await runner.check(name, job, images)
    if not check.get("valid"):
        raise ValueError(check.get("error") or "This edit graph is unavailable.")
    if before_start:
        await before_start()
    pid = await runner.start(name, job, images)
    return RL.start(root, name, kind="image", prompt_id=pid, **job)


def collect_still(root, p, run, result_file):
    shot_id = run["target"]["id"]
    prov = {k: run.get(k) for k in ("id", "engine", "licence", "seed", "prompt", "prompt_edited", "prompt_source", "prompt_id")}
    if run.get("visual_memory"):
        prov["visual_memory"] = run["visual_memory"]
    prov.update(raw=result_file, made_from=[{"item": i["item"], "n": i["n"]} for i in run.get("inputs") or []])
    if run.get("evidence"):
        prov["evidence"]=run["evidence"]
    if run.get("ideogram_caption"):
        prov["ideogram_caption"]=run["ideogram_caption"]
    if run.get("optimization"):
        prov["optimization"]=run["optimization"]
    inputs = {"items": {i["item"]: i["sha256"] for i in run.get("inputs") or []}}  # the pictures the engine was given
    if run.get("detail"):
        prov["details"] = {i["item"]: i["detail"] for i in run["inputs"] if i.get("detail")}
    if run.get("anchor"):
        prov["anchor"] = inputs["anchor"] = run["anchor"]
    if run.get("revision"):
        prov["revision"] = run["revision"]
        inherited = copy.deepcopy(run["revision"]["dependencies"])
        inherited.setdefault("items", {}).update(inputs["items"])
        inputs = inherited
    if run.get("uses") is not None:  # and every item the shot used then; a run started before this was kept has none
        inputs["uses"] = list(run["uses"])
    if run.get("identity_views"):
        inputs["identity_views"]=run["identity_views"]
    if run.get("auto_blocking"):
        prov.update(auto_blocking=run["auto_blocking"], collage=True)
    if run.get("blocking_key"):  # the blocking it was made for (links._still_reasons)
        inputs["blocking"] = run["blocking_key"]
        prov["collage"] = bool(run.get("collage"))
    if run.get("layout"):  # the layout it was painted from
        inputs["layout"] = dict(run["layout"])
        prov["layout"] = run["layout"]["n"]
    if (run.get("revision") or {}).get("spatial_edit"):
        from . import spatial_edit
        result_file = spatial_edit.finish(root,p,run,result_file)
    v = PR.add_still(root, p, shot_id, result_file, inputs=inputs, provenance=prov)
    first = RUNS._abs(root, p["name"], run["inputs"][0]["file"]) if run.get("inputs") else None
    g = RUNS.grain_note(result_file, first) if first and os.path.exists(first) else ""
    if g:  # a note on the draft only: its state is read from what it was made from, never from this
        v["checks"] = [{"level": "warn", "text": g}]
    return v


def upload_still(root, name, shot_id, filename, data_b64):
    """Your own picture as the shot's still. It records the Library pictures as they stand now, like a made one."""
    import base64
    ext = os.path.splitext(str(filename))[1].lower()
    if ext not in RUNS.UPLOAD_EXT:
        raise ValueError("add a PNG, JPEG or WebP picture")
    raw = base64.b64decode(str(data_b64).split(",")[-1])
    if len(raw) > RUNS.UPLOAD_MAX:
        raise ValueError("that picture is over 40 MB")
    PR.load(root, name)["shots"][shot_id]  # a look only: no such project or shot is said before anything is written
    fd, tmp = tempfile.mkstemp(suffix=ext, dir=RUNS._work(root, name))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        from PIL import Image
        with Image.open(tmp) as im:
            im.verify()
        with PR.locked(root, name):  # the file is written and checked first; only load, add and save are done under the lock (as runs.upload)
            p = PR.load(root, name)
            v = PR.add_still(root, p, shot_id, tmp, inputs=LK.still_inputs(p, shot_id), source="upload", provenance={"filename": os.path.basename(str(filename))})
            PR.save(root, p)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return v


# ---------------------------------------------------------------- the layout: Draw the layout (Qwen Image 2.1 + Fun ControlNet)
LAYOUT_DRAWN_BEFORE = "Drawn before the blocking or a picture in it was changed: draw it again."


def layout_stale(root, p, shot_id, v):
    """Why a layout no longer fits its shot, as a sentence, or None: the blocking changed since it was drawn, a picture it
    was drawn from has a newer approved picture, or its file is gone or not the one drawn."""
    ins = v.get("inputs") or {}
    if ins.get("blocking") != PR.blocking_key(p, shot_id):
        return LAYOUT_DRAWN_BEFORE
    for iid, sha in (ins.get("items") or {}).items():
        if LK.approved_sha(p, iid) != sha:
            return LAYOUT_DRAWN_BEFORE
    path = RUNS._abs(root, p["name"], v.get("file") or "")
    if not v.get("file") or not os.path.isfile(path) or PR.sha256_file(path) != v.get("sha256"):
        return "Its file is missing or is not the one drawn: draw it again."
    return None


def _layouts(root, p, shot_id):
    vs = (p["shots"][shot_id].get("layout") or {}).get("versions") or []
    return [{"n": v["n"], "file": v["file"], "control_file": v.get("control_file"), "made": v.get("made"), "seed": (v.get("provenance") or {}).get("seed"),
             "width": v.get("width"), "height": v.get("height"), "stale": layout_stale(root, p, shot_id, v)} for v in sorted(vs, key=lambda x: -x["n"])]


def layout_dry_run(root, name, runner, shot_id, seed=None):
    """Everything the layout's card shows. Never queues. A layout that cannot be drawn is refused in plain words."""
    seed = seed_given(seed)
    p = PR.load(root, name)
    layouts = _layouts(root, p, shot_id)
    pl = CP.layout_plan(p, shot_id)
    engines = runner.engines()
    e = next((x for x in engines if x["id"] == pl["engine"]), None)
    why = ""
    if not e:
        why = "No engine on this computer can draw a layout yet."
    elif pl["step"] not in (e.get("steps") or []):
        why = f"{e['label']} is not for this picture."
    elif not e.get("usable"):
        why = f"{e['label']}: {e.get('why') or 'not ready'}"
    done = BG.runs(root)
    mins = BG.safe(lambda: RL.picture_minutes(done, "layout", (pl["width"], pl["height"]), len(pl["inputs"]), engine=pl["engine"])) if e else None
    if mins is None and e and e.get("est_s"):
        mins = float(e["est_s"]) / 60.0
    return {"seed": seed, "seed_note": _seed_note(seed, "layout"), "plan": pl, "engine": e, "confirm": runner.confirm, "blocked": why, "minutes": mins,
            "gpu_note": (e or {}).get("gpu_note", ""), "licence": (e or {}).get("licence"), "warnings": pl["warnings"],
            "memory": BG.card(runner, done, e["id"], pl["width"], pl["height"], "picture") if e else None, "layouts": layouts,
            "names": {i["item"]: LK._name(p, i["item"]) for i in pl["inputs"]}}


def _layout_job(root, name, runner, body):
    d = layout_dry_run(root, name, runner, body["id"], seed=body.get("seed"))
    if d["blocked"]:
        raise ValueError(d["blocked"])
    pl, e = d["plan"], d["engine"]
    p = PR.load(root, name)
    work = RUNS._work(root, name)
    crop = BL.render(root, name, p, body["id"], dict(pl, inputs=pl["inputs"][:1]), work)[:1]  # the place as the frame cuts it, at the layout's size
    images = crop + [RUNS._abs(root, name, i["file"]) for i in pl["inputs"][1:]]
    mask = BL.layout_mask(root, name, pl, pl["width"], pl["height"], os.path.join(work, f"layout_mask_{body['id']}_{_dt.datetime.now():%H%M%S%f}.png"))
    job = {"target": {"kind": "layout", "id": body["id"]}, "recipe": "layout", "engine": e["id"], "licence": e.get("licence"), "seed": seed_for(body),
           "prompt": pl["prompt"], "prompt_edited": False, "prompt_source": "built", "inputs": pl["inputs"], "width": pl["width"], "height": pl["height"],
           "finisher": "as_made", "box": None, "change": "", "pad": None, "control": dict({k: v for k, v in (e.get("defaults") or {}).items() if k in ("strength", "start", "end")},
                           kind=pl["control"]["kind"], blank=mask, image=images[0], blanked=pl["control"]["blank"]),
           "blocking_key": pl["blocking_key"], "uses": LK.still_inputs(p, body["id"])["uses"]}
    return job, images


async def check_layout(root, name, runner, body, prepare=None):
    """Ask the engine's host whether it accepts this layout. Validates only: nothing is queued."""
    if not hasattr(runner, "check"):
        return {"valid": True, "error": "", "checked": False}
    job, images = await prepare(_layout_job, root, name, runner, body) if prepare else _layout_job(root, name, runner, body)
    return dict(await runner.check(name, job, images), checked=True)


async def start_layout(root, name, runner, body):
    """Draw one layout. Refuses without the confirm word (the Draw the layout button sends it); one confirm, one run."""
    if body.get("confirm") != runner.confirm:
        raise PermissionError(f"this run was not confirmed: the request must carry {runner.confirm}")
    job, images = _layout_job(root, name, runner, body)
    mem = BG.reading(runner)
    pid = await runner.start(name, job, images)
    return RL.start(root, name, kind="image", prompt_id=pid, **dict(job, **({"memory": mem} if mem else {})))


def collect_layout(root, p, run, files):
    """A finished layout, added to its shot as a draft. The picture is the file without "_control_" in its name; the
    control picture, when the run brought one, is kept beside it."""
    name = lambda f: os.path.basename(f)
    control = next((f for f in files if "_control_" in name(f)), None)
    result = next((f for f in files if f != control), None)
    if not result:
        raise ValueError("the run brought back no layout picture")
    ctl = run.get("control") or {}
    ins = {"items": {i["item"]: i["sha256"] for i in run.get("inputs") or []}, "blocking": run.get("blocking_key"),
           "crop": next((i.get("crop") for i in run.get("inputs") or [] if i.get("crop")), None),
           "boxes": {i["item"]: i["box"] for i in run.get("inputs") or [] if i.get("box")}}
    prov = {k: run.get(k) for k in ("id", "engine", "licence", "seed", "prompt", "prompt_id")}
    prov.update(raw=result, control={"kind": ctl.get("kind"), "strength": ctl.get("strength"), "end": ctl.get("end"), "blanked": ctl.get("blanked")})
    return PR.add_layout(root, p, run["target"]["id"], result, control, ins, prov)


# ---------------------------------------------------------------- the clip
def clip_dry_run(root, name, runner, shot_id, quality=None, seed=None, count=1, reference_mode=None):
    """Everything the clip's run card shows. Never queues. `seed` is the seed the run would be asked for, when one is.
    A shot set to start from reference pictures (LK.from_refs) gets the reference clip's card: its pictures in order
    (`refs`), the runner's ref_profiles, and the engine id h3_ref_<quality>. A shot set to open on its still with
    references (LK.opens_on_still) gets the same card with the still as Picture 1 (`opening`), and needs that still.
    A shot set to open on the last frame of the shot before (LK.opens_on_prev) gets it with that frame as Picture 1: the
    card says which take and which frame, and only reads: the frame is cut out of the shot before's kept take when the clip
    is checked (into the work folder) or started (into the project's media, once), by _clip_job. A frame already cut out
    is read for its hash and size. The shot's own still is not used."""
    seed = seed_given(seed)
    p = PR.load(root, name)
    sh = p["shots"][shot_id]
    opening = LK.opens_on_still(p, shot_id)
    on_prev = LK.opens_on_prev(p, shot_id)
    framed = opening or on_prev  # Picture 1 is a frame the clip opens on, pinned at frame 0
    refs_on = LK.from_refs(p, shot_id) or framed
    ref_profiles = runner.ref_profiles() if hasattr(runner, "ref_profiles") else {}
    offered = runner.clip_profiles() if hasattr(runner, "clip_profiles") else {}
    if not quality and LG.DEFAULT in offered:
        quality = LG.DEFAULT
    if quality in (LG.DEFAULT, LG.HD) and quality in offered:
        return ltx.card(root, p, shot_id, runner, offered, quality, count, seed, reference_mode)
    if reference_mode is not None:
        raise ValueError("Select an installed LTX-2.5 profile for 3D reference video.")
    if str(count) != "1":
        raise ValueError("Select LTX-2.5 to generate several shots in one pass.")
    carry = CUT.carry_plan(p, shot_id)
    if not refs_on and not carry and not LK.carries(p,shot_id) and not carried_on(p,shot_id):
        source=_approved_still(p,shot_id)
        if source and MG.active(sh) and source.get("width") and source.get("height"):
            offered=blender_sizes(offered,source)
    if "pih3_1080" in offered:
        offered = dict(offered)
        hd = offered.pop("pih3_1080")
        sizes = CUT.film_sizes(p)
        # A continuous join requires the two clips to share native H3 dimensions.
        if sizes and not refs_on and not carry and not LK.carries(p, shot_id) and not carried_on(p, shot_id):
            target = sizes[0]
            w, h = hd["width"], hd["height"]
            if target["width"] > target["height"]:
                w, h = h, w
            elif target["width"] == target["height"]:
                w = h = 704
            offered["pih3_1080"] = dict(hd, width=w, height=h, hd=dict(hd["hd"], **target))
    if not quality:
        quality = "pih3_1080" if "pih3_1080" in offered else "preview"
    if refs_on and quality not in QUALITIES:
        raise ValueError("A clip from reference pictures is made at Preview or Final.")
    if quality not in QUALITIES and quality not in offered:
        raise ValueError("choose one of the qualities on the list")
    state = LK.clip_state(p, shot_id)
    rp = CP.ref_plan(p, shot_id) if refs_on else None
    cp = CP.clip_prompt(p, shot_id, carry=carry, refs=rp["inputs"] if rp else None)
    profiles = ref_profiles if refs_on else offered
    prof = profiles.get(quality)
    missing = (runner.standard_clip_missing() if not refs_on and quality in QUALITIES
               and hasattr(runner, "standard_clip_missing") else [])
    still = None if carry or (refs_on and not opening) else _approved_still(p, shot_id)
    why = ""
    blocked_by = list(state["blocked_by"])
    if rp:  # an approved version with no file cannot go in either (compile.ref_plan): said plainly, before the press
        blocked_by += [w for w in (f"{n}'s picture is not approved" for n in rp["missing"]) if w not in blocked_by]
    pf = LK.prev_frame(p, shot_id) if on_prev else None
    prev_blocked = state.get("prev_blocked") or []
    if pf and pf.get("take") and not prev_blocked:  # the card only reads: a frame already cut out, or whether it can be
        try:
            got = prev_frame_file(root, name, p, pf, make=False)
            if got:
                rp["inputs"][0].update(sha256=got["sha256"], width=got["width"], height=got["height"])
                pf = dict(pf, **{k: got[k] for k in ("sha256", "width", "height")})
            else:
                rp["inputs"][0]["pending"] = True  # cut out at the press: the card shows no picture for it yet
                pf = dict(pf, sha256=None)  # `sha256` on the card is the frame's, known once it is cut out
        except (RuntimeError, OSError) as e:
            why = f"The last frame of {pf['shot']}'s take {pf['take']} could not be cut out: {e}"
    if why:
        pass
    elif carry and carry["blocked"]:
        why = carry["blocked"]
    elif pf and not pf.get("take"):
        others = [b for b in blocked_by if b not in prev_blocked]
        why = (f"{pf['shot']} has no kept clip, so there is no last frame to open on. Keep a take of {pf['shot']} first, or choose another start "
               "under The clip starts." + (" Also: " + "; ".join(others) + "." if others else ""))
    elif not carry and blocked_by and (not still or (opening and rp["missing"])):
        why = "Before this clip can be made: " + "; ".join(blocked_by) + "."
    elif framed and len(rp["inputs"]) < 2:
        why = (f"This shot has no Library pictures to give beside {'the still' if opening else pf['shot'] + chr(39) + 's last frame'}. "
               f"Choose {'From the still' if opening else 'another start'} under The clip starts, or add the place, the people and the things to the shot.")
    elif not prof and refs_on:
        why = ("MiniMax H3's reference model (Ref2VA) is not in ComfyUI's models folder, so a clip from reference pictures cannot be made here."
               if not ref_profiles else f"{quality.capitalize()} needs the reference model's turbo LoRA, which is not in ComfyUI's models folder. Choose Final.")
    elif not prof:
        why = "No video engine is connected."
    elif missing:
        why = "Missing model files for " + quality + ": " + ", ".join(missing)
    elif carry and carry["width"] and (carry["width"], carry["height"]) != (int(prof["width"]), int(prof["height"])):
        same = next((q for q, pr in profiles.items() if (int(pr["width"]), int(pr["height"])) == (carry["width"], carry["height"])), None)
        why = (f"{carry['from']}'s kept clip is {carry['width']} x {carry['height']}, and a carried clip has to be the same size. "
               + (f"Choose {same.capitalize()} here, or keep a {quality} take of {carry['from']} first." if same else f"Keep a {quality} take of {carry['from']} first."))
    up = (prof or {}).get("upscale")
    if up and carry and not why:
        why = "A clip that carries on from the clip before cannot be upscaled this way yet. Choose Preview or Final, or set this join to Cut."
    pi = (prof or {}).get("pih3")
    if pi and not why and (carry or refs_on):
        why = ("pi-H3 makes a clip from the shot's own first frame only. " + ("This shot carries on from the clip before: choose Preview or Final, or set the join to Cut."
               if carry else "This shot starts from reference pictures: choose Preview or Final, or set it to start from the still."))
    ts = (prof or {}).get("two_stage")
    if ts and carry and not why:
        why = "A clip that carries on from the clip before cannot be made in two stages yet. Choose Preview or Final, or set this join to Cut."
    if cp.get("missing_s") and not why:  # one clip cannot hold this shot: its end would be missing, so it is not started
        why = cp["warnings"][0]
    notes = list(cp["warnings"])
    slow = PC.note(p, shot_id)  # advice: a shot long for its action looks slow (the engine stretches each beat)
    if slow:
        notes.append(slow)
    detail = DT.lines(p, shot_id)  # the detail check (The Red Kite): what the words leave to the engine's guess, and where to say it
    notes += detail
    if rp and opening:
        notes = rp["warnings"] + notes
        notes.insert(0, "Opens on the still, with reference pictures: the still is Picture 1 and is pinned as the clip's first frame, so everyone starts where "
                        "the still shows them. The place, each person and each thing go in as pictures and hold each look.")
        for iid, word in CP.changed_things(p, shot_id, rp["inputs"][0], rp["inputs"][1:]).items():
            nm = LK._name(p, iid)
            notes.append(f"{nm} in the still is another version than the one chosen now. The still is the clip's first frame, so the clip opens on {nm} as it was "
                         f"and may change it on screen in the first moments; the words say it is {'the ' + word + ' one' if word else 'as its picture shows it now'} after the first frame. "
                         f"To have it right from the first frame, make the still again with the version chosen now.")
        notes.append("Close Unreal Editor before pressing: a clip needs nearly all of the graphics card's memory.")
    elif rp and on_prev:
        notes = rp["warnings"] + notes
        notes[:0] = prev_notes(p, shot_id, pf, prof)
        notes.append("Close Unreal Editor before pressing: a clip needs nearly all of the graphics card's memory.")
    elif rp:
        notes = rp["warnings"] + notes
        notes.insert(0, "Made from reference pictures, with no still: the engine places everyone itself, so the framing and where each one stands "
                        "can differ from the plan. The pictures hold each look.")
        if CP.ref_rate(p):
            notes.append(f"The film's frame-rate words are in the summary (\"{CP.ref_rate(p)}\"). The clip is still made at 24 frames a second.")
        notes.append("Close Unreal Editor before pressing: a clip needs nearly all of the graphics card's memory, and no reference clip has been made on this computer yet.")
    elif carry and sh.get("clip_from") == "references":
        notes.insert(0, f"This shot carries on from {carry['from']}, so it starts on that clip's last frames. Reference pictures are used when its join is Cut.")
    if still:  # a clip from a still that is out of date can still be made on a press: the card says so before the press
        ss = LK.still_state(p, shot_id)
        if ss["state"] == "needs_redoing" and opening:
            notes.insert(1, f"The still is out of date: {'; '.join(ss['reasons'])}. This clip opens on the still as it is now; each look comes from the pictures and the words as they are chosen now.")
        elif ss["state"] == "needs_redoing":
            notes.insert(0, f"The still needs redoing: {'; '.join(ss['reasons'])}. This clip would start from the still as it is now.")
    if (prof or {}).get("hd"):
        hd = prof["hd"]
        notes.append(f"pi-H3 animates the approved still in four steps. Real-ESRGAN automatically scales the frames to {hd['width']} × {hd['height']} before the take is saved with audio.")
    elif pi:
        notes.append(f"A test. pi-H3 makes the clip in {pi['steps']} steps from the first frame only (the ending is whatever the words describe), at {prof['width']} x {prof['height']}. "
                     "About a minute and a half once its models are loaded, a few minutes the first time. It is its own take: the picture will not be the Preview take's, even on the same seed.")
    if ts:
        notes.append(f"A test. The first {ts['first_steps']} steps are sampled at {ts['width']} x {ts['height']}; the latent is then enlarged to {prof['width']} x {prof['height']} "
                     f"with {ts['model']} ({ts.get('about') or 'a latent upscaler'}) and the last {prof['steps']} steps are sampled at that size. "
                     "It is its own take: the picture will not be the Preview take's, even on the same seed.")
    if up:
        notes.append(f"A test. The clip is sampled at {prof['width']} x {prof['height']}; its latent is then enlarged to {up['width']} x {up['height']} with {up['model']} "
                     f"({up.get('about') or 'a latent upscaler'}) and the picture is decoded at that size. There is no second sampling pass, so it adds sharpness, not new detail.")
    planned = float(sh.get("length_s") or 0)
    if carry and not carry["blocked"]:
        notes.append(f"Carries on from {carry['from']}: the last {carry['frames']} frames ({carry['seconds']:.1f} s) of its kept clip"
                     f"{', with their sound,' if carry['sound'] else ''} are pinned at the start of this clip and cut off again in the Cut. No still is used.")
        planned += carry["seconds"]
    if cp["seconds"] > planned + 0.3:  # only a clip longer than the shot is trimmed; one too short for its shot is said above, and not started
        notes.append(f"H3 makes clips in fixed lengths: this {float(sh.get('length_s') or 0):g} s shot is made at {cp['seconds']:g} s ({cp['frames']} frames) and trimmed in the cut.")
    engine = f"h3_ref_{quality}" if refs_on else f"h3_{quality}"
    acc = PM.accepted(p, "clip", shot_id, built=cp["text"])
    f = in_force(root, name, p, "clip", shot_id, cp["text"])  # the one answer to "which words will H3 read" (Phase 1)
    # an accepted prompt that is out of date is said once, by the line under the box (in_force's `why`): a note here said
    # "the built prompt is used" also when wording typed on the last run was in force (Phase 1 review)
    if acc and not acc["stale"] and rp and not opening and not on_prev and acc.get("form") != ("fields" if PR.ref_form(p) == "sections" else "plain"):
        # the handbook's tick chose the form in the Prompter: the accepted prompt is used in it, whatever the film is set to
        other = "fields" if acc.get("form") == "plain" else "plain"
        notes.append(f"The accepted prompt is {PM.FORM_WORD.get(acc.get('form'), acc.get('form'))}; this film's reference clips are built {PM.FORM_WORD[other]}. "
                     "The accepted prompt is used as it was accepted.")
    done = BG.runs(root)  # every film's runs on this computer: the time and the memory a clip takes belong to the machine
    long = BG.safe(lambda: BG.longest_note(done, engine, cp["frames"], quality), "") if prof else ""  # advice: the card comes back without it when it cannot be worked out
    if long:
        notes.append(long)
    said = rejected_note(sh)
    if said:
        notes.append(said)
    low = low_memory_note(BG.reading(runner)) if prof else ""
    if low:
        notes.append(low)
    before = next((t for t in reversed(sh["takes"]) if seed is not None and t.get("seed") == seed and (t.get("provenance") or {}).get("quality") == quality), None)
    same = (f"Take {before['n']} was made with seed {seed} at this quality: with the same wording and the same "
            f"{'pictures' if refs_on else 'first frame'}, the clip would be the same.") if before else ""
    # Keep model guidance separate from the editable build so earlier accepted wording stays valid.
    continuity = (CP.opening_continuity(p, sh, (sh.get("cuts") or [{}])[0])
                  if not carry and not refs_on and f["source"] == "built" else "")
    prediction=PD.report(p,shot_id,source=f["source"],refs=rp["inputs"] if rp else None,
                         opening=still if not carry and (opening or not refs_on) else None,engine=quality)
    if not carry and not refs_on and prediction["guidance"]:
        continuity=" ".join(filter(None,[continuity,prediction["guidance"]]))
    guide = MG.active(sh)
    previous = LK.previous_shot(p, shot_id) if (carry or on_prev) else None
    if PR.render_only(still) or (previous and PR.render_only(LK._kept(p,previous))):
        why = "3D frames are for movement only. Approve an Ideogram still or uploaded artwork and start from that still."
    if guide:
        if carry or refs_on or round(float(sh["length_s"])*24) != guide["frames"] or p["fps"] != 24:
            why = "Motion guide needs its original shot length and a straight cut from the still. Turn it off or update the guide."
        elif not why:
            try:
                VR.verified(root,name,guide)
            except (OSError,ValueError):
                why = "The motion guide file is missing or changed. Switch it off or save a fresh guide."
    return {"motion_guide":MG.summary(guide) if guide else None, "prediction":prediction,"opening_guidance": continuity, "clip_from": "still_refs" if opening else "prev_refs" if on_prev else "references" if refs_on else "still", "refs_offered": bool(ref_profiles), "carried": bool(carry),
            "refs": [{k: r[k] for k in ("k", "item", "role", "name", "n", "file", "sha256", "crop", "moved", "sheet", "from_prev", "pending") if r.get(k) is not None} for r in rp["inputs"]] if rp else None,
            "open_prev": {k: pf.get(k) for k in ("shot", "take", "frame", "file", "sha256", "width", "height")} if pf else None,
            "opens_line": (prev_notes(p, shot_id, pf, prof) or [""])[0] if rp and on_prev else "",  # information, not advice: the page draws it plainly
            "ref_rate": CP.ref_rate(p), "ref_form": PR.ref_form(p), "detail": detail, "seed": seed, "seed_note": _seed_note(seed, "take", same), "prompt": cp, "accepted": acc, "quality": quality, "profiles": profiles, "profile": prof, "still": {"n": still["n"], "file": still["file"]} if still else None, "carry": carry,
            "missing_models": missing,
            "minutes": BG.safe(lambda: RL.estimate_minutes(done, kind="clip", engine=engine, frames=cp["frames"])),
            "memory": BG.card(runner, done, engine, prof["width"], prof["height"], "clip") if prof else None,  # what is free now; advice, never a refusal
            "confirm": getattr(runner, "clip_confirm", "QUEUE"), "blocked": why, "notes": notes, "engine": engine, "last_edit": RUNS.last_edit(root, name, "clip", shot_id),
            "last_edit_stale": (not f["typed"]["current"]) if f["typed"] else None, "in_force": f,  # the same rule on both cards (in_force)
            "checks": checks_of(p, shot_id, f)}


def last_edit_stale(root, name, shot_id, built, p=None):
    """Was the newest typed prompt of this clip written for an earlier build of the shot (its fields changed since)?
    True or False; None when there is no typed prompt. The same rule as in_force (`_typed`): a run that used the accepted
    prompt has none, and a run that did not record its build (from before 2026-11-24) counts as out of date (Phase 1, F11)."""
    t = _typed(root, name, p if p is not None else PR.load(root, name), "clip", shot_id, built)
    return None if not t else not t["current"]


def clip_preview(root, name, runner, shot_id, fields):
    """What H3 would read if the shot were saved with these fields: Edit the shot asks for it as you type. A copy of the
    project is changed and read; nothing is saved, locked or queued. A field that cannot be saved yet comes back as
    `error`, with no prompt, so the page keeps the last one it showed. Words that fit the shot as it is saved and would
    not fit it with these changes are said as "If you save these changes, ..." (the saved shot is read beside the copy)."""
    saved = PR.load(root, name)
    p = copy.deepcopy(saved)
    try:
        PR.edit_shot(p, shot_id, fields or {})
    except ValueError as e:
        # what the page needs to offer Tidy the fields on the very shot that cannot be read yet (Phase 2, step 1): the
        # fields that hold H3 labels and those over their length, read from the request over the saved shot
        sent = dict(saved["shots"][shot_id], **(fields if isinstance(fields, dict) else {}))
        over = [{"field": k.title(), "chars": n, "holds": PR.SOUND_CHARS} for k in ("sound", "music")
                for n in [len(" ".join(str(sent.get(k) or "").split()))] if n > PR.SOUND_CHARS]
        try:
            labels = [w for w, _ in SC.labelled_fields(saved, shot_id, sh=sent)]
        except (AttributeError, TypeError):
            labels = []
        return {"error": str(e), "labels": labels, "too_long": over}
    engines = _engines(runner)
    was = forces(root, name, runner, saved, shot_id, engines=engines)
    now = forces(root, name, runner, p, shot_id, ticks=was["still_ticks"], engines=engines, saved=was)
    cp = _clip_built(p, shot_id)
    f = now["clip"]
    return {"ltx_prompt": ltx.prompt(p, [shot_id]), "text": f["text"], "built": cp["text"], "in_force": f, "still": now["still_view"],
            "mode": cp["mode"], "form": cp.get("form"), "seconds": cp["seconds"], "cut_marks": cp.get("cut_marks") or [], "warnings": cp.get("warnings") or [],
            "reads_opening": _reads_opening(p, shot_id, cp["text"]), "still_needed": LK.still_needed(p, shot_id),
            "checks": checks_of(p, shot_id, f), "labels": [w for w, _ in SC.labelled_fields(p, shot_id)],
            # the craft notes for this shot as typed (plan section 25, step 4): advice for Edit the shot's band, never a block
            "craft": craft_of(p, shot_id), "quiet": CT.quiet_of(p, shot_id),
            # Kept words (plan section 25, step 5c): the prompts accepted in the Prompter as saved, where they stand
            "kept": kept_list(saved, shot_id, was),
            # your wording by hand that Undo my wording took out (prompter.undone_by_hand), for Write the prompt by hand to offer back
            "hand_undone": {k: hand_undone(saved, k, shot_id, was.get(k)) for k in ("clip", "still")},
            # the drafts of words Direct every shot left for this shot (plan section 25, step 6), held against it as saved
            # (worddrafts.build_sha: the one build the line, Save and the Board hold drafts against; safety review N9)
            "drafts": WD.listed(saved, shot_id, WD.build_sha(saved, shot_id))}


def craft_of(p, shot_id):
    """[{rule, text}]: the craft notes the film's checks give this shot, less the ones quieted for it."""
    quiet = CT.quiet_of(p, shot_id)
    return [{"rule": r, "text": t} for s, r, t in CT.safe_craft_notes(p) if s == shot_id and r not in quiet]


def _reads_opening(p, shot_id, text=None):
    """Does the clip itself read "As the shot opens" (a reference clip writes "As the shot opens: ...")? Worked out by
    building the clip on a copy with a marker sentence as the opening and looking for it in the words: a first-frame clip
    starts on the still and does not (its words can still name a part of the place the opening mentions, which is not
    reading it). `text` is not used; kept for the callers."""
    q = copy.deepcopy(p)
    q["shots"][shot_id]["opens"] = _MARK
    try:
        return _MARK.lower() in " ".join(_clip_built(q, shot_id)["text"].split()).lower()
    except (KeyError, ValueError, TypeError):
        return False


_MARK = "a grey heron waits on one leg"


def _no_still(p, shot_id):
    """Why this shot has no still of its own, as a sentence, or "" when it has one (links.still_needed)."""
    if LK.still_needed(p, shot_id):
        return ""
    if LK.from_refs(p, shot_id):
        return "This shot's clip is made from reference pictures, so it has no still of its own. The clip reads As the shot opens itself."
    if LK.opens_on_prev(p, shot_id):
        return "This shot's clip opens on the last frame of the shot before, so it has no still of its own."
    return "This shot carries on from the clip before, so it has no still of its own."


# ---------------------------------------------------------------- which words are in force (Phase 1, 2026-11-26)
# One answer to "which words will H3 (or H3-Image) read" for a shot's clip or still, for the run cards, Edit the shot's
# What H3 will read, the Prompter's "The prompt now" and Save the shot. In force: the wording typed on the newest run,
# when it was written for the shot as it is now; the prompt accepted in the Prompter, when it was accepted against the
# shot as it is now; else the prompt the app builds from the shot's fields. When typed wording and an accepted prompt
# both fit the shot, the newer of the two is in force. Nothing here writes, queues or calls an AI.
_NOT_BUILT = "The still cannot be built yet: "
CARD_OLD = "This shot was changed after this card was opened. Open the card again to see the words H3 will read. Nothing was started."
# A shot's run card only shows the words (plan section 25, step 5b): a start that sends other typed wording is refused
CARD_READ_ONLY = "The run card only shows the words H3 reads. Change them in Edit the shot (Change the words), then press Make again. Nothing was started."


class Labelled(ValueError):
    """Save the shot was refused: a field holds an H3 label (the app writes H3's fields itself, so it would be said
    twice). Nothing was saved. `labels`: [(field words, sentence)] as shotcheck.labelled_fields gives them."""

    def __init__(self, text, labels):
        super().__init__(text)
        self.labels = labels


class NeedsChoice(Exception):
    """A change (Save the shot, or any route that changes what a prompt is built from: guard) would stop words the owner
    chose from being used (a fresh accepted prompt, wording typed on the last run), in this shot or in another. Nothing
    was saved. `drops`: [{shot, kind, from, label, removed (only when the change takes the shot out)}] for the band."""

    def __init__(self, text, drops):
        super().__init__(text)
        self.drops = drops


def _day(at):
    try:
        d = _dt.datetime.fromisoformat(str(at))
    except (TypeError, ValueError):
        return ""
    return f"{d.day} {d:%b}"


def _style(slug):
    """A style of the Studio's own (or of the profiles folder), for a prompt accepted before its name and look were kept."""
    if not slug:
        return None
    try:
        return next((x for x in STY.load()["styles"] if x["slug"] == slug), None)
    except (OSError, ValueError, KeyError, TypeError):  # the styles cannot be read: the line names no style, and the check holds against the film's look
        return None


def accepted_label(acc):
    """Where an accepted prompt came from, in a few words, said inside "the prompt accepted in the Prompter (...)":
    "Directed by Claude Sonnet on 15 Nov", "Directed on 15 Nov" (no model kept), "Refined in Ink wash on 15 Nov",
    "your own wording, kept on 15 Nov". A prompt written by hand in Edit the shot (plan section 25, step 5b) is said on its
    own, never as the Prompter's: "Your wording, written by hand on 27 Nov" (`by_hand`)."""
    if not acc:
        return ""
    day = _day(acc.get("at"))
    on = f" on {day}" if day else ""
    src = acc.get("source") or ""
    if src == "hand":
        return f"Your wording, written by hand{on}"
    if src == "directed":
        return f"Directed by {acc['by']}{on}" if acc.get("by") else f"Directed{on}"
    if src == "refined":
        name = acc.get("style_name") or (_style(acc.get("style")) or {}).get("name") or str(acc.get("style") or "").replace("_", " ").capitalize()
        return f"Refined in {name}{on}" if name else f"Refined{on}"
    return f"your own wording, kept{on}"


def by_hand(acc):
    """Whether an accepted prompt was written by hand in Edit the shot (Write the prompt by hand, step 5b)."""
    return bool(acc) and acc.get("source") == "hand"


def _acc_words(acc, start=True):
    """How the line names an accepted prompt as the subject of a sentence: "The prompt accepted in the Prompter (Directed
    on 23 Nov)", or for one written by hand "Your wording, written by hand on 27 Nov," (its comma closes the aside before
    the verb). `start` False: as it reads inside a sentence."""
    w = acc["label"] + "," if by_hand(acc) else f"The prompt accepted in the Prompter ({acc['label']})"
    return w if start else w[0].lower() + w[1:]


def accepted_look(acc):
    """The look a prompt accepted in a Prompter style carries: the look kept with it (since Phase 1), else the style's
    opening line read now. None when it was accepted with no style."""
    if not acc or not acc.get("style"):
        return None
    return acc.get("look") or (_style(acc["style"]) or {}).get("medium_line") or None


def _typed(root, name, p, kind, shot_id, built):
    """The wording typed on the newest run of this clip or still -> {text, at, current, recorded, label, run}, or None.
    A run that used the accepted prompt, or the built one, has none. `current`: it was written for this build (a run
    that kept no record of its build counts as out of date)."""
    for r in reversed(RL.read(root, name)):
        t = r.get("target") or {}
        if t.get("kind") != kind or t.get("id") != shot_id:
            continue
        if not r.get("prompt_edited") or r.get("prompt_source") == "prompter" or not isinstance(r.get("prompt"), str):
            return None
        sh = p["shots"][shot_id]
        made = sh.get("takes") if kind == "clip" else (sh.get("still") or {}).get("versions")
        v = next((x for x in made or [] if (x.get("provenance") or {}).get("id") == r.get("id")), None)
        label = (f"take {v['n']}" if kind == "clip" else f"version {v['n']}") if v else "the last run"
        sha = r.get("prompt_built_sha")
        return {"text": r.get("prompt_before_motion",r["prompt"]), "at": r.get("at") or "", "recorded": bool(sha), "current": bool(sha) and sha == PM._sha(built), "label": label, "run": r.get("id")}
    return None


def in_force(root, name, p, kind, shot_id, built, saved=None):
    """Which words are in force for this shot's clip or still, when the app builds `built` for it now.
    -> {kind, source: "typed" | "prompter" | "built", text, built, sha (of the build: a card that sends typed wording
    sends it back, held_to_card), why (a plain reason: what is not used, and why; "" when nothing is left out),
    accepted (with `label` and `stale`) or None, typed or None, base: {source, text} (what runs when nothing typed is sent)}.
    `saved` (Edit the shot's preview): the answer for the shot as it is saved. Words that fit it and would not fit the
    shot with the changes typed are said as what happens if the changes are saved, not as already so."""
    acc = PM.accepted(p, kind, shot_id, built=built)
    if acc:
        acc = dict(acc, label=accepted_label(acc))
    fresh = bool(acc and not acc["stale"])
    typed = _typed(root, name, p, kind, shot_id, built)
    if typed and typed["current"] and (not fresh or str(typed["at"]) >= str(acc.get("at") or "")):
        source = "typed"
    else:
        source = "prompter" if fresh else "built"
    base = {"source": "prompter", "text": acc["text"]} if fresh else {"source": "built", "text": built}
    was_acc = bool(saved and saved.get("accepted") and not saved["accepted"]["stale"])
    was_typed = bool(saved and saved.get("typed") and saved["typed"]["current"])
    why = []
    if acc and acc["stale"]:
        # the Prompter is for Library pictures only since step 5b: a shot's words are written again in Edit the shot
        why.append(f"If you save these changes, {_acc_words(acc, False)} will no longer fit this shot and will not be used." if was_acc else
                   f"{_acc_words(acc)} was written for an earlier version of this shot, so it is not used. "
                   + ("Write it again under Write the prompt by hand, in Edit the shot." if by_hand(acc) else "Change the words in Edit the shot."))
    elif fresh and source == "typed":
        why.append(f"{_acc_words(acc)} came before your wording, so it is not used.")
    if typed and not typed["current"]:
        why.append(f"If you save these changes, your wording from {typed['label']} will no longer fit this shot and will not be used." if was_typed else
                   f"Your wording from {typed['label']} was written for an earlier version of this shot, so it is not used." if typed["recorded"] else
                   f"Your wording from {typed['label']} was typed before the Studio kept a record of what it was written for, so it counts as out of date and is not used.")
    elif typed and source == "prompter":
        why.append(f"Your wording from {typed['label']} came before {acc['label'][0].lower() + acc['label'][1:] if by_hand(acc) else 'the prompt accepted in the Prompter'}, so it is not used.")
    text = typed["text"] if source == "typed" else base["text"]
    return {"kind": kind, "source": source, "text": text, "built": built, "sha": PM._sha(built), "why": " ".join(why),
            "accepted": acc, "typed": typed, "base": base}


def kept_list(p, shot_id, was):
    """Kept words (plan section 25, step 5c): the prompts accepted in the Prompter for this shot's clip and still, as
    saved, each named by accepted_label, for Edit the shot to show where they stand. Nothing is moved or rewritten.
    `was`: forces() of the shot as saved. -> [{kind, label, text, at, source, used, stale, why, into, aside_ok, aside,
    aside_at}]: `used`, H3 reads it now; `stale`, written for an earlier version of the shot; `why`, why a fresh one is not
    used now; `into`, Put its words in the boxes is offered (a fresh clip prompt: a still's text is shown, to copy);
    `aside_ok`, Use the fields instead is offered (it is in use); `aside`, it was set aside: Undo brings it back while it
    still fits the shot (`stale` false); once the shot is saved past it, it is shown as out of date and Undo is not
    offered (the page review of 5c: Undo would bring back words H3 does not read). A prompt written by hand is not
    listed: Write the prompt by hand shows it."""
    out = []
    for kind in ("clip", "still"):
        s = PM.slot(p, kind, shot_id)
        raw = s.get("accepted")
        hist = [h for h in s.get("history") or [] if not h.get("undone")]  # a prompt Undo took out is not a step back (prompter.undo)
        f = (was or {}).get(kind)
        if raw and not by_hand(raw):
            acc = f["accepted"] if f and f.get("accepted") else dict(PM.accepted(p, kind, shot_id), label=accepted_label(raw))
            stale = bool(acc.get("stale"))
            used = bool(f and f["source"] == "prompter" and not stale)
            why = "" if used or stale else (f["why"] if f and f.get("why") else "The still cannot be read just now, so these words are not used.")
            out.append({"kind": kind, "label": acc.get("label") or accepted_label(raw), "text": raw.get("text") or "", "at": raw.get("at") or "",
                        "source": raw.get("source") or "", "used": used, "stale": stale, "why": why,
                        "into": kind == "clip" and not stale, "aside_ok": used, "aside": False, "aside_at": ""})
        elif not raw and hist and hist[-1].get("set_aside"):
            h = hist[-1]
            stale = PM.stale_of(p, kind, shot_id, h, built=f.get("built") if f else None)  # against the shot as saved
            out.append({"kind": kind, "label": accepted_label(h), "text": h.get("text") or "", "at": h.get("at") or "", "source": h.get("source") or "",
                        "used": False, "stale": stale, "why": "", "into": False, "aside_ok": False, "aside": True, "aside_at": h.get("set_aside") or ""})
    return out


def hand_undone(p, kind, shot_id, f):
    """Your wording written by hand that Undo my wording took out of use for this clip or still -> {label, text, at,
    undone, stale}, or None. `stale`: written for an earlier version of the shot (as saved; `f` is its in_force). Shown
    only: Start from it puts the words in the box, and nothing is used until Use this as the prompt is pressed."""
    h = PM.undone_by_hand(p, kind, shot_id)
    if not h:
        return None
    stale = PM.stale_of(p, kind, shot_id, h, built=f.get("built") if f else None)
    return {"label": accepted_label(h), "text": h.get("text") or "", "at": h.get("at") or "", "undone": h.get("undone") or "", "stale": bool(stale)}


def checks_of(p, shot_id, f):
    """The clip's plain checks, with the words in force held against the Library and the look: an accepted prompt
    against the look of the style it was accepted in, or the film's (F4); typed wording against the film's look."""
    if f["source"] == "built":
        return SC.notes(p, shot_id)
    film = (p.get("text") or {}).get("style")
    style = accepted_look(f["accepted"]) if f["source"] == "prompter" else None
    return SC.notes(p, shot_id, prompt=f["text"], look=[x for x in (style, film) if x] if style else None)


def _clip_built(p, shot_id):
    """The clip prompt the app builds for this shot, as its run card builds it."""
    refs_on = LK.from_refs(p, shot_id) or LK.opens_on_still(p, shot_id) or LK.opens_on_prev(p, shot_id)
    rp = CP.ref_plan(p, shot_id) if refs_on else None
    return CP.clip_prompt(p, shot_id, carry=CUT.carry_plan(p, shot_id), refs=rp["inputs"] if rp else None)


def _engines(runner):
    """The image engines, read once for a preview or a save. A registry that cannot be read leaves the list empty: the
    still is then read before the engine's own wording (RC.for_engine), and a save is not stopped by it."""
    try:
        return runner.engines() if hasattr(runner, "engines") else []
    except Exception:  # noqa: BLE001 - the registry and the model folder are read here; Save the shot must still work
        return []


def still_built(p, shot_id, runner, collage=None, layout=None, engines=None):
    """The still prompt the app builds for this shot, as its run card builds it with these ticks (still_dry_run: nothing
    ticked, Blocking's collage, or Paint from layout n), or a sentence starting _NOT_BUILT when it cannot be built yet."""
    engines = _engines(runner) if engines is None else engines
    h3 = next((x for x in engines if x["id"] == "minimax_h3_image"), None)
    try:
        pl = _studio_plan(p, shot_id, collage, layout, int((h3 or {}).get("max_refs") or CP.STILL_MAX_PICTURES), engines)
    except ValueError as e:
        return _NOT_BUILT + str(e)
    eid = RC.pick_engine(engines, pl) if engines else None
    e = next((x for x in engines if x["id"] == eid), None)
    return RC.for_engine(pl["prompt"], e.get("family")) if e else pl["prompt"]


def _still_ticks(root, p, shot_id):
    """The ways the still's card can build its prompt: nothing ticked, Blocking's collage (a blocked shot), and each
    layout of the shot that still fits it (layout_stale). -> [(collage, layout n or None)]."""
    sh = p["shots"][shot_id]
    out = [(False, None)]
    if BL.automatic(p, shot_id):
        out.insert(0, (None, None))
    if sh.get("blocking"):
        out.append((True, None))
    for v in (sh.get("layout") or {}).get("versions") or []:
        try:
            if v.get("n") and not layout_stale(root, p, shot_id, v):
                out.append((False, v["n"]))
        except (OSError, KeyError, TypeError, ValueError):
            continue
    return out


def _ticks_line(ticks):
    collage, layout = ticks or (False, None)
    if collage:
        return "Read as the still's card builds it with Collage as Picture 1 ticked."
    if layout:
        return f"Read as the still's card builds it when painted from layout {layout}."
    return ""


def _said(sb):
    """A still that cannot be built, said once: "The still cannot be built yet: Before this still can be made: ..." is
    said "Before this still can be made: ..."."""
    rest = sb[len(_NOT_BUILT):]
    return rest if rest.startswith("Before this still") else sb


def _still_view(root, name, runner, p, shot_id, ticks=None, engines=None, saved=None):
    """What H3-Image would read for the shot's still (F9, F17): for a first-frame clip, "As the shot opens" reaches the
    still only, and is read here. The still's words depend on the card's ticks (the collage, a layout): with `ticks`
    None, the ticks are the ones the words the owner chose were made with (an accepted prompt, typed wording), else none,
    so this says what the still's card says when it is opened that way. -> {text, in_force, error, ticks, ticks_line}."""
    no = _no_still(p, shot_id)
    if no:
        return {"text": "", "in_force": None, "error": no, "ticks": None, "ticks_line": ""}
    engines = _engines(runner) if engines is None else engines
    first = None
    for tk in [ticks] if ticks is not None else _still_ticks(root, p, shot_id):
        try:
            sb = still_built(p, shot_id, runner, collage=tk[0], layout=tk[1], engines=engines)
        except (KeyError, ValueError, TypeError) as e:
            sb = _NOT_BUILT + str(e)
        if sb.startswith(_NOT_BUILT):
            first = first or {"text": "", "in_force": None, "error": _said(sb), "ticks": tk, "ticks_line": ""}
            continue
        f = in_force(root, name, p, "still", shot_id, sb, saved=saved)
        view = {"text": f["text"], "in_force": f, "error": "", "ticks": tk, "ticks_line": _ticks_line(tk)}
        if ticks is not None or f["source"] != "built":
            return view
        first = first if first and first["in_force"] else view
    return first or {"text": "", "in_force": None, "error": "The still cannot be read just now.", "ticks": None, "ticks_line": ""}


def forces(root, name, runner, p, shot_id, ticks=None, engines=None, saved=None):
    """{clip: in_force, still: in_force or None, still_ticks, still_view} for the shot as `p` has it. `ticks`: the still's
    ticks to read it with (Save the shot reads the shot after the change the way it read it before). `saved`: forces of
    the shot as saved (Edit the shot's preview, in_force)."""
    engines = _engines(runner) if engines is None else engines
    view = _still_view(root, name, runner, p, shot_id, ticks=ticks, engines=engines, saved=(saved or {}).get("still"))
    return {"clip": in_force(root, name, p, "clip", shot_id, _clip_built(p, shot_id)["text"], saved=(saved or {}).get("clip")),
            "still": view["in_force"], "still_ticks": view["ticks"], "still_view": view}


def _named(kind, f):
    if f["source"] == "prompter":  # a prompt written by hand is named as yours (step 5b), not as the Prompter's
        return {"kind": kind, "from": "hand" if by_hand(f["accepted"]) else "prompter", "label": f["accepted"]["label"]}
    return {"kind": kind, "from": "typed", "label": f"Your wording from {f['typed']['label']}"}


def drops(before, after):
    """What a change would stop using: the words in force before it (a fresh accepted prompt, or wording typed on the last
    run, whichever is in force) when they are no longer the words in force after it. Words that were not in use are not
    named: they stop nothing."""
    out = []
    for kind in ("clip", "still"):
        b, a = before.get(kind), after.get(kind)
        if not b or b["source"] == "built":
            continue
        if not a or a["source"] != b["source"] or (a["text"] or "").strip() != (b["text"] or "").strip():
            out.append(_named(kind, b))
    return out


def listed(root, name, p):
    """The shots whose words in force may be words the owner chose, in film order: an accepted prompt for the clip or the
    still, or a run whose wording was typed. Only these are read before and after a change: whether typed wording is
    current needs the build, and reading every shot's still (one build per tick, `forces`) is too slow for a whole film."""
    out = {sid for sid, sh in p["shots"].items()
           if any(((sh.get("prompter") or {}).get(k) or {}).get("accepted") for k in ("clip", "still"))}
    for r in RL.read(root, name):
        t = r.get("target") or {}
        if t.get("kind") in ("clip", "still") and r.get("prompt_edited") and t.get("id") in p["shots"]:
            out.add(t["id"])
    order = PR.film_order(p)
    return [s for s in order if s in out] + sorted(s for s in out if s not in order)


def drops_between(root, name, runner, p, q, shots=None):
    """What a change from `p` to `q` (a changed copy) would stop using, shot by shot: drops() for each listed shot, read
    with the still's ticks its chosen words were made with, before and after alike. A shot the change takes out drops its
    chosen words too (`removed`), and so does an accepted prompt the change takes away with its shot: a new plan (story
    apply) clears every shot and adds new ones under the same ids, so the prompt and its history are not in the film after
    it. -> [{shot, kind, from, label, removed?}], [] when nothing is listed (nothing is built)."""
    shots = listed(root, name, p) if shots is None else shots
    if not shots:
        return []
    engines = _engines(runner)
    out = []
    for sid in shots:
        try:
            was = forces(root, name, runner, p, sid, engines=engines)
        except (KeyError, ValueError, TypeError):  # the shot cannot be read as it is: nothing in force can be named
            continue
        if sid not in q["shots"]:
            out += [dict(d, shot=sid, removed=True) for d in drops(was, {})]
            continue
        try:
            now = forces(root, name, runner, q, sid, ticks=was["still_ticks"], engines=engines)
        except (KeyError, ValueError, TypeError):  # after the change it cannot be built: the words chosen for it would not be used
            now = {}
        out += [dict(d, shot=sid, removed=True) if _taken(q, sid, d) else dict(d, shot=sid) for d in drops(was, now)]
    return out


def _taken(q, sid, d):
    """Whether an accepted prompt that stops being used is also gone from the film after the change (its slot went with
    the shot it was in), so the band does not say it stays in the Prompter."""
    if d.get("from") not in ("prompter", "hand"):
        return False
    return not (((q["shots"][sid].get("prompter") or {}).get(d["kind"])) or {}).get("accepted")


def _drop_key(d):
    return (str(d.get("shot") or ""), str(d.get("kind") or ""), str(d.get("from") or ""), str(d.get("label") or ""))


def _to_ask(root, name, runner, p, q, use, seen):
    """The drops to ask about. All of them, unless the owner pressed Change it (use "fields"): then only when some would
    stop being used that the band he answered did not show (`seen`, sent back by the page: another tab, or Direct every
    shot, accepted a prompt in between), and then all of them again. With use and no `seen` (a page from before the
    check), nothing is asked: nothing is built either."""
    if use == "fields" and seen is None:
        return []
    gone = drops_between(root, name, runner, p, q)
    if use != "fields":
        return gone
    shown = {_drop_key(d) for d in (seen if isinstance(seen, list) else []) if isinstance(d, dict)}
    return gone if any(_drop_key(d) not in shown for d in gone) else []


def _said_drops(gone):
    return "; ".join(f"{d['shot']}'s {d['kind']}: {d['label']}" + (" (the shot is taken out)" if d.get("removed") else "") for d in gone)


def ask(root, name, runner, p, q, use=None, doing="Making this change", seen=None):
    """Raise NeedsChoice when changing `p` into `q` would stop words the owner chose from being used, unless `use` is
    "fields" (the owner pressed Change it, and use the words from the fields) on a band that showed all of them (`seen`:
    _to_ask). Writes nothing."""
    gone = _to_ask(root, name, runner, p, q, use, seen)
    if gone:
        raise NeedsChoice(f"{doing} means some words would stop being used ({_said_drops(gone)}). Nothing was changed yet.", gone)


def guard(root, name, runner, change, use=None, then=None, seen=None):
    """Load, change, save, as runs.change does, asking first (Phase 2, step 2): `change(p)` is made on a copy, and when it
    would stop words the owner chose from being used in any shot, NeedsChoice says which and nothing is written, unless
    `use` is "fields" (and `seen` showed them all: ask). `then(out)` runs after the check and before the save (a dated
    backup). An accepted prompt that stops being used stays in its slot, out of date, and the Prompter and Undo still
    reach it, unless the change takes the slot away with its shot (Remove the shot, a new plan): those drops are marked
    `removed`, and the band says so. -> change's answer."""
    with PR.locked(root, name):
        p = PR.load(root, name)
        q = copy.deepcopy(p)
        out = change(q)
        ask(root, name, runner, p, q, use, seen=seen)
        if then:
            then(out)
        PR.save(root, q)
    return out


def still_builds(root, p, shot_id, runner):
    """Every still prompt the app builds for this shot now, one per way its card can be ticked (_still_ticks), leaving
    out what cannot be built yet. Prompter Accept holds a still's wording against these (an older build is refused)."""
    engines = _engines(runner)
    out = []
    for collage, layout in _still_ticks(root, p, shot_id):
        try:
            sb = still_built(p, shot_id, runner, collage=collage, layout=layout, engines=engines)
        except (KeyError, ValueError, TypeError):
            continue
        if not sb.startswith(_NOT_BUILT):
            out.append(sb)
    return out


def save_shot(root, name, runner, shot_id, fields, use=None, seen=None, draft=None, directed=None):
    """Save the shot (Edit the shot). When the change would stop words the owner chose from being used (a fresh accepted
    prompt for the clip or the still, wording typed on the last run, whichever is in force), in this shot or in a later
    one it changes (speaker ids are numbered across the film; a placement holds into later shots), nothing is saved and
    NeedsChoice says what, unless `use` is "fields": the owner pressed Save, and use the words from the fields (on a band
    that showed every one of them: `seen`, _to_ask). The accepted prompt is never deleted: it stays in its slot, out of date (a prompt written by hand is offered back under Write the prompt by hand; the Prompter no longer opens on a shot since step 5b). The
    still is read with the ticks its chosen words were made with (the collage, a layout), before and after alike."""
    with PR.locked(root, name):
        p = PR.load(root, name)
        q = copy.deepcopy(p)
        PR.edit_shot(q, shot_id, fields or {})  # a field that cannot be saved is said here, before anything is written
        # an H3 label in any field a person typed or pasted is refused here, not in edit_shot: the preview and Tidy the
        # fields read a copy through edit_shot, and must still work on the very shot that needs them (Phase 2, step 1)
        hits = {}
        for where, text in SC.field_texts(q["shots"][shot_id]):
            m = SC.LABELS.search(str(text or ""))
            if m and where not in hits:
                hits[where] = m.group(0).strip()
        if hits:
            raise Labelled(" ".join(f"{w} holds the H3 label \"{lab}\"." for w, lab in hits.items()) + " Press Tidy the fields, read the result, then save.",
                           SC.labelled_fields(q, shot_id))
        gone = _to_ask(root, name, runner, p, q, use, seen)  # with use "fields": asked again only when the band grew (`seen`)
        if gone:
            raise NeedsChoice(f"Saving these changes means some words would stop being used ({_said_drops(gone)}). Nothing was saved yet.", gone)
        before = WD.build_sha(p, shot_id)
        out = PR.edit_shot(p, shot_id, fields or {})
        after = WD.build_sha(p, shot_id)
        # where the words came from (plan section 25, step 6, and its page review I1): a draft's words put in the boxes
        # (its id), words from Direct the shot (`directed`: {ai, cost}, the label only), or the owner's own hand, which
        # carries a used draft on to the build this save makes. Never refused for it: a Save is the owner's.
        if draft:
            WD.mark_used(p, shot_id, str(draft), after)
        elif directed:
            WD.directed(p, shot_id, directed, after)
        else:
            WD.carry(p, shot_id, before, after)
        PR.save(root, p)
    return out


def held_to_card(body, built, accepted=None):
    """A start that sends typed wording also sends the build its card showed (`built_sha`). When the shot was changed
    since, the start is refused before anything is queued (F12): the wording was read against another prompt."""
    sent = body.get("built_sha")
    if not isinstance(sent, str) or not sent.strip():
        return
    base = accepted["text"] if accepted and not accepted.get("stale") else built
    if RUNS.use_prompt(body, base)[1] and sent.strip() != PM._sha(built):
        raise ValueError(CARD_OLD)


def prev_notes(p, shot_id, pf, prof):
    """The run card's lines for a clip that opens on the last frame of the shot before: which take and which frame, and
    advice (a new scene, another picture size, the shot's own still left as it is). Never a refusal."""
    if not pf or not pf.get("take"):
        return []
    prev = pf["shot"]
    out = [f"Opens on the last frame of {prev}: take {pf['take']}, frame {pf['frame']}, the last frame of it that plays in the Cut. That frame is Picture 1 and is pinned "
           f"as the clip's first frame, so everyone starts where {prev} left them. The place, each person and each thing go in as pictures and hold each look."]
    sh, ph = p["shots"][shot_id], p["shots"][prev]
    if sh.get("scene") != ph.get("scene"):
        out.append(f"{prev} is the last shot of the scene before. A new scene usually starts fresh: From the still or From references may suit {shot_id} better.")
    w, h = pf.get("width"), pf.get("height")
    if w and h and prof and (int(w), int(h)) != (int(prof["width"]), int(prof["height"])):
        out.append(f"{prev}'s take is {w} x {h} and this clip is made at {prof['width']} x {prof['height']}: the frame is fitted to the clip's size as it is pinned.")
    if CUT.approved_still(sh):
        out.append(f"{shot_id}'s own still is not used for this clip. It is kept as it is.")
    return out


def _png_ok(path):
    """Is the file a whole PNG that opens (a frame cut out earlier, or one just written)?"""
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
        return True
    except Exception:  # a cut-short or broken file, of any kind PIL raises for
        return False


def prev_frame_file(root, name, p, pf, ffmpeg=None, make=True, into=None):
    """The last frame of the shot before that a shot opens on, cut out of its kept take -> {file, path, sha256, width,
    height}. Into the project's media (LK.prev_frame's `file`, named by the shot, the take, the frame and the take's hash)
    or, with `into`, into that folder (the clip check's work folder): media is written only when a clip starts. Made
    once: a whole PNG already there is used again. When the take kept its last frames as PNG (clipgraph.save_tail) and
    they hold this frame, that PNG is copied (no loss); otherwise ffmpeg reads the frame out of the video. The frame is
    written to a temporary file of its own and checked as a whole PNG before it is put in place, so two requests at once
    never share a file and a broken one is never kept. Nothing in the take is changed; no engine runs.
    make=False only reads: the frame if it is already there, None when it would be cut out, RuntimeError when it cannot
    be (no saved frame and no ffmpeg)."""
    import shutil
    import uuid
    from PIL import Image
    folder = PR.folder(root, name)
    dst = os.path.join(into, os.path.basename(pf["file"])) if into else os.path.join(folder, pf["file"].replace("/", os.sep))
    t = next(x for x in p["shots"][pf["shot"]]["takes"] if x["n"] == pf["take"])
    tl = t.get("tail") or {}
    k, start, files = int(pf["frame"]), tl.get("start_f"), tl.get("files") or []
    png = os.path.join(folder, str(files[k - int(start)]).replace("/", os.sep)) if files and start is not None and 0 <= k - int(start) < len(files) else None
    png = png if png and os.path.isfile(png) else None
    with _frame_lock(dst):  # one request at a time per frame file: on Windows a file being read cannot be replaced
        return _prev_frame_locked(folder, dst, pf, t, k, png, ffmpeg, make)


_FRAME_LOCKS = {}
_FRAME_LOCKS_GUARD = threading.Lock()


def _frame_lock(dst):
    with _FRAME_LOCKS_GUARD:
        return _FRAME_LOCKS.setdefault(os.path.normcase(os.path.abspath(dst)), threading.Lock())


def _prev_frame_locked(folder, dst, pf, t, k, png, ffmpeg, make):
    import shutil
    import uuid
    from PIL import Image
    if not (os.path.isfile(dst) and _png_ok(dst)):
        ff = None if png else (ffmpeg or CUT.find_ffmpeg())
        if not png and not ff:
            raise RuntimeError("ffmpeg was not found on this computer, and it is needed to read the frame out of the clip")
        if not make:
            return None
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = f"{dst}.{uuid.uuid4().hex}.tmp.png"  # this request's own: card and check requests run side by side in threads of one process
        try:
            if png:
                shutil.copyfile(png, tmp)
            else:
                src = os.path.join(folder, str(t["file"]).replace("/", os.sep))
                r = CUT._run([ff, "-v", "error", "-y", "-i", src, "-vf", f"trim=start_frame={k}:end_frame={k + 1},setpts=PTS-STARTPTS", "-frames:v", "1", tmp], timeout=120)
                if r.returncode != 0 or not os.path.isfile(tmp):
                    raise RuntimeError("ffmpeg could not read the frame: " + r.stderr.decode("utf-8", "replace")[-300:])
            if not _png_ok(tmp):
                raise RuntimeError("the frame read out of the clip is not a whole picture")
            try:
                os.replace(tmp, dst)  # a whole frame; it replaces only a broken file of our own (listed nowhere) at the same name
            except PermissionError:  # Windows, while another request reads the same frame it has just made: that one stands
                if not (os.path.isfile(dst) and _png_ok(dst)):
                    raise
        finally:
            if os.path.isfile(tmp):
                os.remove(tmp)  # our own temporary file, listed nowhere
    with Image.open(dst) as im:
        w, h = im.size
    return {"file": pf["file"], "path": dst, "sha256": PR.sha256_file(dst), "width": w, "height": h}


LOW_RAM = 3 * 1024 ** 3  # under this much free memory (RAM), a clip's run card says so


def low_memory_note(reading):
    """The clip card's line when little memory (RAM) is free: ComfyUI may then miss a status read while the clip runs
    (The Red Kite, 2026-11-19: three reads dropped at about 2 GB free; the runs finished). Advice only. "" otherwise."""
    free = (reading or {}).get("ram_free")
    if not isinstance(free, (int, float)) or free >= LOW_RAM:
        return ""
    return (f"About {free / 1024 ** 3:.1f} GB of memory is free. A clip needs most of it: ComfyUI may miss a status read while it runs "
            "(the run carries on). Close what you can before pressing.")


def carried_on(p, shot_id):
    """Does the next shot in film order carry on from this one (a carried join)?"""
    order = PR.film_order(p)
    i = order.index(shot_id) if shot_id in order else -1
    nxt = order[i + 1] if 0 <= i < len(order) - 1 else None
    return bool(nxt and CUT.CARRY_FRAMES.get(p["shots"][nxt].get("join"), 0))


def end_guide(root,p,sid,n):
    sh=p["shots"][sid]
    if not str(n).isdigit() or len(str(n))>8:
        raise ValueError("Select an ending still from this shot.")
    v=next((v for v in sh["still"]["versions"] if v["n"]==int(n)),None)
    if not v or v["n"]==sh["still"].get("approved") or v.get("status")=="rejected":
        raise ValueError("Select a different, available still for the ending.")
    if PR.render_only(v):
        raise ValueError("Choose artwork for the ending. 3D frames are for movement only.")
    path=VR.verified(root,p["name"],v)
    return dict(n=v["n"],sha256=v["sha256"],file=v["file"]),path


def blender_sizes(profiles,source):
    """Keep the original pixel budget and the approved scene orientation."""
    out=dict(profiles)
    for key in ("preview","final"):
        if key not in out:
            continue
        pr=out[key]
        w,h=sorted((int(pr["width"]),int(pr["height"])))
        if source["width"]>source["height"]:
            w,h=h,w
        elif source["width"]==source["height"]:
            w=h=max(32,int((w*h)**.5/32)*32)
        out[key]=dict(pr,width=w,height=h)
    return out


def blender_source(p,sid,take):
    sh=p["shots"][sid]
    t=next((x for x in sh["takes"] if str(x["n"])==str(take)),None)
    meta=(t or {}).get("provenance") or {}
    if (not t or t["n"]!=sh.get("kept") or meta.get("engine")!="Blender Stage"
            or not meta.get("opening") or meta["opening"]!=sh["still"].get("approved")
            or meta.get("fps")!=24 or not t.get("sha256")):
        raise ValueError("Keep the Blender take and its matching opening first.")
    return t


def _clip_job(root, name, runner, body, start=False):
    """The job of one clip, for its check or its start. A clip that opens on the last frame of the shot before has that
    frame cut out here: at the check into the work folder, at the start (after the confirm word) into the project's
    media, where the take records it."""
    d = clip_dry_run(root, name, runner, body["id"], quality=body.get("quality"), seed=body.get("seed"),
                     count=body.get("count",1), reference_mode=body.get("reference_mode"))
    if body.get("reference_sha") is not None and not d.get("reference_plan"):
        raise ValueError("Reopen the 3D reference card before making this clip.")
    if d["blocked"]:
        raise ValueError(d["blocked"])
    if start or body.get("_queue_check"):
        PD.guard(d,body)
    if d.get("segments"):
        return ltx.job(root, name, runner, body, d, start)
    if body.get("sequence_key") or body.get("ltx_prompt"):
        raise ValueError("The clip model changed. Reopen the clip card.")
    held_to_card(body, d["prompt"]["text"], d.get("accepted"))  # before a frame is cut out or anything is queued
    prof, cp = d["profile"], d["prompt"]
    output = prof.get("hd") or prof
    # other typed wording is refused here too, before the frame is cut out into media (step 5b, after the reviews)
    prompt, edited, source = RUNS.prompt_for(body, cp["text"], d.get("accepted"), in_force=d["in_force"], refused=CARD_READ_ONLY)
    p = PR.load(root, name)
    if source == "built" and d.get("opening_guidance"):
        prompt = prompt.replace("[Shot 1] ", "[Shot 1] " + d["opening_guidance"] + " ", 1)
    if start or body.get("_queue_check"):
        for ref in d.get("refs") or []:
            if ref.get("file") and ref.get("sha256") and not ref.get("from_prev"):
                VR.verified(root,name,ref)
        if d.get("still") and not d.get("refs"):
            approved=_approved_still(p,body["id"])
            if not approved or approved["n"]!=d["still"]["n"]:
                raise PR.Conflict("The opening changed. Reopen the clip card.")
            VR.verified(root,name,approved)
    framefile = None
    if d["clip_from"] == "prev_refs":
        try:
            got = prev_frame_file(root, name, p, d["open_prev"], into=None if start else RUNS._work(root, name))
        except (RuntimeError, OSError) as e:
            raise ValueError(f"The last frame of {d['open_prev']['shot']}'s take {d['open_prev']['take']} could not be cut out: {e}")
        framefile = got["path"]
        d["refs"][0].update(sha256=got["sha256"])
        d["refs"][0].pop("pending", None)
        d["open_prev"].update(sha256=got["sha256"], width=got["width"], height=got["height"])
    # the form the engine is given (the Prompter's handbook tick chose it for an accepted prompt): kept with the run and the take
    form = (d["accepted"].get("form") if source == "prompter" else "edited" if source == "edited" else {"sections": "fields"}.get(cp.get("form"), cp.get("form") or "fields"))
    job = {"target": {"kind": "clip", "id": body["id"]}, "engine": d["engine"], "quality": d["quality"], "seed": seed_for(body), "prompt": prompt, "prompt_edited": edited, "prompt_source": source,
           "prompt_form": form, "prompt_built_sha": PM._sha(cp["text"]),  # what the app built then: a typed prompt is out of date once that changes
           "frames": cp["frames"], "clip_seconds": cp["seconds"], "width": int(output["width"]), "height": int(output["height"]), "profile": prof,
           "still": d["still"], "made_from": LK.clip_inputs(p, body["id"]),
           "carry": {k: d["carry"][k] for k in ("from", "take", "frames", "sound", "start_f", "out_f", "sha256")} if d["carry"] else None}
    # the last frames that play are also saved as PNG by the graph (clipgraph.save_tail), so a clip carried on from this
    # one later starts from frames that never went through the MP4. It is part of the graph only: nothing is queued here.
    # Only when the next shot carries on from this one: the copied frames cost memory (about 1 GB at 1088x1920) and media.
    # A join set later reads the MP4, as before.
    IDENTITY.record(job, p, body["id"])
    if body.get("blender_take") is not None:
        raise ValueError("Choose a motion guide on the clip card. Raw Blender frames cannot be sent to H3.")
    guide = MG.active(p["shots"][body["id"]])
    if (MG.summary(guide) if guide else None) != d.get("motion_guide") or (
            "motion_id" in body and body["motion_id"] != (guide or {}).get("n")):
        raise PR.Conflict("The motion guide changed. Review the clip again.")
    if guide:
        job["prompt_before_motion"] = prompt
        job["motion_guide"] = MG.summary(guide)
        cue = "Movement: " + guide["cue"]
        if cue not in prompt:
            job["prompt"] = (prompt.replace("[Shot 1] ", "[Shot 1] " + cue + " ", 1)
                             if "[Shot 1] " in prompt else prompt.rstrip()+" "+cue)
    if body.get("end_version") is not None:
        if d["carry"] or d["refs"] or d["clip_from"]!="still" or not d["still"]:
            raise ValueError("An ending still needs an independent clip with an approved first frame.")
        job["end_guide"],job["end_path"]=end_guide(root,p,body["id"],body["end_version"])
        if prof.get("two_stage"):
            raise ValueError("Choose a single-stage quality for a timed ending.")
        duration=p["shots"][body["id"]]["length_s"]
        job["end_guide"]["frame"]=min(job["frames"],round(duration*CUT.FPS))-1
    job["tail_save"] = (CG.tail_plan(cp["frames"], p["shots"][body["id"]].get("length_s"), lead=int((d["carry"] or {}).get("frames") or 0), fps=CUT.FPS)
                        if carried_on(p, body["id"]) else None)
    if d["carry"]:
        return job, None, {"tail": CUT.make_tail(root, name, d["carry"])}
    if d["refs"]:  # a clip from reference pictures: no first frame; the pictures go in the job, in Picture order
        job["refs"] = ref_files(root, name, body["id"], d["refs"])
        if framefile:
            job["refs"][0] = framefile
        job["ref_inputs"] = [dict({k: r[k] for k in ("k", "item", "n", "sha256", "crop", "from_prev") if r.get(k) is not None}, **({"role": "still"} if r.get("role") == "still" else {}))
                             for r in d["refs"]]
        if d["clip_from"] in ("still_refs", "prev_refs"):  # Picture 1 is the still (or the frame of the shot before), also pinned at frame 0 (clipgraph.open_on_still)
            job["opening"] = True
        if d["clip_from"] == "prev_refs":  # the take records the frame it opened on, its file and its own hash (links.clip_state, takecheck)
            op = d["open_prev"]
            job["made_from"]["open_prev"].update(file=op["file"], frame_sha256=op["sha256"])
        return job, None, {}
    return job, RUNS._abs(root, name, d["still"]["file"]), {}


def ref_files(root, name, shot_id, refs):
    """The files a reference clip's graph loads, in Picture order: each approved picture as it is, the place cut to the
    blocking's frame when the plan gives one (written to the project's work folder; the Library's file is not changed)."""
    from PIL import Image
    out = []
    for r in refs:
        src = RUNS._abs(root, name, r["file"])
        if not r.get("crop"):
            out.append(src)
            continue
        x, y, w, h = r["crop"]
        dst = os.path.join(RUNS._work(root, name), f"ref_{shot_id}_{r['item']}_v{r['n']}_{abs(hash(tuple(r['crop']))) % 100000}.png")
        with Image.open(src) as im:
            im = im.convert("RGB")
            im.crop((int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height))).save(dst)
        out.append(dst)
    return out


async def check_clip(root, name, runner, body, prepare=None):
    if not hasattr(runner, "check_clip"):
        return {"valid": True, "error": "", "checked": False}
    job, first, more = await prepare(_clip_job, root, name, runner, body) if prepare else _clip_job(root, name, runner, body)
    return dict(await runner.check_clip(name, job, first, **more), checked=True)


async def start_clip(root, name, runner, body, expected=None, *, repair=None, before_repair=None):
    """Start one clip. Refuses without the confirm word (the Make the clip button sends it); one confirm, one run."""
    word = getattr(runner, "clip_confirm", "QUEUE")
    if body.get("confirm") != word:
        raise PermissionError(f"this clip was not confirmed: the request must carry {word}")
    automatic=getattr(runner,"still_reviews",None)
    if automatic:
        warning=automatic.before_clip(PR.load(root,name),body["id"],body.get("review_ack"))
        if warning:
            raise ValueError(warning)
    job, first, more = _clip_job(root, name, runner, body, start=True)
    if expected is not None and (job, first, more) != expected:
        raise ValueError("The shot or its inputs changed. Review the run card again.")
    if repair:
        from . import visual_repair
        visual_repair.guide(job,repair)
        if hasattr(runner,"check_clip"):
            result=await runner.check_clip(name,job,first,**more)
            if not result.get("valid"):
                raise ValueError(result.get("error") or "Check the repair graph.")
        if before_repair:
            await before_repair()
    mem = BG.reading(runner)  # what was free as this clip started: the next run card of this size is held against it
    pid = await runner.start_clip(name, job, first, **more)
    return RL.start(root, name, kind="clip", prompt_id=pid, **dict(job, **({"memory": mem} if mem else {})))


def clip_facts(video_file):
    """What a clip's file really holds (frames, size, sound), read with ffmpeg; the cut trims by these. It takes a moment,
    so sync reads it before the project's lock is taken and hands it to collect_clip."""
    return CUT.probe(video_file) or {}


def collect_clip(root, p, run, video_file, latent_file, facts=None, tail_files=None):
    """A finished clip into the project as a draft take. `tail_files`: the PNG frames its graph saved (save_tail), in
    frame order; they are kept beside the take when there are as many as the run asked for, else left out (make_tail
    then reads the MP4, as before)."""
    prov = {k: run.get(k) for k in ("id", "engine", "quality", "prompt", "prompt_edited", "prompt_source", "prompt_form", "frames", "clip_seconds", "width", "height", "prompt_id", "still")}
    if run.get("visual_memory"):
        prov["visual_memory"] = run["visual_memory"]
    if run.get("end_guide"):
        prov["end_guide"] = run["end_guide"]
    if run.get("motion_guide"):
        prov["motion_guide"]=run["motion_guide"]
    if run.get("reference_3d"):
        prov["reference_3d"] = run["reference_3d"]
    if run.get("visual_repair"):
        prov["visual_repair"]=run["visual_repair"]
    if run.get("ref_inputs"):  # made from reference pictures: which ones (item, version, file hash, the place's crop); it has no still
        prov["refs"] = run["ref_inputs"]
    prov["raw"] = video_file
    ts = run.get("tail_save") or {}
    tail = [f for f in (tail_files or []) if os.path.isfile(f)]
    tail = (int(ts["start_f"]), tail) if ts and tail and len(tail) == int(ts.get("frames") or 0) else None
    t = PR.add_take(root, p, run["target"]["id"], video_file, inputs=run.get("made_from"), seed=run.get("seed"),
                    latent_src=latent_file if latent_file and os.path.isfile(latent_file) else None, provenance=prov, carry=run.get("carry"), tail=tail)
    facts = clip_facts(video_file) if facts is None else facts
    if facts:
        t.update(facts)
    return t


# Why a take was rejected: one optional word, kept on the take and said on the next run card of the shot's clip.
# Additive (plan section 25, step 8): the first four are the words older projects carry, in their order; the rest are the
# lines of review mode's Look for list (scoresheet.LOOK) that the first four do not already say. The page's list is
# take_logic.js REASONS, the same words in the same order.
REASONS = {"face": "the face", "motion": "the motion", "cut": "the cut", "sound": "the sound",
           "shape": "morphing", "hands": "hands or lettering", "people": "extra people", "physics": "the physics", "sides": "swapped sides",
           "camera": "the camera move", "end": "the end frame", "feeling": "the feeling", "colour": "the colour"}
REASON_HELP = {"face": "A take at Final draws a face more cleanly than Preview, and a closer still gives the engine more of it.",
               "motion": "A new take gets a new seed. To change what moves, change the cut's words or its camera in Edit the shot.",
               "cut": "Where a cut lands is the engine's choice in each take: the take's check says where it landed.",
               "sound": "A new take gets new sound. What is heard is set by the shot's sound and its spoken lines.",
               "shape": "What changes shape is drawn again in each take, with a new seed: look at it first in the next one.",
               "hands": "Hands and writing are drawn again in each take, with a new seed: look at them first in the next one.",
               "people": "Who is in the shot is set by its still and the people it uses in Edit the shot. Anyone else came from the engine.",
               "physics": "Weight and contact are the engine's in each take. The cut's words can say what is touched and what follows.",
               "sides": "Who stands where is set by the still and by Blocking. A take that swaps them is the engine's: a new take gets a new seed.",
               "camera": "The move is set by the cut's camera in Edit the shot. Judge it on a take made at Final, not in two stages: the speed-up that Preview and the two stages use can add moves.",
               "end": "The cut's words can end on the settle, with the action finished, so the last frame is clean to cut on.",
               "feeling": "The feeling is in the cut's words for the pose, the distance and the hands. A new take keeps the same words.",
               "colour": "The colour comes from the film's look and the place's light. The scene's colour note is beside the colour match in the Cut."}


def take_action(p, shot_id, n, action, reason=None):
    """Keep a take or reject it. A reject can carry one reason (a key of REASONS): it is kept on the take as
    `reject_reason`. Rejecting a take again with another reason changes it, with "" takes it away, and with none
    leaves it as it was; keeping a take takes its reason away."""
    if action == "keep":
        sh = p["shots"][shot_id]
        t = PR.keep_take(p, shot_id, n)
        t.pop("reject_reason", None)
        _carry_trim(sh, t)
        return t
    if action == "reject":
        if reason is not None and (not isinstance(reason, str) or (reason and reason not in REASONS)):  # a list or a number is not a word: said, not a fault
            raise ValueError(f"The reason for rejecting a take is one of: {', '.join(REASONS)}.")
        t = PR.reject_take(p, shot_id, n)
        if reason == "":
            t.pop("reject_reason", None)
        elif reason:
            t["reject_reason"] = reason
        return t
    raise ValueError("keep or reject")


def _carry_trim(sh, now):
    """A rain take and its clean source are the same frames: a trim set on one stays when the other is kept. The take the trim
    names is looked up, not the take kept before: after a rejected rain take nothing is kept, and the trim must still come back."""
    tr = sh.get("trim")
    if not isinstance(tr, dict) or tr.get("take") == now["n"]:
        return
    was = next((x for x in sh["takes"] if x["n"] == tr.get("take")), None)
    if not was:
        return
    fam = lambda t: (CUT.rain_source(t) or {}).get("sha256") or t.get("sha256")
    if fam(was) == fam(now) and CUT._facts(was)["frames"] == CUT._facts(now)["frames"]:
        tr["take"] = now["n"]


def rejected_note(sh):
    """What the clip's run card says about the newest take, when it was rejected with a reason; "" otherwise."""
    t = max([x for x in sh.get("takes") or [] if not CUT.rain_source(x)], key=lambda x: x["n"], default=None)  # a rain take says nothing about the next clip
    r = (t or {}).get("reject_reason")
    if not t or t.get("status") != "rejected" or r not in REASONS:
        return ""
    return f"Take {t['n']} was rejected for {REASONS[r]}. {REASON_HELP[r]}"
