"""Anatomical and clothing geometry from verified, paired character views."""
import numpy as np
from PIL import Image,ImageChops
from . import character_regions as C, adaptive_depth as A, scene_memory as SM
from . import sequence as SQ, visual_refs as VR, still_review as R, cross_shot as X
from . import geometry, director_mark

def profile(pair,cuff,shoe):
    """Use fabric thickness across the middle half, not the height of a box around a curved edge."""
    s=C.mask_of(cuff)
    b=C.mask_of(shoe)
    leg=np.asarray(pair["mask"].resize(s.shape[::-1],0))>0
    cols=np.flatnonzero(s.any(0)&b.any(0))
    if len(cols)<13 or not leg.any():
        return
    mid=cols[len(cols)//4:3*len(cols)//4]
    span=int(np.ptp(np.nonzero(b)[0]))
    h=float(np.median(s[:,mid].sum(0)))
    if h<6 or span<32 or np.median(b[:,mid].sum(0))<.55*span:
        return
    width=np.percentile(leg.sum(1)[leg.any(1)],75)
    shaft=np.percentile(b.sum(1)[b.any(1)],50)
    # The upper leg may be cropped. Only measure width where actually visible.
    return dict(height=h/span,span=span,calf=float(width/max(shaft,1)),cols=mid,
                cuff=s,shoe=b,leg=leg,cloth=pair["cloth"],skin=pair["tone"])


def profiles(frame,ref,anchors=None):
    item=C.footwear_query(ref["query"])[2]
    pair=C.lower(frame,anchors,item,ref["design"]["rgb"])
    if pair:
        data=[profile(*a) for a in zip(pair,C.candidates(frame[1],"white sock"),C.candidates(frame[1],item))]
        if len(data)==2 and all(data):
            return data


def consensus(design,sources):
    if not design:
        return None,{}
    def mean(pair,field):
        return float(np.mean([r[field] for r in pair]))
    baseline=mean(design,"height")
    keep={sid:pair for sid,pair in sources.items() if pair and
          all(.66<=r["height"]/baseline<=1.45 for r in pair)}
    if len(keep)<2:
        return None,keep
    return {f:float(np.median([mean(pair,f) for pair in [design,design,*keep.values()]]))
            for f in ("height","calf")},keep


def contour(p,label,target):
    cuff,leg=p["cuff"],p["leg"]
    valid=cuff.any(0)&leg.any(0)
    cols=np.flatnonzero(valid)
    if len(cols)<35 or len(cols)<.8*cuff.any(0).sum() or p["span"]<100:
        return
    top=cuff.argmax(0)[cols]
    bottom=len(cuff)-cuff[::-1].argmax(0)[cols]
    # Fit the two curved edges independently, suppressing single-column outliers.
    def smooth(a):
        return np.median(np.lib.stride_tricks.sliding_window_view(np.pad(a,3,mode="edge"),7),axis=1).astype(int)
    top=smooth(top)
    bottom=smooth(bottom)
    room=top-leg.argmax(0)[cols]
    if np.percentile(room,15)<14 or np.median(bottom-top)<15:
        return
    start=top-np.minimum(np.maximum(0,room-2),np.minimum(45,np.ceil((bottom-top)*.72).astype(int)))
    y=np.arange(len(cuff))[:,None]
    mask=np.zeros_like(cuff)
    # SAM may leave an unclassified line between independently traced skin
    # and cloth. Bridge only a short gap with confirmed material on both sides.
    last=len(leg)-leg[::-1,cols].argmax(0)
    first=cuff[:,cols].argmax(0)
    bridge=(y>=last)&(y<first)&(first-last<=4)
    mask[:,cols]=(y>=start)&(y<bottom)&((cuff|leg)[:,cols]|bridge)&~p["shoe"][:,cols]
    if mask.sum()<600 or np.linalg.norm(p["cloth"]-p["skin"])<60:
        return
    matte=A.binary(mask)
    matte.thumbnail((768,768),Image.Resampling.NEAREST)
    return dict(kind="cuff",edge_version=2,label=label,unit="% of boot height",target=[round(target*100,2)],
                tolerance=4.,mask=X.encode(matte),shape=list(cuff.shape),cols=cols.tolist(),
                mid=p["cols"].tolist(),start=start.tolist(),top=top.tolist(),bottom=bottom.tolist(),
                span=p["span"],fraction=round(target/p["height"],4),
                cloth=p["cloth"].tolist(),skin=p["skin"].tolist())


def measure(image,r):
    """Re-estimate fabric coverage from actual output pixels at the original boot rim."""
    h,w=r["shape"]
    rgb=np.asarray(image.resize((w,h)),dtype=float)
    sock,skin=np.array(r["cloth"]),np.array(r["skin"])
    axis=sock-skin
    mid=np.intersect1d(r["cols"],r["mid"])
    if len(mid)<10 or axis@axis<3600:
        raise ValueError("Insufficient fabric contrast for verification.")
    evidence=((rgb[:,mid]-skin)@axis)/(axis@axis)
    y=np.arange(h)[:,None]
    low=np.interp(mid,r["cols"],r["start"])
    high=np.interp(mid,r["cols"],r["bottom"])
    thickness=((evidence>.5)&(y>=low)&(y<high)).sum(0)
    return [round(float(100*np.median(thickness)/r["span"]),2)]


def residual_edge(image,r):
    """Fraction of the former boundary still reading as sock inside the calf."""
    h,w=r["shape"]
    sy,sx=image.height/h,image.width/w
    columns=np.arange(int(r["mid"][0]*sx),int(r["mid"][-1]*sx))
    edge=np.interp(columns/sx,r["cols"],r["top"])*sy
    radius=max(1,round(2*sy))
    ys=np.clip(np.rint(edge[None,:]+np.arange(-radius,radius+1)[:,None]).astype(int),0,image.height-1)
    sample=np.asarray(image)[ys,columns]
    axis=np.subtract(r["cloth"],r["skin"])
    evidence=((sample-r["skin"])@axis)/(axis@axis)
    return round(float(np.mean(evidence.max(0)>.44)),3)


def reshape(photo,r,generated=None,strength=1.):
    """Guide the fold along each fabric column. Keep its curved boot rim fixed."""
    matte=X.bitmap(r["mask"]).resize(photo.size,0)
    box=matte.getbbox()
    x0,y0,x1,y1=box
    sy=photo.height/r["shape"][0]
    sx=photo.width/r["shape"][1]
    cols=(np.arange(x0,x1)+.5)/sx-.5
    start,edge,end=[np.interp(cols,r["cols"],r[k])*sy for k in ("start","top","bottom")]
    scale=np.clip(1-strength*(1-r["fraction"]),.42,1.)
    dest=end-scale*(end-edge)
    yy=np.arange(y0,y1)[:,None]+.5
    source=np.where(yy<dest,start+(yy-start)*(edge-start)/np.maximum(1,dest-start),
                    end-(end-yy)/scale)
    source=np.where((yy<start)|(yy>=end),yy,source)
    source=np.clip(source-.5,0,photo.height-1)
    top=source.astype(int)
    mix=(source-top)[...,None]
    pixels=np.asarray(photo.crop((x0,0,x1,photo.height)))
    xx=np.arange(x1-x0)
    out=pixels[top,xx]*(1-mix)+pixels[np.minimum(top+1,photo.height-1),xx]*mix
    if generated is not None:
        # Keep new brush detail without letting diffusion move the protected contour.
        out+=.22*np.clip(np.asarray(generated.crop(box))-out,-50,50)
    photo.paste(Image.fromarray(np.clip(np.rint(out),0,255).astype("uint8")),box,matte.crop(box))


def upper(p,sid,v,frame,geo):
    """Transport the source orientation through the actual saved crop and mirror."""
    shots=p["shots"][sid]["still"]["versions"]
    while True:
        rev=(v.get("provenance") or {}).get("revision") or {}
        if rev.get("depth_guidance"):
            break
        v=next((x for x in shots if x["n"]==rev.get("parent") and x["n"]<v["n"]
                and x["sha256"]==rev.get("sha256")),None)
        if not v:
            return [C.note("Shoulder","No verified framing history.",True)]
    spec=rev["spatial_edit"]
    checks=[]
    if geo.get("visible") and geo.get("view"):
        side=geo["visible"]
        if spec["mirror"]:
            side="left" if side=="right" else "right"
        actual=geometry.screen(side,geo["view"])
        checks.append(C.note("Shoulder orientation",f"Framing history places the actor’s {actual} shoulder on screen {side}.",actual!=geo["expected"]))
    def one(label):
        rows=C.candidates(frame[1],label)
        if len(rows)==1 and rows[0]["score"]>=.3:
            return C.mask_of(rows[0])
    shirt=one("shirt")
    canopy=one("umbrella")
    band=next((z for z in spec["zones"] if z.get("role")=="fabric"),None)
    if shirt is not None and band:
        area=np.asarray(director_mark.region(band["points"],shirt.shape[::-1])[0])>0
        if area.any():
            coverage=float(shirt[area].mean())
            checks.append(C.note("Wet seam",f"{coverage:.0%} of the planned rain patch falls on shirt fabric.",coverage<.8))
            if canopy is not None:
                overlap=float(canopy[area].mean())
                checks.append(C.note("Umbrella placement",f"{overlap:.0%} of the wet patch is covered by the canopy.",overlap>.05))
    if not any(r["label"]=="Wet seam" for r in checks):
        checks.append(C.note("Wet seam","Could not isolate the shirt outline.",True))
    return checks

def coverage(card,status):
    # Keep previously observed body and hand discrepancies visible alongside fit.
    report=status.get("report") or {}
    for r in report.get("anatomy") or []:
        if r.get("axis") in ("limbs","balance","join","grip","accessory","insert"):
            card["checks"].append(C.note(r.get("label","Anatomy"),r.get("observation","Review the frame."),r.get("result")!="match"))


def plan(root,p,sid,runner=None):
    base=C.suggest(root,p,sid,runner)
    if base["available"]:
        raise ValueError("Check character regions and finish the skin correction first.")
    detail=SM.latest(root,p,sid)
    req=detail["request"]
    geo=detail["geometry"]
    v=R.current(p,sid,base["n"])
    ref=base["sequence"]
    lib=p["library"][req["item"]]
    selected=[r for r in C.accepted(ref) if r["id"] in base["used"]]
    items=[SQ.approved(lib),v]+[SQ.approved(p["shots"][r["id"]]["still"]) for r in selected]
    description=(lib.get("descriptions") or {}).get("FULL") or lib.get("description") or ""
    feet=geo["kind"]=="feet"
    query=C.footwear_query(ref["query"],description) if feet else C.UPPER
    frames,key=C.detect(root,p,items,query,runner)
    checks=[]
    result=dict(n=v["n"],sha256=v["sha256"],sequence=ref,checks=checks,used=base["used"],
                locked=base["locked"]+base["before"],before=[],available=False)
    if not feet:
        checks.extend(upper(p,sid,v,frames[1],geo))
        checks.extend(r for r in base["checks"] if r["label"]=="Collar")
        return dict(result,summary="Checked the saved framing against the shoulder and canopy. Review occluded details by eye.")
    design=profiles(frames[0],ref,ref["design"]["boxes"])
    current=profiles(frames[1],ref)
    references={r["id"]:profiles(frame,ref,r["boxes"]) for r,frame in zip(selected,frames[2:])}
    target,kept=consensus(design,references)
    result["used"]=list(kept)
    if not current or target is None:
        return dict(result,summary="The leg, cuff and boot contours need a clearer design and two matching views. Review manually.")
    sides={part["target"]:part["side"] for part in geo["parts"]}
    z=[r["xyz"][2] for r in detail["regions"]]
    even=len(z)==2 and min(z)>0 and max(z)/min(z)<1.15
    safe=even
    regions=[]
    for i,profile0 in enumerate(current):
        side=sides[("left","right")[i]].title()
        calf=profile0["calf"]/target["calf"]
        scale=profile0["height"]/target["height"]
        checks.append(C.note(side+" leg width",f"{calf:.2f}× the usual leg-to-boot width ratio.",not .74<calf<1.32))
        if not .65<calf<1.45:
            safe=False
        checks.append(C.note(side+" cuff",f'{profile0["height"]:.1%} of boot height · typical {target["height"]:.1%}',not .68<scale<1.42))
        if 1.42<=scale<=2.5:
            region=contour(profile0,side+" cuff",target["height"])
            if region:
                regions.append(region)
        elif not .68<scale<1.42:
            safe=False
    wide=sum(r["review"] and r["label"].endswith("cuff") for r in checks)
    if not wide:
        return dict(result,summary="Both folded cuffs are in range. No fabric edit needed.")
    if not safe or len(regions)!=wide:
        return dict(result,summary="The view or outline is uncertain. Check the proportions manually.")
    mask=X.bitmap(regions[0]["mask"])
    if len(regions)==2:
        other=X.bitmap(regions[1]["mask"])
        if ImageChops.multiply(mask,other).getbbox():
            return dict(result,summary="Overlapping cuffs. Review the pose manually.")
        mask=ImageChops.lighter(mask,other)
    before=A.compare_file(frames[1][0],dict(regions=regions))
    if any(a["value"][0]<=a["target"][0]+a["tolerance"] for a in before):
        return dict(result,summary="Color and edge measurements disagree. Inspect the cuffs before editing.")
    st,_=X.identity(p,sid,SQ.approved(p["shots"][sid]["still"]),req["source"],req["item"],req["query"])
    data=dict(fit=key,series=ref["key"],regions=regions,before=before,used=list(kept),locked=result["locked"])
    token=SQ.digest(["fit-1",SM.detail_key(p,st,req["orientation"]),v["sha256"],v["n"],data])
    cue=("Keep the low white rolled cuffs directly above the boot rims, about 15 percent of each visible boot height. "
         "Continue the same skin, brushwork, shading and calf contours down to the new fold. "
         "Do not move the boots, ankles, soles, ground, reflections or camera.")
    guide=dict(fit=key,sequence=ref["key"],adaptive=token,x=.5,y=.5,scale=1,mirror=False,
               points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    return dict(result,available=True,before=before,guide=guide,change=cue,reference="",mask=X.encode(mask),correction=data,
                summary="Lower the sock folds along the existing boot rims. Keep the leg width and footwear fixed.")


def suggest(root,p,sid,runner):
    if not SM.latest(root,p,sid):
        from . import cast_fit
        return cast_fit.plan(root,p,sid,runner)
    card=plan(root,p,sid,runner)
    if not card["available"]:
        return card
    for v in reversed(p["shots"][sid]["still"]["versions"]):
        rev=(v.get("provenance") or {}).get("revision") or {}
        spec=rev.get("spatial_edit") or {}
        if (v.get("status")!="draft" or rev.get("parent")!=card["n"] or rev.get("sha256")!=card["sha256"]
                or spec.get("fit")!=card["guide"]["fit"] or not A.same_mask(spec.get("adaptive_mask"),card["mask"])
                or spec.get("adaptive")!=A.saved_key(root,p,sid,rev,card)):
            continue
        path=VR.verified(root,p["name"],v)
        readings=A.compare_file(path,card["correction"])
        if A.progress(card["before"],readings)=="within":
            parent=R.current(p,sid,card["n"])
            A.F.measure(VR.verified(root,p["name"],parent),path,spec)
            checks=[r for r in card["checks"] if not r["label"].endswith("cuff")]
            return dict(n=v["n"],sha256=v["sha256"],available=False,before=readings,checks=checks,
                        **{k:card[k] for k in ("sequence","used","locked")},
                        summary="Saved cuff correction. Check the new fold edges and leg contours before approval.")
    return card
