"""Continuity facts derived from the film, never from a previous generated picture."""
import hashlib
import json
import re
import math
import time
from . import project as P, continuity as CT, blocking as BL


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def state(p, sid, iid, states=None):
    if iid not in p["library"]:
        return "", ""
    pin=p["shots"][sid].get("continuity_pins",{}).get(iid,{})
    if pin.get("sha256") and pin["sha256"]==(approved(p["library"][iid]) or {}).get("sha256"):
        return pin["state"],""
    ledger = CT.in_force(p) if states is None else states
    line = ledger.get(sid, {}).get(P.base_of(p, iid), {})
    return line.get("job", ""), line.get("from", "") if line.get("carried") else ""


def rect(value):
    if not isinstance(value, list) or len(value) != 4 or any(
            type(n) not in (int, float) or not math.isfinite(n) or not 0 <= n <= 1 for n in value):
        raise ValueError("Choose a region inside the image.")
    x,y,w,h = value
    if w < .03 or h < .03 or x+w > 1.000001 or y+h > 1.000001:
        raise ValueError("Draw a larger region within the picture.")
    return [round(n, 6) for n in value]


def region(item, detail, sha):
    saved = item.get("detail_crops", {}).get(detail, {})
    if detail and sha and saved.get("sha") == sha:
        return rect(saved["rect"])


def approved(item):
    return next((v for v in item.get("versions", []) if v["n"] == item.get("approved")), None)


def tag(sh):
    override = sh.get("continuity_intent", {}).get("transition")
    if override:
        return override
    text = " ".join(str(sh.get(k) or "") for k in ("title", "opens", "purpose"))
    for pattern, key in [(r"\b(flashback|remembered|memory of)\b","flashback"),
                         (r"\breflection\b","reflection"),(r"\b(years later|time jump)\b","time jump")]:
        if re.search(pattern, text, re.I):
            return key
    return "continuous"


def reset(previous,transition):
    return transition in ("time jump","new sequence") or (transition!=previous and "flashback" in (previous,transition))


def facts(p, sid, states=None):
    sh = p["shots"][sid]
    opening = BL.frame_items(p, sid)
    states = CT.in_force(p) if states is None else states
    people = []
    subjects = {}
    for u in sh.get("uses", []):
        key = u["item"]
        item = p["library"].get(key)
        if not item or u["role"] not in ("person","object","place"):
            continue
        version = approved(item) or {}
        value, origin = state(p, sid, key, states)
        subjects[key] = dict(name=item["name"], role=u["role"], base=P.base_of(p,key),
                             state=value, origin=origin, sha=version.get("sha256"),
                             opening=key in opening or u["role"]=="place")
        if u["role"]=="person" and key in opening and item.get("size_cm"):
            people.append((key,float(item["size_cm"])))
    cuts = []
    for n, cut in enumerate(sh.get("cuts", [])):
        text = str(cut.get("action") or "")
        mentioned = [i for i,a in subjects.items() if re.search(r"\b"+re.escape(a["name"])+r"\b",text,re.I)]
        cuts.append(dict(n=n+1, seconds=cut.get("seconds"), action=text, subjects=mentioned,
                         hands=list(dict.fromkeys(re.findall(r"\b(?:left|right) hand\b",text.lower()))),
                         transfer=bool(re.search(r"\b(takes?|passes|gives|hands over|lets go|releases|receives)\b",text,re.I))))
    later = [i for i,a in subjects.items() if not a["opening"]]
    note = sh.get("continuity_intent", {})
    ratio = []
    if len(people)>1:
        tallest, height = max(people,key=lambda v:v[1])
        ratio = [dict(id=i, reference=tallest, ratio=round(h/height,3)) for i,h in people if i!=tallest and height>0]
    return dict(id=sid, scene=sh["scene"], subjects=subjects, opening=sh.get("opens") or (cuts[0]["action"] if cuts else ""),
                later=later, cuts=cuts, exit=note.get("exit") or (cuts[-1]["action"] if cuts else ""),
                transition=tag(sh), direction=note.get("direction",""), scale=ratio,
                sides=sh.get("sides",{}), facing=sh.get("facing",{}), looks=sh.get("looks",{}))


def handoffs(p,sid,f):
    """Extract explicit transfers. Do not equate screen left with the character's own left."""
    people={i:s["name"] for i,s in f["subjects"].items() if s["role"]=="person"}
    objects={i:s["name"].split()[-1].lower() for i,s in f["subjects"].items() if s["role"]=="object" and s["name"].split()}
    events=[]
    for cut,raw in zip(f["cuts"],p["shots"][sid]["cuts"]):
        if not cut["transfer"]:
            continue
        text=cut["action"]
        for giver,name in people.items():
            m=re.search(r"\bfrom\s+"+re.escape(name)+r"['’]s (left|right) hand\b",text,re.I)
            if not m:
                continue
            prefix=text[:m.start()]
            recipient=next((i for i,n in people.items() if i!=giver and re.search(r"\b"+re.escape(n)+r"\b.*?\btakes?\b",prefix,re.I)),None)
            item=next((i for i,n in objects.items() if re.search(r"\b"+re.escape(n)+r"\b",prefix,re.I)),None)
            if not recipient or not item:
                continue
            hand=re.search(r"\binto (?:his|her|their) (left|right) hand",text[m.end():],re.I)
            hand=hand or re.search(r"\bwith (?:his|her|their) (left|right) hand",prefix,re.I)
            events.append(dict(cut=cut["n"],start=raw.get("start"),end=raw.get("end"),item=item,
                               giver=giver,from_hand=m[1],receiver=recipient,to_hand=hand[1] if hand else ""))
    return events


def describe(p, sid):
    f=facts(p,sid)
    lines=[]
    if f["transition"]!="continuous":
        lines.append("Intentional transition: "+f["transition"]+". Respect the specified cast and time.")
    if f["direction"]:
        lines.append("Continuity direction: "+f["direction"])
    for e in handoffs(p,sid,f):
        names=f["subjects"]
        lines.append(f"Cut {e['cut']} transfers {names[e['item']]['name']} from {names[e['giver']]['name']} "
                     f"({e['from_hand']} hand) to {names[e['receiver']]['name']}"+(f" ({e['to_hand']} hand)" if e["to_hand"] else "")+
                     ". Keep the original holder until the transfer. Screen side is independent of hand.")
    for iid in f["later"]:
        s=f["subjects"][iid]
        lines.append("Outside the opening, only when action calls for it: "+s["name"]+" "+s["state"])
    if p["shots"][sid].get("continuity_intent",{}).get("exit"):
        lines.append("End in this state: "+f["exit"])
    return "\n".join(lines)


def edit(p, body):
    from . import links as L, visual_refs as VR
    sid=body["id"]
    sh=p["shots"][sid]
    if (p["created"],p["rev"])!=(body.get("created"),body.get("rev")):
        raise P.Conflict("The film changed. Reopen continuity.")
    op=body.get("op")
    if op=="intent":
        change=body.get("transition")
        if change not in ("","continuous","reflection","flashback","time jump","new sequence"):
            raise ValueError("Choose a transition.")
        info={"transition":change}
        for field in ("direction","exit"):
            text=body.get(field,"")
            if not isinstance(text,str) or len(text)>400:
                raise ValueError("Continuity notes must fit in 400 characters.")
            info[field]=text.strip()
        sh["continuity_intent"]=info
    elif op=="master":
        version=approved(sh["still"])
        if body.get("on") is True and (not version or version.get("source")=="upload" or
                (version.get("provenance") or {}).get("filename") or version["sha256"]!=body.get("sha") or
                L.still_state(p,sid)["state"]!="approved" or VR._focus(sh)):
            raise ValueError("Choose a current approved scene view for the master.")
        for other in CT.scene_order(p,sid):
            p["shots"][other].pop("scene_master",None)
        if body.get("on") is True:
            sh["scene_master"]=version["sha256"]
    elif op=="crop":
        item=body["item"]
        link=next((r for r in VR.connections(p)[sid] if r["id"]==item),None)
        if not link or not link["crop"] or not link["file"] or L.approved_sha(p,item)!=body.get("sha"):
            raise P.Conflict("The approved detail changed. Reopen continuity.")
        crops=p["library"][item].setdefault("detail_crops",{})
        if body.get("rect") is None:
            crops.pop(link["crop"],None)
        else:
            crops[link["crop"]]=dict(sha=body["sha"],rect=rect(body["rect"]))
    else:
        raise ValueError("Unknown continuity change.")
    return {"updated":sid}


def slots(plan):
    """Roles in the order of blocking.render and revision_job."""
    entries=plan.get("inputs") or []
    def role(row):
        return {k:row[k] for k in ("item","n","detail","region","box","crop","sha256","identity_view") if row.get(k) is not None}
    if plan.get("revision"):
        rev=plan["revision"]
        return [dict(parent=rev["parent"],sha256=rev["sha256"]),*rev["references"]]
    if plan.get("layout"):
        result=[dict(layout=plan["layout"]["n"])]+[role(r) for r in entries]
    elif plan.get("collage"):
        result=[dict(composite=[role(r) for r in entries if r.get("box") or r.get("crop")])]
        result.extend(role(r) for r in entries if r.get("kind")=="person" and r.get("box"))
        result.extend(role(r) for r in entries if r.get("kind")=="object" and not r.get("box") and not r.get("crop"))
    else:
        result=[role(r) for r in entries]
    if plan.get("anchor"):
        result.append(dict(anchor=plan["anchor"]["id"],sha256=plan["anchor"]["sha256"]))
    result.extend(dict(role(r),**{k:r[k] for k in ("owner_of","design_of","detail_of") if k in r}) for r in plan.get("support",[]))
    return result


def record(p,sid,plan,images):
    roles=slots(plan)
    return dict(order=[dict(position=i+1,file_sha=P.sha256_file(path),
                       role=roles[i] if len(roles)==len(images) else {}) for i,path in enumerate(images)],
                facts=digest(facts(p,sid)),verified_at=time.time())
