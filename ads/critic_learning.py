"""Bounded visual preferences. No model output, image or free text is a vote."""
from collections import Counter
from pathlib import Path

from . import learning, project as P, sequence as SQ, still_review as R, visual_refs as VR

REASONS={
    "edges":("Sole continuity","Inspect the visible toe curve for broken bands, duplicate lines and abrupt steps."),
    "seam":("Rain on fabric","Check the damp seam for a gradual change in tone without losing the underlying fabric."),
    "texture":("Painted texture","Compare the grain against surrounding paint and look for smoothing or sharp noise."),
    "target":("Reference match","Check visible colors and materials against the approved design under the shot lighting."),
    "extent":("Minimal changes","Prefer the smaller local correction when both versions correct the defect equally well."),
    "overall":("This version only","")
}
FOCUS={"footwear":"edges","shoulder":"seam"}


def reasons(focus):
    return [FOCUS[focus],"texture","target","extent","overall"]


def defaults(root):
    from .automatic_review import _read
    data=_read(Path(root)/".critic-priorities.json")
    return {f:{k:n for k,n in data[f].items() if k in reasons(f) and k!="overall"
               and type(n)==int and 0<n<=20} for f in FOCUS if isinstance(data.get(f),dict)}


def save_defaults(root,marks):
    from .automatic_review import _write
    data={}
    for focus in FOCUS:
        counts=Counter(m["reason"] for m in marks if m["focus"]==focus and m["reason"]!="overall")
        if counts:
            data[focus]=dict(counts)
    if marks and not data:
        raise ValueError("Rate a visual trait before saving Studio priorities.")
    _write(Path(root)/".critic-priorities.json",data)


def active(p,records):
    """Discard obsolete dependencies, including replacement designs and reused version numbers."""
    result=[]
    if not isinstance(records,list):
        return result
    for mark in records[-40:]:
        if not isinstance(mark,dict) or not all(isinstance(mark.get(k),str) for k in
                ("shot","item","focus","design","sha","action","reason")):
            continue
        sid,key,focus=mark["shot"],mark["item"],mark["focus"]
        if (focus not in FOCUS or mark["reason"] not in reasons(focus) or mark["action"] not in ("prefer","avoid")
                or type(mark.get("n"))!=int or sid not in p["shots"] or key not in p.get("library",{})):
            continue
        v=R.current(p,sid,mark["n"])
        design=SQ.approved(p["library"][key])
        if (v and v.get("sha256")==mark["sha"] and design and design.get("sha256")==mark["design"]
                and not (v.get("status")=="rejected" and mark["action"]=="prefer")):
            result.append({k:mark[k] for k in ("shot","n","item","focus","design","sha","action","reason")})
    return result


def update(root,p,records,receipt,b):
    sid,key,focus=receipt["shot"],receipt["item"],receipt["focus"]
    n,action,reason=b.get("n"),b.get("choice"),b.get("reason")
    if type(n)!=int or n not in receipt["versions"] or action not in ("prefer","avoid","undo") or reason not in reasons(focus):
        raise ValueError("Choose a reviewed version, a preference and a reason.")
    v=R.current(p,sid,n)
    design=SQ.approved(p["library"][key])
    if (not v or v["status"]!="draft" or v["sha256"]!=receipt["versions"][n]
            or not design or design["sha256"]!=receipt["design"]):
        raise P.Conflict("The comparison changed. Run the visual critic again.")
    if action=="prefer" and learning.rank(p,v)<0:
        raise ValueError("This still was excluded in continuity learning. Remove that exclusion first.")
    for ref in (v,design):
        VR.verified(root,p["name"],ref)
    kept=[m for m in records if not (m["shot"]==sid and m["focus"]==focus and m["item"]==key
          and (m["n"]==n or (action=="prefer" and m["action"]=="prefer")))]
    if action!="undo":
        kept.append(dict(shot=sid,item=key,focus=focus,n=n,sha=v["sha256"],design=design["sha256"],
                         action=action,reason=reason))
    return [m for f in FOCUS for m in [r for r in kept if r["focus"]==f][-20:]]


def costs(row,base,total):
    """All penalties are dimensionless and bounded. Lower means closer to the requested trait."""
    texture=max(abs(a["texture"]-b["texture"])/max(.5,b["texture"]) for a,b in zip(row["areas"],base["areas"]))
    edges=max(a.get("gaps",0)/10+a.get("splits",0)/30+a.get("steps",0)/8 for a in row["areas"])
    return dict(edges=min(1.,edges),texture=min(1.,texture),extent=min(1.,row["changed"]/max(1,total)),
                seam=min(1.,row["values"][0]["error"]/max(.001,row["values"][0]["tolerance"])),
                target=min(1.,row["error"]))


def apply(root,p,sid,card,total):
    from .director_learning import DirectorLearning
    _,state=DirectorLearning(root).state(p)
    focus,key=card["focus"],card["item"]
    paused=state["paused"] or learning.paused(p)
    marks=[] if paused else [m for m in state["critic"] if m["focus"]==focus and m["item"]==key]
    direct={m["n"]:m for m in marks if m["shot"]==sid}
    counts=Counter(m["reason"] for m in marks if m["reason"]!="overall")
    shared=False
    if not paused and not counts:
        counts=Counter(defaults(root).get(focus,{}))
        shared=bool(counts)
    baseline=next(row for row in card["rows"] if row["n"]==card["source"])
    # Two prior observations of neutral weight prevent a single vote dominating.
    weights={k:round(.35*count/(sum(counts.values())+2),4) for k,count in counts.items()}
    for row in card["rows"]:
        v=R.current(p,sid,row["n"])
        mark=direct.get(row["n"],{})
        row["preference"]=mark.get("action")
        row["reason"]=mark.get("reason")
        row["excluded"]=learning.rank(p,v)<0 or row["preference"]=="avoid"
        score=costs(row,baseline,total)
        row["penalty"]=round(sum(score[k]*w for k,w in weights.items()),4)
    card["memory"]=dict(paused=paused,shared=shared,count=len(marks),shots=sorted({m["shot"] for m in marks}),
                        priorities=[dict(key=k,label=REASONS[k][0],weight=weights[k]) for k,_ in counts.most_common()],
                        options=[dict(key=k,label=REASONS[k][0]) for k in reasons(focus)])
    return " ".join(REASONS[k][1] for k,_ in counts.most_common(2))
