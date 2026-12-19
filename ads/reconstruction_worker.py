"""Depth Anything 3 Small adapter for the offline, one-job Studio vision worker."""
import sys
import contextlib
from pathlib import Path
import numpy as np
from PIL import Image
import torch


def inputs(frames,device):
    w,h=frames[0].size
    if any(abs(im.width/im.height/(w/h)-1)>.035 for im in frames):
        raise ValueError("Compare shots with the same aspect ratio.")
    dims=tuple(max(56,round(d*518/max(w,h)/14)*14) for d in (w,h))
    return torch.stack([torch.from_numpy(np.array(im.resize(dims,Image.Resampling.BICUBIC)))
                        for im in frames]).to(device).permute(0,3,1,2).float().div_(255).unsqueeze(0)


def load(path,device):
    from safetensors.torch import load_file
    sys.path.insert(0,str(Path(__file__).resolve().parent/"vendor"))
    from depth_anything_3.model.dinov2.dinov2 import DinoV2
    from depth_anything_3.model.dualdpt import DualDPT
    from depth_anything_3.model.cam_dec import CameraDec
    with contextlib.redirect_stdout(sys.stderr):
        net=torch.nn.ModuleDict(dict(
            backbone=DinoV2("vits",[5,7,9,11],alt_start=4,qknorm_start=4,rope_start=4,cat_token=True),
            head=DualDPT(dim_in=768,output_dim=2,features=64,out_channels=[48,96,192,384]),
            cam_dec=CameraDec(dim_in=768)))
    weights=load_file(str(Path(path)/"model.safetensors"))
    state={k.removeprefix("model."):v for k,v in weights.items()
           if k.startswith(("model.backbone.","model.head.","model.cam_dec."))}
    # Safetensors stores the LayerNorm shared across pyramid levels only once.
    names={id(v):k for k,v in net.named_parameters()}
    for k,v in net.named_parameters(remove_duplicate=False):
        state.setdefault(k,state[names[id(v)]])
    net.load_state_dict(state,strict=True)
    return net.to(device).eval()


@torch.inference_mode()
def predict(net,rgb):
    from depth_anything_3.model.utils.transform import pose_encoding_to_extri_intri
    h,w=rgb.shape[-2:]
    mean=rgb.new_tensor([.485,.456,.406]).view(1,1,3,1,1)
    std=rgb.new_tensor([.229,.224,.225]).view(1,1,3,1,1)
    with contextlib.redirect_stdout(sys.stderr):
        feats,_=net.backbone((rgb-mean)/std,cam_token=None)
        result=net.head(feats,h,w,patch_start_idx=0)
        cameras,k=pose_encoding_to_extri_intri(net.cam_dec(feats[-1][1]),(h,w))
    return tuple(a[0].float().cpu().numpy() for a in (result["depth"],result["depth_conf"],cameras,k))


def landmarks(rgb):
    """Independent two-way patch checks. Never validate the camera on its own predictions."""
    import torch.nn.functional as F
    gray=rgb[0].mean(1,keepdim=True)
    h,w=gray.shape[-2:]
    # Pick one textured corner per tile. Reject flat patches and repeated patterns.
    dy,dx=torch.gradient(gray,dim=(-2,-1))
    xx,xy,yy=[F.avg_pool2d(x,5,1,2) for x in (dx*dx,dx*dy,dy*dy)]
    score=xx*yy-xy.square()-.04*(xx+yy).square()
    score[:,:,:10,:]=score[:,:,-10:,:]=score[:,:,:,:10]=score[:,:,:,-10:]=0
    values,ids=F.max_pool2d(score,16,16,return_indices=True)
    data=[]
    for frame,idx,value in zip(rgb[0],ids,values):
        indices=idx[value>1e-6]
        if len(indices)<2:
            return []
        y,x=indices//w,indices%w
        offset=torch.arange(-9,10,2,device=rgb.device)
        patch=frame[:,y[:,None,None]+offset[:,None],x[:,None,None]+offset].permute(1,0,2,3).flatten(1)
        data.append((F.normalize(patch-patch.mean(1,keepdim=True)),torch.stack(((x+.5)/w,(y+.5)/h),1)))
    (a,uv),(b,st)=data
    similarity=a@b.T
    best,j=similarity.topk(2,dim=1)
    back,i=similarity.topk(2,dim=0)
    dest=j[:,0]
    keep=(i[0,dest]==torch.arange(len(a),device=a.device))&(best[:,0]>.87)
    keep&=(best[:,0]-best[:,1]>.05)&((back[0]-back[1])[dest]>.05)
    return torch.cat((uv[keep],st[dest[keep]]),dim=1).cpu().tolist()


def reconstruct(path,frames,device):
    from reconstruction_math import pack
    rgb=inputs(frames,device)
    return pack(*predict(load(path,device),rgb),landmarks(rgb))
