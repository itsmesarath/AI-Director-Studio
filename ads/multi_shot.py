"""Color continuity across approved views of the same Library design and story state."""
import numpy as np
from PIL import Image,ImageChops,ImageFilter,ImageStat
from . import project as P, sequence as SQ, visual_refs as VR, scene_memory as SM
from . import adaptive_depth as A, cross_shot as X, vision26 as V, reconstruction_math as RM
from . import spatial_edit as E, still_review as R, continuity_review as MR, visual_memory as VM

WEIGHTS=np.asarray([.299,.587,.114])
VERSION="sequence-color-1"


def review_warning(status):
    """Keep the wider frame review separate from a passing material score."""
    report=status.get("report") or {}
    issue=report.get("reported_issue") or {}
    if issue.get("result") in ("discrepancy","unclear") and issue.get("evidence"):
        return issue["evidence"][:400]
    if report.get("result") in ("discrepancy","unclear") and report.get("observation"):
        return report["observation"][:400]
    return status.get("warning","")


def chroma(rgb):
    a=np.asarray(rgb,dtype=float)
    return a-(a@WEIGHTS)[...,None]


def material(rgb,reference):
    """Filter neutral paper, shade extremes, and pixels outside the Library hue."""
    a=np.asarray(rgb,dtype=float)
    y=a@WEIGHTS
    ref=np.asarray(reference)
    c=chroma(a)
    direction=chroma(ref)
    norm=np.linalg.norm(direction)
    if norm<7:
        raise ValueError("This material has too little color to match safely.")
    magnitude=np.linalg.norm(c,axis=-1)
    return ((c@direction>.87*magnitude*norm)&(magnitude>max(7,.42*norm))&
            (magnitude<norm*2.15)&(abs(y-ref@WEIGHTS)<64)&(y<237))


def consensus(design,rows):
    """One vote per approved shot. The fixed design gets two votes, independent of shot count."""
    colors=np.asarray([chroma(r["rgb"]) for r in rows])
    if len(colors)<2:
        raise ValueError("At least two independent approved views are needed.")
    ref=chroma(design)
    median=np.median(np.vstack([colors,ref,ref]),axis=0)
    distances=np.mean(abs(colors-median),axis=1)
    threshold=max(7.,min(18.,float(np.median(distances))*2.5))
    good=distances<=threshold
    if good.sum()<2 or np.mean(abs(median-ref))>15:
        raise ValueError("The approved views disagree on this material. Check the costume state.")
    for row,keep in zip(rows,good):
        if not keep:
            row["reason"]="Color outlier"
    # Clamp outlying views before estimating the target. Preserve each shot's own illumination.
    return chroma(np.median(np.vstack([colors[good],ref,ref]),axis=0))


def selected(p,sid,item,kind):
    order=P.film_order(p)
    focus="footwear" if kind=="feet" else "shoulder"
    state=SQ.state(p,sid,item)[0]
    index=order.index(sid)
    pool=[]
    for i,k in enumerate(order):
        if k==sid or item not in X.shared(p,k) or SQ.state(p,k,item)[0]!=state:
            continue
        sh=p["shots"][k]
        detail=VR._focus(sh)
        if detail and detail!=focus:
            continue
        v=SQ.approved(sh["still"])
        if not v or not R.valid_source(p,k,v["sha256"]) or v["width"]*v["height"]>24000000:
            continue
        cast=[a for a in X.shared(p,k) if p["library"][a]["kind"]=="person"]
        side=(sh.get("sides") or {}).get(item)
        if len(cast)>1 and (len(cast)!=2 or side not in ("left","right")):
            continue
        pool.append((i,k,v,side if len(cast)>1 else None))
    nearest=sorted(pool,key=lambda r:abs(r[0]-index))
    chosen=[]
    pixels=0
    seen={SQ.approved(p["shots"][sid]["still"])["sha256"],SQ.approved(p["library"][item])["sha256"]}
    for row in nearest:
        area=row[2]["width"]*row[2]["height"]
        if pixels+area>65000000 or row[2]["sha256"] in seen:
            continue
        seen.add(row[2]["sha256"])
        chosen.append(row)
        pixels+=area
        if len(chosen)==12:
            break
    return sorted(chosen)


def owned(rows,side,kind):
    if not side:
        return rows
    people=sorted((r["box"] for r in rows if r["label"]=="person" and r["score"]>=.60),
                  key=lambda b:b[0]+b[2]/2)
    if len(people)!=2:
        return []
    x,y,w,h=people[0 if side=="left" else 1]
    result=[]
    for r in rows:
        l,t,a,b=r["box"]
        u,v=l+a/2,t+b/2
        if x<=u<=x+w and y<=v<=y+h*1.04 and ((v-y)/h>.67)==(kind=="feet"):
            result.append(r)
    return result


def detect_frame(path,rows,side,label,kind,scores,anchors=None,design=None):
    rows=[r for r in owned(rows,side,kind) if r["label"]==label and r["score"]>=.28]
    candidates=[]
    with Image.open(path) as im:
        im=im.convert("RGB")
        for r in rows:
            x,y,w,h=r["box"]
            crop=im.crop(tuple(round(a*b) for a,b in zip((x,y,x+w,y+h),im.size*2)))
            if min(crop.size)<22:
                continue
            similarity=max(scores[r["index"]][i] for i in anchors) if anchors else 1.
            if similarity<(.60 if kind=="feet" else .48):
                continue
            rgb=np.asarray(crop.resize((112,112))).astype(float)
            if design is None:
                ok=(np.ptp(rgb,axis=-1)>10)&(rgb.mean(axis=-1)>45)&(rgb.mean(axis=-1)<237)
            else:
                ok=material(rgb,design)
            if ok.mean()<.14:
                continue
            color=np.median(rgb[ok],axis=0)
            candidates.append(dict(index=r["index"],box=r["box"],score=round(similarity,4),rgb=color.tolist()))
    candidates.sort(key=lambda c:-c["score"])
    if kind=="feet":
        if len(candidates)!=2:
            return
        a,b=[c["box"] for c in candidates]
        if abs(a[0]+a[2]/2-b[0]-b[2]/2)<.55*max(a[2],b[2]) or abs(a[1]-b[1])>max(a[3],b[3])*.55:
            return
    elif len(candidates)!=1:
        return
    return dict(boxes=[c["box"] for c in candidates],indices=[c["index"] for c in candidates],
                rgb=np.median([c["rgb"] for c in candidates],axis=0).round(1).tolist(),
                score=min(c["score"] for c in candidates))


def references(root,p,sid,match,runner=None):
    st=match["stamp"]
    item=st["item"]
    kind=match["geometry"]["kind"]
    label=X.G.detector_query(st["query"]).lower()
    bank=p["library"][item]
    design=SQ.approved(bank)
    views=selected(p,sid,item,kind)
    if len(views)<2:
        raise ValueError("Approve at least two other shots using this Library design and state.")
    if design["width"]*design["height"]>24000000:
        raise ValueError("Choose a smaller Library reference.")
    paths=[VR.verified(root,p["name"],v) for v in [design]+[v for _,_,v,_ in views]]
    models,versions=V.inventory()
    keys=("grounding","dino")
    timeline=VM.timeline(p)
    rows=[]
    for _,k,v,side in views:
        entry=timeline[k].get(item,{}).get("entry",{})
        rows.append(dict(id=k,n=v["n"],sha=v["sha256"],file=v["file"],title=p["shots"][k]["title"],side=side,
                         state={a:r["value"] for a,r in entry.items()}))
    identity=SQ.digest([VERSION,st,rows,[versions.get(k) for k in keys]])
    file=SM.path(root,p,"sequences",identity)
    saved=SM.read(file)
    if saved and saved.get("key")==identity:
        return saved
    if not runner:
        raise P.Conflict("The sequence or local models changed. Compare the shots again.")
    if not all(k in models for k in keys):
        raise ValueError("Install Grounding DINO and DINOv2 in Model Center.")
    report=V.invoke(dict(action="temporal",files=paths,models={k:models[k] for k in keys},
                         query=list(dict.fromkeys([label,"person","umbrella","white socks"]))),runner)
    if report.get("errors") or len(report.get("regions",[]))!=len(paths):
        raise ValueError("Could not measure the complete sequence locally.")
    scores=report["scores"]
    ref=detect_frame(paths[0],report["regions"][0],None,label,kind,scores)
    if not ref:
        raise ValueError("The Library sheet does not clearly show the requested material.")
    for row,path,found in zip(rows,paths[1:],report["regions"][1:]):
        result=detect_frame(path,found,row["side"],label,kind,scores,ref["indices"],ref["rgb"])
        if result:
            row.update(result)
        else:
            row["reason"]="Detail or owner uncertain"
    target=consensus(ref["rgb"],[r for r in rows if "rgb" in r])
    card=dict(key=identity,rows=rows,design=dict(ref,file=design["file"],n=design["n"],name=bank["name"]),
              target=target.round(3).tolist(),query=label)
    MR.guard(P.load(root,p["name"]),p)
    for v in [design]+[v for _,_,v,_ in views]:
        VR.verified(root,p["name"],v)
    SM.write(file,card)
    return card

def region_masks(m,spec,photo,ref):
    mask=X.bitmap(m["mask"])
    geometry=m["geometry"]
    coords=SM.regions(m)
    z,ok=RM.unpack(m["scene"]["frames"][1])
    rgb=np.asarray(photo.resize(mask.size))
    pigment=material(rgb,ref["design"]["rgb"])
    def surface(local,tol):
        return A.binary(ok&(abs(z/local["xyz"][2]-1)<tol)).resize(mask.size,0)
    if geometry.get("kind")=="torso":
        if not coords or not geometry.get("expected"):
            raise ValueError("Confirm shoulder orientation and depth before matching the shirt.")
        permitted=A.crop(ImageChops.multiply(mask,surface(coords[0],.18)),spec,mask.size)
        # Keep rain, rim, the new background and every previous paint zone locked.
        for zone in spec["zones"]:
            layer=E.director_mark.region(zone["points"],mask.size)[0].filter(ImageFilter.MaxFilter(9))
            permitted=ImageChops.subtract(permitted,layer)
        yield "Shirt", A.binary(pigment&(np.asarray(permitted)>0)), 2.8
    elif geometry.get("kind")=="feet" and len(coords)==2:
        _,split=A.split_views(m)
        yy,xx=np.indices(pigment.shape)
        for part,local in zip(geometry["parts"],coords):
            side=xx<mask.width*split
            if part["target"]=="right":
                side=~side
            pixels=side&(np.asarray(mask)>0)&(np.asarray(surface(local,.10))>0)
            if pixels.sum()<120:
                raise ValueError("Too little verified boot material.")
            heights=yy[pixels]
            pixels&=yy>heights.min()+.04*np.ptp(heights)
            # A horizontal cutoff leaves a strip of the old color on a curved
            # toe. Follow the actual dark outsole, including its painted edge.
            _,dark=A.contact(rgb,np.asarray(mask)>0,part["target"],split)
            pixels&=np.asarray(A.binary(dark).filter(ImageFilter.MaxFilter(5)))==0
            yield "Actor’s "+part["side"]+" boot", A.binary(pixels&pigment), 6.
    else:
        raise ValueError("Measure a full pair of boots or a shoulder first.")


def calibrate(image,m,spec,ref):
    regions=[]
    for label,mask,tol in region_masks(m,spec,image,ref):
        if mask.histogram()[255]<180:
            raise ValueError("Too few matching material pixels in "+label+".")
        colors=ImageStat.Stat(image,mask.resize(image.size,0)).median[:3]
        # Shift only the tint. Do not copy the other shot's brightness.
        target=np.clip(np.array(ref["target"])+np.dot(colors,WEIGHTS),0,255)
        regions.append(dict(kind="palette",label=label,target=target.round(1).tolist(),mask=X.encode(mask),tolerance=tol))
    return regions

def palette(frame,ref):
    # The first detection gives a loose Library hue. Refine the sample using
    # the same material filter as the actors, without background paper or skin.
    design=ref["design"]
    colors=[]
    with Image.open(frame) as im:
        for x,y,w,h in design["boxes"]:
            tile=im.crop(tuple(round(a*b) for a,b in zip((x,y,x+w,y+h),im.size*2)))
            pixels=np.asarray(tile.convert("RGB").resize((112,112))).astype(float)
            ok=material(pixels,design["rgb"])
            if ok.sum()>=100:
                colors.append(np.median(pixels[ok],axis=0))
    if not colors:
        raise ValueError("Check the original Library color.")
    design["rgb"]=np.median(colors,axis=0).tolist()
    samples=[r for r in ref["rows"] if r.get("rgb")]
    for r in samples:
        r.pop("reason",None)
    target=consensus(design["rgb"],samples)
    ref["target"]=target.round(3).tolist()
    used=[r for r in samples if not r.get("reason")]
    spread=[float(np.mean(abs(chroma(r["rgb"])-target))) for r in used]
    ref["margin"]=round(min(10.,1+float(np.percentile(spread,75))),2)
    ref["used"]=[r["id"] for r in used]


def align(base,generated,mask,region):
    # Extract the engine's local color texture without replacing the base lighting.
    active=np.asarray(mask)>0
    original=np.asarray(base)
    output=original.copy()
    src=original[active].astype(np.float32)
    new=np.asarray(generated)[active].astype(np.float32)
    variation=chroma(new)-chroma(src)
    tint=chroma(np.clip(variation,-15,15))*.22
    shift=chroma(np.asarray(region["target"])-np.median(src+tint,axis=0))
    shift=chroma(np.clip(shift,-29,29))
    output[active]=np.clip(np.rint(src+tint+shift),0,255).astype("uint8")
    return Image.fromarray(output)


def plan(root,p,sid,runner=None):
    detail=SM.latest(root,p,sid)
    if not detail:
        raise ValueError("Measure this detail against an approved earlier shot in 3D memory first.")
    req=detail["request"]
    sh=p["shots"][sid]
    st,_=X.identity(p,sid,SQ.approved(sh["still"]),req["source"],req["item"],req["query"])
    saved=SM.recall(root,p,st,req["orientation"])
    if not saved:
        raise P.Conflict("The cross-shot match changed.")
    match=saved["match"]
    token=SQ.digest(match)
    initial=A.original(p,sid,token)
    spec=initial["provenance"]["revision"]["spatial_edit"]
    local=A.suggest(root,p,sid)
    if local["available"]:
        raise ValueError("Correct the measured seam or sole first with Adaptive 3D correction.")
    v=R.current(p,sid,local["n"])
    path=VR.verified(root,p["name"],v)
    ref=references(root,p,sid,match,runner)
    design=SQ.approved(p["library"][st["item"]])
    palette(VR.verified(root,p["name"],design),ref)
    with Image.open(path) as im:
        photo=im.convert("RGB")
    regions=calibrate(photo,match,spec,ref)
    for r in regions:
        r["tolerance"]=max(r["tolerance"],ref["margin"])
    before=A.assess(photo,regions)
    active=[r for r,z in zip(regions,before) if not z["within"]]
    result=dict(n=v["n"],sha256=v["sha256"],before=before,available=bool(active),sequence=ref)
    if not active:
        return dict(result,summary="Material color is consistent with the approved sequence. No new draft needed.")
    mask=X.bitmap(active[0]["mask"])
    for r in active[1:]:
        mask=ImageChops.lighter(mask,X.bitmap(r["mask"]))
    tone=active[0]["target"]
    hue="#"+"".join(f"{round(c):02x}" for c in tone)
    cue=("Unify only the "+ref["query"]+" midtones with the established costume color "+hue+". "
         "Retain the original material grain, highlights, overcast light and shadows. "
         "Keep the silhouette, direction, placement, wet edges, contact points and surrounding details unchanged.")
    sources=[dict(id=r["id"],n=r["n"],sha=r["sha"]) for r in ref["rows"] if not r.get("reason")]
    data=dict(match=token,source=st["source"],design=st["design"],regions=regions,before=before,
              series=ref["key"],views=sources,approved=st["sha256"])
    key=SQ.digest(["sequence-1",SM.detail_key(p,st,req["orientation"]),v["sha256"],v["n"],data])
    guide=dict(adaptive=key,sequence=ref["key"],x=.5,y=.5,scale=1,mirror=False,
               points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    return dict(result,guide=guide,change=cue,reference="",mask=X.encode(mask),correction=data,
                summary="Match "+ref["query"]+" to "+str(len(sources))+" approved shots and the Library. Keep local lighting and existing depth locks.")


def suggest(root,p,sid,runner):
    card=plan(root,p,sid,runner)
    if not card["available"]:
        return card
    for v in reversed(p["shots"][sid]["still"]["versions"]):
        rev=(v.get("provenance") or {}).get("revision") or {}
        spec=rev.get("spatial_edit") or {}
        if (v.get("status")!="draft" or rev.get("parent")!=card["n"] or rev.get("sha256")!=card["sha256"]
                or spec.get("sequence")!=card["guide"]["sequence"] or not A.same_mask(spec.get("adaptive_mask"),card["mask"])
                or spec.get("adaptive")!=A.saved_key(root,p,sid,rev,card)):
            continue
        path=VR.verified(root,p["name"],v)
        readings=A.compare_file(path,card["correction"])
        if A.progress(card["before"],readings)=="within":
            parent=R.current(p,sid,card["n"])
            A.F.measure(VR.verified(root,p["name"],parent),path,spec)
            return dict(n=v["n"],sha256=v["sha256"],available=False,before=readings,sequence=card["sequence"],
                        summary="A saved draft matches the sequence color range. Review it before approval.")
    return card
