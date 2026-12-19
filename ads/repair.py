"""Continuity repair. Generate one registered edit and follow a local detail through the kept clip."""
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time

from PIL import Image
from . import frame_match as M, cut as C, project as P, ideogram as ID, takecheck as TC

_lane = threading.Lock()


def prepare(root,p,b,model=None):
    if "temporal" in b:
        from .temporal_repair import validated_plan
        record=validated_plan(root,b,model)
        record["investigation"]=b["temporal"]["key"]
    else:
        record = M.validate(p,b)
        if not any(all(old.get(k)==v for k,v in record.items()) for old in p.get("frame_matches",[])):
            raise ValueError("Save the current comparison first.")
    prompt = b.get("prompt")
    seed = b.get("seed")
    if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=600 or type(seed)!=int or not 0<=seed<=2147483647:
        raise ValueError("Describe the repair in 1–600 characters and choose a valid seed.")
    a,d = record["pair"]
    for side in (a,d):
        t=C.kept(p,side["id"])
        path=TC._media_file(root,p["name"],t["file"])
        if not path or P.sha256_file(path)!=side["sha256"]:
            raise ValueError("A source clip is missing or changed.")
    pin=p["shots"][d["id"]].get("continuity_pins",{}).get(record["item"],{})
    if pin and pin["sha256"]!=record["reference"]:
        raise ValueError("Review the changed target reference in Continuity.")
    record.update(prompt=prompt.strip(),seed=seed,state=pin.get("state",""))
    key=hashlib.sha256(json.dumps(record,sort_keys=True).encode()).hexdigest()
    folder=Path(P.folder(root,p["name"]))/"cache"/"repair"/key
    folder.mkdir(parents=True,exist_ok=True)
    return record,folder


def source(root,p,side):
    return Image.open(io.BytesIO(base64.b64decode(M.crop(root,p,side)))).convert("RGB")


def png(im):
    stream=io.BytesIO()
    im.save(stream,"PNG")
    return stream.getvalue()


def generate(root,p,record,folder,body):
    if body.get("confirm") != "GENERATE":
        raise PermissionError("Choose Preview repair to confirm this image generation.")
    out=folder/"edit.png"
    if out.exists():
        return out
    remote=ID.Remote()
    ok,why=remote.up()
    if not ok:
        raise ValueError(why)
    if remote.busy():
        raise ValueError("Ideogram is busy. Retry when the queue clears.")
    images=[]
    for side in reversed(record["pair"]):
        im=source(root,p,side)
        size=tuple(ID.snap(768*n/max(im.size)) for n in im.size)
        images.append(remote.upload(png(im.resize(size,Image.Resampling.LANCZOS)),stem="repair"))
    prompt=record["prompt"]+" Keep the exact framing, geometry and lighting of image 1. "+record["state"]
    graph=ID.graph(ID.instruction(prompt,2),images,record["seed"],"ai_director_studio/repair/"+folder.name[:16],
                   magic=True,snapback=False)
    return run_edit(remote,graph,folder,out)


def run_edit(remote,graph,folder,out):
    issues=remote.missing_nodes(graph)
    if issues:
        raise ValueError(" · ".join(issues))
    pid=remote.queue(graph)
    for _ in range(600):
        time.sleep(2)
        status,item=remote.where(pid)
        if status=="history":
            paths=remote.fetch(item,str(folder))
            if not paths:
                raise ValueError("Ideogram returned no picture. Check its history for "+pid)
            with Image.open(paths[0]) as im:
                im.convert("RGB").save(folder/"result.tmp",format="PNG")
            os.replace(folder/"result.tmp",out)
            return out
        if status=="lost":
            raise ValueError("Ideogram lost the repair request. Check its queue.")
    raise ValueError("Ideogram timed out. Check its queue before retrying.")


def region(side,w,h):
    cw,ch=max(1,round(w/side["zoom"])),max(1,round(h/side["zoom"]))
    return max(0,min(w-cw,round(side["x"]*w-cw/2))),max(0,min(h-ch,round(side["y"]*h-ch/2))),cw,ch


def settings(b):
    values=[b.get(k) for k in ("left","top","right","bottom","feather","strength")]
    if not all(type(v) in (float,int) and 0<=v<=1 for v in values):
        raise ValueError("Choose a valid repair area.")
    l,t,r,d,f,s=values
    if r-l<.025 or d-t<.025 or f>.5 or s<.01:
        raise ValueError("Choose a larger patch and nonzero strength.")
    return dict(zip(("left","top","right","bottom","feather","strength"),values))


def mask(size,opt):
    import numpy as np
    w,h=size
    x=(np.arange(w,dtype=np.float32)+.5)/w
    y=(np.arange(h,dtype=np.float32)+.5)/h
    edge=np.minimum(np.minimum(x-opt["left"],opt["right"]-x)[None,:]*w,
                    np.minimum(y-opt["top"],opt["bottom"]-y)[:,None]*h)
    fade=max(.001,min(w*(opt["right"]-opt["left"]),h*(opt["bottom"]-opt["top"]))*opt["feather"])
    a=np.clip(edge/fade,0,1)
    return (opt["strength"]*a*a*(3-2*a))[:,:,None]


def track(gray,anchor,side):
    """Match the anchor against local translations in both directions. Never cross a lost match."""
    import numpy as np
    n,h,w=gray.shape
    x,y,cw,ch=region(side,w,h)
    def edges(frame):
        image=frame.astype(np.float32)
        dy,dx=np.gradient(image)
        return np.hypot(dx,dy)
    ref=edges(gray[anchor])[y:y+ch,x:x+cw]
    step=max(1,round(max(cw,ch)/58))
    a=ref[::step,::step]
    if min(a.shape)<5 or a.std()<.8:
        raise ValueError("Too little texture to follow. Include more edges in frame B.")
    a=(a-a.mean())/a.std()
    out=[None]*n
    out[anchor]=(0,0,1.)
    for sign,end in ((1,n),(-1,-1)):
        px,py=x,y
        recent=a.copy()
        for i in range(anchor+sign,end,sign):
            x0,x1=max(0,px-8),min(w-cw,px+8)
            y0,y1=max(0,py-8),min(h-ch,py+8)
            area=edges(gray[i])[y0:y1+ch,x0:x1+cw]
            windows=np.lib.stride_tricks.sliding_window_view(area,(ch,cw))[:,:,::step,::step].astype(np.float32)
            windows-=windows.mean(axis=(2,3),keepdims=True)
            std=np.sqrt(np.mean(windows*windows,axis=(2,3)))
            score=np.mean(windows*(.5*a+.5*recent),axis=(2,3))/np.maximum(std,.1)
            yy,xx=np.unravel_index(score.argmax(),score.shape)
            q=float(score[yy,xx])
            if q<.46 or std[yy,xx]<.55:
                break
            sample=windows[yy,xx]/std[yy,xx]
            if (sample*a).mean()<.27:
                break
            recent=.88*recent+.12*sample
            recent/=max(.1,recent.std())
            px,py=int(x0+xx),int(y0+yy)
            out[i]=(px-x,py-y,q)
    return out


def follow(path,facts,side,start,stop):
    import numpy as np
    w,h=facts["width"],facts["height"]
    scale=min(1.,720/max(w,h))
    sw,sh=round(w*scale),round(h*scale)
    count=stop-start
    if not 0<count<=1440 or count*sw*sh>250_000_000:
        raise ValueError("Use a shorter range for tracking.")
    vf=f"trim=start_frame={start}:end_frame={stop},scale={sw}:{sh}:flags=area,format=gray"
    r=C._run([C.find_ffmpeg(),"-v","error","-xerror","-i",path,"-vf",vf,"-an","-fps_mode","passthrough","-f","rawvideo","pipe:1"],timeout=180)
    if r.returncode or len(r.stdout)!=sw*sh*count:
        raise ValueError("Cannot read the selected frames.")
    matches=track(np.frombuffer(r.stdout,dtype=np.uint8).reshape(count,sh,sw),side["frame"]-start,side)
    def smooth(i,m):
        near=[v for v in matches[max(0,i-2):i+3] if v and abs(v[0]-m[0])+abs(v[1]-m[1])<=2]
        return (round(sum(v[0] for v in near)*w/sw/len(near)),
                round(sum(v[1] for v in near)*h/sh/len(near)),m[2])
    return [smooth(i,m) if m else None for i,m in enumerate(matches)]


def transfer(current,reference,edited,alpha):
    import numpy as np
    # Carry the relative color change, preserving local exposure and texture.
    pixels=current.astype(np.float32)
    delta=(edited-reference)*np.clip((pixels+4)/(reference+4),.0,2.)
    return np.clip(np.rint(pixels+delta*alpha),0,255).astype(np.uint8)


def render(path,dest,facts,side,start,matches,edit,original,opt):
    import numpy as np
    import subprocess
    w,h=facts["width"],facts["height"]
    x,y,cw,ch=region(side,w,h)
    alpha=mask((cw,ch),opt)
    if alpha.max()<.01:
        raise ValueError("The selection is too small for this source.")
    ref=np.asarray(original.resize((cw,ch),Image.Resampling.LANCZOS),dtype=np.float32)
    target=np.asarray(edit.resize((cw,ch),Image.Resampling.LANCZOS),dtype=np.float32)
    if not np.any(transfer(ref,ref,target,alpha)!=ref):
        raise ValueError("No visible change. Adjust the mask or try another edit.")
    ff=[C.find_ffmpeg(),"-v","error","-xerror","-nostdin"]
    decode=ff+["-i",path,"-an","-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo","pipe:1"]
    encode=ff+["-f","rawvideo","-s",f"{w}x{h}","-r",str(C.FPS),"-pix_fmt","rgb24","-i","pipe:0","-i",path,
               "-map","0:v","-map","1:a?","-c:a","copy","-c:v","libx264","-crf","13","-preset","fast",
               "-threads","5","-pix_fmt","yuv420p","-movflags","+faststart",str(dest)]
    flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
    active=[j for j,m in enumerate(matches) if m]
    first,last=min(active),max(active)
    with subprocess.Popen(decode,stdout=subprocess.PIPE,creationflags=flags) as src:
        try:
            with subprocess.Popen(encode,stdin=subprocess.PIPE,creationflags=flags) as dst:
                try:
                    for i in range(facts["frames"]):
                        buf=src.stdout.read(w*h*3)
                        if len(buf)!=w*h*3:
                            raise ValueError("Source frame count changed.")
                        j=i-start
                        if 0<=j<len(matches) and matches[j]:
                            dx,dy,_=matches[j]
                            px,py=x+dx,y+dy
                            gain=min(1.,(j-first+1)/6 if start+first>0 else 1.,
                                     (last-j+1)/6 if start+last<facts["frames"]-1 else 1.)
                            if 0<=px<=w-cw and 0<=py<=h-ch:
                                frame=np.frombuffer(buf,np.uint8).reshape(h,w,3).copy()
                                part=frame[py:py+ch,px:px+cw]
                                part[:]=transfer(part,ref,target,alpha*gain)
                                buf=frame
                        dst.stdin.write(buf)
                    dst.stdin.close()
                    if dst.wait(timeout=120):
                        raise ValueError("Encoding the repair failed.")
                finally:
                    if dst.poll() is None:
                        dst.kill()
            if src.stdout.read(1) or src.wait(timeout=30):
                raise ValueError("Decoding the repair failed.")
        finally:
            if src.poll() is None:
                src.kill()


def run(root,b,apply=False,model=None):
    if not _lane.acquire(blocking=False):
        raise ValueError("Another repair is running. Wait for it to finish.")
    try:
        p=P.load(root,b["name"])
        record,folder=prepare(root,p,b,model)
        side=record["pair"][1]
        sid=side["id"]
        t=C.kept(p,sid)
        path=TC._media_file(root,p["name"],t["file"])
        span=C.span(p,sid)
        start,stop=b.get("start"),b.get("stop")
        if type(start)!=int or type(stop)!=int or not span["in_f"]<=start<=side["frame"]<stop<=span["out_f"]:
            raise ValueError("Include the target frame within the selected trim.")
        facts=C.probe(path)
        if not facts or abs(facts["seconds"]-facts["frames"]/C.FPS)>.12 or facts["frames"]>3600:
            raise ValueError("Use a 24 fps source clip up to 150 seconds.")
        if not apply:
            if b.get("cached") and not (folder/"edit.png").exists():
                return {"cached":False}
            matches=follow(path,facts,side,start,stop)
            active=[start+j for j,m in enumerate(matches) if m]
            edit=folder/"edit.png"
            if not edit.exists():
                edit=generate(root,p,record,folder,b)
            M.R.guard(P.load(root,b["name"]),b)
            return dict(original=base64.b64encode(png(source(root,p,side))).decode(),
                        edit=base64.b64encode(edit.read_bytes()).decode(),key=folder.name,
                        first=min(active),last=max(active),count=len(active))
        opt=settings(b)
        if b.get("key")!=folder.name or not (folder/"edit.png").exists():
            raise ValueError("Preview the current repair before applying it.")
        matches=follow(path,facts,side,start,stop)
        active=[start+j for j,m in enumerate(matches) if m]
        provenance=dict(engine="ideogram_repair",source_take=t["n"],repair=record,mask=opt,
                        start=start,stop=stop,tracked=[min(active),max(active)])
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            dest=os.path.join(tmp,"repair.mp4")
            with Image.open(folder/"edit.png") as edited:
                render(path,dest,facts,side,start,matches,edited.convert("RGB"),source(root,p,side),opt)
            check=C.probe(dest)
            if not check or any(check[k]!=facts[k] for k in ("frames","width","height","audio")):
                raise ValueError("Repair verification failed. Nothing was added.")
            with P.locked(root,b["name"]):
                current=P.load(root,b["name"])
                M.R.guard(current,b)
                new=P.add_take(root,current,sid,dest,copy.deepcopy(t["inputs"]),seed=t.get("seed"),
                               carry=t.get("carry"),provenance=provenance)
                new.update(check)
                P.save(root,current)
                return dict(id=sid,take=new["n"],frames=check["frames"],count=len(active))
    finally:
        _lane.release()
