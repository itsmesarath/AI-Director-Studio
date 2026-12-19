"""Queue local, version-bound checks for freshly collected stills. No approval or rendering here."""
import json
import logging
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import project as P, still_review as R, visual_refs as VR, sequence as SQ, vision26 as VI
from . import continuity_review as MR, links, rainrun

LOG = logging.getLogger(__name__)


def overlap(a,b):
    x,y,w,h=a
    u,v,r,s=b
    area=max(0,min(x+w,u+r)-max(x,u))*max(0,min(y+h,v+s)-max(y,v))
    return area/(w*h+r*s-area) if area else 0


def candidate(rows):
    """Require independent spatial support. An image search alone always returns a best guess."""
    pairs=[]
    for a in rows:
        if a["source"]!="grounding" or a["score"]<.4:
            continue
        for b in rows:
            if b["source"]=="reference" or (b["source"]=="owl" and b["score"]>=.12):
                iou=overlap(a["box"],b["box"])
                if iou>=.5:
                    pairs.append((iou*a["score"],a,b))
    if not pairs:
        return None
    _,a,b=max(pairs,key=lambda row:row[0])
    # Don't label one person's clothes as another's when two subjects are equally plausible.
    if any(overlap(a["box"],other["box"])<.2 and other["score"]>=a["score"]*.85 for _,other,_ in pairs):
        return None
    return dict(box=a["box"],sources=[a["source"],b["source"]])


def detail(root,p,c,runner,placement=None):
    """One high-risk detail per frame. Full-frame comparison always runs independently."""
    if not hasattr(runner,"lane_dir"):
        return None
    sid=c["facts"]["id"]
    from . import spatial
    pair=spatial.ordered_pair(spatial.plan(p,sid))
    choices={r["id"]:r for r in VI.reference_choices(p,sid) if not r["changed"]}
    refs=[r for r in c["refs"] if r["id"] in choices]
    target=next((r for r in refs if r.get("role") in ("shoulder","footwear","hands")),None)
    if not target:
        target=next((r for r in refs if r["kind"]=="object" and choices[r["id"]]["state"]),None)
    if not target and not pair:
        return None
    paths,_=VI.inventory()
    if not {"owl","grounding"}.issubset(paths):
        return None
    iid=target["id"] if target else None
    choice=choices.get(iid)
    query=choice["query"] if choice else "person"
    file=VR.verified(root,p["name"],c["v"])
    ref=SQ.approved(p["library"][iid]) if iid else None
    with tempfile.TemporaryDirectory(prefix="studio_focus_") as work:
        source=VR.reference_image(root,p["name"],dict(ref,detail=choice["crop"],region=choice["region"]),work) if ref else None
        labels=[query,"person"] if pair and query!="person" else [query]
        job=dict(action="detect",models=paths,files=[file],reference=source,indices=[None],query=labels)
        detections=VI.invoke(job,runner)["detections"]
        if pair and placement is not None:
            placement.update(spatial.suggest(pair,detections))
        found=candidate([r for r in detections if r["label"]==query]) if target else None
    if found:
        return dict(found,item=iid,query=query,image=VI.preview(file,640,found["box"]))


def attention(status):
    if status.get("spatial"):
        return "Review the saved spatial measurements."
    report=status.get("report") or {}
    if report.get("decision") in ("accepted","intentional"):
        return ""
    if status["state"] in ("queued","waiting","locating","comparing"):
        return "Opening check in progress."
    if status["state"] in ("manual","changed"):
        return status["message"]
    if not report and status.get("creative") and status.get("enabled"):
        return "Check this opening against the approved look before animation."
    if report.get("category")=="creative" and report.get("result")!="match":
        return "Creative supervision · "+report["observation"][:200]
    if report.get("decision")=="repair" or report.get("result")=="discrepancy":
        return "Review the suggested repair before making the clip."
    if report.get("result")=="unclear":
        return "The opening check was inconclusive."
    if report and status["problems"]:
        return "Check the opening references."
    return ""


def _write(dest,data):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent,mode="w",encoding="utf-8",delete=False) as tmp:
        json.dump(data,tmp)
    os.replace(tmp.name,dest)


def _read(path):
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}


class Automatic:
    def __init__(self,root,runner,visual,reviewer):
        self.root,self.runner,self.visual,self.reviewer=root,runner,visual,reviewer
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="studio-still-review")
        self.lock=threading.RLock()
        self.pending={}

    def folder(self,p):
        return Path(P.folder(self.root,p["name"]))/"cache"/"automatic"

    def enabled(self,p):
        settings=_read(self.folder(p)/"settings.json")
        return settings.get("created")!=p["created"] or settings.get("enabled") is not False

    def configure(self,b):
        if type(b.get("enabled")) is not bool:
            raise ValueError("Choose whether to check new stills.")
        with P.locked(self.root,b["name"]):
            p=P.load(self.root,b["name"])
            MR.guard(p,b)
            _write(self.folder(p)/"settings.json",dict(created=p["created"],enabled=b["enabled"]))
        return dict(enabled=b["enabled"])

    def _identity(self,p,sid,n):
        v=R.current(p,sid,n)
        if not v:
            raise ValueError("This still version is unavailable.")
        return SQ.digest([p["name"],p["created"],sid,n,v["sha256"]])

    def status(self,p,sid,n):
        state=self._status(p,sid,n)
        from . import spatial
        folder=Path(P.folder(self.root,p["name"]))/"cache"/"spatial"
        if folder.is_dir():
            saved=spatial.read(spatial.storage(self.root,p,sid,R.current(p,sid,n),spatial.plan(p,sid)))
            if saved.get("findings"):
                state.update(spatial=saved["findings"],spatial_key=saved["key"])
        warning=attention(state)
        if warning:
            report=state.get("report") or {}
            state.update(warning=warning,ack=SQ.digest([state["key"],warning,report.get("checked"),report.get("decision"),state.get("spatial_key")]))
        return state

    def before_clip(self,p,sid,ack=None):
        if not links.still_needed(p,sid):
            return ""
        n=p["shots"][sid]["still"].get("approved")
        if n is None:
            return ""
        status=self.status(p,sid,n)
        if status.get("warning") and status["ack"]!=ack:
            return sid+" · "+status["warning"]+" Open the clip panel to review this version."
        return ""

    def _status(self,p,sid,n):
        model=self.reviewer()
        c=R.context(p,sid,model,n)
        token=self._identity(p,sid,n)
        report=R.read(self.root,p,c)
        result=dict(enabled=self.enabled(p),available=bool(self.visual),model=model,key=c["key"],creative=bool(c.get("creative")),
                    n=n,sha=c["v"]["sha256"],problems=c["problems"],report=report)
        if report:
            return dict(result,state="complete")
        with self.lock:
            if token in self.pending:
                return dict(result,state=self.pending[token]["phase"])
        marker=_read(self.folder(p)/(token+".json"))
        if marker and marker.get("key")!=c["key"]:
            return dict(result,state="changed",message="Direction, model or references changed. Check this version again.")
        if marker:
            return dict(result,state="manual",message=marker.get("message") or "This check was interrupted. Retry when ready.")
        return dict(result,state="idle")

    def get(self,q):
        p=P.load(self.root,q["name"])
        sid,n=q["id"],int(q["n"])
        if p["created"]!=q.get("created") or sid not in p["shots"]:
            raise P.Conflict("Reopen the current shot.")
        if n==0:
            return dict(enabled=self.enabled(p),available=bool(self.visual),n=0)
        return self.status(p,sid,n)

    def enqueue(self,name,sid,n,force=False):
        p=P.load(self.root,name)
        if not force and not self.enabled(p):
            return None
        token=self._identity(p,sid,n)
        with self.lock:
            if token in self.pending:
                return self.pending[token]["task"]
            entry=dict(phase="queued")
            self.pending[token]=entry
            task=self.pool.submit(self._work,name,sid,n,token,entry,force)
            entry["task"]=task
            def done(_):
                with self.lock:
                    self.pending.pop(token,None)
            task.add_done_callback(done)
            return task

    def retry(self,b):
        p=P.load(self.root,b["name"])
        MR.guard(p,b)
        c=R.context(p,b["id"],self.reviewer(),b["n"])
        if c["key"]!=b.get("key"):
            raise P.Conflict("The comparison changed. Reopen this version.")
        self.enqueue(p["name"],b["id"],b["n"],True)
        return dict(queued=True)

    def _work(self,name,sid,n,token,entry,force):
        path=None
        key=None
        def manual(message):
            if path:
                with P.locked(self.root,name):
                    current=P.load(self.root,name)
                    if self._identity(current,sid,n)==token:
                        _write(path,dict(key=key,message=message))
            return message
        try:
            p=P.load(self.root,name)
            if self._identity(p,sid,n)!=token or (not force and not self.enabled(p)):
                return "This automatic check was cancelled."
            model=self.reviewer()
            c=R.context(p,sid,model,n)
            key=c["key"]
            if R.read(self.root,p,c):
                return
            path=self.folder(p)/(token+".json")
            manual("")
            if not self.visual:
                return manual("Local vision unavailable. Check this still manually.")
            if not c["refs"]:
                return manual("No approved design to compare. Check the linked references.")
            # Rendering and explicit user reviews have priority.
            deadline=time.monotonic()+180
            while True:
                entry["phase"]="waiting"
                if not hasattr(self.runner,"rain_gate") or not rainrun._rendering(self.runner):
                    if R.LOCK.acquire(timeout=.5):
                        break
                if time.monotonic()>=deadline:
                    return manual("The GPU is busy. Retry when rendering finishes.")
                time.sleep(1)
            try:
                now=P.load(self.root,name)
                if self._identity(now,sid,n)!=token or (not force and not self.enabled(now)):
                    return manual("Check cancelled.")
                if R.context(now,sid,self.reviewer(),n)["key"]!=key:
                    return manual("The comparison changed. Review the current version.")
                if R.read(self.root,p,c):
                    return
                R.verify_inputs(self.root,p,c)
                entry["phase"]="locating"
                try:
                    placement={}
                    focus=detail(self.root,p,c,self.runner,placement)
                except (OSError,RuntimeError,ValueError,KeyError):
                    LOG.warning("Detail detection unavailable for %s. Using the full frame.",sid,exc_info=True)
                    focus=None
                entry["phase"]="comparing"
                report=R.compare(self.root,p,c,self.visual,focus,placement,runner=self.runner)
                if placement:
                    report["placement"]=placement
                report["automatic"]=not force
                with P.locked(self.root,name):
                    latest=P.load(self.root,name)
                    current=R.context(latest,sid,self.reviewer(),n)
                    if self._identity(latest,sid,n)!=token or current["key"]!=key:
                        return manual("The comparison changed. Review the current version.")
                    R.verify_inputs(self.root,latest,current)
                    if not R.read(self.root,latest,current):
                        R.write(self.root,latest,current,report)
            finally:
                R.LOCK.release()
        except Exception:
            LOG.warning("Local continuity check interrupted for %s v%s",sid,n,exc_info=True)
            message="Local review unavailable. Check Ollama and the source files, then retry."
            try:
                return manual(message)
            except Exception:
                return message
