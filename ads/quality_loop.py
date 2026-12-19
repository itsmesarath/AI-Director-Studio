"""Bounded local visual checks and non-destructive still corrections."""
import asyncio
import copy
import logging
import time
import uuid
from pathlib import Path

from . import project as P, runs, shotruns as SR, still_review as R
from . import sequence as SQ, continuity_review as MR, automatic_review as AR, image_loop as IL

LOG = logging.getLogger(__name__)
SUPPORTED = {"costume", "construction", "opening state", "contact"}


def matched(report):
    # Category describes what was checked, including when that feature agreed.
    return (report.get("result")=="match" and report.get("visibility")=="visible"
            and report.get("category")!="unresolved" and report.get("decision")!="repair")


def proposal(p, sid, status):
    """Only one visible, attributable defect, using a reference seen by the reviewer."""
    report = status.get("report") or {}
    if report.get("decision") in ("accepted", "intentional"):
        return None, "The review was resolved by the director."
    if status.get("problems") or status.get("spatial"):
        return None, "Check the linked designs or spatial measurements before editing."
    if not report:
        return None, status.get("message") or "Check this frame against its approved references."
    if matched(report):
        return None, "The reviewer found a match. Inspect the result before approval."
    if report.get("category")=="creative":
        return None, "Review the opening against the approved treatment. Use the smart image loop for a single lighting, palette or texture correction."
    if report.get("category") == "composition":
        return None, "Review the composition checks. Prepare an edit for a visible mismatch or check the still manually."
    if (report.get("result") != "discrepancy" or report.get("visibility") != "visible"
            or report.get("category") not in SUPPORTED or not report.get("expected")
            or not report.get("correction")):
        return None, "Check the finding manually. No precise visual correction is available."
    iid = report.get("subject")
    ref = next((r for r in report.get("inputs", []) if r.get("id") == iid), None)
    item = p["library"].get(iid)
    if not ref or not item or item.get("kind") not in ("person", "object") or not SQ.approved(item):
        return None, "Choose the affected character or prop manually."
    if iid not in SQ.BL.frame_items(p, sid):
        return None, "Verify that the subject belongs in the opening."
    if report.get("category") == "costume" and item["kind"] != "person":
        return None, "Confirm which character owns this garment."
    focus = report.get("focus") or {}
    if focus and focus.get("item") != iid:
        return None, "The detected detail and reviewed subject disagree."
    change = report["correction"].strip()
    if not change:
        return None, "Review this correction manually."
    label = item["name"]
    text = (f"Correct only {label}. {change.rstrip('.')}. Preserve all other subjects, "
            "their positions, scale, lighting and the camera framing.")
    if report["category"] == "opening state":
        text += " Use the design only for its materials and construction. Follow the directed opening state."
    return dict(item=iid, name=label, category=report["category"], change=text,
                detail=bool(ref.get("detail")), file=SQ.approved(item)["file"]), ""


class QualityLoop:
    def __init__(self, root, runner, automatic, every=2):
        self.root, self.runner, self.auto = root, runner, automatic
        self.every = every
        self.task = None
        self.job = None

    def busy(self, name):
        return bool(self.job and self.job["name"] == name and self.job["status"] == "running")

    def _path(self, name):
        return Path(P.folder(self.root, name)) / "cache" / "quality_loop.json"

    def status(self, name, created):
        p = P.load(self.root, name)
        if p["created"] != created:
            raise P.Conflict("Reopen the current film.")
        if self.job and self.job["name"] == name and self.job["created"] == created:
            return copy.deepcopy(self.job)
        saved = AR._read(self._path(name))
        if saved.get("created") != created or saved.get("name") != name:
            return None
        if saved.get("status") == "running":
            saved.update(status="stopped", message="Studio restarted. Check Runs for any draft in progress.")
        return saved

    def _save(self, job):
        p = P.load(self.root, job["name"])
        if p["created"] == job["created"]:
            AR._write(self._path(job["name"]), job)

    def plan(self, b, verify=False):
        p = P.load(self.root, b["name"])
        MR.guard(p, b)
        sid, n = b["id"], b["n"]
        mode = b.get("strategy","edit")
        if mode not in ("edit","smart","generate","feedback","optimize","refine") or sid not in p["shots"] or type(n) is not int:
            raise ValueError("Choose an existing frame.")
        if mode=="optimize":
            from . import shot_optimizer
            return shot_optimizer.make_plan(self,p,b,verify)
        if n==0 and mode=="generate":
            if R.current(p,sid) or b.get("sha256"):
                raise P.Conflict("An opening already exists. Review it before generating.")
            generation=IL.generation(self.root,p,sid,self.runner,verify)
            model=self.auto.reviewer()
            return dict(key=SQ.digest([mode,model,generation["stamp"]]),state="new",model=model,
                        available=bool(self.auto.visual),report=None,fix=None,problems=[],spatial=[],
                        refs=generation["refs"],generation=generation,reason="Generate and review the first opening.")
        v = R.current(p, sid, n)
        if not v or v["sha256"] != b.get("sha256"):
            raise P.Conflict("The frame changed. Reopen quality review.")
        status = self.auto.status(p, sid, n)
        report = status["report"]
        fix, reason = proposal(p, sid, status)
        context = R.context(p, sid, status["model"], n)
        if verify:
            R.verify_inputs(self.root, p, context)
        refs=[dict(id=r["id"],name=r["name"],n=r["n"],file=r["file"],detail=r.get("crop"),
                   sha=SQ.approved(p["library"][r["id"]])["sha256"]) for r in context["refs"]]
        generation=None
        if mode in ("feedback","refine"):
            change=b.get("change")
            ref=b.get("reference")
            if not isinstance(change,str) or not 1<=len(change.strip())<=700:
                raise ValueError("Describe one visible correction.")
            if ref not in [""]+[x["id"] for x in refs]:
                raise ValueError("Select a current approved reference for the correction.")
            if v.get("status")=="rejected":
                raise ValueError("Select a current source.")
            fix=dict(item=ref or "frame",name="Your correction",category="feedback",detail=False,
                     method="edit",change=change.strip())
            if "guide" in b:
                from . import spatial_edit
                fix.update(guide=spatial_edit.validate(b["guide"],v),name="Spatial edit",detail=True)
                depth=None
                if "adaptive" in b["guide"]:
                    from . import adaptive_depth as A, spatial_memory as M
                    if mode!="refine" or ref:
                        raise ValueError("Review this correction on the original 3D draft.")
                    card=A.bind(self.root,p,sid,v,b["guide"])
                    if card["change"]!=change or (report or {}).get("decision"):
                        raise ValueError("The draft review changed. Reopen adaptive correction.")
                    fix["guide"]["adaptive_mask"]=card["mask"]
                    M.area(fix["guide"],(960,960))
                    fix.update(name="Adaptive 3D correction",adaptation=card["before"],summary=card["summary"])
                    if "evidence" in b["guide"]:
                        fix.update(name="Evidence-guided repair",evidence=True)
                    if "sequence" in card:
                        fix.update(name="Sequence color match",sequence=card["sequence"])
                    if "character" in b["guide"]:
                        fix.update(name="Character regions",checks=card["checks"])
                    if "fit" in b["guide"]:
                        fix.update(name="Garment fit",checks=card["checks"])
                if "depth_key" in b["guide"]:
                    from . import depth_regeneration as D
                    if mode!="refine" or ref:
                        raise ValueError("Review the measured 3D edit first.")
                    depth=D.bind(self.root,p,sid,v,b["guide"])
                    fix.update(name="3D shoulder insert",depth=depth["depth"])
                if "cross" in b["guide"]:
                    from . import cross_shot as X, spatial_memory as M
                    if mode!="refine" or ref:
                        raise ValueError("Confirm the matched detail as the only supporting reference.")
                    record,earlier=X.resolve(self.root,p,sid,v,b["guide"],verify)
                    design=record["stamp"]
                    missing=design["name"]+" · Missing"
                    if (X.restores(record,earlier,v) and status["problems"].count(missing)==1 and
                        any(e["item"]==design["item"] and e["status"]=="Missing" for e in context["evidence"])):
                        status=dict(status,problems=[x for x in status["problems"] if x!=missing])
                        fix["restore"]=design["name"]+" · restore the missing design link from "+design["source"]+" on this draft."
                    fix["guide"]["match_mask"]=depth["mask"] if depth else record["mask"]
                    M.area(fix["guide"],(960,960))
                    fix["name"]="Match "+record["stamp"]["query"]+" from "+record["stamp"]["source"]
            if mode=="refine":
                if not fix.get("guide",{}).get("points"):
                    raise ValueError("Draw or plan an edit boundary before refining.")
                fix.update(refine=True,seed=runs.seed_given(b.get("seed")))
                reason="Resolve reference or placement warnings before refining."
        elif mode!="edit" and not (status["problems"] or status.get("spatial")):
            if mode=="generate":
                fix=dict(method="generate",item="frame",name="Alternative opening",category="alternative",
                         change="Generate a fresh draft from the shot direction and compare both versions.")
            elif not fix:
                fix=IL.correction(report or {},refs)
            if fix and fix.get("method")=="generate":
                try:
                    generation=IL.generation(self.root,p,sid,self.runner,verify)
                except ValueError as exc:
                    if mode=="generate":
                        raise
                    fix,reason=None,str(exc)
        key = SQ.digest([mode,status["key"], status.get("spatial_key"), status["problems"], report, fix,generation])
        sources=[]
        if mode=="edit":
            from . import cross_shot as X
            sources=X.choices(p,sid)
        return dict(key=key, state=status["state"], model=status["model"], available=status["available"],cross_sources=sources,
                    report=report, fix=fix, reason=reason, problems=status["problems"], spatial=status.get("spatial", []),refs=refs,
                    generation=generation)

    def stop(self, b):
        if not self.busy(b["name"]) or self.job["token"] != b.get("token") or self.job["created"] != b["created"]:
            raise P.Conflict("This quality loop is no longer active.")
        self.job["stopping"] = True
        return dict(job=copy.deepcopy(self.job))

    async def start(self, b):
        limit = b.get("limit")
        retry_feedback=b.get("strategy")=="feedback" and limit==2
        confirmation="RECHECK_DRAFT" if retry_feedback else "DRAFT" if limit else "CHECK"
        if b.get("strategy")=="refine":
            if isinstance(b.get("guide"),dict) and "evidence" in b["guide"] and limit!=1:
                raise ValueError("Review one evidence-guided draft at a time.")
            if isinstance(b.get("guide"),dict) and "adaptive" in b["guide"] and limit not in (1,2):
                raise ValueError("Choose one or two adaptive passes.")
            if isinstance(b.get("guide"),dict) and "depth_key" in b["guide"] and limit!=1:
                raise ValueError("Review one depth-guided draft before changing the guide.")
            if type(limit) is not int or not 1<=limit<=4 or b.get("confirm")!="REFINE_"+str(limit):
                raise ValueError("Confirm a refinement budget of one to four drafts.")
        elif "guide" in b:
            if (b.get("strategy")!="feedback" or type(limit) is not int or limit!=1
                    or b.get("confirm")!="SPATIAL_DRAFT"):
                raise ValueError("Confirm one spatial edit from the crop preview.")
        elif b.get("strategy")=="optimize":
            if type(limit) is not int or not 1<=limit<=4 or b.get("confirm")!="OPTIMIZE_"+str(limit):
                raise ValueError("Confirm a budget of one to four Ideogram drafts.")
        elif type(limit) is not int or limit not in (0, 1, 2) or b.get("confirm") != confirmation:
            raise ValueError("Choose a local check or authorize up to two draft edits.")
        if self.task and not self.task.done():
            raise ValueError("Another visual quality loop is active.")
        name = b["name"]
        plan = await asyncio.to_thread(self.plan, b, True)
        if b.get("strategy")=="feedback" and not limit:
            raise ValueError("Confirm a correction draft.")
        if b.get("strategy")=="generate" and (not limit or not plan["generation"]):
            raise ValueError("Review references and choose a draft limit before generating.")
        if plan["key"] != b.get("key"):
            raise P.Conflict("The review changed. Check the latest finding first.")
        if not plan["available"]:
            raise ValueError("Local vision is unavailable. Check Ollama in Settings.")
        if not plan["refs"]:
            raise ValueError("Approve a linked design before checking this frame.")
        if limit and b.get("strategy")!="feedback" and (plan["problems"] or plan["spatial"]):
            raise ValueError(plan["reason"])
        if limit and plan["report"] and not plan["fix"] and b.get("strategy")!="optimize":
            raise ValueError(plan["reason"])
        min_refs=1 if b.get("strategy")=="optimize" or ("guide" in b and not b.get("reference")) else 2
        if (b.get("guide") or {}).get("cross"):
            min_refs=2
        if limit and not any(e["id"]=="ideogram_46_dev" and e.get("usable") and int(e.get("max_refs") or 0)>=min_refs
                             for e in await asyncio.to_thread(self.runner.engines)):
            if min_refs==1:
                raise ValueError("Enable Ideogram 4.6 Dev with reference image support first.")
            raise ValueError("Ideogram 4.6 Dev needs two image inputs for this edit.")
        if self.task and not self.task.done():
            raise ValueError("Another visual quality loop is active.")
        MR.guard(P.load(self.root,name),b)
        if any(runs.making(self.root,name).values()):
            raise ValueError("Wait for the render queue to finish.")
        job = dict(name=name, created=b["created"], id=b["id"], n=b["n"], sha256=b["sha256"],
                   token=uuid.uuid4().hex, rev=b["rev"], limit=limit, attempts=0,
                   model=plan["model"], strategy=b.get("strategy","edit"), source=b["n"],status="running",
                   phase="Checking frame", stopping=False, recommendation=None,
                   message="", history=[], started=time.time())
        if job["strategy"] in ("feedback","refine"):
            job.update(change=b["change"],reference=b["reference"])
            if job["strategy"]=="refine":
                job.update(seed=plan["fix"]["seed"],source_sha=b["sha256"])
            if "guide" in b:
                job["guide"]=copy.deepcopy(b["guide"])
        self._save(job)
        self.job = job
        self.task = asyncio.create_task(self._run(job,plan))
        return dict(job=copy.deepcopy(job))

    async def _collect(self, job, run):
        deadline = time.monotonic()+3600
        while time.monotonic()<deadline:
            await asyncio.sleep(self.every)
            data = await asyncio.to_thread(runs.sync,self.root,job["name"],self.runner)
            rec = next((r for r in data["runs"] if r["id"]==run["id"]),None)
            if not rec:
                raise ValueError("The edit is missing from Runs.")
            if rec["status"] in ("running","queued"):
                continue
            if rec["status"]!="done" or not rec.get("result"):
                raise ValueError(rec.get("error") or "The edit did not return a draft.")
            return rec["result"]["n"]
        raise ValueError("Timed out waiting for the edit. Check Runs before retrying.")

    async def _run(self, job, first):
        if job["strategy"]=="refine":
            from . import refinement
            return await refinement.run(self,job,first)
        if job["strategy"]=="optimize":
            from . import shot_optimizer
            return await shot_optimizer.run(self,job,first)
        name,sid = job["name"],job["id"]
        seen = {job["sha256"]}
        issue = None
        def finish(status,message):
            if job.get("change"):
                job["recommendation"]=(dict(n=job["n"],sha256=job["sha256"],complete=True,
                                            reason="Your correction and the opening passed local checks.")
                                       if status=="match" else None)
            else:
                job["recommendation"]=IL.recommend(job["history"])
            job.update(status=status,message=message,phase="",finished=time.time())
        async def inspect():
            check = await asyncio.to_thread(self.plan,job,True)
            if check["model"]!=job["model"]:
                raise P.Conflict("The visual reviewer changed. Check the new result manually.")
            return check
        try:
            while not job["stopping"]:
                job["phase"]="Checking v"+str(job["n"]) if job["n"] else "Checking references"
                self._save(job)
                plan=await inspect()
                feedback=job["strategy"]=="feedback"
                if not job["attempts"] and first["key"]!=plan["key"] and (first["report"] or first.get("generation") or feedback):
                    raise P.Conflict("The source review changed.")
                if job["n"] and not feedback and not plan["report"] and not job["stopping"]:
                    task = self.auto.enqueue(name,sid,job["n"],force=True)
                    await asyncio.wrap_future(task)
                    plan=await inspect()
                if job["stopping"]:
                    break
                report=plan["report"] or {}
                fix=plan["fix"]
                if job["n"]:
                    row=dict(n=job["n"],sha256=job["sha256"],result=report.get("result","manual"),
                             observation=report.get("observation") or plan["reason"],fix=fix,
                             checks=IL.findings(report),blocked=bool(plan["problems"] or plan["spatial"]))
                    if feedback:
                        row.update(result="reported",observation=job["change"],checks={"reported":"discrepancy"})
                    if not feedback and report.get("reported_issue"):
                        row.update(observation="Your correction · "+report["reported_issue"]["evidence"])
                    job["history"].append(row)
                    if not report and not feedback:
                        return finish("review",plan["reason"])
                    if job.get("change") and not feedback:
                        checked=report.get("reported_issue") or {}
                        ok=checked.get("result")=="match" and matched(report) and not row["blocked"]
                        job["checked_change"]=checked
                        if ok:
                            return finish("match","The correction and opening passed local checks. Compare before approval.")
                        if not (job["attempts"]<job["limit"] and checked.get("result")=="discrepancy"
                                and checked.get("expected")==job["change"].strip()
                                and report.get("opening_result")=="match" and report.get("visibility")=="visible"
                                and not row["blocked"] and not report.get("decision")
                                and (not job["reference"] or any(r["id"]==job["reference"] for r in plan["refs"]))):
                            return finish("review","Review the correction and remaining checks. The original is unchanged.")
                        # The same requested change is still visibly wrong. Do not let a
                        # model's suggested edit replace the filmmaker's instruction.
                        feedback=True
                        fix=dict(item=job["reference"] or "frame",name="Retry your correction",category="feedback",
                                 method="edit",detail=False,change=job["change"].strip())
                        row["fix"]=fix
                if not fix and job["n"]:
                    ok=matched(report) and not (plan["problems"] or plan["spatial"])
                    return finish("match" if ok else "review",plan["reason"])
                if job["attempts"]>=job["limit"]:
                    return finish("review","Correction prepared. Review the finding." if not job["limit"]
                                  else "Draft limit reached. Compare the versions before continuing.")
                pair=(fix["item"],fix["category"]) if fix and job["strategy"]!="generate" else None
                if issue and issue!=pair:
                    return finish("review","The finding changed. Review it before another edit.")
                issue=pair
                job["phase"]="Preparing draft "+str(job["attempts"]+1)
                self._save(job)
                async def before_start():
                    current=await inspect()
                    if current["key"]!=plan["key"] or job["stopping"]:
                        raise P.Conflict("The comparison changed or the loop was stopped.")
                    if any(runs.making(self.root,name).values()):
                        raise ValueError("Another render started. Check Runs.")
                    job["attempts"]+=1
                    job["phase"]="Rendering draft "+str(job["attempts"])
                    self._save(job)
                req=dict(name=name,created=job["created"],rev=job["rev"],id=sid,n=job["n"],
                         sha256=job["sha256"],confirm=self.runner.confirm)
                if plan.get("generation"):
                    req.update(engine="ideogram_46_dev",require_inputs=True)
                    run=await SR.start_still(self.root,name,self.runner,req,before_start=before_start)
                else:
                    req.update(change=fix["change"],refs=[] if fix["item"]=="frame" else [fix["item"]],
                               detail_refs=fix["detail"])
                    target=None
                    if feedback:
                        target=dict(category="feedback",expected=fix["change"],subject=fix["item"],source=job["n"])
                        if job["attempts"]:
                            req["change"]="Replace the incorrect detail in the current draft. The required visible result is: "+fix["change"]
                        req["change"]+=" Keep all unrelated details and identities unchanged."
                    elif report["category"] not in ("composition","creative"):
                        target=dict(subject=fix["item"],category=fix["category"],region=report["region"],
                                    expected=report["expected"],source=job["n"],review=report["key"])
                    run=await SR.revise_still(self.root,name,self.runner,req,before_start=before_start,quality_target=target,
                                              **({"guide":job["guide"]} if feedback and "guide" in job else {}),
                                              **({"portrait_crop":fix["crop"]} if fix.get("crop") else {}))
                if job["n"]:
                    row["run"]=run["id"]
                if job["strategy"] in ("generate","feedback"):
                    job["strategy"]="smart"
                self._save(job)
                new=await self._collect(job,run)
                p=P.load(self.root,name)
                job["rev"]+=1
                MR.guard(p,job)
                v=R.current(p,sid,new)
                if not v or (v.get("provenance") or {}).get("id")!=run["id"]:
                    raise P.Conflict("The returned version does not match this edit.")
                job.update(n=new,sha256=v["sha256"])
                if job["stopping"]:
                    break
                if v["sha256"] in seen:
                    return finish("review","The draft repeated an earlier frame. Check it manually.")
                seen.add(v["sha256"])
            finish("stopped","Stopped. Any completed drafts are available for review.")
        except Exception as e:
            LOG.warning("Visual quality loop paused for %s",sid,exc_info=True)
            from .agent_recovery import diagnose
            advice=diagnose(e)
            message=str(e)+(" "+advice if advice else "")
            finish("stopped" if job["stopping"] else "review","Stopped before another draft." if job["stopping"] else message)
        finally:
            self._save(job)
