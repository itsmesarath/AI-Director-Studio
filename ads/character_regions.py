"""Cross-check adjacent costume regions on the latest verified 3D/sequence draft."""
import base64
import io
import re
import numpy as np
from PIL import Image,ImageChops
from . import project as P, sequence as SQ, visual_refs as VR, scene_memory as SM
from . import adaptive_depth as A, multi_shot as MS, cross_shot as X, vision26 as V
from . import still_review as R, continuity_review as MR

UPPER=["shirt","shirt collar","umbrella"]


def footwear_query(label,description=""):
    # Keep the shot's actual material and color rather than hardcoding one costume.
    singular=re.sub(r"\b(boot|shoe|sneaker)s\b",r"\1",label.lower())
    color=re.search(r"\b(blue|black|red|green|brown|grey|gray|pink|purple)\b[^.;]{0,40}\b(?:skirt|pinafore)\b",description.lower())
    return ["bare leg","white sock",singular,(color[1]+" " if color else "")+"skirt","umbrella"]


def detect(root,p,items,query,runner):
    """Cache per frame. Only approved views chosen by the identity pass are eligible."""
    models,versions=V.inventory()
    keys=("grounding","sam")
    paths=[VR.verified(root,p["name"],v) for v in items]
    records=[]
    for v in items:
        key=SQ.digest(["character-1",query,v["sha256"],[versions.get(k) for k in keys]])
        file=SM.path(root,p,"character",key)
        records.append((file,SM.read(file)))
    missing=[i for i,(_,r) in enumerate(records) if r is None]
    if missing:
        if not runner:
            raise P.Conflict("The character inputs changed. Compare the regions again.")
        if not all(k in models for k in keys):
            raise ValueError("Install Grounding DINO and SAM 2 in Model Center.")
        for start in range(0,len(missing),4):
            chunk=missing[start:start+4]
            result=V.invoke(dict(action="character",files=[paths[i] for i in chunk],query=query,
                                 models={k:models[k] for k in keys}),runner)
            if result.get("errors") or len(result.get("regions",[]))!=len(chunk):
                raise ValueError("Local character segmentation was incomplete.")
            MR.guard(P.load(root,p["name"]),p)
            for i,rows in zip(chunk,result["regions"]):
                VR.verified(root,p["name"],items[i])
                file=records[i][0]
                data=dict(rows=rows)
                SM.write(file,data)
                records[i]=(file,data)
    return [(path,r["rows"]) for path,(_,r) in zip(paths,records)],SQ.digest([f.stem for f,_ in records])


def mask_of(row):
    with Image.open(io.BytesIO(base64.b64decode(row["mask"],validate=True)),formats=["PNG"]) as im:
        if im.mode!="L" or max(im.size)>1024:
            raise ValueError("Invalid character segmentation.")
        return np.asarray(im)>0


def center(box):
    return box[0]+box[2]/2


def candidates(rows,label):
    return sorted((r for r in rows if r["label"]==label),key=lambda r:center(r["box"]))


def lower(frame,anchors=None,footwear="boot",design=None):
    path,rows=frame
    boots=candidates(rows,footwear)
    socks=candidates(rows,"white sock")
    if len(boots)!=2 or len(socks)!=2:
        return
    skirts=[r["box"] for r in rows if r["label"].endswith("skirt") and r["score"]>.42]
    if len(skirts)==2 and abs(center(skirts[0])-center(skirts[1]))>.65*max(b[2] for b in skirts):
        return
    if anchors and (len(anchors)!=2 or any(abs(center(r["box"])-center(b))>.40*b[2]
                                         for r,b in zip(boots,sorted(anchors,key=center)))):
        return
    if center(boots[1]["box"])-center(boots[0]["box"])<.65*max(r["box"][2] for r in boots):
        return
    pairs=[]
    for boot,sock in zip(boots,socks):
        bx,by,bw,bh=boot["box"]
        x,y,w,h=sock["box"]
        if (min(boot["score"],sock["score"])<.30 or abs(center(sock["box"])-center(boot["box"]))>.39*bw
                or not -.10<(by-y)/bh<.45 or not .07<h/bh<.55):
            return
        above=candidates(rows,"above cuff")+candidates(rows,"bare leg")
        leg=next((r for r in above if abs(center(r["box"])-center(sock["box"]))<.34*w
                  and .48*w<r["box"][2]<1.4*w and .1*bh<r["box"][3]<1.1*bh
                  and abs(r["box"][1]+r["box"][3]-y)<.7*h),None)
        if not leg:
            return
        foot,cuff,skin=map(mask_of,(boot,sock,leg))
        height,width=skin.shape
        if not pairs:
            with Image.open(path) as im:
                rgb=np.asarray(im.convert("RGB").resize((width,height))).astype(float)
        yy,xx=np.ogrid[:height,:width]
        # Never borrow a foot, pavement or the adjacent leg from a loose box.
        zone=(abs(xx/width-center(sock["box"]))<.59*w)&(yy/height<y+.6*h)
        skin=skin&zone&~cuff&~foot
        if skin.sum()<150 or cuff.sum()<75 or foot.sum()<250:
            return
        cloth=np.median(rgb[cuff],axis=0)
        tone=np.median(rgb[skin],axis=0)
        pigment=np.median(rgb[foot],axis=0)
        if (np.ptp(cloth)>40 or min(cloth)<145 or
                (design is not None and not MS.material(pigment,design)) or tone[0]-tone[2]<12):
            return
        mask=A.binary(skin)
        mask.thumbnail((768,768),Image.Resampling.NEAREST)
        pairs.append(dict(tone=tone,cloth=cloth,ratio=h/bh,mask=mask))
    if (np.max(abs(pairs[0]["tone"]-pairs[1]["tone"]))>42 or
            ImageChops.multiply(*[r["mask"] for r in pairs]).getbbox()):
        return
    return pairs


def normalized(pairs):
    # Exposure relative to a nearby neutral fabric, with one vote per view.
    return np.mean([r["tone"]+np.clip(210-r["cloth"]@MS.WEIGHTS,-18,18) for r in pairs],axis=0)


def target_for(design,sources):
    baseline=normalized(design)
    kept={k:pair for k,pair in sources.items() if pair and
          np.max(abs(normalized(pair)-baseline))<=30}
    if len(kept)<2:
        return None,kept
    return np.median([baseline,baseline]+[normalized(pair) for pair in kept.values()],axis=0),kept


def note(label,detail,check=False):
    return dict(label=label,detail=detail,review=bool(check))


def check_legs(frames,ref,geometry,footprint):
    footwear=footwear_query(ref["query"])[2]
    def sample(frame,anchors=None):
        return lower(frame,anchors,footwear,ref["design"]["rgb"])
    design=sample(frames[0],ref["design"]["boxes"])
    current=sample(frames[1])
    if not design or not current:
        return [],[note("Legs and socks","Two complete associations could not be verified.",True)],[]
    for r in candidates(frames[1][1],footwear):
        pixels=mask_of(r)
        known=np.asarray(footprint.resize(pixels.shape[::-1],0))>0
        if np.mean(known[pixels])<.65:
            return [],[note("Footwear","The boots moved outside the verified 3D footprint.",True)],[]
    target,kept=target_for(design,{r["id"]:sample(f,r["boxes"]) for f,r in zip(frames[2:],accepted(ref))})
    if target is None:
        return [],[note("Legs","Fewer than two approved views agree with the Library.",True)],list(kept)
    checks=[]
    regions=[]
    cuffs=[r for pair in [design,*kept.values()] for r in pair]
    neutral=np.median([MS.chroma(r["cloth"]) for r in cuffs],axis=0)
    ratio=np.median([r["ratio"] for r in cuffs])
    sides={part["target"]:part["side"] for part in geometry["parts"]}
    for index,row in enumerate(current):
        side=sides[("left","right")[index]]
        delta=float(np.mean(abs(MS.chroma(row["cloth"])-neutral)))
        scale=row["ratio"]/ratio
        checks.append(note(side.title()+" sock",f"Color difference {delta:.1f} · cuff height relative to boot {scale:.2f}× reference",delta>10 or not .65<scale<1.6))
        local=target+np.clip(row["cloth"]@MS.WEIGHTS-210,-18,18)
        regions.append(dict(kind="skin",label=side.title()+" leg",target=local.round(1).tolist(),
                            mask=X.encode(row["mask"]),tolerance=16.))
    return regions,checks,list(kept)


def accepted(ref):
    return [r for r in ref["rows"] if not r.get("reason")]

def canopy(frame):
    path,rows=frame
    found=candidates(rows,"umbrella")
    if len(found)!=1 or found[0]["score"]<.5:
        return
    mask=mask_of(found[0])
    if mask.sum()<250:
        return
    with Image.open(path) as im:
        rgb=np.asarray(im.convert("RGB").resize(mask.shape[::-1]))[mask]
    return np.median(rgb,axis=0)


def check_upper(root,p,sid,frames,ref,has_prop):
    # Re-measure the rain against the immutable seam, even after shirt matching.
    card=A.plan(root,p,sid)
    if card["available"]:
        seam=A.compare_file(frames[1][0],card["correction"])[0]
    else:
        seam=card["before"][0]
    checks=[note("Shoulder seam",f'Rain contrast {seam["value"][0]:.2f} · target {seam["target"][0]:.2f}',not seam["within"])]
    rows=frames[1][1]
    collars=candidates(rows,"shirt collar")
    shirts=candidates(rows,"shirt")
    separate=any(mask_of(r).sum()<mask_of(s).sum()*.45 for s in shirts for r in collars)
    checks.append(note("Collar","Separate outline detected." if separate else "Partially visible. Check the edge by eye.",not separate))
    used=[]
    if has_prop:
        design=canopy(frames[-1])
        current=canopy(frames[1])
        views=[]
        if design is not None and current is not None:
            for r,frame in zip(accepted(ref),frames[2:-1]):
                value=canopy(frame)
                if value is not None and np.max(abs(MS.chroma(value)-MS.chroma(design)))<20:
                    views.append(value)
                    used.append(r["id"])
        if len(views)>=2:
            delta=np.mean(abs(MS.chroma(current)-np.median(MS.chroma(views+[design]),axis=0)))
            checks.append(note("Umbrella",f"Canopy color difference {delta:.1f} across {len(views)} views. Shape stays locked.",delta>10))
        else:
            checks.append(note("Umbrella","No reliable canopy comparison.",True))
    return [],checks,used


def plan(root,p,sid,runner=None):
    base=MS.suggest(root,p,sid,runner)
    if base["available"]:
        raise ValueError("Match the main costume color in Match sequence first.")
    detail=SM.latest(root,p,sid)
    req=detail["request"]
    geometry=detail["geometry"]
    st,_=X.identity(p,sid,SQ.approved(p["shots"][sid]["still"]),req["source"],req["item"],req["query"])
    v=R.current(p,sid,base["n"])
    ref=base["sequence"]
    items=[SQ.approved(p["library"][req["item"]]),v]
    items.extend(SQ.approved(p["shots"][r["id"]]["still"]) for r in accepted(ref))
    props=[r["item"] for r in p["shots"][sid]["uses"] if r["role"]=="object" and
           re.search(r"\bumbrella\b",p["library"][r["item"]]["name"],re.I)]
    accessory=SQ.approved(p["library"][props[0]]) if len(props)==1 and geometry["kind"]=="torso" else None
    if accessory:
        items.append(accessory)
    feet=geometry["kind"]=="feet"
    library=p["library"][req["item"]]
    description=(library.get("descriptions") or {}).get("FULL") or library.get("description") or ""
    frames,key=detect(root,p,items,footwear_query(ref["query"],description) if feet else UPPER,runner)
    if feet:
        match=SM.recall(root,p,st,req["orientation"])["match"]
        regions,checks,used=check_legs(frames,ref,geometry,X.bitmap(match["mask"]))
    else:
        regions,checks,used=check_upper(root,p,sid,frames,ref,accessory)
    before=A.compare_file(frames[1][0],dict(regions=regions)) if regions else []
    active=[r for r,z in zip(regions,before) if not z["within"]]
    result=dict(n=v["n"],sha256=v["sha256"],sequence=ref,checks=checks,used=used,
                locked=base["before"],before=before,available=bool(active))
    if not active:
        return dict(result,summary="No automatic correction needed. Review flagged regions separately." if regions or not feet else
                    "Insufficient evidence for an automatic correction. Review manually.")
    data=dict(character=key,series=ref["key"],regions=regions,before=before,used=used,locked=base["before"])
    token=SQ.digest(["character-1",SM.detail_key(p,st,req["orientation"]),v["sha256"],v["n"],data])
    mask=X.bitmap(active[0]["mask"])
    for r in active[1:]:
        mask=ImageChops.lighter(mask,X.bitmap(r["mask"]))
    tone=np.mean([r["target"] for r in active],axis=0)
    hue="#"+"".join(f"{round(c):02x}" for c in tone)
    cue=("Match only the visible skin just above the sock cuffs to the same character's painted midtones "+hue+". "
         "Retain the existing texture, shading, original leg size and contours. Keep the socks, footwear, soles, ground and reflections exactly as drawn.")
    guide=dict(character=key,sequence=ref["key"],adaptive=token,x=.5,y=.5,scale=1,mirror=False,
               points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    return dict(result,guide=guide,change=cue,reference="",mask=X.encode(mask),correction=data,
                summary=f"Match exposed skin to the design and {len(used)} approved views. Keep the socks and footwear locked.")


def suggest(root,p,sid,runner):
    card=plan(root,p,sid,runner)
    if not card["available"]:
        return card
    for v in reversed(p["shots"][sid]["still"]["versions"]):
        rev=(v.get("provenance") or {}).get("revision") or {}
        spec=rev.get("spatial_edit") or {}
        if (v.get("status")!="draft" or rev.get("parent")!=card["n"] or rev.get("sha256")!=card["sha256"]
                or spec.get("character")!=card["guide"]["character"] or not A.same_mask(spec.get("adaptive_mask"),card["mask"])
                or spec.get("adaptive")!=A.saved_key(root,p,sid,rev,card)):
            continue
        path=VR.verified(root,p["name"],v)
        readings=A.compare_file(path,card["correction"])
        if A.progress(card["before"],readings)=="within":
            parent=R.current(p,sid,card["n"])
            A.F.measure(VR.verified(root,p["name"],parent),path,spec)
            return dict(n=v["n"],sha256=v["sha256"],available=False,before=readings,
                        **{k:card[k] for k in ("sequence","checks","used","locked")},
                        summary="Saved character correction. Review it before approval.")
    return card
