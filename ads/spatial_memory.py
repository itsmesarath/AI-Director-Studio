"""Recall a guide in the output frame. Only the server can supply its geometry and origin."""
import copy
import re
from PIL import Image, ImageChops
from . import project as P, visual_refs as VR, director_mark

LABELS={"fabric":"Wet fabric","canopy":"Umbrella","background":"Background"}
HINTS={"fabric":r"wet patch|wet seam|wetness|damp|shoulder|shirt|fabric|sleeve|seam",
       "canopy":r"umbrella|canopy|rim","background":r"sky|background|backdrop"}


def recall(v):
    rev=(v.get("provenance") or {}).get("revision") or {}
    s=rev.get("spatial_edit") or {}
    if s.get("remembered"):
        data=s["remembered"]
        return dict(data,locks=data["locks"]+s.get("locks",[]))
    if not s.get("zones") or not s.get("points") or not rev.get("sha256"):
        return None
    return dict(parent=rev["parent"],sha256=rev["sha256"],
                frame={k:s[k] for k in ("x","y","scale","mirror","points","zones","box","size")},
                locks=s.get("locks",[]))


def label(zone,i):
    return LABELS.get(zone.get("role"),f"Guide {i+1}")


def can_address(spec,issue):
    z=spec["remembered"]["frame"]["zones"][spec["memory"]["index"]]
    return issue=="correction" or issue in {"fabric":("dark","light","detail"),
        "canopy":("prop",),"background":("background",)}.get(z.get("role"),())


def select(v,index,change=""):
    data=recall(v)
    zones=data["frame"]["zones"] if data else []
    if type(index) is not int or not 0<=index<len(zones) or v.get("status")=="rejected":
        raise ValueError("Choose a saved region on this still.")
    z=zones[index]
    g=dict(x=.5,y=.5,scale=1,mirror=False,points=copy.deepcopy(z["points"]),zones=[],
           memory=dict(index=index,sha256=v["sha256"]))
    if z.get("role")=="fabric" and re.search(r"\b(?:soften|lighter|lighten|subtle|less|fainter|reduce|paler|barely|slightly)\b",change,re.I):
        g["wash"]=.48
    return g


def requested(v,text):
    """Only choose an unambiguous editable region. Never infer it from a protection clause."""
    data=recall(v)
    if not data:
        return None
    phrase=re.split(r"\b(?:lock|protect|preserve|keep|without|leave|don't|do not)\b",text,flags=re.I)[0]
    if not phrase.strip():
        match=re.search(r"(?:,|\band\b)\s*(?:edit|soften|lighten|darken|adjust|change|refine|fix)\b.*",text,re.I)
        if match:
            phrase=match[0]
    matches=[i for i,z in enumerate(data["frame"]["zones"]) if z.get("role") in HINTS
             and re.search(r"\b(?:"+HINTS[z["role"]]+r")\b",phrase,re.I)]
    if len(matches)==1:
        return select(v,matches[0],text)


def bind(spec,v):
    mem=spec.get("memory")
    if not isinstance(mem,dict) or set(mem)!={"index","sha256"} or mem["sha256"]!=v.get("sha256"):
        raise ValueError("Reopen spatial memory on the source version.")
    expected=select(v,mem["index"])
    if any(spec.get(k)!=value for k,value in expected.items()):
        raise ValueError("The saved region or framing changed. Reopen spatial memory.")
    data=recall(v)
    if len(data["locks"])+len(spec.get("locks",[]))>36:
        raise ValueError("Too many inherited locks. Choose an earlier source version.")
    if data["frame"]["size"]!=spec["size"]:
        raise ValueError("The saved frame size has changed.")
    z=data["frame"]["zones"][mem["index"]]
    if "wash" in spec and (z.get("role")!="fabric" or type(spec["wash"]) not in (int,float) or not 0<=spec["wash"]<=.9):
        raise ValueError("Choose a valid fabric wash.")
    spec.update(remembered=copy.deepcopy(data),region_name=label(z,mem["index"]))


def area(spec,size):
    mask=director_mark.region(spec["points"],size)[0]
    if "adaptive" in spec:
        from .cross_shot import bitmap
        if "adaptive_mask" not in spec:
            raise ValueError("Review the adaptive depth mask first.")
        mask=ImageChops.multiply(mask,bitmap(spec["adaptive_mask"]).resize(size,Image.Resampling.NEAREST))
    if "cross" in spec:
        from .cross_shot import bitmap
        mask=ImageChops.multiply(mask,bitmap(spec["match_mask"]).resize(size,Image.Resampling.NEAREST))
    locks=list(spec.get("locks",[]))
    data=spec.get("remembered")
    if data:
        frame=data["frame"]
        mask=ImageChops.multiply(mask,director_mark.region(frame["points"],size)[0])
        locks.extend(data["locks"])
        # A later guide covers an earlier one wherever their polygons overlap.
        locks.extend(z["points"] for z in frame["zones"][spec["memory"]["index"]+1:])
    for pts in locks:
        mask=ImageChops.subtract(mask,director_mark.region(pts,size)[0])
    if mask.histogram()[255]<max(32,size[0]*size[1]*.0001):
        raise ValueError("The locks cover the edit. Leave a larger area open.")
    return mask


def baseline(root,p,sid,spec):
    from .spatial_edit import canvas
    data=spec.get("remembered")
    if not data or data["frame"]["zones"][spec["memory"]["index"]].get("role")!="fabric":
        return None
    clean=next((v for v in p["shots"][sid]["still"]["versions"] if v["n"]==data["parent"]
                and v["sha256"]==data["sha256"] and v.get("status")!="rejected"),None)
    if not clean:
        raise P.Conflict("The original fabric reference changed. Reopen spatial memory.")
    return canvas(VR.verified(root,p["name"],clean),data["frame"])


def soften(frame,base,mask,amount):
    # Transfer the material from the pre-edit crop, preserving the anchor elsewhere.
    if amount:
        frame.paste(Image.blend(frame,base,amount),mask=mask)
