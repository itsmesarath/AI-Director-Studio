"""Visible proportions. Use only explicit staging and verified Library versions."""
import re
import numpy as np
from PIL import Image
from . import sequence as SQ, scene_memory as SM, character_regions as C
from . import cross_shot as X, still_review as R, multi_shot as MS

QUERY=["person","head","shirt","hand","umbrella"]


def people(rows,n):
    found=[r for r in C.candidates(rows,"person") if r["score"]>=.65]
    if len(found)!=n:
        return []
    for r in found:
        x,y,w,h=r["box"]
        if min(x,y,1-x-w,1-y-h)<.012 or h<.13:
            return []
    return [r["box"] for r in found]


def part(frame,box,label):
    path,rows=frame
    x,y,w,h=box
    matches=[]
    for r in C.candidates(rows,label):
        l,t,a,b=r["box"]
        if r["score"]<.34 or not x<=l+a/2<=x+w:
            continue
        if label=="head" and (-.06<(t-y)/h<.09 and .08<b/h<.42):
            matches.append(r)
        if label=="shirt" and (.07<(t-y)/h<.35 and .10<b/h<.53):
            matches.append(r)
    if len(matches)!=1:
        return
    row=matches[0]
    mask=C.mask_of(row)
    if mask.sum()<100 or np.ptp(np.nonzero(mask)[0])<15:
        return
    with Image.open(path) as im:
        rgb=np.asarray(im.convert("RGB").resize(mask.shape[::-1]))[mask]
    return row["box"][3]/h,np.median(rgb,axis=0)


def compare_parts(current,actual,design,reference,name):
    checks=[]
    for label,title in [("head","head scale"),("shirt","garment length")]:
        seen=part(current,actual,label)
        source=part(design,reference,label)
        if not source or not seen:
            checks.append(C.note(name+" · "+title,"No separate, reliable outline.",True))
            continue
        if label=="shirt" and np.mean(abs(MS.chroma(source[1])-MS.chroma(seen[1])))>15:
            checks.append(C.note(name+" · garment","The top may be hidden or confused with another layer.",True))
            continue
        scale=seen[0]/source[0]
        checks.append(C.note(name+" · "+title,f"{scale:.2f}× the design proportion relative to standing height.",
                             not .80<scale<1.22))
    return checks


def scale_check(boxes,sizes,depth=None):
    if depth:
        return C.note("Relative height",f'3D estimate {depth["measured"]:.2f} · Library {depth["expected"]:.2f}',depth["review"])
    a,b=boxes
    if abs((a[1]+a[3])-(b[1]+b[3]))>.07*min(a[3],b[3]):
        return C.note("Relative height","Different ground positions. Build aligned 3D views before judging scale.",True)
    lo,hi=sorted(range(2),key=lambda i:sizes[i])
    observed=boxes[lo][3]/boxes[hi][3]
    target=sizes[lo]/sizes[hi]
    return C.note("Relative height",f"Screen estimate {observed:.2f} · Library {target:.2f}. Assumes equal depth.",abs(observed/target-1)>.15)


def contact(rows,boxes,opening):
    hands=[r["box"] for r in C.candidates(rows,"hand") if r["score"]>=.32]
    checks=[]
    if len(boxes)==2 and re.search(r"hand in hand|holds? (?:his|her) hand|hands? (?:meet|join|touch)",opening,re.I):
        mid=(C.center(boxes[0])+C.center(boxes[1]))/2
        span=C.center(boxes[1])-C.center(boxes[0])
        between=any(abs(C.center(hand)-mid)<.25*span and
                    all(.2<(hand[1]+hand[3]/2-b[1])/b[3]<.74 for b in boxes) for hand in hands)
        checks.append(C.note("Joined hands","Hand region between actors. Check grip and fingers." if between else
                             "No clear hand detection between the actors. Inspect contact.",True))
    if "umbrella" in opening.lower():
        props=[r for r in C.candidates(rows,"umbrella") if r["score"]>=.6]
        nearby=False
        if len(props)==1 and hands:
            mask=C.mask_of(props[0])
            h,w=mask.shape
            for x,y,a,b in hands:
                zone=mask[int(max(0,y-.2*b)*h):int((y+1.2*b)*h),int(max(0,x-.2*a)*w):int((x+1.2*a)*w)]
                nearby|=bool(zone.any())
        checks.append(C.note("Umbrella grip","Hand near the umbrella outline. Confirm shaft contact." if nearby else
                             "Could not verify an umbrella edge next to a hand.",True))
    return checks


def plan(root,p,sid,runner):
    sh=p["shots"][sid]
    v=SQ.approved(sh["still"])
    if not v or not R.valid_source(p,sid,v["sha256"]):
        raise ValueError("Approve a current opening still before checking proportions.")
    sides=sh.get("sides") or {}
    ids=sorted((k for k in X.shared(p,sid) if p["library"][k]["kind"]=="person"),key=lambda k:sides.get(k,""))
    if not 1<=len(ids)<=2 or len(ids)==2 and {sides.get(k) for k in ids}!={"left","right"}:
        raise ValueError("Choose a shot with one character or two staged on opposite sides.")
    cast=[p["library"][k] for k in ids]
    items=[v]+[SQ.approved(actor) for actor in cast]
    if not all(item and item["width"]*item["height"]<=24000000 for item in items):
        raise ValueError("Check approved Library images and frame sizes.")
    frames,_=C.detect(root,p,items,QUERY,runner)
    checks=[]
    boxes=people(frames[0][1],len(cast))
    sizes=[actor.get("size_cm") for actor in cast]
    if not boxes:
        checks.append(C.note("Standing proportions","Cropped or ambiguous bodies. Use a detail comparison for the visible area.",True))
    else:
        if len(cast)==2 and all(sizes):
            row=SM.view_record(root,p,SM.binding(p,sid)) if SM.place(p,sid) else None
            checks.append(scale_check(boxes,sizes,(row or {}).get("view",{}).get("proportions")))
        for actor,box,source in zip(cast,boxes,frames[1:]):
            full=people(source[1],1)
            if full:
                checks.extend(compare_parts(frames[0],box,source,full[0],actor["name"]))
            else:
                checks.append(C.note(actor["name"],"A full-length Library view is needed.",True))
        checks.extend(contact(frames[0][1],boxes,sh.get("opens") or ""))
    return dict(n=v["n"],sha256=v["sha256"],available=False,checks=checks,before=[],
                cast=[dict(name=a["name"],n=r["n"],file=r["file"]) for a,r in zip(cast,items[1:])],
                summary="Compare the staged cast with their approved designs. Pose, perspective and occlusion can affect these proportions.")
