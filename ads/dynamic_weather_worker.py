"""Streaming SAM 2 tracking and motion-coupled weather on a single take."""
import json
import sys
from pathlib import Path
from fractions import Fraction

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

if __package__:
    from . import rain
else:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import rain


def masks(job,frames):
    import torch
    from transformers import Sam2VideoProcessor, Sam2VideoModel
    device="cuda" if torch.cuda.is_available() else "cpu"
    proc=Sam2VideoProcessor.from_pretrained(job["sam"],local_files_only=True)
    model=Sam2VideoModel.from_pretrained(job["sam"],local_files_only=True,use_safetensors=True).eval().to(device)
    w,h=job["meta"]["width"],job["meta"]["height"]
    cues=dict(zip(job["starts"],job["boxes"]))
    scale=min(1,768/max(w,h))
    size=round(w*scale),round(h*scale)
    previous=None
    with torch.inference_mode():
        for i,rgb in enumerate(frames):
            image=Image.fromarray(rgb)
            if i in cues:
                box,start,previous=cues[i],i,None
                if box:
                    session=proc.init_video_session(inference_device=device,video_storage_device="cpu")
                    proc.add_inputs_to_inference_session(inference_session=session,frame_idx=0,obj_ids=[1],
                                                         input_boxes=[[box]],original_size=(h,w))
            if not box:
                yield image,None
                continue
            pixels=proc(images=image.resize(size),return_tensors="pt").pixel_values[0]
            result=model(inference_session=session,frame_idx=i-start,frame=pixels)
            session.processed_frames.pop(i-start,None)
            logits=result.pred_masks.float()
            m=torch.nn.functional.interpolate(logits.reshape(1,1,*logits.shape[-2:]),
                 size[::-1],mode="bilinear",align_corners=False)[0,0].gt(0).cpu().numpy()
            area=int(m.sum())
            good=0.0004*m.size<area<.92*m.size
            if previous is None:
                x,y,r,d=[round(a*scale) for a in box]
                if not good or m[y:d,x:r].sum()<max(.55*area,.08*(r-x)*(d-y)):
                    raise ValueError(f"No clear subject at frame {i+1}. Draw closer around one person or the open canopy.")
            else:
                good=good and (m & previous).sum()>.18*max(area,previous.sum())
            if good:
                previous=m
            yield image,Image.fromarray(m.astype("uint8")*255) if good else None


def shelter(mask):
    """Stop falling streaks at the top silhouette, ignoring isolated mask noise."""
    a=np.asarray(mask)>0
    top=a.argmax(axis=0)
    columns=a.sum(axis=0)>=2
    under=columns[None,:] & (np.arange(a.shape[0])[:,None]>=top)
    return Image.fromarray(under.astype("uint8")*255).filter(ImageFilter.GaussianBlur(1.3))


def ground(image,mask):
    # A cropped torso cannot locate the ground plane. Only project below visible feet.
    w,h=mask.size
    x,y,r,d=mask.getbbox()
    if d>=h-3 or d-y<1.12*(r-x):
        return
    span=r-x
    ht=min(h-d,round((d-y)*.34))
    if ht<3:
        return
    box=x,d-ht,r,d
    flipped=ImageOps.flip(image.crop(box)).filter(ImageFilter.GaussianBlur(1.4))
    fade=np.linspace(.27,0,ht)[:,None]
    opacity=Image.fromarray((np.asarray(ImageOps.flip(mask.crop(box)))*fade).astype("uint8"))
    image.paste(flipped,(x,d),opacity.filter(ImageFilter.GaussianBlur(1)))
    shadow=Image.new("L",(w,h))
    depth=max(2,round(span*.11))
    ImageDraw.Draw(shadow).ellipse((x,d-depth,r+span*.2,d+depth),76)
    shadow=shadow.filter(ImageFilter.GaussianBlur(max(1,depth*.52)))
    image.paste((19,21,32),mask=ImageChops.subtract(shadow,mask))


class Interaction:
    def __init__(self,role,intensity,fps):
        self.role=role
        self.fps=float(Fraction(fps))
        rng=np.random.default_rng(515)
        self.drops=rng.random((round(1300*intensity),4))

    def apply(self,image,mask,i):
        if mask is None:
            return image
        w,h=mask.size
        base=image.resize(mask.size,Image.Resampling.BILINEAR)
        if self.role=="person":
            ground(base,mask)
            exclude=mask
        else:
            exclude=shelter(mask)
            shade=ImageChops.subtract(exclude,mask).point(lambda v:v*.065)
            base.paste((17,27,42),mask=shade)
        # A soft, top-facing highlight on the tracked silhouette.
        shifted=Image.new("L",mask.size)
        shifted.paste(mask,(1,2))
        edge=ImageChops.subtract(mask,shifted).filter(ImageFilter.GaussianBlur(1.1))
        base.paste((245,235,207),mask=edge.point(lambda v:v*.42))
        streaks=Image.new("L",mask.size)
        draw=ImageDraw.Draw(streaks)
        for u,v,z,l in self.drops:
            speed=h*(.38+.76*z)
            x=round((u*w-.11*speed*i/self.fps)%w)
            y=round((v*h+speed*i/self.fps)%(h+32))-16
            length=round(.46*speed/self.fps)
            draw.line((x,y,x-round(length*.11),y+length),fill=round(34+l*85),width=1)
        alpha=ImageChops.subtract(streaks.filter(ImageFilter.GaussianBlur(.42)),exclude)
        base.paste((212,227,240),mask=alpha)
        # Transfer only the lighting/effects delta to retain the take's fine texture.
        original=image.resize(mask.size,Image.Resampling.BILINEAR)
        gain=ImageChops.subtract(base,original).resize(image.size,Image.Resampling.BILINEAR)
        loss=ImageChops.subtract(original,base).resize(image.size,Image.Resampling.BILINEAR)
        return ImageChops.subtract(ImageChops.add(image,gain),loss)


def run(job):
    path,dest,ff,meta=job["path"],job["dest"],job["ff"],job["meta"]
    w,h=meta["width"],meta["height"]
    selected=sum(end-start for start,end,box in zip(job["starts"],job["starts"][1:]+[meta["frames"]],job["boxes"]) if box)
    fx=Interaction(job["role"],job["amount"],meta["fps"])
    frames=rain.frames(path,w,h,ff)
    writer=rain.writer(path,dest,w,h,meta["fps"],ff)
    tracked=count=0
    try:
        for i,(image,mask) in enumerate(masks(job,frames)):
            count+=1
            if mask is not None:
                tracked+=1
            writer.stdin.write(fx.apply(image,mask,i).tobytes())
    finally:
        frames.close()
        writer.stdin.close()
        writer.wait()
    if writer.returncode or count!=meta["frames"]:
        raise ValueError("The encoder could not finish this clip.")
    if tracked<selected*.9:
        raise ValueError("Tracking lost the subject for more than 10% of selected frames. Try a tighter outline.")
    return dict(tracked=tracked,selected=selected)


if __name__=="__main__":
    try:
        print(json.dumps(run(json.load(sys.stdin))))
    except ValueError as exc:
        print(json.dumps({"error":str(exc)}))
