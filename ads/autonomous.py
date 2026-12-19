"""Conservative continuity corrections. Render-time decisions never edit the film."""
import re
from . import project as P, sequence as SQ, links as LK, recipes as RC


def footwear(p,sid,people):
    """Match one exact, distinctive garment phrase across the cast. Never guess on a tie."""
    sh=p["shots"][sid]
    words=(sh.get("opens") or (sh.get("cuts") or [{}])[0].get("action") or "").lower()
    if len(people)<2:
        return None
    descriptions={}
    for iid in people:
        it=p["library"][iid]
        desc=(it.get("descriptions") or {}).get("FULL") or it.get("description") or ""
        if not desc or it.get("base"):
            return None
        descriptions[iid]=" ".join(desc.lower().split())
    nouns=list(re.finditer(r"\b(?:boots?|shoes?|sandals?|sneakers?|trainers?)\b",words))
    if len(nouns)!=1:
        return None
    noun=nouns[0]
    prefix=words[:noun.start()].rstrip()
    if re.search(r"\b(?:not|no|without|neither|both wear|each wear)\b[^.,;]*$",prefix):
        return None
    # Match contiguous words, never a shirt colour several clauses away.
    mods=re.findall(r"[\w-]+",re.split(r"[,.;:]",prefix)[-1])[-3:]
    phrase=noun[0]
    candidates=[]
    for word in reversed(mods):
        if word not in {"black","brown","red","yellow","navy","blue","green","white","grey","gray",
                        "pink","purple","orange","tan","gold","silver","leather","rubber","canvas",
                        "rain","school","lace-up","hiking","work","suede","ankle","winter","running"}:
            break
        phrase=word+" "+phrase
        matches=[i for i,d in descriptions.items() if re.search(r"\b"+re.escape(phrase)+r"\b",d)]
        if not matches:
            return None
        candidates=matches
    if len(candidates)!=1:
        return None
    owner=candidates[0]
    for iid in people:
        name=p["library"][iid]["name"]
        if iid!=owner and re.search(r"\b"+re.escape(name)+r"(?:['’]s| wears| wearing| in)\s+(?:\w+ ){0,6}$",prefix+" ",re.I):
            return None
    return dict(item=owner,phrase=phrase)


def luggage(p,sid,people,iid):
    """Keep an explicitly named carry hand for the next shot, never across a transition."""
    sh=p["shots"][sid]
    name=p["library"][iid]["name"]
    if not re.search(r"\b(?:bag|suitcase|briefcase)\b",name,re.I) or SQ.tag(sh)!="continuous":
        return
    order=P.film_order(p)
    if sid not in order or order.index(sid)==0:
        return
    before=p["shots"][order[order.index(sid)-1]]
    if before["scene"]!=sh["scene"] or SQ.tag(before)!="continuous":
        return
    used={u["item"] for u in before["uses"]}
    if iid not in used or sh.get("continuity_pins",{}).get(iid):
        return
    opening=sh.get("opens") or (sh.get("cuts") or [{}])[0].get("action") or ""
    # Current explicit direction and prop changes override continuity.
    noun=re.escape(name.split()[-1])
    if re.search(rf"\b{noun}\b",opening,re.I) or any(u.get("job") for u in sh["uses"] if u["item"]==iid):
        return
    later=" ".join([c.get("action") or "" for c in before.get("cuts",[])]+[before.get("continuity_intent",{}).get("exit","")])
    if re.search(rf"\b(?:{noun}|releases?|puts? down|sets? down|drops?|passes?|hands over|lets? go)\b",later,re.I):
        return
    hits=[]
    for who in people:
        actor=p["library"][who]["name"]
        match=re.search(rf"\b{re.escape(name)}\s+(?:hanging from|held in|in)\s+{re.escape(actor)}['’]s (left|right) hand\b",before.get("opens",""),re.I)
        if who in used and match:
            side=match[1].lower()
            if re.search(rf"\b{re.escape(actor)}['’]s {side} hand\b",opening,re.I):
                return
            hits.append(dict(item=iid,owner=who,hand=side,previous=before["id"]))
    if len(hits)==1:
        return hits[0]


def design(it):
    from .predictive import cue
    text=it.get("differs") or it.get("description") or (it.get("descriptions") or {}).get("FULL","")
    return cue(text,it["name"],True)


def variant(p,row):
    """Only direct a change from the actual approved base, never a similarly named folder."""
    from .predictive import OPPOSITE, cue
    iid,sid,state=row["item"],row["id"],row["entry"]
    if not state or row["conflict"] or row["design"]!=OPPOSITE[state] or row["source"].startswith("Carried"):
        return
    base=P.base_of(p,iid)
    it=p["library"][base]
    if it["kind"]!="object" or LK.item_state(p,base)["state"]!="approved":
        return
    candidates=[i for i in [base,*P.followers(p,base)] if i!=iid and not p["library"][i].get("turnaround")
                and design(p["library"][i])==state]
    if iid!=base and not candidates:
        return
    match=candidates[0] if len(candidates)==1 else None
    if len(candidates)>1:
        return dict(action="choose",base=base,item=iid,name=it["name"],state=state,
                    change="Several designs match. Choose the correct version on the shot.")
    change=row["state"] if cue(row["state"],it["name"],True)==state else state
    change=change.strip().rstrip(".")
    if len(change)>380 or re.search(r"\b(?:opens|closes|then|later|before|after)\b",change,re.I):
        change=state
    action="prepare"
    if match:
        change=p["library"][match].get("differs") or state
        action="library"
        if LK.item_state(p,match)["state"]=="approved":
            action="link"
            sh=p["shots"][sid]
            if (iid in sh.get("continuity_pins",{}) or any(u["item"]==match for u in sh["uses"])
                    or any(u.get("onward") for u in sh["uses"] if u["item"]==iid)):
                action="choose"
    return dict(action=action,base=base,item=iid,name=it["name"],state=state,change=change,
                target=match,sha=LK.approved_sha(p,match) if match else LK.approved_sha(p,base))


def apply(root,p,body):
    """Rebuild the request from current direction, never trust submitted IDs or wording."""
    from . import predictive as PD, continuity_review as MR, visual_refs as VR
    MR.guard(p,body)
    sid=body.get("id")
    row=PD.flow(p).get(sid,{}).get(body.get("item"))
    task=variant(p,row) if row else None
    if not task or task["action"] not in ("prepare","link") or body.get("key")!=SQ.digest(task):
        raise P.Conflict("The proposed correction changed. Reopen the continuity director.")
    target=task["target"] or task["base"]
    VR.verified(root,p["name"],SQ.approved(p["library"][target]))
    if task["action"]=="prepare":
        item=P.add_follower(p,target,task["state"],task["change"])
        target=item["id"]
        RC.plan(p,target,"state")
    elif not P.swap_use(p,sid,task["item"],target):
        raise P.Conflict("The shot no longer uses this prop.")
    return dict(item=target,action=task["action"])


def decisions(p,sid,plan,props,source):
    actions=[]
    variants=[]
    if plan and plan.get("automatic") and plan.get("contact"):
        a=plan["contact"]
        actions.append(f"Moved the pair from {a['before']:.1%} to {a['after']:.1%} of frame width apart for hand contact. Screen order and relative heights stay the same.")
    if plan and plan.get("anchor"):
        basis=plan["anchor"].get("basis")
        actions.append("Matched the approved scene reference from "+plan["anchor"]["id"]+(" · "+basis if basis else "")+".")
    for carried in (plan or {}).get("carried_props",[]):
        item=p["library"][carried["item"]]["name"]
        actor=p["library"][carried["owner"]]["name"]
        actions.append(f"Kept {item} in {actor}’s {carried['hand']} hand from {carried['previous']}.")
    for r in (plan or {}).get("support",[]):
        name=p["library"][r["item"]]["name"]
        if r.get("detail_of"):
            actions.append(f"Matched “{r['phrase']}” to {name} alone. Kept the full designs and added a footwear crop.")
        elif r.get("owner_of"):
            actions.append(f"Paired picture {r['owner_of']} with the full design of {name} to preserve proportions and wardrobe.")
        else:
            actions.append("Added a separate design for "+name+" alongside the blocking collage.")
    for row in props.values():
        task=variant(p,row)
        if task:
            variants.append(dict(task,key=SQ.digest(task)))
        if source=="built" and row["source"].startswith("Carried") and not row["conflict"]:
            actions.append(f"Carried the {row['entry']} state of {row['name']} from {row['previous']}.")
    return dict(actions=actions,variants=variants)
