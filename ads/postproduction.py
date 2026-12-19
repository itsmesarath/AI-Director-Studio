"""Build a separate finishing project, then verify its actual export before sign-off."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from . import project as P, cut as C, api, colour, film_qc as Q, repair, frame_match as M

_lock=threading.RLock()
_active=None


def stamp(p):
    return dict(name=p["name"],created=p["created"],rev=p["rev"])


def master_gain(audio):
    if not audio:
        return 0
    delta=C.LOUD["I"]-audio["lufs"]
    room=C.LOUD["TP"]-audio["dbtp"]-.2
    if abs(delta)<=C.LOUD_NEAR and room>=-.2:
        return 0
    return round(max(-3,min(3,delta,room)),2)


def fits(p,source):
    el=C.edit_list(p)
    if el.get("missing") or not source.get("edit") or any(c.get("still") for c in source["edit"]):
        return False
    def signature(clips):
        return [(c["shot"],c.get("take"),c.get("in_f"),c.get("out_f")) for c in clips]
    return signature(el["clips"])==signature(source["edit"]) and el["frames"]==source.get("frames")


def compatible(p,sid,t):
    old=C.kept(p,sid)
    info=t.get("provenance") or {}
    record=info.get("repair")
    if not old or not record or t.get("status")!="draft" or info.get("source_take")!=old["n"]:
        return False
    if any(t.get(k)!=old.get(k) for k in ("frames","width","height","audio","carry")):
        return False
    try:
        pair=M.validate(p,dict(**stamp(p),item=record["item"],pair=record["pair"]))
        pin=p["shots"][sid].get("continuity_pins",{}).get(record["item"],{})
        return (pair["pair"][1]["id"]==sid and record.get("reference")==pair["reference"]
                and record.get("state","")==pin.get("state","")
                and any(all(s.get(k)==v for k,v in pair.items()) for s in p.get("frame_matches",[])))
    except (ValueError,KeyError,P.Conflict):
        return False


def drafts(p):
    choices={}
    for sid,sh in p["shots"].items():
        candidates=[t for t in sh["takes"] if compatible(p,sid,t)]
        if candidates:
            choices[sid]=max(candidates,key=lambda t:t["n"])["n"]
    return choices


def apply_drafts(root,p,choices):
    for sid,n in choices.items():
        sh=p["shots"][sid]
        draft=next(t for t in sh["takes"] if t["n"]==n)
        if not compatible(p,sid,draft):
            raise ValueError(f"{sid} repair no longer matches the cut.")
        for t in (C.kept(p,sid),draft):
            if P.sha256_file(api.media_path(root,p["name"],t["file"]))!=t["sha256"]:
                raise ValueError(f"{sid} media changed.")
        if sh.get("trim",{}).get("take")==sh["kept"]:
            sh["trim"]["take"]=n
        P.keep_take(p,sid,n)


def grade(p):
    # Respect explicit scene settings and individual LUTs, including deliberate time-of-day changes.
    refs=p["cut"].get("grades",{}).get("refs",{})
    scenes=[]
    for sc in p["scenes"]:
        if len(sc["shots"])>1 and sc["id"] not in colour.settings(p) and not any(s in refs for s in sc["shots"]):
            colour.set_scene(p,sc["id"],on=True,strength=.18)
            scenes.append(sc["id"])
    return scenes


def metrics(report):
    return dict(frames=report["frames"],delivery=bool(report["verification"]["ok"]),audio=report.get("audio"),
                shots=len(report["rows"]),reviews=len(report["reviews"]),
                uncertain=sum(v["category"]=="Uncertain" for v in report["reviews"].values()),
                findings=[m for m in report["marks"] if m["key"] not in report["done"]],
                acknowledged=[m for m in report["marks"] if m["key"] in report["done"]])


def _file(root,name):
    return Path(P.folder(root,name))/"cache"/"postproduction"/"last.json"


def store(root,job,**changes):
    with _lock:
        job.update(changes)
        file=_file(root,job["name"])
        file.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w",dir=file.parent,encoding="utf-8",delete=False) as f:
            json.dump(job,f,allow_nan=False)
        os.replace(f.name,file)


def status(root,name):
    with _lock:
        file=_file(root,name)
        if not file.exists():
            return {}
        job=json.loads(file.read_text(encoding="utf-8"))
        if job["state"]=="running" and (not _active or _active["target"]!=job["target"]):
            job.update(state="interrupted",stage="Studio restarted. Check the copy before starting a new pass.")
        return job


def busy(name):
    with _lock:
        return bool(_active and name in (_active["name"],_active["target"]))


def checkpoint(root,job,stage,pct,**changes):
    if job.get("stop"):
        raise InterruptedError()
    store(root,job,stage=stage,pct=pct,**changes)


def scan(root,job,p,file,visual,before):
    b=dict(**stamp(p),file=file)
    report=Q.run(root,dict(b,op="load"))["report"] if before else None
    if not report:
        report=Q.run(root,dict(b,op="scan"))["report"]
    if job["ai"] and report["frames"]:
        for i,row in enumerate(report["rows"]):
            if str(i) in report["reviews"]:
                continue
            base,portion=(3,19) if before else (74,24)
            checkpoint(root,job,("Baseline" if before else "Candidate")+" AI review · "+row["id"],
                       base+int(i*portion/len(report["rows"])))
            report=Q.run(root,dict(b,op="vision",index=i),visual)["report"]
    return report


def auto_repairs(root,p,job,report):
    made={}
    for mark in report["marks"]:
        if mark["key"] in report["done"] or mark["category"] not in ("Continuity","Character","Artifact") or mark["source"]!="AI":
            continue
        row=report["rows"][mark["index"]]
        sid=row["id"]
        if sid in drafts(p):
            continue
        for match in p.get("frame_matches",[]):
            target=match["pair"][1]
            if target["id"]!=sid or target["zoom"]<2 or not mark["action"].strip():
                continue
            b=dict(**stamp(p),pair=match["pair"],item=match["item"],seed=1729,
                   start=row["offset"],stop=row["offset"]+row["end"]-row["start"],prompt=mark["action"][:600])
            try:
                current=M.validate(p,b)
            except (ValueError,P.Conflict,KeyError):
                continue
            if match.get("reference")!=current["reference"]:
                continue
            checkpoint(root,job,"Generating a local patch · "+sid,28)
            preview=repair.run(root,b)
            if preview["count"]<.8*(b["stop"]-b["start"]):
                continue
            checkpoint(root,job,"Tracking repair · "+sid,30)
            result=repair.run(root,dict(b,key=preview["key"],left=.05,right=.95,top=.05,bottom=.95,
                                       feather=.2,strength=.85),True)
            made[sid]=result["take"]
            p=P.load(root,p["name"])
            break
    return made


def work(root,job,visual):
    global _active
    try:
        p=P.load(root,job["name"])
        M.R.guard(p,job)
        export=p["cut"]["exports"][-1]
        checkpoint(root,job,"Checking baseline export",2)
        original=scan(root,job,p,export["file"],visual,True)
        if not original["verification"]["ok"] or original["frames"]!=export["frames"]:
            raise ValueError("Check delivery errors in Film QC before making a candidate.")
        name=job["target"]
        checkpoint(root,job,"Copying project and media",23,before=metrics(original))
        api.copy_project(root,p["name"],name,title=name)
        q=P.load(root,name)
        M.R.guard(q,job)
        fresh=auto_repairs(root,q,job,original) if job["generate"] else {}
        q=P.load(root,name)
        if q["rev"]!=job["rev"]+len(fresh):
            raise ValueError("The review copy was edited during preparation.")
        choices=drafts(q) if job["repairs"] else fresh
        checkpoint(root,job,"Preparing grades and soundtrack",32)
        apply_drafts(root,q,choices)
        gain=master_gain(original["audio"]) if job["master"] else 0
        if gain:
            q["cut"]["post_master_db"]=max(-3,min(3,q["cut"].get("post_master_db",0)+gain))
        scenes=grade(q) if job["grade"] else []
        if C.edit_list(q)["frames"]!=original["frames"]:
            raise ValueError("The candidate changed the film length.")
        q["post_source"]=dict(project=p["name"],file=export["file"],repairs=choices,master_db=gain,scenes=scenes)
        P.save(root,q)
        checkpoint(root,job,"Rendering candidate",34,choices=choices,created_drafts=fresh,gain=gain,scenes=scenes)
        def progress(n):
            pct=34+int(.35*n)
            if pct!=job["pct"]:
                store(root,job,pct=pct)
        size={k:export[k] for k in ("width","height")} if export.get("film_size") else None
        result=C.export_film(root,name,expected_rev=q["rev"],on_progress=progress,size=size,
                             profile=export.get("profile","delivery"),captions=bool(export.get("captions")))
        C.record_export(q,result)
        P.save(root,q)
        checkpoint(root,job,"Scanning rendered candidate",70,file=result["file"],colour=result["colour_matched"],candidate_rev=q["rev"])
        after=scan(root,job,q,result["file"],visual,False)
        summary=metrics(after)
        blocked=(not summary["delivery"] or summary["frames"]!=original["frames"]
                 or any(m["level"]==1 for m in summary["findings"])
                 or (job["ai"] and summary["shots"]!=summary["reviews"])
                 or (original["verification"].get("captions") and not after["verification"].get("captions")))
        digest=P.sha256_file(api.media_path(root,name,result["file"]))
        store(root,job,state="blocked" if blocked else "review",stage="Delivery needs attention" if blocked else "Ready for review",
              after=summary,pct=100,digest=digest)
    except InterruptedError:
        store(root,job,state="stopped",stage="Stopped after the current step")
    except Exception as e:
        store(root,job,state="failed",stage=str(e)[:600] or type(e).__name__)
    finally:
        with _lock:
            _active=None


def action(root,b,visual=None):
    global _active
    name=b["name"]
    p=P.load(root,name)
    op=b.get("op")
    with _lock:
        if op=="status":
            return {"job":status(root,name),"drafts":drafts(p)}
        if op=="stop":
            if _active and _active["name"]==name and _active["target"]==b.get("target"):
                store(root,_active,stop=True)
            return {"job":status(root,name)}
        M.R.guard(p,b)
        if op in ("approve","decline"):
            job=status(root,name)
            if job.get("state")!="review" or b.get("target")!=job["target"] or b.get("digest")!=job["digest"]:
                raise ValueError("Reopen the current comparison.")
            if op=="approve":
                q=P.load(root,job["target"])
                if q["rev"]!=job["candidate_rev"] or P.sha256_file(api.media_path(root,q["name"],job["file"]))!=job["digest"]:
                    raise ValueError("Candidate changed. Review a new pass.")
            store(root,job,state="approved" if op=="approve" else "declined",
                  stage="Candidate approved" if op=="approve" else "Original retained",decision=int(time.time()))
            return {"job":job}
        if op!="start" or _active:
            raise ValueError("A post-production pass is already running.")
        target=P.check_name(b["target"])
        if os.path.exists(P.folder(root,target)):
            raise ValueError("Choose a new project name for this pass.")
        exports=p.get("cut",{}).get("exports",[])
        if not exports or not fits(p,exports[-1]):
            raise ValueError("Export the complete current cut first. The comparison needs matching takes and trims.")
        flags={k:b.get(k) is True for k in ("ai","master","grade","repairs","generate")}
        if flags["ai"] and not visual:
            raise ValueError("Local AI review unavailable.")
        job=dict(**stamp(p),**flags,target=target,original=exports[-1]["file"],stage="Preparing",pct=0,state="running")
        store(root,job)
        _active=job
        threading.Thread(target=work,args=(root,job,visual),daemon=True).start()
        return {"job":dict(job)}
