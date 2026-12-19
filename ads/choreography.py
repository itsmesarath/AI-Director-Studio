"""Per-cut rehearsal cues. Inference is preview only until the director saves it."""
import math
import re

from . import project as P, sequence as SQ

TOUCH = ("none", "join", "reach", "release", "wave")
GRIPS = ("none", "hold", "tilt", "pass")
PACE = ("script", "still", "walk", "brisk")
HANDS = ("left", "right")


def _stamp(p, sh, i):
    return SQ.digest([sh["cuts"][i], sh["length_s"], sh.get("opens"), sh.get("first"),
                      sh.get("blocking"), sh.get("sides"), sh.get("facing"),
                      [(u, p["library"].get(u["item"], {}).get("name")) for u in sh["uses"]]])


def _saved(p, sh, i):
    item = sh.get("choreography", {}).get(str(i))
    if item and i < len(sh.get("cuts", [])) and item.get("stamp") == _stamp(p, sh, i):
        return item["cue"]


def _names(r):
    people = [a for a in r["actors"] if a["figure"]]
    props = [a for a in r["actors"] if not a["person"]]
    return people, props


def infer(r):
    people, props = _names(r)
    if not people:
        return None
    lead = next((a for a in people if a["name"] == r["subject"]), people[0])
    other = next((a for a in people if a!=lead),None)
    text = r["action"]
    pair = len(people)==2
    contact = pair and re.search(r"\bhand[- ]in[- ]hand\b|\bholding hands\b",text,re.I)
    reaching = 1 if other and other["start"][0]>lead["start"][0] else -1
    cue = dict(lead=lead["id"], partner=other["id"] if other else "", prop="", grip="none",
               touch="join" if contact else "none", hand="left" if reaching==1 else "right",
               receive="right", pace="script", at=55)
    if r["board"]:
        return dict(cue,touch="none")
    for prop in props:
        word = re.escape(prop["name"])
        if not re.search(r"\b"+word+r"\b",text,re.I):
            continue
        if pair:
            # Receiver takes the named prop from the giver. Bind each hand to its clause.
            for giver, taker in (people,people[::-1]):
                transfer = re.search(re.escape(taker["name"])+r"([^.;]{0,90}?)\btakes?\b([^.;]{0,95}?)"+
                    word+r"\s+from\s+"+re.escape(giver["name"])+r"(?:'s|’s)?(?:\s+(left|right) hand)?",text,re.I)
                if transfer:
                    hand = re.search(r"(left|right) hand",transfer[1]+transfer[2],re.I)
                    if transfer[3] and hand:
                        return dict(cue,lead=giver["id"],partner=taker["id"],prop=prop["id"],grip="pass",
                                    hand=transfer[3].lower(),receive=hand[1].lower(),touch="none")
        for a in people:
            name = re.escape(a["name"])
            hand = (re.search(word+r"\s+in\s+"+name+r"(?:'s|’s)\s+(left|right) hand",text,re.I)
                    or re.search(name+r"\s+(?:holds?|tilts?|carries|raises?)\s+(?:the\s+)?"+word+
                                 r"\s+in\s+(?:his|her|their)\s+(left|right) hand",text,re.I))
            if hand:
                target = next((b["id"] for b in people if b!=a), "")
                return dict(cue,lead=a["id"],partner=target,prop=prop["id"],hand=hand[1].lower(),
                            grip="tilt" if prop.get("tilt") and pair else "hold")
    if re.search(re.escape(lead["name"])+r"\s+waves?\b",text,re.I):
        cue["touch"]="wave"
    return cue


def validate(r,cue):
    people, props = _names(r)
    ids = [a["id"] for a in people]
    if not isinstance(cue,dict) or not ids:
        raise ValueError("Choose a cut with visible performers.")
    out={}
    for key,allowed in (("lead",ids),("partner",[""]+ids),("prop",[""]+[a["id"] for a in props]),
                        ("grip",GRIPS),("touch",TOUCH),("pace",PACE),("hand",HANDS),("receive",HANDS)):
        if cue.get(key) not in allowed:
            raise ValueError("Check the selected "+key+".")
        out[key]=cue[key]
    if type(cue.get("at")) is not int or not 15<=cue["at"]<=85:
        raise ValueError("Place the gesture between 15% and 85% of this cut.")
    out["at"]=cue["at"]
    if out["lead"]==out["partner"] or (not out["partner"] and
            (out["touch"] in ("join","reach","release") or out["grip"] in ("pass","tilt"))):
        raise ValueError("Choose a different partner for this interaction.")
    if out["grip"]!="none" and not out["prop"]:
        raise ValueError("Choose the prop that moves with the hand.")
    if out["grip"]=="pass" and out["touch"]!="none":
        raise ValueError("Finish the handoff before adding another hand gesture.")
    if out["grip"]=="none":
        out["prop"]=""
    return out


def _active(q):
    return q and (q["touch"]!="none" or q["grip"]!="none" or q["pace"]!="script")


def _text(p,sh,i,q,lead=0):
    c=sh["cuts"][i]
    start=c["start"]
    at=round((start+(c["end"]-start)*q["at"]/100)*100)/100+lead
    when=f"At {at:.2f} seconds"
    name=lambda key:p["library"][q[key]]["name"] if q[key] else ""
    a,b,obj=name("lead"),name("partner"),name("prop")
    hand=q["hand"]
    grip=q["grip"]
    joint = ("left" if hand=="right" else "right") if grip!="none" else hand
    words=[]
    if q["pace"]!="script":
        motion={"walk":"walks with an even stride","brisk":"walks briskly with planted steps","still":"keeps both feet planted"}
        words.append(f"{a} {motion[q['pace']]}.")
    if q["touch"]=="join":
        words.append(f"{a} keeps the {joint} hand joined with {b}'s hand throughout this cut.")
    elif q["touch"]=="reach":
        words.append(f"{when}, {a}'s {joint} hand meets {b}'s hand and stays in contact.")
    elif q["touch"]=="release":
        words.append(f"{a}'s {joint} hand holds {b}'s hand until {at:.2f} seconds, then lets go.")
    elif q["touch"]=="wave":
        words.append(f"{when}, {a} waves with the {joint} hand and lowers it.")
    if grip=="pass":
        words.append(f"{a} holds {obj} in the {hand} hand. {when}, {b} takes it with the {q['receive']} hand before {a} releases it. Keep one continuous prop.")
    elif grip!="none":
        words.append(f"{a} keeps a steady {hand}-hand grip on {obj}.")
        if grip=="tilt":
            words.append(f"{when}, {obj} tilts toward {b} around that grip.")
    return " ".join(words)


def words(p,sh,i,lead=0):
    q=_saved(p,sh,i)
    return _text(p,sh,i,q,lead) if _active(q) else ""


def _ease(value):
    t=min(1,max(0,value))
    return t*t*(3-2*t)


def _mix(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))


def _arm(shoulder,goal,height,side):
    """Two equal arm segments with the elbow below the reach line."""
    x,y=shoulder
    dx,dy=goal[0]-x,goal[1]-y
    dist=max(1e-6,math.hypot(dx,dy))
    length=.175*height
    reach=min(2*length,dist)
    u,v=dx/dist,dy/dist
    bend=math.sqrt(max(0,length**2-(reach/2)**2))
    sign=1 if u>.08 else -1 if u<-.08 else -side
    elbow=(x+u*reach/2-v*bend*sign,y+v*reach/2+u*bend*sign)
    return elbow,(x+u*reach,y+v*reach),dist>2*length+.001


def _side(sh,actor,hand):
    # Screen-facing by default. Explicit rear and profile directions change projection.
    facing=str(sh.get("facing",{}).get(actor["id"],"")).lower()
    if "frame left" in facing:
        return -1
    if "frame right" in facing:
        return 1
    sign=1 if hand=="left" else -1
    return -sign if "away" in facing or "back to" in facing else sign


def _rig(r,q,sh,poses,aspect):
    actors={a["id"]:a for a in r["actors"]}
    a,b,prop=actors[q["lead"]],actors.get(q["partner"]),actors.get(q["prop"])
    grip,touch=q["grip"],q["touch"]
    side=_side(sh,a,q["hand"])
    near=1 if b and b["start"][0]>a["start"][0] else -1
    joint=-side if grip!="none" else side
    if b and (touch in ("join","reach","release") or grip=="pass"):
        b["color"]="#94bcff"
        for actor in (a,b):
            facing=str(sh.get("facing",{}).get(actor["id"],"")).lower()
            if "frame left" in facing or "frame right" in facing:
                actor["profile"]=True
    if prop and prop.get("canopy"):
        prop["span"]=a["height"]*.58
    if q["pace"]!="script":
        a["walk"]=q["pace"]!="still"
        if not a["walk"] and not r["board"]:
            a["end"]=a["start"]
            a["scale"]=1
    a["cadence"]=18 if q["pace"]=="brisk" else 24
    n=r["spec"]["frames"]
    failed=False
    def body(actor,f,t):
        x,y=_mix(actor["start"],actor["end"],t)
        height=actor["height"]*(1+(actor["scale"]-1)*t)
        phase=int(f*24/actor.get("cadence",24))%24 if actor["walk"] else 24
        return (x*aspect,y-height/2,height,poses[phase],actor.get("profile"))
    def point(body,side,j):
        x,y,h,pose,profile=body
        u,v=pose["lines"][1 if side<0 else 3][j]
        if profile:
            u*=.35
        return x+u*h,y+v*h
    def fit(actor,base,side,target):
        nonlocal failed
        x,y,h,_,_=base
        elbow,wrist,miss=_arm(point(base,side,1),target,h,side)
        failed |= miss
        track=actor.setdefault("arms",{}).setdefault(str(side),[])
        track.append([round(v,5) for pt in (elbow,wrist) for v in ((pt[0]-x)/h,(pt[1]-y)/h)])
        return wrist
    for f in range(n):
        t=f/max(1,n-1)
        u=t-q["at"]/100
        A=body(a,f,t)
        B=body(b,f,t) if b else None
        x,y,h,_,_=A
        if touch=="wave":
            wave=_ease((u+.22)/.14)*_ease((.22-u)/.14)
            end=(x+joint*h*(.24+.07*math.sin(26*u)),y+.015*h)
            fit(a,A,joint,_mix(point(A,joint,3),end,wave))
        if touch in ("join","reach","release") or grip=="pass":
            s1=side if grip=="pass" else joint
            s2=_side(sh,b,q["receive"]) if grip=="pass" else -near
            l,rgt=point(A,s1,1),point(B,s2,1)
            center=_mix(l,rgt,h/(h+B[2]))
            # Lower the common grip only as far as both forearms can reach.
            limit=min(pt[1]+math.sqrt(max(0,(.345*size)**2-(center[0]-pt[0])**2))
                      for pt,size in ((l,h),(rgt,B[2])))
            center=(center[0],min(limit,center[1]+min(h,B[2])*(.11 if grip=="pass" else .23)))
            blend=1 if touch=="join" else _ease((u+.2)/.2) if touch=="reach" else 1-_ease(u/.2)
            if grip=="pass":
                left=_mix((x+s1*.1*h,y+.36*h),center,_ease((u+.34)/.29)) if u<=.05 else _mix(center,point(A,s1,3),_ease((u-.05)/.2))
                right=_mix(point(B,s2,3),center,_ease((u+.25)/.2)) if u<.05 else _mix(center,(B[0]+s2*.1*B[2],B[1]+.36*B[2]),_ease((u-.05)/.29))
            else:
                left,right=(_mix(point(base,s,3),center,blend) for base,s in ((A,s1),(B,s2)))
            first=fit(a,A,s1,left)
            second=fit(b,B,s2,right)
            if grip=="pass":
                handle=_mix(first,second,_ease((u+.04)/.08))
        if prop:
            tilt=_ease((u+.2)/.4) if grip=="tilt" else 0
            if grip!="pass":
                handle=fit(a,A,side,(x+h*(side*.065+near*.09*tilt),y+h*(.32-.09*tilt)))
            prop.setdefault("gripPath",[]).append([round(handle[0]/aspect,5),round(handle[1],5),round(near*tilt*.62,5)])
    if failed:
        r["warnings"].append("The hands cannot reach for part of this cut. Bring the actors closer in Blocking or change hands.")
    return not failed


def direct(p,r,poses,aspect,override=None):
    sh=p["shots"][r["id"]]
    i=r["index"]
    saved=_saved(p,sh,i)
    stale=not saved and str(i) in sh.get("choreography",{})
    if override is not None and not isinstance(override,dict):
        raise ValueError("Check the movement settings.")
    q=override if override is not None else saved or infer(r)
    r["cue"]=q
    r["saved"]=bool(saved)
    r["staleCue"]=stale
    r["reachable"]=True
    if stale:
        r["warnings"].append("The shot changed. Review the choreography before saving it again.")
    if q is not None:
        try:
            q=validate(r,q)
        except ValueError:
            if override is not None:
                raise
            r["warnings"].append("This board hides a participant in the choreography.")
            r["cue"]=None
            return
        r["cue"]=q
        if _active(q):
            r["reachable"]=_rig(r,q,sh,poses,aspect)
            r["direction"]=_text(p,sh,i,q)


def _plan(p,b):
    from . import previz as V, rehearsal as R
    if (p["created"],p["rev"])!=(b.get("created"),b.get("rev")):
        raise P.Conflict("The film changed. Reopen shot choreography.")
    rows=V.layout(p)
    r=next((r for r in rows if r["key"]==b.get("key")),None)
    if not r:
        raise ValueError("Select a directed cut.")
    sh=p["shots"][r["id"]]
    if not sh.get("cuts"):
        raise ValueError("Direct this shot first.")
    manual=not r["stale"] and str(r["index"]) in sh.get("previz",{})
    r.update(warnings=[],board=manual,diagram=False,second=None,locked=bool(P.get_scene(p,r["scene"]).get("locked") or sh.get("kept") is not None))
    r["spec"].setdefault("hidden",[])
    R._block(p,sh,r,manual)
    poses=R.poses()
    w,h=V.dimensions(p)
    direct(p,r,poses,w/h,b.get("cue"))
    return dict(row=r,poses=poses,size=[w,h])


def preview(root,b):
    return _plan(P.load(root,b["name"]),b)


def save(p,b):
    r=_plan(p,b)["row"]
    if r["locked"]:
        raise ValueError("This scene is locked or the shot has a kept take.")
    sh=p["shots"][r["id"]]
    i=r["index"]
    if b.get("clear") is True:
        if str(i) not in sh.get("choreography",{}):
            raise ValueError("This cut has no saved choreography.")
        del sh["choreography"][str(i)]
        if not sh["choreography"]:
            del sh["choreography"]
        return {"cleared":True}
    q=validate(r,b.get("cue"))
    if not _active(q) or not r["reachable"]:
        raise ValueError("Select a reachable interaction or stride before saving.")
    sh.setdefault("choreography",{})[str(i)]=dict(stamp=_stamp(p,sh,i),cue=q)
    return {"direction":r["direction"]}
