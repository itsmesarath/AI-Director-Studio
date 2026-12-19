"""Frame-zero direction shared by development, blocking and local review."""
import logging
import re
from . import lint

VERSION = "portrait-2"


def portrait(cut, opening, people):
    size = lint.size_of(cut)
    if size not in ("MCU", "MS") or people != 1:
        return None
    if re.search(r"\b(?:reflection|silhouette|over.the.shoulder|from behind|back to (?:the )?camera|rear view|back view|insert|pov|overhead|through (?:a |the )?(?:window|glass)|feet only)\b",
                 " ".join(str(x or "") for x in (opening,cut.get("framing"),cut.get("look"),cut.get("subject"))),re.I):
        return None
    hands = bool(re.search(r"\b(?:hands?|fingers?|palms?|hold(?:s|ing)?|grips?|gripping|clasp(?:s|ing)?|carries|carrying)\b",opening,re.I))
    # Head height is a framing guide. Allow extra room for a directed gesture.
    low, high = ((.24,.40) if hands else (.28,.46)) if size=="MCU" else (.18,.32)
    prop=re.search(r"\b(paper|umbrella|parasol|book|letter|cup|bag|phone|lantern|bottle|camera|box|suitcase)\b",opening,re.I) if hands else None
    return dict(size=size, hands=hands, low=low, high=high,prop=prop[1].lower() if prop else "",
                pair=bool(re.search(r"\b(?:both hands|two hands|hands together)\b",opening,re.I)))


def preview(hero):
    return portrait(hero,hero["instant"],sum(r["role"]=="person" for r in hero["subjects"]))


def words(plan):
    tight = plan["size"]=="MCU"
    extent = "the working hands" if plan["hands"] else "the upper chest" if tight else "the waist"
    return ("Tight upper-body portrait. The face is prominent in the foreground. "
            "The head occupies about " + ("one third" if tight else "one quarter") +
            " of the picture height. Frame from just above the hair to " + extent +
            (" at the lower edge. Keep the gesture and anything held fully inside the picture." if plan["hands"] else "."))


def for_shot(p,sid,facts):
    sh=p["shots"][sid]
    if sh.get("blocking"):
        return None
    people={r.get("base") or iid for iid,r in facts["subjects"].items()
            if r.get("opening") and r["role"]=="person"}
    return portrait((sh.get("cuts") or [{}])[0],facts["opening"],len(people))


def measure(plan, detections):
    """Only measure one unambiguous principal figure, supported by a nested face."""
    def pick(label, minimum):
        return sorted([r for r in detections if r["label"]==label and r["score"]>=minimum],
                      key=lambda r:-r["score"])
    def inside(a,b):
        x,y,w,h=a
        l,t,u,v=b
        return l<=x+w/2<=l+u and t<=y+h/2<=t+v
    people=[r["box"] for r in pick("person",.50) if r["box"][3]>.48]
    if len(people)!=1:
        return None
    person=people[0]
    heads=[r["box"] for r in pick("head",.26) if inside(r["box"],person) and r["box"][3]>.07]
    faces=[r["box"] for r in pick("face",.38) if inside(r["box"],person)]
    if len(heads)!=1 or len(faces)!=1 or not inside(faces[0],heads[0]):
        return None
    x,y,w,h=heads[0]
    low,high=plan["low"],plan["high"]
    if not .40<=faces[0][3]/h<=1.05 or y>person[1]+.17:
        return None
    # Hair can extend beyond the frame. Never infer a smaller head from a clipped box.
    clipped=min(x,y,1-x-w,1-y-h)<.004
    feet=any(inside(r["box"],person) and r["box"][1]>.68 for r in pick("shoe",.48))
    result="inside"
    if h<low-.025 and not clipped:
        result="wide"
    elif h>high+.045:
        result="tight"
    elif clipped or not low<=h<=high:
        result="check"
    detail=f"Head height {h:.0%} of frame · {plan['size']} guide {low:.0%}–{high:.0%}"
    note={"inside":"Within range","wide":"Possibly too wide","tight":"Possibly too tight","check":"Check crop"}[result]
    hand_boxes=[r["box"] for r in pick("hand",.25) if inside(r["box"],person)]
    held=[r["box"] for r in pick(plan["prop"],.25)] if plan.get("prop") else []
    crop=None
    hands_safe=len(hand_boxes)>=(2 if plan.get("pair") else 1)
    if result=="wide" and (not plan["hands"] or (hands_safe and held)):
        crop=window(plan,heads[0],hand_boxes+held)
    return dict(observed=h,low=low,high=high,box=heads[0],state=result,feet=feet,
                hands=hand_boxes,crop=crop,label=note+" · "+detail)


def window(plan,head,protected):
    """Same fractional span on both axes preserves the original aspect ratio."""
    x,y,w,h=head
    boxes=[head,*protected]
    left=min(b[0] for b in boxes)
    right=max(b[0]+b[2] for b in boxes)
    top=min(b[1] for b in boxes)
    bottom=max(b[1]+b[3] for b in boxes)
    # Limit enlargement to 2x and leave room around all visible contacts.
    span=max(.5, h/((plan["low"]+plan["high"])/2),right-left+.08,bottom-top+.08)
    if span>.94 or h/span<plan["low"] or h/span>plan["high"]:
        return None
    def origin(aim,a,b):
        return max(0,min(1-span,a-.04,max(aim,b+.04-span)))
    u=origin((x+w/2)*(1-span),left,right)
    v=origin(y-.075*span,top,bottom)
    if min(left-u,top-v,u+span-right,v+span-bottom)<.015:
        return None
    return [round(k,6) for k in (u,v,span)]


def detect(plan,source,runner):
    if not plan or not hasattr(runner,"lane_dir"):
        return None
    from . import vision26
    try:
        paths,_=vision26.inventory()
        if "grounding" in paths:
            labels=["person","head","face","hand","shoe"]
            if plan.get("prop"):
                labels.append(plan["prop"])
            data=vision26.invoke(dict(action="hands",models=paths,files=[str(source)],query=labels),runner)
            if not data.get("errors"):
                return measure(plan,data["detections"])
    except (ValueError,OSError,KeyError,TypeError):
        logging.getLogger(__name__).warning("No reliable portrait measurement",exc_info=True)
    return None


def apply(plan,m,first,report,cropped=False):
    """Don't clear a failed check or authorize repairs from a box alone."""
    if not plan or (not m and not cropped):
        return
    row=next((r for r in report.get("composition",[]) if r["axis"]=="camera"),None)
    if not row:
        return
    if m:
        row["portrait"]=m
    elif cropped:
        m=dict(state="check",label="Unable to verify the new crop")
    if m["state"]=="inside" or (m["state"]=="check" and not cropped):
        return
    corroborated=m["state"]=="wide" and m["feet"] and bool(re.search(
        r"\b(?:full[- ](?:length|body)|head[- ]to[- ]toe|shins?|knees?|ankles?|feet|shoes?)\b",first.get("camera",""),re.I))
    if re.search(r"\b(?:no|not|without|invisible|hidden)\b",first.get("camera",""),re.I):
        corroborated=False
    if cropped or not m.get("crop"):
        corroborated=False
    if row["result"]=="discrepancy":
        reason=row.get("observation","")
        if (not corroborated or not re.search(r"\b(?:too wide|full[- ](?:length|body)|head[- ]to[- ]toe|legs|knees|feet)\b",reason,re.I)
                or re.search(r"\b(?:angle|tilt|viewpoint|perspective)\b",reason,re.I)):
            return
    correction=""
    if corroborated:
        correction="Tighten the crop around this person, preserving the original pixels and aspect ratio. "+words(plan)
    row.update(result="discrepancy" if correction else "unclear",correction=correction,
               observation=m["label"]+". "+first.get("camera",""))
    if report["result"]!="match" and not (report.get("category")=="composition" and report.get("axis")=="camera"):
        return
    if report["result"]=="match":
        report["detail_review"]={k:report[k] for k in ("result","category","observation","subject","expected")}
    report.update(category="composition",subject="frame",axis="camera",region=row["label"],expected=row["expected"],
                  observation=row["observation"],result=row["result"],correction=correction,
                  visibility="visible" if correction else "obscured")
    if correction:
        report["precision_reframe"]=m["crop"]


def reframe(report):
    if (not report.get("precision_reframe") or report.get("decision") or report.get("result")!="discrepancy"
            or report.get("category")!="composition" or report.get("axis")!="camera"
            or (report.get("detail_review") or {}).get("result")!="match"):
        return None
    for r in report.get("composition",[]):
        if r["axis"]!="camera" and r["result"]!="match":
            return None
    for r in (report.get("creative") or {}).get("rows",[]):
        if r["axis"]!="composition" and r["result"]!="match":
            return None
    if any(r.get("result")!="match" for r in report.get("anatomy",[])):
        return None
    if any(report.get(k) and report[k].get("result")!="match" for k in ("reported_issue","hand_check")):
        return None
    return dict(method="edit",item="frame",name="Portrait framing",category="camera",
                detail=False,change=report["correction"],crop=report["precision_reframe"])


def graph(name,prefix,width,height,crop):
    """Native ComfyUI geometry only. Never redraw the character or modify the source."""
    import math
    if (not isinstance(crop,list) or len(crop)!=3 or
            not all(type(v) in (float,int) and math.isfinite(v) for v in crop)):
        raise ValueError("Invalid measured crop.")
    x,y,span=crop
    if not (.5<=span<=.94 and min(x,y)>=0 and max(x,y)+span<=1.000001 and min(width,height)>=128):
        raise ValueError("Check the measured crop and resolution.")
    w,h=round(width*span),round(height*span)
    return dict(source=dict(class_type="LoadImage",inputs=dict(image=name)),
                crop=dict(class_type="ImageCrop",inputs=dict(image=["source",0],width=w,height=h,
                          x=min(width-w,round(x*width)),y=min(height-h,round(y*height)))),
                resize=dict(class_type="ImageScale",inputs=dict(image=["crop",0],upscale_method="lanczos",
                            width=width,height=height,crop="disabled")),
                save=dict(class_type="SaveImage",inputs=dict(images=["resize",0],filename_prefix=prefix)))
