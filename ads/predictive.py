"""Read-only, pre-render continuity planning shared by the film view and run cards."""
import re

from . import project as P, sequence as SQ, continuity as CT, blocking as BL, links as LK
from . import spatial as SP, recipes as RC
from . import autonomous as AD
from . import learning as LE
from . import interactions as IX
from . import pose_guide

STATES={"open":"open","opened":"open","unfurled":"open","shut":"closed","closed":"closed",
        "folded":"closed","furled":"closed","lit":"lit","unlit":"unlit","extinguished":"unlit",
        "broken":"broken","intact":"intact"}
OPPOSITE={"open":"closed","lit":"unlit","broken":"intact"}
OPPOSITE.update({v:k for k,v in OPPOSITE.items()})
WORDS="|".join(STATES)


def cue(text,name="",dedicated=False):
    """Use local noun phrases, never the state of an unrelated doorway or window."""
    text=" ".join((text or "").lower().split())
    nouns=re.findall(r"\w+",name.lower())
    if not nouns or not text:
        return ""
    noun=re.escape(nouns[-1])
    if noun in ("umbrella","parasol"):
        noun="(?:umbrella|parasol|canopy)"
    adjectives="|".join(re.escape(n) for n in nouns[:-1]+["the","a","large","small","fully","partly","still","tightly"])
    tokens=re.findall(rf"\b({WORDS})\s+(?:(?:{adjectives})\s+){{0,5}}{noun}\b",text)
    tokens+=re.findall(rf"\b{noun}\s+(?:(?:is|remains|stands|held|still|fully|now)\s+){{0,3}}({WORDS})\b",text)
    if nouns[-1] in ("umbrella","parasol") and not tokens and re.search(
            rf"\b(?:under|beneath)\s+(?:(?:{adjectives}|an|his|her|their)\s+){{0,5}}{noun}\b",text):
        tokens.append("open")
    if dedicated:
        start=re.match(rf"^(?:it is |now |fully )?({WORDS})\b",text)
        if start:
            tokens.append(start[1])
    if re.search(rf"\b(?:not|never)\s+(?:fully )?(?:{WORDS})\b",text):
        return ""
    states={STATES[t] for t in tokens}
    return next(iter(states)) if len(states)==1 else ""


def action_state(text,name):
    nouns=re.findall(r"\w+",name.lower())
    if not nouns:
        return ""
    noun=re.escape(nouns[-1])
    text=text.lower()
    pattern=rf"\b(opens?|closes?|folds?|unfolds?|lights?|extinguish(?:es)?)\s+(?:(?:a|the|his|her|their)\s+)?(?:{re.escape(' '.join(nouns[:-1]))}\s+)?{noun}\b"
    change=[m[1] for m in re.finditer(pattern,text)
            if not re.search(r"\b(?:not|never|doesn't|don't|won't|cannot|can't|didn't|without)\s+(?:\w+ly\s+)?$",text[:m.start()])]
    if not change:
        return ""
    op=change[-1]
    return "open" if op.startswith(("open","unfold")) else "closed" if op.startswith(("close","fold")) else "lit" if op.startswith("light") else "unlit"


def flow(p):
    """Prop entry and exit, scoped to consecutive scenes and exact variants."""
    ledger=CT.in_force(p)
    result,last={},{}
    prior=None
    for sid in P.film_order(p):
        sh=p["shots"][sid]
        tag=SQ.tag(sh)
        scope=(sh.get("scene"),tag)
        if scope!=prior or tag in ("new sequence","time jump","reflection"):
            last.clear()
        prior=scope
        facts=SQ.facts(p,sid,ledger)
        events=IX.transfers(p,sh,SQ.handoffs(p,sid,facts))
        current=result[sid]={}
        visible=BL.frame_items(p,sid)
        names={p["library"][i]["name"]:i for i in visible if p["library"][i]["kind"]=="person"}
        objects=[p["library"][i]["name"] for i in visible if p["library"][i]["kind"]=="object"]
        for iid in visible:
            it=p["library"][iid]
            if it["kind"]!="object":
                continue
            name=it["name"]
            state,origin=SQ.state(p,sid,iid,ledger)
            described=cue(facts["opening"],name)
            directed=cue(state,name,True)
            old=last.get(iid,{})
            previous=old.get("exit","")
            conflict=bool(directed and OPPOSITE.get(directed)==described)
            entry=described or directed or previous
            source="Opening" if described else ("State from "+origin if origin else "Directed state") if directed else (
                "Carried from "+old["id"] if previous else "")
            events_here=[e for e in events if e["item"]==iid]
            grasp=IX.resolve(p,sid,names,objects,iid,facts["opening"],events_here,old)
            owner=names.get(BL.holder_of(facts["opening"],list(names),name))
            if not owner:
                owner=next((i for person,i in names.items() if re.search(
                    rf"\b{re.escape(name)},?\s+which\s+{re.escape(person)}\s+(?:holds|carries)\b",facts["opening"],re.I)),None)
            if events_here:
                owner=owner or events_here[0]["giver"]
            if grasp:
                owner=grasp["owner"]
            end_owner=events_here[-1]["receiver"] if events_here else owner
            end=entry
            for cut in facts["cuts"]:
                end=action_state(cut["action"],name) or end
            exit_note=sh.get("continuity_intent",{}).get("exit","")
            end=cue(exit_note,name) or action_state(exit_note,name) or end
            design=AD.design(it)
            row=dict(id=sid,item=iid,name=name,state=state,entry=entry,exit=end,source=source,
                     previous=old.get("id"),prior_state=previous,design=design,conflict=conflict,
                     owner=owner,end_owner=end_owner,prior_owner=old.get("end_owner"),events=events_here)
            current[iid]=row
            if grasp:
                row["grasp"]=grasp
            if conflict:
                last.pop(iid,None)
            else:
                exit_hand=events_here[-1]["to_hand"] if events_here else (grasp or {}).get("hand","")
                last[iid]=dict(row,exit_hand="" if (grasp or {}).get("conflict") else exit_hand,
                               motion=" ".join(c["action"] for c in facts["cuts"]))
    return result


def compatible(states,a,b):
    for iid,row in states[b].items():
        other=states[a].get(iid,{})
        if row["conflict"] or other.get("conflict") or row["entry"]!=other.get("entry",""):
            return False
        if row["owner"] and other.get("owner") and row["owner"]!=other["owner"]:
            return False
    return True


def support(p,sid,plan,capacity,states=None):
    from . import character_identity
    _required_support(p,sid,plan,capacity,states)
    character_identity.support(p,sid,plan,capacity)


def _required_support(p,sid,plan,capacity,states=None):
    """Preserve every mandatory slot. A tight detail can use a separate design for body proportions."""
    spare=min(4,capacity)-len(SQ.slots(plan))
    if spare<=0:
        return
    inputs=plan["inputs"]
    if plan.get("automatic") and plan.get("collage"):
        props=(states or flow(p))[sid]
        # A composited prop may occupy very few pixels. Preserve a clear view of its construction.
        eligible=[]
        for r in inputs:
            row=props.get(r["item"])
            if not row or not r.get("box") or row["conflict"]:
                continue
            if row["entry"] and OPPOSITE[row["entry"]]==row["design"]:
                continue
            eligible.append((bool(row["events"]),bool(row["state"]),bool(row["entry"]),r))
        chosen=sorted(eligible,key=lambda a:a[:3],reverse=True)[:spare]
        if chosen:
            plan["support"]=[dict(item=r["item"],file=r["file"],n=r["n"],sha256=r["sha256"],
                                  design_of=1) for *_,r in chosen]
        return
    if not plan.get("insert"):
        return
    if plan.get("footwear"):
        owner=plan["footwear"]
        r=next(r for r in inputs if r["item"]==owner["item"])
        plan["support"]=[dict(owner,n=r["n"],sha256=r["sha256"],file=r["file"],detail="footwear",
                              region=SQ.region(p["library"][r["item"]],"footwear",r["sha256"]),detail_of=inputs.index(r)+1)]
        return
    owners=[r for r in inputs if r.get("detail") and p["library"][r["item"]]["kind"]=="person"]
    if not owners or len(owners)>spare:
        return
    plan["support"]=[dict(item=r["item"],file=r["file"],n=r["n"],sha256=r["sha256"],
                          owner_of=inputs.index(r)+1) for r in owners]


def report(p,sid,*,plan=None,states=None,source="built",refs=None,opening=None,engine="",memory=None):
    from . import visual_memory as VM
    sh=p["shots"][sid]
    info=SP.plan(p,sid)
    states=states or flow(p)
    props=states[sid]
    risks=[]
    guidance=[]
    def add(code,message,stop=False):
        risks.append(dict(code=code,text=message,stop=stop))
    inputs=plan.get("inputs",[]) if plan is not None else []
    direct={r["item"]:r for r in inputs}
    rows=[]
    people=[s for s in info["subjects"] if s["kind"]=="person"]
    interaction=IX.plan(p,sid,props,{s["name"]:s["id"] for s in people},info["opening"],plan)
    pose = (pose_guide.solve(plan, interaction, info["opening"])
            if plan and interaction and source=="built" and engine=="ideogram_46_dev"
            and SP.level(sh) and not SP.CROSS.search(info["opening"]) else None)
    if pose and not all(SP.upright(p, a["item"], info["opening"]) for a in pose["actors"]):
        pose = None
    if interaction:
        for problem in interaction["problems"]:
            add("interaction",problem,True)
        if plan is not None and interaction["guidance"]:
            guidance.append(interaction["guidance"])
    if len(people)>1 and any(not s["cm"] for s in people):
        add("height","Confirm heights in Library for "+", ".join(s["name"] for s in people if not s["cm"])+".")
    for i,pin in sh.get("continuity_pins",{}).items():
        if i not in p["library"] or LK.approved_sha(p,i)!=pin.get("sha256"):
            add("pin","Relink the changed design for "+p["library"].get(i,{}).get("name",i)+" in Continuity.",True)
    for s in info["subjects"]:
        iid=s["id"]
        ref=SQ.approved(p["library"][iid])
        r=direct.get(iid,{})
        rows.append(dict(id=iid,name=s["name"],kind=s["kind"],cm=s["cm"],n=ref and ref["n"],
                         file=ref and ref["file"],detail=r.get("detail"),included=bool(r)))
        if not ref:
            add("approval","Approve a Library design for "+s["name"]+".")
        elif plan is not None and not r:
            add("omitted",s["name"]+" has no image in this opening. Review the shot links.")
    for note in info["notes"]:
        if "differs from the planned standing ratio" not in note:
            add("blocking",note)
    standing=[s for s in info["subjects"] if s["kind"]=="person" and s["measurable"]]
    ratios=[]
    if len(standing)>1:
        tallest=max(standing,key=lambda v:v["cm"])
        for s in standing:
            if s is tallest:
                continue
            target=s["cm"]/tallest["cm"]
            a,b=s["guide"],tallest["guide"]
            comparable=bool(plan and plan.get("blocking") and a and b and not a.get("guess") and not b.get("guess") and info["level"]
                            and not info["depth"] and abs(a["y"]-b["y"])<.025 and b["h"]
                            and info["size"] in ("WS","MWS","EWS"))
            measured=a["h"]/b["h"] if comparable else None
            if measured is not None and abs(measured/target-1)>.12:
                add("scale",f"{s['name']} is {measured:.0%} of {tallest['name']} in blocking. Check the planned {target:.0%} ratio or adjust depth.",True)
            ratios.append(dict(name=s["name"],reference=tallest["name"],target=round(target,4),
                               measured=round(measured,4) if measured is not None else None))
    for prop in props.values():
        name=prop["name"]
        state=prop["entry"]
        if prop["conflict"]:
            add("state",f"{name} is {state} in the opening and {OPPOSITE[state]} in its directed state. Check the shot or pin.",True)
            continue
        if state:
            guidance.append(f"At the opening, keep {name} {state}.")
            if prop["prior_state"]==OPPOSITE[state]:
                add("transition",f"{name} ends {prop['previous']} {prop['prior_state']} and starts this shot {state}. Verify the change between shots.")
        if state and prop["design"]==OPPOSITE[state]:
            add("design",f"The design shows {name} {prop['design']}. The opening calls for it {state}. Review the state before rendering.")
            guidance.append("Use its reference for materials and construction only.")
        if prop["owner"] and prop["prior_owner"] and prop["owner"]!=prop["prior_owner"]:
            add("holder",name+" changes hands after "+prop["previous"]+". Verify the transfer.")
        if prop["events"] and prop["owner"]!=prop["events"][0]["giver"]:
            add("handoff",name+" starts with a different holder than its planned handoff. Check the opening.",True)
        if prop["owner"] and prop["events"]:
            guidance.append(f"{p['library'][prop['owner']]['name']} holds {name} until the handoff.")
    if plan:
        for carry in plan.get("carried_props",[]):
            if interaction and any(g["item"]==carry["item"] for g in interaction["grips"]):
                continue
            name=p["library"][carry["owner"]]["name"]
            prop=p["library"][carry["item"]]["name"]
            guidance.append(f"Keep {prop} in {name}'s {carry['hand']} hand, with the fingers holding its handle.")
        if plan.get("insert") and len(people)>1 and not any(r.get("detail_of") for r in plan.get("support",[])):
            for s in people:
                if not direct.get(s["id"],{}).get("detail"):
                    add("owner","Check which detail belongs to "+s["name"]+". A full design is used where the crop is unclear.")
        extra=plan.get("support",[])
        for i,r in enumerate(extra,len(SQ.slots(plan))-len(extra)+1):
            it=p["library"][r["item"]]
            if r.get("identity_view"):
                from .character_identity import VIEWS
                guidance.append(f"Image {i} is the approved {VIEWS[r['identity_view']][0].lower()} reference of {it['name']} only. "
                                "Match the same individual's proportions, features and clothing. Keep the shot's action and camera. Do not copy the neutral backdrop or add another person.")
            elif r.get("detail_of"):
                guidance.append(f"Image {i} shows the {r['phrase']} worn by {it['name']} in image {r['detail_of']}. "
                                "Match the footwear and leg proportions to this person alone.")
            elif r.get("design_of"):
                guidance.append(f"Image {i} shows the construction of {it['name']} in image 1. "
                                "Keep its position and scale in the collage and its directed condition.")
            else:
                guidance.append(f"Image {i} is {it['name']}, the owner of the detail in image {r['owner_of']}. "
                                "Match age, proportions and clothing. Keep the requested tight crop.")
    if opening:
        if opening.get("source")=="upload" or (opening.get("provenance") or {}).get("filename"):
            add("upload","Uploaded opening. Verify the cast and prop states by eye.")
        else:
            used=opening.get("inputs",{}).get("items",{})
            for row in rows:
                if used and row["id"] not in used:
                    add("missing",row["name"]+" has no recorded opening input. Check the approved still.")
    slots=SQ.slots(plan) if plan is not None else refs or []
    mode="still" if plan is not None else "clip"
    lessons=LE.lessons(p,sid,props,states,plan,opening) if source=="built" and (
        (mode=="still" and engine=="ideogram_46_dev") or (mode=="clip" and opening and not refs)) else []
    guidance.extend(r["text"] for r in lessons)
    visual=VM.cues((memory if memory is not None else VM.timeline(p,sid))[sid])
    art=(plan or {}).get("art_direction") if source=="built" else None
    if visual:
        guidance.append(VM.guidance(visual))
    key=SQ.digest([p["created"],sid,mode,engine,slots,source,rows,props,ratios,risks,
                   sh.get("continuity_pins"),info["opening"],sh.get("cuts"),sh.get("blocking"),
                   sh.get("continuity_intent"),opening and opening.get("sha256"),lessons,interaction]
                  + ([pose] if pose else []) + ([visual] if visual else []) + ([art] if art else []))
    return dict(id=sid,mode=mode,rows=rows,props=list(props.values()),ratios=ratios,risks=risks,pose=pose,
                director=AD.decisions(p,sid,plan,props,source),lessons=lessons,interaction=interaction,visual_states=visual,
                key=key,confirm=any(x["stop"] for x in risks),guidance=" ".join(guidance) if source=="built" else "",
                slots=slots,anchor=plan and plan.get("anchor"),source=source,guide=info["guide"])


def guard(card,body):
    report=card.get("prediction")
    if report and report["confirm"] and report["key"]!=body.get("prediction_ack"):
        raise ValueError(report["id"]+" · Check Predictive continuity on the run card before rendering.")


def film(root,b,runner):
    from . import continuity_review as MR
    p=P.load(root,b["name"])
    MR.guard(p,b)
    rows=film_cards(root,p,runner)
    MR.guard(P.load(root,b["name"]),b)
    return dict(shots=rows)


def film_cards(root,p,runner,scene=None):
    """Resolve the same opening inputs for the continuity and direction reviews."""
    from . import shotruns as SR, compile as CP
    engines=runner.engines()
    states=flow(p)
    from . import visual_memory as VM
    memory=VM.timeline(p)
    rows=[]
    limit=next((int(e.get("max_refs") or CP.STILL_MAX_PICTURES) for e in engines if e["id"]=="minimax_h3_image"),CP.STILL_MAX_PICTURES)
    for sid in P.film_order(p):
        if scene is not None and p["shots"][sid]["scene"]!=scene:
            continue
        try:
            if not LK.still_needed(p,sid):
                rp=CP.ref_plan(p,sid) if LK.from_refs(p,sid) or LK.opens_on_prev(p,sid) else {}
                rows.append(report(p,sid,states=states,refs=rp.get("inputs"),memory=memory))
                continue
            plan=SR._studio_plan(p,sid,None,None,limit,engines)
            eid=RC.pick_engine(engines,plan)
            e=next((e for e in engines if e["id"]==eid),{})
            text=RC.for_engine(plan["prompt"],e["family"]) if e.get("family") else plan["prompt"]
            f=SR.in_force(root,p["name"],p,"still",sid,text)
            if f["source"]=="built" and e.get("family")=="ideogram46":
                support(p,sid,plan,int(e.get("max_refs") or 1),states)
            card=report(p,sid,plan=plan,states=states,source=f["source"],engine=eid,memory=memory)
            card.update(engine=eid,automatic=bool(plan.get("automatic")),collage=bool(plan.get("collage")))
            if not e or not e.get("usable"):
                card["blocked"]=RC.unavailable_picture(engines,plan) or "No image engine is ready."
            rows.append(card)
        except (ValueError,KeyError) as exc:
            rows.append(dict(id=sid,blocked=str(exc),risks=[]))
    return rows

