"""Offline set reconstruction. Each camera is registered directly to the approved set."""
import numpy as np
from PIL import Image,ImageDraw
if __package__:
    from .reconstruction_math import pack,unpack,agreement
else:
    from reconstruction_math import pack,unpack,agreement


def point(frame,u,v,z):
    return ((np.linalg.inv(frame["lens"])@[u*frame["w"],v*frame["h"],1])*z)


def observations(frame,rows):
    z,ok=unpack(frame)
    result=[]
    for row in rows:
        x,y,w,h=row["box"]
        if row["score"]<.4 or w*h<.001 or w*h>.7:
            continue
        u,v=x+w/2,y+h/2
        a,b=int(u*frame["w"]),int(v*frame["h"])
        dx,dy=max(1,int(.16*w*frame["w"])),max(1,int(.16*h*frame["h"]))
        region=np.s_[max(0,b-dy):b+dy+1,max(0,a-dx):a+dx+1]
        depths=z[region][ok[region]]
        if depths.size<4:
            continue
        d=float(np.median(depths))
        xyz=point(frame,u,v,d)
        result.append(dict(label=row["label"],box=row["box"],score=row["score"],
                           xyz=xyz.round(5).tolist(),extent=[round(w*frame["w"]*d/frame["lens"][0][0],5),
                                                            round(h*frame["h"]*d/frame["lens"][1][1],5)]))
    return result


def registration(plate,scene,dynamic):
    frames=scene["frames"]
    grids=[unpack(f) for f in frames]
    mask=Image.new("L",(frames[1]["w"],frames[1]["h"]))
    for r in dynamic:
        x,y,w,h=r["box"]
        ImageDraw.Draw(mask).rectangle(((x-.015)*mask.width,(y-.015)*mask.height,
                                        (x+w+.015)*mask.width,(y+h+.015)*mask.height),fill=255)
    stats=agreement(frames,grids,scene["anchors"],[np.zeros_like(grids[0][1]),np.asarray(mask)>0])
    if stats["inliers"]<12 or stats["coverage"]<5 or stats["inliers"]<.7*stats["samples"]:
        return stats,None
    # Compare both predictions of the same plate to resolve pairwise scale ambiguity.
    canonical,valid=unpack(plate)
    paired,keep=grids[0]
    ratios=(canonical/paired)[valid&keep]
    if len(ratios)<.4*valid.size:
        return stats,None
    scale=float(np.median(ratios))
    drift=float(np.percentile(abs(ratios/scale-1),80))
    focal=max(abs(frames[0]["lens"][i][i]/plate["lens"][i][i]-1) for i in (0,1))
    stats.update(scale_drift=round(drift,4),focal_drift=round(focal,4))
    if drift>.15 or focal>.16:
        return stats,None
    a,b=[np.asarray(f["camera"]) for f in frames]
    return stats,dict(scale=round(scale,6),rotation=(a[:,:3].T@b[:,:3]).round(7).tolist(),
                      origin=(scale*a[:,:3].T@(b[:,3]-a[:,3])).round(6).tolist())


def build(paths,images,device,labels,detect):
    from reconstruction_worker import inputs,load,predict,landmarks
    plate=images[0]
    net=load(paths["da3"],device)
    canonical=pack(*predict(net,inputs([plate,plate],device)),[])["frames"][0]
    rows=detect(paths["grounding"],images,labels+["person","umbrella","vehicle"],device)
    marks=observations(canonical,[r for r in rows[0] if r["label"] in labels])
    views=[]
    for im,found in zip(images[1:],rows[1:]):
        if abs(im.width/im.height/(plate.width/plate.height)-1)>.035:
            views.append(dict(aligned=False,reason="Different aspect ratio",objects=[]))
            continue
        rgb=inputs([plate,im],device)
        scene=pack(*predict(net,rgb),landmarks(rgb))
        dynamic=[r for r in found if r["label"] not in labels]
        stats,pose=registration(canonical,scene,dynamic)
        frame=scene["frames"][1]
        objects=observations(frame,dynamic)
        if pose:
            for obj in objects:
                obj["location_xyz"]=(np.asarray(pose["rotation"])@obj["xyz"]*pose["scale"]+pose["origin"]).round(5).tolist()
        views.append(dict(aligned=bool(pose),pose=pose,stats=stats,objects=objects,frame=frame))
    return dict(plate=canonical,landmarks=marks,views=views)
