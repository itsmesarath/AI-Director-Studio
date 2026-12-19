"""Cross-cut appearance memory. Never transfer pixel positions or approve a still."""
import base64
import io
import json
import re
from pathlib import Path
from PIL import Image,ImageChops,ImageFilter,ImageOps
from . import project as P, still_review as R, continuity_review as MR, sequence as SQ
from . import vision26 as V, visual_refs as VR, automatic_review as AR, geometry as G

MODELS=("grounding","sam","dino")
VERSION="cut-2"


def depth_model():
    from . import set_depth,model_center
    entry=model_center.PACKS["da3"]["files"][0]
    directory=set_depth.model_folder().parent/entry["repo"].split("/")[1]
    weight=model_center.check_path(directory,entry)
    if weight.exists():
        if P.sha256_file(weight)!=entry["sha256"]:
            raise ValueError("Check Depth Anything 3 weights in Model Center.")
        return str(directory)


def shared(p,sid):
    return set(VR._visible(p,sid))


def choices(p,sid):
    order=P.film_order(p)
    if sid not in order:
        return []
    ids=shared(p,sid)
    rows=[]
    for src in reversed(order[:order.index(sid)]):
        linked=shared(p,src)&ids
        v=SQ.approved(p["shots"][src]["still"])
        if v and linked:
            rows.append(dict(id=src,n=v["n"],file=v["file"],title=p["shots"][src].get("title",""),
                             items=[dict(id=k,name=p["library"][k]["name"]) for k in sorted(linked)]))
    return rows


def suggest(p,sid,source,detail):
    choice=next((x for x in choices(p,sid) if x["id"]==source),None)
    if not choice:
        raise ValueError("Choose an earlier approved shot with the same Library item in view.")
    text=detail.strip(" .,")
    names=[i for i in choice["items"] if i["name"].lower() in text.lower()]
    if not names:
        names=[i for i in choice["items"] if set(re.findall(r"\w+",i["name"].lower())) & set(re.findall(r"\w+",text.lower()))]
    if not names:
        names=[i for i in choice["items"] if re.search(r"\b"+re.escape(text)+r"\b",json.dumps(
            [p["library"][i["id"]].get(k,"") for k in ("description","descriptions")]),re.I)]
    if len(names)!=1:
        raise ValueError("Name the shared Library item and one visible detail, or choose them in Spatial edit.")
    item=names[0]
    query=re.sub(re.escape(item["name"])+r"(?:['’]s)?","",text,flags=re.I).strip(" .,-")
    query=re.sub(r"^(the|a|an)\s+","",query,flags=re.I) or text
    return dict(source=source,item=item["id"],query=query)


def identity(p,sid,v,source,item,query):
    if (not isinstance(sid,str) or not isinstance(source,str) or not isinstance(item,str)
            or sid not in p["shots"] or source not in p["shots"] or not v or v.get("status")=="rejected"):
        raise ValueError("Choose a current target and an earlier approved still.")
    if not isinstance(query,str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z -]{0,46}",query) or len(query.split())>5:
        raise ValueError("Use a short visual noun, such as shirt, umbrella or yellow boots.")
    order=P.film_order(p)
    if (source not in order or sid not in order or order.index(source)>=order.index(sid)
            or item not in shared(p,sid)&shared(p,source)):
        raise ValueError("The same Library item must be in view in both shots. Check the character and costume version.")
    a=SQ.approved(p["shots"][source]["still"])
    if not a or not R.valid_source(p,source,a["sha256"]):
        raise ValueError("The earlier shot needs a current approved still.")
    if any(x["width"]*x["height"]>24000000 for x in (a,v)):
        raise ValueError("Choose smaller images for cross-shot matching.")
    states=[SQ.state(p,k,item)[0] for k in (source,sid)]
    if states[0]!=states[1]:
        raise ValueError("The planned state changes between these shots. Check the Library version before matching.")
    bank=p["library"][item]
    design=SQ.approved(bank)
    if not design:
        raise ValueError("Approve the shared Library design first.")
    from . import visual_memory
    timeline=visual_memory.timeline(p,through=sid)
    def cues(k):
        state=timeline[k].get(item,{}).get("entry",{})
        return {key:row["value"] for key,row in state.items()}
    return dict(version=VERSION,created=p["created"],id=sid,n=v["n"],sha256=v["sha256"],source=source,
                source_n=a["n"],source_sha=a["sha256"],item=item,design=design["sha256"],
                query=query,state=states[0],name=bank["name"],earlier=cues(source),current=cues(sid),
                geometry=G.context(p,sid,source,item,query)),a


def pick(report):
    """Cosines and match counts are screening heuristics, never probabilities."""
    rows=sorted(report["candidates"],key=lambda x:x["similarity"],reverse=True)
    if not rows:
        raise ValueError("No detail was visible in both images. Choose a different source or draw the region.")
    best=rows[0]
    if best["similarity"]<.56 or best["support"]<.52 or len(best["links"])<7:
        raise ValueError("Visual evidence is too weak. Try another angle or select this detail manually.")
    if len(rows)>1 and best["similarity"]-rows[1]["similarity"]<.075:
        raise ValueError("Several regions look alike. Check the side manually or choose a clearer source.")
    a=report["regions"][0][best["i"]]
    b=report["regions"][1][best["j"]]
    if min(a["score"],b["score"])<.25:
        raise ValueError("The detector could not confirm the subject in both frames.")
    return a,b,best


def bitmap(encoded):
    with Image.open(io.BytesIO(base64.b64decode(encoded,validate=True)),formats=["PNG"]) as im:
        if im.mode!="L" or max(im.size)>768 or not im.getbbox():
            raise ValueError("The match mask is invalid.")
        return im.copy()


def cache(root,p,key):
    if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key):
        raise ValueError("Reopen cross-shot memory.")
    return Path(P.folder(root,p["name"]))/"cache"/"cross_shot"/(key+".json")


def resolve(root,p,sid,v,g,verify=False):
    key=g["cross"]
    try:
        record=json.loads(cache(root,p,key).read_text(encoding="utf-8"))
    except (OSError,ValueError) as exc:
        raise ValueError("The saved match is unavailable. Match the two shots again.") from exc
    if SQ.digest(record)!=key:
        raise P.Conflict("The stored match changed. Recheck the two shots.")
    if record.get("geometry",{}).get("blocked"):
        raise ValueError("This orientation conflict cannot be used as an edit guide.")
    stamp=record["stamp"]
    current,a=identity(p,sid,v,stamp["source"],stamp["item"],stamp["query"])
    if current!=stamp:
        raise P.Conflict("The source, target or design changed. Match again.")
    if any(g.get(k)!=value for k,value in record["frame"].items()) or "memory" in g or "wash" in g:
        raise ValueError("Keep the matched framing. Add region locks to protect details.")
    if verify:
        VR.verified(root,p["name"],a)
        VR.verified(root,p["name"],v)
    return record,a


def verified_mask(dst,best):
    original=bitmap(dst["mask"])
    covered=ImageChops.multiply(original,bitmap(best["coverage"]))
    covered=ImageChops.multiply(covered,bitmap(best["verified"]))
    if min(covered.size)>=192:
        covered=ImageChops.multiply(covered,covered.filter(ImageFilter.MinFilter(9)).filter(ImageFilter.MaxFilter(7)))
    if covered.histogram()[255]<.35*original.histogram()[255]:
        raise ValueError("Too little of this detail could be verified in the earlier frame.")
    return covered


def encode(im):
    buf=io.BytesIO()
    im.save(buf,format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def select(stamp,settings,report):
    kind=stamp["geometry"].get("kind")
    if kind=="feet":
        if not report.get("candidates"):
            raise ValueError("No matching footwear in both shots. Try a clearer reference.")
        geometry=G.footwear(stamp,settings,report)
        regions=report["regions"]
        rows=[]
        for part in geometry["parts"]:
            candidates=[r for r in report["candidates"] if (r["i"],r["j"])==(part["i"],part["j"])]
            src,dst,best=pick(dict(regions=regions,candidates=candidates))
            mask=verified_mask(dst,best)
            # The neighbouring foot is always protected, even where masks overlap.
            other=bitmap(regions[1][1-part["j"]]["mask"])
            mask=ImageChops.subtract(mask,other)
            if mask.histogram()[255]<.35*bitmap(dst["mask"]).histogram()[255]:
                raise ValueError("Both feet overlap. Select a clearer pair.")
            rows.append((src,mask,best))
        source,target,chosen=rows[0]
        sm=bitmap(source["mask"])
        crop=source["crop"]
        if len(rows)>1:
            src,mask,_=rows[1]
            sm=ImageChops.lighter(sm,bitmap(src["mask"]))
            target=ImageChops.lighter(target,mask)
            crop=[fn(a,b) for fn,a,b in zip((min,min,max,max),crop,src["crop"])]
        return dict(crop=crop,mask=encode(sm)),dict(mask=encode(target)),dict(
            links=[link for _,_,r in rows for link in r["links"]],
            similarity=min(r["similarity"] for _,_,r in rows),
            support=min(r["support"] for _,_,r in rows)),geometry
    src,dst,best=pick(report)
    geometry=G.shoulder(stamp,settings,dst,report.get("anchors",[])) if kind=="torso" else {}
    return src,dict(dst,mask=encode(verified_mask(dst,best))),best,geometry


def plan(root,b,runner):
    p=P.load(root,b["name"])
    MR.guard(p,b)
    sid=b.get("id")
    if not isinstance(sid,str) or sid not in p["shots"] or type(b.get("n")) is not int:
        raise ValueError("Select an opening still first.")
    v=R.current(p,sid,b["n"])
    if not v or v["sha256"]!=b.get("sha256"):
        raise P.Conflict("The target changed. Reopen the shot.")
    if "guide" in b:
        record,a=resolve(root,p,sid,v,b["guide"],True)
        return dict(guide=b["guide"],match=record,source_file=a["file"])
    stamp,a=identity(p,sid,v,b.get("source"),b.get("item"),b.get("query"))
    settings=G.options(b.get("orientation",{}))
    from . import scene_memory as SM
    if b.get("depth",True) is True and not b.get("refresh"):
        saved=SM.recall(root,p,stamp,settings)
        if saved:
            MR.guard(P.load(root,p["name"]),b)
            return saved
    anatomy=stamp["geometry"].get("kind","")
    paths,versions=V.inventory()
    if not all(k in paths for k in MODELS):
        raise ValueError("Install Grounding DINO, SAM 2 and DINOv2 in Model Center.")
    files=[str(VR.verified(root,p["name"],x)) for x in (a,v)]
    models={k:paths[k] for k in MODELS}
    depth=None
    warning=""
    if b.get("depth",True) is True:
        try:
            depth=depth_model()
        except (ValueError,OSError):
            warning="Depth weights failed verification. Check Model Center. Only appearance was matched."
    if depth:
        models["da3"]=depth
    result=V.invoke(dict(action="correspond",files=files,models=models,
                         query=G.detector_query(stamp["query"]),anatomy=anatomy),runner)
    if set(result.get("errors",{}))-{"da3"}:
        raise ValueError("Local matching failed. Check the vision models and available memory.")
    src,dst,best,geometry=select(stamp,settings,result["match"])
    def bounds(z):
        mask=bitmap(z["mask"])
        x,y,r,d=mask.getbbox()
        return [x/mask.width,y/mask.height,r/mask.width,d/mask.height]
    x,y,r,d=bounds(dst)
    frame=dict(x=.5,y=.5,scale=1,mirror=False,points=[[x,y],[r,y],[r,d],[x,d]],zones=[])
    record=dict(stamp=stamp,frame=frame,mask=dst["mask"],source_mask=src["mask"],crop=src["crop"],
                links=best["links"],similarity=best["similarity"],support=best["support"],
                orientation=settings,geometry=geometry,models=SQ.digest({k:versions[k] for k in MODELS}))
    if result.get("scene"):
        from . import reconstruction_math
        record["scene"]=reconstruction_math.measure(result["scene"],[bitmap(src["mask"]),bitmap(dst["mask"])],
                                                   best["links"],geometry)
    elif warning:
        record["depth_error"]=warning
    elif "da3" in result.get("errors",{}):
        record["depth_error"]="Depth estimation failed. This match uses appearance only."
    key=SQ.digest(record)
    MR.guard(P.load(root,p["name"]),b)
    for x in (a,v):
        VR.verified(root,p["name"],x)
    if geometry.get("blocked"):
        return SM.remember(root,p,dict(match=record,source_file=a["file"],blocked=True))
    AR._write(cache(root,p,key),record)
    state=", ".join(str(value) for value in stamp["current"].values())[:180]
    keep=(" Current shot only · "+state+". Use the character's own left and right.") if state else ""
    if anatomy=="feet":
        keep+=" "+" ".join(f"The actor's {r['side']} foot is on screen {r['target']} in image 1 and screen {r['source']} in image 2." for r in geometry["parts"])
    elif geometry:
        keep+=f" Preserve the actor's {geometry['actual']} shoulder on screen {geometry['visible']}."
    if record.get("scene"):
        scene=record["scene"]
        rule=" Preserve foreground overlaps and image 1's perspective."
        ratio=scene["measurements"].get("screen_left_to_right_depth")
        if ratio:
            rule+=(" Keep both boots at similar depth." if .90<=ratio<=1.11 else
                   " Keep the boot on screen "+("left" if ratio<1 else "right")+" closer to the camera.")
        if not scene["aligned"]:
            rule+=" Do not copy the other background."
        keep+=rule
    change=(f"Match the {stamp['query']} of {stamp['name']} to the approved design in image 2. "
            "Keep image 1's camera, pose, scale, lighting and story state."+keep)
    return SM.remember(root,p,dict(guide=dict(frame,cross=key),match=record,source_file=a["file"],change=change[:700]))


def restores(record,a,v):
    """Only inherit a missing design through the proven lineage of the matched crop."""
    stamp=record["stamp"]
    key=stamp["item"]
    return (key not in ((v.get("inputs") or {}).get("items") or {}) and
            ((a.get("inputs") or {}).get("items") or {}).get(key)==stamp["design"])


def attach(root,name,runner,job,images,g):
    from . import spatial_edit
    p=P.load(root,name)
    sid=job["target"]["id"]
    revision=job["revision"]
    v=R.current(p,sid,revision["parent"])
    record,a=resolve(root,p,sid,v,g,True)
    stamp=record["stamp"]
    if len(images)!=1 or not any(e["id"]==job["engine"] and e.get("usable") and int(e.get("max_refs") or 0)>=2 for e in runner.engines()):
        raise ValueError("This match requires one source and one approved detail.")
    with Image.open(VR.verified(root,name,a)) as im:
        crop=ImageOps.exif_transpose(im).convert("RGB").crop(record["crop"])
        crop.thumbnail((1024,1024),Image.Resampling.LANCZOS)
        images.append(spatial_edit.store(root,name,crop))
    revision["references"].append(dict(key="shot:"+stamp["source"],n=a["n"],sha256=a["sha256"],
                                        crop=record["crop"],item=stamp["item"],query=stamp["query"]))
    revision["dependencies"].setdefault("matches",{})[stamp["source"]]=a["sha256"]
    if restores(record,a,v):
        revision["dependencies"].setdefault("items",{})[stamp["item"]]=stamp["design"]
    revision["correspondence"]=dict(stamp=stamp,similarity=record["similarity"],links=record["links"],
                                    geometry=record["geometry"],orientation=record["orientation"])
    if record.get("scene"):
        revision["correspondence"]["scene"]={k:v for k,v in record["scene"].items() if k!="frames"}
    job["prompt"]+=" Image 2 is the earlier approved detail. Use its appearance only. Retain the framing and current state in image 1."
    job["evidence"]["order"]=SQ.record(p,sid,job,images)["order"]
    return record["mask"]
