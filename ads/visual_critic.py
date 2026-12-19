"""Rank registered edits on shared masks. The result is advisory, never an approval."""
import json
import re

import numpy as np
from PIL import ImageFilter

from . import project as P, still_review as R, visual_refs as VR, sequence as SQ
from . import visual_evidence as V, evidence_repair as ER, adaptive_depth as A
from . import cross_shot as X, scene_memory as SM, multi_shot, visual_panel, visual_director, visual, critic_learning


def revision(v):
    return (v.get("provenance") or {}).get("revision") or {}


def trace(ink,band):
    """Check the central outsole. Ignore tapering sides and isolated paint flecks."""
    depth=band.sum(0)
    x=np.flatnonzero(depth>.75*depth.max())
    if len(x)<24 or np.diff(x).max()>1 or depth.max()<16:
        raise ValueError("Too little continuous sole detail to compare.")
    trim=max(1,round(.06*len(x)))
    x=x[trim:-trim]
    line=(ink & band)[:,x]
    height=depth[x]
    present=line.sum(0)>=np.maximum(3,.05*height)
    top=line.argmax(0)
    bottom=len(line)-1-line[::-1].argmax(0)
    holes=np.where(present,bottom-top+1-line.sum(0),0)
    jumps=np.maximum(abs(np.diff(top)),abs(np.diff(bottom)))
    steps=(jumps>np.maximum(4,.09*height[1:])) & present[1:] & present[:-1]
    return dict(gaps=round(100*float((~present).mean()),2),
                splits=round(100*float((holes>.16*height).mean()),2),steps=int(steps.sum()))


def inspect_region(image,region):
    band=X.bitmap(region.get("sample",region["mask"])).resize(image.size,0)
    box=band.getbbox()
    if not box:
        raise ValueError("Missing visual check area.")
    active=np.asarray(band.crop(box))>0
    crop=image.crop(box)
    gray=crop.convert("L")
    residual=np.abs(np.asarray(gray,float)-np.asarray(gray.filter(ImageFilter.GaussianBlur(2)),float))
    result=dict(label=region["label"],texture=round(float(residual[active].mean()),3))
    if A.sole_coverage(region):
        ink=np.asarray(crop.filter(ImageFilter.MedianFilter(5))).max(2)<90
        result.update(trace(ink,active))
    return result


def faults(areas,baseline):
    flags=[]
    for r,old in zip(areas,baseline):
        label=r["label"]
        if "gaps" in r:
            if r["gaps"]>2:
                flags.append(f"{label} has missing dark coverage across {r['gaps']}% of the central columns.")
            if r["steps"]>=3 and r["steps"]>=old["steps"]:
                flags.append(f"{label} has {r['steps']} abrupt edge jumps.")
            if r["splits"]>20 or r["splits"]>old["splits"]+8:
                flags.append(f"{label} has a possible split band.")
        if old["texture"]>=.5 and not .5<=r["texture"]/old["texture"]<=1.9:
            flags.append(f"{label} detail changed sharply. Check for smoothing or noise.")
    return flags


def order(rows):
    # A defect is a veto. Resolve close calls in favor of fewer changes.
    def key(r):
        return (r.get("excluded",False),bool(r["flags"]),r["misses"],r.get("preference")!="prefer",
                round(r["error"]+r.get("penalty",0),2),r["changed"],r["n"])
    rows.sort(key=key)
    best=rows[0]
    if best.get("excluded") or best["flags"] or best["misses"]:
        return None
    return best["n"]


def matches(root,p,sid,rev,card):
    token=(rev.get("spatial_edit") or {}).get("adaptive")
    return bool(token and rev.get("parent")==card["n"] and token==A.saved_key(root,p,sid,rev,card))


def family(root,p,sid,key,anchor=None):
    """Rebuild the measurement from the verified parent, never from a contestant's score."""
    still=p["shots"][sid]["still"]
    approved=SQ.approved(still)
    if not approved:
        raise ValueError("Choose an approved opening first.")
    versions=[v for v in still["versions"] if v["status"]=="draft"]
    candidates=[]
    for v in versions:
        rev=revision(v)
        e=(rev.get("spatial_edit") or {}).get("evidence") or {}
        if e.get("item")==key and e.get("versions")==[approved["n"],rev.get("parent")]:
            candidates.append(v)
    if candidates:
        n=anchor if anchor is not None else revision(candidates[-1])["parent"]
        card=ER.plan(root,p,sid,dict(item=key,versions=[approved["n"],n]))
        if not card.get("available"):
            raise ValueError("The saved repair no longer has a comparable target. Check the original guide.")
        data=card["correction"]
        family=[R.current(p,sid,n)]
        for v in candidates:
            rev=revision(v)
            saved=rev.get("adaptive_correction") or {}
            if rev.get("parent")!=n or saved.get("approved")!=data.get("approved") or saved.get("evidence")!=data.get("evidence"):
                continue
            regions=saved.get("regions",[])
            if len(regions)!=len(data["regions"]) or any(
                    a["kind"]!=b["kind"] or a["target"]!=b["target"] or not A.same_mask(a.get("sample",a["mask"]),b.get("sample",b["mask"]))
                    for a,b in zip(regions,data["regions"])):
                continue
            family.append(v)
        return family,data["regions"]
    if anchor is not None:
        raise ValueError("No matching repair drafts for this source.")
    # A registered rain correction can be followed by a separate palette pass.
    card=A.plan(root,p,sid)
    data=card.get("correction")
    if not data or not all(r["kind"]=="cloth" for r in data["regions"]):
        raise ValueError("Make a measured repair before comparing versions.")
    family=[R.current(p,sid,card["n"])]
    regions=list(data["regions"])
    for v in versions:
        rev=revision(v)
        if matches(root,p,sid,rev,card):
            family.append(v)
    if any(revision(v).get("parent") in {s["n"] for s in family[1:]} and
           (revision(v).get("adaptive_correction") or {}).get("series") for v in versions):
        palette=multi_shot.plan(root,p,sid)
        if palette.get("correction"):
            regions.extend(palette["correction"]["regions"])
            for v in versions:
                rev=revision(v)
                if matches(root,p,sid,rev,palette):
                    family.append(v)
    return family,regions


def rank(root,p,sid,anchor=None):
    if sid not in p["shots"]:
        raise ValueError("Choose an existing shot.")
    detail=SM.latest(root,p,sid)
    if not detail:
        raise ValueError("Check the linked garment or footwear in 3D memory first.")
    key=detail["request"]["item"]
    reference,_=visual_director._comparison(root,p,sid,"item:"+key)
    versions,regions=family(root,p,sid,key,anchor)
    if len(versions)<2 or len(versions)>12:
        raise ValueError("Choose a family with one to eleven comparable repair drafts.")
    paths={}
    rows=[]
    mask_regions=[r for r in regions if r["kind"] in ("sole","cloth")]
    if not mask_regions:
        raise ValueError("No supported shoulder or footwear measurement.")
    for v in versions:
        n=v["n"]
        path=VR.verified(root,p["name"],v)
        locks=None
        if rows:
            rev=revision(v)
            parent=rev["parent"]
            if parent not in paths or rev.get("sha256")!=R.current(p,sid,parent)["sha256"]:
                raise P.Conflict("The repair lineage changed.")
            spec=rev["spatial_edit"]
            if (not spec.get("adaptive") or not spec.get("adaptive_mask") or spec.get("mirror") or spec.get("scale")!=1
                    or spec.get("x")!=.5 or spec.get("y")!=.5):
                raise ValueError("The framing differs. Compare these versions manually.")
            locks=A.F.measure(paths[parent],path,spec)
        paths[n]=path
        image=V.rgb(path)
        if not rows:
            source=np.array(image)
            boxes=[X.bitmap(r.get("sample",r["mask"])).resize(image.size,0).getbbox() for r in mask_regions]
            x,y,w,h=zip(*boxes)
            pad=max(24,int((max(h)-min(y))*.65))
            box=(max(0,min(x)-pad),max(0,min(y)-pad),min(image.width,max(w)+pad),min(image.height,max(h)+pad))
        if image.size!=source.shape[1::-1]:
            raise ValueError("The frames have different sizes.")
        areas=[inspect_region(image,r) for r in mask_regions]
        if not rows:
            baseline=areas
        values=A.assess(image,regions)
        flags=faults(areas,baseline)
        rows.append(dict(n=n,sha256=v["sha256"],parent=revision(v).get("parent") if locks else None,
                         locked=locks["locked_pixels"] if locks else None,values=values,areas=areas,flags=flags,
                         misses=sum(not m["within"] for m in values),
                         error=round(float(np.mean([m["error"]/max(m["tolerance"],.001) for m in values])),4),
                         changed=int(np.any(np.asarray(image)!=source,2).sum())))
    card=dict(rows=rows,source=versions[0]["n"],baseline=order(rows),box=box,item=key,
              focus="footwear" if mask_regions[0]["kind"]=="sole" else "shoulder")
    card["guidance"]=critic_learning.apply(root,p,sid,card,source.shape[0]*source.shape[1])
    card["pick"]=order(rows)
    return card,paths,reference


def blind_review(infer,model,opening,focus,frames,reference,guidance=""):
    emphasis=("Inspect the toe-to-sole boundary for stepped gaps, duplicate bands, broken curves and flat paint. "
              "Judge the painted edge, not just how much rubber is dark." if focus=="footwear" else
              "Compare the damp seam, pale fabric, skin or anatomy only where visible and preservation of brush texture. "
              "Do not infer which anatomical side is shown from a crop.")
    prompt=json.dumps(dict(opening=opening,emphasis=(emphasis+" "+guidance).strip()))
    reviews=[]
    # Reverse the same pair. These are position checks, not independent votes.
    for order in (list(frames),list(reversed(frames))):
        label=model
        try:
            if not infer:
                raise ValueError("Vision unavailable.")
            result=infer(visual_panel.RULES,prompt,visual_panel.SCHEMA,
                         images=[frames[n] for n in order]+[reference],expected_model=model,ranking=True)
            if isinstance(result,tuple):
                result,stats=result
                if isinstance(stats,dict):
                    label=(stats.get("route") or {}).get("model") or stats.get("model") or model
            reviews.append(visual_panel.normalize(result,order,label))
        except visual_panel.FAILURES:
            reviews.append(dict(model=label,order=order,error="Local vision review unavailable."))
            break
    return reviews


def objections(card,reviews):
    """Audit the observations for the proposed winner, independent of A/B order."""
    candidate=card["pick"]
    if candidate is None or card["focus"]!="footwear":
        return []
    gaps=max(a["gaps"] for a in card["rows"][0]["areas"])
    concerns=[]
    for r in reviews:
        if r.get("pick")!=candidate or candidate not in r.get("order",[]):
            continue
        text=r["views"][r["order"].index(candidate)].lower()
        text=re.sub(r"\b(?:no|without|free of|absence of)\b[^.!?;]{0,50}", "", text)
        if re.search(r"\b(?:stepped|jagged|broken|detached|disconnected|gaps?|duplicate band)\b",text):
            concerns.append(f"A review described a possible defect in its own choice, v{candidate}. "
                            f"The highest measured gap rate was {gaps}% across the center of either sole. Check the sides too.")
            break
    return concerns


def decision(card,reviews):
    candidate=card["pick"]
    if candidate is None:
        if any(row.get("excluded") for row in card.get("rows",[])):
            return None,"No eligible version cleared the checks after exclusions. Keep the current approval."
        return None,"No version cleared the measured checks. Keep the current approval and inspect the flagged regions."
    lead=f"v{candidate} leads after applying your preferences. " if card.get("memory",{}).get("count") else f"v{candidate} leads on measured detail. "
    if len(reviews)!=2 or any("pick" not in r for r in reviews):
        return None,lead+"The visual comparison was incomplete. Review manually."
    if reviews[0]["pick"]!=reviews[1]["pick"]:
        return None,lead+"The visual verdict changed when the image order reversed. Review manually."
    if reviews[0]["pick"]!=candidate:
        return None,lead+"The visual checks did not confirm that choice. Compare the crops before choosing."
    if card.get("concerns"):
        return None,lead+"Both passes chose it, but a description raises a concern. Review the edges."
    return candidate,f"Prefer v{candidate} for review. It passed the measured checks and both image orders favored it."


def review(root,p,sid,infer,model):
    card,paths,reference=rank(root,p,sid)
    frames={}
    labels=[]
    for row in card["rows"]:
        n=row["n"]
        crop=V.rgb(paths[n]).crop(card["box"])
        crop.thumbnail((1024,768))
        frames[n]=visual._jpeg(crop)
        labels.append(f"v{n} · "+("Source" if n==card["source"] else "Repair"))
    pair={n:frames[n] for n in sorted(list(frames)[:2])}
    reviews=blind_review(infer,model,p["shots"][sid].get("opens",""),card["focus"],pair,reference[1],card["guidance"])
    card["concerns"]=objections(card,reviews)
    selected,reply=decision(card,reviews)
    card.update(reviews=reviews,selected=selected)
    for n in paths:
        VR.verified(root,p["name"],R.current(p,sid,n))
    VR.verified(root,p["name"],SQ.approved(p["library"][card["item"]]))
    return dict(tool="visual_critic",shot=sid,source="still",version=selected or card["source"],
                reply=reply,critic=card,images=[*frames.values(),reference[1]],labels=labels+[reference[0]])
