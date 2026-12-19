"""Ideogram 4.6 reference-based opening frames, built after the final slot order is known."""
import json
import re

from . import compile as CP, craft, hand_review, lint, project as P, sequence, sizes


def _entry(kind, desc):
    return {"type": kind, "desc": desc}


def _line(*parts):
    return " ".join(dict.fromkeys(" ".join(str(x).split()).rstrip(" .") + "." for x in parts if x and str(x).strip(" .")))


def _camera(p, cut, plan, style):
    size = "ECU" if plan.get("insert") else lint.size_of(cut)
    framing = CP.SIZE_PHRASE.get(size, "a single full-bleed shot")
    locked = any(w in (CP.ANGLE_KEPT, CP.ANGLE_KEPT_REVERED) for w in plan.get("warnings", []))
    angle = "standing height matching image 1" if locked else CP.angle_of(cut) or "eye level"
    look = str(cut.get("look") or "").strip()
    cues = " ".join([style, look, angle, str(cut.get("framing") or "")])
    lens = ""
    if not re.search(r"\b(?:lens|focus|bokeh|blur|depth of field)\b|\d\s*mm\b|\bf/\d", cues, re.I):
        if plan.get("insert"):
            lens = "Keep the visible detail sharp and the background soft"
        elif craft.drawn_text(style) or not re.search(r"photo|live[ -]action|cinema film", style, re.I):
            lens = craft.lens_sentence(size, False)
        else:
            lens = craft.lens_sentence(size, True)
    return _line(f"Frame {framing}, {angle}", look, lens)


def _lighting(p, scene, cut, plan, opening):
    light = scene.get("light") or ""
    words = (p.get("text", {}).get("lights") or {}).get(light) or light.replace("_"," ").lower()
    # Respect a specifically directed source rather than assigning a second key.
    look = cut.get("look") or ""
    if re.search(r"\b(?:lit by|light from|key light|backlit|backlight|side light|silhouette|candlelit)\b", look, re.I):
        words = "Follow the shot's specified light source"
    elif not words:
        words = "Match the existing scene light" if plan.get("blocking") else "Use one coherent light source motivated by the setting"
    elif words.strip(" .").lower() in ("day", "clear daylight with soft shadows"):
        if re.search(r"\b(rain|rains|raining|downpour|drizzle|rainy)\b", opening+" "+str(scene.get("intent") or ""), re.I):
            words = "Diffuse daylight through rain clouds, soft shadow edges and muted reflections on wet surfaces"
        elif words.lower()=="day":
            words = "Natural daylight, broad soft highlights and gradual shadow falloff"
    falls = ("Match highlights and occlusion at overlapping edges" if plan.get("insert") else
             "Light all subjects from the same direction with consistent shadow softness and contact shadows at touching surfaces")
    return _line(words, scene.get("colour_note"), falls)


def _roles(p, plan):
    roles = []
    for n, slot in enumerate(sequence.slots(plan), 1):
        kind = "object_reference:object_same"
        if "composite" in slot or "layout" in slot:
            role = "composition guide only. Preserve positions, depth and scale. Resolve pasted edges into one finished scene"
            kind = "background_reference"
        elif "anchor" in slot:
            role = "scene continuity only. Preserve wardrobe, materials and light, using the new framing"
            kind = "style_reference"
        else:
            it = p["library"][slot["item"]]
            role = it["name"]
            if it["kind"] == "person":
                kind = "character_reference:character_same"
                role += " · age, build, skin tone and costume"
                if slot.get("identity_view"):
                    role += ", approved "+slot["identity_view"]+" reference for this person only. Preserve the opening action and framing"
            elif it["kind"] == "place":
                role += " · location geometry, colour and materials"
                kind = "background_reference"
            else:
                role += " · construction and materials in the requested opening state"
            if slot.get("detail"):
                role += ", " + slot["detail"].replace("_", " ") + " detail"
            if slot.get("owner_of"):
                role += f", owner of the detail in image {slot['owner_of']}"
            if slot.get("box"):
                role += ", preserve the marked position and size"
        roles.append(_entry(kind, f"Image {n} supplies {role}."))
    return roles


def _carried_umbrella(opening):
    return (re.search(r"\b(?:umbrella|parasol)\b", opening, re.I) and
            re.search(r"\b(?:closed|furled|folded)\b", opening, re.I) and
            re.search(r"\b(?:holding|holds?|hand|grip)\b", opening, re.I) and
            not re.search(r"\b(?:upside down|handle down|handle at the bottom|horizontal|by (?:its |the )?(?:strap|tip|canopy|shaft))\b", opening, re.I))


def carried_state(opening,name,state):
    """Keep the geometry of a carried prop consistent with the image direction."""
    if _carried_umbrella(opening) and re.search(r"\b(?:umbrella|parasol)\b",name,re.I):
        state=re.sub(r"\bat the bottom above (?:the |its )?", "beside the ",state,flags=re.I)
        return "Carried closed by the handle at the top, metal tip down. "+state
    return state


def _staging(p, sid, plan, cut, style):
    text = plan["prompt"]
    # Do not let a generic size comparison place a closed prop at waist height,
    # or superimpose an anatomical landmark on an explicit cast height ratio.
    ids = [r["item"] for r in plan["inputs"]]
    if plan.get("standing_scale") and ("standing height" in plan["standing_scale"] or "open canopy diameter" in plan["standing_scale"]):
        old = sizes.sentence(p, ids, alone=False, close=lint.size_of(cut) in CP.CLOSE_SIZES)
        if old:
            text = text.replace(old, "", 1)
    for part in (style, CP.look_words(p, cut)):
        if part:
            text = text.replace(part.strip().rstrip(".")+".", "", 1)
    for line in plan.get("reference_lines", []):
        text = text.replace(line, "", 1)
    text = re.sub(r"^One (?:widescreen )?film frame, (?:vertical 9:16|horizontal 16:9)\.\s*", "", text)
    text = re.sub(r"\bPicture (\d+)\b", r"Image \1", text)
    opening = p["shots"][sid].get("opens") or ""
    cues = []
    if hand_review.detail(p["shots"][sid], opening=True):
        cues.append("Trace each wrist to its own hand. Keep each exposed thumb distinct from the four fingers, with natural overlap")
        if re.search(r"\b(?:at (?:her|his) side|apart|before touching|not yet touching)\b", opening, re.I):
            cues.append("Show a visible gap between the separate hands at this first instant")
    if _carried_umbrella(opening):
        cues.append("The holding fingers curl firmly around the single curved handle at the TOP of the closed umbrella. Below the fist, the wrapped fabric tapers down to a single pointed metal tip")
    return _line(text, plan.get("standing_scale"), *cues)


def build(p, sid, plan):
    """Return UI facts and the exact compact UTF-8 string to pass straight to CLIP."""
    sh = p["shots"][sid]
    cut = (sh.get("cuts") or [{}])[0]
    scene = P.get_scene(p, sh["scene"])
    style = (p.get("text", {}).get("style") or "").strip()
    roles = _roles(p, plan)
    labels = [r["desc"] for r in roles]
    if not roles:
        return None
    camera = _camera(p, cut, plan, style)
    if lint.size_of(cut) in ("MCU","MS"):
        from . import precision_direction
        portrait=precision_direction.for_shot(p,sid,sequence.facts(p,sid))
        if portrait and not plan.get("insert"):
            camera=_line(camera,precision_direction.words(portrait))
    lighting = _lighting(p, scene, cut, plan, sh.get("opens") or "")
    staging = _staging(p, sid, plan, cut, style)
    if plan.get("scene_guidance"):
        staging=_line(staging,plan["scene_guidance"])
    from . import identity_review
    for cue in identity_review.shot_cues(p,sid,plan):
        staging=_line(staging,cue)
    interaction=plan.get("interaction")
    if interaction and interaction["guidance"] and plan.get("automatic"):
        # Pose changes must explicitly override the hands-down Library sheets.
        cue=interaction["guidance"]
        direction = ("Follow the bent elbows, wrists and points of contact in image 1. Paint natural hands and matching sleeves over the simple pose shapes. Use the other images for appearance only"
                     if plan.get("pose") else "Redraw the arms and hands from the reference poses")
        staging=_line(direction,cue,staging.replace(cue,""))
        if plan.get("pose"):
            staging=_line(staging,"Give each hand one thumb and four fingers with naturally hidden fingertips. Keep weight over the supporting foot")
    if plan.get("accessories"):
        from . import accessories
        staging=_line(staging,accessories.guidance(plan["accessories"]))
    changes = [_entry("background_variation", "Recompose image 1 into this opening instant. "+staging)]
    # Keep owner pairs even when reference lines override individual descriptions below.
    for index,slot in enumerate(sequence.slots(plan),1):
        pair=slot.get("owner_of") or slot.get("detail_of")
        if not pair or not 1<=pair<=len(roles):
            continue
        owner,detail=(index,pair) if slot.get("owner_of") else (pair,index)
        name=p["library"][slot["item"]]["name"]
        changes.append(_entry("background_reference",
            f"Image {detail} is a detail of {name} in image {owner}. These show the same person. "
            "Keep this person's age, limb proportions, skin, garment seams and materials. Show only the directed crop."))
    contact = ""
    # Separate identity and placement constraints from the actual change of pose or prop state.
    for line in plan.get("reference_lines", []):
        line = re.sub(r"\bPicture (\d+)\b", r"Image \1", line)
        match = re.match(r"Image (\d+)\b", line)
        if not match or not 1 <= int(match[1]) <= len(roles):
            changes.append(_entry("background_reference", line))
            continue
        role = roles[int(match[1])-1]
        if role["type"].startswith("object_reference"):
            if _carried_umbrella(sh.get("opens") or "") and re.search(r"\b(?:umbrella|parasol)\b", line, re.I):
                # The design sheet is often open, ferrule up. Its parts travel
                # with the prop when carried. Do not copy its world coordinates.
                line = re.sub(r"\bat the bottom above (?:the |its )?", "beside the ", line, flags=re.I)
                line = re.sub(r"take its shape, colours and material from it", "use only its colours and materials", line, flags=re.I)
                contact = f"Turn the umbrella from image {match[1]} handle-up, metal tip down. Carry it closed by the hook."
                line = _line(contact, line)
            changes.append(_entry("object_reference:object_modify", line))
        else:
            role["desc"] = line
    caption = dict(high_level_instruction=_line("Compose one finished opening frame from the supplied images",contact,camera),
                   content_change_instructions=changes,
                   content_that_stay_the_same=[r for r in roles if r["type"]!="style_reference"],
                   style_change_instructions=[_entry("style_transfer", _line(style, lighting))],
                   style_that_stay_the_same=[r for r in roles if r["type"]=="style_reference"])
    raw = json.dumps({"instruction_caption":caption}, ensure_ascii=False, separators=(",",":"))
    return dict(camera=camera, lighting=lighting, roles=labels, caption=raw)
