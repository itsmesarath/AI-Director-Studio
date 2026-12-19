"""Take comparison for the Board and autonomous film production."""
import copy
import math
from . import project as P, links, cut as C, visual_refs as VR, adaptive_qc as A

RUBRIC="""
Evaluate this one take independently against the supplied direction. Write a short observation
about what happens, including the strongest reason for your assessment. Grade each dimension:
script = intended actions and order of events, anatomy = visible body proportions and hand contact,
continuity = consistent identity, wardrobe, props and staging, camera = framing and movement.
Strong means precise execution, sound means acceptable, weak means a concrete defect, unclear
means essential evidence cannot be verified. Use absent only if no person or body part is required
or visible. Never penalize a planned cut or the natural occlusion of a finger."""
AXES=("script","anatomy","continuity","camera")
RATINGS=("strong","sound","weak","unclear")
WEIGHTS={"script":4,"anatomy":3,"continuity":3,"camera":2}


def schema(base):
    extra={k:dict(type="string",enum=list(RATINGS)+(["absent"] if k=="anatomy" else [])) for k in AXES}
    return dict(base,properties=dict(base["properties"],**extra),required=[*base["required"],*AXES])


def record(answer,decision):
    for k in AXES:
        value=answer.get(k)
        if value not in RATINGS and not (k=="anatomy" and value=="absent"):
            raise ValueError("Incomplete take assessment. Review before selecting.")
        decision.grades[k]=value
        if value in ("weak","unclear"):
            decision.flag(f"{k.capitalize()} · {value}",False)
    decision.observation=answer["evidence"].strip()[:320]


def eligible(p,sid,t,*,compare=False):
    sh=p["shots"][sid]
    if P.render_only(t) or t.get("status")=="rejected":
        return False
    if not compare and (sh.get("kept") is not None or t.get("status")!="draft"):
        return False
    if (t.get("status") not in ("draft","kept") or not t.get("inputs") or not t.get("sha256")
            or not str(t.get("file","")).lower().endswith(C.VIDEO_EXT)):
        return False
    # A camera-rejected alternate that was spliced into a preview still requires a human decision.
    repair=(t.get("provenance") or {}).get("visual_repair") or {}
    if repair and (repair.get("rejected") or not repair.get("donor")) and not compare:
        return False
    trial=copy.deepcopy(p)
    P.keep_take(trial,sid,t["n"])
    state=links.clip_state(trial,sid)
    return state["state"]=="approved" and state["ready"]


def candidates(p,sid):
    return [t["n"] for t in p["shots"][sid]["takes"] if eligible(p,sid,t)]


def verify_candidate(root,p,sid,entry):
    take=next((t for t in p["shots"][sid]["takes"] if t["n"]==entry["n"]),None)
    if not take or take["sha256"]!=entry["sha"] or not eligible(p,sid,take):
        raise P.Conflict("The take or its linked inputs changed. Compare again.")
    VR.verified(root,p["name"],take)


def score(p,sid,take,decision):
    """No overall points can compensate for an unresolved QC finding."""
    if set(decision.grades)!=set(AXES):
        raise ValueError("All four take ratings are required.")
    span=C.span(p,sid,take)
    trim=p["shots"][sid].get("trim") or {}
    expected=round((p["shots"][sid].get("length_s") or 0)*C.FPS)
    if span["out_f"]<=span["in_f"] or (trim.get("take")!=take["n"] and span["out_f"]-span["in_f"]<expected):
        decision.flag("Too short for the directed duration.",False)
    if decision.grades["anatomy"]=="absent" and any(c["label"]=="hand" for c in decision.details):
        decision.flag("The required hand action was not assessed.",False)
    grades=dict(decision.grades)
    # Keep a generous full-frame rating from obscuring a contradictory detail check.
    for c in decision.details:
        if c.get("flags"):
            axis="anatomy" if c["label"]=="hand" else "continuity"
            if grades[axis]!="weak":
                grades[axis]="unclear"
        if "framing" in c.get("signals",[]):
            grades["camera"]="weak"
    if decision.hand_defects:
        grades["anatomy"]="unclear"
    if decision.finding:
        axis={"costume":"continuity","prop":"continuity","identity":"continuity",
              "scale":"anatomy","anatomy":"anatomy","missing action":"script",
              "framing only":"camera"}.get(decision.finding[1])
        if axis and grades[axis]=="strong":
            grades[axis]="unclear"
    opening=decision.opening
    if opening is not None and math.isfinite(opening):
        opening=round(float(opening),4)
    else:
        opening=None
    error=sum(abs(x["frame"]-x["planned"]) for x in decision.landings)
    passed=not decision.notes and all(v in ("strong","sound","absent") for v in grades.values())
    if not passed and not decision.notes:
        decision.flag("The detail check disagrees with the general assessment.",False)
    return dict(n=take["n"],sha=take["sha256"],grades=grades,
                passed=passed,notes=list(decision.notes),advice=list(decision.advice),
                observation=decision.observation,opening=opening,cut_error=error,
                coverage=[dict(label=c["label"],view=c["view"],located=c["matches"],samples=len(c["frames"]))
                          for c in decision.details])


def rank(entries):
    """Weight strong performances, then use measured alignment and stable take order."""
    def key(r):
        total=sum(w for k,w in WEIGHTS.items() if r["grades"][k]!="absent")
        strong=sum(w for k,w in WEIGHTS.items() if r["grades"][k]=="strong")
        return (not r["passed"],len(r["notes"]),-strong/total,r["cut_error"],
                -(r["opening"] if r["opening"] is not None else -1),r["n"])
    ordered=sorted(entries,key=key)
    best=ordered[0] if ordered and ordered[0]["passed"] else None
    return dict(takes=ordered,winner=best["n"] if best else None)


def inspect(root,p,sid,t,runner,visual):
    VR.verified(root,p["name"],t)
    if not visual:
        raise ValueError("Enable local vision to compare takes.")
    decision=A.review(root,p,sid,t,visual,True,runner,grade=True)
    VR.verified(root,p["name"],t)
    return score(p,sid,t,decision),decision


def compare(service,b):
    from . import continuity_review as MR
    name,sid=b["name"],b["id"]
    p=P.load(service.root,name)
    MR.guard(p,b)
    numbers=b.get("takes")
    if (sid not in p["shots"] or not isinstance(numbers,list) or len(numbers)!=2
            or any(type(n)!=int for n in numbers) or numbers[0]==numbers[1]):
        raise ValueError("Choose two distinct takes of the same shot.")
    by_n={t["n"]:t for t in p["shots"][sid]["takes"]}
    if any(n not in by_n or not eligible(p,sid,by_n[n],compare=True) for n in numbers):
        raise ValueError("Choose two current, non-rejected takes with linked sources.")
    model=service.reviewer()
    entries=[]
    for n in numbers:
        entries.append(inspect(service.root,p,sid,by_n[n],service.runner,service.ranking_visual or service.visual)[0])
        MR.guard(P.load(service.root,name),b)
        if model!=service.reviewer():
            raise P.Conflict("The reviewer changed. Compare the pair again.")
    for n in numbers:
        VR.verified(service.root,name,by_n[n])
    return dict(rank(entries),model=model)
