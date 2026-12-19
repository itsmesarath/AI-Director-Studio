"""Live, version-specific visual references shared by direction, review and rendering."""
import os
import hashlib
import re
import tempfile

from . import project as PR, blocking as BL, lint as LN
from . import sequence as SQ, continuity as CT
from . import learning as LE


def _version(record):
    return next((v for v in record.get("versions", []) if v["n"] == record.get("approved")), None)


def _opening(sh):
    return str(sh.get("opens") or (sh.get("cuts") or [{}])[0].get("action") or "")


def _focus(sh):
    if LN.size_of((sh.get("cuts") or [{}])[0]) not in ("CU", "ECU"):
        return ""
    text = _opening(sh).lower()
    if "reflection" in text:
        return "reflection"
    if re.search(r"\b(?:boots?|shoes?|feet|ankles?|socks?)\b", text):
        return "footwear"
    if re.search(r"\b(?:shoulder|sleeve|cuff)\b", text):
        return "shoulder"
    if re.search(r"\b(?:hands?|fingers?|palm)\b", text):
        return "hands"
    return ""


def _visible(p, sid):
    sh = p["shots"][sid]
    ids = BL.frame_items(p, sid)
    return list(dict.fromkeys(ids + [u["item"] for u in sh.get("uses", [])
                                      if u.get("role") == "place" and u.get("item") in p["library"]]))


def details(it, focus):
    """The character's age and material cues, without describing irrelevant anatomy."""
    desc = (it.get("descriptions") or {}).get("FULL") or it.get("description") or ""
    parts = re.split(r"[.;]\s+", str(desc))
    keep = [s for s in parts if re.search(r"\b(?:age|years? old|skin|of about)\b", s, re.I)]
    terms = {"footwear": r"sock|shoe|boot|stocking|sandal", "shoulder": r"sleeve|shirt|coat|collar|jacket|cardigan",
             "hands": r"cuff|watch|ring|glove", "reflection": r"shirt|tie|dress|shoe"}.get(focus)
    if terms:
        keep += [s for s in parts if re.search(terms, s, re.I)]
    return ". ".join(dict.fromkeys(keep))[:500].strip(" .")


def crop_for(p, sid, iid, focus=None):
    """Resolve anatomical side per named owner. Screen position is not handedness."""
    shot, item = p["shots"][sid], p["library"][iid]
    focus = _focus(shot) if focus is None else focus
    if item["kind"] == "object" and focus == "shoulder" and re.search(r"umbrella|parasol", item["name"], re.I):
        return "canopy"
    if item["kind"] != "person" or focus not in ("shoulder", "hands", "footwear"):
        return ""
    if focus == "footwear":
        return focus
    body = "shoulder|sleeve|cuff" if focus == "shoulder" else "hand|palm|fingers?"
    text = _opening(shot)
    people = [p["library"][i]["name"] for i in _visible(p, sid) if p["library"][i]["kind"] == "person"]
    # Match the longest name first (e.g. "Young Father" before "Father").
    names = "|".join(re.escape(n) for n in sorted(filter(None, people), key=len, reverse=True))
    owner = None
    sides = set()
    if not names:
        return ""
    for token in re.finditer(rf"\b(?:(?P<name>{names})|(?P<side>left|right)[ -](?:{body}))\b", text, re.I):
        if token["name"]:
            owner = token["name"].casefold()
        elif len(people) == 1 or (owner == item["name"].casefold() and people.count(item["name"]) == 1):
            sides.add(token["side"].lower())
    # A full portrait is safer than taking another person's side or guessing.
    return focus + "_" + sides.pop() if len(sides) == 1 else ""


def connections(p):
    """Use exact library IDs. Never infer identity from a shared name or another age variant."""
    from . import links as LK
    from . import predictive as PD
    states=PD.flow(p)
    result, last, approved = {}, {}, {}
    priorities={}
    ledger = CT.in_force(p)
    prior = "continuous"
    for sid in PR.film_order(p):
        sh = p["shots"][sid]
        transition=SQ.tag(sh)
        if SQ.reset(prior,transition) or "reflection" in (prior,transition):
            last.clear()
            approved.clear()
        prior=transition
        focus = _focus(sh)
        rows = []
        excluded=LE.failed_anchors(p,sid)
        current = _version(sh["still"])
        if current and (LE.rank(p,current)<0 or LK.still_state(p, sid)["state"] != "approved"):
            current = None
        for iid in _visible(p, sid):
            item = p["library"][iid]
            v = _version(item)
            role = {"person": focus or "identity", "object": "prop", "place": "location"}.get(item["kind"], item["kind"])
            job, origin = SQ.state(p, sid, iid, ledger)
            state = " ".join(job.casefold().split()).rstrip(".")
            # A boot insert can support another boot insert, never replace the full costume.
            prop=states[sid].get(iid,{})
            state=(state,prop.get("entry",""))
            key = (iid, state, focus)
            source = approved.get(key) or approved.get((iid, state, ""))
            if prop.get("conflict"):
                source=None
            if source and (not v or source["item_sha"] != v["sha256"] or (source["id"],source["sha256"]) in excluded):
                source = None
            row = dict(id=iid, name=item["name"], role=role, kind=item["kind"], previous=last.get(iid),
                       source=source, n=v["n"] if v else None, file=v["file"] if v else None)
            row["crop"] = crop_for(p, sid, iid, focus)
            row.update(state=job, inherited_from=origin, region=SQ.region(item,row["crop"],v and v["sha256"]))
            if item["kind"] == "person" and focus:
                row["cues"] = details(item, focus)
            rows.append(row)
            last[iid] = sid
            if (not prop.get("conflict") and current and v and current.get("source")!="upload" and not (current.get("provenance") or {}).get("filename")
                    and ((current.get("inputs") or {}).get("items") or {}).get(iid)==v["sha256"]):
                priority=(sh.get("scene_master")==current["sha256"],LE.rank(p,current))
                if key in approved and p["shots"][approved[key]["id"]]["scene"]==sh["scene"] and priorities[key]>priority:
                    continue
                priorities[key]=priority
                approved[key] = {"id": sid, "n": current["n"], "file": current["file"],
                                 "sha256": current["sha256"], "item_sha": v["sha256"]}
        result[sid] = rows
    return result


def brief(p, sid):
    from .image_direction import carried_state
    rows = connections(p).get(sid, [])
    if not rows:
        return ""
    lines = ["VISUAL CONTINUITY. These are binding identities from the opening frame. Keep the same age, "
             "proportions, clothes, material and prop design. Describe who holds each carried prop and where "
             "their hand touches it. Preserve the planned crop and any deliberate state change. "
             "Never write IDs or reference numbers into the description."]
    for row in rows:
        it = p["library"][row["id"]]
        source = (row["source"] or {}).get("id")
        note = details(it, row["role"]) if it["kind"] == "person" else ""
        lines.append(" · ".join(filter(None, [row["name"], row["role"], f"match {source}" if source else "",
                                              carried_state(p["shots"][sid].get("opens") or "",row["name"],row["state"]),
                                              f"{it['size_cm']} cm" if it.get("size_cm") else "", note])))
    return "\n".join(filter(None,[*lines,SQ.describe(p,sid)]))


def match_frame(p, sid):
    """Same scene, same approved Library versions, including at least one person.
    No scene from a different age or a larger cast can supply a visual anchor."""
    from . import links as LK
    from . import predictive as PD
    order = PR.film_order(p)
    if sid not in order:
        return None
    here = p["shots"][sid]
    ids = set(_visible(p, sid))
    if not any(p["library"][i]["kind"] == "person" for i in ids):
        return None
    candidates = []
    for key in reversed(order[:order.index(sid)]):
        before = p["shots"][key]
        if SQ.reset(SQ.tag(before),SQ.tag(here)) or SQ.tag(before) in ("reflection","new sequence","time jump"):
            break
        if before["scene"] != here["scene"]:
            break
        candidates.append(key)
    if not candidates or SQ.tag(here)=="reflection":
        return None
    ledger = CT.in_force(p)
    states=PD.flow(p)
    excluded=LE.failed_anchors(p,sid)
    wins=LE.successes(p,candidates)
    def rank(key):
        sh=p["shots"][key]
        v=_version(sh["still"])
        same_size=LN.size_of((sh.get("cuts") or [{}])[0])==LN.size_of((here.get("cuts") or [{}])[0])
        return (not sh.get("scene_master"),-LE.rank(p,v),not same_size,-wins.get((key,(v or {}).get("sha256")),0))
    for key in sorted(candidates,key=rank):
        before = p["shots"][key]
        version = _version(before["still"])
        if LE.rank(p,version)<0 or (version and not before.get("scene_master") and (key,version["sha256"]) in excluded):
            continue
        if (not version or version.get("source")=="upload" or (version.get("provenance") or {}).get("filename")
                or _focus(before) or set(_visible(p, key)) != ids):
            continue
        if before.get("scene_master") and before["scene_master"]!=version["sha256"]:
            continue
        if SQ.tag(before)!=SQ.tag(here) or SQ.tag(here) in ("time jump","new sequence"):
            continue
        if any(SQ.state(p,key,i,ledger)[0].casefold()!=SQ.state(p,sid,i,ledger)[0].casefold() for i in ids):
            continue
        if not PD.compatible(states,key,sid):
            continue
        if any(pin.get("sha256")!=LK.approved_sha(p,i) for sh in (here,before)
               for i,pin in sh.get("continuity_pins",{}).items() if i in ids):
            continue
        items = (version.get("inputs") or {}).get("items") or {}
        if (all(items.get(i) and items[i] == LK.approved_sha(p, i) for i in ids)
                and LK.still_state(p, key)["state"] == "approved"):
            result=dict(id=key,n=version["n"],file=version["file"],sha256=version["sha256"],master=bool(before.get("scene_master")))
            if not result["master"]:
                priority=LE.rank(p,version)
                count=wins.get((key,version["sha256"]),0)
                if priority or count:
                    result["basis"]="preferred frame" if priority==2 else "approved edit" if priority else f"used in {count} approved shot"+("s" if count!=1 else "")
            return result
    return None


def insert(p, sid, plan):
    """Keep character references for close-ups, cropping before upload."""
    sh = p["shots"][sid]
    focus = _focus(sh)
    refs, jobs = [], []
    people=[r["item"] for r in plan["inputs"] if p["library"][r["item"]]["kind"]=="person"]
    if len(people)>1 and focus in ("reflection","footwear"):
        from . import autonomous
        owner=autonomous.footwear(p,sid,people)
        if owner:
            plan["footwear"]=owner
    for ref in plan["inputs"]:
        it = p["library"][ref["item"]]
        crop = crop_for(p, sid, ref["item"], focus)
        if crop=="footwear" and len(people)>1:
            crop=""
        if it["kind"] == "person":
            purpose = details(it, focus)
            role = f"{it['name']}, matching age, skin and costume. {purpose}"
        else:
            role = it["name"] + ", matching only the visible materials, colours and shape"
            state = SQ.state(p,sid,ref["item"])[0]
            if state:
                role += ". In this frame, " + state
        region=SQ.region(it,crop,ref["sha256"])
        refs.append(dict(ref, **({"detail": crop, "region":region} if crop else {})))
        jobs.append(f"Image {len(refs)} gives the appearance of {role.rstrip('.')}.")
    if not refs:
        raise ValueError("Approve a Library reference for this detail shot first.")
    plan.update(prompt=" ".join([plan["detail_prompt"], *jobs,
                "Reframe tightly around the described detail in the scene. Retain the subject's proportions."]),
                inputs=refs, engine="ideogram_46_dev", insert=True, reference_lines=jobs,
                warnings=["Detail framing uses approved references. Check the crop before rendering."])
    note=sh.get("continuity_intent",{}).get("direction")
    if note and note not in plan["prompt"]:
        plan["prompt"]+=" Continuity: "+note
    if plan.get("art_direction"):
        plan["prompt"]+=" "+plan["art_direction"]


def render_crop(path, detail, size, directory, region=None):
    """Crop relative to the painted silhouette, including the margin above a boot or sleeve."""
    from PIL import Image, ImageOps
    with Image.open(path) as src:
        image = ImageOps.exif_transpose(src).convert("RGB")
    if not region and detail != "canopy":
        image = BL._figure_mask(image)[0]
    zones = {"footwear": (.19, .675, .81, 1), "shoulder_left": (.46, .155, .99, .50),
             "shoulder_right": (.01, .155, .54, .50), "hands_left": (.69, .37, 1, .63),
             "hands_right": (0, .37, .31, .63), "canopy": (0, .02, 1, .46)}
    if region:
        x,y,rw,rh=SQ.rect(region)
        x2,y2=x+rw,y+rh
    else:
        x, y, x2, y2 = zones[detail]
    w, h = image.size
    part = image.crop((round(x*w), round(y*h), round(x2*w), round(y2*h)))
    # Fit the first reference to the output canvas without distorting its aspect.
    if size:
        if detail == "footwear" and not region:
            width = part.width
            height = min(image.height, round(width * size[1] / size[0]))
            part = image.crop((round(x*w), h-height, round(x2*w), h))
        part = (ImageOps.pad(part, size, method=Image.Resampling.LANCZOS,color=part.getpixel((0,0)))
                if region else ImageOps.fit(part, size, method=Image.Resampling.LANCZOS))
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".png", prefix="detail_", delete=False) as out:
        part.save(out, format="PNG")
    return out.name


def verified(root, name, ref):
    base = os.path.realpath(PR.folder(root, name))
    path = os.path.realpath(os.path.join(base, ref["file"]))
    if os.path.commonpath([base, path]) != base or not os.path.isfile(path) or PR.sha256_file(path) != ref["sha256"]:
        raise ValueError("A reference file is missing or has changed. Check its version before rendering.")
    return path


def image_path(root, name, plan, index, directory):
    ref = plan["inputs"][index]
    size = (plan["width"], plan["height"]) if not index else None
    return reference_image(root, name, ref, directory, size)


def reference_image(root, name, ref, directory, size=None):
    """Share the exact same crop between the preview and the engine input."""
    src = verified(root, name, ref)
    if not ref.get("detail"):
        return src
    digest = SQ.digest([ref["sha256"], ref["detail"], size, ref.get("region")])
    dest = os.path.join(directory, "crop_" + digest + ".png")
    if not os.path.isfile(dest):
        os.replace(render_crop(src, ref["detail"], size, directory,ref.get("region")), dest)
    return dest
