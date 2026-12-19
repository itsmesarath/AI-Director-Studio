"""One-shot Ideogram search. Compare complete opening-frame reviews, never approve a draft."""
import asyncio
import json
import time
from pathlib import Path
from . import project as P, sequence as SQ, shotruns as SR, still_review as R
from . import image_loop as IL, learning, runs, automatic_review as AR, continuity_review as MR

# Local vision selects the class of mistake. Only the saved direction and these
# film-specific constraints may enter the prompt, never text suggested by vision.
CUES={
    "camera":("Framing & angle","Set the crop and viewpoint first. Use the directed borders and viewing height even if the references are wider.",
              "Place the camera at the specified angle. Let the intended subject fill the directed field of view, cropping peripheral material at the edges."),
    "lighting":("Light & shadows","Unify the key direction, contact shadows and reflections under the directed light. Ignore the lighting of reference sheets.",
                "Establish the scene light before the figures. Give foreground and background the same weather, bounce light and shadow softness."),
    "blocking":("Screen position","Stage subjects in their named screen positions as seen by the viewer. Keep the assigned side through overlaps.",
                "Build the opening as distinct silhouettes at the specified positions, preserving the intended depth order and contact."),
    "scale":("Character scale","Preserve the directed relative heights. Place feet on the same perspective plane when standing together.",
             "Use the largest standing figure and the set architecture as scale guides. Preserve each person's build and limb proportions."),
    "background":("Environment","Reconstruct the location from its fixed landmarks. Preserve their order and relative spacing from this viewpoint.",
                  "Anchor the perspective to the location reference. Preserve the layout, surface materials and weather at the new camera distance."),
    "gaze":("Eyeline","Align the head and both pupils with the intended gaze target in the opening.",
            "Stage the line of sight toward the directed subject. Preserve the camera angle and eye height."),
    "prop":("Prop interaction","Assign the prop to the directed owner and hand. Keep its opening orientation and state, using the reference for construction.",
            "Trace the prop continuously from its grip to its far end. Preserve the opening contact points and occlusion order."),
    "hands":("Hands & contact","Respect the opening crop. Show only the directed gesture. Connect each visible hand to its own sleeve, with natural finger spacing.",
             "Frame the named detail tightly. Leave irrelevant hands outside the crop. Preserve required contact, wrist alignment and natural occlusion."),
    "costume":("Wardrobe","Follow each named person's own clothing reference for fabric, seams, fastenings and accessories.",
               "Preserve the garment silhouette, collar, cuffs and distinctive colours through changes of pose, light and wetness."),
    "state":("Opening state","Show the precise initial physical state of the named subject. Keep changes from later action out of the opening.",
             "Place the visible change on the directed surface only. Match its extent and material response to the opening."),
    "palette":("Palette","Carry the directed palette through foreground, background and reflected light while preserving local costume colours.",
               "Match the approved balance of warm and cool tones without recolouring identity features."),
    "texture":("Medium","Apply one consistent directed medium and surface texture across all reference elements.",
               "Unify edge treatment, grain and material rendering with the film's approved look."),
    "composition":("Visual focus","Establish one visual focal point on the opening action. Subordinate incidental background detail.",
                   "Use the directed negative space and foreground separation to guide attention to the opening subject."),
    "opening":("Story beat","Depict the first instant only. Preserve the scripted relationships and starting poses.",
               "Separate the opening pose from later motion. Stage the initial interaction before its outcome.")
}
CREATIVE={"creative_"+k:k for k in ("composition","lighting","opening","palette","texture")}
DETAIL={"costume":"costume","contact":"hands","scale":"scale","construction":"prop","opening state":"state"}


def checks(report):
    result=IL.findings(report)
    for category,field in (("anatomy","axis"),("state_checks","field")):
        for i,r in enumerate(report.get(category,[])):
            k="/".join([category,str(i),r.get("subject",""),r[field]])
            result[k]=r["result"]
    result["overall"]=report.get("result","manual")
    return result


def target(report):
    if (report.get("decision") in ("intentional","accepted") or report.get("reported_issue")
            or report.get("result")!="discrepancy" or report.get("visibility")!="visible"):
        return None
    if report.get("category") in DETAIL:
        return DETAIL[report["category"]]
    for k,value in checks(report).items():
        if value=="discrepancy" and (k in CUES or k in CREATIVE):
            return CREATIVE.get(k,k)
    return None


def better(old,new):
    a,b=old["checks"],new["checks"]
    if old["blocked"] or new["blocked"] or a.keys()!=b.keys():
        return False
    if any(v not in ("match","discrepancy","unclear") for v in [*a.values(),*b.values()]):
        return False
    if any((v=="match" and b[k]!="match") or (v!="discrepancy" and b[k]=="discrepancy") for k,v in a.items()):
        return False
    return any(v=="discrepancy" and b[k]=="match" for k,v in a.items())


def make_plan(loop,p,b,verify):
    sid,n=b["id"],b["n"]
    v=R.current(p,sid,n) if n else None
    if n and (not v or v["sha256"]!=b.get("sha256") or v.get("status")=="rejected"):
        raise P.Conflict("Select a current, non-rejected opening version.")
    if not n and (R.current(p,sid) or b.get("sha256")):
        raise P.Conflict("Choose the existing opening before optimizing.")
    generation=IL.generation(loop.root,p,sid,loop.runner,verify)
    model=loop.auto.reviewer()
    status=loop.auto.status(p,sid,n) if n else {}
    if v and verify:
        R.verify_inputs(loop.root,p,R.context(p,sid,model,n))
    report=status.get("report")
    axis=target(report or {})
    problems=status.get("problems") or []
    spatial=status.get("spatial") or []
    reason=("Check the current still and change one visible problem at a time." if n else
            "Generate a baseline from the approved references, then check it before any retry.")
    if problems or spatial:
        reason="Resolve reference or placement warnings before optimizing."
    elif report and not axis:
        reason="No actionable visible mismatch. Keep this version for review."
    fix=dict(category=axis,name=CUES[axis][0],change=CUES[axis][1]) if axis else None
    return dict(optimizer=True,model=model,available=bool(loop.auto.visual),generation=generation,refs=generation["refs"],
                problems=problems,spatial=spatial,report=report,fix=fix,reason=reason,state=status.get("state","new"),
                key=SQ.digest(["optimize",p["created"],sid,n,b.get("sha256"),model,generation,
                               status.get("key"),report,problems,spatial,learning.paused(p)]))


def instructions(p,sid,axis,index,model,n):
    context=R.context(p,sid,model,n)
    # Composition directions are authored by the Studio from the shot plan.
    expected=context["composition"].get(axis) or (context.get("creative") or {}).get("targets",{}).get(axis) or context["facts"]["opening"]
    if axis=="camera" and "Tight shoulder insert" in expected:
        cue=("Zoom into the shoulder seam and upper sleeve. Let the fabric extend beyond the bottom edge. Crop above the elbow and below the chin. " if not index else
             "Use the shoulder as the entire foreground. Place its seam through the centre. Show just the top of the sleeve and a narrow strip of background. ")
        return dict(axis=axis,variant=index,label="Shoulder framing",text=cue+context["facts"]["opening"][:320])
    return dict(axis=axis,variant=index,label=CUES[axis][0],
                text=CUES[axis][index+1]+" "+str(expected)[:460])


def signature(prov):
    order=(prov.get("evidence") or {}).get("order") or []
    if not order or not all(r.get("file_sha") for r in order):
        return None
    return SQ.digest(order)


def apply(job,trial):
    """Only invoked internally on a validated, automatically built caption."""
    from . import prompter
    base=job["ideogram_caption"]
    data=json.loads(base)["instruction_caption"]
    fingerprint=signature(job)
    if not fingerprint or trial["inputs"] and trial["inputs"]!=fingerprint:
        raise P.Conflict("Reference pixels or their order changed. Review the shot.")
    if trial["base"] and SQ.digest(base)!=trial["base"]:
        raise P.Conflict("The automatic caption changed. Review the film direction.")
    trial.update(inputs=fingerprint,base=SQ.digest(base))
    if trial["cues"] and len(trial["cues"])==1:
        trial["parent_caption"]=trial["base"]
    for cue in trial["cues"]:
        if cue["axis"] in ("lighting","texture","palette"):
            entry=data["style_change_instructions"][0]
        elif cue["axis"] in ("camera","composition"):
            data["high_level_instruction"]=cue["text"]+" "+data["high_level_instruction"]
            continue
        else:
            entry=data["content_change_instructions"][0]
        entry["desc"]=cue["text"]+" "+entry["desc"]
    rendered=json.dumps({"instruction_caption":data},ensure_ascii=False,separators=(",",":"))
    job["ideogram_caption"]=rendered
    job["evidence"]["caption_sha"]=prompter._sha(rendered)
    job["optimization"]=dict(trial,caption=SQ.digest(rendered))


def memory_path(loop,p,sid,model,generation):
    key=SQ.digest(["optimizer-1",p["created"],sid,model,generation["stamp"]])
    return Path(P.folder(loop.root,p["name"]))/"cache"/"ideogram_trials"/(key+".json")


def choose(axis,used,memory):
    scores=memory.get(axis,{})
    return next((k for k in sorted((0,1),key=lambda j:-scores.get(str(j),0)) if (axis,k) not in used),None)


def comparable(trial,old,row):
    return bool(trial["cues"] and old and old["inputs"]==trial["inputs"]==row["inputs"]
                and old["seed"]==row["seed"] and old["caption"] and old["caption"]==trial["parent_caption"]
                and not row["blocked"] and old["checks"].keys()==row["checks"].keys())


def observe(path,memory,trial,old,row):
    """Remember only same-input, same-seed tests against an exact baseline caption."""
    if not comparable(trial,old,row):
        return
    row["controlled"]=True
    cue=trial["cues"][-1]
    score=1 if row["improved"] else -1 if row["checks"]==old["checks"] or any(
        (x=="discrepancy" and old["checks"][k]!="discrepancy") or
        (x!="match" and old["checks"][k]=="match") for k,x in row["checks"].items()) else 0
    if score:
        # Replaying the same seed and caption is one observation, not new evidence.
        pair=SQ.digest([trial["inputs"],old["seed"],old["caption"],cue])
        seen=memory.setdefault("_seen",[])
        if pair in seen:
            return
        seen.append(pair)
        del seen[:-128]
        votes=memory.setdefault(cue["axis"],{})
        k=str(cue["variant"])
        votes[k]=max(-8,min(8,votes.get(k,0)+score))
        AR._write(path,memory)
        row["learned"]="helped" if score>0 else "no gain"


async def run(loop,job,first):
    name,sid=job["name"],job["id"]
    best=None
    seen=set()
    used=set()
    pending=None
    model=job["model"]
    def finish(message,state="review"):
        if best and not best["blocked"] and "manual" not in best["checks"].values():
            job["recommendation"]=dict(n=best["n"],sha256=best["sha256"],complete=state=="match",
                reason="Every reviewed detail passed." if state=="match" else
                       "No tested draft clearly improved the source." if best["n"]==job["source"] else
                       "Best checked draft without losing a confirmed match.")
        job.update(status=state,message=message,phase="",finished=time.time())
    async def inspect():
        card=await asyncio.to_thread(loop.plan,job,True)
        if card["model"]!=model:
            raise P.Conflict("The local reviewer changed.")
        return card
    try:
        p=P.load(loop.root,name)
        path=memory_path(loop,p,sid,model,first["generation"])
        paused=learning.paused(p)
        memory={} if paused else AR._read(path)
        seed=None
        while not job["stopping"]:
            job["phase"]="Checking v"+str(job["n"]) if job["n"] else "Checking reference images"
            loop._save(job)
            card=await inspect()
            if not job["attempts"] and first["key"]!=card["key"] and (first["report"] or first["generation"]!=card["generation"]):
                raise P.Conflict("The source review changed.")
            if job["n"] and not card["report"] and not job["stopping"]:
                await asyncio.wrap_future(loop.auto.enqueue(name,sid,job["n"],force=True))
                card=await inspect()
            if job["stopping"]:
                break
            if card["problems"] or card["spatial"]:
                return finish("Check the linked designs or placement before continuing.")
            axis=None
            if job["n"]:
                report=card["report"]
                if not report:
                    return finish("The local check did not finish. Inspect this draft manually.")
                p=P.load(loop.root,name)
                MR.guard(p,job)
                v=R.current(p,sid,job["n"])
                prov=v.get("provenance") or {}
                caption=prov.get("ideogram_caption")
                row=dict(n=v["n"],sha256=v["sha256"],observation=report["observation"],result=report["result"],
                         checks=checks(report),blocked=False,inputs=signature(prov),seed=prov.get("seed"),
                         caption=SQ.digest(caption) if caption else None,axis=target(report))
                if pending:
                    row["tested"]=pending["cues"][-1] if pending["cues"] else None
                    row["parent"]=pending["parent"]
                job["history"].append(row)
                if v["sha256"] in seen:
                    row["blocked"]=True
                    return finish("The image repeated. No more drafts were queued.")
                seen.add(v["sha256"])
                if best is not None:
                    row["improved"]=better(best,row)
                    row["controlled"]=comparable(pending,best,row)
                    row["lost"]=[k for k,x in best["checks"].items() if x=="match" and row["checks"].get(k)!="match"]
                    row["gained"]=[k for k,x in best["checks"].items() if x!="match" and row["checks"].get(k)=="match"]
                    if not paused:
                        observe(path,memory,pending,best,row)
                if best is None or row.get("improved"):
                    best=row
                    job["best"]=row["n"]
                    if pending:
                        job["kept"]=pending["cues"]
                        used.clear()
                        used.update((c["axis"],c["variant"]) for c in job["kept"])
                    elif prov.get("optimization") and prov["optimization"].get("caption")==row["caption"]:
                        # Reopening an optimized shot should not retry the same correction.
                        used.update((c["axis"],c["variant"]) for c in prov["optimization"]["cues"])
                if all(value=="match" for value in best["checks"].values()):
                    return finish("All reviewed details match. Compare before approval.","match")
                axis=best["axis"]
                if not axis:
                    return finish("No confirmed, actionable discrepancy remains. Inspect any uncertain details.")
                if seed is None and type(best["seed"]) is int and 0<=best["seed"]<=runs.SEED_MAX:
                    seed=best["seed"]
            if job["attempts"]>=job["limit"]:
                return finish("Draft budget reached. Compare the checked versions.")
            if seed is None:
                seed=runs.seed_for({})
            job["seed"]=seed
            cues=list(job.get("kept",[]))
            if axis:
                index=choose(axis,used,memory)
                if index is None:
                    return finish("Both prompt variants were tested. Inspect the remaining issue.")
                used.add((axis,index))
                cues.append(instructions(p,sid,axis,index,model,best["n"]))
            pending=dict(parent=best["n"] if best else None,base=job.get("base"),inputs=job.get("inputs"),
                         parent_caption=best["caption"] if best else None,cues=cues,session=job["token"])
            job["phase"]="Preparing "+(cues[-1]["label"] if cues else "baseline")
            loop._save(job)
            async def guard():
                check=await inspect()
                if job["stopping"] or check["key"]!=card["key"] or any(runs.making(loop.root,name).values()):
                    raise P.Conflict("The shot, queue or review changed before rendering.")
                if job["attempts"]>=job["limit"]:
                    raise ValueError("Draft budget reached.")
                job["attempts"]+=1
                job["phase"]="Rendering draft "+str(job["attempts"])
                loop._save(job)
            req=dict(name=name,created=job["created"],rev=job["rev"],id=sid,seed=seed,
                     engine="ideogram_46_dev",require_inputs=True,confirm=loop.runner.confirm)
            record=await SR.start_still(loop.root,name,loop.runner,req,before_start=guard,optimization=pending)
            job.update(inputs=pending["inputs"],base=pending["base"])
            if best:
                best.setdefault("runs",[]).append(record["id"])
            loop._save(job)
            n=await loop._collect(job,record)
            p=P.load(loop.root,name)
            job["rev"]+=1
            MR.guard(p,job)
            v=R.current(p,sid,n)
            if not v or (v.get("provenance") or {}).get("id")!=record["id"]:
                raise P.Conflict("Check the returned draft in Runs.")
            job.update(n=n,sha256=v["sha256"])
        finish("Stopped. Completed drafts remain in the shot.","stopped")
    except Exception as exc:
        finish("Stopped before the next draft." if job["stopping"] else str(exc),"stopped" if job["stopping"] else "review")
    finally:
        loop._save(job)
