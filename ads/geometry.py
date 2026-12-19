"""View-aware anatomical constraints for matching two stills. Coordinates are normalized."""
import re

SIDES=("left","right")
VIEWS=("front","back")


def screen(side,view):
    if view not in VIEWS or side not in SIDES:
        raise ValueError("Check the character's viewing direction first.")
    return SIDES[SIDES.index(side) ^ (view=="front")]


def kind(query):
    if re.search(r"\b(?:boots?|shoes?|sneakers?|wellies)\b",query,re.I):
        return "feet"
    if re.search(r"\b(?:shirts?|shoulders?|sleeves?|jackets?|blouses?)\b",query,re.I):
        return "torso"
    return ""


def detector_query(query):
    """Localize the pair or torso before assigning anatomical sides."""
    if kind(query)=="feet":
        text=re.sub(r"\b(left|right)\b[ -]*","",query,flags=re.I).strip()
        return re.sub(r"\b(boot|shoe|sneaker)$",r"\1s",text,flags=re.I)
    if re.fullmatch(r"(?:(?:left|right)[ -])?(?:shoulder|sleeve)",query,re.I):
        return "shirt"
    return query


def context(p,sid,source,item,query):
    what=kind(query)
    if not what:
        return {}
    def direction(k):
        shot=p["shots"][k]
        return str((shot.get("facing") or {}).get(item,""))
    shot=p["shots"][sid]
    return dict(kind=what,opening=shot.get("opens",""),action=shot.get("action",""),
                earlier=direction(source),target=direction(sid))


def options(data):
    fields=("earlier","target","side")
    if not isinstance(data,dict) or set(data)-set(fields):
        raise ValueError("Check the orientation settings.")
    result={k:data.get(k,"") for k in fields}
    if any(v and v not in (SIDES if k=="side" else VIEWS) or not isinstance(v,str) for k,v in result.items()):
        raise ValueError("Choose front or back and a valid anatomical side.")
    return result


def requested(stamp):
    info=stamp["geometry"]
    body=r"shoulder|sleeve" if info["kind"]=="torso" else r"(?:yellow |rain )*(?:boot|shoe|foot|sneaker)"
    pattern=r"\b(left|right)[ -](?:"+body+r")\b"
    result=""
    for text in (stamp["query"],info["opening"]," ".join(map(str,stamp["current"].values())),info["action"]):
        hits=set(re.findall(pattern,text or "",re.I))
        if hits:
            lower={x.lower() for x in hits}
            if len(lower)>1 or (result and result not in lower):
                raise ValueError("Check the actor’s side. The shot and matching request need one consistent side.")
            result=next(iter(lower))
    return result


def pair(regions):
    if len(regions)!=2:
        raise ValueError("Two separate boots or shoes must be visible in each shot.")
    def box(i):
        x,y,w,h=regions[i]["box"]
        return x+w/2,y+h/2,w,h
    order=sorted(range(2),key=lambda i:box(i)[0])
    x,y,w,h=box(order[0])
    u,v,a,b=box(order[1])
    if (u-x<.41*(w+a) or abs(v-y)>.4*max(h,b) or min(h,b)<.55*max(h,b)
            or min(w,a)<.42*max(w,a) or u-x>2.6*max(w,a)):
        raise ValueError("Footwear overlaps, is staggered or differs too much in scale. Select it manually.")
    return dict(zip(SIDES,order))


def footwear(stamp,settings,report):
    if not settings["earlier"] or not settings["target"]:
        raise ValueError("Confirm the view of both pairs. Choose front for visible toes or back for visible heels.")
    orders=[pair(r) for r in report["regions"]]
    need=requested(stamp)
    if need and settings["side"] and settings["side"]!=need:
        raise ValueError("The chosen foot conflicts with the requested side.")
    side=need or settings["side"]
    evidence=[]
    for part in ([side] if side else SIDES):
        src=screen(part,settings["earlier"])
        dest=screen(part,settings["target"])
        i,j=orders[0][src],orders[1][dest]
        row=next((x for x in report["candidates"] if (x["i"],x["j"])==(i,j)),None)
        if not row or row["similarity"]<.60:
            raise ValueError("The same-side footwear has insufficient support. Check both views.")
        if any(other["similarity"]>row["similarity"]+.12 for other in report["candidates"]
               if other["i"]==i or other["j"]==j):
            raise ValueError("Appearance and anatomical orientation disagree. Check the actor and view.")
        evidence.append(dict(side=part,source=src,target=dest,i=i,j=j,links=len(row["links"]),similarity=row["similarity"]))
    return dict(kind="feet",parts=evidence,summary="Confirmed views. "+" ".join(
        f"Actor’s {r['side']} foot · screen {r['source']} → {r['target']} ({r['links']} points)." for r in evidence))


def shoulder(stamp,settings,region,anchors):
    need=requested(stamp)
    if not need:
        return {}
    x,y,w,h=region.get("box",(0,0,1,1))
    # A neck or collar provides a torso axis. Reject remote faces and cropped-out anchors.
    def near(label):
        for r in anchors:
            if r["label"]!=label or r["score"]<.24:
                continue
            l,t,a,b=r["box"]
            if x-.05*w<=l+a/2<=x+1.05*w and y-.35*h<=t+b/2<=y+.35*h:
                return l+a/2
    axis=near("neck") or near("collar")
    if axis is None or abs((axis-x)/w-.5)<.22:
        return dict(kind="torso",blocked=True,summary="No single shoulder could be isolated from the neck. Use a tighter reference or plan a shoulder insert.")
    view=settings["target"]
    reason="confirmed view"
    if not view and near("face") is not None and near("collar") is not None:
        view="front"
        reason="estimated from face and collar"
    if not view:
        return dict(kind="torso",blocked=True,summary="Confirm front or back to check the shoulder. Use manual selection for a profile.")
    visible="left" if axis>x+w/2 else "right"
    actual=screen(visible,view)
    conflict=actual!=need
    note=f"{view.title()} view ({reason}). Screen {visible} suggests the actor’s {actual} shoulder. The shot calls for the {need} shoulder on screen {screen(need,view)}."
    if conflict:
        note+=" Reframe before matching the fabric."
    return dict(kind="torso",view=view,axis=round(axis,4),visible=visible,actual=actual,
                expected=need,blocked=conflict,summary=note)
