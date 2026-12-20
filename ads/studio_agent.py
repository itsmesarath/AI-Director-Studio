"""Local chat tools. Tool arguments are resolved from the current film, never URLs or commands."""
import re
from . import project as P, still_review as R, shotruns, benchmark, links, visual_director

EDIT_TOOLS=("camera_edit","trim_clip","grade_clip","clip_gain","sound_cue")
TOOLS = (*EDIT_TOOLS,"animcode","cinematic_render","ltx_reference","blender_stage","render_3d","produce_film","work_status","pause_film","correct_issue","visual_development","art_direction","film_memory",
         "audit_links","creative_supervision","delivery_report","progress","shot_setup","check_still","check_clip",
         "improve_still","optimize_still","spatial_edit","spatial_direction","visual_refinement","generate_still","edit_still","compare_versions","open_tool")
PANELS = ("Assistant","Creative Director","Cast","Storyboard","Previsualization","Continuity",
          "Production","Render plan","Review","Match frames","Repair","Retakes","Sound Studio",
          "Film QC","Post-production","Story","Library","Cut","Camera & performance","Render queue",
          "Board","Studio","Library batch","Look and places","Settings","Model Center","Direct every shot")

GUIDE = """
For an existing film use tools to do the requested work. The server supplies results, never invent them.
Choose ltx_reference for an automatic 3D reference video, camera rehearsal and guided LTX-2.5
generation on one to four consecutive shots. The user reviews the video before sampling.
Use animcode for code-drawn animation, vector layers, keyframes, motion graphics or an AnimCode editor action.
Use approved shots, the Library and selected images. Offer the resulting plan for review before export.
For general 3D animation, Blender, Sculta prop modeling or imported GLBs use blender_stage and the shot ID.
Use blender_stage for 3D Character Studio, animated human performances, facial expression changes,
and multi-view reconstruction from approved Library people, turnaround sheets, profile and rear views. Include a shot ID.
Use single view or multi-view on request. The fit controls include shoulders, depth, jaw, nape and backpack scale.
For a cast turntable choose spin for each character with a locked full-body camera.
Use cinematic_render for H3 animation. The approved artwork supplies appearance. The selected
motion guide adds approximate timing and movement cues only. For H3 never offer 3D footage, pose images,
redrawn poses, facial overlays or frame retiming for the final film. Normal H3 clips need no guide.
Use blender_stage to plan optional movement guides and render_3d for coastal motion guides only.
Set shot and describe the requested set (coast or sandcastle), cast (landscape, crab, turtle, duo of crab and turtle,
shell or sailboat), water (calm, rolling, surge), light (daylight, sunset, blue hour), framing and camera
(track, static, push, pull, orbit) in change. This tool cannot model arbitrary characters or import images.
Use depth editing tools instead for edits of existing images. Do not select this for a style change alone.
Choose visual_development to compare alternative looks or develop concept art. Choose art_direction
to refine the film's palette, lighting or treatment. Put requested visual constraints in change.
Use film_memory to inspect continuity decisions. Use direction to direct every shot.
For explicit edits to a single shot, propose camera_edit for digital movement or a transition,
trim_clip for source in/out timing, grade_clip for changing a colour grade, clip_gain for volume,
sound_cue for adding local music, an effect or ambience. Always set shot. Never use these for advice.
Choose produce_film to make, finish or resume production of a film. Choose work_status for progress,
failures, production errors or questions about what went wrong. Choose pause_film to pause production.
When the filmmaker reports a mistake in an image, gesture or clip, even as a follow-up such as
'still wrong', choose correct_issue. Use source clip for motion or a take, still for opening images.
Use previous_target if no different shot is specified. Do not invent a target for an ambiguous request.
Choose audit_links to check references and continuity risks across a film, delivery_report to check the
export, progress for production counts, shot_setup for a shot's camera, lighting and reference plan.
check_still runs a local composition and continuity check for one opening. check_clip inspects one kept take.
Use check_still for creative supervision of one shot against its screenplay and approved look.
Use creative_supervision for a film-wide summary of checked looks, unresolved shots or missing checks.
Use optimize_still for autonomous Ideogram optimization on a single opening frame. Show the budget before rendering.
Use spatial_edit to reframe an existing still, crop into a detail or edit a selected area with Ideogram.
Use spatial_direction when asked to automatically locate a detail, prepare an edit boundary or plan spatial placement on a still. Put the user's brief correction in change.
Use visual_refinement for repeated local corrections, spatial memory and region locks. Name the editable detail first, then what must stay locked. The user confirms the boundary and limit before rendering.
compare_versions compares existing reviewed still versions. improve_still checks one image and proposes a bounded repair or rebuild, including comparing its drafts. generate_still creates a first
opening or fresh alternative. edit_still prepares a specifically requested image change, put the user's
intended edit alone in change, not operational instructions. Never select a render action for a question.
For these single-shot tools set shot to one exact shot ID. Use empty shot if unclear or multiple.
Use open_tool with panel for navigation. Keep unused panel and change empty. Give advice with answer.
Use Library batch to generate missing reference designs. Model Center manages installations.
Never claim an operation happened. A render requires the user's separate confirmation.
"""


def _target(p, message, proposed):
    explicit = set(re.findall(r"\bS\d+\b", message.upper()))
    for num in re.findall(r"\bshot\s*#?\s*(\d{1,4})\b", message, re.I):
        explicit.add("S"+num.zfill(2))
    if len(explicit)>1:
        raise ValueError("Choose one shot per image request. Include its shot number.")
    sid = next(iter(explicit),proposed)
    if not isinstance(sid,str) or sid not in P.film_order(p):
        raise ValueError("Which shot should I use? Include its shot number.")
    return sid


def _version(p, sid, message):
    nums = set(re.findall(r"\b(?:v|version\s+)([0-9]{1,6})\b", message, re.I))
    if len(nums)>1:
        raise ValueError("Choose one source version.")
    v=R.current(p,sid,int(next(iter(nums)))) if nums else R.current(p,sid)
    versions=p["shots"][sid]["still"]["versions"]
    if not nums and versions and re.search(r"\b(latest|newest|last draft)\b",message,re.I):
        v=versions[-1]
    if nums and not v:
        raise ValueError("That still version is unavailable.")
    return v


def execute(root,p,request,message,history,infer,model,runner):
    tool=request["action"]
    result=dict(model=model,created=p["created"],rev=p["rev"],action="agent",tool=tool)
    def answer(text,**extra):
        return dict(result,reply=text,**extra)
    if tool=="ltx_reference":
        from . import reference3d
        opts = reference3d.request(p,message,request.get("shot"))
        card = shotruns.clip_dry_run(root,p["name"],runner,opts["shot"],quality=opts["quality"],
                                    reference_mode=opts["reference_mode"],count=opts["count"])
        scene = card["reference_plan"]
        views = ", ".join(f"{v['id']} {v['view']} {v['move']}" for v in scene["views"])
        reply = f"Planned a {scene['subject']} on the {scene['stage']} set. {views}. "
        return answer(reply + (card["blocked"] or "Build the 3D video to review the camera moves before LTX generation."),
                      **opts, sequence_key=card["sequence_key"], blocked=card["blocked"])
    if tool=="animcode":
        from .animcode_director import propose
        return dict(result,**propose(p,message,infer,model,request.get("context")))
    if tool=="cinematic_render":
        from .motion_guide import active
        sid=_target(p,message,request.get("shot"))
        sh=p["shots"][sid]
        guide=active(sh)
        opening=next((v for v in sh["still"]["versions"] if v["n"]==sh["still"].get("approved")),None)
        look=("Approve an Ideogram still or uploaded artwork first." if P.render_only(opening) or not opening
              else "H3 animates the approved artwork.")
        motion=("Movement cues only · "+guide["cue"] if guide else
                "No motion guide selected. Use standard H3 or choose a saved guide in the clip panel.")
        return answer(f"{sid} · {look} {motion}",shot=sid,guide=(guide or {}).get("n"))
    if tool=="blender_stage":
        from . import blender_stage,character_reconstruction as CR
        sid=_target(p,message,request.get("shot"))
        designer=infer if request.get("design",True) else None
        def visual(system,user,schema,images):
            if not infer:
                raise ValueError("Choose a local vision model in Model Center first.")
            return infer(system,user,schema,images=images,ranking=True)
        return dict(result,**blender_stage.plan(root,p,sid,message,designer,model,visual=visual if CR.wants(message) else None,runner=runner))
    if tool=="render_3d":
        from . import tide_render
        sid=_target(p,message,request.get("shot"))
        return dict(result,**tide_render.plan(p,sid,message,request.get("change")))
    if tool=="creative_supervision":
        from . import creative_supervision, art_direction
        if not art_direction.approved(p):
            return dict(result,tool="art_direction",notes="",reply="Approve a current treatment in Art direction to compare openings against your chosen look.")
        return answer(creative_supervision.summary(root,p,model))
    if tool in EDIT_TOOLS:
        from . import agent_edit
        sid=_target(p,message,request.get("shot"))
        return dict(result,**agent_edit.proposal(p,sid,tool,message,infer,model))
    if tool in ("visual_development","art_direction"):
        return answer("Review the visual choices before applying them to this film.",
                      notes=str(request.get("change") or "")[:600])
    if tool=="film_memory":
        from . import film_memory
        sid=_target(p,message,request.get("shot") or film_memory.select(p,message)[0])
        return answer("Review the story and continuity decisions for "+sid+".",shot=sid,scope="shot",draft="")
    if tool=="open_tool":
        panel=request.get("panel")
        if panel not in PANELS:
            raise ValueError("Choose an existing Studio tool.")
        if panel=="Camera & performance":
            result["shot"]=_target(p,message,request.get("shot") or P.film_order(p)[0])
        return answer("Open "+panel+" for this film.",panel=panel)
    if tool=="progress":
        summary=links.summary(p)
        lines=[f"{label} · {summary[k]['done']} of {summary[k]['of']} approved" for k,label in
               (("library","Library"),("stills","Opening frames"),("clips","Clips"))]
        missing=[s for s in P.film_order(p) if links.still_needed(p,s) and not R.current(p,s)]
        if missing:
            lines.append("Missing stills · "+", ".join(missing[:20]))
        return answer("\n".join(lines),panel="Production")
    if tool=="delivery_report":
        data=benchmark.latest_scan(root,p)
        if not data:
            return answer("No current scan matches the latest export and film revision. Run Film QC to verify delivery.",panel="Film QC")
        state="Verified" if data["verified"] and data["clear"] else "Needs review"
        return answer(f"{state} · {data['frames']} frames at {p['fps']} fps · {data['frames']/p['fps']:g} s.\n"
                      f"{data['reviewed']} reviewed · {data['findings']} open findings in the saved scan.",panel="Film QC")
    if tool=="audit_links":
        from .unified import _visuals
        checks=_visuals(root,p,runner,None)
        issues=[(sid,r) for sid,c in checks.items() for r in c["risks"]]
        issues.sort(key=lambda pair:not pair[1]["stop"])
        lines=[f"Checked the planned references for {len(checks)} shots. {len(issues)} risks, "
               f"{sum(bool(r['stop']) for _,r in issues)} requiring review before rendering."]
        lines.extend(f"{sid} · {r['text'][:175]}" for sid,r in issues[:8])
        if len(issues)>8:
            lines.append(f"{len(issues)-8} more in the continuity review.")
        return answer("\n".join(lines),panel="Continuity")
    sid=_target(p,message,request.get("shot"))
    result.update(shot=sid)
    if tool=="compare_versions":
        from . import image_loop
        auto=getattr(runner,"still_reviews",None)
        if not auto or auto.reviewer()!=model:
            raise ValueError("Check the selected local reviewer.")
        versions=p["shots"][sid]["still"]["versions"]
        rows=[]
        lines=[]
        current=R.current(p,sid)
        for v in sorted(versions,key=lambda v:v is not current):
            status=auto.status(p,sid,v["n"])
            report=status.get("report")
            if not report or status["problems"] or status.get("spatial") or report.get("decision")=="repair":
                lines.append(f"v{v['n']} · Needs review")
                continue
            R.verify_inputs(root,p,R.context(p,sid,model,v["n"]))
            checks=image_loop.findings(report)
            rows.append(dict(n=v["n"],sha256=v["sha256"],checks=checks,blocked=False))
            passed=sum(x=="match" for x in checks.values())
            lines.append(f"v{v['n']} · {passed}/{len(checks)} checks match · "+report["observation"][:120])
        pick=image_loop.recommend(rows) if len(rows)>1 else None
        if not pick:
            return answer(f"{sid} needs at least two current reviews. Ask me to check a version, for example {sid} v1.\n"+"\n".join(lines[:10]))
        return answer(f"{sid} · v{pick['n']} · {pick['reason']}\n"+"\n".join(lines[:10]),
                      version=pick["n"],sha256=pick["sha256"])
    if tool=="shot_setup":
        card=shotruns.still_dry_run(root,p["name"],runner,sid)
        plan=card["plan"]
        direction=plan.get("image_direction") or {}
        lines=[sid+" · "+(card["blocked"] or (card["engine"] or {}).get("label","Opening")),
               direction.get("camera") or plan["prompt"][:420],direction.get("lighting","")]
        lines.extend(direction.get("roles") or card["names"].values())
        interaction=card["prediction"].get("interaction")
        if interaction and interaction["guidance"]:
            lines.append("Opening interaction · "+interaction["guidance"])
        lines.extend(r["text"] for r in card["prediction"]["risks"] if r["stop"])
        return answer("\n".join(filter(None,lines))[:2400])
    if tool=="check_clip":
        from .cut import kept
        take=kept(p,sid)
        if not take:
            return answer(f"{sid} has no kept take to inspect.",panel="Review")
        return visual_director.inspect(root,p,dict(shot=sid,source="clip",version=take["n"],focus="auto"),
                                       message,history,infer,model,runner)
    v=_version(p,sid,message)
    if not v and tool not in ("generate_still","optimize_still"):
        return answer(f"{sid} has no opening image to check. "+(shotruns._no_still(p,sid) or "Ask me to generate its still."))
    n=v["n"] if v else 0
    result.update(version=n,sha256=v["sha256"] if v else "")
    if tool in ("spatial_direction","spatial_edit","visual_refinement"):
        if v.get("status")=="rejected":
            return answer("Choose a non-rejected version to reframe.")
        if tool=="visual_refinement":
            from . import spatial_memory
            note=str(request.get("change") or "")[:700]
            selection=spatial_memory.requested(v,note)
            if selection:
                region=spatial_memory.LABELS[spatial_memory.recall(v)["frame"]["zones"][selection["memory"]["index"]]["role"]]
                return answer(f"{sid} · v{n} · Edit only {region.lower()}. Everything else stays locked. Review the boundary before rendering.",
                              strategy="spatial",autoGuide=False,refine=True,note=note,memoryGuide=selection)
            if re.search(r"\b(?:lock|protect|only|spatial memory)\b",note,re.I):
                return answer(f"{sid} · v{n} · Choose a saved region or draw the editable area and locks. Review the boundary before rendering.",
                              strategy="spatial",autoGuide=False,refine=True,note=note)
            return answer(f"{sid} · v{n} · Review the guide and choose a limit of 1–4 drafts. I’ll check each version and adjust the next edit inside your boundary.",
                          strategy="spatial",autoGuide=True,refine=True,note=str(request.get("change") or "")[:700])
        if tool=="spatial_direction":
            return answer(f"{sid} · v{n} · I’ll locate the detail and prepare a crop and edit boundary. Check the guide before rendering.",
                          strategy="spatial",autoGuide=True,note=str(request.get("change") or "")[:700])
        return answer(f"{sid} · v{n} · Position the crop, then outline the area Ideogram can change. Preview one draft before rendering.",strategy="spatial")
    if tool=="optimize_still":
        why=shotruns._no_still(p,sid)
        if why:
            return answer(why)
        return answer(f"{sid} · Choose a budget of 1–4 Ideogram drafts. I’ll check the opening, test one prompt correction at a time and compare the results. You decide what to approve.",strategy="optimize")
    if tool=="check_still":
        auto=getattr(runner,"still_reviews",None)
        if not auto or not auto.visual or auto.reviewer()!=model:
            raise ValueError("Local review is unavailable. Check your selected model.")
        c=R.context(p,sid,model,n)
        R.verify_inputs(root,p,c)
        task=auto.enqueue(p["name"],sid,n,force=True)
        task.result()
        status=auto.status(p,sid,n)
        if status["key"]!=c["key"]:
            raise P.Conflict("The review changed. Refresh the shot.")
        report=status.get("report")
        if not report:
            return answer(status.get("message") or "No completed review. Check local vision.")
        rows=report.get("composition",[])
        lines=[f"{sid} · v{n} · {report['result']}",report["observation"]]
        lines.extend(f"{r['label']} · {r['result']} · {r['observation']}" for r in rows if r["result"]!="match")
        if rows:
            lines.append(f"{sum(r['result']=='match' for r in rows)} of {len(rows)} composition checks match.")
        framing=next((r["portrait"] for r in rows if r.get("portrait")),None)
        if framing and not any(framing["label"] in line for line in lines):
            lines.append(framing["label"])
        if report.get("precision_reframe") and not report.get("decision"):
            lines.append(f"Ask me to improve framing for {sid} v{n} to review the available draft options.")
        if report.get("creative"):
            look=report["creative"]
            lines.append("Creative supervision · "+look["name"])
            lines.extend(f"{r['label']} · {r['result']} · {r['observation']}" for r in look["rows"])
        lines.extend(status["problems"])
        if report.get("correction"):
            lines.append("Suggested change · "+report["correction"])
        return answer("\n".join(lines),review=True)
    if tool=="edit_still":
        text=request.get("change")
        if not isinstance(text,str) or not text.strip() or len(text)>1200:
            raise ValueError("Describe one specific image change.")
        return answer(f"{sid} · v{n} · Proposed edit\n"+text.strip(),change=text.strip())
    if tool not in ("generate_still","improve_still"):
        raise ValueError("Unknown Studio tool.")
    mode="generate" if tool=="generate_still" else "smart"
    if mode=="generate" and shotruns._no_still(p,sid):
        return answer(shotruns._no_still(p,sid))
    step=("Generate a fresh Ideogram opening and check it" if mode=="generate" else
          "Check the opening and choose a targeted edit or a fresh render for a clear defect")
    return answer(f"{sid}"+(f" · v{n}" if n else "")+f" · {step}. Choose the draft limit before starting. "
                  "Existing approvals stay in place.",strategy=mode)
