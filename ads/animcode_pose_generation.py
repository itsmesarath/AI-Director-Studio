"""One reference-guided Ideogram edit for a whole AnimCode cast."""
from pathlib import Path
import secrets
import tempfile


def render(source, direction, style, seed, folder, runner):
    from PIL import Image
    from . import ideogram as ID, repair
    try:
        from .. import gpu_lane
    except ImportError:
        import gpu_lane

    prompt = (f"Edit image 1. Change the character performance as follows. {direction}\n"
              f"Preserve the {style} art direction, the exact faces, ages, hair, clothes, "
              "body proportions and relative heights of the original characters. Keep their "
              "positions in frame, the framing, background and lighting unchanged. "
              "A single full-frame illustration without lettering or borders.")
    remote = ID.Remote()
    with gpu_lane.lane(runner.lane_dir(), "image", job="AnimCode pose", ttl_s=1500,
                       h3_busy=lambda: runner.rain_gate()["rendering"]):
        ok, reason = remote.up()
        if not ok:
            raise ValueError(reason)
        if remote.resource_busy():
            raise ValueError("Ideogram is busy. Wait for the current image to finish.")
        with Image.open(source) as im:
            original = im.size
            size = tuple(ID.snap(1536 * n / max(original)) for n in original)
            image = im.convert("RGB").resize(size, Image.Resampling.LANCZOS)
        ref = remote.upload(repair.png(image), stem="pose")
        graph = ID.graph(prompt, [ref], seed, f"ai_director_studio/animcode_pose/{seed}")
        try:
            path = repair.run_edit(remote, graph, folder, folder / "edit.png")
        finally:
            remote.release_idle_models()
    with Image.open(path) as im:
        if im.size != original:
            im.resize(original, Image.Resampling.LANCZOS).save(folder / "aligned.png")
            return folder / "aligned.png"
    return path


def head_mask(actors, size):
    """Use calibrated eye spacing as the scale for each head, in image pixels."""
    from PIL import Image, ImageDraw, ImageFilter, ImageChops
    import math
    w, h = size
    mask = Image.new("L", size)
    for a in actors:
        (x, y), (u, v) = [(a["pins"][k][0]*w/100, a["pins"][k][1]*h/100)
                          for k in ("left", "right")]
        d = math.hypot(x-u, y-v)
        if d < 4:
            raise ValueError("Check eye spacing before using heads only.")
        cx, cy = (x+u)/2, (y+v)/2
        region = Image.new("L", size)
        ImageDraw.Draw(region).ellipse((cx-2.15*d, cy-2.42*d, cx+2.15*d, cy+2.45*d), fill=255)
        mask = ImageChops.lighter(mask, region.filter(ImageFilter.GaussianBlur(d*.12)))
    return mask


def lock_matte(old, new, mask):
    import base64
    import numpy as np
    from PIL import Image
    from .animcode_matte_worker import encode
    from .animcode_separation import validate

    def decode(cut):
        bits = np.zeros(cut["w"]*cut["h"], dtype=bool)
        data = base64.b64decode(cut["runs"])
        for i in range(0, len(data), 6):
            bits[int.from_bytes(data[i:i+3], "big"):int.from_bytes(data[i+3:i+6], "big")] = True
        return Image.fromarray(bits.reshape(cut["h"], cut["w"]))

    size = old["w"], old["h"]
    region = mask.resize(size).point(lambda p: 255 if p >= 128 else 0)
    bits = Image.composite(decode(new).resize(size, Image.Resampling.NEAREST), decode(old), region)
    return validate(dict(old, runs=encode(np.asarray(bits))))


def track(source, art, actors, heads):
    """Conservative local patch tracking. Leave ambiguous points for manual review."""
    import numpy as np
    from PIL import Image
    with Image.open(source) as im:
        im.thumbnail((640, 640))
        w, h = im.size
        before = np.asarray(im.convert("L"), dtype=np.float32)
    with Image.open(art) as im:
        after = np.asarray(im.convert("L").resize((w, h)), dtype=np.float32)
    changes, review = [], []
    for actor in actors:
        pins, moved, uncertain = actor["pins"], {}, []
        dist = np.linalg.norm((np.array(pins["right"])-pins["left"])*[w/100,h/100])
        radius, search = int(np.clip(dist*.23, 4, 10)), int(np.clip(dist*1.35, 10, 48))
        for key, (px, py) in pins.items():
            if heads and key not in ("left","right","mouth","hair","neck","ribbon"):
                continue
            x, y = round(px*w/100), round(py*h/100)
            if min(x,y,w-x-1,h-y-1)<radius:
                uncertain.append(key)
                continue
            patch = before[y-radius:y+radius+1,x-radius:x+radius+1][::2,::2]
            ox, oy = max(radius,x-search), max(radius,y-search)
            crop = after[oy-radius:y+search+radius+1,ox-radius:x+search+radius+1]
            patches = np.lib.stride_tricks.sliding_window_view(crop,(2*radius+1,)*2)[...,::2,::2]
            diff = (patches-patch)**2
            error = diff.mean(axis=(-2,-1))
            dy, dx = np.ogrid[oy-y:oy-y+error.shape[0],ox-x:ox-x+error.shape[1]]
            j,i = map(int,np.unravel_index((error+360*(dx**2+dy**2)/search**2).argmin(), error.shape))
            if error[j,i] > max(10,patch.std()*.72)**2:
                uncertain.append(key)
            elif i+ox!=x or j+oy!=y:
                moved[key] = [round(px+100*(i+ox-x)/w,3), round(py+100*(j+oy-y)/h,3)]
        l,r = (np.array(moved.get(k,pins[k])) for k in ("left","right"))
        if not .58*dist <= np.linalg.norm((r-l)*[w/100,h/100]) <= 1.45*dist or r[0]<=l[0]:
            for k in ("left","right"):
                moved.pop(k,None)
                uncertain.append(k)
        if uncertain:
            review.append(actor["name"]+" ("+", ".join(dict.fromkeys(uncertain))+")")
        changes.append(moved)
    return changes, review


def generate(root, b, runner):
    from PIL import Image
    from . import api, project as P, animcode as A, animcode_character as C, animcode_separation as S
    if b.get("confirm") != "GENERATE":
        raise ValueError("Review and confirm the Ideogram pose first.")
    p = P.load(root, b["name"])
    A.check(p,b)
    source = api.media_path(root,p["name"],b.get("file",""))
    if Path(source).suffix.lower() not in (".png",".jpg",".jpeg",".webp"):
        raise ValueError("Select an original still image.")
    rows = b.get("actors")
    if not isinstance(rows,list) or not 1<=len(rows)<=6:
        raise ValueError("Use one to six separated characters.")
    actors = [C.actor(a) for a in rows]
    C.cast([dict(actors=actors)])
    if not all(a.get("cut") for a in actors):
        raise ValueError("Separate the cast first.")
    direction, style, mode = b.get("direction"), b.get("style"), b.get("mode","full")
    if not isinstance(direction,str) or not 1<=len(direction.strip())<=600:
        raise ValueError("Describe the pose in up to 600 characters.")
    if not isinstance(style,str) or not 1<=len(style.strip())<=100 or mode not in ("heads","full"):
        raise ValueError("Check the pose mode and art style.")
    seed = b.get("seed")
    if seed is None:
        seed = secrets.randbits(32)
    if type(seed) is not int or not 0<=seed<=4294967295:
        raise ValueError("Use a whole seed from 0 to 4294967295.")
    heads = mode=="heads"
    with Image.open(source) as im:
        if im.width*im.height>20000000 or max(im.size)>6*min(im.size):
            raise ValueError("Use artwork up to 20 megapixels and 6:1 in either direction.")
        mask = head_mask(actors, im.size) if heads else None
    with tempfile.TemporaryDirectory() as work:
        path = render(source,direction.strip(),style.strip(),seed,Path(work),runner)
        if heads:
            with Image.open(source) as old, Image.open(path) as new:
                locked = Image.composite(new.convert("RGB"),old.convert("RGB"),mask)
            path = Path(work)/"locked.png"
            locked.save(path)
        with P.locked(root,p["name"]):
            A.check(P.load(root,p["name"]),b)
            file, _ = P._store(root,p,str(path),"animcode/images","img_",1)
        result = dict(file=file,seed=seed)
        try:
            result["pins"], result["review"] = track(source,path,actors,heads)
            hints = [dict(name=a["name"],pins=a["pins"]) for a in actors]
            cuts = S.separate(root,dict(b,file=file,actors=hints),runner)["mattes"]
            result["mattes"] = [lock_matte(a["cut"],cut,mask) if heads else
                                dict(cut,z=a["cut"]["z"],arm=a["cut"]["arm"]) for a,cut in zip(actors,cuts)]
        except P.Conflict:
            raise
        except Exception as exc:
            # Keep expensive image edits available for a manual capture retry.
            result["warning"] = str(exc)[:240] or "Check local separation."
        return result
