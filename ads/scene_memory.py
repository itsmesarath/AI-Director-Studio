"""Persistent 3D evidence. Each approved plate has its own relative coordinate system."""
from pathlib import Path
import re
import time

from . import project as P, sequence as SQ, visual_refs as VR, still_review as R
from . import automatic_review as AR, continuity_review as MR, vision26 as V, lint as LN

FORMAT="location-1"
FEATURES=("streetlamp","drain grate","tree","door","window","puddle","brick wall","gate",
          "building","bridge","bench","stairs","fence","table","chair","sofa","rock","tower","path")


def path(root,p,kind,token):
    base=Path(P.folder(root,p["name"])).resolve()
    folder=base/"scene_memory"/kind
    if not folder.resolve().is_relative_to(base):
        raise ValueError("Check the project memory folder.")
    return folder/(SQ.digest([FORMAT,p["created"],token])+".json")


def read(file):
    row=AR._read(file)
    data=row.get("data")
    if isinstance(data,dict) and SQ.digest(data)==row.get("sha256"):
        return data


def write(file,data):
    AR._write(file,dict(sha256=SQ.digest(data),data=data))


def place(p,sid):
    uses=p["shots"][sid].get("uses",[])
    ids={u["item"] for u in uses if u.get("role")=="place" and u["item"] in p["library"]}
    if len(ids)!=1:
        return None
    key=next(iter(ids))
    bank=p["library"][key]
    plate=SQ.approved(bank)
    if not plate:
        return None
    return dict(item=key,name=bank["name"],n=plate["n"],sha=plate["sha256"],
                description=SQ.digest(bank.get("description","")))


def binding(p,sid):
    sh=p["shots"][sid]
    v=SQ.approved(sh["still"])
    if not v or not R.valid_source(p,sid,v["sha256"]):
        return None
    cast=[]
    for u in sh.get("uses",[]):
        k=u["item"]
        bank=p["library"].get(k)
        if not bank or bank["kind"]=="place":
            continue
        cast.append(dict(id=k,name=bank["name"],kind=bank["kind"],size_cm=bank.get("size_cm"),
                         sha=(SQ.approved(bank) or {}).get("sha256"),side=(sh.get("sides") or {}).get(k)))
    return dict(id=sid,n=v["n"],sha=v["sha256"],location=place(p,sid),cast=cast,
                shot=SQ.digest([sh.get(k) for k in ("scene","uses","opens","action","cuts","facing","paths")]))


def verify(root,p,b):
    v=SQ.approved(p["shots"][b["id"]]["still"])
    return VR.verified(root,p["name"],v)


def detail_key(p,stamp,orientation):
    return [stamp,orientation,binding(p,stamp["id"]),binding(p,stamp["source"])]


def remember(root,p,card):
    match=card["match"]
    stamp=match["stamp"]
    if not match.get("scene"):
        return card
    key=detail_key(p,stamp,match["orientation"])
    if not key[2] or not key[3] or key[2]["sha"]!=stamp["sha256"] or key[2]["n"]!=stamp["n"]:
        return card
    target=path(root,p,"details",key)
    # A blocked orientation remains inspectable but never becomes a render guide.
    data=dict(key=key,card=card,when=time.time())
    write(target,data)
    write(path(root,p,"latest",stamp["id"]),dict(request=dict(source=stamp["source"],item=stamp["item"],
          query=stamp["query"],orientation=match["orientation"]),key=target.stem))
    return dict(card,remembered=True,recalled=False)


def recall(root,p,stamp,settings):
    from . import cross_shot as X
    key=detail_key(p,stamp,settings)
    if not key[2] or not key[3] or stamp["n"]!=key[2]["n"]:
        return
    row=read(path(root,p,"details",key))
    if not row or row.get("key")!=key:
        return
    card=row["card"]
    match=card["match"]
    if match["stamp"]!=stamp or match["orientation"]!=settings:
        return
    verify(root,p,key[2])
    verify(root,p,key[3])
    design=SQ.approved(p["library"][stamp["item"]])
    VR.verified(root,p["name"],design)
    for loc in (key[2]["location"],key[3]["location"]):
        if loc:
            VR.verified(root,p["name"],SQ.approved(p["library"][loc["item"]]))
    if match["geometry"].get("blocked"):
        if not card.get("blocked") or "guide" in card:
            return
    else:
        token=SQ.digest(match)
        if card.get("guide",{}).get("cross")!=token:
            return
        if not X.cache(root,p,token).exists():
            AR._write(X.cache(root,p,token),match)
    return dict(card,remembered=True,recalled=True,source_file=SQ.approved(p["shots"][stamp["source"]]["still"])["file"])


def regions(rec):
    """Median surface positions in the detail camera, never in the set frame."""
    import numpy as np
    from . import cross_shot as X, reconstruction_math as RM
    frame=rec["scene"]["frames"][1]
    z,ok=RM.unpack(frame)
    inverse=np.linalg.inv(frame["lens"])
    points=[]
    def record(label,y,x):
        i=ok[y,x]
        if i.sum()<4:
            return
        x,y=x[i],y[i]
        rays=np.column_stack([x+.5,y+.5,np.ones(len(x))])@inverse.T
        xyz=np.median(rays*z[y,x,None],axis=0)
        points.append(dict(label=label,xyz=xyz.round(5).tolist(),samples=int(i.sum())))
    g=rec["geometry"]
    if g.get("kind")=="feet":
        start=0
        for part in g["parts"]:
            group=rec["links"][start:start+part["links"]]
            start+=len(group)
            record("Actor’s "+part["side"]+" boot",*RM.pixels(frame,np.asarray(group)[:,2:4]))
    elif g.get("kind")=="torso":
        mask=X.bitmap(rec["mask"]).resize((frame["w"],frame["h"]),0)
        y,x=np.where((np.asarray(mask)>0)&ok)
        if len(y):
            keep=y<=np.percentile(y,35)
            record("Upper garment",y[keep],x[keep])
    return points


def latest(root,p,sid):
    from . import cross_shot as X
    row=read(path(root,p,"latest",sid))
    if not row:
        return
    try:
        req=row["request"]
        stamp,_=X.identity(p,sid,SQ.approved(p["shots"][sid]["still"]),req["source"],req["item"],req["query"])
        key=detail_key(p,stamp,req["orientation"])
        file=path(root,p,"details",key)
        if row.get("key")!=file.stem:
            return
        card=recall(root,p,stamp,req["orientation"])
        if card:
            rec=card["match"]
            return dict(request=req,blocked=bool(card.get("blocked")),geometry=rec["geometry"],
                        regions=regions(rec),
                        links=len(rec["links"]),measurements=rec["scene"]["measurements"],
                        summary=rec["scene"]["summary"])
    except (ValueError,KeyError,TypeError,OSError,IndexError):
        return


def guidance(root,p,sid,insert=False):
    try:
        detail=latest(root,p,sid)
        if detail:
            g=detail["geometry"]
            if detail["blocked"] and g.get("expected") in ("left","right"):
                return "Frame the actor's own "+g["expected"]+" shoulder. Keep the approved costume and the scripted camera direction."
            ratio=detail["measurements"].get("screen_left_to_right_depth")
            if ratio and .90<=ratio<=1.11:
                return "Keep both boots distinct at comparable depth and retain the wearer's proportions."
        sh=p["shots"][sid]
        loc=place(p,sid)
        if not loc or insert or LN.size_of((sh.get("cuts") or [{}])[0]) in ("CU","ECU","MCU"):
            return ""
        data=base_record(root,p,loc)
        if data:
            marks=sorted(data["landmarks"],key=lambda r:r["xyz"][2])
            names=list(dict.fromkeys(r["label"] for r in marks if r["label"] in FEATURES))
            if len(names)>=2:
                return "Preserve the location layout where visible. The approved location shows "+", ".join(names[:5])+" from nearer to farther. Keep the requested framing."
    except (KeyError,ValueError,OSError,TypeError):
        pass
    return ""


def subjects(b,view):
    # Only associate identities with explicitly staged sides, never via inferred age.
    if not view["aligned"]:
        return []
    cast=[c for c in b["cast"] if c["sha"]]
    result=[]
    people=sorted([o for o in view["objects"] if o["label"]=="person" and o["score"]>=.65],
                  key=lambda o:o["box"][0]+o["box"][2]/2)
    actors=[c for c in cast if c["kind"]=="person"]
    if len(people)==len(actors)==2 and {c["side"] for c in actors}=={"left","right"}:
        for actor,obj in zip(sorted(actors,key=lambda c:c["side"]),people):
            result.append(dict(obj,design=actor,association="staged side"))
        if all(o["design"].get("size_cm") for o in result) and all(.015<o["box"][1] and sum(o["box"][1::2])<.985 for o in result):
            small,tall=sorted(result,key=lambda o:o["design"]["size_cm"])
            expected=small["design"]["size_cm"]/tall["design"]["size_cm"]
            measured=small["extent"][1]/tall["extent"][1]
            view["proportions"]=dict(names=[o["design"]["name"] for o in (small,tall)],
                                     expected=round(expected,3),measured=round(measured,3),
                                     review=abs(measured/expected-1)>.15)
    for obj in view["objects"]:
        if obj["label"]=="person" or obj["score"]<.65:
            continue
        refs=[c for c in cast if c["kind"]=="object" and obj["label"] in c["name"].lower()]
        if len(refs)==1:
            if obj["label"]=="umbrella":
                x,y,w,h=obj["box"]
                under=[o for o in people if x<=o["box"][0]+o["box"][2]/2<=x+w and y<=o["box"][1]<=y+h*1.35]
                if under and all(abs(obj["xyz"][2]/o["xyz"][2]-1)>.45 for o in under):
                    view.setdefault("uncertain",[]).append(refs[0]["name"]+" depth conflicts with the people underneath. Position withheld.")
                    continue
            result.append(dict(obj,design=refs[0],association="prop label"))
    return result


def base_record(root,p,loc):
    row=read(path(root,p,"places",loc))
    if row and row.get("location")==loc:
        VR.verified(root,p["name"],SQ.approved(p["library"][loc["item"]]))
        return row


def view_record(root,p,b):
    if b:
        row=read(path(root,p,"views",b))
        if row and row.get("binding")==b:
            verify(root,p,b)
            return row


def build(root,p,sid,runner,refresh=False):
    from . import cross_shot as X
    loc=place(p,sid)
    if not loc:
        raise ValueError("Choose one approved Library location for this shot.")
    plate=SQ.approved(p["library"][loc["item"]])
    source=VR.verified(root,p["name"],plate)
    existing=None if refresh else base_record(root,p,loc)
    shots=P.film_order(p)
    pending=[]
    pixels=plate["width"]*plate["height"]
    if pixels>24000000:
        raise ValueError("Use a smaller approved location.")
    indices={k:i for i,k in enumerate(shots)}
    for k in sorted(shots,key=lambda k:abs(indices[k]-indices[sid])):
        if place(p,k)!=loc:
            continue
        b=binding(p,k)
        if not b or (existing and (read(path(root,p,"views",b)) or {}).get("basis")==existing["basis"]):
            continue
        v=SQ.approved(p["shots"][k]["still"])
        area=v["width"]*v["height"]
        if area>24000000 or pixels+area>90000000:
            continue
        pending.append(b)
        pixels+=area
        if len(pending)>=16:
            break
    if not pending and existing:
        return False
    model=X.depth_model()
    grounding=V.inventory()[0].get("grounding")
    if not model or not grounding:
        raise ValueError("Install Depth Anything 3 Small and Grounding DINO in Model Center.")
    text=str(p["library"][loc["item"]].get("description","")).lower().replace("street lamp","streetlamp")
    labels=[label for label in FEATURES if re.search(r"\b"+label+r"s?\b",text)][:10]
    labels=labels or ["tree","door","window","building","table","chair"]
    result=V.invoke(dict(action="location",files=[source]+[verify(root,p,b) for b in pending],
                         models=dict(da3=model,grounding=grounding),labels=labels),runner)
    memory=result.get("location")
    if not memory or len(memory["views"])!=len(pending):
        raise ValueError("The location reconstruction failed. Check local vision models.")
    MR.guard(P.load(root,p["name"]),p)
    VR.verified(root,p["name"],plate)
    for b in pending:
        verify(root,p,b)
    # A rebuilt plate invalidates registrations estimated against a different depth field.
    basis=SQ.digest(memory["plate"])
    if existing and basis!=existing["basis"]:
        raise ValueError("The location depth changed. Rebuild the location memory.")
    write(path(root,p,"places",loc),dict(location=loc,basis=basis,plate=memory["plate"],landmarks=memory["landmarks"]))
    for b,view in zip(pending,memory["views"]):
        view["objects"]=subjects(b,view)
        write(path(root,p,"views",b),dict(binding=b,basis=basis,view=view))
    return True


def overview(root,p,sid):
    loc=place(p,sid)
    if not loc:
        raise ValueError("Choose a shot with one approved Library location.")
    data=base_record(root,p,loc)
    plate=SQ.approved(p["library"][loc["item"]])
    out=dict(location=loc,plate_file=plate["file"],available=bool(data),shots=[],active=sid,
             detail=latest(root,p,sid))
    if data:
        out.update(plate=data["plate"],landmarks=data["landmarks"])
    for k in P.film_order(p):
        if place(p,k)!=loc:
            continue
        b=binding(p,k)
        if not b:
            continue
        row=view_record(root,p,b) if data else None
        view=row["view"] if row and row.get("basis")==data["basis"] else None
        entry=dict(id=k,title=p["shots"][k].get("title",""),n=b["n"],known=bool(view),
                   aligned=bool(view and view["aligned"]))
        if view:
            entry.update(stats=view.get("stats",{}),objects=view["objects"],pose=view.get("pose"))
            if k==sid:
                out.update(view=view,view_file=SQ.approved(p["shots"][k]["still"])["file"])
        out["shots"].append(entry)
    return out


def request(root,b,runner):
    p=P.load(root,b["name"])
    MR.guard(p,b)
    sid=b.get("id")
    if not isinstance(sid,str) or sid not in p["shots"]:
        raise ValueError("Choose a shot for scene memory.")
    op=b.get("op","read")
    if op=="evidence":
        from . import evidence_repair
        card=evidence_repair.suggest(root,p,sid,b.get("selection"),runner)
        MR.guard(P.load(root,p["name"]),b)
        return card
    if op in ("sequence","character","fit"):
        from . import multi_shot,character_regions,garment_fit
        engine={"sequence":multi_shot,"character":character_regions,"fit":garment_fit}[op]
        card=engine.suggest(root,p,sid,runner)
        if getattr(runner,"still_reviews",None):
            status=runner.still_reviews.status(p,sid,card["n"])
            card["review_warning"]=multi_shot.review_warning(status)
            if op=="fit":
                garment_fit.coverage(card,status)
        MR.guard(P.load(root,p["name"]),b)
        return card
    if op=="adapt":
        from . import adaptive_depth
        card=adaptive_depth.suggest(root,p,sid)
        MR.guard(P.load(root,p["name"]),b)
        return card
    if op=="regenerate":
        from . import depth_regeneration
        card=depth_regeneration.plan(root,p,sid)
        MR.guard(P.load(root,p["name"]),b)
        return card
    if op not in ("read","build","rebuild"):
        raise ValueError("Unknown scene memory action.")
    changed=op!="read" and build(root,p,sid,runner,op=="rebuild")
    result=overview(root,p,sid)
    MR.guard(P.load(root,p["name"]),b)
    return dict(result,computed=changed)
