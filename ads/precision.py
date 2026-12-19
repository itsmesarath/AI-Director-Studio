"""Source-bound, pixel-level edit regions for marked images."""
import base64
from collections import OrderedDict
import hashlib
import io
import json
from pathlib import Path
import secrets
import tempfile
import threading

from PIL import Image, ImageChops, ImageDraw

from . import project as P, set_surfaces, vision26
# The visual director uses this public API for dual-detector inspection.
from .detail_inspection import inspect, region, selected, vision

# Keep only small, lossless masks in memory. An expired preview must never
# silently expand to the full outline.
_pending=OrderedDict()
_lock=threading.Lock()


def stamp(b):
    state=[b.get(k) for k in ("name","created","rev","id","source","n","sha","points")]
    return hashlib.sha256(json.dumps(state,separators=(",",":")).encode()).hexdigest()


def pin_position(b,mask):
    point=b.get("pin")
    if (not isinstance(point,list) or len(point)!=2 or
            not all(type(v) in (float,int) and 0<=v<=1 for v in point)):
        raise ValueError("Pin a detail inside your outline.")
    pos=tuple(round(x*(d-1)) for x,d in zip(point,mask.size))
    if not mask.getpixel(pos):
        raise ValueError("Pin a detail inside your outline.")
    radius=b.get("radius",0)
    if type(radius) not in (int,float) or not 0<=radius<=1:
        raise ValueError("Choose a valid pin radius.")
    return pos,round(radius*max(mask.size))


def infer(image,box,target,runner,point):
    keys=["sam"] if point else ["grounding","sam"]
    models=dict(zip(keys,set_surfaces.model_paths(keys)))
    with tempfile.TemporaryDirectory(prefix="studio_focus_") as folder:
        path=Path(folder)/"source.png"
        crop=image.crop(box)
        crop.thumbnail((1024,1024),Image.Resampling.LANCZOS)
        crop.save(path)
        job=dict(action="detail",files=[str(path)],models=models,query=[target])
        if point:
            job["point"]=[(point[i]-box[i])/(box[i+2]-box[i]) for i in range(2)]
        result=vision26.invoke(job,runner)
    if result.get("errors"):
        raise ValueError("Detail detection failed. Check the local vision models in Model Center.")
    return result.get("details",[])


def refine(mask,box,rows,point=None,radius=0):
    """Match only inside the outline. Never trust a confident box on a nearby subject."""
    window=mask.crop(box)
    total=window.histogram()[255]
    candidates=[]
    for row in rows:
        score=row.get("score")
        if not point and (type(score) not in (float,int) or not .28<=score<=1):
            continue
        with Image.open(io.BytesIO(base64.b64decode(row["mask"],validate=True)),formats=["PNG"]) as tile:
            if tile.mode!="L" or max(tile.size)>1024:
                continue
            area=tile.resize(window.size,Image.Resampling.NEAREST).point(lambda v:255 if v>127 else 0)
        if point:
            local=point[0]-box[0],point[1]-box[1]
            if not area.getpixel(local):
                continue
            if radius:
                circle=Image.new("L",area.size)
                x,y=local
                ImageDraw.Draw(circle).ellipse((x-radius,y-radius,x+radius,y+radius),fill=255)
                area=ImageChops.multiply(circle,area)
        raw=area.histogram()[255]
        area=ImageChops.multiply(area,window)
        count=area.histogram()[255]
        if count<32 or (not point and count<.72*raw) or count>=total*.92:
            continue
        x,y,r,d=area.getbbox()
        if min(r-x,d-y)<5:
            continue
        if not point:
            # SAM can return a different object even for a good grounding box.
            a,b,w,h=row["box"]
            region=[round(v*s) for v,s in zip((a,b,a+w,b+h),window.size*2)]
            if area.crop(region).histogram()[255]<.75*count:
                continue
        if any(ImageChops.multiply(area,prev).histogram()[255]>.8*max(count,n)
               for prev,n,_ in candidates):
            continue
        candidates.append((area,count,score))
    if len(candidates)>1:
        raise ValueError("Several details match. Choose Pin detail and click the one to change.")
    if not candidates:
        raise ValueError("No clear smaller region. Pin inside a detail, redraw the outline, or turn off automatic isolation.")
    area,count,score=candidates[0]
    focused=Image.new("L",mask.size)
    focused.paste(area,box)
    return focused,dict(pixels=count,outlined=total,score=score)


def context(mask,scale=3.2,minimum=144):
    # The generator needs more context than the editable pixels, especially
    # when only one fingertip or watch face is selected.
    x,y,r,d=mask.getbbox()
    side=max(minimum,round(scale*max(r-x,d-y)))
    w,h=mask.size
    l=max(0,min(w-side,(x+r-side)//2))
    t=max(0,min(h-side,(y+d-side)//2))
    return l,t,min(w,l+side),min(h,t+side)


def closeup(image,mask):
    detail=image.crop(context(mask,scale=2.1,minimum=36))
    if max(detail.size)<448:
        detail=detail.resize(tuple(max(1,round(n*448/max(detail.size))) for n in detail.size),
                             Image.Resampling.LANCZOS)
    return detail


def prepare(image,mask,box,runner,target,point=None,radius=0):
    rows=infer(image,box,target,runner,point)
    focused,info=refine(mask,box,rows,point,radius)
    bounds=focused.getbbox()
    info.update(bounds=list(bounds),label=target,method="pin" if point else "automatic",
                sha256=hashlib.sha256(focused.crop(bounds).tobytes()).hexdigest())
    if point:
        info.update(point=list(point),radius=radius)
    return focused,context(focused),info


def preview(mask,info):
    area=mask.crop(info["bounds"])
    area.thumbnail((1024,1024),Image.Resampling.NEAREST)
    overlay=Image.new("RGBA",area.size,"#ffb642")
    overlay.putalpha(area.point(lambda v:round(v*.54)))
    stream=io.BytesIO()
    overlay.save(stream,"PNG")
    return dict(info,overlay=base64.b64encode(stream.getvalue()).decode("ascii"))


def remember(b,mask,info):
    token=secrets.token_hex(16)
    data=io.BytesIO()
    mask.crop(info["bounds"]).convert("1").save(data,"PNG")
    with _lock:
        _pending[token]=(stamp(b),data.getvalue(),info)
        while len(_pending)>32:
            _pending.popitem(last=False)
    return dict(preview(mask,info),token=token)


def restore(b,outline):
    token=b.get("focus")
    with _lock:
        record=_pending.get(token) if isinstance(token,str) else None
    if not record or record[0]!=stamp(b):
        raise P.Conflict("The detail preview expired or the image changed. Pin it again.")
    _,data,info=record
    focused=Image.new("L",outline.size)
    with Image.open(io.BytesIO(data)) as tile:
        focused.paste(tile.convert("L"),tuple(info["bounds"]))
    if ImageChops.subtract(focused,outline).getbbox():
        raise P.Conflict("The outline changed. Pin the detail again.")
    return focused,context(focused),info
