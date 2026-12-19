"""Independent measurements for the two stills in a Director cross-check."""
import re
import subprocess

import numpy as np
from PIL import Image, ImageChops, ImageOps

from . import character_regions as C, garment_fit as G, scene_memory as SM
from . import sequence as SQ, visual


def rgb(path):
    with Image.open(path) as src:
        return ImageOps.exif_transpose(src).convert("RGB")


def difference(paths):
    a,b=map(rgb,paths)
    if a.size!=b.size:
        return None
    r,g,b=ImageChops.difference(a,b).split()
    return ImageChops.lighter(ImageChops.lighter(r,g),b).point([0]*13+[255]*243)


def percent(diff):
    if diff is not None:
        return round(100*diff.histogram()[255]/(diff.width*diff.height),3)


def swatch(samples):
    return [int(round(float(x))) for x in np.median(samples,axis=0)]


def colors(label,values):
    ref=np.asarray(values[-1],float)
    return dict(label=label,rgb=values,
                distance=[round(float(np.abs(np.asarray(x)-ref).mean()),1) for x in values[:2]])


def band(mask,lo,hi):
    y=np.flatnonzero(mask.any(axis=1))
    row=np.arange(mask.shape[0])[:,None]
    return mask & (row>=y[0]+lo*np.ptp(y)) & (row<=y[0]+hi*np.ptp(y))


def metrics(label,values,unit="%"):
    return dict(label=label,values=[round(float(v),1) if v is not None else None for v in values],unit=unit)


def bounds(mask,pad=.12):
    y,x=mask.nonzero()
    w,h=mask.shape[::-1]
    dx=max(4,np.ptp(x)*pad)
    dy=max(6,np.ptp(y)*pad,.08*np.ptp(x))
    return [max(0,(x.min()-dx)/w),max(0,(y.min()-dy)/h),
            min(1,(x.max()+1+dx)/w),min(1,(y.max()+1+dy)/h)]


def area(diff,mask):
    changed=np.asarray(diff.resize(mask.shape[::-1],Image.Resampling.BOX),float)/255
    return round(float(100*changed[mask].mean()),2)


def zone(label,mask,diff):
    return dict(label=label,rect=bounds(mask),changed=area(diff,mask))


def lower(frame,query):
    pairs=C.lower(frame,footwear=query[2])
    if not pairs:
        raise ValueError("Incomplete boot and sock masks.")
    rows=[G.profile(*args) for args in zip(pairs,C.candidates(frame[1],"white sock"),C.candidates(frame[1],query[2]))]
    if len(rows)!=2 or not all(rows):
        raise ValueError("Cuffs are unclear.")
    boots=[r["shoe"] for r in rows]
    if np.any(boots[0]&boots[1]) or any(m[-1].any() for m in boots):
        raise ValueError("Boots overlap or are cropped at the sole.")
    image=np.asarray(rgb(frame[0]).resize(boots[0].shape[::-1]))
    toe=[band(m,.8,1) for m in boots]
    dark=np.max(image,axis=2)<90
    return dict(cuff=100*np.mean([r["height"] for r in rows]),
                width=100*np.mean([r["calf"] for r in rows]),
                dark=100*np.mean([dark[m].mean() for m in toe]),
                tone=swatch([r["skin"] for r in rows]),pigment=swatch(image[boots[0]|boots[1]]),
                boots=boots,cuffs=rows[0]["cuff"]|rows[1]["cuff"],toes=toe[0]|toe[1],pixels=image,
                thickness=[r["height"]*r["span"] for r in rows],
                legs=rows[0]["leg"]|rows[1]["leg"])


def upper(frame):
    shirts=C.candidates(frame[1],"shirt")
    if len(shirts)!=1 or shirts[0]["score"]<.3:
        raise ValueError("Ambiguous shirt.")
    mask=C.mask_of(shirts[0])
    if mask.sum()<250:
        raise ValueError("Too little shirt fabric.")
    image=np.asarray(rgb(frame[0]).resize(mask.shape[::-1]))
    umbrellas=C.candidates(frame[1],"umbrella")
    canopy=C.mask_of(umbrellas[0]) if len(umbrellas)==1 and umbrellas[0]["score"]>=.5 else None
    return dict(shirt=100*mask.mean(),pigment=swatch(image[mask]),edge=band(mask,0,.26),
                umbrella=None if canopy is None else 100*canopy.mean())


def aligned(a,b):
    if a.shape!=b.shape:
        return False
    return (a&b).sum()>=.75*max((a|b).sum(),1)


def common_boot_area(a,b):
    """Keep the sampling windows fixed when the predicted edge moves across an edit."""
    union=[x|y for x,y in zip(a["boots"],b["boots"])]
    spans=[np.ptp(m.nonzero()[0]) for m in union]
    lower_edges=[band(m,.8,1) for m in union]
    for row in (a,b):
        image=row["pixels"]
        row["dark"]=100*np.mean([(image[m].max(1)<90).mean() for m in lower_edges])
        row["toes"]=lower_edges[0]|lower_edges[1]
        row["pigment"]=swatch(image[union[0]|union[1]])
        row["cuff"]=100*np.mean(np.array(row["thickness"])/spans)


def measure(frames,query,diff):
    if query==C.UPPER:
        rows=[upper(frame) for frame in frames]
        return dict(metrics=[metrics("Shirt area in frame",[r["shirt"] for r in rows]),
                             metrics("Canopy area in frame",[r["umbrella"] for r in rows])],
                    colors=[colors("Shirt",[r["pigment"] for r in rows])],
                    zones=[dict(label="Upper shirt edge",rects=[bounds(r["edge"]) for r in rows[:2]])],
                    note="Each crop follows its own shirt outline. Coverage measures framing. Wetness and anatomical side remain unverified.")
    rows=[lower(frame,query) for frame in frames]
    a,b,_=rows
    comparable=diff is not None and all(aligned(x,y) for x,y in zip(a["boots"],b["boots"]))
    if comparable:
        common_boot_area(a,b)
    dims=[metrics(label,[r[key] for r in rows]) for key,label in
          (("cuff","Cuff thickness / boot height"),("width","Calf width / shaft width"),
           ("dark","Dark pixels in lower fifth of boots"))]
    result=dict(metrics=dims,colors=[colors(label,[r[k] for r in rows]) for k,label in
                (("pigment","Boot"),("tone","Exposed leg"))],zones=[],
                note="Ratios average both legs. Dark pixels have all RGB channels below 90. Lighting and pose can affect these estimates.")
    if not comparable:
        result["note"]+=" Boot outlines do not align closely enough for a local pixel check."
        return result
    result["note"]+=" Both stills use a shared boot outline. Small ratio changes can reflect mask uncertainty."
    for name,key in (("Sock folds","cuffs"),("Toe and sole","toes"),("Exposed leg","legs")):
        result["zones"].append(zone(name,a[key]|b[key],diff))
    result["zones"].sort(key=lambda z:-z["changed"])
    result["zones"]=[z for z in result["zones"] if z["changed"]>=1][:3]
    return result


def detail(diff):
    """Select the densest local change when there are no dependable object outlines."""
    if diff is None or not diff.getbbox():
        return []
    width,height=diff.size
    x,y,x2,y2=diff.getbbox()
    if (x2-x)*(y2-y)<.3*width*height:
        mask=np.asarray(diff.resize((256,256),Image.Resampling.BOX))>0
        if mask.any():
            return [dict(label="Changed area",rect=bounds(mask))]
    grid=np.asarray(diff.resize((24,32),Image.Resampling.BOX))
    total=np.lib.stride_tricks.sliding_window_view(grid,(8,12)).sum(axis=(-1,-2))
    if not total.max() or total.mean()>.7*total.max():
        return []
    j,i=map(int,np.unravel_index(total.argmax(),total.shape))
    return [dict(label="Area with concentrated changes",rect=[i/24,j/32,(i+12)/24,(j+8)/32])]


def inspect(root,p,sid,versions,item,paths,runner):
    diff=difference(paths)
    fraction=percent(diff)
    result=dict(metrics=[],colors=[],zones=[],note="No verified garment masks for this comparison.")
    lib=p["library"][item]
    req=(SM.latest(root,p,sid) or {}).get("request",{})
    query=None
    if lib.get("kind")=="person":
        name=req.get("query","") if req.get("item")==item else ""
        if not name:
            opening=p["shots"][sid].get("opens") or ""
            found=re.search(r"\b(?:(?:yellow|red|black|green|blue|brown|white) )?(?:boots?|shoes?|sneakers?|shirt|shoulder|sleeve)\b",opening,re.I)
            name=found[0] if found else ""
        desc=(lib.get("descriptions") or {}).get("FULL") or lib.get("description") or ""
        if re.search(r"\b(?:boots?|shoes?|sneakers?)\b",name,re.I):
            query=C.footwear_query(name,desc)
        elif re.search(r"\b(?:shirt|shoulder|sleeve)\b",name,re.I):
            query=C.UPPER
    if query:
        try:
            frames,_=C.detect(root,p,[*versions,SQ.approved(lib)],query,runner)
            result=measure(frames,query,diff)
        except (ValueError,RuntimeError,OSError,IndexError,KeyError,subprocess.SubprocessError):
            result["note"]="Cannot isolate the garments reliably. Compare the original frames."
    if diff is None:
        result["note"]+=" Frame sizes differ. No pixel alignment assumed."
    elif not result["zones"]:
        result["zones"]=detail(diff)
    previews=[]
    for i,path in enumerate(paths):
        if not result["zones"]:
            break
        image=rgb(path)
        for z in result["zones"]:
            rect=z["rects"][i] if "rects" in z else z["rect"]
            box=tuple(round(float(x)*image.size[j%2]) for j,x in enumerate(rect))
            crop=image.crop(box)
            crop.thumbnail((680,460))
            previews.append((z["label"]+" · v"+str(versions[i]["n"]),visual._jpeg(crop)))
    return fraction,result,previews


def verify(reviews,evidence):
    """Check only explicit visual claims. A pixel change alone never picks a winner."""
    checks=[]
    rows={r["label"]:r.get("changed",0) for r in evidence["zones"]}
    dim={m["label"]:m["values"] for m in evidence["metrics"]}
    cuffs=dim.get("Cuff thickness / boot height")
    soles=dim.get("Dark pixels in lower fifth of boots")
    for row in reviews:
        if "pick" not in row:
            continue
        text=" ".join([row["difference"],*row["views"]]).lower()
        def flag(label,detail):
            checks.append(dict(model=row["model"],label=label,detail=detail))
        if (cuffs and rows.get("Sock folds",0)>=10 and abs(cuffs[0]-cuffs[1])>=5
                and re.search(r"\b(?:sock\w*|cuffs?)\b",text)):
            if re.search(r"(?:sock\w*|cuffs?)[^.!?]{0,80}\b(?:identical|unchanged|same|similarly high|equal)\b|"
                         r"\b(?:same|identical|equal|unchanged)\b[^.!?]{0,32}(?:socks?|cuffs?)\b",text):
                flag("Sock folds",f"Check the claimed similarity. Estimated thickness changes from {cuffs[0]}% to {cuffs[1]}% of boot height.")
        if soles and rows.get("Toe and sole",0)>=10 and abs(soles[0]-soles[1])>=8:
            if re.search(r"\b(?:no (?:clear |visible |noticeable )?difference|indistinguishable)\b|"
                         r"(?:soles?|toes?)[^.!?]{0,35}\b(?:unchanged|identical)\b",row["difference"],re.I):
                flag("Toe and sole",f"Inspect the lower boot band. Dark coverage changes from {soles[0]}% to {soles[1]}%.")
    evidence["checks"]=checks
