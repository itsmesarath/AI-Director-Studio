"""Translate a verified camera-local depth field into an Ideogram crop, paint guide and edit matte."""
import re
import numpy as np
from PIL import Image,ImageChops,ImageStat,ImageOps,ImageFilter
from . import project as P, sequence as SQ, scene_memory as SM, reconstruction_math as RM
from . import cross_shot as X, geometry as G, spatial_direction as SD, visual_refs as VR


def footwear(match,depth,valid,mask,photo,source):
    parts=match["geometry"]["parts"]
    if len(parts)!=2 or {r["target"] for r in parts}!={"left","right"}:
        raise ValueError("Confirm both boots and their viewing directions first.")
    regions=SM.regions(match)
    if len(regions)!=2:
        raise ValueError("Too few reliable 3D matches on one foot.")
    frame=match["scene"]["frames"][1]
    # Project the two local 3D medians into this camera. Split between them,
    # then limit each matched silhouette to the depth of its own rubber surface.
    uv=[]
    for region in regions:
        ray=np.asarray(frame["lens"])@region["xyz"]
        uv.append(ray[0]/ray[2]/frame["w"])
    centers={part["target"]:u for part,u in zip(parts,uv)}
    if centers["right"]-centers["left"]<.07:
        raise ValueError("The feet overlap in this camera. Use manual selection.")
    split=sum(uv)/2
    selected=np.zeros_like(valid)
    x=(np.arange(depth.shape[1])+.5)/depth.shape[1]
    shape=np.asarray(mask.resize((depth.shape[1],depth.shape[0]),0))>0
    for part,region in zip(parts,regions):
        surface=shape & ((x<split) if part["target"]=="left" else (x>=split))
        error=np.abs(depth/region["xyz"][2]-1)
        keep=surface & valid & (error<=.10)
        if keep.sum()<max(24,surface.sum()*.55):
            raise ValueError("Too little consistent depth on one boot. Inspect the mask.")
        selected|=keep
    gate=Image.fromarray(selected.astype("uint8")*255).resize(mask.size,Image.Resampling.NEAREST)
    matte=ImageChops.multiply(mask,gate)
    preview=None
    srcmask=X.bitmap(match["source_mask"])
    def outsole(im,selection):
        x,y,r,d=selection.getbbox()
        rows=np.indices((selection.height,selection.width))[0]
        band=(np.asarray(selection)>0)&(rows>=d-(d-y)*.105)
        if band.sum()<30:
            return None
        # Ignore specular points while comparing outsole pigments.
        return np.percentile(np.asarray(im.resize(selection.size))[band],35,axis=0)
    prior,current=outsole(source,srcmask),outsole(photo,mask)
    # Some segmentations stop just above an existing dark sole. Check both
    # contact edges in the unedited image before applying a second band.
    trim=prior is not None and current is not None and prior.mean()<88 and current.mean()>prior.mean()+40
    if trim:
        yy,xx=np.indices((mask.height,mask.width))
        brightness=np.asarray(photo).mean(axis=2)
        height=mask.getbbox()[3]-mask.getbbox()[1]
        for half in (xx<split*mask.width,xx>=split*mask.width):
            part=(np.asarray(mask)>0)&half
            floor=np.max(np.where(part,yy,0),axis=0)
            top=np.min(np.where(part,yy,mask.height),axis=0)
            contact=(floor-top>.44*height)&(yy-floor<height*.09)&(yy-floor>=-height*.08)
            if contact.sum()<30 or np.mean(brightness[contact]<85)>.35:
                trim=False
    if trim:
        # Do not let a differently framed reference donate a second sock or toe.
        yy,xx=np.indices((mask.height,mask.width))
        area=np.asarray(matte)>0
        keep=np.zeros_like(area)
        pixels=np.asarray(photo).astype(float)
        for half in (xx<split*mask.width,xx>=split*mask.width):
            part=area&half
            ys=yy[part]
            floor=np.max(np.where(part,yy,0),axis=0)
            height=ys.max()-ys.min()+1
            offset=(yy-np.maximum(floor,ys.max()-.04*height))/height
            keep|=part&(offset>=-.175)
            sole=part&(offset>=-.085)
            pixels[sole]=prior*.77+pixels[sole]*.23
        matte=Image.fromarray(keep.astype("uint8")*255)
        preview=X.encode(Image.fromarray(pixels.astype("uint8")))
    guide=dict(match["frame"],cross=SQ.digest(match))
    query=match["stamp"]["query"]
    cue=("Paint the "+query+" in image 1 to match the rubber color, trim and sole design of image 2. "
         "Trace the distinct lower sole band from image 2 around the base of each toe with wet highlights. "
         "Keep both toe directions, shaft heights and the existing small rounded proportions. "
         "Preserve the feet's contact with the paving, their spacing and reflections. ")
    ratio=match["scene"]["measurements"].get("screen_left_to_right_depth")
    if ratio:
        cue+=("Both feet are at comparable depth." if .90<=ratio<=1.11 else
              "The foot on screen "+("left" if ratio<1 else "right")+" is closer.")
    if trim:
        cue=("Refine just the thin dark rubber outsole bands already in image 1, matching the color of image 2. "
             "One continuous narrow strip along the base of each boot in the original illustration style. "
             "Preserve the exact yellow uppers, curved toe silhouettes, contact shadows, reflections, socks and spacing.")
    return guide,cue,matte,dict(surfaces=regions,sole_only=bool(trim),retained=round(float(selected.sum()/shape.sum()),3)),preview


def shoulder(match,depth,valid,mask,photo,opening):
    g=match["geometry"]
    if not g.get("axis") or not g.get("expected") or g.get("view") not in ("front","back"):
        raise ValueError("Confirm the shoulder and camera side first.")
    if not re.search(r"\bshoulder\b",opening,re.I) or not re.search(r"\b(?:wet|rain|damp|soak\w*)\b",opening,re.I):
        raise ValueError("Use a wet shoulder insert with a directed side.")
    # Canonical working view has the outer sleeve on the right. Only the local
    # shirt contour is used. A conflicting earlier crop must never be attached.
    reverse=g["visible"]=="left"
    screen=G.screen(g["expected"],g["view"])
    h,w=depth.shape
    shape=np.asarray(mask.resize((w,h),0))>0
    if reverse:
        shape,depth,valid=[np.fliplr(a) for a in (shape,depth,valid)]
    neck=1-g["axis"] if reverse else g["axis"]
    upper=SM.regions(match)
    if not upper:
        raise ValueError("Check upper garment depth.")
    z=upper[0]["xyz"][2]
    band=shape&valid&(np.abs(depth/z-1)<.18)
    samples=[]
    for i in range(w):
        ys=np.flatnonzero(band[:,i])
        if len(ys)>6 and i/w>neck+.04:
            samples.append(((i+.5)/w,(ys[0]+.5)/h))
    if len(samples)<w*.17:
        raise ValueError("The shoulder contour is uncertain.")
    x,y=min(samples,key=lambda pt:pt[1]-.94*pt[0]*w/h)
    span=x-neck
    if span<.15 or x>.93 or y>.55:
        raise ValueError("No distinct outer shoulder in the measured garment.")
    s=SD.clamp(1.38*span,.28,.84)
    cx=SD.clamp(x-.18*s,s/2,1-s/2)
    cy=SD.clamp(y+.035*s,s/2,1-s/2)
    guide=SD.frame(1-cx if reverse else cx,cy,s,screen!=g["visible"])
    anchor=(x-cx)/s+.5
    def point(a,b):
        return [round(float(SD.clamp(a if screen=="right" else 1-a)),5),round(float(SD.clamp(b)),5)]
    def edge(a):
        col=round((cx+(a-.5)*s)*w)
        rows=np.flatnonzero(shape[:,max(0,col-1):col+2].any(axis=1))
        return SD.clamp((rows[0]/h-cy)/s+.5) if rows.size else 1
    ridge=[(i/80,edge(i/80)) for i in range(81)]
    if not .13<edge(anchor)<.66 or edge(0)>.6:
        raise ValueError("Insufficient clearance around the shoulder.")
    def zone(role,color,path):
        guide["zones"].append(dict(role=role,color=color,points=[point(a,b) for a,b in path]))
    cap=[(0,0),(1,0)]
    zone("background","#b1b8b8",cap+[(a,b+.004) for a,b in ridge[::-1]])
    canopy="umbrella" in opening.lower() and bool(re.search(r"outside|exposed|beyond|uncovered",opening,re.I))
    if canopy:
        reach=anchor*.71
        top=min(edge(0)*.78,edge(reach)*.65,.24)
        if top<.065:
            raise ValueError("The rim needs more headroom.")
        zone("canopy","#203454",[(0,0),(anchor,0),(reach*1.12,top*.6),(reach,top),(.2,top*.76),(0,top*.96)])
    line=[(a,b) for a,b in ridge if anchor-.33<=a<=anchor+.06 and b<edge(anchor)+.10]
    if len(line)<10:
        raise ValueError("No continuous rain-facing seam.")
    # Derive damp pigment from the actual garment and taper it down its projected surface.
    rgb=ImageStat.Stat(photo,mask).median
    tint="#"+"".join(f"{round(c*f):02x}" for c,f in zip(rgb,(.67,.76,.86)))
    wash=[(a,b+.013+.09*np.sin(np.pi*i/(len(line)-1))**.72) for i,(a,b) in enumerate(line)]
    zone("fabric",tint,[(a,b+.005) for a,b in line]+wash[::-1])
    guide["points"]=[point(a,b) for a,b in cap+[(a,b+.18) for a,b in ridge[::-1]]]
    cue=("Intimate shoulder insert. "+opening.strip().rstrip(".")+". The actor's own "+g["expected"]+
         " shoulder is on screen "+screen+". Resolve the grey wash as softly out-of-focus rain. "
         "Show an irregular damp stain following the curved shoulder seam, with tiny droplets soaking into the fabric. "
         "Retain the original stitching, brushwork, paper grain and light.")
    if canopy:
        cue+=" Show just a cropped umbrella rim in the opposite upper corner. Leave air and falling rain between rim and shoulder."
    return guide,cue,None,dict(surfaces=upper,screen=screen,axis=g["axis"],anchor=point(anchor,edge(anchor)))


def texture(photo,mask,guide):
    """Use measured shirt edges, an actual rim fragment and the plate's paper grain."""
    from . import director_mark
    w,h=photo.size
    x,y,s=(guide[k] for k in ("x","y","scale"))
    tile=photo.crop((round(w*(x-s/2)),round(h*(y-s/2)),round(w*(x+s/2)),round(h*(y+s/2))))
    work=tile.resize((w,h),Image.Resampling.LANCZOS)
    if guide["mirror"]:
        work=ImageOps.mirror(work)
    # Pick a neutral uncovered patch away from foreground pigment.
    rgb=np.asarray(photo).astype(float)
    rr,gg,bb=rgb.transpose(2,0,1)
    free=np.asarray(mask)==0
    neutral=free&(rgb.max(axis=2)-rgb.min(axis=2)<30)&(gg>115)&(gg<229)
    n=max(8,w//7)
    candidates=[(neutral[j:j+n,i:i+n].mean(),i,j) for j in range(0,h//2,n//2) for i in range(0,w-n,n//2)]
    score,u,v=max(candidates)
    if score<.60:
        raise ValueError("No unobstructed rain background. Use the manual spatial editor.")
    iy,ix=np.indices((h,w))
    # Reflect the chosen texture patch at the boundary, with low amplitude displacement.
    def reflect(t):
        return np.abs(t.astype(int)%(2*n-2)-(n-1))
    yy=reflect(iy*.74+6*np.sin(.043*ix))
    xx=reflect(ix*.77+6*np.sin(.025*iy))
    back=rgb[v+yy,u+xx]
    base=np.median(rgb[neutral],axis=0)
    back=base+(back-np.median(back,axis=(0,1)))*.68
    background=Image.fromarray(np.clip(back,0,255).astype("uint8"))
    roles={z["role"]:director_mark.region(z["points"],(w,h))[0] for z in guide["zones"]}
    if "canopy" in roles:
        # Keep the existing umbrella fabric on the original side of the frame.
        dark=(bb-rr>12)&(gg<119)&free&(iy<h*.66)
        ys,xs=np.where(dark)
        if len(ys)<w*h*.015:
            raise ValueError("A clear navy canopy edge is needed for this insert.")
        dense=np.flatnonzero(dark.sum(axis=1)>.11*w)
        if not len(dense):
            raise ValueError("Choose a wider view of the umbrella.")
        tip=int(dense[-1])
        bottom=xs[(ys>=tip-4)&(ys<=tip)]
        center=float(np.median(bottom))
        a,b,c,d=roles["canopy"].getbbox()
        side=a==0
        width=c-a
        # The visible sliver includes the original seam and tip below it.
        scale=max(1.,width/max(1,np.percentile(xs,93)-np.percentile(xs,7)),width*.37/max(1,center if side else w-center))
        focus=a+width*(.36 if side else .64)
        d=round(d*.74)
        srcx=np.rint(center+(ix-focus)/scale).astype(int)
        delta=(ix-focus)/width*(1 if side else -1)
        srcy=np.rint(tip+(iy-d+np.maximum(0,delta)**2*d*2.7+np.maximum(0,-delta)*d*.55)/scale).astype(int)
        valid=(srcx>=0)&(srcx<w)&(srcy>=0)&(srcy<h)
        q=np.clip(srcy,0,h-1),np.clip(srcx,0,w-1)
        available=valid & dark[q] & (iy<=d+4) & ((ix<c) if side else (ix>=a))
        # Taper the corner along the planned arc, allowing the actual tip to project below it.
        corner=np.asarray(roles["canopy"])>0
        reach=available & (srcy<=tip+2)
        if np.count_nonzero(reach)<.35*np.count_nonzero(corner):
            raise ValueError("Canopy is occluded. Inspect the rim in the source.")
        matte=Image.fromarray(reach.astype("uint8")*255).filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.MinFilter(15))
        background.paste(Image.fromarray(rgb[q].astype("uint8")),(0,0),matte.filter(ImageFilter.GaussianBlur(1)))
    work.paste(background,(0,0),roles["background"].filter(ImageFilter.GaussianBlur(1.6)))
    stain=roles["fabric"].filter(ImageFilter.GaussianBlur(max(2,w*.023)))
    tint=Image.fromarray((np.asarray(work)*[.79,.85,.92]).astype("uint8"))
    work.paste(tint,(0,0),stain)
    return X.encode(work)



def plan(root,p,sid):
    detail=SM.latest(root,p,sid)
    if not detail:
        raise ValueError("Match this approved detail with an earlier shot and measure its depth first.")
    shot=p["shots"][sid]
    v=SQ.approved(shot["still"])
    req=detail["request"]
    stamp,earlier=X.identity(p,sid,v,req["source"],req["item"],req["query"])
    saved=SM.recall(root,p,stamp,req["orientation"])
    if not saved:
        raise P.Conflict("The match changed. Rebuild the detail.")
    m=saved["match"]
    z,ok=RM.unpack(m["scene"]["frames"][1])
    mask=X.bitmap(m["mask"])
    kind=m["geometry"].get("kind")
    preview=None
    with Image.open(VR.verified(root,p["name"],v)) as im:
        photo=im.convert("RGB").resize(mask.size)
    if kind=="feet" and not saved.get("blocked"):
        with Image.open(VR.verified(root,p["name"],earlier)) as original:
            guide,cue,matte,info,preview=footwear(m,z,ok,mask,photo,original.convert("RGB"))
    elif kind=="torso":
        guide,cue,matte,info=shoulder(m,z,ok,mask,photo,shot.get("opens",""))
        preview=texture(photo,mask,guide)
    else:
        raise ValueError("Use a measured shoulder or a complete footwear pair.")
    if preview:
        info["texture"]=SQ.digest(preview)
    info.update(model=m["scene"]["model"],kind=kind,match=SQ.digest(m),camera="target only")
    encoded=X.encode(matte) if matte else None
    guide["depth_key"]=SQ.digest([SM.detail_key(p,stamp,req["orientation"]),info,guide,encoded])
    return dict(guide=guide,change=cue[:700],reference="",depth=info,mask=encoded,preview=preview,n=v["n"],sha256=v["sha256"])


def bind(root,p,sid,v,guide):
    card=plan(root,p,sid)
    if (card["n"]!=v["n"] or card["sha256"]!=v["sha256"] or
            card["guide"]!=guide):
        raise P.Conflict("The 3D guide changed. Reopen scene memory.")
    return card
