"""Bounded framing and selective focus for AnimCode. No scene code is sent for camera direction."""
import json
import math
import re

BOUNDS = {"time": (0,100), "x": (0,100), "y": (0,100), "zoom": (100,250), "blur": (0,100)}
LIMIT = 16


def validate(keys, available=None):
    if not isinstance(keys,list) or len(keys)>LIMIT:
        raise ValueError("Use up to 16 camera keys.")
    timeline={}
    for row in keys:
        if not isinstance(row,dict) or set(row)!=set(BOUNDS)|{"target"}:
            raise ValueError("Each camera key needs time, x, y, zoom, blur and target.")
        key={}
        for name,(low,high) in BOUNDS.items():
            n=row[name]
            if type(n) not in (int,float) or not math.isfinite(n) or not low<=n<=high:
                raise ValueError(f"Camera {name} must be between {low} and {high}.")
            key[name]=round(n,3)
        target=row["target"]
        if not isinstance(target,str) or not re.fullmatch(r"frame|butterfly|(?:face|hand) [^\r\n]{1,40}",target):
            raise ValueError("Choose a valid camera target.")
        if available is not None and target not in available:
            raise ValueError("Use only available focus targets: "+", ".join(available))
        key["target"]=target
        if key["time"] in timeline:
            raise ValueError("Use unique camera key times.")
        timeline[key["time"]]=key
    return [timeline[t] for t in sorted(timeline)]


def landmarks(current):
    points={"frame":[50,50]}
    for layer in (current.get("layers") or [])[:16]:
        if not isinstance(layer,dict) or not layer.get("visible",True):
            continue
        if layer.get("kind")=="butterfly":
            points["butterfly"]=dict(path=[k[:3] for k in layer.get("keys",[])[:10] if isinstance(k,list)],
                                     contact=layer.get("link"))
        for actor in layer.get("actors",[])[:6]:
            pins=actor["pins"]
            name=actor["name"]
            points["face "+name]=[round((x+y)/2,2) for x,y in zip(pins["left"],pins["right"])]
            if all(p in pins for p in ("tip","wrist","elbow")):
                points["hand "+name]=pins["tip"]
    return points


PROMPT="""Plan one smooth cinematic camera move across the existing animation. Return a camera key list only.
Every field is a number in percent except target. Time 0 is start, 100 end. Zoom 100 shows the whole frame,
130 is a gentle push in and 200 a close shot. X and Y are framing center, measured from the top left.
Target is independent of framing and follows the exact animated focal point. Blur 0 keeps everything sharp,
40 is a gentle focus pull. Use the supplied landmarks. Avoid fast camera moves, cutoff faces and leaving a
moving subject outside the frame. Aim for 3 to 6 distinct keys, including 0 and 100. Respect requested numeric
values. Stay on a hand through contact. Use only the listed targets, exactly as given. No invented shots."""


def direction(cmd,current,infer,base):
    if not re.match(r"(?i)^(?:(?:open|show|set|clear|delete|remove|direct|plan|edit) (?:the )?)?camera\b",cmd):
        return
    points=landmarks(current)
    keys=base.get("camera",[])
    if re.fullmatch(r"(?i)(?:clear|remove) (?:the )?camera(?: move| keys)?",cmd):
        keys=[]
    elif re.fullmatch(r"(?i)(?:(?:open|edit|show) (?:the )?)?camera(?: controls| keys)?",cmd):
        pass
    elif re.match(r"(?i)^(?:direct|plan) (?:the )?camera\b",cmd):
        if not infer:
            raise ValueError("Start a local model or set individual camera keys.")
        props={k:dict(type="number",minimum=lo,maximum=hi) for k,(lo,hi) in BOUNDS.items()}
        props["target"]=dict(type="string",enum=list(points))
        item=dict(type="object",required=list(props),properties=props,additionalProperties=False)
        schema=dict(type="object",required=["keys"],additionalProperties=False,
                    properties=dict(keys=dict(type="array",items=item,minItems=2,maxItems=LIMIT)))
        payload=dict(request=cmd,targets=points,previous=keys,aspect=current.get("aspect"),seconds=current.get("seconds"))
        for attempt in range(2):
            data=infer(PROMPT,json.dumps(payload),schema,creative=True,ranking=True)
            data=data[0] if isinstance(data,tuple) else data
            try:
                keys=validate(data.get("keys") if isinstance(data,dict) else None,points)
                if len(keys)<2:
                    raise ValueError("Give at least two camera keys.")
                break
            except ValueError as exc:
                if attempt:
                    raise
                payload["correction"]=str(exc)
    else:
        m=re.fullmatch(r"(?i)(set |delete |remove )?camera key(?: at)? (\d+(?:\.\d+)?)%?(.*)",cmd)
        if not m:
            raise ValueError("Try Direct camera followed by your brief, or Set camera key at 50% zoom 135.")
        time=round(float(m[2]),3)
        row=next((k.copy() for k in keys if k["time"]==time),None)
        keys=[k for k in keys if k["time"]!=time]
        if (m[1] or "").lower() in ("delete ","remove "):
            if not row or m[3].strip():
                raise ValueError("Choose the exact time of a camera key to remove.")
        else:
            row=row or dict(time=time,x=50,y=50,zoom=100,blur=0,target="frame")
            rest=m[3].lower().replace(","," ").strip()
            target=re.search(r"(?:^|\s)(?:focus|target)\s+(.+)$",rest)
            if target:
                row["target"]=next((t for t in points if t.lower()==target[1].strip()),"")
                rest=rest[:target.start()].strip()
            while rest:
                param=re.match(r"^(x|y|zoom|blur)\s*(?:=|to)?\s*(-?\d+(?:\.\d+)?)%?(?:\s+|$)",rest)
                if not param:
                    raise ValueError("Use X, Y, zoom and blur, followed by the focus target.")
                row[param[1]]=float(param[2])
                rest=rest[param.end():]
            keys.append(row)
        keys=validate(keys,points)
    if keys:
        base["camera"]=keys
    else:
        base.pop("camera",None)
    return dict(op="cinematic",cinematic=base,cameraPanel=True,
                reply=f"Camera · {len(keys)} keys. Preview the framing and focus before applying.")
