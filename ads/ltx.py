"""Native LTX-2.5 clip cards and frozen sequence jobs for AI Director Studio."""
import copy
import re
from pathlib import Path

from . import links as LK, project as P, sequence, predictive, motion_guide, visual_refs
from . import runs, ltx_graph as LG, compile as CP, budget, runlog, reference3d

SIZES = dict(EWS="extreme wide", WS="wide", MWS="medium wide", MS="medium",
             MCU="medium close", CU="close-up", ECU="extreme close-up")


def _sentence(value):
    line = " ".join(str(value or "").split())
    return line + "." if line and line[-1] not in '.!?”"' else line


def prompt(p, ids, reference=None):
    """Use LTX prose, retaining real cuts while keeping continuous moves in one take."""
    script = p.get("text", {})
    text = [_sentence(script.get("style"))]
    views = iter(reference["views"]) if reference else None
    previous_sound = ""
    for i, sid in enumerate(ids):
        sh = p["shots"][sid]
        continuous = LK.carries(p, sid) or LK.opens_on_prev(p, sid)
        opening = sh.get("opens")
        scene = P.get_scene(p, sh["scene"])
        location = scene.get("place")
        if not i or sh["scene"] != p["shots"][ids[i-1]]["scene"]:
            place = (script.get("places") or {}).get(location) or (location or "").replace("_", " ").title()
            light = (script.get("lights") or {}).get(scene.get("light"))
            text.extend(_sentence(CP._place_first(v)) for v in (place, light) if v)
        for j, cut in enumerate(sh.get("cuts") or [{"action": sh.get("action")}]):
            frame = cut.get("framing") or cut.get("size") or ""
            frame = re.sub(r"^(EWS|WS|MWS|MS|MCU|CU|ECU)\b", lambda m: SIZES[m[1]]+" shot", frame)
            if reference:
                view = next(views)
                frame = reference3d.framing(reference, view, SIZES.get(cut.get("size"),"wide"))
            duration = cut.get("end", sh["length_s"]) - cut.get("start", 0)
            timing = f" for {duration:g} seconds"
            if j or i and not continuous:
                text.append(_sentence("Cut to a " + (frame or "new view") + timing))
            elif i:
                text.append(_sentence("Without a cut, the camera continues into a " + (frame or "closer view") + timing))
            else:
                text.append(_sentence("Hold a " + (frame or "single view") + timing))
            if not j and opening and not (i and continuous):
                text.append(_sentence(opening))
            if reference and reference["subject"]=="coupe" and view["motion"]=="slide" and not view["continue_view"]:
                direction = "right to left" if reference["mirror"] else "left to right"
                text.append(f"The same coupe slides {direction} across the bend, smoke trailing from its rear tires.")
            subject = cut.get("subject")
            if subject and str(subject).lower() not in str(cut.get("action", "")).lower():
                text.append(_sentence("In view, " + str(subject)))
            for field in ("look", "camera", "action"):
                text.append(_sentence(cut.get(field)))
            for beat in cut.get("moments", []):
                at = beat["at"] - cut.get("start", 0)
                action = cut.get("action") or ""
                if (re.search(rf"\bat\s+{re.escape(f'{at:g}')}\s*s(ec(onds?)?)?\b", action, re.I)
                        or beat["action"].rstrip(".").casefold() in action.casefold()):
                    continue
                text.append(_sentence(f"About {at:g} seconds into this view, {beat['action']}"))
        guide = motion_guide.active(sh)
        if guide:
            text.append(_sentence(guide["cue"]))
        for line in sh.get("lines", []):
            speaker = line.get("speaker") or "Voice"
            speaker = p["library"].get(speaker, {}).get("name", speaker)
            voice = " off screen" if line.get("off_screen") else ""
            delivery = " " + line["delivery"] if line.get("delivery") else ""
            text.append(f'{speaker}{CP._voice_as_voice(p, speaker)} says{voice}{delivery}, “{line["text"]}”')
        for words in sh.get("narration", []) if CP.narration_in_clips(p) else []:
            text.append(f'A voice narrates, “{words}”')
        sound = sh.get("sound", "")
        if i and previous_sound and (sound == previous_sound or sh["join"] == "motion_sound"):
            text.append("The sound continues uninterrupted.")
        if sound and (not i or sound != previous_sound):
            text.append(_sentence(sound))
        if sh.get("music") and sh["music"] != "N/A":
            text.append(_sentence(sh["music"]))
        previous_sound = sound
    return " ".join(x for x in text if x)


def _count(value):
    if str(value) not in ("1", "2", "3", "4"):
        raise ValueError("Choose one to four consecutive shots for LTX-2.5.")
    return int(value)


def card(root, p, sid, runner, profiles, quality, count, seed, reference_mode=None):
    from . import shotruns as SR
    if reference_mode is not None and (not isinstance(reference_mode, str) or reference_mode not in LG.GUIDED):
        raise ValueError("Select Cinematic or Close match for 3D guidance.")
    order = P.film_order(p)
    pos = order.index(sid)
    count = _count(count)
    ids = order[pos:pos+count]
    if len(ids) != count:
        raise ValueError("The selected sequence runs past the end of the film.")
    profiles = dict(profiles)
    for k in (LG.DEFAULT, LG.HD):
        if k in profiles:
            profiles[k] = LG.size(profiles[k], p["aspect"], k == LG.HD)
    prof = profiles[quality]
    missing = prof.get("missing", [])
    errors, notes, segments, predictions = [], [], [], []
    if missing:
        errors.append("LTX-2.5 needs files in Model Center. " + ", ".join(missing))
    if p.get("fps") != LG.FPS:
        errors.append("LTX-2.5 in Studio requires a 24 fps project.")
    still = prev = None
    if LK.carries(p, sid) or LK.opens_on_prev(p, sid):
        prev = LK.prev_frame(p, sid, continuation=True)
        if not prev or prev.get("frame") is None or prev.get("source_binned"):
            errors.append("Keep the preceding take first, or start a multi-shot sequence from the preceding shot.")
        elif P.render_only(LK._kept(p,prev["shot"])):
            errors.append("Use artwork for the opening. A 3D take is a motion guide only.")
        notes.append("A separate LTX continuation uses the last visible frame only. Select both shots together for continuous motion and audio.")
    elif not reference_mode:
        still = SR._approved_still(p, sid)
        if still and (P.render_only(still) or LK.still_state(p, sid)["state"] != "approved"):
            errors.append("Approve a current opening image before using it with LTX-2.5.")
    for key in ids:
        sh = p["shots"][key]
        if LK.from_refs(p, key) or LK.opens_on_still(p, key):
            errors.append(f"{key} uses a reference bank. Choose an independent opening or use H3 Ref2VA.")
        frames = round(float(sh["length_s"]) * LG.FPS)
        if frames <= 0:
            errors.append(f"Set a positive duration for {key}.")
        segments.append(dict(id=key, frames=frames, title=sh.get("title", ""),
                             join=sh["join"], continuing=LK.carries(p, key) or LK.opens_on_prev(p, key)))
        predictions.append(predictive.report(p, key, opening=still if key == sid else None, engine=quality))
    prediction = dict(predictions[0])
    if len(ids) > 1:
        prediction["risks"] = [dict(r, text=report["id"]+" · "+r["text"])
                               for report in predictions for r in report["risks"]]
        prediction["confirm"] = any(report["confirm"] for report in predictions)
        prediction["key"] = sequence.digest([report["key"] for report in predictions])
        notes.append("One generation, split into draft takes at planned times. Review where the model actually cuts.")
    total = sum(s["frames"] for s in segments)
    frames = ((total + 7)//8)*8 + 1
    if frames > 1000:
        errors.append("This sequence exceeds the LTX audio node's 1,000-frame limit. Select fewer shots.")
    if total > 240:
        notes.append("Long sequences use more memory. Try Preview or a shorter range if the GPU runs out.")
    history = budget.runs(root)
    low = SR.low_memory_note(budget.reading(runner))
    if low:
        notes.append(low)
    scene = None
    if reference_mode:
        scale = 2 if quality == LG.HD else 1
        scene = reference3d.plan(p, segments, prof["width"]//scale, prof["height"]//scale, frames)
    text = prompt(p, ids, scene)
    if not text:
        errors.append("Describe the shot before making the clip.")
    opening = {k: still.get(k) for k in ("file", "n", "sha256")} if still else None
    if opening and not opening["sha256"]:
        errors.append("Verify or reimport the opening image before using it.")
    speakers = {line.get("speaker") or "Voice" for key in ids for line in p["shots"][key].get("lines", [])}
    if CP.narration_in_clips(p) and any(p["shots"][key].get("narration") for key in ids):
        speakers.add(CP.NARRATOR)
    guide = motion_guide.active(p["shots"][sid])
    token = sequence.digest([p["created"], segments, text, quality, prof, opening, prev, prediction["key"]])
    if reference_mode:
        if prev or LK.carries(p, sid) or LK.opens_on_prev(p, sid):
            errors.append("Include the preceding shot in the 3D sequence or choose an independent opening.")
        token = sequence.digest([token, scene, reference_mode])
        notes.append("The whole 3D video guides LTX. Opening stills are skipped. Check the motion and cuts before keeping takes.")
        prof = dict(prof, steps=len(LG.GUIDED[reference_mode].split(","))-1 + (3 if scale==2 else 0))
    return dict(quality=quality, profiles=profiles, profile=prof, engine=quality, missing_models=missing,
                minutes=budget.safe(lambda: runlog.estimate_minutes(history, "clip", quality, frames=frames)),
                memory=budget.card(runner, history, quality, prof["width"], prof["height"], "clip"),
                rev=p["rev"], created=p["created"],
                sequence_key=token, segments=segments, available=order[pos:pos+4],
                reference_plan=scene, reference_mode=reference_mode,
                clip_from="reference_3d" if scene else "previous" if prev else "still" if still else "text", still=opening,
                open_prev=prev, carry=None, refs=None, blocked=" ".join(errors), notes=notes, prediction=prediction,
                seed=seed, seed_note=runs.seed_note(seed, "take"), confirm=getattr(runner, "clip_confirm", "QUEUE"),
                motion_guide=motion_guide.summary(guide) if guide else None,
                prompt=dict(text=text, speakers={k: v for k, v in CP.speakers(p).items() if k in speakers},
                            seconds=total/LG.FPS, frames=frames, displayed=total),
                in_force=dict(source="built", text=text, built=text, sha=sequence.digest(text), typed=None, accepted=None))


def job(root, name, runner, body, d, start):
    from . import shotruns as SR
    p = P.load(root, name)
    if (p["created"], p["rev"]) != (d["created"], d["rev"]):
        raise P.Conflict("The film changed while preparing the LTX sequence.")
    sid = body["id"]
    if body.get("end_version") is not None or body.get("blender_take") is not None:
        raise ValueError("Clear the ending frame or legacy 3D take. Use Video guidance to build an LTX reference.")
    if body.get("prompt") is not None:
        raise ValueError("Reopen the LTX-2.5 card to review the video prompt.")
    if (d.get("reference_plan") or len(d["segments"]) > 1 or body.get("sequence_key") is not None or "ltx_prompt" in body) and (
            body.get("sequence_key") != d["sequence_key"]):
        raise P.Conflict("The LTX sequence changed. Reopen the clip card.")
    words = body.get("ltx_prompt", d["prompt"]["text"])
    if not isinstance(words, str) or not words.strip() or len(words) > 12000:
        raise ValueError("Use a nonempty LTX prompt of at most 12,000 characters.")
    if re.search(r"\[Shot\s+\d+\]|integrated_multimodal_description\s*:", words, re.I):
        raise ValueError("Rewrite the H3 fields as a continuous LTX prompt, naming each cut in prose.")
    rows = []
    first = None
    prev = d["open_prev"]
    if d["still"]:
        first = visual_refs.verified(root, name, d["still"])
    elif prev:
        first = SR.prev_frame_file(root, name, p, prev, into=None if start else runs._work(root, name))["path"]
    for s in d["segments"]:
        key = s["id"]
        guide = motion_guide.active(p["shots"][key])
        if guide:
            visual_refs.verified(root, name, guide)
            if guide["frames"] != s["frames"]:
                raise ValueError(f"{key} needs a motion guide at its current length.")
        inputs = LK.clip_inputs(p, key)
        inputs["ltx"] = {"opening": key == sid and bool(d["still"]), "group": [r["id"] for r in d["segments"]]}
        if not inputs["ltx"]["opening"]:
            inputs["still"] = None
        rows.append(dict(s, inputs=inputs))
    edited = words != d["prompt"]["text"]
    job = dict(target=dict(kind="clip", id=sid), engine=d["engine"], quality=d["quality"],
                seed=runs.seed_for(body), prompt=words, prompt_edited=edited,
                prompt_source="ltx" if edited else "built", prompt_form="ltx_prose",
                frames=d["prompt"]["frames"], clip_seconds=d["prompt"]["seconds"],
                width=d["profile"]["width"], height=d["profile"]["height"], profile=d["profile"],
                still=d["still"], segments=rows, made_from=rows[0]["inputs"], carry=None)
    if d.get("reference_plan"):
        ref = job["reference_3d"] = reference3d.verify(root, name, d, body)
        return job, None, {"reference_path": str(Path(P.folder(root, name)) / ref["file"])}
    return job, first, {}


def inspect_outputs(run, files, probe):
    """Comfy can report a partial history. Never assign a missing part to another shot."""
    parts = run["segments"]
    if len(files) != len(parts):
        raise ValueError("Incomplete LTX sequence. No takes imported.")
    outputs = []
    for i, (row, path) in enumerate(zip(parts, sorted(files)), 1):
        if not Path(path).is_file() or f"_part{i:02d}_" not in Path(path).name:
            raise ValueError("The LTX output order cannot be verified.")
        facts = probe(path)
        expected = dict(frames=row["frames"], width=run["width"], height=run["height"], audio=True)
        if not facts:
            raise ValueError(f"Cannot verify {row['id']}. Check ffprobe and the LTX output before importing.")
        if any(facts.get(k) != v for k, v in expected.items()):
            raise ValueError(f"{row['id']} returned unexpected frame count, dimensions or audio.")
        outputs.append((path, facts))
    return outputs


def collect(root, p, run, outputs):
    """All parts are saved together by runs._bring_in, including on a sync retry."""
    from . import shotruns as SR
    parts = run["segments"]
    takes = []
    for i, (row, (path, facts)) in enumerate(zip(parts, outputs)):
        inputs = copy.deepcopy(row["inputs"])
        if i and row["continuing"]:
            prior, prev = takes[-1], parts[i-1]
            if row["join"] == "cut":
                inputs["open_prev"] = dict(shot=prev["id"], take=prior["n"], take_sha256=prior["sha256"],
                                           frame=prev["frames"]-1)
            else:
                inputs.update(prev=prior["sha256"], prev_out=prev["frames"])
        segment = dict(run, target=dict(kind="clip", id=row["id"]), made_from=inputs,
                       frames=row["frames"], clip_seconds=row["frames"]/LG.FPS,
                       still=None if i else run.get("still"))
        take = SR.collect_clip(root, p, segment, path, None, facts=facts)
        take["provenance"]["sequence"] = dict(shots=inputs["ltx"]["group"], part=i+1,
                                              sampled_frames=run["frames"])
        takes.append(take)
    return takes[0]
