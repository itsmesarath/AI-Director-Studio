"""Frame first, then edit. A selection is relative to the reframed, optionally mirrored image."""
import re
import tempfile

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import project as P, runs, visual_refs, director_mark, ideogram, spatial_memory as M


def validate(guide, version):
    if not isinstance(guide, dict) or set(guide)-{"zones","locks","memory","wash","cross","depth_key","adaptive","sequence","character","fit","evidence"} != {"x","y","scale","mirror","points"}:
        raise ValueError("Choose a crop and a patch on the preview.")
    if "evidence" in guide and set(guide)!={"adaptive","evidence","x","y","scale","mirror","points","zones"}:
        raise ValueError("Reopen the evidence repair.")
    if "fit" in guide and ("sequence" not in guide or "character" in guide or not isinstance(guide["fit"],str)
                           or not re.fullmatch("[a-f0-9]{64}",guide["fit"])):
        raise ValueError("Reopen the garment fit comparison.")
    if "character" in guide and ("sequence" not in guide or not isinstance(guide["character"],str)
                                 or not re.fullmatch("[a-f0-9]{64}",guide["character"])):
        raise ValueError("Reopen the character comparison.")
    if "sequence" in guide and ("adaptive" not in guide or not isinstance(guide["sequence"],str)
                                or not re.fullmatch("[a-f0-9]{64}",guide["sequence"])):
        raise ValueError("Reopen the sequence comparison.")
    if "adaptive" in guide and (not isinstance(guide["adaptive"],str) or not re.fullmatch("[a-f0-9]{64}",guide["adaptive"])
                                or set(guide)-{"sequence","character","fit","evidence"}!={"adaptive","x","y","scale","mirror","points","zones"}):
        raise ValueError("Reopen the adaptive correction.")
    if "depth_key" in guide and (not isinstance(guide["depth_key"],str) or not re.fullmatch("[a-f0-9]{64}",guide["depth_key"])):
        raise ValueError("Reopen the measured 3D guide.")
    x,y,s = (guide[k] for k in ("x","y","scale"))
    if (type(guide["mirror"]) is not bool or any(type(v) not in (int,float) or not 0<=v<=1 for v in (x,y,s))
            or s < .15 or min(x,y,1-x,1-y) < s/2-1e-8):
        raise ValueError("Keep the full crop inside the source.")
    w,h = version["width"],version["height"]
    box = [round(w*(x-s/2)),round(h*(y-s/2)),round(w*(x+s/2)),round(h*(y+s/2))]
    if min(box[2]-box[0],box[3]-box[1]) < 64 or w*h > 24000000:
        raise ValueError("Choose a larger crop or a smaller source image.")
    # Validate in preview space without allocating a full-size mask during planning.
    if guide["points"] != []:
        director_mark.region(guide["points"], (960,960))
    zones=guide.get("zones",[])
    if not isinstance(zones,list) or len(zones)>6:
        raise ValueError("Use up to six color guides.")
    for zone in zones:
        if (not isinstance(zone,dict) or set(zone)-{"role"}!={"color","points"} or not isinstance(zone["color"],str)
                or zone.get("role","") not in ("","fabric","canopy","background")
                or not re.fullmatch(r"#[a-fA-F0-9]{6}",zone["color"])):
            raise ValueError("Choose a guide color.")
        director_mark.region(zone["points"],(960,960))
    locks=guide.get("locks",[])
    if not isinstance(locks,list) or len(locks)>6 or (locks and not guide["points"]):
        raise ValueError("Draw an edit boundary before adding up to six locks.")
    spec=dict(guide, box=box, size=[w,h])
    if "memory" in guide:
        M.bind(spec,version)
    elif "wash" in guide:
        raise ValueError("Use a saved fabric region to blend the original.")
    if (locks or "memory" in guide) and "cross" not in guide:
        M.area(spec,(960,960))
    return spec


def canvas(path, spec):
    with Image.open(path) as src:
        src=ImageOps.exif_transpose(src)
        if list(src.size)!=spec["size"]:
            raise P.Conflict("Source size changed. Reopen the spatial editor.")
        img=src.crop(spec["box"]).convert("RGB")
    if spec["mirror"]:
        img=ImageOps.mirror(img)
    return img.resize(spec["size"],Image.Resampling.LANCZOS)


def store(root,name,image):
    with tempfile.NamedTemporaryFile(dir=runs._work(root,name),prefix="guide-",suffix=".png",delete=False) as out:
        image.save(out,format="PNG")
        return out.name


def prepare(root,name,job,images,guide,cross_mask=None,adaptive_strength=1.):
    version=dict(width=job["width"],height=job["height"])
    if "memory" in guide:
        p=P.load(root,name)
        sid=job["target"]["id"]
        rev=job["revision"]
        version=next((v for v in p["shots"][sid]["still"]["versions"] if v["n"]==rev["parent"]
                      and v["sha256"]==rev["sha256"]),None)
        if not version:
            raise P.Conflict("The locked source changed.")
    spec=validate(guide,version)
    texture=None
    if "adaptive" in guide:
        from . import adaptive_depth as A
        rev=job["revision"]
        card=A.bind(root,P.load(root,name),job["target"]["id"],dict(n=rev["parent"],sha256=rev["sha256"]),guide)
        if len(images)!=1 or not .45<=adaptive_strength<=1.65:
            raise ValueError("Check the adaptive correction inputs.")
        spec["adaptive_mask"]=card["mask"]
        rev["adaptive_correction"]=dict(card["correction"],strength=adaptive_strength)
    if "depth_key" in guide:
        from . import depth_regeneration as D
        p=P.load(root,name)
        rev=job["revision"]
        data=D.bind(root,p,job["target"]["id"],dict(n=rev["parent"],sha256=rev["sha256"]),guide)
        if data["mask"]:
            cross_mask=data["mask"]
        rev["depth_guidance"]=data["depth"]
        texture=data.get("preview")
    if "cross" in guide:
        if not cross_mask:
            raise ValueError("Confirm the cross-shot match first.")
        spec["match_mask"]=cross_mask
    frame=canvas(images[0],spec)
    limit=M.area(spec,frame.size) if guide["points"] else None
    if "adaptive" in guide:
        if "evidence" in guide:
            from . import evidence_repair
            ref=evidence_repair.donor(root,P.load(root,name),job["target"]["id"],rev["adaptive_correction"])
            A.condition(frame,rev["adaptive_correction"],adaptive_strength,ref)
        else:
            A.condition(frame,rev["adaptive_correction"],adaptive_strength)
    if "memory" in guide:
        M.soften(frame,M.baseline(root,p,sid,spec),limit,spec.get("wash",0))
    if texture:
        import base64,io
        with Image.open(io.BytesIO(base64.b64decode(texture,validate=True))) as im:
            frame.paste(im.resize(frame.size,Image.Resampling.LANCZOS),(0,0),limit)
    for zone in ([] if texture else spec.get("zones",[])):
        area=director_mark.region(zone["points"],frame.size)[0]
        if limit is not None:
            area=ImageChops.multiply(area,limit)
        if not area.getbbox():
            raise ValueError("Draw color guides inside the selected area.")
        frame.paste(zone["color"],(0,0,*frame.size),area)
    if spec.get("zones") and not texture:
        job["prompt"]="Resolve the rough color blocks in image 1 into finished painted details at those exact positions. "+job["prompt"]
    factor=min(1,1568/max(frame.size))
    size=tuple(ideogram.snap(v*factor) for v in frame.size)
    images[0]=store(root,name,frame.resize(size,Image.Resampling.LANCZOS))
    spec.update(engine_size=list(size),guide_sha=P.sha256_file(images[0]))
    job["revision"]["spatial_edit"]=spec
    job["evidence"]["order"][0]["file_sha"]=spec["guide_sha"]
    job.update(width=size[0],height=size[1],snapback=False,prompt_source="spatial_edit")
    job["prompt"]+=" Image 1 already has the final crop. Keep its exact contours, magnification and borders."


def residual(path,spec):
    """Flag broad flat blocks retained at the painted guide's color, allowing VAE drift."""
    zones=spec.get("zones",[])
    if not zones:
        return ""
    with Image.open(path) as src:
        pic=src.convert("RGB")
    pic.thumbnail((640,640),Image.Resampling.BOX)
    w,h=pic.size
    def raster(points):
        area=Image.new("L",pic.size)
        ImageDraw.Draw(area).polygon([(round(x*(w-1)),round(y*(h-1))) for x,y in points],fill=255)
        return area
    available=raster(spec["points"]) if spec["points"] else Image.new("L",pic.size,255)
    for zone in reversed(zones):
        area=ImageChops.multiply(available,raster(zone["points"]))
        available=ImageChops.subtract(available,area)
        total=area.histogram()[255]
        if total<w*h*.025:
            continue
        rgb=ImageChops.difference(pic,Image.new("RGB",pic.size,zone["color"])).split()
        delta=ImageChops.lighter(rgb[0],ImageChops.lighter(rgb[1],rgb[2]))
        if sum(delta.histogram(area)[:5])>max(total*.36,w*h*.02):
            return "A large area still resembles the flat "+zone["color"]+" guide. Inspect texture before approval."
    return ""


def finish(root,p,run,result):
    rev=run["revision"]
    spec=rev["spatial_edit"]
    versions=p["shots"][run["target"]["id"]]["still"]["versions"]
    src=next((v for v in versions if v["n"]==rev["parent"] and v["sha256"]==rev["sha256"]),None)
    if not src or src.get("status")=="rejected":
        raise P.Conflict("The spatial edit source changed.")
    frame=canvas(visual_refs.verified(root,p["name"],src),spec)
    with Image.open(result) as generated:
        if list(generated.size)!=spec["engine_size"]:
            raise ValueError("The engine returned an unexpected canvas size.")
        patch=generated.convert("RGB").resize(frame.size,Image.Resampling.LANCZOS)
    if spec["points"]:
        mask=M.area(spec,frame.size)
        if "adaptive" in spec:
            from . import adaptive_depth as A
            if "evidence" in spec:
                from . import evidence_repair
                ref=evidence_repair.donor(root,p,run["target"]["id"],rev["adaptive_correction"])
                patch=A.balance(frame,patch,rev["adaptive_correction"],ref)
            else:
                patch=A.balance(frame,patch,rev["adaptive_correction"])
        feather=.0015 if "adaptive" in spec else .009
        soft=mask.filter(ImageFilter.GaussianBlur(max(1,min(frame.size)*feather)))
        patch=Image.composite(patch,frame,ImageChops.multiply(mask,soft))
    if not ImageChops.difference(patch,frame).getbbox():
        raise ValueError("No visible change inside the selected area.")
    return store(root,p["name"],patch)
