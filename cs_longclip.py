"""Long Clip mode: one continuous video chained from first/last-frame clips.

Chain rule: segment 1 starts on keyframe K0; segment N starts on the ACTUAL last frame
extracted from segment N-1's generated clip, and ends on the planned keyframe K(N).
All functions here are zero-cost; queueing happens only in cs_server after a confirm.
"""
import math
import os
import re

try:
    from . import cs_core as core
except ImportError:  # standalone use / tests
    import cs_core as core


def _lc(project):
    return project.setdefault("long_clip", {})


def split_script(text):
    """Script text -> list of beats (scene index, sentence)."""
    beats = []
    for si, para in enumerate([p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()], 1):
        for sent in re.split(r"(?<=[.!?])\s+", para):
            if sent.strip():
                beats.append((si, sent.strip()))
    return beats


def shots_from_script(project, text, target_s, model_id=None, location=None, cast=None):
    """Make planned shots from a script so their lengths fit target_s and the model limits."""
    m = core.get_model(project, model_id)
    mn, mx = float(m.get("min_shot_s") or 1), float(m.get("max_shot_s") or 60)
    beats = split_script(text)
    if not beats:
        raise ValueError("empty script")
    n = max(1, min(len(beats), int(target_s // mn)))
    n = max(n, math.ceil(target_s / mx))
    per = target_s / n
    groups = [[] for _ in range(n)]
    for i, b in enumerate(beats):
        groups[min(n - 1, int(i * n / len(beats)))].append(b)
    shots = []
    base = len(project.get("shots", []))
    for i, g in enumerate(groups):
        if not g:
            continue
        shots.append({"id": f"LS{base + i + 1:02d}", "scene": g[0][0], "order": base + i + 1, "title": g[0][1][:50],
                      "length_s": round(per, 2), "location": location or "", "standpoint": "", "cast": cast or [],
                      "action": " ".join(x[1] for x in g), "camera_move": "locked camera", "purpose": "",
                      "cut": "continues", "start_frame": "", "end_frame": "", "status": "planned (from script)",
                      "takes": [], "approved_take": None, "seed": 1, "negatives": [], "prompt_notes": []})
    return shots


def plan_chain(project, target_s, model_id=None, quality="draft", shot_ids=None):
    """Fit the chosen shots to target_s as chain segments within model min/max."""
    m = core.get_model(project, model_id)
    if not m.get("end_frame") or not m.get("start_frame"):
        raise ValueError(f"{m['id']} cannot take first+last frames; choose a first/last-frame model")
    mn, mx = float(m.get("min_shot_s") or 1), float(m.get("max_shot_s") or 60)
    shots = [s for s in core.ordered_shots(project) if (not shot_ids or s["id"] in shot_ids) and s.get("generate", True)]
    if not shots:
        raise ValueError("no shots to chain")
    total = sum(float(s.get("length_s", 0) or 0) for s in shots) or len(shots)
    scale = target_s / total
    segs = []
    for s in shots:
        L = float(s.get("length_s", 0) or total / len(shots)) * scale
        parts = max(1, math.ceil(L / mx - 1e-9))
        for k in range(parts):
            segs.append({"shot": s["id"], "part": k + 1, "parts": parts, "length_s": L / parts})
    # enforce minimum: merge too-short segments of the same shot or lift them to min
    for sg in segs:
        sg["length_s"] = round(min(mx, max(mn, sg["length_s"])), 3)
    fps = m.get("fps", 24)
    out, kf = [], []
    for i, sg in enumerate(segs):
        frames = core.snap_frames(sg["length_s"], fps, m.get("frame_grid"))
        sg.update({"id": f"C{i + 1:02d}", "frames": frames, "gen_s": round(frames / fps, 3), "status": "planned",
                   "first_frame_used": None, "take": None, "last_frame": None, "check": None, "prompt_override": "",
                   "seed": core.get_shot(project, sg["shot"]).get("seed", 1)})
        out.append(sg)
    for i in range(len(out) + 1):
        shot = core.get_shot(project, out[min(i, len(out) - 1)]["shot"])
        kf.append({"id": f"K{i}", "at_segment": i, "shot": shot["id"], "image": "", "notes": [], "status": "missing",
                   "card": ""})
    # seed keyframes from existing shot frames where they line up
    for i, sg in enumerate(out):
        s = core.get_shot(project, sg["shot"])
        if sg["part"] == 1 and s.get("start_frame") and not kf[i]["image"]:
            kf[i]["image"] = s["start_frame"]; kf[i]["status"] = "from shot start frame"
        if sg["part"] == sg["parts"] and s.get("end_frame") and not kf[i + 1]["image"]:
            kf[i + 1]["image"] = s["end_frame"]; kf[i + 1]["status"] = "from shot end frame"
    lc = _lc(project)
    lc.update({"target_s": target_s, "model": m["id"], "quality": quality, "segments": out, "keyframes": kf,
               "mode": lc.get("mode", "step"), "batch": {"active": False}, "colour_match": lc.get("colour_match", True),
               "drop_boundary_frame": True, "stop_on": lc.get("stop_on", "fail")})
    for k in kf:
        k["card"] = keyframe_card(project, k["id"])
    total_gen = sum(s["gen_s"] for s in out)
    planned = sum(s["length_s"] for s in out)
    core.log_event(project, f"long clip planned: {len(out)} segments, {planned:.1f}s planned / {total_gen:.1f}s generated for target {target_s}s")
    return lc


def keyframe_card(project, kid):
    """Image prompt + refs for one boundary keyframe, built only from locked sources."""
    lc = _lc(project)
    k = next(x for x in lc["keyframes"] if x["id"] == kid)
    s = core.get_shot(project, k["shot"])
    loc = core.get_location(project, s["location"]) if s.get("location") else None
    sp = (loc or {}).get("standpoints", {}).get(s.get("standpoint") or "", {})
    lines, refs = [], []
    if sp.get("set_frame"):
        refs.append(("set frame (image to edit)", sp["set_frame"]))
    elif loc and loc.get("master_plate"):
        refs.append(("location master plate", loc["master_plate"]))
    lines.append("Edit the attached set frame. Keep the place, camera, light and every background detail exactly as they are; only add or pose the characters below.")
    if project.get("style_line"):
        lines.append(project["style_line"])
    if loc:
        lines.append((sp.get("fixed_description") or loc.get("fixed_description", "")).strip())
    for c in s.get("cast", []):
        cid = c["id"] if isinstance(c, dict) else c
        card = core.get_cast(project, cid)
        pos = c.get("position", "") if isinstance(c, dict) else ""
        lines.append(f"{card.get('name')}: {card.get('identity_line')}" + (f" Position: {pos}." if pos else ""))
        r = (card.get("refs") or {})
        ref = r.get("sheet") or r.get("front") or r.get("three_quarter")
        if ref:
            refs.append((f"{cid} sheet", ref))
    when = "start" if k["at_segment"] == 0 else f"moment between segment {k['at_segment']} and {k['at_segment'] + 1}"
    lines.append(f"This keyframe is the {when} of shot {s['id']}: {s.get('action', '').strip()[:400]}")
    if s.get("light_as_seen") or (loc or {}).get("light_line"):
        lines.append("Light: " + (s.get("light_as_seen") or loc.get("light_line")))
    if sp.get("xy") and loc:
        try:
            cp = core.camera_plan(project, loc["id"], tuple(sp["xy"]), float(sp.get("heading_deg", 0)), float(sp.get("hfov_deg", 54)))
            lines.append("In frame left to right: " + ", ".join(f"{r['name']}" for r in cp["in_frame"]) + ".")
        except Exception:
            pass
    for n in k.get("notes", []):
        lines.append("Edit note: " + n)
    if loc and loc.get("never_changes"):
        lines.append("Never: " + ", ".join(loc["never_changes"]) + ".")
    return {"prompt": "\n".join(l for l in lines if l), "refs": refs,
            "cost": "image edit: Flow (read the credit number in Flow) / box agent image tool / local - confirm before running",
            "method": "EDIT the set frame (never a fresh image); then run Background Restore against the set frame"}


def segment_inputs(project, idx):
    """First/last frame for segment idx following the chain rule."""
    lc = _lc(project)
    segs, kf = lc["segments"], lc["keyframes"]
    sg = segs[idx]
    if idx == 0:
        first, why = kf[0]["image"], "keyframe K0"
    else:
        prev = segs[idx - 1]
        first = prev.get("last_frame")
        why = f"actual last frame of {prev['id']}" if first else f"WAITING: {prev['id']} has no generated clip yet"
    last = kf[idx + 1]["image"]
    return {"segment": sg, "first": first, "first_source": why, "last": last, "last_source": f"planned keyframe {kf[idx + 1]['id']}"}


def segment_card(project, idx, quality=None):
    lc = _lc(project)
    si = segment_inputs(project, idx)
    sg = si["segment"]
    m = core.get_model(project, lc.get("model"))
    q = quality or lc.get("quality", "draft")
    b = core.build_prompt(project, sg["shot"], m["id"], q)
    prompt = sg.get("prompt_override") or b["positive"]
    if sg["parts"] > 1:
        prompt += f"\nThis is part {sg['part']} of {sg['parts']} of one continuous shot; motion continues smoothly from the first frame."
    prof = project["settings"]["quality_profiles"].get(q, {})
    est = (m.get("est_minutes") or {}).get(q)
    ready = bool(si["first"]) and bool(si["last"])
    warn = []
    tested = (m.get("tested_frames") or {}).get(q)
    if tested and sg["frames"] > tested:
        warn.append(f"{sg['frames']} frames > tested {tested}: memory risk")
    card = "\n".join([
        f"=== LONG CLIP {sg['id']} (shot {sg['shot']} part {sg['part']}/{sg['parts']}) - nothing queued ===",
        f"Model: {m['label']} | {q} {prof.get('width')}x{prof.get('height')} steps {prof.get('steps')} lora {prof.get('lora_strength')}",
        f"Length: {sg['length_s']}s slot -> {sg['frames']} frames ({sg['gen_s']}s generated) | seed {sg.get('seed', 1)}",
        f"First frame: {si['first'] or '-'}  <- {si['first_source']}",
        f"Last frame:  {si['last'] or '-'}  <- {si['last_source']}",
        f"Cost: {m.get('cost_per_run')} {m.get('cost_unit')}" + (f", ~{est} min" if est else ""),
        *("WARN " + w for w in warn),
        "" if ready else "NOT READY: needs both frames",
        "--- PROMPT ---", prompt])
    return {"card": card, "prompt": prompt, "first": si["first"], "last": si["last"], "ready": ready, "frames": sg["frames"],
            "profile": prof, "model": m, "quality": q, "seed": sg.get("seed", 1), "est_min": est}


def batch_estimate(project, quality=None):
    lc = _lc(project)
    m = core.get_model(project, lc.get("model"))
    q = quality or lc.get("quality", "draft")
    todo = [s for s in lc["segments"] if s["status"] not in ("approved",)]
    est = (m.get("est_minutes") or {}).get(q) or 0
    cost = m.get("cost_per_run")
    missing = [k["id"] for k in lc["keyframes"] if not k.get("image")]
    return {"segments": len(todo), "minutes": est * len(todo), "cost": (cost or 0) * len(todo) if cost is not None else None,
            "cost_unit": m.get("cost_unit"), "missing_keyframes": missing, "quality": q}


def register_clip(project, idx, clip_path, out_dir):
    """A segment's clip exists: store it and extract its ACTUAL last frame (zero cost)."""
    lc = _lc(project)
    sg = lc["segments"][idx]
    ap = core.resolve_path(clip_path, project)
    lf = os.path.join(out_dir, f"{sg['id']}_last_frame.png")
    _, info = core.extract_frame(ap, -1, lf, project)
    sg["take"] = clip_path
    sg["last_frame_abs"] = lf
    sg["status"] = "made"
    sg["clip_info"] = {"frames": info["frames"], "duration": round(info["duration"], 3), "w": info["width"], "h": info["height"]}
    return sg, lf


def check_segment(project, idx, out_dir):
    """Clip Check for a chain segment: first vs the frame it started from, last vs planned keyframe."""
    lc = _lc(project)
    sg = lc["segments"][idx]
    si = segment_inputs(project, idx)
    fake = {"id": sg["id"], "location": core.get_shot(project, sg["shot"]).get("location"), "start_frame": sg.get("first_frame_used") or si["first"],
            "end_frame": si["last"], "length_s": sg["gen_s"] - 1e-3, "scene": 0, "order": 0, "takes": []}
    p2 = dict(project)
    p2["shots"] = [fake]
    rep, sheet = core.clip_check(p2, sg["id"], sg["take"], None, None, out_dir)
    sg["check"] = {"verdict": rep["verdict"], "sheet": rep.get("sheet"),
                   "key": {i["item"]: i["value"] for i in rep["items"] if i["value"] is not None}, "fixes": rep["fix_suggestions"]}
    sg["status"] = "checked: " + rep["verdict"]
    return rep


def chain_items(project, colour_match=True):
    """Assemble list for the whole chain: drop duplicated boundary frame, optional colour match."""
    lc = _lc(project)
    items = []
    prev_last = None
    for i, sg in enumerate(lc["segments"]):
        if not sg.get("take"):
            break
        ap = core.resolve_path(sg["take"], project)
        info = core.probe_video(ap, project)
        fps = info["fps"] or 24
        trim_in = (1.0 / fps) if (i > 0 and lc.get("drop_boundary_frame", True)) else 0.0
        extra = max(0.0, info["duration"] - sg["length_s"] - trim_in)
        it = {"path": sg["take"], "trim_in_s": round(trim_in, 4), "trim_out_s": round(extra, 4) if lc.get("trim_to_slot") else 0.0,
              "label": f"{i + 1:02d}_{sg['id']}_{sg['shot']}", "segment": sg["id"]}
        if colour_match and prev_last is not None:
            first = core.read_frames(ap, [1 if trim_in else 0], project)[0]
            f = list(first.values())[0]
            it["colour"] = core.colour_match_params(prev_last, f)
        prev_last = core.read_frames(ap, [-1], project)[0][-1]
        items.append(it)
    return items


# ---------------------------------------------------------------- run state: written by the server only
# What a run writes on a segment. The app edits prompts, keyframes and the plan; it never sends these back as truth.
RUNTIME_KEYS = ("status", "prompt_id", "take", "last_frame", "check", "first_frame_used", "last_frame_target",
                "prompt_sent", "queued_at")


def queue_block(lc, idx=None):
    """Why a segment may not be queued right now ('' = it may). One H3 run of the chain at a time: a second
    request while a segment is queued (two tabs, the watcher and the app together) is refused, never doubled."""
    for sg in (lc or {}).get("segments", []) or []:
        if sg.get("status") == "queued":
            return f"{sg.get('id')} is already queued. Wait for it to finish, then queue again."
    return ""


def guard_save(new, old):
    """Project save rule: the chain's run state (segment status, prompt ids, takes, checks, the batch flag) and each
    shot's takes come from the file on disk, not from the browser's copy. An old browser copy saved over a running
    batch would otherwise rewind the chain and let the watcher queue a clip again. Returns notes of what was kept."""
    notes = []
    if not isinstance(old, dict):
        return notes
    olc = old.get("long_clip") or {}
    osegs = [s for s in olc.get("segments", []) or [] if isinstance(s, dict)]
    if osegs:
        nlc = new.get("long_clip")
        if not isinstance(nlc, dict):
            new["long_clip"] = nlc = {}
        nsegs = {s.get("id"): s for s in nlc.get("segments", []) or [] if isinstance(s, dict)}
        gone = [s.get("id") for s in osegs if s.get("id") not in nsegs and s.get("status") == "queued"]
        if gone or not nsegs:
            if nlc.get("segments") != olc.get("segments"):
                notes.append("kept the Long Clip chain from disk" + (f" ({', '.join(map(str, gone))} is rendering)" if gone else ""))
            nlc["segments"] = olc.get("segments")
            if "keyframes" in olc:
                nlc["keyframes"] = olc["keyframes"]
        else:
            changed = []
            for o in osegs:
                n = nsegs.get(o.get("id"))
                if n is None:
                    continue
                for k in RUNTIME_KEYS:
                    if n.get(k) != o.get(k):
                        if k in o:
                            n[k] = o[k]
                        else:
                            n.pop(k, None)
                        if o.get("id") not in changed:
                            changed.append(o.get("id"))
            if changed:
                notes.append("kept the run state of " + ", ".join(map(str, changed)) + " from disk (changed only by the Long Clip routes)")
        if nlc.get("batch") != olc.get("batch"):
            if "batch" in olc:
                nlc["batch"] = olc["batch"]
            else:
                nlc.pop("batch", None)
            notes.append("kept the batch state from disk (start and stop it with the Long Clip buttons)")
    oshots = {s.get("id"): s for s in old.get("shots", []) or [] if isinstance(s, dict)}
    kept = []
    for s in new.get("shots", []) or []:
        o = oshots.get(s.get("id")) if isinstance(s, dict) else None
        if o is None:
            continue
        for k in ("takes", "approved_take"):
            if k in o and s.get(k) != o.get(k):
                s[k] = o[k]
                if s.get("id") not in kept:
                    kept.append(s.get("id"))
    if kept:
        notes.append("kept the takes of " + ", ".join(map(str, kept)) + " from disk (changed only by the take routes)")
    return notes
