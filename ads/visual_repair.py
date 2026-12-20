"""Bounded visual repairs. Decisions are bound to an exact take, view and revision."""
import base64
import copy
import json
import os
from pathlib import Path
import re
import tempfile

from . import project as P, sequence as SQ, links, takecheck as T, cut as C
from . import visual_refs as VR, continuity_review as MR


def still_fix(service,p,sid,n,checks):
    from . import quality_loop as Q, still_review as SR
    auto=getattr(service.runner,"still_reviews",None)
    if not auto:
        return None
    status=auto.status(p,sid,n)
    framing=(status.get("report") or {}).get("precision_reframe")
    if framing or (status.get("report") or {}).get("category")=="creative":
        from . import creative_supervision, precision_direction
        report=status["report"]
        fix=precision_direction.reframe(report) if framing else creative_supervision.correction(report)
        if not fix or status.get("problems") or status.get("spatial") or any(not c.get("matches") or c.get("flags") for c in checks):
            return None
        v=SR.current(p,sid,n)
        if not v or v.get("status")!="draft" or p["shots"][sid]["still"].get("approved"):
            return None
        return dict(kind="still",source=n,sha256=v["sha256"],item="frame",change=fix["change"],
                    detail=False,reason="portrait" if framing else "creative",model=service.reviewer(),target=None,review=report["key"],
                    **({"crop":fix["crop"]} if framing else {}))
    fix,_=Q.proposal(p,sid,status)
    if not fix:
        return None
    report=status["report"]
    iid=fix["item"]
    category=fix["category"]
    expected={"costume":"wrong wardrobe","construction":"wrong prop","opening state":"wrong prop",
              "contact":"malformed hand"}.get(category)
    if not any((c.get("item")==iid or (category=="contact" and c["label"]=="hand"))
               and c.get("finding")==expected and c["matches"] for c in checks):
        return None
    v=SR.current(p,sid,n)
    return dict(kind="still",source=n,sha256=v["sha256"],item=iid,change=fix["change"],
                detail=fix["detail"],reason=category,model=service.reviewer(),
                target=dict(subject=iid,category=category,region=report["region"],
                            expected=report["expected"],source=n,review=report["key"]))


def clip_fix(p,sid,take,decision):
    """Use measurements or two specific findings. A free-text opinion alone is insufficient."""
    sh=p["shots"][sid]
    if (take.get("carry") or take.get("status")!="draft" or sh.get("kept") is not None
            or take.get("inputs")!=links.clip_inputs(p,sid)
            or (take.get("provenance") or {}).get("prompt_source")!="built"):
        return None
    candidates=[]
    for check in decision.details:
        view=check["view"]
        signals=check.get("signals",[])
        change=decision.finding[1] if decision.finding and decision.finding[0]==view else ""
        finding=check.get("finding")
        if "framing" in signals:
            reason="framing"
        elif "geometry" in signals and finding in ("broken shape","wrong prop"):
            reason="prop"
        elif "unseen grip" in signals and missing_cut(take,sh,view,decision.landings):
            reason="missing view"
        elif view in decision.hand_defects and (finding=="malformed hand" or
                check.get("digits") in ("fewer than five","more than five") or
                check.get("contact") in ("wrong grip","separated") or "contact" in signals):
            reason="hand contact"
        elif check.get("item") and check["matches"] and (change,finding) in (
                ("costume","wrong wardrobe"),("prop","wrong prop"),("prop","broken shape")):
            reason=change
        else:
            continue
        candidates.append(dict(kind="clip",source=take["n"],sha256=take["sha256"],view=view,
            start=check["frames"][0],stop=check["frames"][-1]+1,reason=reason,label=check["label"]))
    return candidates[0] if len(candidates)==1 else None


def missing_cut(take,shot,view,landings):
    frame=dict(T.asked_cuts(take,shot)).get(view)
    return frame is not None and not any(l["planned"]==frame for l in landings)


def guide(job,fix):
    """Insert a local direction in the requested camera view without editing a saved prompt."""
    if job["prompt_source"]!="built" or job.get("carry"):
        raise ValueError("Check the locked direction or carried opening before repair.")
    view=fix["view"]
    pattern=rf"\[Shot {view}\] (?:At \d\d:\d\d\.\d+, )?" if view>1 else r"\[Shot 1\] "
    hits=list(re.finditer(pattern,job["prompt"]))
    if job.get("prompt_form")=="ltx_prose":
        # Native LTX edits are prose. Keep repair text inside its requested view.
        positions=[0]+[m.end() for m in re.finditer(r"\bCut to a .+? seconds\. ",job["prompt"])]
        if not 1<=view<=len(positions):
            raise ValueError("The LTX view changed. Check this shot before repair.")
    elif len(hits)!=1:
        raise ValueError("The directed view changed. Check this shot before repair.")
    directions={
        "framing":"Hold the requested close framing and subject size throughout this view. No pullback.",
        "costume":"Keep the exact garment, fabric, colours, seams and footwear from the approved design.",
        "prop":"Preserve the prop outline, proportions, materials and attachment points through its directed motion.",
        "hand contact":"Keep the scripted grip and hand sizes. Each wrist leads to one natural hand with a thumb and four distinct fingers. Keep hidden fingers occluded.",
        "missing view":"Cut immediately to the requested hand insert. Show both wrists and the scripted grip clearly for this whole view."}
    at=positions[view-1] if job.get("prompt_form")=="ltx_prose" else hits[0].end()
    note=fix["change"] if fix["reason"]=="director note" else directions[fix["reason"]]
    job["prompt"]=job["prompt"][:at]+note+" "+job["prompt"][at:]
    job.update(prompt_source="visual_repair",visual_repair=fix)


def locate(root,p,sid,take,fix):
    """A donor must contain the actual cut, with enough frames before the next cut."""
    report=T.check(root,p["name"],sid,take["n"],categories=True)
    if not report.get("measured"):
        return None
    view=fix["view"]
    cuts=dict(T.asked_cuts(take,p["shots"][sid]))
    measured={r["planned"]:r["frame"] for r in report["landings"]}
    span=C.span(p,sid,take)
    a=span["in_f"] if view==1 else measured.get(cuts.get(view))
    b=measured.get(cuts.get(view+1),cuts.get(view+1,take["frames"]))
    if a is None or a<span["in_f"] or b-a<fix["stop"]-fix["start"]:
        return None
    return a


def splice(original,other,dest,start,stop,offset):
    """Re-encode losslessly. The original audio stays on its own timeline."""
    ff=C.find_ffmpeg()
    one,two=C.probe(original),C.probe(other)
    count=stop-start
    if (not ff or not one or not two or not 0<=start<stop<=one["frames"] or offset<0
            or offset+count>two["frames"] or any(one[k]!=two[k] for k in ("width","height"))
            or any(abs(f["seconds"]-f["frames"]/C.FPS)>.12 or f["frames"]>3600 for f in (one,two))):
        raise ValueError("Repair needs matching 24 fps footage and a complete replacement view.")
    parts=[]
    for index,a,b in [(0,0,start),(1,offset,offset+count),(0,stop,one["frames"])]:
        if b>a:
            parts.append(f"[{index}:v]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS[v{len(parts)}]")
    join="".join(f"[v{i}]" for i in range(len(parts)))+f"concat=n={len(parts)}:v=1:a=0,setpts=N/({C.FPS}*TB)[out]"
    run=C._run([ff,"-nostdin","-v","error","-xerror","-y","-i",original,"-i",other,
                "-filter_complex",";".join(parts+[join]),"-map","[out]","-map","0:a?","-c:a","copy",
                "-c:v","libx264","-preset","veryfast","-qp","0","-r",str(C.FPS),str(dest)])
    result=C.probe(str(dest)) if not run.returncode else None
    if not result or any(result[k]!=one[k] for k in ("width","height","frames","audio")):
        raise ValueError("The repaired view did not preserve the source format. No take was selected.")
    def hashes(file,a,b):
        if a==b:
            return []
        job=C._run([ff,"-nostdin","-v","error","-xerror","-i",str(file),"-an","-vf",
                   f"trim=start_frame={a}:end_frame={b}","-fps_mode","passthrough","-f","framemd5","-"])
        rows=[l.split(b",")[-1] for l in job.stdout.splitlines() if not l.startswith(b"#")]
        if job.returncode or len(rows)!=b-a:
            raise ValueError("Could not verify the repair frames.")
        return rows
    expected=hashes(original,0,start)+hashes(other,offset,offset+count)+hashes(original,stop,one["frames"])
    if hashes(dest,0,result["frames"])!=expected:
        raise ValueError("Frame verification failed. Check the pixel formats and timing of both takes.")
    if one["audio"]:
        def audio(file):
            job=C._run([ff,"-nostdin","-v","error","-i",str(file),"-map","0:a","-c:a","copy","-f","hash","-"])
            if job.returncode or not job.stdout:
                raise ValueError("Could not verify the original sound.")
            return job.stdout
        if audio(original)!=audio(dest):
            raise ValueError("Repair changed the original audio.")
    return result


def media(root,p,sid,fix):
    sh=p["shots"][sid]
    takes={t["n"]:t for t in sh["takes"]}
    original=takes.get(fix["source"])
    donor=takes.get(fix["donor"])
    if (not original or not donor or original["sha256"]!=fix["sha256"] or donor["sha256"]!=fix["donor_sha"]
            or not original.get("inputs") or original["inputs"]!=donor.get("inputs")
            or original["inputs"]!=links.clip_inputs(p,sid) or original.get("carry") or donor.get("carry")):
        raise P.Conflict("The repair sources changed. Check the original and alternate take.")
    return [VR.verified(root,p["name"],t) for t in (original,donor)]


def add(root,p,sid,fix,path,facts):
    with P.locked(root,p["name"]):
        current=P.load(root,p["name"])
        MR.guard(current,p)
        media(root,current,sid,fix)
        source=next(t for t in current["shots"][sid]["takes"] if t["n"]==fix["source"])
        provenance=dict(engine="visual_repair",visual_repair=fix,source_take=source["n"],
                        prompt=source.get("provenance",{}).get("prompt",""))
        draft=P.add_take(root,current,sid,str(path),copy.deepcopy(source["inputs"]),provenance=provenance)
        draft.update(facts)
        P.save(root,current)
        return draft["n"]


def combine(root,p,sid,fix,n):
    """After one targeted retry, keep unaffected views of the original draft."""
    donor=next(t for t in p["shots"][sid]["takes"] if t["n"]==n)
    if donor.get("status")!="draft" or donor.get("provenance",{}).get("visual_repair")!=fix:
        raise P.Conflict("The replacement take changed before assembly.")
    offset=locate(root,p,sid,donor,fix)
    if offset is None:
        return None
    spec=dict(fix,donor=n,donor_sha=donor["sha256"],offset=offset)
    paths=media(root,p,sid,spec)
    with tempfile.TemporaryDirectory(prefix="studio_join_") as folder:
        path=Path(folder)/"joined.mp4"
        facts=splice(*paths,path,fix["start"],fix["stop"],offset)
        return add(root,p,sid,spec,path,facts)


def _folder(root,p):
    return Path(P.folder(root,p["name"]))/"cache"/"visual_repair"


def offer(root,p,sid,source,checks,landings,model):
    """Only offer an alternate for a demonstrably missing cut. Never keep it automatically."""
    from .automatic_review import _write
    sh=p["shots"][sid]
    if (source.get("carry") or sh.get("kept")!=source["n"] or source.get("inputs")!=links.clip_inputs(p,sid)
            or T.words_to_say(p,sh)):
        return None
    gaps=[c for c in checks if "unseen grip" in c.get("signals",[]) and missing_cut(source,sh,c["view"],landings)]
    if len(gaps)!=1:
        return None
    c=gaps[0]
    fix=dict(id=sid,created=p["created"],rev=p["rev"],model=model,reason="missing view",view=c["view"],
             source=source["n"],sha256=source["sha256"],start=c["frames"][0],stop=c["frames"][-1]+1)
    if not 3<=fix["stop"]-fix["start"]<=C.FPS*30 or not 1<=source.get("frames",0)<=C.FPS*30:
        return None
    for t in sorted(sh["takes"],key=lambda x:(x.get("status")=="draft",x["n"]),reverse=True):
        if (t["n"]==source["n"] or t.get("carry") or t.get("inputs")!=source["inputs"] or
                t.get("status")!="draft" and t.get("reject_reason")!="camera"):
            continue
        a=locate(root,p,sid,t,fix)
        if a is None:
            continue
        plan=dict(fix,donor=t["n"],donor_sha=t["sha256"],offset=a,rejected=t.get("status")=="rejected")
        key=SQ.digest(plan)
        _write(_folder(root,p)/(key+".json"),plan)
        return dict(key=key,view=c["view"],donor=t["n"],rejected=plan["rejected"],start=fix["start"],stop=fix["stop"])
    return None


def preview(root,b,runner,visual,model,save=False):
    from . import visual_verify as VV, still_review as SR
    from .automatic_review import _read,_write
    p=P.load(root,b["name"])
    MR.guard(p,b)
    key=b.get("key")
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{64}",key):
        raise ValueError("Verify the shot before requesting a repair.")
    folder=_folder(root,p)
    plan=_read(folder/(key+".json"))
    if not plan or SQ.digest(plan)!=key or plan.get("model")!=model:
        raise P.Conflict("Recheck this view with the current reviewer.")
    MR.guard(p,plan)
    sid=plan["id"]
    source=C.kept(p,sid)
    if not source or sid!=b.get("id") or source["n"]!=plan["source"]:
        raise P.Conflict("The selected take changed.")
    if not SR.LOCK.acquire(blocking=False):
        raise ValueError("Wait for the other visual check to finish.")
    try:
        paths=media(root,p,sid,plan)
        path=folder/(key+".mp4")
        stamp=folder/(key+".checked.json")
        if save:
            record=_read(stamp)
            if (b.get("confirm")!="SAVE_DRAFT" or not record or not path.is_file()
                    or record["sha"]!=b.get("sha") or record["sha"]!=P.sha256_file(str(path))):
                raise ValueError("Review this exact preview before saving a draft.")
            n=add(root,p,sid,plan,path,record["facts"])
            return dict(n=n)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            dest=Path(temp)/"candidate.mp4"
            a,z=plan["start"],plan["stop"]
            facts=splice(*paths,dest,a,z,plan["offset"])
            sha=P.sha256_file(str(dest))
            os.replace(dest,path)
            cut=p["shots"][sid]["cuts"][plan["view"]-1]
            v=dict(source,file=path.relative_to(P.folder(root,p["name"])).as_posix(),sha256=sha)
            results=VV.verify(root,p,sid,v,runner,visual,[(a,z,cut)],first_view=plan["view"])
            if not results or results[0]["label"]!="hand":
                raise ValueError("The replacement gesture could not be checked.")
            check=results[0]
            check["view"]=plan["view"]
            thumb=Path(temp)/"preview.mp4"
            r=C._run([C.find_ffmpeg(),"-nostdin","-v","error","-i",str(path),"-an","-vf",
                f"trim=start_frame={C.span(p,sid)['in_f']}:end_frame={C.span(p,sid)['out_f']},setpts=PTS-STARTPTS,scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2",
                "-c:v","libx264","-crf","20","-movflags","+faststart",str(thumb)])
            if r.returncode or not thumb.is_file():
                raise ValueError("The preview could not be encoded.")
            MR.guard(P.load(root,p["name"]),p)
            media(root,p,sid,plan)
            if sha!=P.sha256_file(str(path)):
                raise P.Conflict("Preview changed. Check the original take.")
            _write(stamp,dict(sha=sha,facts=facts))
            return dict(sha=sha,check=check,video=base64.b64encode(thumb.read_bytes()).decode("ascii"))
    finally:
        SR.LOCK.release()

