"""Bounded refinement against one locked opening, original mask and correction."""
import asyncio
import copy
import logging
import re
import time
from PIL import Image, ImageChops, ImageStat

from . import project as P, still_review as R, spatial_edit as E, visual_refs as VR
from . import shotruns as SR, shot_optimizer as O, continuity_review as MR, runs
from . import spatial_memory as M


def luminance(image,mask):
    return ImageStat.Stat(image.convert("L"),mask).mean[0]


def intensity(opening):
    """A small initial stain should be lighter than a solid placement swatch."""
    if re.search(r"\b(?:beginning|starting|begins|starts|just started) to (?:darken|dampen|soak|get wet)|\b(?:slightly|barely|lightly) (?:wet|damp|darkened)\b",opening,re.I):
        return "subtle"
    if re.search(r"\b(?:drenched|saturated|soaked through|soaking wet)\b",opening,re.I):
        return "soaked"
    return "normal"


def measure(source,draft,spec,level="normal",original=None):
    """Compare every draft with the clean crop. Never use a previous attempt as the target."""
    base=E.canvas(source,spec)
    with Image.open(draft) as im:
        result=im.convert("RGB")
    if result.size!=base.size:
        raise ValueError("The reviewed canvas size changed.")
    area=M.area(spec,base.size)
    diff=ImageChops.difference(result,base)
    diff.paste((0,0,0),(0,0,*base.size),area)
    if diff.getbbox():
        raise ValueError("Protected pixels changed. Check the draft manually.")
    metrics=dict(protected=True,locked_pixels=area.histogram()[0],editable_pixels=area.histogram()[255])
    zones=spec.get("zones",[])
    if "memory" in spec:
        metrics["region"]=spec["region_name"]
        zones=[spec["remembered"]["frame"]["zones"][spec["memory"]["index"]]]
    for i,zone in enumerate(zones):
        if zone.get("role")!="fabric":
            continue
        band=ImageChops.multiply(E.director_mark.region(zone["points"],base.size)[0],area)
        if band.histogram()[255]<max(48,base.width*base.height*.0005):
            continue
        clean=luminance(original if original is not None else base,band)
        if original is not None:
            metrics["anchor"]=round(luminance(base,band),1)
        guide=Image.new("RGB",(1,1),zone["color"]).convert("L").getpixel((0,0))
        if clean-guide<18:
            continue
        value=luminance(result,band)
        # A contrast heuristic, not evidence of water on its own.
        ratio=(clean-value)/(clean-guide)
        low,high={"subtle":(.24,.95),"normal":(.38,1.22),"soaked":(.72,1.7)}[level]
        metrics.update(zone=i,base=round(clean,1),target=guide,actual=round(value,1),level=level,
                       ratio=round(ratio,3),tone="light" if ratio<low else "dark" if ratio>high else "within")
        break
    return metrics


def verdict(report,metrics):
    checks=O.checks(report)
    checks.setdefault("reported","unclear")
    checks["guide"]="discrepancy" if report.get("guide_warning") else "match"
    if "tone" in metrics:
        checks["fabric contrast"]="match" if metrics["tone"]=="within" else "discrepancy"
    if report.get("visibility")!="visible" and checks["overall"]=="match":
        checks["overall"]="unclear"
    return checks


def fault(report,metrics):
    if report.get("guide_warning"):
        return "texture"
    if metrics.get("tone") in ("dark","light"):
        return metrics["tone"]
    checks=O.checks(report)
    for axis in ("camera","prop","hands","lighting","blocking","scale","background","gaze"):
        if checks.get(axis)=="discrepancy":
            return axis
    if checks.get("reported")=="discrepancy":
        return "correction"
    if report.get("visibility")=="visible" and report.get("result")=="discrepancy":
        return O.DETAIL.get(report.get("category"),"correction")
    return None


def tint(zone,factor):
    rgb=Image.new("RGB",(1,1),zone["color"]).getpixel((0,0))
    zone["color"]="#"+"".join(f"{min(255,round(c*factor)):02x}" for c in rgb)


def adjust(guide,axis,metrics,previous,tones=None):
    """Only vetted edits. The reviewer cannot send arbitrary commands to the renderer."""
    changed=copy.deepcopy(guide)
    zones=changed.get("zones",[])
    if axis in ("dark","light"):
        if "memory" in guide:
            pct=guide.get("wash",0)
            step=min(.28,max(.10,abs(metrics["ratio"]-.65)*.4))
            changed["wash"]=round(min(.9,pct+step) if axis=="dark" else max(0,pct-step),3)
            if axis=="dark":
                return changed,"Lighten the saved seam","Use a faint translucent rain stain. Preserve pale fabric grain and tiny bright drops."
            return changed,"Deepen the saved seam","Deepen the watercolor along the damp seam without widening the stain."
        zone=zones[metrics["zone"]]
        dark=axis=="dark"
        if tones is not None:
            # On overshoot interpolate the two actual guide colors. Don't intensify
            # the instruction as well, which can destabilize the surrounding wash.
            rgb=Image.new("RGB",(1,1),zone["color"]).getpixel((0,0))
            tones[axis]=rgb
            other=tones.get("light" if dark else "dark")
            if other and other!=rgb:
                zone["color"]="#"+"".join(f"{(c+d+1)//2:02x}" for c,d in zip(rgb,other))
                return changed,"Balance the wet patch",""
        target={"subtle":.65,"normal":.82,"soaked":1.1}[metrics["level"]]
        strength=min(.22,max(.09,abs(metrics["ratio"]-target)*.24))
        tint(zone,1+strength if dark else 1-strength)
        cue=("Keep the original pale fabric visible through a translucent damp wash. Let the weave show. "
             "Keep just a few bright beads on a softly feathered seam." if dark else
             "Strengthen the visible damp patch along the seam. Darken the cloth fibers with an irregular wet edge and small sparkling drops.")
        label="Soften the wet patch" if dark else "Deepen the wet patch"
    elif axis=="texture":
        for z in zones:
            tint(z,.93)
        cue="Resolve every flat color into the source medium. Carry the original grain, light and surface variation through the entire marked area."
        label="Restore surface texture"
    elif axis=="prop" and any(z.get("role")=="canopy" for z in zones):
        canopy=next(z for z in zones if z.get("role")=="canopy")
        canopy["points"]=[[x,min(1,y*1.12)] for x,y in canopy["points"]]
        cue="Trace one continuous umbrella rim along the indicated arc, with its supporting rib ending at the tip."
        label="Clarify the canopy edge"
    elif axis in O.CUES:
        label,first,second=O.CUES[axis]
        cue=second if previous else first
    else:
        label="Clarify the correction"
        cue=("Concentrate the requested change on the marked detail. Keep its silhouette, material and surrounding light continuous."
             if not previous else "Make the requested difference clearly visible at the original scale, preserving all other relationships.")
    return changed,label,cue


def prefer(a,b):
    # Only replace an earlier draft if no passed check is lost and no new failure appears.
    if a is None:
        return True
    x,y=a["checks"],b["checks"]
    if x.keys()!=y.keys() or any((x[k]=="match" and y[k]!="match") or
                                  (x[k]!="discrepancy" and y[k]=="discrepancy") for k in x):
        return False
    return any(x[k]!="match" and y[k]=="match" for k in x)


async def run(loop,job,first):
    name,sid=job["name"],job["id"]
    root=loop.root
    best=None
    seen={job["source_sha"]}
    used={}
    tones={}
    guide=job["guide"]
    adaptive=first["fix"].get("adaptation")
    strength=1.
    cue=""
    label=first["fix"]["name"] if "cross" in guide else "Initial spatial guide"
    if adaptive:
        from . import adaptive_depth as A
        label=first["fix"]["name"]
        prior=verdict(first["report"],{}) if first.get("report") else {}
    if "memory" in guide:
        label="Edit only · "+first["fix"]["guide"]["region_name"]
    seed=runs.seed_for(job)
    job["render_seed"]=seed
    source=dict(job,n=job["source"],sha256=job["source_sha"])
    job["history"].append(dict(n=job["source"],sha256=job["source_sha"],result="source",
                               observation="Original opening · crop and boundary locked."))
    if adaptive:
        job["history"][0].update(measured=adaptive,checks=prior,observation=first["fix"]["summary"])

    def finish(message,state="review"):
        job.update(status=state,message=message,phase="",finished=time.time())
        if state=="match" and best:
            job["recommendation"]=dict(n=best["n"],sha256=best["sha256"],complete=True,
                                       reason="The correction, opening and spatial checks passed.")

    def current():
        p=P.load(root,name)
        MR.guard(p,job)
        if loop.auto.reviewer()!=job["model"]:
            raise P.Conflict("The local reviewer changed.")
        return p

    async def guard():
        current()
        card=await asyncio.to_thread(loop.plan,dict(source,rev=job["rev"]),True)
        if card["key"]!=first["key"] or card["refs"]!=first["refs"]:
            raise P.Conflict("Source, references or review changed. Reopen refinement.")
        if job["stopping"] or job["attempts"]>=job["limit"] or any(runs.making(root,name).values()):
            raise P.Conflict("Stopped before the next render. Check the queue.")

    try:
        job["phase"]="Checking source"
        loop._save(job)
        p=current()
        parent=R.current(p,sid,job["source"])
        path=VR.verified(root,name,parent)
        spec=first["fix"]["guide"]
        original=await asyncio.to_thread(M.baseline,root,p,sid,spec)
        level=intensity(p["shots"][sid].get("opens") or "")
        while not job["stopping"]:
            await guard()
            async def before_start():
                await guard()
                job.update(attempts=job["attempts"]+1,phase="Rendering · "+label)
                loop._save(job)
            instruction=(cue+" "+job["change"]).strip()+" Keep all unrelated details and identities unchanged."
            req=dict(name=name,id=sid,created=job["created"],rev=job["rev"],n=parent["n"],
                     sha256=parent["sha256"],confirm=loop.runner.confirm,change=instruction,
                     refs=[job["reference"]] if job["reference"] else [],detail_refs=True,seed=seed)
            target=dict(category="feedback",subject=job["reference"] or "frame",expected=job["change"],
                        source=parent["n"],refinement=job["token"])
            record=await SR.revise_still(root,name,loop.runner,req,before_start=before_start,
                                         quality_target=target,guide=guide,**({"adaptive_strength":strength} if adaptive else {}))
            n=await loop._collect(job,record)
            job["rev"]+=1
            p=current()
            draft=R.current(p,sid,n)
            if not draft or (draft.get("provenance") or {}).get("id")!=record["id"]:
                raise P.Conflict("The returned version does not match the refinement.")
            job.update(n=n,sha256=draft["sha256"],phase="Reviewing v"+str(n))
            row=dict(n=n,sha256=draft["sha256"],run=record["id"],label=label,cue=cue,anchor=parent["n"],
                     result="manual",observation="Awaiting review.")
            job["history"].append(row)
            loop._save(job)
            if job["stopping"]:
                break
            if draft["sha256"] in seen:
                return finish("Repeated image. No more drafts were queued.")
            seen.add(draft["sha256"])
            metrics=await asyncio.to_thread(measure,path,VR.verified(root,name,draft),spec,level,original)
            row["metrics"]=metrics
            if adaptive:
                data=draft["provenance"]["revision"]["adaptive_correction"]
                readings=await asyncio.to_thread(A.compare_file,VR.verified(root,name,draft),data)
                row.update(measured=readings,progress=A.progress(adaptive,readings),strength=strength)
                if guide.get("evidence"):
                    from . import visual_critic
                    try:
                        card,_,_=await asyncio.to_thread(visual_critic.rank,root,p,sid,job["source"])
                        score=next((x for x in card["rows"] if x["n"]==n),None)
                        row["critic"]=dict(pick=card["pick"],flags=score["flags"] if score else ["Unverified comparison."])
                    except (ValueError,OSError,P.Conflict,KeyError,TypeError):
                        row["critic"]=dict(pick=None,flags=["Unable to verify this repair against its source."])
                loop._save(job)
            if job["stopping"]:
                break
            await asyncio.wrap_future(loop.auto.enqueue(name,sid,n,force=True))
            p=current()
            status=loop.auto.status(p,sid,n)
            report=status.get("report")
            if job["stopping"]:
                break
            if not report or status.get("problems") or status.get("spatial") or report.get("decision"):
                return finish("Local review is missing, blocked or already decided. Check this draft manually.")
            R.verify_inputs(root,p,R.context(p,sid,job["model"],n))
            checked=report.get("reported_issue") or {}
            if checked.get("expected")!=job["change"]:
                return finish("The review did not verify this correction.")
            checks=verdict(report,metrics)
            for axis in job.get("held_checks",[]):
                if checks.get(axis)=="match":
                    checks[axis]="unclear"
            issue=fault(report,metrics)
            passed=all(value=="match" for value in checks.values())
            observation=report.get("guide_warning") or (checked.get("evidence") if checked["result"]!="match" else report["observation"])
            row.update(checks=checks,observation=observation,issue=issue,
                       result="match" if passed else "discrepancy" if issue else "unclear")
            if adaptive:
                row["lost"]=A.lost_checks(prior,checks)
                critic=row.get("critic")
                if critic and (critic["flags"] or critic["pick"]!=n):
                    if passed:
                        row["result"]="unclear"
                    reason=" ".join(critic["flags"]) or "Another version ranked higher or the repair missed a target."
                    return finish(f"{reason} Compare repairs in the Director with “Visual critic {sid}”.")
                if row["lost"] or row["progress"]=="regressed":
                    row["result"]="discrepancy"
                    if row["lost"] and row["progress"]=="within":
                        if guide.get("evidence"):
                            return finish("Measurements are within range. Review the visual concerns before choosing a version.")
                        if guide.get("fit"):
                            return finish("Cuff measurements are within range. Review the visual concerns before choosing a version.")
                        return finish("Tone is within range. Review the checks that lost confirmation before choosing a version.")
                    return finish("Keep the previous version. A measurement or review check regressed.")
                if row["progress"]=="within":
                    if passed and prior and prior.keys()==checks.keys():
                        best=row
                        job["best"]=n
                        return finish("Measured regions and local checks passed. Compare before approval.","match")
                    row["result"]="unclear"
                    return finish("Within measurement tolerance. Check the remaining visual concerns manually.")
                row["result"]="unclear"
                if job["attempts"]>=job["limit"]:
                    return finish("Correction limit reached. Compare the measured regions.")
                if any(a["within"]!=b["within"] for a,b in zip(adaptive,readings)):
                    return finish("A region reached its target. Keep it locked and review the other region.")
                strength=A.retry_strength(adaptive,readings)
                if abs(strength-1)<.05:
                    return finish("No reliable direction for another correction.")
                label="Reduce the correction" if strength<1 else "Strengthen the correction"
                cue=("Use a gentler tonal adjustment." if strength<1 else "Bring the local tone closer to the guide.")
                row["next"]=label
                prior=checks
                job["phase"]="Adjusting 3D correction"
                loop._save(job)
                continue
            if prefer(best,row):
                best=row
                job["best"]=n
            if passed:
                if best is not row:
                    return finish("Review coverage changed. Compare the versions manually.")
                return finish("All reviewed details passed. Compare before approval.","match")
            if not issue:
                if job.get("held_checks"):
                    return finish("Review the locked frame · "+", ".join(job["held_checks"])+". The fabric edit cannot resolve these checks.")
                return finish("The remaining details are uncertain. Inspect the draft before another edit.")
            if ("memory" in guide and not M.can_address(spec,issue)) or ("cross" in guide and issue!="correction"):
                return finish("The remaining concern may be outside the saved region. Review the locks before continuing.")
            if job["attempts"]>=job["limit"]:
                return finish("Draft budget reached. Review the unresolved checks.")
            if used.get(issue,0)>=2:
                return finish("Two corrections left the same issue unresolved.")
            if issue not in ("light","dark"):
                tones.clear()
            if (issue in ("dark","light") and "memory" not in guide and metrics.get("zone") is not None
                    and checks.get("guide")=="match"):
                # Narrow once. Further attempts always use this same verified render.
                # A disputed prop is held still while correcting fabric, never silently passed.
                job["held_checks"]=[k for k in ("prop","camera","background","lighting","blocking","scale")
                                    if checks.get(k)=="discrepancy"]
                parent=draft
                path=VR.verified(root,name,parent)
                guide=M.select(parent,metrics["zone"],"soften" if issue=="dark" else "")
                spec=E.validate(guide,parent)
                original=await asyncio.to_thread(M.baseline,root,p,sid,spec)
                label=f"Lock v{n} · edit wet fabric only"
                cue=("Soften the wet patch. Show the first translucent hint of rain with tiny bright water beads."
                     if issue=="dark" else "Deepen the rain stain only along the seam. Preserve the fabric weave.")
            else:
                guide,label,cue=adjust(guide,issue,metrics,used.get(issue,0),tones)
            used[issue]=used.get(issue,0)+1
            E.validate(guide,parent)
            row["next"]=label
            job["phase"]="Adjusting guide · "+label
            loop._save(job)
        finish("Stopped. Completed drafts remain in the shot.","stopped")
    except Exception as exc:
        logging.info("Refinement paused for %s",sid,exc_info=True)
        finish("Stopped before the next step." if job["stopping"] else str(exc),"stopped" if job["stopping"] else "review")
    finally:
        loop._save(job)
