"""Calibrated depth grids, relative measurements and conservative two-view registration."""
import base64

import numpy as np
from PIL import Image,ImageFilter


def pack(depth,confidence,pose,k,anchors):
    if (depth.ndim!=3 or depth.shape[0]!=2 or confidence.shape!=depth.shape or
            pose.shape!=(2,3,4) or k.shape!=(2,3,3) or min(depth.shape[1:])<28 or
            not all(np.isfinite(a).all() for a in (depth,confidence,pose,k)) or
            np.any(depth<=0) or np.any(k[:,(0,1),(0,1)]<=0)):
        raise ValueError("Invalid depth or cameras.")
    frames=[]
    for z,conf,cam,lens in zip(depth,confidence,pose,k):
        h,w=z.shape
        # All frames retain a common relative coordinate system. Never normalize one view to fit another.
        grid=np.asarray(Image.fromarray(z.astype("f")).resize((w//2,h//2),Image.Resampling.BOX))
        possible=np.asarray(Image.fromarray(conf.astype("f")).resize((w//2,h//2),Image.Resampling.BOX))
        visible=possible>=np.quantile(possible,.1)
        step=float(grid.max())/65534
        code=np.maximum(1,np.rint(grid/step)).astype("<u2")
        frames.append(dict(w=w//2,h=h//2,unit=step,z=base64.b64encode(code.tobytes()).decode("ascii"),
                           valid=base64.b64encode(np.packbits(visible).tobytes()).decode("ascii"),
                           camera=cam.tolist(),lens=(np.diag([.5,.5,1.])@lens).tolist(),
                           range=np.percentile(grid,[2,98]).tolist()))
    return dict(frames=frames,anchors=anchors)


def unpack(frame):
    h,w=frame["h"],frame["w"]
    z=np.frombuffer(base64.b64decode(frame["z"],validate=True),dtype="<u2").reshape(h,w)*frame["unit"]
    valid=np.unpackbits(np.frombuffer(base64.b64decode(frame["valid"],validate=True),dtype="u1"))[:h*w].reshape(h,w)
    return z,valid.astype(bool)


def pixels(frame,points):
    size=np.array([frame["w"],frame["h"]])
    return tuple(np.clip((points*size).astype(int),0,size-1).T[::-1])


def project(first,second,uv,z):
    # The stored poses are camera-to-world. Convert into the second camera before dividing by Z.
    a,b=(np.asarray(f["camera"]) for f in (first,second))
    rays=np.column_stack((uv*[first["w"],first["h"]],np.ones(len(uv))))@np.linalg.inv(first["lens"]).T
    world=(rays*z[:,None])@a[:,:3].T+a[:,3]
    target=(world-b[:,3])@b[:,:3]
    p=target@np.asarray(second["lens"]).T
    return p[:,:2]/np.maximum(p[:,2:],1e-8),target[:,2]


def agreement(frames,grids,links,exclude=None):
    if not links:
        return dict(samples=0,inliers=0,coverage=0,median=None)
    xy=np.asarray(links)[:,:4].reshape(-1,2,2)
    if not np.isfinite(xy).all() or np.any((xy<0)|(xy>1)):
        raise ValueError("Invalid correspondence.")
    pts=[pixels(f,xy[:,i]) for i,f in enumerate(frames)]
    keep=grids[0][1][pts[0]]&grids[1][1][pts[1]]
    if exclude is not None:
        keep&=~(exclude[0][pts[0]]|exclude[1][pts[1]])
    errors=[]
    for i,j in [(0,1),(1,0)]:
        proj,depth=project(frames[i],frames[j],xy[:,i],grids[i][0][pts[i]])
        size=np.array([frames[j]["w"],frames[j]["h"]])
        actual=grids[j][0][pts[j]]
        err=np.linalg.norm(proj-xy[:,j]*size,axis=1)/np.linalg.norm(size)
        errors.append(np.where((depth>0)&(np.abs(depth-actual)<.15*actual),err,np.inf))
    worst=np.maximum(*errors)
    good=(worst<.035)&keep
    cells=np.minimum(2,(xy[good]*3).astype(int))
    coverage=min(len(np.unique(cells[:,i],axis=0)) for i in [0,1])
    median=np.median(worst[keep]) if keep.any() else np.inf
    return dict(samples=int(keep.sum()),inliers=int(good.sum()),coverage=coverage,
                median=round(float(median),5) if np.isfinite(median) else None)


def measure(scene,masks,links,geometry):
    frames=scene["frames"]
    grids=[unpack(f) for f in frames]
    exclude=[]
    for mask,f in zip(masks,frames):
        resized=mask.resize((f["w"],f["h"]),Image.Resampling.NEAREST)
        exclude.append(np.asarray(resized.filter(ImageFilter.MaxFilter(11)))>0)
    static=agreement(frames,grids,scene["anchors"],exclude)
    subject=agreement(frames,grids,links)
    # A garment or moving foot cannot establish a stationary camera relationship.
    aligned=(static["inliers"]>=12 and static["coverage"]>=5 and
             static["inliers"]>=.7*static["samples"])
    note=("Background alignment supported. Inspect depth edges before using the shared view." if aligned else
          "Insufficient shared background. Keep the two views separate and use the earlier shot for appearance only.")
    z,valid=grids[1]
    sel=(np.asarray(masks[1].resize((z.shape[1],z.shape[0]),Image.Resampling.NEAREST))>0)&valid
    stats={}
    if geometry.get("kind")=="feet" and len(geometry.get("parts",[]))==2:
        # Split using matched locations (the pair can be off centre in the frame).
        offset=0
        centers={}
        for part in geometry["parts"]:
            group=links[offset:offset+part["links"]]
            centers[part["target"]]=float(np.median([l[2] for l in group]))
            offset+=part["links"]
        cols=np.flatnonzero(sel.any(axis=0))
        if len(cols)>1:
            a,b=round(centers["left"]*z.shape[1]),round(centers["right"]*z.shape[1])
            gap=np.flatnonzero(~sel[:,a:b].any(axis=0))
            if len(gap):
                mid=int(a+np.median(gap))
                left,right=z[:,:mid][sel[:,:mid]],z[:,mid:][sel[:,mid:]]
                if min(len(left),len(right))>=50:
                    ratios=float(np.median(left)/np.median(right))
                    stats["screen_left_to_right_depth"]=round(ratios,3)
                    note+=(" The boot surfaces are at similar estimated depths." if .90<=ratios<=1.11 else
                           " Check the stride. The boot on screen "+("left" if ratios<1 else "right")+" appears closer.")
    if geometry.get("kind")=="torso" and sel.sum()>=80:
        # Compare upper garment with non-garment pixels immediately beside the seam.
        ys,xs=np.where(sel)
        upper=sel&(np.indices(sel.shape)[0]<=np.percentile(ys,35))
        ring=np.asarray(Image.fromarray(upper.astype("uint8")).filter(ImageFilter.MaxFilter(27)))>0
        outside=ring&~exclude[1]&valid
        if outside.sum()>50:
            ratio=float(np.median(z[upper])/np.median(z[outside]))
            stats["upper_shirt_to_surround_depth"]=round(ratio,3)
            note+=(" The upper shirt appears in front of nearby scenery." if ratio<.9 else
                   " Depth alone cannot separate the shoulder from its surroundings.")
    return dict(model="DA3 Small",aligned=aligned,background=static,subject=subject,
                measurements=stats,summary=note,frames=frames)
