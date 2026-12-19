"""One review for performance, camera and the actual opening-frame pipeline."""
import copy
from . import project as P, emotion as E, cinematography as DP
from . import predictive as PD, sequence as SQ, visual_refs as VR


def _visuals(root,p,runner,scene):
    # Automatic blocking and anchors are render-time choices. Do not copy a temporary
    # guide into sh.blocking, which would disable automatic matching on the next run.
    checked={}
    visuals={}
    for card in PD.film_cards(root,p,runner,scene):
        sid=card["id"]
        slots=card.get("slots",[])
        risks=list(card["risks"])
        def reference(ref):
            item=ref.get("item")
            anchor=ref.get("anchor")
            record=p["shots"].get(anchor,{}).get("still",{}) if anchor else p["library"].get(item,{})
            name=("Shot "+anchor) if anchor else record.get("name",item or "Opening")
            version=next((v for v in record.get("versions",[]) if v.get("sha256") and v["sha256"]==ref.get("sha256")),None)
            file=ref.get("file") or (version or {}).get("file")
            if ref.get("sha256"):
                pair=(file,ref["sha256"])
                if pair not in checked:
                    try:
                        if not file:
                            raise ValueError("No matching version.")
                        VR.verified(root,p["name"],dict(file=file,sha256=pair[1]))
                        checked[pair]=True
                    except (ValueError,OSError):
                        checked[pair]=False
                if not checked[pair]:
                    error=dict(code="file",stop=True,text=f"Check the missing or changed reference for {name}.")
                    if error not in risks:
                        risks.append(error)
                    file=None
            detail=ref.get("detail") or ("Scene match" if anchor else "Full design" if ref.get("owner_of") else "")
            return dict(name=name,file=file,detail=detail,n=ref.get("n"),item=item,
                        cropped=bool(ref.get("detail") and card.get("engine")=="ideogram_46_dev"))
        images=[]
        for i,slot in enumerate(slots,1):
            parts=slot.get("composite")
            images.append(dict(position=i,composite=parts is not None,
                               refs=[reference(r) for r in parts] if parts is not None else [reference(slot)]))
        if card.get("blocked"):
            risks.insert(0,dict(code="engine",stop=True,text=card["blocked"]))
        guide=("Unavailable" if not images and card.get("blocked") else
               "Automatic blocking" if card.get("automatic") else "Saved blocking" if card.get("collage")
               or p["shots"][sid].get("blocking")
               else "Clip inputs" if card.get("mode")=="clip" else "Direct references")
        sh=p["shots"][sid]
        fixes=[]
        if not P.get_scene(p,sh["scene"]).get("locked") and sh.get("kept") is None:
            for task in card.get("director",{}).get("variants",[]):
                if task["action"]=="link" and (SQ.approved(sh["still"]) or sh.get("performance") or sh.get("choreography")):
                    continue
                if task["action"] in ("prepare","library","link"):
                    fixes.append(task)
        visuals[sid]=dict(guide=guide,engine=card.get("engine"),images=images,ratios=card.get("ratios",[]),fixes=fixes,
                          risks=risks,actions=card.get("director",{}).get("actions",[]),
                          automatic=bool(card.get("automatic")))
    return visuals


def _cameras(p,b,beats):
    scenes=DP._timeline(p)
    DP._validate(scenes,beats)
    scene=b.get("scene")
    for s in scenes:
        for r in s["rows"]:
            sh=p["shots"][r["id"]]
            index=str(r["index"])
            if scene is not None and scene!=s["id"]:
                r["protected"]="Outside selection"
            elif any(index in sh.get(k,{}) for k in ("performance","choreography","previz")) or sh.get("camera_fx"):
                r["protected"]="Existing direction"
    # The AI chooses a beat and a movement. Never admit generated prose to the shot.
    ideas={k:dict(cut=v["cut"],move=v["move"],focus="") for k,v in beats.items()}
    camera={}
    for s in DP._plan(scenes,"balanced",ideas):
        if scene is not None and s["id"]!=scene:
            continue
        for r in s["rows"]:
            changes={}
            if b.get("camera",True) is True and not r["protected"]:
                if r["camera"]!=r["next_camera"]:
                    changes["camera"]=r["next_camera"]
                if r["role"]=="Emphasis" and r["look"]!=r["next_look"]:
                    changes["look"]=r["next_look"]
            camera[r["id"]+"/"+str(r["index"])]=dict(role=r["role"],current=r["camera"],
                why=r["protected"] or r["why"],changes=changes)
    return camera


def _build(root,p,b,runner,chat=None,reviewer=None):
    beats={} if b.get("ai") is True else b.get("beats",{})
    plan=E.prepare(root,p,b,chat,reviewer,beats)
    cameras=_cameras(p,b,beats)
    proposed={r["key"]:r for r in plan["rows"]}
    saved={r["key"]:r for r in plan["timeline"] if isinstance(r,dict)}
    rows=[]
    timeline=[]
    projected=copy.deepcopy(p)
    for sid in P.film_order(p):
        sh=p["shots"][sid]
        if b.get("scene") is not None and sh["scene"]!=b["scene"]:
            continue
        for i,c in enumerate(sh.get("cuts",[])):
            key=sid+"/"+str(i)
            camera=cameras.get(key,{})
            changes=camera.get("changes",{})
            r=proposed.get(key)
            if r is None and changes:
                r=dict(key=key,id=sid,index=i,scene=sh["scene"],name=c.get("subject") or sh.get("title"),
                       action=c.get("action",""),play=None,gesture=None,motion="",source="Camera",
                       included=key not in b.get("skip",[]))
            if r is not None:
                if changes:
                    r["camera"]=changes
                    if r["included"]:
                        projected["shots"][sid]["cuts"][i].update(changes)
                rows.append(r)
                timeline.append(key)
            else:
                timeline.append(saved.get(key) or dict(key=key,id=sid,index=i,scene=sh["scene"],readonly=True,
                    source="Review",action=c.get("action",""),name=c.get("subject") or sh.get("title"),play=None,motion=""))
    visuals=_visuals(root,projected,runner,b.get("scene"))
    # Recheck reference integrity and engine availability when applying the review.
    return dict(plan,rows=rows,timeline=timeline,beats=beats,cameras=cameras,visuals=visuals,
                token=SQ.digest([rows,visuals]))


def preview(root,b,runner,chat,reviewer):
    p=P.load(root,b["name"])
    plan=_build(root,p,b,runner,chat,reviewer)
    E._check(P.load(root,b["name"]),b)
    return plan


def commit(root,p,b,runner):
    E._check(p,b)
    if b.get("undo") is True:
        return E.commit(p,b)
    if b.get("ai"):
        raise ValueError("Finish the local review before saving.")
    plan=_build(root,p,b,runner)
    if b.get("token")!=plan["token"]:
        raise ValueError("Direction, references or engine availability changed. Reopen Direct with AI.")
    return E.apply_plan(p,b,plan)
