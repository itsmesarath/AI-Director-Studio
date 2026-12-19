"""Local trim-wide evidence. Region tracks suggest visual continuity, never identity."""
import math
import re
import tempfile
from pathlib import Path

from . import project as P, sequence as SQ, cut as C, takecheck as TC, spatial
from . import vision26 as VI, visual_refs as VR, continuity_review as MR, still_review as R
from .automatic_review import _write, _read, overlap

PEOPLE = ("person", "face", "shirt", "shoe")
LIMIT = 24


def sampling(start, end, cuts, marks):
    """Absolute source indices. Keep both sides of directed edits even on long trims."""
    if not 0 <= start < end or end-start > 3600:
        raise ValueError("Select a trim of up to 150 seconds.")
    chosen = {start, end-1}
    for c in cuts:
        if start < c < end:
            chosen.update((c-1,c))
    if len(chosen)>LIMIT:
        raise ValueError("Too many cuts for one scan. Choose a shorter trim.")
    for m in marks[:4]:
        if len(chosen)<LIMIT and 0<=m["frame"]<end-start:
            chosen.add(start+m["frame"])
    # Fill the longest interval first. Use roughly two samples per second.
    count = min(LIMIT, max(2, 1+math.ceil((end-start)/12), len(chosen)+4), end-start)
    while len(chosen)<count:
        order=sorted(chosen)
        a,b=max(zip(order,order[1:]),key=lambda pair:pair[1]-pair[0])
        chosen.add((a+b)//2)
    return sorted(chosen)


def targets(p,sid,extra):
    labels={}
    for iid in MR.subjects(p,sid):
        item=p["library"][iid]
        if item["kind"]=="person":
            for label in PEOPLE:
                labels.setdefault(label,[]).append(iid)
        elif item["kind"]=="object":
            label=" ".join(re.findall(r"\w+",item["name"].lower()))[:32].strip()
            if label and label not in PEOPLE:
                labels.setdefault(label,[]).append(iid)
    selected={k:v for k,v in labels.items() if k in PEOPLE}
    for k in [x for x in labels if x not in PEOPLE][:3]:
        selected[k]=labels[k]
    if extra:
        selected[extra]=labels.get(extra,[])
    return selected or {"person":[]}


def bridge(p,sid,labels):
    """No implied match for changed states, loose searches, scenes or time resets."""
    prev=spatial.preceding(p,sid)
    if not prev or not C.kept(p,prev):
        return None, []
    earlier=targets(p,prev,"")
    def stable(i):
        ref=SQ.approved(p["library"][i])
        if not ref:
            return False
        for shot in (sid,prev):
            pin=p["shots"][shot].get("continuity_pins",{}).get(i)
            if pin and pin.get("sha256")!=ref["sha256"]:
                return False
        return SQ.state(p,sid,i)[0]==SQ.state(p,prev,i)[0]
    shared=[k for k,ids in labels.items() if ids and set(ids)==set(earlier.get(k,[])) and all(stable(i) for i in ids)]
    return (prev,shared) if shared else (None,[])


def pairs(before,after,scores,cut):
    """Only mutually preferred, unambiguous candidates. At edits ignore screen position."""
    ranked=[]
    for a in before:
        for b in after:
            if a["label"]!=b["label"]:
                continue
            sim=scores[a["index"]][b["index"]]
            iou=overlap(a["box"],b["box"])
            if not cut and sim<.35 and iou<.1:
                continue
            rank=sim if cut else .72*sim+.28*iou
            ranked.append((rank,a,b,sim))
    for rank,a,b,sim in ranked:
        if any(other>=rank-.06 and (x is a or y is b) and (x is not a or y is not b)
               for other,x,y,_ in ranked):
            continue
        yield a,b,sim


def reliable(rows):
    """Reject weak matches and small prop detections nested inside a face."""
    faces=[r["box"] for r in rows if r["label"]=="face" and r["score"]>=.36]
    keep=[]
    for r in rows:
        label=r["label"]
        if r["score"]<{"person":.40,"face":.46,"shirt":.40,"shoe":.50}.get(label,.46):
            continue
        x,y,w,h=r["box"]
        if label not in PEOPLE and any(a<=x+w/2<=a+c and b<=y+h/2<=b+d and w*h<c*d*.35
                                      for a,b,c,d in faces):
            continue
        keep.append(r)
    return keep


def whole(r):
    x,y,w,h=r["box"]
    return y>.015 and y+h<.985 and h>.12 and w/h<1.3


def analyse(samples,scores):
    """Motion is screen-relative. A cut resets geometry and the appearance baseline."""
    flags=[]
    def add(i,r,reason,prior=None):
        flags.append(dict(sample=i,region=samples[i]["regions"].index(r),label=r["label"],
                          reason=reason,prior=i-1 if prior is None else prior))
    for i,s in enumerate(samples):
        rows=s["regions"]
        for r in rows:
            r["track"]=r["index"]
            r["origin"]=i
        if not i:
            continue
        cut=bool(s.get("cut"))
        prev=samples[i-1]["regions"]
        bodies=[]
        for a,b,sim in pairs(prev,rows,scores,cut):
            b.update(previous=prev.index(a),similarity=round(sim,3))
            if cut:
                if sim<.55 and min(a["score"],b["score"])>=.40:
                    add(i,b,"Appearance across cut")
                continue
            b.update(track=a["track"],origin=a["origin"])
            base=scores[b["track"]][b["index"]]
            b["baseline"]=round(base,3)
            x,y,w,h=a["box"]
            u,v,d,e=b["box"]
            dx,dy=u+d/2-x-w/2,v+e/2-y-h/2
            b.update(dx=round(dx,3),dy=round(dy,3),scale=round(e/h,3))
            if sim<(.40 if b["label"]=="shoe" else .56):
                add(i,b,"Appearance shift")
            elif (base<.54 and a.get("baseline",1)<.54 and i-b["origin"]>=3
                  and not any(f["reason"]=="Gradual appearance change" and
                              samples[f["sample"]]["regions"][f["region"]]["track"]==b["track"]
                              for f in flags)):
                add(i,b,"Gradual appearance change",b["origin"])
            if math.hypot(dx,dy)>.24:
                add(i,b,"Large screen movement")
            if max(h/e,e/h)>1.5 and whole(a) and whole(b):
                add(i,b,"Size jump")
            if b["label"]=="person" and whole(a) and whole(b):
                bodies.append((h,e,b))
        if len(bodies)==2:
            (h,e,b),(k,f,_)=bodies
            if max(e*k/(f*h),f*h/(e*k))>1.20:
                add(i,b,"Relative height shift")
        if i>=2 and not cut and not samples[i-1].get("cut"):
            # Flag a brief gap only with support on both sides. Never claim disappearance.
            for a,b,sim in pairs(samples[i-2]["regions"],rows,scores,False):
                if (sim>=.72 and min(a["score"],b["score"])>=.42
                        and not any(r["label"]==b["label"] for r in prev)):
                    add(i,b,"Detection gap",i-2)
    for s in samples:
        for r in s["regions"]:
            r.pop("index")
    return flags


def inspect(root,b,runner):
    p=P.load(root,b["name"])
    MR.guard(p,b)
    sid=b.get("id")
    if sid not in p["shots"] or b.get("action") not in ("open","scan"):
        raise ValueError("Choose a kept shot to inspect.")
    t=C.kept(p,sid)
    if not t or (t["n"],t["sha256"])!=(b.get("n"),b.get("sha")):
        raise P.Conflict("The kept take changed. Reopen Continuity.")
    extra=b.get("query","")
    if not isinstance(extra,str) or not re.fullmatch(r"[\w -]{0,32}",extra):
        raise ValueError("Use a short detail name, such as yellow boot.")
    extra=" ".join(extra.lower().split())
    if extra and not re.search(r"\w",extra):
        raise ValueError("Enter a detail name.")
    labels=targets(p,sid,extra)
    prev,shared=bridge(p,sid,labels)
    paths,versions=VI.inventory()
    missing=[k for k in ("grounding","dino") if k not in paths]
    span=C.span(p,sid,t)
    start,end=span["in_f"],span["out_f"]
    cuts=sorted({n for _,n in TC.asked_cuts(t,p["shots"][sid]) if start<n<end})
    sampling(start,end,cuts,[])
    previous=C.kept(p,prev) if prev else None
    tail=C.span(p,prev,previous)["out_f"]-1 if prev else None
    def verify():
        return [VR.verified(root,p["name"],v) for v in (t,previous) if v]
    sources=verify()
    key=SQ.digest([3,p["created"],sid,t["n"],t["sha256"],span,cuts,list(labels.items()),
                   SQ.facts(p,sid),prev,tail,shared,previous and [previous["n"],previous["sha256"]],
                   [versions.get(k) for k in ("grounding","dino")]])
    cache=Path(P.folder(root,p["name"]))/"cache"/"temporal"
    dest=cache/(key+".json")
    meta=dict(labels=labels,missing=missing,start=start,end=end,previous=prev,shared=shared,cuts=cuts)
    saved=_read(dest)
    if saved.get("key")==key:
        return dict(meta,report=saved,cached=True)
    if b["action"]=="open":
        return meta
    if missing:
        raise ValueError("Local detection needs Grounding DINO and DINOv2. Check the Studio models.")
    if not R.LOCK.acquire(blocking=False):
        raise ValueError("Another local vision check is running. Try again when it finishes.")
    try:
        motion=MR.motion(root,p,sid,t)
        indices=sampling(start,end,cuts,motion["marks"])
        samples=[dict(id=sid,frame=f,cut="Directed cut" if f in cuts else "") for f in indices]
        with tempfile.TemporaryDirectory(prefix="studio_temporal_") as folder:
            work=Path(folder)
            files=VI.extract(sources[0],indices,work)
            if prev:
                (work/"tail").mkdir()
                files=VI.extract(sources[1],[tail],work/"tail")+files
                samples[0]["cut"]="Shot boundary"
                samples.insert(0,dict(id=prev,frame=tail,cut=""))
            data=VI.invoke(dict(action="temporal",files=files,query=list(labels),models=paths),runner)
            if data.get("errors") or len(data.get("regions",[]))!=len(samples):
                raise ValueError("The local region comparison did not finish. Check model files and GPU memory.")
            for s,file,found in zip(samples,files,data["regions"]):
                s.update(image=VI.preview(file,720),regions=[r for r in reliable(found) if s["id"]==sid or r["label"] in shared])
        flags=analyse(samples,data["scores"])
        report=dict(key=key,samples=samples,flags=flags,marks=motion["marks"],seconds=data["seconds"])
        with P.locked(root,p["name"]):
            MR.guard(P.load(root,p["name"]),b)
            verify()
            _write(dest,report)
            for stale in sorted(cache.glob("*.json"),key=lambda f:f.stat().st_mtime,reverse=True)[48:]:
                stale.unlink(missing_ok=True)
        return dict(meta,report=report,cached=False)
    finally:
        R.LOCK.release()

