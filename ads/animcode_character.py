"""Actor landmarks live in source-image percentages. Motion is timed in clip percentages."""
import json
import math
import re
from . import animcode_skeleton as skeleton, animcode_poses

PINS = ("left", "right", "mouth", "hair", "cloth", "elbow", "wrist", "tip", "knuckle", "ribbon")+skeleton.PINS
LIVING = dict(life=(0,100), brow=(-100,100), squint=(-100,100), follow=(0,100),
              partner=(0,100), curl=(-18,18), wind=(0,100))
LIMITS = dict(**LIVING, tilt=(-8,8), nod=(-100,100), gazeX=(-100,100), gazeY=(-100,100),
              smile=(-100,100), blink=(0,100), breath=(0,100), hair=(0,100),
              cloth=(0,100), bend=(-14,14), wrist=(-22,22))


CONTROLS={**LIMITS,**skeleton.LIMITS}


def num(value, lo=0, hi=100):
    if type(value) not in (int,float) or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"Use a value between {lo} and {hi}.")
    return round(value, 3)


def pair(point, limits=(0,100)):
    if not isinstance(point,list) or len(point)!=2:
        raise ValueError("Use pairs of numbers for pins and keys.")
    return [num(point[0]), num(point[1], *limits)]


MESH = dict(detail=2, blend=48, shape=76, fabric=0)


def mesh_settings(actor, raw):
    if not isinstance(raw,dict) or set(raw)-MESH.keys():
        raise ValueError("Choose mesh detail, blend, shape or fabric.")
    if not actor.get("cut"):
        raise ValueError("Separate characters before enabling the mesh.")
    skeleton.check(actor,"lean")
    values={**MESH,**raw}
    for key,value in values.items():
        low,high=(1,3) if key=="detail" else (0,100)
        if type(value) is not int or not low<=value<=high:
            raise ValueError(f"Mesh {key} needs a whole number from {low} to {high}.")
    if values["fabric"] and "cloth" not in actor["pins"]:
        raise ValueError("Place a cloth pin before adding mesh fabric motion.")
    return values


def actor(raw):
    if not isinstance(raw,dict) or not isinstance(raw.get("pins"),dict) or not isinstance(raw.get("tracks",{}),dict):
        raise ValueError("Check the actor's landmarks and performance tracks.")
    name = str(raw.get("name","")).strip()
    if not 1 <= len(name) <= 40:
        raise ValueError("Name each actor using up to 40 characters.")
    pins = {k:pair(v) for k,v in raw["pins"].items() if k in PINS}
    if not {"left","right"} <= pins.keys() or math.dist(pins["left"],pins["right"]) < .1:
        raise ValueError("Place both eye centers on the source image.")
    tracks = {}
    for prop, keys in raw.get("tracks",{}).items():
        if prop not in CONTROLS or not isinstance(keys,list) or not 1 <= len(keys) <= 24:
            raise ValueError("Use up to 24 keys per character control.")
        unique = dict(pair(k,CONTROLS[prop]) for k in keys)
        tracks[prop] = [[t, unique[t]] for t in sorted(unique)]
    result=dict(name=name,pins=pins,tracks=tracks)
    if "cut" in raw:
        from .animcode_separation import validate
        result["cut"]=validate(raw["cut"])
    if "mesh" in raw:
        result["mesh"]=mesh_settings(result,raw["mesh"])
    animcode_poses.restore(result,raw)
    for prop in tracks:
        skeleton.check(result,prop)
    return result


def restore(row, raw):
    if row["kind"]=="art" and raw.get("actors"):
        if not isinstance(raw["actors"],list) or len(raw["actors"])>6:
            raise ValueError("Use up to six actors per art layer.")
        row["actors"]=[actor(a) for a in raw["actors"]]
    if row["kind"]=="butterfly" and raw.get("link"):
        link=raw["link"]
        if not isinstance(link,dict) or not link.get("name") or num(link.get("start"))>=num(link.get("end")):
            raise ValueError("Choose a start before the end of the contact.")
        row["link"]=dict(name=str(link["name"])[:40],start=link["start"],end=link["end"])


def cast(rows):
    people={}
    for row in rows:
        group=row.get("actors",[])
        if any(a.get("mesh") or a.get("poses") for a in group) and not all(a.get("cut") for a in group):
            raise ValueError("Separate all characters on the art layer before using a mesh.")
        for a in group:
            key=a["name"].casefold()
            if key in people:
                raise ValueError("Use unique actor names.")
            people[key]=a
    return people


def edit(message,rows,infer):
    cmd=re.sub(r"(?i)^(?:please )?anim\s*code[,: ]*", "", message.strip()).strip(" .!")
    people=cast(rows)
    def person(name):
        if name.casefold() not in people:
            raise ValueError("Set up that actor in Layers → Characters first.")
        return people[name.casefold()]
    pose=animcode_poses.edit(cmd,person)
    if pose:
        return pose
    switch=re.fullmatch(r"(enable|disable|clear|reset) (?:character )?mesh(?: animation)?(?: for (.+))?",cmd,re.I)
    adjust=re.fullmatch(r"set (.+?) mesh (detail|blend|shape|fabric) (?:to )?(-?\d+)%?",cmd,re.I)
    if switch or adjust:
        if not people:
            raise ValueError("Add characters and separate their artwork first.")
        target=adjust[1] if adjust else switch[2]
        group=list(people.values()) if not target or target.lower() in ("all","all characters") else [person(target)]
        for a in group:
            if adjust:
                settings={**a.get("mesh",{}),adjust[2].lower():int(adjust[3])}
                a["mesh"]=mesh_settings(a,settings)
            elif switch[1].lower() in ("disable","clear"):
                a.pop("mesh",None)
            else:
                a["mesh"]=mesh_settings(a,{} if switch[1].lower()=="reset" else a.get("mesh",{}))
        return "Character mesh · "+" / ".join(a["name"]+" · "+(", ".join(f"{k} {v}" for k,v in a["mesh"].items()) if "mesh" in a else "off") for a in group)
    result=skeleton.edit(cmd,people,person)
    if result:
        return result
    def check_target(a, prop):
        skeleton.check(a,prop)
        if prop=="curl" and not {"elbow","wrist","tip"} <= a["pins"].keys():
            raise ValueError("Place elbow, wrist and fingertip pins before curling the finger.")
        if prop=="follow" and not any(r["kind"]=="butterfly" and r["visible"] for r in rows):
            raise ValueError("Show a butterfly layer for follow.")
        if prop=="partner" and not any(a in r.get("actors",[]) and len(r["actors"])>1 for r in rows):
            raise ValueError("Place two actors on the same art layer for partner gaze.")

    m=re.fullmatch(r"(?:(enable|clear|disable) )?living characters(?: for (.+))?",cmd,re.I)
    if m:
        actors=[person(m[2])] if m[2] else list(people.values())
        if not actors:
            raise ValueError("Mark the eyes of each actor in Characters first.")
        clear=(m[1] or "").lower() in ("disable","clear")
        for a in actors:
            if clear:
                for prop in LIVING:
                    a["tracks"].pop(prop,None)
            else:
                a["tracks"].setdefault("life",[[0,58]])
                if any(k in a["pins"] for k in ("hair","ribbon","cloth")):
                    a["tracks"].setdefault("wind",[[0,42]])
        return ("Cleared" if clear else "Enabled")+" Living Characters · "+", ".join(a["name"] for a in actors)
    m=re.fullmatch(r"rig (.+?) eyes ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)((?: (?:"+"|".join(PINS[2:])+r") [\d.]+ [\d.]+)*)",cmd,re.I)
    if m:
        row=next((x for x in rows if x["kind"]=="art"),None)
        if not row:
            raise ValueError("Choose an art layer for this character.")
        name=m[1]
        pins=dict(left=[float(m[2]),float(m[3])],right=[float(m[4]),float(m[5])])
        for k,x,y in re.findall(r" (\w+) ([\d.]+) ([\d.]+)",m[6]):
            pins[k.lower()]=[float(x),float(y)]
        if name.casefold() in people:
            person(name)["pins"].update(pins)
        else:
            row.setdefault("actors",[]).append(actor(dict(name=name,pins=pins)))
        return "Aligned "+name+" on the source image."
    m=re.fullmatch(r"(?:set|move) (.+?) ("+"|".join(PINS)+r") pin (?:to )?([\d.]+) [ ,]*([\d.]+)",cmd,re.I)
    if m:
        person(m[1])["pins"][m[2].lower()]=[num(float(m[3])),num(float(m[4]))]
        return "Updated "+m[1]+" · "+m[2]
    m=re.fullmatch(r"(?:clear|remove) (.+?) ("+"|".join(PINS)+r") pin",cmd,re.I)
    if m:
        a = person(m[1])
        a["pins"].pop(m[2].lower(),None)
        if m[2].lower() in ("neck","root"):
            a.pop("mesh",None)
        if m[2].lower()=="cloth" and a.get("mesh"):
            a["mesh"]["fabric"]=0
        for prop,required in skeleton.NEEDS.items():
            if m[2].lower() in required:
                a["tracks"].pop(prop,None)
        if m[2].lower() in ("elbow","wrist","tip"):
            a["tracks"].pop("curl",None)
            for row in rows:
                if row.get("link",{}).get("name")==a["name"]:
                    row.pop("link")
        return "Removed "+m[2]+" landmark."
    m=re.fullmatch(r"remove actor (.+)",cmd,re.I)
    if m:
        a=person(m[1])
        for row in rows:
            if a in row.get("actors",[]):row["actors"].remove(a)
            if row.get("link",{}).get("name")==a["name"]:row.pop("link")
        return "Removed "+a["name"]+" and released contacts."
    m=re.fullmatch(r"(?:attach|link|land) (.+?) (?:to|on) (.+?)(?:'s)? (?:tip|hand|fingertip) from ([\d.]+)%? to ([\d.]+)%?",cmd,re.I)
    detach=re.fullmatch(r"(?:detach|unlink) (.+)",cmd,re.I)
    if m or detach:
        name=(m or detach)[1].lower()
        choices=[r for r in rows if r["kind"]=="butterfly" and name in (r["name"].lower(),"butterfly")]
        if len(choices)!=1:raise ValueError("Choose a unique butterfly layer.")
        if detach:
            choices[0].pop("link",None)
            return "Released the butterfly."
        a=person(m[2])
        if not {"elbow","wrist","tip"} <= a["pins"].keys():
            raise ValueError("Mark the elbow, wrist and fingertip first.")
        choices[0]["link"]=dict(name=a["name"],start=float(m[3]),end=float(m[4]))
        return "Linked "+choices[0]["name"]+" to "+a["name"]+"'s fingertip."
    joint=re.fullmatch(r"(set|clear) (.+?) (upper ?arm|forearm|hand|thigh|shin|foot|chest)(?: ([ab]))?(?: to (-?[\d.]+)(?:°| degrees?)?)?(?: at ([\d.]+)%)?",cmd,re.I)
    if joint:
        key=joint[3].lower().replace(" ","")
        if key=="chest" and joint[4]:
            raise ValueError("Use chest for the torso.")
        if (joint[4] or "").lower()=="b":
            key+="b"
        cmd=f"{joint[1]} {joint[2]} {key}"
        if joint[5]:cmd+=" to "+joint[5]
        if joint[6]:cmd+=" at "+joint[6]+"%"
    m=re.fullmatch(r"(set|clear) (.+?) ("+"|".join(CONTROLS)+r")(?: to (-?[\d.]+)%?)?(?: at ([\d.]+)%)?",cmd,re.I)
    if m:
        a=person(m[2])
        prop=next(k for k in CONTROLS if k.lower()==m[3].lower())
        keys=a["tracks"].pop(prop,[])
        if m[5]:
            time=num(float(m[5]))
            keys=[k for k in keys if k[0]!=time]
        else:
            time=0
            keys=[]
        if m[1].lower()=="set":
            check_target(a,prop)
            if not m[4]:raise ValueError("Specify a motion value.")
            keys.append([time,num(float(m[4]),*CONTROLS[prop])])
        if keys:a["tracks"][prop]=keys
        return "Updated "+a["name"]+" · "+prop
    m=re.fullmatch(r"rename actor (.+?) to (.+)",cmd,re.I)
    if m:
        a=person(m[1])
        for row in rows:
            if row.get("link",{}).get("name")==a["name"]:
                row["link"]["name"]=m[2].strip()
        a["name"]=m[2].strip()
        return "Renamed the actor and updated linked motion."
    named = any(re.search(r"(?<!\w)"+re.escape(name)+r"(?!\w)",cmd.casefold()) for name in people)
    performance = named and re.search(
        r"\b(?:nod|blink|smil[ei]|breath|tilt|glanc|wav[ei]|rais[ei]|gestur|look|gaze|sway|turn|lean|wink|react|flutter|curl|brow|squint|follow|wind|partner|walk|reach|shift|step|crouch)\w*",
        cmd,re.I)
    if not performance and not re.match(r"(?:direct (?:the )?(?:articulated (?:characters|motion|animation)|articulation|joint motion)|direct (?:the )?skeletal (?:animation|motion)|direct (?:the )?living characters|living characters|direct (?:the )?(?:character |cast )?performance|animate (?:the )?(?:characters|cast|actors)|character animation)\b",cmd,re.I):
        return
    if not people:
        raise ValueError("Open Layers → Characters and mark the eyes of each actor first.")
    spec=dict(type="object",required=["moves"],additionalProperties=False,properties=dict(moves=dict(
        type="array",minItems=1,maxItems=36,items=dict(type="object",required=["name","control","keys"],
        additionalProperties=False,properties=dict(name=dict(type="string",enum=[a["name"] for a in people.values()]),
        control=dict(type="string",enum=list(CONTROLS)),keys=dict(type="array",minItems=1,maxItems=12,
        items=dict(type="array",minItems=2,maxItems=2,items=dict(type="number"))))))))
    # Exact cue sheets never need a model to copy numbers or re-author unrelated tracks.
    explicit=[]
    if re.search(r"\[\s*\[",cmd):
        pattern=r"(?<!\w)("+"|".join(re.escape(a["name"]) for a in people.values())+r")\s+(\w+)\s*(\[\s*\[.*?\]\s*\])"
        for name,prop,text in re.findall(pattern,cmd,re.I|re.S):
            control=next((k for k in CONTROLS if k.casefold()==prop.casefold()),None)
            if not control:
                raise ValueError("Unknown performance control "+prop)
            explicit.append(dict(name=name,control=control,keys=json.loads(text)))
        if not explicit or len(explicit)!=len(re.findall(r"\[\s*\[",cmd)):
            raise ValueError("Write each cue as Actor control [[time,value],[time,value]].")
    cast_info=[dict(name=a["name"],pins=list(a["pins"]),existing=list(a["tracks"])) for a in people.values()]
    payload=dict(brief=cmd,limits=CONTROLS,cast=cast_info,
                 butterflies=[r["name"] for r in rows if r["kind"]=="butterfly" and r["visible"]],
                 contacts=[r["link"] for r in rows if r.get("link")])
    for trial in range(2):
        data=dict(moves=explicit) if explicit else infer(DIRECTION+"\n"+skeleton.DIRECTION,payload,spec)
        try:
            if not isinstance(data,dict) or not isinstance(data.get("moves"),list) or not 1<=len(data["moves"])<=36:
                raise ValueError("Return a list of performance moves.")
            changes=[]
            for move in data["moves"]:
                if not isinstance(move,dict) or not isinstance(move.get("name"),str) or not isinstance(move.get("control"),str) or move["control"] not in CONTROLS:
                    raise ValueError("Choose valid performers and controls.")
                a=person(move["name"])
                prop=move["control"]
                check_target(a,prop)
                needs={"smile":["mouth"],"hair":["hair"],"cloth":["cloth"],
                       "bend":["elbow","wrist","tip"],"wrist":["elbow","wrist","tip"]}
                if not set(needs.get(prop,[])) <= a["pins"].keys():
                    raise ValueError(a["name"]+" lacks pins for "+prop+". Omit it.")
                clean=actor(dict(a,tracks={prop:move.get("keys")}))
                if any(b is a and k==prop for b,k,_ in changes):
                    raise ValueError("Use one move per actor and control.")
                if not explicit and a["tracks"].get(prop)==clean["tracks"][prop]:
                    continue
                changes.append((a,prop,clean["tracks"][prop]))
            missing=[name for name,a in people.items() if name in cmd.casefold() and not any(b is a for b,_,_ in changes)]
            if not changes:
                raise ValueError("Give new motion keys for the requested change.")
            if missing and not explicit:
                raise ValueError("Include moves for "+", ".join(missing))
            for a,k,keys in changes:a["tracks"][k]=keys
            return "Performance · "+", ".join(dict.fromkeys(a["name"]+" "+k for a,k,_ in changes))
        except ValueError as exc:
            if trial or explicit:raise
            payload["correction"]=str(exc)


DIRECTION="""Direct a restrained animated performance. Use the actual cast names and available pins.
Return moves only. Each move sets ONE control on ONE actor. Each key is [time in percent from 0 to 100,value].
Respect numeric limits. Vary timing between actors. Tilt, bend and wrist use degrees clockwise.
bend rotates the forearm about elbow; wrist is relative to that. Positive nod and gazeY point down, gazeX right.
Blink keys are isolated events [peak time,100], not curves. For other controls use smooth arcs and holds.
Breath, cloth and hair are continuous movement strengths, e.g. [[0,45]]. Smile requires mouth. Hair and cloth
each require their pin. Arm controls require elbow, wrist and tip. Use only requested controls.
Living Characters: life 0 to 100 adds subtle eye darts, spontaneous blinks (unless authored), head settling,
breathing and cheek motion. Brow lift is positive, negative is a frown. Positive squint narrows eyes,
negative opens them. Follow tracks the visible butterfly and partner looks toward the nearest other actor
on the same art layer, each 0 to 100 strength. Fade follow before looking at a partner. Curl is the finger
angle in degrees from -18 to 18 around knuckle, requires elbow, wrist and tip. Wind 0 to 100 adds delayed
secondary motion to hair, ribbon and cloth pins. Use exact lowercase control names and percentages."""
