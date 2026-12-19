"""One local production pass. Each accepted asset is a project checkpoint."""
import asyncio
import copy
import time

from . import cut as CUT, film_qc, links as LK, project as P, runs as RUNS
from . import still_review as SR, visual_refs as VR, continuity_review as CR
from . import adaptive_qc as adaptive
from . import visual_repair as repair
from . import take_selection as selection
from . import generation_strategy as strategy
from . import production_resources as resources
from . import art_direction


def prepare(p, rows):
    """Offer only current, generated drafts. Never substitute for an existing approval."""
    for r in rows:
        kind,sid=r["kind"],r["id"]
        if r["state"]!="draft" or kind not in ("still","clip"):
            continue
        sh=p["shots"][sid]
        if kind=="still":
            versions=sh["still"]["versions"]
            v=versions[-1] if versions else None
            if not v or P.render_only(v) or sh["still"].get("approved") or v.get("source")!="studio":
                continue
        else:
            drafts=[t for t in sh["takes"] if t.get("status")=="draft" and not P.render_only(t)]
            if len(drafts)>1 and sh.get("kept") is None:
                pool=selection.candidates(p,sid)
                if len(pool)>=2:
                    r["pool"]=pool
            if len(drafts)!=1 or sh.get("kept") is not None:
                continue
            v=drafts[0]
            if not selection.eligible(p,sid,v):
                continue
        if v.get("status")!="draft" or not v.get("inputs") or not v.get("sha256"):
            continue
        trial=copy.deepcopy(p)
        if kind=="still":
            P.approve_still(trial,sid,v["n"])
            state=LK.still_state(trial,sid)
        else:
            P.keep_take(trial,sid,v["n"])
            state=LK.clip_state(trial,sid)
        if state["state"]=="approved" and state.get("ready"):
            r["candidate"]=v["n"]
    if rows:
        rows.append(dict(kind="scan",id="Film",state="missing",title="Verify final picture and sound"))
    return rows


def configure(p,rows,b):
    ranking=b.get("select_takes") is True
    if b.get("adaptive_generation") is True and not ranking:
        raise ValueError("Adaptive generation requires intelligent take selection.")
    if ranking and (b.get("visual") is not True or b.get("adaptive",True) is not True):
        raise ValueError("Intelligent take selection requires Local AI review and Adaptive QC.")
    if b.get("use_drafts") is True and b.get("visual") is not True:
        raise ValueError("Local AI review is required to select draft versions.")
    for r in prepare(p,rows):
        if (r.get("candidate") or (ranking and r.get("pool"))) and b.get("use_drafts") is True:
            r["state"]="missing"
        if r["state"] not in ("approved","missing"):
            raise ValueError(f"Review {r['id']} in the Studio before producing the film.")
    return rows


async def opening(service,p,sid,n,visual):
    from .production import border_warning
    v=SR.current(p,sid,n)
    path=await asyncio.to_thread(VR.verified,service.root,p["name"],v)
    notes=await asyncio.to_thread(border_warning,path)
    auto=getattr(service.runner,"still_reviews",None)
    if not visual and not (auto and auto.enabled(p)):
        return notes,bool(notes)
    model=service.reviewer()
    c=SR.context(p,sid,model,n)
    await asyncio.to_thread(SR.verify_inputs,service.root,p,c)
    if not c["refs"] or c["problems"]:
        return notes+(c["problems"] or ["No approved references for comparison."]),False
    if auto:
        task=auto.enqueue(p["name"],sid,n,force=visual)
        if task:
            await asyncio.wrap_future(task)
        check=await asyncio.to_thread(auto.status,p,sid,n)
        report=check.get("report")
        if not report or check.get("spatial") or check.get("problems"):
            return notes+[check.get("warning") or check.get("message") or "Review this opening."],False
    else:
        body=dict(name=p["name"],id=sid,n=n,created=p["created"],rev=p["rev"],key=c["key"],model=model)
        report=(await asyncio.to_thread(SR.inspect,service.root,body,service.visual,model,service.runner))["report"]
    await asyncio.to_thread(SR.verify_inputs,service.root,p,c)
    if service.reviewer()!=model:
        raise P.Conflict("The local reviewer changed. Check this shot again.")
    if report.get("decision")=="repair":
        return notes+["A repair is pending for this opening."],False
    if report.get("decision") not in ("accepted","intentional") and report.get("result")!="match":
        notes.append(report.get("observation") or "Check the opening frame.")
        if report.get("correction"):
            notes.append(report["correction"])
        # Creative issues require a scoped edit or a human decision, never a blind redraw.
        return notes,report.get("result")=="discrepancy" and report.get("category")!="creative" and not report.get("precision_reframe")
    return notes,bool(notes)


def clip(service,p,sid,n,job):
    from .production import review
    take=next(t for t in p["shots"][sid]["takes"] if t["n"]==n)
    VR.verified(service.root,p["name"],take)
    if job.get("adaptive"):
        model=service.reviewer() if job["visual"] else None
        result=adaptive.review(service.root,p,sid,take,service.visual if job["visual"] else None,
                               job["motion_review"],service.runner)
        if job["visual"] and model!=service.reviewer():
            raise P.Conflict("The local reviewer changed. Check this shot again.")
        return result
    notes=review(service.root,p["name"],sid,n,service.visual if job["visual"] else None)
    if job["motion_review"]:
        result=CR.motion(service.root,p,sid,take)
        notes.extend(f"{m['reason']} at {m['frame']/CUT.FPS:.2f} s" for m in result["marks"]
                     if not m["reason"].startswith("Near-still"))
    return notes


async def run(service,name,job):
    root=service.root
    def guard(p):
        if (p["created"],p["rev"])!=(job["created"],job["rev"]):
            raise P.Conflict("The film changed. Review production before resuming.")
    def current():
        p=P.load(root,name)
        guard(p)
        return p
    def save(fn):
        def write(p):
            guard(p)
            fn(p)
        RUNS.change(root,name,write)
        job["rev"]+=1
    def checkpoint():
        service._checkpoint(name,job)
    def pause(message):
        job.update(status="review",message=message)
    row=None
    waiting=[]
    pending=[]
    schedule=resources.Schedule(service,job)
    try:
        job["status"]="running"
        adaptive_generation=job.get("adaptive_generation") is True
        memory=await asyncio.to_thread(strategy.recent,root,current()) if adaptive_generation else None
        for row in job["rows"]:
            if job["stopping"]:
                break
            kind,sid=row["kind"],row["id"]
            if waiting and kind not in ("still","library"):
                pause("Review opening frames before animation · "+", ".join(waiting))
                return
            if pending:
                if kind=="check" and sid in pending:
                    continue
                if kind=="export" or kind=="clip" and (
                        LK.opens_on_prev(current(),sid) or CUT.carry_plan(current(),sid)):
                    pause("Review takes before continuing · "+", ".join(pending))
                    return
            if row["state"]=="approved":
                # The look can change after a still is approved. Verify it before
                # spending time on motion, without editing the approval itself.
                if kind=="still" and job["visual"]:
                    p=current()
                    if art_direction.approved(p):
                        n=p["shots"][sid]["still"]["approved"]
                        row.update(state="running",phase="Checking the approved look",n=n,started=time.time())
                        checkpoint()
                        await schedule.before(row,"vision",checkpoint,current)
                        notes,_=await opening(service,p,sid,n,True)
                        current()
                        row.update(state="review" if notes else "approved",notes=notes)
                        if notes:
                            waiting.append(sid)
                        checkpoint()
                continue
            p=current()
            row.update(state="running",started=time.time(),notes=[])
            checkpoint()
            if kind in ("export","scan","check"):
                stage="vision" if kind=="check" and job["visual"] else "cpu"
                await schedule.before(row,stage,checkpoint,current)
            if kind=="export":
                edl=CUT.edit_list(p)
                if edl["missing"] or len(edl["clips"])!=len(P.film_order(p)) or any(
                        LK.clip_state(p,k)["state"]!="approved" for k in P.film_order(p)):
                    raise ValueError("The cut is incomplete or changed. Review the Board.")
                sizes=CUT.film_sizes(p)
                result=await asyncio.to_thread(CUT.export_film,root,name,size=sizes[0] if sizes else None,
                                               expected_rev=p["rev"],captions=job["captions"])
                result["recorded_rev"]=p["rev"]+1
                save(lambda q:CUT.record_export(q,result))
                job["export"]=result
            elif kind=="scan":
                body=dict(name=name,created=p["created"],rev=p["rev"],op="scan",file=job["export"]["file"])
                report=(await asyncio.to_thread(film_qc.run,root,body))["report"]
                current()
                marks=[m for m in report["marks"] if m["key"] not in report.get("done",[])]
                job["scan"]=dict(frames=report["frames"],findings=len(marks),verified=report["verification"]["ok"])
                row["notes"]=[m["text"] for m in marks[:6]]
                if not job["scan"]["verified"] or not report["frames"] or any(m["level"]<=2 for m in marks):
                    row["state"]="review"
                    pause("Export saved. Review the flagged moments in Film QC.")
                    return
            elif kind=="check":
                take=CUT.kept(p,sid)
                row["phase"]="Checking kept take"
                result=await asyncio.to_thread(clip,service,p,sid,take["n"],job)
                row["advisories"]=result.notes+result.advice if isinstance(result,adaptive.Decision) else result
                if isinstance(result,adaptive.Decision):
                    row["details"]=result.details
                current()
            else:
                auto=getattr(service.runner,"still_reviews",None)
                if kind=="clip" and auto:
                    warning=await asyncio.to_thread(auto.before_clip,p,sid)
                    if warning:
                        row.update(state="review",notes=[warning])
                        pause(warning)
                        return
                candidate=row.get("candidate")
                selecting=kind=="clip" and job.get("select_takes") and (not candidate or adaptive_generation)
                pool=row.get("pool") or []
                if selecting:
                    if candidate:
                        pool=[candidate]
                    attempts=len(pool) or 2
                    model=service.reviewer()
                    row.update(assessed=[],selection_model=model)
                    reviews={}
                else:
                    attempts=2 if job["retry"] and not candidate and kind in ("still","clip") else 1
                for attempt in range(attempts):
                    p=current()
                    if job["stopping"]:
                        break
                    row.update(phase="Rendering another version" if attempt else row["title"],percent=None)
                    if selecting:
                        if model!=service.reviewer():
                            raise P.Conflict("The reviewer changed. Compare again.")
                        candidate=pool[attempt] if pool else None
                        row["phase"]=("Reading draft" if pool else "Rendering option")+f" {attempt+1} of {attempts}"
                        if adaptive_generation and not pool:
                            row["phase"]=("Rendering first take" if not attempt else
                                          "Repairing a view" if row.get("repair") else "Rendering a fresh take")
                    checkpoint()
                    if not candidate:
                        await schedule.before(row,"render",checkpoint,current)
                        if selecting and model!=service.reviewer():
                            raise P.Conflict("The reviewer changed. Compare again.")
                    n=candidate or await service._render(name,p,row,job)
                    row.update(n=n,phase="Checking "+kind,percent=None)
                    checkpoint()
                    arrived=current()
                    if job["stopping"]:
                        break
                    if kind in ("clip","still"):
                        await schedule.before(row,"vision" if job["visual"] else "cpu",checkpoint,current)
                    fix=row.get("repair")
                    if fix and fix["model"]!=service.reviewer():
                        raise P.Conflict("The reviewer changed. Inspect the new draft before continuing.")
                    if fix and kind=="clip":
                        row.update(phase="Preserving the other views",replacement=n)
                        checkpoint()
                        combined=await asyncio.to_thread(repair.combine,root,arrived,sid,fix,n)
                        if combined is None:
                            row["notes"]=["The new take missed the required cut or was too short. Both drafts are available."]
                            row["repair_status"]="review"
                            if row.get("strategy"):
                                row["strategy"]["passed"]=False
                            n=fix["source"]
                            row["n"]=n
                            break
                        n=combined
                        row.update(n=n,phase="Rechecking repaired view")
                        job["rev"]+=1
                        arrived=current()
                        checkpoint()
                        if job["stopping"]:
                            break
                    if kind=="still":
                        concerns=[]
                        notes,retryable=await opening(service,arrived,sid,n,job["visual"])
                        if job.get("adaptive") and job["visual"] and not job["stopping"]:
                            from . import visual_verify as VV
                            model=service.reviewer()
                            row["phase"]="Verifying opening details"
                            checkpoint()
                            windows=[(0,1,(arrived["shots"][sid].get("cuts") or [{}])[0])]
                            row["details"],concerns=await asyncio.to_thread(VV.automatic,root,arrived,sid,
                                SR.current(arrived,sid,n),service.runner,service.visual,windows,still=True,flagged=bool(notes))
                            if model!=service.reviewer():
                                raise P.Conflict("The local reviewer changed. Check this shot again.")
                            if concerns or (notes and row["details"]):
                                notes=notes+concerns
                                retryable=False
                    elif kind=="clip":
                        if selecting:
                            take=next(t for t in arrived["shots"][sid]["takes"] if t["n"]==n)
                            if not selection.eligible(arrived,sid,take):
                                raise P.Conflict("The candidate is no longer current. Review this shot.")
                            row["phase"]=f"Comparing take {n} · {attempt+1} of {attempts}"
                            checkpoint()
                            entry,result=await asyncio.to_thread(selection.inspect,root,arrived,sid,take,service.runner,
                                                                 service.ranking_visual or service.visual)
                            if model!=service.reviewer():
                                raise P.Conflict("The reviewer changed. Compare again.")
                        else:
                            result=await asyncio.to_thread(clip,service,arrived,sid,n,job)
                        if isinstance(result,adaptive.Decision):
                            notes,retryable=result.notes,result.retryable
                            row.update(advisories=result.advice,retryable=retryable,details=result.details)
                        else:
                            notes,retryable=result,True
                    else:
                        v=next(v for v in arrived["library"][sid]["versions"] if v["n"]==n)
                        await asyncio.to_thread(VR.verified,root,name,v)
                        notes,retryable=[],False
                    current()
                    row["notes"]=notes
                    if fix and kind=="clip":
                        checked=next((c for c in row.get("details",[]) if c["view"]==fix["view"] and c["label"]==fix["label"]),None)
                        if not checked or not checked["matches"] or checked["flags"]:
                            if not notes:
                                notes.append("The replacement detail was not verified. Inspect the draft.")
                    if fix and kind=="still" and fix.get("reason") not in ("creative","portrait") and not notes and not any(
                            c.get("matches") and c.get("finding")=="consistent" and
                            (c.get("item")==fix["item"] or (fix["reason"]=="contact" and c["label"]=="hand"))
                            for c in row.get("details",[])):
                        notes.append("The corrected detail could not be verified. Inspect the draft.")
                    if fix:
                        row["repair_status"]="review" if notes else "passed"
                    if selecting:
                        entry.update(notes=list(notes),passed=entry["passed"] and not notes,run=row.get("run"),order=attempt)
                        row["assessed"].append(entry)
                        reviews[n]=result
                        if adaptive_generation and not pool and not job["stopping"]:
                            if attempt==0:
                                choice,proposal=strategy.choose(arrived,sid,take,entry,result,job,model,memory)
                                row["strategy"]=choice
                                if choice["action"] in ("accept","hold"):
                                    # Finish via the normal ranking, hash and approval guards.
                                    attempts=1
                                    break
                                if proposal:
                                    row["repair"]=dict(proposal,model=model)
                                checkpoint()
                                continue
                            row["strategy"]["passed"]=entry["passed"]
                        if attempt+1<attempts and not job["stopping"]:
                            if not pool and job.get("repair_visual") and notes:
                                proposal=repair.clip_fix(arrived,sid,take,result)
                                if proposal:
                                    row["repair"]=dict(proposal,model=model)
                            checkpoint()
                            continue
                        break
                    if (job.get("repair_visual") and notes and attempt+1<attempts and not job["stopping"]):
                        proposal=None
                        if kind=="still":
                            proposal=await asyncio.to_thread(repair.still_fix,service,arrived,sid,n,row.get("details",[]))
                            if proposal and proposal.get("reason") in ("creative","portrait") and concerns:
                                proposal=None
                        elif kind=="clip" and isinstance(result,adaptive.Decision):
                            take=next(t for t in arrived["shots"][sid]["takes"] if t["n"]==n)
                            proposal=repair.clip_fix(arrived,sid,take,result)
                        if proposal:
                            row["repair"]=dict(proposal,model=service.reviewer())
                            retryable=True
                    if not notes or not retryable or job["stopping"]:
                        break
                    if attempt+1<attempts:
                        row["retry"]=dict(n=n,notes=notes,run=row.get("run"),advisories=row.get("advisories",[]),
                                          details=row.get("details",[]))
                        checkpoint()
                if job["stopping"]:
                    row["state"]="draft" if row.get("n") else "missing"
                    break
                if selecting and len(row["assessed"])==attempts:
                    ranking=selection.rank(row["assessed"])
                    row["assessed"]=ranking["takes"]
                    best=row["assessed"][0]
                    n=best["n"]
                    chosen=reviews[n]
                    row.update(n=n,notes=best["notes"],advisories=best["advice"],details=chosen.details,
                               retryable=False,run=best.get("run"))
                    if ranking["winner"] is not None:
                        await asyncio.to_thread(selection.verify_candidate,root,current(),sid,best)
                        if job["stopping"]:
                            row.update(state="draft",selected=None)
                            break
                        if service.reviewer()!=model:
                            raise P.Conflict("The reviewer changed. Compare again.")
                    elif not row["notes"]:
                        row["notes"]=["No take cleared review."]
                if row["notes"]:
                    row["state"]="review"
                    if adaptive_generation:
                        strategy.remember(memory,row)
                    if kind=="still":
                        waiting.append(sid)
                        continue
                    if kind=="clip" and job.get("batch_review"):
                        pending.append(sid)
                        checkpoint()
                        continue
                    pause(f"Check {sid} take {n} before resuming.")
                    return
                approve={"library":P.approve,"still":P.approve_still,"clip":P.keep_take}[kind]
                save(lambda q:approve(q,sid,n))
                if kind=="clip":
                    if selecting:
                        row["selected"]=n
                    next(r for r in job["rows"] if r["kind"]=="check" and r["id"]==sid)["state"]="approved"
            row["state"]="approved"
            if adaptive_generation:
                strategy.remember(memory,row)
            checkpoint()
        if job.get("scan"):
            job.update(status="done",message="Film exported and checked.")
        else:
            job.update(status="paused",message="Paused. Completed work is saved.")
    except resources.Pause as exc:
        if row and row.get("state")=="running":
            row["state"]="draft" if row.get("n") else "missing"
        job.update(status="paused",message=str(exc))
    except Exception as exc:
        if row and row.get("state")=="running":
            row["state"]="failed"
        job.update(status="failed",message=str(exc)[:600] or "Production stopped. Check Runs.")
    finally:
        schedule.close()
        checkpoint()
