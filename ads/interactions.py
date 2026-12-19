"""Physical relationships at frame zero. No generation, model calls or project writes."""
import re

from . import choreography, hand_review, sequence, sizes


PAIR=re.compile(r"\b(?:hand[- ]in[- ]hand|hold(?:ing)? hands|hands (?:joined|clasped)|joined hands)\b",re.I)
GAP=re.compile(r"\b(?:hands? apart|before touching|not yet touching|reaches? toward|hangs? at (?:his|her|their) side)\b",re.I)
MOVE=re.compile(r"\b(?:then|later|afterwards|begins? to|reaches? (?:out |across )?(?:for|to)|takes?|picks? up|hands over|passes?|catches?|gives?|releases?|lets? go)\b",re.I)
STATIC=re.compile(r"\b(?:lying|lies|rests?|resting|mounted|fixed|patio|leaning|on the (?:ground|table|floor|bench|wall|shelf)|at (?:his|her|their) feet)\b",re.I)
HOLD=r"(?:hold(?:s|ing)?|carr(?:y|ies|ying)|grip(?:s|ping)?|clutch(?:es|ing)?|tilts?|raises?)"
SIDE=r"(left|right|both)"
OPPOSITE={"left":"right","right":"left"}
CANOPY=re.compile(r"\b(?:umbrella|parasol)\b",re.I)


def _token(name):
    return r"\b"+re.escape(name)+r"\b"


def _start(words):
    # Keep the giver and the initial pose. A later action is never an opening cue.
    return MOVE.split(words,1)[0]


def transfers(p,sh,events):
    """Include saved handoffs even when the action was never written out."""
    events=list(events)
    for i,cut in enumerate(sh.get("cuts",[])):
        cue=choreography._saved(p,sh,i)
        if not cue or cue["grip"]!="pass":
            continue
        if any(e["item"]==cue["prop"] and e["cut"]==i+1 for e in events):
            continue
        events.append(dict(cut=i+1,start=cut.get("start"),end=cut.get("end"),item=cue["prop"],
                           giver=cue["lead"],receiver=cue["partner"],from_hand=cue["hand"],to_hand=cue["receive"]))
    return sorted(events,key=lambda e:e["cut"])


def binding(words,name,people,objects):
    """Match the person and hand locally to this object's noun phrase."""
    words=_start(words.replace("’","'"))
    nouns=re.findall(r"\w+",name)
    if not nouns or not people:
        return None
    pattern=_token(name)
    if sum(bool(re.search(_token(nouns[-1]),n,re.I)) for n in objects)==1:
        pattern+="|"+_token(nouns[-1])
    actor="|".join(_token(n.replace("’","'")) for n in sorted(people,key=len,reverse=True))
    def who(text):
        return next((i for n,i in people.items() if n.replace("’","'").casefold()==text.casefold()),None)
    for occurrence in re.finditer(pattern,words,re.I):
        left,right=words[:occurrence.start()],words[occurrence.end():]
        # Stop at the next named prop. "A in his right and B in his left".
        others=[_token(n) for n in objects if n!=name]
        if others:
            right=re.split("|".join(others),right,1,flags=re.I)[0]
        if re.search(r"\b(?:not|never|doesn't|without)\s+(?:\w+ ){0,4}$",left,re.I):
            continue
        direct=re.match(rf"\s+(?:in|from|hanging from|held by)\s+({actor})(?:'s\s+{SIDE}\s+hands?)?",right,re.I)
        if direct:
            return who(direct[1]),(direct[2] or "").lower()
        relative=re.match(rf",?\s+(?:which|that)\s+({actor})\s+{HOLD}\b",right,re.I)
        carrier=None
        if relative:
            carrier=who(relative[1])
            right=right[relative.end():]
        else:
            clause=re.split(r"[.;]",left)[-1]
            named=list(re.finditer(actor,clause,re.I))
            if not named:
                continue
            tail=clause[named[-1].end():]
            if re.search(rf"\b{HOLD}\b[^,;.]{{0,42}}$",tail,re.I):
                carrier=who(named[-1][0])
        immediate=re.match(r"\s+(?:hanging\s+)?(?:in|from)\s+(?:his|her|their)\s+",right,re.I)
        if not carrier and immediate and re.match(r"(?:left|right|both|hands?\b)",right[immediate.end():],re.I):
            # In a coordinated list keep the subject of the carrying verb
            # even if a beneficiary is named between the two objects.
            leads=list(re.finditer(rf"({actor})\s+(?:is\s+)?{HOLD}\b",clause,re.I))
            lead=leads[-1] if leads and re.search(r"\b(?:and|with) (?:the )?(?:\w+ ){0,3}$",clause,re.I) else None
            if lead and re.search(r"\b(?:and|with) (?:the )?(?:"+actor+r")\b",clause[lead.end():],re.I):
                lead=None
            carrier=who(lead[1] if lead else named[-1][0])
        if carrier:
            hand=re.search(rf"^[^,.;]{{0,55}}?\b(?:in|from|with) (?:his|her|their) {SIDE}\b",right,re.I)
            return carrier,hand[1].lower() if hand else ""
    return None


def resolve(p,sid,people,objects,item,opening,events,old):
    """Explicit opening first. A first-cut detail can clarify a visible prop only."""
    sh=p["shots"][sid]
    if sequence.tag(sh)=="reflection":
        return None
    name=p["library"][item]["name"]
    match=binding(opening,name,people,objects)
    cue=choreography._saved(p,sh,0)
    sources=[]
    if match:
        sources.append((*match,"Opening"))
    if cue and cue["grip"]!="none" and cue["prop"]==item and cue["lead"] in people.values():
        sources.append((cue["lead"],cue["hand"],"Choreography"))
    if events and events[0]["giver"] in people.values():
        sources.append((events[0]["giver"],events[0]["from_hand"],"Before handoff"))
    noun=re.findall(r"\w+",name)
    visible=noun and re.search(_token(noun[-1]),opening,re.I)
    parked=STATIC.search(opening) or re.search(r"\b(?:not|never|without|empty hands?)\b",opening,re.I)
    if visible and not parked and (not sources or not sources[0][1]):
        first=(sh.get("cuts") or [{}])[0].get("action") or ""
        match=binding(first,name,people,objects)
        if match and (not sources or match[0]==sources[0][0]):
            sources.append((*match,"First cut"))
        elif not sources and (old.get("end_owner") in people.values() and old.get("exit_hand")
              and not re.search(r"\b(?:puts? down|sets? down|drops?|leaves?|releases?|lets? go)\b",old.get("motion",""),re.I)
              and (re.search(r"\b(?:under|beneath)\b",opening,re.I) and CANOPY.search(name)
                   or re.search(_token(noun[-1])+r" at (?:his|her|their) side",opening,re.I))):
            sources.append((old["end_owner"],old["exit_hand"],"From "+old["id"]))
        elif not sources and CANOPY.search(name):
            sheltered=[i for actor,i in people.items() if re.search(
                _token(actor)+r"\s+(?:stands?|walks?|waits?)\b[^,.;]{0,62}\b(?:under|beneath)\b[^,.;]{0,18}"+_token(noun[-1]),opening,re.I)
                and not re.search(r"\band\s+"+_token(actor),opening,re.I)]
            if len(sheltered)==1:
                sources.append((sheltered[0],"","Shelter"))
            elif len(people)==1 and re.search(r"\b(?:under|beneath)\b",opening,re.I):
                sources.append((next(iter(people.values())),"","Shelter"))
    if not sources:
        return None
    owner,hand,why=sources[0]
    conflict=False
    for other,side,_ in sources[1:]:
        if other!=owner or (side and hand and side!=hand):
            conflict=True
        elif side and not hand:
            hand=side
    return dict(owner=owner,hand=hand,origin=why,conflict=conflict)


def _grip(name,state,person,hand,paired,words,design):
    limb=f"{person}'s {hand} hand" if hand in OPPOSITE else f"Both of {person}'s hands" if hand=="both" else f"{person}'s free hand" if paired else f"{person}'s hand"
    verb="grip" if hand=="both" else "grips"
    if CANOPY.search(name) and (state=="open" or not state and re.search(r"\b(?:high over|overhead)\b",words,re.I)):
        position=" The forearm bends across the torso to reach the rod." if paired and hand in OPPOSITE else ""
        curved=re.search(r"\b(?:curved|crook|hook|bent.wood)\b",design,re.I)
        wood=re.search(r"\bwood(?:en)?\b",design,re.I)
        handle=("wooden " if wood else "")+("J-shaped handle" if curved else "handle")
        return (f"{limb} {verb} the straight rigid shaft of {name} at chest height.{position} "
                "The fist hides the middle of the rod. The shaft enters the fist above the thumb and emerges below the little finger. "
                f"The {handle} hangs entirely below the knuckles as the lowest part of the prop. "
                +("Leave daylight between the handle and the joined hands." if paired else "Keep the handle clear of other hands."))
    if re.search(r"\b(?:suitcase|case|bag)\b",name,re.I):
        return f"{limb} {verb} the handle of {name}. Its weight hangs directly below the fingers."
    if CANOPY.search(name) and state=="closed" and not re.search(r"\b(?:strap|shaft|tip|horizontal)\b",words,re.I):
        return f"{limb} {verb} the top handle of {name}, folded canopy and metal tip pointing down."
    return f"{limb} {verb} {name}. Show fingertips overlapping the held surface."


def plan(p,sid,props,people,opening,frame=None):
    """Reserve each anatomical hand once. Screen direction is only a cue with known facing."""
    sh=p["shots"][sid]
    if sequence.tag(sh)=="reflection":
        return None
    names={i:n for n,i in people.items()}
    cue=choreography._saved(p,sh,0)
    pair=list(names)
    touch=""
    if len(pair)==2:
        names_pattern="|".join(_token(n) for n in names.values())
        grasped=re.search(rf"\b(?:holds?|holding|clasps?|clasping|grips?|gripping)\s+(?:{names_pattern})['’]s "
                          r"(?:(?:left|right|small|large) ){0,2}(?:hand|fingers?)\b",_start(opening),re.I)
        if re.search(r"\b(?:not|never|no longer|without)\s+(?:holding hands|hand[- ]in[- ]hand|touching)\b",opening,re.I):
            touch="apart"
        elif PAIR.search(_start(opening)) or grasped:
            touch="joined"
        elif GAP.search(opening) and hand_review.DIGITS.search(opening):
            touch="apart"
        elif re.search(r"\barm[- ]in[- ]arm\b",opening,re.I):
            touch="linked"
    problems=[]
    if cue and cue["touch"] in ("join","reach","release") and {cue["lead"],cue["partner"]}==set(pair):
        gesture="apart" if cue["touch"]=="reach" else "joined"
        if touch and touch!=gesture:
            problems.append("The opening and saved choreography disagree about hand contact.")
        touch=touch or gesture
    occupied={i:{} for i in pair}
    grips=[]
    for item,row in props.items():
        data=row.get("grasp")
        if not data and frame:
            carry=next((r for r in frame.get("carried_props",[]) if r["item"]==item),None)
            guide=frame.get("overhead",{}).get(item)
            if carry:
                data=dict(owner=carry["owner"],hand=carry["hand"],origin="From "+carry["previous"],conflict=False)
            elif guide and not row.get("owner"):
                data=dict(owner=guide,hand="",origin="Blocking",conflict=False)
        if not data or data["owner"] not in names or row["conflict"]:
            continue
        actor=data["owner"]
        hand=data["hand"]
        if data["conflict"]:
            problems.append(f"Check who holds {row['name']} and which hand starts the shot. Opening and movement cues disagree.")
            continue
        if hand:
            for side in OPPOSITE if hand=="both" else [hand]:
                if side in occupied[actor]:
                    problems.append(f"{names[actor]}'s {side} hand is assigned to both {occupied[actor][side]} and {row['name']}. Change one grip.")
                occupied[actor][side]=row["name"]
        grips.append(dict(item=item,owner=actor,hand=hand,origin=data["origin"],state=row["entry"]))
    contacts=[]
    lines=[]
    if touch=="joined":
        sides=sh.get("sides") or {}
        for i in pair:
            side=""
            if cue and cue["touch"] in ("join","release") and cue["lead"]==i:
                side=OPPOSITE[cue["hand"]] if cue["grip"]!="none" else cue["hand"]
            explicit=re.search(_token(names[i])+r"['’]s (left|right) hand\b",_start(opening),re.I)
            if explicit and (re.search(r"\b(?:holds?|holding|clasps?|grips?)\s+$",opening[:explicit.start()],re.I)
                             or re.match(r"\s+(?:meets?|joins?|holds?|clasps?)\s+(?:"+names_pattern+r")['’]s",opening[explicit.end():],re.I)):
                side=explicit[1].lower()
            if len(occupied[i])==1 and not side:
                side=OPPOSITE[next(iter(occupied[i]))]
            if not side and sides.get(i) in OPPOSITE:
                if re.search(r"\b(?:towards? the camera|facing the camera)\b",opening,re.I):
                    side=sides[i]
                elif re.search(r"\b(?:from behind|away from the camera)\b",opening,re.I):
                    side=OPPOSITE[sides[i]]
            if side in occupied[i] or len(occupied[i])==2:
                problems.append(f"{names[i]} needs a free hand to hold the other person's hand. Check the grip assignments.")
            contacts.append(dict(person=i,hand=side))
        a,b=[f"{names[c['person']]}'s {c['hand'] or 'free'} hand" for c in contacts]
        lines.append(f"{a} and {b} meet between the bodies. Keep the two wrists distinct with gently bent elbows.")
    elif touch=="apart":
        lines.append("The hands are still separate at this instant. Preserve a clear gap between the fingertips.")
    elif touch=="linked":
        lines.append("Link their adjacent arms at the elbows, keeping the outer hands available for carried props.")
    if not problems:
        for grip in grips:
            item=p["library"][grip["item"]]
            design=" ".join(str(item.get(k) or "") for k in ("description","sheet","differs"))
            lines.append(_grip(props[grip["item"]]["name"],grip["state"],names[grip["owner"]],
                               grip["hand"],touch=="joined",opening,design))
    if not lines and not problems:
        return None
    scale=[]
    if touch:
        heights={i:sizes.of(p,i) for i in pair}
        if all(h and src=="set" for h,src in heights.values()):
            small,tall=sorted(pair,key=lambda i:heights[i][0])
            ratio=heights[small][0]/heights[tall][0]
            scale.append(dict(person=small,reference=tall,ratio=round(ratio,4)))
            if ratio<.8:
                lines.append(f"Keep {names[small]}'s hands and wrists visibly smaller than {names[tall]}'s.")
    return dict(grips=grips,contact=touch,hands=contacts,scale=scale,problems=problems,
                guidance=" ".join(lines) if not problems else "")
