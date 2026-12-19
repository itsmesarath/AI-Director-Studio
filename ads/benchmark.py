"""Comparable local film passes. No project edits, media or prompts in the archive."""
import json
import os
import tempfile
from pathlib import Path
from statistics import median

from . import project as P, runlog, links


def directory(root, name):
    return Path(P.folder(root,name)) / "benchmarks"


def archive(root, name, job):
    if job.get("mode") != "film" or job.get("status") == "running":
        return
    path = directory(root,name)
    path.mkdir(parents=True,exist_ok=True)
    resources=job.get("resources")
    record = {k:job.get(k) for k in ("created","rev","started","status","visual","scan","adaptive","repair_visual","select_takes","adaptive_generation")}
    if resources:
        record["resources"]={k:resources[k] for k in ("mode","waits","wait_seconds","releases")}
    record["steps"] = [{k:r[k] for k in ("id","kind","state","n","run","retry","notes","advisories","candidate","retryable","details","repair_status","replacement","selection_model","assessed","selected","strategy")
                        if k in r} for r in job["rows"] if r.get("started")]
    target = path / ("%020d.json" % round(record["started"]*1000000))
    with tempfile.NamedTemporaryFile(mode="w",dir=path,encoding="utf-8",delete=False) as f:
        json.dump(record,f)
    try:
        os.replace(f.name,target)
    finally:
        Path(f.name).unlink(missing_ok=True)


def history(root, p):
    for path in sorted(directory(root,p["name"]).glob("*.json")):
        try:
            run=json.loads(path.read_text(encoding="utf-8"))
            if (isinstance(run,dict) and run.get("created")==p["created"]
                    and isinstance(run.get("steps"),list) and isinstance(run.get("scan") or {},dict)
                    and all(isinstance(s,dict) and isinstance(s.get("id"),str)
                            and isinstance(s.get("kind"),str) and isinstance(s.get("retry") or {},dict)
                            for s in run["steps"])):
                yield run
        except (OSError,ValueError):
            continue


def latest_scan(root,p):
    """Only show a current revision and a scan still bound to the exact exported file."""
    from . import film_qc
    exports=p.get("cut",{}).get("exports") or []
    if not exports or exports[-1].get("recorded_rev")!=p.get("rev"):
        return None
    body=dict(name=p["name"],created=p["created"],rev=p["rev"],op="load",file=exports[-1]["file"])
    try:
        report=film_qc.run(root,body)["report"]
        if not report or not report["frames"]:
            return None
        pending=[m for m in report["marks"] if m["key"] not in report.get("done",[])]
        return dict(frames=report["frames"],file=body["file"],findings=len(pending),
                    reviewed=len(report["marks"])-len(pending),verified=report["verification"]["ok"],
                    clear=not any(m["level"]<=2 for m in pending))
    except (OSError,ValueError,KeyError,P.Conflict):
        return None


def summarize(root,p):
    runs=list(history(root,p))
    order=P.film_order(p)
    stats={s:{"id":s,"kept":p["shots"][s].get("kept"),
              "ready":links.clip_state(p,s)["state"]=="approved","signals":[],
              "seconds":0,"renders":0,"reviews":0,"retries":0} for s in order}
    first={"still":{},"clip":{}}
    seen=set()
    times=[]
    engines={}
    checks=0
    adaptive=dict(tested=0,passed=0,notices=0,manual=0)
    selection=dict(sets=0,takes=0,selected=0,held=0)
    generation=dict(accept=0,hold=0,retry=0,repair=0,recovered=0)
    for run in runs:
        for step in run["steps"]:
            sid,kind=step.get("id"),step.get("kind")
            if sid not in stats or kind not in first:
                continue
            row=stats[sid]
            strategy=step.get("strategy")
            if kind=="clip" and isinstance(strategy,dict) and step.get("state") in ("approved","review"):
                action=strategy.get("action")
                if action in ("accept","hold","retry","repair"):
                    generation[action]+=1
                    if action in ("retry","repair"):
                        row["retries"]+=1
                        generation["recovered"]+=int(step["state"]=="approved")
            assessed=[a for a in step.get("assessed",[]) if isinstance(a,dict)] if kind=="clip" else []
            if assessed:
                selection["takes"]+=len(assessed)
                seen.update(a["run"] for a in assessed if isinstance(a.get("run"),str))
                if step["state"] in ("review","approved"):
                    selection["sets"]+=1
                    selection["selected"]+=int(step.get("selected") is not None)
                    selection["held"]+=int(step["state"]=="review")
            if (run.get("adaptive") and kind=="clip" and step.get("n") is not None
                    and step.get("state") in ("approved","review")):
                adaptive["tested"]+=1
                adaptive["passed"]+=int(step["state"]=="approved")
                adaptive["notices"]+=len(step.get("advisories") or [])
                adaptive["manual"]+=int(step.get("retryable") is False and step["state"]=="review")
            if step.get("state")=="review":
                row["reviews"]+=1
            if step.get("retry"):
                row["retries"]+=1
            if assessed:
                first[kind].setdefault(sid,bool(min(assessed,key=lambda a:a.get("order",0)).get("passed")))
            elif step.get("retry") or step.get("state") in ("approved","review") and step.get("n") is not None:
                first[kind].setdefault(sid,step["state"]=="approved" and not step.get("retry"))
            attempted=[a for a in assessed if a.get("order")==0] if strategy else []
            for entry in [step.get("retry") or {},*attempted,step]:
                for note in (entry.get("notes") or [])[:3]:
                    note=str(note)[:220]
                    if note and note not in row["signals"] and len(row["signals"])<6:
                        row["signals"].append(note)
            if kind=="clip":
                seen.update(key for key in [step.get("run"),(step.get("retry") or {}).get("run")] if isinstance(key,str))
            if step.get("state") in ("approved","review"):
                checks+=1
    for r in runlog.read(root,p["name"]):
        sid=(r.get("target") or {}).get("id")
        if (sid in stats and r["id"] in seen and r.get("status")=="done"
                and isinstance(r.get("seconds"),(int,float)) and r["seconds"]>0):
            stats[sid]["seconds"]+=r["seconds"]
            stats[sid]["renders"]+=1
            times.append(r["seconds"])
            engine=engines.setdefault(r.get("quality") or r.get("engine") or "Other",dict(takes=0,seconds=0,frames=0))
            engine["takes"]+=1
            engine["seconds"]+=r["seconds"]
            engine["frames"]+=int(r.get("frames") or 0)
    last=runs[-1] if runs else {}
    scan=latest_scan(root,p)
    if not scan and last.get("rev")==p["rev"]:
        scan=last.get("scan")
    managed=[run["resources"] for run in runs if isinstance(run.get("resources"),dict)]
    return dict(passes=len(runs),checks=checks,shots=list(stats.values()),total=len(order),engines=engines,adaptive=adaptive,selection=selection,generation=generation,
                resources=managed[-1] if managed else None,
                ready=sum(r["ready"] for r in stats.values()),renders=len(times),
                render_seconds=sum(times),median_seconds=median(times) if times else None,
                retries=sum(r["retries"] for r in stats.values()),reviews=sum(r["reviews"] for r in stats.values()),
                first={k:dict(passed=sum(v.values()),tested=len(v)) for k,v in first.items()},
                scan=scan,verified=bool(scan and scan.get("verified") and scan.get("clear",last.get("status")=="done")))
