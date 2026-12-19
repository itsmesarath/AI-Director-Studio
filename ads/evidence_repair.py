"""Plan one reversible Ideogram repair from verified stills and a linked design."""
import re
import numpy as np
from PIL import Image, ImageChops, ImageFilter

from . import project as P, still_review as R, sequence as SQ, visual_refs as VR
from . import visual_evidence as V, visual_director as VD, adaptive_depth as A
from . import character_regions as C, cross_shot as X, scene_memory as SM


def compact(mask):
    image=A.binary(mask)
    image.thumbnail((768,768),Image.Resampling.NEAREST)
    return image


def mask_data(mask):
    return X.encode(compact(mask))


def darkness(image,region):
    band=X.bitmap(region["sample"])
    pixels=np.asarray(image.resize(band.size))[np.asarray(band)>0]
    return [round(100*float((pixels.max(axis=1)<90).mean()),2)]


def donor(root,p,sid,data):
    if not data.get("restore") and not any("contour" in r for r in data["regions"]):
        return
    approved=SQ.approved(p["shots"][sid]["still"])
    if not approved or approved["sha256"]!=data["approved"]:
        raise P.Conflict("The approved toe reference changed.")
    return V.rgb(VR.verified(root,p["name"],approved))


def condition(image,region,reference=None,generated=None):
    """Anchor a thin boundary to its original shape and retain local painted texture."""
    mask=X.bitmap(region["mask"]).resize(image.size,0)
    box=mask.getbbox()
    if region["restore"] or "contour" in region:
        if reference is None or reference.size!=image.size:
            raise P.Conflict("The boot reference no longer matches the frame.")
        patch=reference.crop(box)
        if "contour" in region:
            # Reconstruct the curve at output resolution. The compact permission
            # mask is deliberately wider and is never used as the painted edge.
            curve=region["contour"]
            x=(np.arange(box[0],box[2])+.5)*curve["width"]/image.width
            y=(np.arange(box[1],box[3])[:,None]+.5)*curve["height"]/image.height
            edge=np.interp(x,curve["columns"],curve["top"])
            weight=np.clip((y-edge)/1.45+.5,0,1)[...,None]
            rgb=np.asarray(patch,float)
            shade=np.clip((rgb.mean(2,keepdims=True)-120)*.33,-30,37)
            ink=np.clip(np.array(region["color"])+shade,8,86)
            patch=Image.fromarray(np.uint8(rgb*(1-weight)+ink*weight))
    else:
        px=np.asarray(image.crop(box),float)
        grain=px.mean(axis=2)
        grain=grain-np.asarray(image.crop(box).convert("L").filter(ImageFilter.GaussianBlur(2)))
        paint=np.array(region["color"])+np.clip(grain[...,None]*.45,-22,22)
        patch=Image.fromarray(np.uint8(np.clip(paint,0,255)))
    if generated is not None:
        # Keep high-frequency brushwork without admitting new edges outside the band.
        px=np.asarray(patch,float)
        delta=np.clip(np.asarray(generated.crop(box),float)-px,-54,54)
        patch=Image.fromarray(np.uint8(np.clip(px+.32*delta,0,255)))
    image.paste(patch,box,mask.crop(box))


def contour(foot,band,pixels,target):
    """Trace a continuous outsole parallel to a complete, front-facing toe."""
    ink=(pixels.max(2)<90)&band
    if ink.sum()<40 or foot[:,0].any() or foot[:,-1].any():
        return
    x=np.flatnonzero(band.any(0))
    if len(x)<32 or np.diff(x).max()>1:
        return
    h,w=band.shape
    bottom=h-np.argmax(band[::-1,x],0)
    span=np.ptp(np.flatnonzero(band.any(1)))
    mid=bottom[len(x)//6:-len(x)//6]
    if span<12 or np.ptp(mid)>.45*span or target>65:
        return
    radius=max(3,len(x)//20)
    kernel=np.hanning(2*radius+1)
    smooth=np.convolve(np.pad(bottom,radius,mode="edge"),kernel/kernel.sum(),"valid")
    top=smooth-(band.sum()/len(x))*target/100
    return dict(columns=(x+.5).tolist(),top=top.round(3).tolist(),width=w,height=h)


def sole_regions(approved,source,design,changed):
    if not all(V.aligned(a,b) for a,b in zip(approved["boots"],source["boots"])):
        return [],False
    pairs=[]
    for i,(a,b,ref) in enumerate(zip(approved["boots"],source["boots"],design["boots"])):
        sample=V.band(a|b,.8,1)
        refband=V.band(ref,.8,1)
        dark=lambda pixels,mask:float((pixels[mask].max(1)<90).mean()*100)
        old=dark(approved["pixels"],sample)
        now=dark(source["pixels"],sample)
        typical=dark(design["pixels"],refband)
        if not 30<=typical<=85:
            return [],False
        pairs.append((sample,refband,old,now,typical))
    restore=(changed<5 and all(abs(old-typical)<=15 for _,_,old,now,typical in pairs)
             and any(now-old>12 for _,_,old,now,typical in pairs))
    regions=[]
    for i,(sample,refband,old,now,typical) in enumerate(pairs):
        target=old if restore else typical
        extra={}
        if restore:
            if now-old<4:
                continue
            origin=approved["pixels"].astype(float)
            px=source["pixels"].astype(float)
            changed_pixels=(origin.max(2)-px.max(2)>30)&(origin.max(2)>100)&sample
            mask=(np.asarray(A.binary(changed_pixels).filter(ImageFilter.MaxFilter(5)))>0)&sample
        else:
            if typical-now<12 or now<12 or now<old-5:
                continue
            foot=approved["boots"][i]
            if changed>30 or (foot & source["boots"][i]).sum()<.92*(foot | source["boots"][i]).sum():
                continue
            curve=contour(foot,V.band(foot,.8,1),source["pixels"],typical)
            if not curve:
                continue
            extra["contour"]=curve
            mask=sample & foot
        if mask is None or mask.sum()<65:
            continue
        pigment=design["pixels"][refband]
        color=V.swatch(pigment[pigment.max(1)<90])
        regions.append(dict(kind="sole",label=("Screen left" if i==0 else "Screen right")+" sole",
                            mask=mask_data(mask),sample=mask_data(sample),color=color,restore=restore,
                            target=[round(target,2)],tolerance=3 if restore else 9,unit="% dark coverage",**extra))
    return regions,restore


def hold(version,text,before=None):
    return dict(n=version["n"],sha256=version["sha256"],available=False,summary=text,before=before or [])


def shoulder(root,p,sid,v,frames,selection,stamp):
    card=A.plan(root,p,sid)
    ancestor=v
    while ancestor["n"]>card["n"]:
        rev=(ancestor.get("provenance") or {}).get("revision") or {}
        parent=rev.get("parent")
        if type(parent)!=int or parent>=ancestor["n"] or not rev.get("adaptive_correction"):
            return hold(v,"No shared shoulder guide. Review framing before repair.")
        ancestor=R.current(p,sid,parent)
        if not ancestor or ancestor["sha256"]!=rev.get("sha256"):
            raise P.Conflict("The shoulder source changed.")
    if ancestor["n"]!=card["n"]:
        return hold(v,"This draft predates the saved rain guide.")
    data=card.get("correction")
    if not data:
        if card["n"]==v["n"]:
            return card
        return hold(v,"The original guide has no active fabric mask. Review this draft manually.")
    if not all(r["kind"]=="cloth" for r in data["regions"]):
        return hold(v,"The verified region is not a shoulder.")
    reading=A.compare_file(frames[1][0],data)
    if not all(x["within"] for x in reading):
        if card["n"]==v["n"]:
            card["guide"].update(evidence=selection,adaptive=SQ.digest(["evidence-cloth-1",card["guide"]["adaptive"],selection,stamp]))
            return card
        return hold(v,"The shoulder differs from its calibrated draft. Check the original rain guide.",reading)
    # A local tone check alone cannot establish anatomy or motion.
    return hold(v,"The shoulder seam is within the saved rain target. Keep the existing draft and review the crop by eye.",reading)


def plan(root,p,sid,selection,runner=None):
    if not isinstance(selection,dict) or set(selection)!={"item","versions"}:
        raise ValueError("Choose a cross-checked pair of stills.")
    nums=selection["versions"]
    key=selection["item"]
    if (not isinstance(nums,list) or len(nums)!=2 or any(type(n)!=int or n<1 for n in nums)
            or nums[0]==nums[1] or not isinstance(key,str)):
        raise ValueError("Choose two different versions and one linked design.")
    still=p["shots"][sid]["still"]
    approved=SQ.approved(still)
    if not approved or approved["n"] not in nums:
        raise ValueError("Compare the approved still with a draft before repairing.")
    n=next(n for n in nums if n!=approved["n"])
    v=R.current(p,sid,n)
    if not v or v["status"]!="draft":
        raise ValueError("Select an existing, non-rejected draft.")
    ancestor=v
    while ancestor["n"]!=approved["n"]:
        revision=(ancestor.get("provenance") or {}).get("revision") or {}
        parent=revision.get("parent")
        if type(parent)!=int or not approved["n"]<=parent<ancestor["n"]:
            return hold(v,"No shared approved source. Review the two views manually.")
        ancestor=R.current(p,sid,parent)
        if not ancestor or ancestor["sha256"]!=revision.get("sha256"):
            raise P.Conflict("The draft's source changed. Check its history.")
    VD._comparison(root,p,sid,"item:"+key)
    req=(SM.latest(root,p,sid) or {}).get("request",{})
    lib=p["library"][key]
    if req.get("item")!=key or lib.get("kind")!="person":
        return hold(v,"Check this character in 3D memory first. No reliable garment anchor.")
    selection=dict(item=key,versions=[approved["n"],n])
    prior=v["provenance"]["revision"]
    if (prior.get("spatial_edit") or {}).get("evidence"):
        spec=prior["spatial_edit"]
        if spec["evidence"].get("item")!=key:
            return hold(v,"The previous repair measured a different character. Review this draft manually.")
        path=VR.verified(root,p["name"],v)
        original=VR.verified(root,p["name"],R.current(p,sid,prior["parent"]))
        A.F.measure(original,path,spec)
        data=prior["adaptive_correction"]
        readings=A.compare_file(path,data)
        return hold(v,"Existing repair measured against its saved targets. Review the visual checks before approval.",readings)
    label=req["query"]
    feet=bool(re.search(r"\b(boots?|shoes?|sneakers?)\b",label,re.I))
    if not feet and not re.search(r"\b(shirt|shoulder|sleeve)\b",label,re.I):
        return hold(v,"No supported shoulder or footwear target in this comparison.")
    desc=(lib.get("descriptions") or {}).get("FULL") or lib.get("description") or ""
    query=C.footwear_query(label,desc) if feet else C.UPPER
    frames,stamp=C.detect(root,p,[approved,v,SQ.approved(lib)],query,runner)
    if not feet:
        return shoulder(root,p,sid,v,frames,selection,stamp)
    diff=V.difference([f[0] for f in frames[:2]])
    if diff is None:
        return hold(v,"Frame sizes differ. Register the views before repairing.")
    try:
        rows=[V.lower(f,query) for f in frames]
    except ValueError:
        return hold(v,"Could not verify both shoes and sock edges. Review manually.")
    regions,restore=sole_regions(*rows,V.percent(diff))
    if not regions:
        return hold(v,"No reliable sole correction. Check the crop and lighting by eye.")
    before=A.compare_file(frames[1][0],dict(regions=regions))
    mask=Image.new("L",X.bitmap(regions[0]["mask"]).size)
    for r in regions:
        part=X.bitmap(r["mask"])
        if ImageChops.multiply(part,mask).getbbox():
            return hold(v,"Overlapping feet. Check the pose manually.")
        mask=ImageChops.lighter(mask,part)
    fraction=mask.histogram()[255]/(mask.width*mask.height)
    if not .00015<fraction<.06 or all(x["within"] for x in before):
        return hold(v,"The proposed change is too small, too broad or already within range.",before)
    correction=dict(regions=regions,before=before,restore=restore,approved=approved["sha256"],evidence=stamp)
    token=SQ.digest(["evidence-sole-1",selection,correction,v["sha256"]])
    cue=("Restore one continuous rubber toe above a single dark outsole, following the original painted edge. Remove the extra dark stripe." if restore else
         "Continue the dark rubber outsole along the existing curved bottom edge of each boot. Keep a single continuous sole with natural painted texture.")
    cue+=" Keep the boot silhouette, socks, legs, paving, reflections, light and camera exactly fixed."
    guide=dict(evidence=selection,adaptive=token,x=.5,y=.5,scale=1,mirror=False,
               points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    return dict(n=n,sha256=v["sha256"],available=True,guide=guide,change=cue,reference="",
                before=before,mask=X.encode(mask),correction=correction,
                summary=f"Repair the toe and sole boundary in v{n}. Protect {100*(1-fraction):.2f}% of the frame.")


def suggest(root,p,sid,selection,runner=None):
    card=plan(root,p,sid,selection,runner)
    if not card.get("available") or "evidence" not in card["guide"]:
        return card
    for v in reversed(p["shots"][sid]["still"]["versions"]):
        rev=(v.get("provenance") or {}).get("revision") or {}
        spec=rev.get("spatial_edit") or {}
        if (v["status"]!="draft" or rev.get("parent")!=card["n"] or rev.get("sha256")!=card["sha256"]
                or spec.get("adaptive")!=card["guide"]["adaptive"] or not A.same_mask(spec.get("adaptive_mask"),card["mask"])):
            continue
        path=VR.verified(root,p["name"],v)
        original=VR.verified(root,p["name"],R.current(p,sid,card["n"]))
        A.F.measure(original,path,spec)
        readings=A.compare_file(path,card["correction"])
        progress=A.progress(card["before"],readings)
        if progress=="within":
            return hold(v,"A protected draft meets the measured targets. Review it before approval.",readings)
        return hold(v,"The previous attempt did not meet every target. Compare it with the original before retrying.",readings)
    return card
