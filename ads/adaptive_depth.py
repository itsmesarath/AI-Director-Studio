"""Bounded corrections of already rendered depth drafts using their original camera and locks."""
import numpy as np
from PIL import Image,ImageChops,ImageOps,ImageStat
from . import project as P, sequence as SQ, scene_memory as SM, reconstruction_math as RM
from . import cross_shot as X, spatial_memory as M, spatial_edit as E, visual_refs as VR, refinement as F


def original(p,sid,match):
    # A previous adaptive pass is never its own reference. Avoid recursive drift.
    shot=p["shots"][sid]["still"]
    approved=SQ.approved(shot)
    if approved:
        for v in reversed(shot["versions"]):
            rev=(v.get("provenance") or {}).get("revision") or {}
            if (v.get("status")=="draft" and rev.get("parent")==approved["n"]
                    and rev.get("sha256")==approved["sha256"]
                    and (rev.get("depth_guidance") or {}).get("match")==match
                    and (rev.get("spatial_edit") or {}).get("depth_key")):
                return v
    raise ValueError("Create a 3D draft from the current approved shot before correcting it.")


def binary(a):
    return Image.fromarray(a.astype("uint8")*255)


def crop(mask,spec,size):
    box=[round(a*n/d) for a,n,d in zip(spec["box"],mask.size*2,spec["size"]*2)]
    cut=mask.crop(box)
    if spec["mirror"]:
        cut=ImageOps.mirror(cut)
    return cut.resize(size,Image.Resampling.NEAREST)


def garment(m,spec,path,opening):
    index=next((i for i,z in enumerate(spec.get("zones",[])) if z.get("role")=="fabric"),None)
    region=SM.regions(m)
    if index is None or not region:
        raise ValueError("No verified fabric region in this draft.")
    zone=spec["zones"][index]
    mask=X.bitmap(m["mask"])
    z,ok=RM.unpack(m["scene"]["frames"][1])
    depth=binary(ok&(abs(z/region[0]["xyz"][2]-1)<.18)).resize(mask.size,0)
    local=crop(ImageChops.multiply(depth,mask),spec,mask.size)
    limit=ImageChops.multiply(M.area(spec,mask.size),local)
    band=ImageChops.multiply(E.director_mark.region(zone["points"],mask.size)[0],limit)
    if band.histogram()[255]<150:
        raise ValueError("Too little fabric at the measured shoulder depth.")
    clean=E.canvas(path,spec)
    mean=F.luminance(clean,band.resize(clean.size,0))
    tint=Image.new("RGB",(1,1),zone["color"]).convert("L").getpixel((0,0))
    level=F.intensity(opening)
    if mean-tint<18:
        raise ValueError("The original fabric has too little tonal separation.")
    target={"subtle":.60,"normal":.82,"soaked":1.1}[level]
    return [dict(label="Shoulder seam",kind="cloth",clean=round(mean,2),span=round(mean-tint,2),
                 target=[target],tolerance=.18,mask=X.encode(band))]


def split_views(m):
    groups=[]
    cursor=0
    for part in m["geometry"]["parts"]:
        n=part["links"]
        group=np.asarray(m["links"][cursor:cursor+n])
        if n<4 or len(group)!=n:
            raise ValueError("Too few matching points on one foot.")
        groups.append(np.median(group[:,[0,2]],axis=0))
        cursor+=n
    if len(groups)!=2 or min(abs(groups[0]-groups[1]))<.055:
        raise ValueError("Confirm two distinct boots first.")
    return np.mean(groups,axis=0)


def contact(rgb,shape,side,split):
    # The SAM outline may stop above the outsole. Use nearby pigment as
    # evidence, but never expand edit permission beyond the saved mask.
    y,x=np.indices(shape.shape)
    part=shape & ((x<shape.shape[1]*split) if side=="left" else (x>=shape.shape[1]*split))
    if part.sum()<100:
        raise ValueError("The foot is too small to compare.")
    height=np.ptp(y[part])+1
    floor=np.where(part,y,0).max(axis=0)
    top=np.where(part,y,len(y)).min(axis=0)
    edge=(floor-top>.44*height)&(y-floor<height*.09)&(y-floor>=-height*.11)
    dark=edge&(rgb.mean(axis=2)<90)&(np.ptp(rgb,axis=2)<44)
    if dark.sum()<max(32,edge.sum()*.15):
        raise ValueError("No reliable dark outsole on both views. Review manually.")
    return np.median(rgb[dark],axis=0),dark


def boots(m,spec,photo,earlier):
    a,b=split_views(m)
    src,mask=X.bitmap(m["source_mask"]),X.bitmap(m["mask"])
    rgb=np.asarray(photo.resize(mask.size))
    prior=np.asarray(earlier.resize(src.size))
    frame=m["scene"]["frames"][1]
    z,ok=RM.unpack(frame)
    regions=SM.regions(m)
    if len(regions)!=2:
        raise ValueError("Both footwear depths are required.")
    permitted=np.asarray(M.area(spec,mask.size))>0
    result=[]
    for part,region in zip(m["geometry"]["parts"],regions):
        target,_=contact(prior,np.asarray(src)>0,part["source"],a)
        _,dark=contact(rgb,np.asarray(mask)>0,part["target"],b)
        local=binary(ok&(abs(z/region["xyz"][2]-1)<.10)).resize(mask.size,0)
        edit=dark&permitted&(np.asarray(local)>0)
        if edit.sum()<36:
            raise ValueError("Too little of the outsole is inside the verified 3D region.")
        result.append(dict(label="Actor’s "+part["side"]+" sole",kind="sole",target=target.tolist(),
                           tolerance=7.,mask=X.encode(binary(edit))))
    return result


def sole_coverage(region):
    # Older 3D sole guides measure median RGB inside a single mask.
    return region["kind"]=="sole" and "sample" in region


def read_value(image,region):
    if sole_coverage(region):
        from . import evidence_repair
        return evidence_repair.darkness(image,region)
    if region["kind"]=="cuff":
        from . import garment_fit
        return garment_fit.measure(image,region)
    area=X.bitmap(region["mask"]).resize(image.size,0)
    if region["kind"]=="cloth":
        return [round((region["clean"]-F.luminance(image,area))/region["span"],3)]
    return ImageStat.Stat(image,area).median[:3]


def distance(value,region):
    return round(float(np.mean(abs(np.array(value)-region["target"]))),3)


def assess(image,regions):
    rows=[]
    for r in regions:
        value=read_value(image,r)
        error=distance(value,r)
        rows.append(dict(label=r["label"],value=value,target=r["target"],error=error,
                         tolerance=r["tolerance"],within=error<=r["tolerance"]))
        if "unit" in r:
            rows[-1]["unit"]=r["unit"]
        if r["kind"]=="cuff":
            from . import garment_fit
            trace=garment_fit.residual_edge(image,r)
            rows[-1].update(old_edge=trace,within=error<=r["tolerance"] and trace<.1)
    return rows


def plan(root,p,sid):
    detail=SM.latest(root,p,sid)
    if not detail:
        raise ValueError("Measure the current approved shoulder or boot pair first.")
    req=detail["request"]
    sh=p["shots"][sid]
    approved=SQ.approved(sh["still"])
    stamp,earlier=X.identity(p,sid,approved,req["source"],req["item"],req["query"])
    saved=SM.recall(root,p,stamp,req["orientation"])
    if not saved:
        raise P.Conflict("The saved reference changed.")
    m=saved["match"]
    token=SQ.digest(m)
    v=original(p,sid,token)
    rev=v["provenance"]["revision"]
    spec=rev["spatial_edit"]
    if spec["size"]!=[v["width"],v["height"]]:
        raise P.Conflict("The draft geometry changed.")
    with Image.open(VR.verified(root,p["name"],v)) as im:
        photo=im.convert("RGB")
    if E.residual(VR.verified(root,p["name"],v),spec):
        raise ValueError("The draft contains flat guide paint. Regenerate its texture first.")
    if m["geometry"]["kind"]=="torso":
        regions=garment(m,spec,VR.verified(root,p["name"],approved),sh["opens"])
    elif m["geometry"]["kind"]=="feet" and not saved.get("blocked"):
        with Image.open(VR.verified(root,p["name"],earlier)) as ref:
            regions=boots(m,spec,photo,ref.convert("RGB"))
    else:
        raise ValueError("This correction requires a verified shoulder or footwear pair.")
    before=assess(photo,regions)
    active=[r for r,z in zip(regions,before) if not z["within"]]
    result=dict(n=v["n"],sha256=v["sha256"],before=before,available=bool(active))
    if not active:
        return dict(result,summary="The measured regions are within tolerance. Keep the existing draft and review the rest by eye.")
    mask=X.bitmap(active[0]["mask"])
    for r in active[1:]:
        mask=ImageChops.lighter(mask,X.bitmap(r["mask"]))
    if active[0]["kind"]=="cloth":
        action="Lighten" if before[0]["value"][0]>before[0]["target"][0] else "Deepen"
        cue=action+" just the damp wash on the seam. Preserve the fabric weave, small rain beads, shoulder outline and umbrella position. Keep the original pale shirt visible through the translucent wet patch."
    else:
        cue="Balance the rubber tone on the existing dark outsole only. Preserve the original contour, width, wet highlights, painted grain, yellow uppers, socks and reflections. Do not add a second band."
    data=dict(match=token,source=stamp["source"],design=stamp["design"],regions=regions,before=before,
              frame=spec["depth_key"],approved=approved["sha256"])
    key=SQ.digest(["adaptive-1",SM.detail_key(p,stamp,req["orientation"]),v["sha256"],v["n"],data])
    guide=dict(adaptive=key,x=.5,y=.5,scale=1,mirror=False,points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    return dict(result,guide=guide,change=cue,reference="",mask=X.encode(mask),correction=data,
                summary="Adjust "+", ".join(r["label"].lower() for r in active)+" on v"+str(v["n"])+". Keep the remaining pixels fixed.")


def same_mask(a,b):
    if a==b:
        return True
    try:
        x,y=X.bitmap(a),X.bitmap(b)
        return x.size==y.size and x.tobytes()==y.tobytes()
    except (ValueError,TypeError,OSError):
        return False


def saved_key(root,p,sid,rev,card):
    # PNG compression can differ between desktop and standalone Python. Verify
    # the original signature, then compare the decoded masks and all inputs.
    saved=dict(rev.get("adaptive_correction") or {})
    saved.pop("strength",None)
    if not saved:
        return None
    regions=saved.get("regions",[])
    current=card["correction"]
    if len(regions)!=len(current["regions"]):
        return None
    for old,new in zip(regions,current["regions"]):
        if not same_mask(old.get("mask"),new["mask"]) or dict(old,mask=new["mask"])!=new:
            return None
    if dict(saved,regions=current["regions"])!=current:
        return None
    req=SM.latest(root,p,sid)["request"]
    approved=SQ.approved(p["shots"][sid]["still"])
    stamp,_=X.identity(p,sid,approved,req["source"],req["item"],req["query"])
    mode="sequence-1" if "series" in current else "adaptive-1"
    if "character" in current:
        mode="character-1"
    if "fit" in current:
        mode="fit-1"
    return SQ.digest([mode,SM.detail_key(p,stamp,req["orientation"]),card["sha256"],card["n"],saved])


def suggest(root,p,sid):
    """Reuse a measured result on reopen, independently of the ephemeral job history."""
    card=plan(root,p,sid)
    if not card["available"]:
        return card
    for v in reversed(p["shots"][sid]["still"]["versions"]):
        rev=(v.get("provenance") or {}).get("revision") or {}
        spec=rev.get("spatial_edit") or {}
        if (v.get("status")!="draft" or rev.get("parent")!=card["n"] or rev.get("sha256")!=card["sha256"]
                or not spec.get("adaptive") or not same_mask(spec.get("adaptive_mask"),card["mask"])
                or spec["adaptive"]!=saved_key(root,p,sid,rev,card)):
            continue
        path=VR.verified(root,p["name"],v)
        readings=compare_file(path,card["correction"])
        if progress(card["before"],readings)=="within":
            parent=next(x for x in p["shots"][sid]["still"]["versions"] if x["n"]==card["n"])
            F.measure(VR.verified(root,p["name"],parent),path,spec)
            return dict(n=v["n"],sha256=v["sha256"],available=False,before=readings,
                        summary="A saved correction meets the measured targets. Review the draft and any remaining visual warnings before approval.")
    return card


def bind(root,p,sid,v,g):
    if "evidence" in g:
        from . import evidence_repair
        card=evidence_repair.suggest(root,p,sid,g["evidence"])
    elif "fit" in g:
        from . import garment_fit
        card=garment_fit.plan(root,p,sid)
    elif "character" in g:
        from . import character_regions
        card=character_regions.plan(root,p,sid)
    elif "sequence" in g:
        from . import multi_shot
        card=multi_shot.plan(root,p,sid)
    else:
        card=plan(root,p,sid)
    if (card.get("guide")!=g or card["n"]!=v["n"] or card["sha256"]!=v["sha256"]):
        raise P.Conflict("The adaptive source or its 3D region changed. Review it again.")
    return card


def condition(frame,data,strength,reference=None):
    for region,row in zip(data["regions"],data["before"]):
        if row["within"]:
            continue
        if sole_coverage(region):
            from . import evidence_repair
            evidence_repair.condition(frame,region,reference)
            continue
        if region["kind"]=="cuff":
            from . import garment_fit
            garment_fit.reshape(frame,region,strength=strength)
            continue
        band=X.bitmap(region["mask"]).resize(frame.size,0)
        delta=np.subtract(row["target"],row["value"])
        if region["kind"]=="cloth":
            delta=np.repeat(-delta*region["span"],3)
        limit=90 if region["kind"]=="skin" else 36
        offsets=np.clip(delta*strength,-limit,limit)
        lut=[int(np.clip(i+round(d),0,255)) for d in offsets for i in range(256)]
        frame.paste(frame.point(lut),mask=band)


def progress(before,after):
    pairs=[(a,b) for a,b in zip(before,after) if not a["within"]]
    if not pairs or len(before)!=len(after) or any(a["label"]!=b["label"] for a,b in zip(before,after)):
        raise ValueError("Measurement coverage changed.")
    if any(a["within"] and not b["within"] for a,b in zip(before,after)):
        return "regressed"
    if all(b["within"] for _,b in pairs):
        return "within"
    if any(b["error"]>a["error"] for a,b in pairs):
        return "regressed"
    return "improved" if any(b["error"]<a["error"] for a,b in pairs) else "unchanged"


def balance(base,generated,data,reference=None):
    """Keep local texture while limiting tone overshoot from the diffusion pass."""
    out=base.copy()
    for r,old in zip(data["regions"],data["before"]):
        if old["within"]:
            continue
        if sole_coverage(r):
            from . import evidence_repair
            evidence_repair.condition(out,r,reference,generated)
            continue
        if r["kind"]=="cuff":
            from . import garment_fit
            garment_fit.reshape(out,r,generated,data.get("strength",1.))
            continue
        mask=X.bitmap(r["mask"]).resize(base.size,0)
        crop=mask.getbbox()
        if r["kind"]=="skin":
            # Keep the grain and local relief. Prevent the synthesis from
            # redrawing a calf, sock or hem across a narrow edit boundary.
            active=mask.crop(crop)
            source=np.asarray(base.crop(crop),dtype=float)
            draft=np.asarray(generated.crop(crop),dtype=float)
            mix=source+.18*np.clip(draft-source,-60,60)
            median=np.median(mix[np.asarray(active)>0],axis=0)
            offset=np.clip(np.subtract(r["target"],median),-120,120)
            pixels=np.clip(np.rint(mix+offset),0,255).astype("uint8")
            out.paste(Image.fromarray(pixels),crop,active)
            continue
        if r["kind"]=="palette":
            from . import multi_shot
            active=mask.crop(crop)
            mix=multi_shot.align(base.crop(crop),generated.crop(crop),active,r)
            out.paste(mix,crop,active)
            continue
        # Preserve the wet edge in cloth and the existing contour at the toe.
        fabric=r["kind"]=="cloth"
        mix=Image.blend(base.crop(crop),generated.crop(crop),.52 if fabric else .3)
        active=mask.crop(crop)
        if fabric:
            offset=[r["clean"]-r["target"][0]*r["span"]-F.luminance(mix,active)]*3
        else:
            offset=np.subtract(r["target"],ImageStat.Stat(mix,active).median[:3])
        limit=30 if fabric else 18
        shift=np.clip(offset,-limit,limit)
        lut=[min(255,max(0,i+round(d))) for d in shift for i in range(256)]
        out.paste(mix.point(lut),crop,active)
    return out


def compare_file(path,data):
    with Image.open(path) as im:
        return assess(im.convert("RGB"),data["regions"])


def lost_checks(prior,current):
    return [k for k,value in prior.items() if
            (value=="match" and current.get(k)!="match") or
            (value!="discrepancy" and current.get(k)=="discrepancy")]


def retry_strength(before,after):
    deltas=[]
    for a,b in zip(before,after):
        if a["within"] or b["within"]:
            continue
        wanted=np.subtract(a["target"],a["value"])
        remaining=np.subtract(a["target"],b["value"])
        deltas.append(float(remaining@wanted)/max(float(wanted@wanted),1e-8))
    return round(float(np.clip(1+.6*np.mean(deltas),.45,1.65)),3) if deltas else 1.
