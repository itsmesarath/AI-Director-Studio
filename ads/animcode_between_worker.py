"""Fit one continuous, landmark-constrained motion field to two local drawings."""
import base64
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
import torch
from torch import nn
import torch.nn.functional as F


def mask_image(cut, size):
    raw = base64.b64decode(cut["runs"])
    bits = np.zeros(cut["w"]*cut["h"], np.uint8)
    for i in range(0,len(raw),6):
        bits[int.from_bytes(raw[i:i+3],"big"):int.from_bytes(raw[i+3:i+6],"big")] = 255
    return Image.fromarray(bits.reshape(cut["h"],cut["w"])).resize(size,Image.Resampling.BILINEAR)


def read(end, size, device):
    with Image.open(end["file"]) as im:
        rgb = im.convert("RGB").resize(size,Image.Resampling.LANCZOS)
    bands = list(rgb.split())+[mask_image(a["cut"],size) for a in end["actors"]]
    return torch.as_tensor(np.stack(bands),device=device).float().unsqueeze(0)/255


def grid(h,w,device):
    y,x = torch.meshgrid(torch.linspace(-1,1,h,device=device),torch.linspace(-1,1,w,device=device),indexing="ij")
    return torch.stack((x,y),-1)[None]


def sample(image,coords):
    return F.grid_sample(image,coords,padding_mode="border",align_corners=True)


def fit(a,b,pairs):
    # The network maps a point halfway through its path to its entire displacement.
    # Work in image percentages so the fitted field can be sampled at render size.
    device = a.device
    h,w = a.shape[-2:]
    scale = min(1,384/max(w,h))
    dh,dw = max(16,round(h*scale)),max(16,round(w*scale))
    xy = grid(dh,dw,device)
    before,after = [F.interpolate(im,(dh,dw),mode="area") for im in (a,b)]
    points = torch.tensor(pairs,device=device,dtype=torch.float32)/50-1
    mid = points.mean(1)
    target = points[:,1]-points[:,0]
    aspect = torch.tensor([w,h],device=device)/max(w,h)
    coords = grid(max(12,dh//4),max(12,dw//4),device)
    basis = torch.cat([coords]+[fn(coords*aspect*f) for f in (3,6,12,20)
                                for fn in (torch.sin,torch.cos)],-1)
    net = nn.Sequential(nn.Linear(basis.shape[-1],48),nn.SiLU(),nn.Linear(48,48),
                        nn.SiLU(),nn.Linear(48,2,bias=False)).to(device)
    nn.init.zeros_(net[-1].weight)
    optimizer = torch.optim.Adam(net.parameters(),lr=.006)
    stable = F.max_pool2d((before-after).abs().amax(1,keepdim=True),9,1,4)<.02
    for step in range(155):
        optimizer.zero_grad(set_to_none=True)
        field = net(basis).permute(0,3,1,2)*.2
        pred = sample(field,mid[None,None])[0,:,0].T
        pin_error = ((pred-target)*aspect).square().sum(1).mean()
        flow = F.interpolate(field,(dh,dw),mode="bilinear",align_corners=True).permute(0,2,3,1)
        da = sample(before,xy-flow*.5)
        db = sample(after,xy+flow*.5)
        error = (da-db).abs()
        match = error[:,:3].mean()+.65*error[:,3:].mean()
        grad = field.diff(dim=2).square().mean()+field.diff(dim=3).square().mean()
        still = (stable*flow.permute(0,3,1,2).abs()).mean()
        loss = 70*pin_error+(.1 if step<45 else 1)*match+48*grad+still*.6
        loss.backward()
        optimizer.step()
    if not torch.isfinite(field).all():
        raise ValueError("Unstable motion. Check the two rigs.")
    # A small low pass filter keeps an eyelid or a strand of hair from
    # pulling the whole contour through an adjacent landmark.
    return F.avg_pool2d(field.detach(),5,1,2,count_include_pad=False)


def render(a,b,field,t):
    h,w = a.shape[-2:]
    xy = grid(h,w,a.device)
    v = sample(field,xy).permute(0,2,3,1)
    for _ in range(3):
        v = sample(field,xy+(.5-t)*v).permute(0,2,3,1)
    left,right = sample(a,xy-t*v),sample(b,xy+(1-t)*v)
    # Favor one side at disocclusions to avoid a second set of eyes or fingers.
    delta = (left-right).abs().amax(1,keepdim=True)
    conflict = F.avg_pool2d(delta,13,1,6).mul(8).clamp(0,1)
    # At the midpoint keep a single contour wherever the two views disagree.
    mix = torch.lerp(torch.full_like(delta,t),torch.full_like(delta,float(t>=.5)),conflict)
    out = torch.lerp(left,right,mix)
    same = F.max_pool2d((a-b).abs().amax(1,keepdim=True),9,1,4)<.004
    return torch.where(same,a,out)


def run(job):
    from runpy import run_path
    encode = run_path(str(Path(__file__).with_name("animcode_matte_worker.py")))["encode"]
    torch.manual_seed(142)
    torch.set_num_threads(4)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    size = tuple(job["size"])
    a,b = [read(end,size,device) for end in job["ends"]]
    pairs = []
    for left,right in zip(*(end["actors"] for end in job["ends"])):
        for pin,point in left["pins"].items():
            pairs.append([point,right["pins"][pin]])
    field = fit(a,b,pairs)
    results = []
    for i,t in enumerate(job["times"]):
        out = render(a,b,field,t)
        rgb = out[0,:3].permute(1,2,0).mul(255).round().byte().cpu().numpy()
        Image.fromarray(rgb).save(Path(job["folder"])/f"{i}.png")
        scale = min(1,960/max(size))
        w,h = [round(n*scale) for n in size]
        masks = F.interpolate(out[:,3:],(h,w),mode="bilinear",align_corners=True)[0]
        score,owner = masks.max(dim=0)
        results.append([dict(w=w,h=h,runs=encode(((owner==j)&(score>.5)).cpu().numpy()))
                        for j in range(len(masks))])
    return dict(masks=results,device=device)


if __name__=="__main__":
    print(json.dumps(run(json.load(sys.stdin)),allow_nan=False))
