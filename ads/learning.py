"""Project-local feedback from still decisions and take outcomes. No model or external storage."""
from . import project as P, links as LK, sequence as SQ, blocking as BL

# Camera movement and sound failures are not evidence against a character design.
TRAITS = {
    "face": ("Face", "Match facial features and hair to the approved portrait."),
    "age": ("Age and scale", "Keep age, limb proportions and stature consistent with the approved design."),
    "clothing": ("Wardrobe", "Match the approved clothing, footwear, fabric and trim."),
    "hands": ("Hands", "Keep hand anatomy and contact consistent with the action."),
    "prop": ("Prop design", "Match the approved construction and materials through the directed state changes."),
    "colour": ("Colour", "Keep the approved palette and material colours consistent."),
}
TAKES = {
    "face": "Keep the opening facial features consistent throughout the motion.",
    "shape": "Keep silhouettes and proportions stable as subjects move.",
    "hands": "Keep fingers and grip consistent through contact and release.",
    "colour": "Maintain the opening palette under continuous lighting.",
    "people": "Only show the people specified for each action.",
}


def paused(p):
    return bool(p.get("settings",{}).get("pause_continuity_learning"))


def feedback(v):
    row=(v or {}).get("continuity_feedback") or {}
    return row if row and row.get("sha")==v.get("sha256") else {}


def eligible(p,sid,v):
    """Only allow traits for a reference that was actually used and is still approved."""
    used=((v or {}).get("inputs") or {}).get("items") or {}
    return [i for i in BL.frame_items(p,sid) if used.get(i) and used[i]==LK.approved_sha(p,i)
            and p["library"][i]["kind"] in ("person","object")]


def save(root,p,b):
    from . import continuity_review as MR, visual_refs as VR
    MR.guard(p,b)
    op=b.get("action")
    if op in ("pause","resume"):
        if op=="pause":
            p.setdefault("settings",{})["pause_continuity_learning"]=True
        else:
            p.get("settings",{}).pop("pause_continuity_learning",None)
        return dict(paused=paused(p))
    sid=b.get("id")
    sh=p["shots"].get(sid)
    v=next((v for v in sh["still"]["versions"] if v["n"]==b.get("n")),None) if sh else None
    if not v or not v.get("sha256") or v["sha256"]!=b.get("sha256"):
        raise P.Conflict("The frame changed. Reopen visual learning.")
    if op=="forget":
        v.pop("continuity_feedback",None)
        return dict(saved=True)
    if op not in ("prefer","avoid","teach"):
        raise ValueError("Choose Prefer, Exclude or Save guidance.")
    if op=="prefer" and (sh["still"].get("approved")!=v["n"] or LK.still_state(p,sid)["state"]!="approved"
                         or v.get("source")=="upload" or (v.get("provenance") or {}).get("filename")):
        raise ValueError("Prefer a current approved Studio frame.")
    if op=="avoid" and sh.get("scene_master")==v["sha256"]:
        raise ValueError("Remove this frame as scene master first.")
    VR.verified(root,p["name"],v)
    mark=dict(action=feedback(v).get("action","teach") if op=="teach" else op,sha=v["sha256"])
    iid=b.get("item")
    note=b.get("note","")
    if not isinstance(note,str) or len(note)>180:
        raise ValueError("Use up to 180 characters for the visual instruction.")
    if iid:
        if iid not in eligible(p,sid,v):
            raise P.Conflict("The linked design changed. Review the current version first.")
        item=p["library"][iid]
        category=b.get("category")
        if category not in categories(item):
            raise ValueError("Choose an applicable visual trait.")
        VR.verified(root,p["name"],SQ.approved(item))
        from . import predictive as PD
        entry=PD.flow(p)[sid].get(iid,{}).get("entry")
        mark.update(item=iid,category=category,note=" ".join(note.split()),design=LK.approved_sha(p,iid),entry=entry,
                    state=SQ.state(p,sid,iid)[0],scene=sh["scene"],transition=SQ.tag(sh))
    elif op=="teach" or note.strip() or b.get("category"):
        raise ValueError("Choose the design for this instruction.")
    v["continuity_feedback"]=mark
    return dict(saved=True)


def categories(item):
    return ["prop","colour"] if item["kind"]=="object" else ["face","age","clothing","hands","colour"]


def rank(p,v):
    """A deliberate preference outranks an approved repair. An explicit exclusion is always respected."""
    mark=feedback(v)
    if mark.get("action")=="avoid":
        return -1
    if paused(p) or not v:
        return 0
    if mark.get("action")=="prefer":
        return 2
    return int(bool((v.get("provenance") or {}).get("revision")))


def failed_anchors(p,sid):
    """Skip a failed pairing on retries of this shot until the feedback is removed."""
    if paused(p):
        return set()
    result=set()
    for v in p["shots"][sid]["still"]["versions"]:
        if feedback(v).get("action")=="avoid":
            anchor=(v.get("inputs") or {}).get("anchor") or {}
            if anchor.get("sha256"):
                result.add((anchor.get("id"),anchor["sha256"]))
    return result


def successes(p,candidates):
    """Vote once per still currently approved in this sequence, against its recorded anchor hash."""
    votes={}
    if paused(p):
        return votes
    for sid in candidates:
        v=SQ.approved(p["shots"][sid]["still"])
        if not v or rank(p,v)<0 or v.get("source")=="upload":
            continue
        anchor=(v.get("inputs") or {}).get("anchor") or {}
        if not anchor.get("sha256") or LK.still_state(p,sid)["state"]!="approved":
            continue
        key=(anchor.get("id"),anchor["sha256"])
        votes[key]=votes.get(key,0)+1
    return votes


def recent_failures(sh):
    """Count only a run of rejected takes since the latest success on this exact opening."""
    current=SQ.approved(sh["still"])
    if not current:
        return {}
    reasons={}
    for take in reversed(sh.get("takes",[])):
        if (take.get("inputs") or {}).get("still")!=current["sha256"]:
            continue
        if take.get("status")=="kept":
            break
        reason=take.get("reject_reason")
        if take.get("status")=="rejected" and reason in TAKES:
            reasons.setdefault(reason,[]).append(take["n"])
    return reasons


def current(p,sid,v,mark):
    iid=mark.get("item")
    sh=p["shots"][sid]
    if mark.get("action")=="prefer" and (sh["still"].get("approved")!=v["n"] or LK.still_state(p,sid)["state"]!="approved"):
        return False
    return not iid or (iid in eligible(p,sid,v) and mark["design"]==LK.approved_sha(p,iid)
                       and sh["scene"]==mark["scene"] and SQ.tag(sh)==mark["transition"]
                       and mark["state"]==SQ.state(p,sid,iid)[0])


def lessons(p,sid,props,states,plan,opening):
    """Newest applicable instruction per trait. Stop at a transition or an explicit state change."""
    if paused(p):
        return []
    order=P.film_order(p)
    if sid not in order:
        return []
    sh=p["shots"][sid]
    seen=set()
    out=[]
    if opening and opening.get("sha256")==LK._still_sha(p,sid):
        for reason,nums in sorted(recent_failures(sh).items(),key=lambda x:-len(x[1]))[:2]:
            out.append(dict(origin=sid,takes=nums,reason=reason,text=TAKES[reason]))
    ids={r["item"] for r in plan["inputs"]} if plan is not None and "inputs" in plan else set(BL.frame_items(p,sid))
    tag=SQ.tag(sh)
    for key in reversed(order[:order.index(sid)+1]):
        prev=p["shots"][key]
        if key!=sid and (prev["scene"]!=sh["scene"] or SQ.tag(prev)!=tag or tag in ("new sequence","time jump","reflection")):
            break
        for v in reversed(prev["still"]["versions"]):
            mark=feedback(v)
            iid=mark.get("item")
            if not iid or iid not in ids or iid in sh.get("continuity_pins",{}) or not current(p,key,v,mark):
                continue
            if SQ.state(p,sid,iid)[0]!=mark["state"]:
                continue
            if iid in props and (props[iid]["conflict"] or states[key].get(iid,{}).get("conflict")
                                 or props[iid]["entry"]!=mark.get("entry") or props[iid]["entry"]!=states[key].get(iid,{}).get("entry")):
                continue
            category=mark["category"]
            if (iid,category) in seen:
                continue
            seen.add((iid,category))
            item=p["library"][iid]
            instruction=mark["note"] or TRAITS[category][1]
            out.append(dict(origin=key,n=v["n"],item=iid,reason=category,
                            text=f"For {item['name']}, {instruction.rstrip('.')}."))
            if len(out)>=3:
                return out
    return out


def overview(root,b):
    from . import continuity_review as MR
    p=P.load(root,b["name"])
    MR.guard(p,b)
    history=[]
    for sid in P.film_order(p):
        sh=p["shots"][sid]
        for v in sh["still"]["versions"]:
            mark=feedback(v)
            approved=sh["still"]["approved"]==v["n"]
            if not approved and not mark:
                continue
            rev=(v.get("provenance") or {}).get("revision")
            history.append(dict(id=sid,n=v["n"],sha256=v["sha256"],file=v["file"],approved=approved,
                                action=mark.get("action"),active=current(p,sid,v,mark) if mark else LK.still_state(p,sid)["state"]=="approved",
                                correction=bool(rev),note=mark.get("note"),category=mark.get("category"),item=mark.get("item")))
        for reason,nums in recent_failures(sh).items():
            history.append(dict(id=sid,takes=nums,reason=reason,note=TAKES[reason]))
    sh=p["shots"][b["id"]]
    selected=next((v for v in sh["still"]["versions"] if v["n"]==b.get("n")),None)
    prefer=bool(selected and selected["n"]==sh["still"]["approved"] and selected.get("source")!="upload"
                and not (selected.get("provenance") or {}).get("filename") and LK.still_state(p,b["id"])["state"]=="approved")
    return dict(history=history,paused=paused(p),prefer=prefer,feedback=feedback(selected),labels={k:v[0] for k,v in TRAITS.items()},
                items=[dict(id=i,name=p["library"][i]["name"],categories=categories(p["library"][i])) for i in eligible(p,b["id"],selected)])
