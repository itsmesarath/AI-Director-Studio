"""Spatial direction and conservative screen-space checks for an opening still."""
import json
import math
import os
import re
import tempfile
from pathlib import Path
from . import project as P, blocking as BL, sizes as SZ, sequence as SQ, still_review as R
from . import visual_refs as VR, continuity_review as MR, vision26 as VI, lint as LN

PAIR = re.compile(r"\b(?:hand[- ]in[- ]hand|holding hands|hold hands|arm in arm)\b",re.I)
FOLDED = re.compile(r"\b(?:closed|furled|folded|shut|collapsed)\b",re.I)
DEPTH = re.compile(r"\b(?:foreground|background|far off|in the distance|behind (?:her|him|them)|nearer (?:the|to) camera)\b",re.I)
CROSS = re.compile(r"\b(?:reverse angle|reverse shot|opposite side|switch sides|cross(?:es|ing)? (?:the |to the )?(?:axis|frame|other side)|from behind|camera circles)\b",re.I)


def opening(sh):
    return str(sh.get("opens") or (sh.get("cuts") or [{}])[0].get("action") or "")


def level(sh):
    from .compile import off_level
    return not off_level((sh.get("cuts") or [{}])[0]) and not re.search(
        r"\b(?:from above|from below|top[- ]down|high angle|low angle|bird.s.eye|overhead view)\b",opening(sh),re.I)


def upright(p,i,words):
    cm,src=SZ.of(p,i)
    return bool(src=="set" and cm and cm>=SZ.STANDS and not SZ.lies(p,i)
                and not BL.pose_of(words,p["library"][i]["name"])
                and not re.search(r"\b(?:crouch\w*|lying down|squatting|bending over|on (?:his|her|their) knees)\b",words,re.I))


def refine(p,sh,boxes,people,size):
    """Adjust a temporary two-person composition only. Box heights use frame height, x uses width."""
    words=opening(sh)
    if size not in ("WS","MWS","EWS") or len(people)!=2:
        return
    if not all(upright(p,i,words) for i in people):
        return
    left,right=sorted(people,key=lambda i:boxes[i]["x"])
    a,b=boxes[left],boxes[right]
    if min(a["y"]-a["h"],b["y"]-b["h"])<0 or max(a["y"],b["y"])>1:
        return
    if not PAIR.search(words) or DEPTH.search(words):
        return
    # A tilted camera permits a lateral adjustment, never infer heights from it.
    if level(sh):
        feet=max(a["y"],b["y"])
        tall=max(people,key=lambda i:SZ.of(p,i)[0])
        unit=boxes[tall]["h"]/SZ.of(p,tall)[0]
        for i in people:
            boxes[i].update(y=feet,h=round(SZ.of(p,i)[0]*unit,4))
    elif abs(a["y"]-b["y"])>.025:
        return
    aspect={"16:9":16/9,"1:1":1}.get(p.get("aspect"),9/16)
    # Reserve elbow flexion. Straight-arm reach leaves a gap between the
    # hanging hands in the source sheets, especially for a child and adult.
    reach=(.18 if "arm in arm" in words.lower() else .205)*(a["h"]+b["h"])/aspect
    if b["x"]-a["x"]>reach:
        before=b["x"]-a["x"]
        middle=(a["x"]+b["x"])/2
        a["x"],b["x"]=round(middle-reach/2,4),round(middle+reach/2,4)
        return dict(before=round(before,4),after=round(b["x"]-a["x"],4))


def guidance(p,sh,ids):
    words=opening(sh)
    people=[i for i in ids if p["library"].get(i,{}).get("kind")=="person"]
    notes=[]
    if len(people)==2 and PAIR.search(words):
        notes.append("Keep the pair within arm's reach, with a natural bend in both elbows and continuous hand contact at the opening." if "arm in arm" not in words.lower() else "Keep the pair close, with linked arms at the opening.")
    if len(people)>=2 and DEPTH.search(words):
        notes.append("Preserve the front-to-back order. A farther figure projects smaller at the same physical height.")
    if not level(sh) and people:
        notes.append("Respect the camera tilt and foreshortening. Preserve physical proportions through perspective.")
    for iid in ids:
        item=p["library"].get(iid,{})
        if item.get("kind")!="object" or not re.search(r"\b(umbrella|parasol)\b",item["name"],re.I):
            continue
        cm,source=SZ.of(p,iid)
        if cm and source=="set":
            notes.append(f"The {cm:g} cm measurement of {item['name']} is the open canopy diameter only. Follow the specified opening state and preserve the handle and shaft.")
    return " ".join(notes)


def preceding(p,sid):
    order=P.film_order(p)
    pos=order.index(sid)
    if pos==0:
        return None
    other=order[pos-1]
    now,prev=p["shots"][sid],p["shots"][other]
    if prev["scene"]!=now["scene"] or SQ.tag(now)!=SQ.tag(prev) or SQ.tag(now) in ("new sequence","time jump","reflection"):
        return None
    return other


def plan(p,sid):
    sh=p["shots"][sid]
    words=opening(sh)
    cut=(sh.get("cuts") or [{}])[0]
    size=LN.size_of(cut)
    guide=sh.get("blocking") or BL.automatic(p,sid) or {}
    boxes=guide.get("boxes",{})
    ids=BL.frame_items(p,sid)
    people=[i for i in ids if p["library"][i]["kind"]=="person"]
    names={p["library"][i]["name"]:i for i in people}
    prev=preceding(p,sid)
    last=p["shots"][prev] if prev else {}
    reverse=CROSS.search(" ".join([words,opening(last),P.cut_angle(cut) or "",str(cut.get("camera") or "")]))
    notes=[]
    rows=[]
    for i in ids:
        it=p["library"][i]
        kind=it["kind"]
        if kind not in ("person","object"):
            continue
        cm,src=SZ.of(p,i)
        side=sh.get("sides",{}).get(i,"")
        previous=last.get("sides",{}).get(i,"")
        if side in ("left","right") and previous in ("left","right") and side!=previous and not reverse:
            notes.append(f"{it['name']} moves from screen {previous} in {prev} to {side}. Verify a crossing or camera reversal.")
        box=boxes.get(i)
        if box and ((side=="left" and box["x"]>.55) or (side=="right" and box["x"]<.45)):
            notes.append(f"{it['name']} is blocked opposite the directed screen side.")
        holder=None
        axis="height"
        if kind=="object":
            holder=(guide.get("overhead") or {}).get(i) or names.get(BL.holder_of(words,list(names),it["name"]))
            state=SQ.state(p,sid,i)[0] or ""
            canopy=bool(re.search(r"umbrella|parasol",it["name"],re.I))
            axis="width" if canopy else "long edge"
            if canopy and FOLDED.search(state or words):
                axis="folded"
        measurable=bool(cm and src=="set" and (upright(p,i,words) if kind=="person" else axis!="folded"))
        rows.append(dict(id=i,name=it["name"],kind=kind,cm=cm if src=="set" else None,
                         axis=axis,measurable=measurable,side=side,previous=previous,guide=box,holder=holder))
    linked=len(people)==2 and bool(PAIR.search(words))
    if linked and all(i in boxes for i in people):
        a,b=[boxes[i] for i in people]
        aspect={"16:9":16/9,"1:1":1}.get(p.get("aspect"),9/16)
        if abs(a["x"]-b["x"])*aspect>.4*(a["h"]+b["h"]):
            notes.append("The planned gap may prevent hand contact. Move the pair closer in Blocking.")
    if sh.get("blocking") and size in ("MWS","WS","EWS"):
        full=[r for r in rows if r["kind"]=="person" and r["measurable"] and r["guide"] and not r["guide"].get("guess")]
        if len(full)>1:
            ref=max(full,key=lambda r:r["cm"])
            for r in full:
                a,b=r["guide"],ref["guide"]
                if r!=ref and abs(a["y"]-b["y"])<.025 and abs(a["h"]/b["h"]*ref["cm"]/r["cm"]-1)>.12:
                    notes.append(f"{r['name']} differs from the planned standing ratio. Check height and depth before rendering.")
    return dict(subjects=rows,previous=prev,reverse=bool(reverse),notes=notes,size=size,level=level(sh),angle=P.cut_angle(cut) or "Eye level",
                contact=people if linked else [],depth=bool(DEPTH.search(words)),opening=words,
                guide="Saved blocking" if sh.get("blocking") else "Automatic blocking" if boxes else "No full-frame guide")


def measure(info,marks,mode,horizon,aspect):
    """Use only confirmed complete boxes. Perspective correction assumes a shared, level floor."""
    if mode not in ("observe","equal","floor") or not isinstance(marks,dict):
        raise ValueError("Choose a measurement mode and mark the visible subjects.")
    if mode=="floor" and (not info["level"] or type(horizon) not in (int,float) or not 0<=horizon<=.95):
        raise ValueError("A horizon measurement needs a level view and a horizon inside the frame.")
    rows={r["id"]:r for r in info["subjects"]}
    if not set(marks)<=rows.keys():
        raise ValueError("Only mark subjects in this opening.")
    findings=[]
    metrics=[]
    def add(i,problem,fix):
        findings.append(dict(subject=i,region=rows[i]["name"],observation=problem,correction=fix))
    for i,v in marks.items():
        x,y,w,h=VI.region(v)
        r=rows[i]
        side=r["side"]
        if (side=="left" and x+w/2>.56) or (side=="right" and x+w/2<.44):
            add(i,f"{r['name']} appears opposite the directed side.",f"Place {r['name']} on screen {side}. Preserve anatomical handedness.")
    def gap(a,b):
        x,y,w,h=a
        l,t,u,v=b
        return math.hypot(aspect*max(0,l-x-w,x-l-u),max(0,t-y-h,y-t-v))
    paired=info["contact"]
    if paired and all(i in marks for i in paired):
        a,b=[marks[i] for i in paired]
        if gap(a,b)>.035*max(a[3],b[3]):
            add(paired[0],"The two outlines do not meet.","Bring the pair into natural contact as directed. Preserve both arm lengths.")
    for i,v in marks.items():
        owner=rows[i]["holder"]
        if owner in marks and gap(v,marks[owner])>.04*marks[owner][3]:
            add(i,"The carried prop appears detached.",f"Connect {rows[i]['name']} to {rows[owner]['name']} at the intended grip.")
    people=[i for i in marks if rows[i]["kind"]=="person" and rows[i]["measurable"]]
    if not people or mode=="observe":
        return dict(metrics=metrics,findings=findings)
    def feet(i):
        return marks[i][1]+marks[i][3]
    if mode=="floor" and any(feet(i)-horizon<.04 for i in people):
        raise ValueError("Place the horizon above all marked feet with room to estimate depth.")
    main=max(people,key=lambda i:rows[i]["cm"])
    for i,(x,y,w,h) in marks.items():
        r=rows[i]
        if i==main or not r["measurable"]:
            continue
        ref=main if r["kind"]=="person" else r["holder"] or main
        if ref not in people or (mode=="floor" and r["kind"]=="object" and not r["holder"]):
            continue
        factor=(feet(i)-horizon)/(feet(ref)-horizon) if mode=="floor" and r["kind"]=="person" else 1
        target=r["cm"]/rows[ref]["cm"]*factor
        span=h if r["axis"]=="height" else w*aspect if r["axis"]=="width" else max(w*aspect,h)
        observed=span/marks[ref][3]
        delta=observed/target-1
        metrics.append(dict(id=i,reference=ref,observed=round(observed,4),target=round(target,4),delta=round(delta,4)))
        if abs(delta)>.12:
            fix=f"Set the projected {r['axis']} of {r['name']} to about {target:.0%} of {rows[ref]['name']}’s visible standing height. Keep perspective and contact points consistent."
            add(i,f"{r['name']} measures {abs(delta):.0%} {'larger' if delta>0 else 'smaller'} than expected.",fix)
    return dict(metrics=metrics,findings=findings)


def storage(root,p,sid,v,info):
    stamp=SQ.digest([1,p["created"],sid,v["n"],v["sha256"],info])
    return Path(P.folder(root,p["name"]))/"cache"/"spatial"/(stamp+".json")


def read(path):
    try:
        record=json.loads(path.read_text(encoding="utf-8"))
        return record if isinstance(record,dict) else {}
    except (OSError,ValueError):
        return {}


def ordered_pair(info):
    pair=[r for r in info["subjects"] if r["kind"]=="person"]
    if (len(pair)==2 and info["size"] in ("WS","MWS","EWS")
            and all(r["measurable"] for r in pair) and {r["side"] for r in pair}=={"left","right"}):
        return [r["id"] for r in sorted(pair,key=lambda r:r["side"])]
    return []


def suggest(pair,rows):
    """Assign by directed screen position, never by assumed identity. Require two independent detections."""
    from .automatic_review import overlap
    people=[r for r in rows if r["label"]=="person"]
    boxes=[r["box"] for r in people if r["source"]=="grounding" and r["score"]>=.45
           and any(o["source"]=="owl" and o["score"]>=.12 and overlap(r["box"],o["box"])>=.55 for o in people)]
    if len(pair)!=2 or len(boxes)!=2 or overlap(*boxes)>.25:
        return {}
    left,right=sorted(boxes,key=lambda b:b[0]+b[2]/2)
    if not left[0]+left[2]/2<.5<right[0]+right[2]/2:
        return {}
    return dict(zip(pair,[left,right]))


def inspect(root,b,model=None):
    name,sid,action=b["name"],b["id"],b.get("action","open")
    p=P.load(root,name)
    MR.guard(p,b)
    info=plan(p,sid)
    if action=="open" and b.get("n") is None:
        return dict(plan=info)
    v=R.current(p,sid,b.get("n"))
    if not v or (b.get("n"),b.get("sha"))!=(v["n"],v["sha256"]):
        raise P.Conflict("Reopen the selected still version.")
    path=storage(root,p,sid,v,info)
    if action=="open":
        report=R.read(root,p,R.context(p,sid,model,v["n"])) if model else None
        prior={}
        if info["previous"]:
            previous=info["previous"]
            ref=SQ.approved(p["shots"][previous]["still"])
            if ref:
                prior=read(storage(root,p,previous,ref,plan(p,previous))).get("marks",{})
        return dict(plan=info,saved=read(path),prior=prior,suggested=(report or {}).get("placement",{}),
                    image=VI.preview(VR.verified(root,name,v),1320))
    if action not in ("check","save","clear"):
        raise ValueError("Choose a spatial check.")
    if action!="clear":
        marks,mode,horizon=b.get("marks"),b.get("mode"),b.get("horizon")
        if not marks:
            raise ValueError("Draw at least one region to measure.")
        if type(horizon) not in (int,float) or not 0<=horizon<=.95:
            raise ValueError("Choose a valid horizon.")
        result=measure(info,marks,mode,horizon,v["width"]/v["height"])
        data=dict(result,marks=marks,mode=mode,horizon=horizon)
        data["key"]=SQ.digest(data)
        if action=="check":
            return data
    with P.locked(root,name):
        MR.guard(P.load(root,name),b)
        VR.verified(root,name,v)
        if b.get("previous")!=read(path).get("key"):
            raise P.Conflict("These measurements changed. Reopen Spatial intelligence.")
        if action=="clear":
            path.unlink(missing_ok=True)
            return dict(cleared=True)
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode="w",encoding="utf-8") as tmp:
            json.dump(data,tmp,allow_nan=False)
        os.replace(tmp.name,path)
        return data
