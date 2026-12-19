"""A place as a set: new angles of a place, made by turning the camera where it stands.

A place has one picture, so an image engine asked for "the same place from another angle" invents one. Here the
place's picture is turned into a 3D mesh (MoGe, in ComfyUI) and seen from a camera that has turned; what the camera
already saw is drawn exactly, and only the rest is the engine's to fill. Every approved angle joins the set, so the
next turn starts from it: six turns reach the reverse.

Four rules were found by breaking this (plan section 21.4, 2026-11-16). The three that matter for turning are kept
here in code:

1. A surface is always drawn from the picture that FIRST showed it: the oldest view lies on top. Drawn from the
   nearest view instead, every step is a copy of the copy before it and the third turn is noise.
2. When the camera only turns, nothing can hide behind anything, so the mesh is left whole (no torn edges), and what
   the set knew is pasted back over the engine's picture untouched.
3. The engine fills the unseen part at the brightness it likes, about twice as bright in the tests, and stops at the
   edge. The new part is brought to the known part's level, height by height.

A view is a Library picture: the place's own approved picture is the front (0 degrees), and each turned angle is a
version in the place's folder with `camera = {"yaw": degrees}` (to the right is positive). Nothing here runs an
engine: `plan` says what a run would do, `graph` is the ComfyUI graph for it, `finish` is rules 2 and 3.
"""
import math
import os
import shutil

from . import links as LK
from . import picsize as PS
from . import project as PR

MOGE = "moge_2_vitl_normal_fp16.safetensors"
HFOV = 58.0       # a 9:16 picture's width in degrees, for the estimate before a run (the graph reads the real one from the picture)
MAX_TURN = 75.0   # a view turned further away than this shares nothing with the frame
MAX_VIEWS = 4     # meshes in one run
MIN_KNOWN = 0.3   # a frame less known than this is mostly invention: turn in smaller steps
STEP = 30


def norm(yaw):
    """Degrees as -180 < yaw <= 180."""
    y = (float(yaw) + 180.0) % 360.0 - 180.0
    return 180.0 if y == -180.0 else y


def turn(a, b):
    """How far b is turned from a, the short way."""
    return (float(b) - float(a) + 180.0) % 360.0 - 180.0


def label(yaw):
    y = norm(yaw)
    if y == 0:
        return "the front"
    if abs(y) == 180:
        return "the reverse"
    return f"turned {abs(y):g} {'right' if y > 0 else 'left'}"


def yaw_of(it):
    """The camera of an item's picture: the place itself is the front; a turned angle carries its own."""
    c = it.get("camera")
    return norm(c["yaw"]) if isinstance(c, dict) and c.get("yaw") is not None else (None if it.get("base") else 0.0)


def _approved(it):
    return next((v for v in it.get("versions") or [] if v["n"] == it.get("approved")), None)


def views(p, base_id, without=None):
    """The set's views, oldest first: the place's own picture, then every turned angle with an approved picture."""
    base = PR.base_of(p, base_id)
    out = []
    for it in [p["library"][base]] + [x for x in p["library"].values() if x.get("base") == base and x["id"] != without]:
        y, v = yaw_of(it), _approved(it)
        if y is not None and v and it["id"] != without:
            out.append({"item": it["id"], "n": v["n"], "file": v["file"], "sha256": v["sha256"], "width": v.get("width"), "height": v.get("height"), "yaw": y})
    return out


def known_share(yaws, yaw, hfov=HFOV):
    """About how much of a frame turned to `yaw` the set has already seen: the part of its width that views cover."""
    lo, hi = -hfov / 2, hfov / 2
    spans = sorted((max(lo, turn(yaw, y) - hfov / 2), min(hi, turn(yaw, y) + hfov / 2)) for y in yaws)
    covered, edge = 0.0, lo
    for a, b in spans:
        if b > edge:
            covered += b - max(a, edge)
            edge = b
    return max(0.0, min(1.0, covered / hfov))


def find_view(p, base_id, yaw):
    base = PR.base_of(p, base_id)
    return next((it for it in p["library"].values() if it.get("base") == base and yaw_of(it) is not None and abs(turn(yaw_of(it), yaw)) < 0.5), None)


def ensure_view(p, base_id, yaw, differs=None):
    """The Library item for this place seen at `yaw`: the one that exists, or a new version in the place's folder."""
    base = PR.base_of(p, base_id)
    b = p["library"][base]
    if b["kind"] != "place":
        raise ValueError("only a place can be turned round: a character or a thing has its own recipes")
    y = norm(yaw)
    if y == 0:
        raise ValueError(f"the front is {b['name']}'s own picture")
    it = find_view(p, base, y)
    if not it:
        it = PR.add_follower(p, base, label(y), differs or "")
        it["camera"] = {"yaw": y}
        if b.get("light"):
            it.setdefault("light", b["light"])
    elif differs is not None:
        it["differs"] = " ".join(str(differs).split())
    return it


def _sentence(s):
    s = " ".join(str(s or "").split()).rstrip(".")
    return (s[0].upper() + s[1:] + ".") if s else ""


def plan(p, it, style=""):
    """What a run of "turn the camera" would do for this angle. Raises ValueError with a plain reason when it cannot."""
    y = yaw_of(it)
    if not it.get("base") or y is None:
        raise ValueError("Turn the camera is started from a place: open the place and press Turn the camera")
    base = p["library"][it["base"]]
    if not _approved(base):
        raise ValueError(f"{base['name']} needs an approved picture first: it is the front of the set")
    have = views(p, base["id"], without=it["id"])
    near = sorted((v for v in have if abs(turn(v["yaw"], y)) <= MAX_TURN), key=lambda v: abs(turn(v["yaw"], y)))[:MAX_VIEWS]
    known = known_share([v["yaw"] for v in near], y)
    if known < MIN_KNOWN:
        best = min(have, key=lambda v: abs(turn(v["yaw"], y)))
        side = 1 if turn(best["yaw"], y) > 0 else -1
        raise ValueError(f"That is too far from what the set has seen: about {known * 100:.0f} per cent of the frame would be known, and the rest invented. "
                         f"Turn in steps of about {STEP} degrees: make {label(best['yaw'] + side * STEP)} first.")
    used = [v for v in have if v in near]  # oldest first: the first picture to show a surface draws it
    first = next(v for v in have if v["item"] == base["id"])
    inputs = [first] + [v for v in used if v is not first]  # the place's own picture leads: it is also the look
    W, H = PS.size(p, "place")
    if first.get("width") and first.get("height") and abs(first["width"] / first["height"] - W / H) > 0.01:  # the set keeps the place's own shape
        from . import edit as ED
        W, H = ED.fit_size(first["width"], first["height"], **PS.fit(p))
    text = p.get("text") or {}
    there = _sentence(it.get("differs"))
    light = _sentence((text.get("lights") or {}).get(it.get("light") or base.get("light")))
    way = "round to face the other way" if abs(y) == 180 else f"{abs(y):g} degrees to the {'right' if y > 0 else 'left'}"
    prompt = " ".join(x for x in [
        "One film frame, vertical 9:16.",
        f"Picture 1 is the only source of truth for the geometry and the composition of this frame: it shows {base['name']} from a camera that has turned {way} where it stands.",
        "Keep everything that is drawn in Picture 1 exactly where it is, at its size and in its perspective.",
        "The flat grey part of Picture 1 is what this camera has not seen yet: fill it with what belongs there, joined to the drawn part without a seam and at the same brightness, so that no flat grey remains.",
        ("On this side: " + there[0].lower() + there[1:]) if there else "",
        "Picture 2 is the same place before the camera turned: take only its look from it, the materials, the colours and the light; ignore its camera angle and its composition.",
        "Only the place itself is in view.", light, _sentence(style)] if x)
    warnings = []
    if not there and abs(y) >= 60:
        warnings.append("Nothing says what is on this side, so the engine is likely to repeat what the place's own picture shows. Say what is there (Turn the camera, What is there).")
    if known < 0.45:
        warnings.append(f"About {known * 100:.0f} per cent of this frame is known from the set; the rest is drawn new.")
    return {"recipe": "turn", "label": "Turn the camera", "prompt": prompt, "inputs": [{k: v[k] for k in ("item", "n", "file", "sha256", "width", "height")} for v in inputs],
            "width": int(W), "height": int(H), "finisher": "turn", "step": "world", "engine": None, "box": None, "change": " ".join(str(it.get("differs") or "").split()),
            "new_design": False, "warnings": warnings,
            "set": {"yaw": y, "yaws": [v["yaw"] for v in inputs], "known": round(known, 3), "base": base["id"]}}


# ---------------------------------------------------------------- the graph: every view as a mesh, the turned camera, then the engine
def graph(G, comfy, op):
    """One ComfyUI graph for a turn: op = {views: [path tokens, oldest first; the first is the place's own picture], yaws,
    yaw, prompt, seed, steps, cfg, width, height, prefix}. It saves three pictures: the engine's (prefix), what the engine
    was given (prefix_given) and which part of that the set knew (prefix_known)."""
    g, o = G(), G.o
    W, H = int(op["width"]), int(op["height"])
    moge = g.add("LoadMoGeModel", model_name=MOGE)
    fov_h = fov_v = None
    drawn = []
    for path, vy in zip(op["views"], op["yaws"]):
        img = g.add("CSLoadImagePath", path=path)
        # Seen from where the view itself stood, depth cannot be wrong enough to matter: every point stays on its own ray.
        # So the whole picture is kept (no mask) and the mesh is left untorn (rule 2).
        geo = g.add("MoGeInference", moge_model=o(moge), image=o(img), resolution_level=9, fov_x_degrees=o(fov_h) if fov_h else 0.0, batch_size=1,
                    force_projection=True, apply_mask=False, refine_steps=3)
        if fov_h is None:  # every view shares the lens the place's own picture was read to have
            fov_h = g.add("MoGeGeometryToFOV", moge_geometry=o(geo), axis="horizontal", unit="degrees")
            fov_v = g.add("MoGeGeometryToFOV", moge_geometry=o(geo), axis="vertical", unit="degrees")
        mesh = g.add("MoGePointMapToMesh", moge_geometry=o(geo), batch_index=0, decimation=2, discontinuity_threshold=0.0, texture=True)
        d = math.radians(turn(vy, op["yaw"]))  # the camera as this view sees it: at the view's own eye, turned by the difference
        cam = g.add("CreateCameraInfo", **{"mode": "look_at", "mode.position_x": 0.0, "mode.position_y": 0.0, "mode.position_z": 0.0,
                                           "target_x": math.sin(d), "target_y": 0.0, "target_z": -math.cos(d), "roll": 0.0, "fov": o(fov_v), "zoom": 1.0,
                                           "camera_type": "perspective"})
        drawn.append(g.add("RenderMesh", mesh=o(mesh), mode="texture", width=W, height=H, background="#7f7f7f", camera_info=o(cam)))
    given = g.add("EmptyImage", width=W, height=H, batch_size=1, color=0x7F7F7F)
    known = g.add("SolidMask", value=0.0, width=W, height=H)
    for r in reversed(drawn):  # the newest view goes down first and the oldest last, on top (rule 1)
        m = g.add("GrowMask", mask=o(r, 1), expand=-3, tapered_corners=False)  # the rim of a mesh is stretched
        given = g.add("ImageCompositeMasked", destination=o(given), source=o(r), x=0, y=0, resize_source=False, mask=o(m))
        known = g.add("MaskComposite", destination=o(known), source=o(m), x=0, y=0, operation="or")
    look = g.add("CSLoadImagePath", path=op["views"][0])
    model = g.add("UNETLoader", unet_name=comfy["unet"], weight_dtype="default")
    clip = g.add("CLIPLoader", clip_name=comfy["clip"], type="minimax", device="default")
    vae = g.add("VAELoader", vae_name=comfy["vae"])
    pos = g.add("MiniMaxH3ImageConditioning", clip=o(clip), vae=o(vae), prompt=op["prompt"], width=W - W % 32, height=H - H % 32,
                **{"images.image_1": o(given), "images.image_2": o(look)})
    neg = g.add("ConditioningZeroOut", conditioning=o(pos))
    s = g.add("KSampler", model=o(model), seed=int(op["seed"]), steps=int(op.get("steps") or 6), cfg=float(op.get("cfg") or 1.0), sampler_name="euler", scheduler="simple",
              positive=o(pos), negative=o(neg), latent_image=o(pos, 1), denoise=1.0)
    out = g.add("VAEDecode", samples=o(s), vae=o(vae))
    g.add("SaveImage", images=o(out), filename_prefix=op["prefix"])
    g.add("SaveImage", images=o(given), filename_prefix=op["prefix"] + GIVEN)
    g.add("SaveImage", images=o(g.add("MaskToImage", mask=o(known))), filename_prefix=op["prefix"] + KNOWN)
    return g.g


GIVEN, KNOWN = "_given", "_known"


def pick(files):
    """Of a run's pictures: (the engine's, what it was given, what the set knew). The last two are None when the run did
    not bring them (the dev stand-in engine does not)."""
    name = lambda f: os.path.basename(f)
    given = next((f for f in files if GIVEN + "_" in name(f)), None)
    known = next((f for f in files if KNOWN + "_" in name(f)), None)
    result = next((f for f in files if f not in (given, known)), None)
    return result, given, known


# ---------------------------------------------------------------- the finisher: rules 2 and 3
def _shrink(known, r):
    """The known part drawn in by r points from its edge with the unseen part (not from the picture's own edge). Row by
    row and then column by column with running sums: a filter that looks at every point of a 100-point square for each
    point of a 5-megapixel picture took over a minute."""
    import numpy as np
    out = known
    for axis in (0, 1):
        pad = [(r, r) if a == axis else (0, 0) for a in range(2)]
        c = np.cumsum(np.pad(out.astype(np.int32), pad, mode="edge"), axis=axis)
        c = np.concatenate([np.zeros_like(np.take(c, [0], axis=axis)), c], axis=axis)
        n = out.shape[axis]
        out = (np.take(c, range(2 * r + 1, 2 * r + 1 + n), axis=axis) - np.take(c, range(0, n), axis=axis)) == 2 * r + 1
    return out



def finish(result, given, known, out, bands=14):
    """Bring the newly drawn part to the known part's level, height by height, then paste what the set knew back untouched.
    -> {finisher, report, check, size, size_kept}, as edit.finish gives."""
    import numpy as np
    from PIL import Image, ImageFilter
    red = Image.open(result).convert("RGB")
    size = [red.size[0], red.size[1]]
    if not (given and known and os.path.exists(given) and os.path.exists(known)):
        if os.path.abspath(result) != os.path.abspath(out):
            shutil.copyfile(result, out)
        return {"finisher": "turn", "report": {"applied": False}, "size": size, "size_kept": True,
                "check": {"level": "warn", "text": "The set's own view did not come back with the picture, so it is kept as the engine made it: what the set knew may have moved a little"}}
    ren = Image.open(given).convert("RGB")
    K = Image.open(known).convert("L")
    if ren.size != red.size:
        ren, K = ren.resize(red.size, Image.LANCZOS), K.resize(red.size, Image.BILINEAR)
    sw = 384
    sh = max(bands, round(red.size[1] * sw / red.size[0]))
    a = np.asarray(red.resize((sw, sh), Image.LANCZOS), dtype=np.float32)
    b = np.asarray(ren.resize((sw, sh), Image.LANCZOS), dtype=np.float32)
    ks = K.resize((sw, sh), Image.BILINEAR)
    # The level is read either side of the join, in two narrow strips: there the two parts show the same things, so a step
    # in brightness between them is the engine's doing. The halves as wholes hold different things (a dark trunk, a moonlit
    # gap in the canopy), and matching their averages darkened a picture that had no seam (first real run, 2026-11-16).
    near, far = 5, 29  # the strips run from 2 to 14 points of 384 from the edge
    k = (np.asarray(ks.filter(ImageFilter.MinFilter(near))) > 127) & ~(np.asarray(ks.filter(ImageFilter.MinFilter(far))) > 127)   # just inside the known part
    n = ~(np.asarray(ks.filter(ImageFilter.MaxFilter(near))) > 127) & (np.asarray(ks.filter(ImageFilter.MaxFilter(far))) > 127)   # just outside it
    share = float((np.asarray(ks) > 127).mean())
    gains = np.ones((bands, 3), dtype=np.float32)
    if k.sum() > 60 and n.sum() > 60:
        # One gain for the three colours: brightness is what the engine moves. A gain per colour from strips this narrow
        # tints the new part (a red floor, a green middle, in the test of 2026-11-16).
        whole = (b[k].mean() + 2) / (a[n].mean() + 2)
        edges = np.linspace(0, sh, bands + 1).astype(int)
        for i in range(bands):
            kb, nb = k[edges[i]:edges[i + 1]], n[edges[i]:edges[i + 1]]
            # a band where the join does not run takes the whole join's gain
            gains[i, :] = (b[edges[i]:edges[i + 1]][kb].mean() + 2) / (a[edges[i]:edges[i + 1]][nb].mean() + 2) if kb.sum() > 12 and nb.sum() > 12 else whole
        gains = np.clip(gains, 0.35, 1.6)
        if abs(float(gains.mean()) - 1.0) < 0.08 and float(np.abs(gains - 1.0).max()) < 0.2:
            gains[:] = 1.0  # no step worth the name: the engine's picture is left alone
    rows = np.stack([np.asarray(Image.fromarray(gains[:, c].reshape(bands, 1), mode="F").resize((1, red.size[1]), Image.BICUBIC), dtype=np.float32)[:, 0] for c in range(3)], axis=-1)
    # Only the new part is levelled: the engine's own version of the known part is at the right level already, and its
    # picture steps in brightness exactly at the known edge, so the gain switches there too.
    kf = (np.asarray(K) > 127).astype(np.float32)[..., None]  # a hard switch: a soft one against the engine's hard step leaves a line
    fixed = Image.fromarray(np.clip(np.asarray(red, dtype=np.float32) * (kf + (1.0 - kf) * rows[:, None, :]), 0, 255).astype(np.uint8))
    # The soft join lies wholly inside the known part. Reaching past its edge blends the flat grey of the unseen part into
    # the picture: a thin bright line down every join (seen in the tests of 2026-11-16).
    sigma = max(3.0, min(red.size) / 96.0)  # from the picture's short side: a wide view's join is no wider than a frame's
    inside = Image.fromarray((_shrink(np.asarray(K) > 127, int(round(2.75 * sigma))) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(sigma))
    m = Image.fromarray(np.minimum(np.asarray(inside), np.asarray(K)))
    Image.composite(ren, fixed, m).save(out)
    g = float(gains.mean())
    how = f"it came {1 / g:.1f} times as bright" if g < 0.9 else f"it came {g:.1f} times too dark" if g > 1.1 else "it came at the right brightness"
    return {"finisher": "turn", "report": {"applied": True, "known": round(share, 3), "gain": round(g, 3)}, "size": size, "size_kept": True,
            "check": {"level": "info" if share >= 0.3 else "warn",
                      "text": f"About {share * 100:.0f} per cent of this frame is the set's own, kept exactly; the rest was drawn new and brought to its level ({how})"}}


# ---------------------------------------------------------------- the wide view: a place's side views made WITH the place
# Three pictures of a place made one after another are three places. So the views are made as one picture, three frames
# wide: the place's own picture in the middle, kept exactly, and what lies to its left and right drawn in the same run.
# Cut in three, the views cannot disagree. Asked for "three film frames side by side" the engine drew the place three
# times; asked for "a single unbroken view" it drew one continuous place (tested 2026-11-16, plan section 21.6).
# It is a flat wide picture, not a measured panorama: a side view counts as the camera turned by one frame's width.
WIDE_FRAMES = 3
SIDE = HFOV


def wide_of(p, base_id):
    base = PR.base_of(p, base_id)
    return next((it for it in p["library"].values() if it.get("base") == base and it.get("wide")), None)


def ensure_wide(p, base_id, differs=None):
    """The Library item for a place's wide view: the one that exists, or a new version in the place's folder."""
    base = PR.base_of(p, base_id)
    b = p["library"][base]
    if b["kind"] != "place":
        raise ValueError("only a place has a wide view")
    it = wide_of(p, base)
    if not it:
        it = PR.add_follower(p, base, "wide view", differs or "")
        it["wide"] = {"frames": WIDE_FRAMES}
        if b.get("light"):
            it.setdefault("light", b["light"])
    elif differs is not None:
        it["differs"] = " ".join(str(differs).split())
    return it


def plan_wide(p, it, style=""):
    """What a run of "the wide view" would do. Raises ValueError with a plain reason when it cannot."""
    if not it.get("base") or not it.get("wide"):
        raise ValueError("The wide view is started from a place: open the place and press Make the wide view")
    base = p["library"][it["base"]]
    v = _approved(base)
    if not v:
        raise ValueError(f"{base['name']} needs an approved picture first: it is the middle of the wide view")
    W, H = PS.size(p, "wide")
    text = p.get("text") or {}
    there = _sentence(it.get("differs"))
    light = _sentence((text.get("lights") or {}).get(it.get("light") or base.get("light")))
    prompt = " ".join(x for x in [
        "One wide panoramic picture of a place: a single unbroken view, as a camera standing in one spot sees it when it sweeps from far left to far right.",
        f"Picture 1 is the only source of truth for the geometry and the composition: its middle part shows {base['name']} as the camera sees it looking straight ahead.",
        "What stands in the middle is there once only; it is not repeated to the left or to the right.",
        "Keep everything that is drawn in Picture 1 exactly where it is, at its size and in its perspective.",
        "The flat grey parts of Picture 1, to the left and to the right, are what the camera has not looked at yet: fill them with what belongs there, joined to the drawn part without a seam and at the same brightness, so that no flat grey remains.",
        ("To the left and to the right: " + there[0].lower() + there[1:]) if there else "",
        "Only the place itself is in view.", light, _sentence(style)] if x)
    warnings = [] if there else ["Nothing says what lies to the left and right, so the engine will carry on with more of what the place's own picture shows. Say what is there if it differs."]
    return {"recipe": "wide", "label": "The wide view", "prompt": prompt, "inputs": [{k: v.get(k) for k in ("n", "file", "sha256", "width", "height")} | {"item": base["id"]}],
            "width": int(W), "height": int(H), "finisher": "wide", "step": "world", "engine": None, "box": None, "change": " ".join(str(it.get("differs") or "").split()),
            "new_design": False, "warnings": warnings, "wide": {"frames": WIDE_FRAMES, "base": base["id"]}}


def wide_canvas(src, W, H, frames, out_given, out_known):
    """What the engine is given for a wide view: a grey canvas with the place's own picture in the middle frame, and which
    part of it that is. -> (given path, known path)"""
    from PIL import Image, ImageOps
    fw = W // frames
    with Image.open(src) as im:
        front = ImageOps.fit(im.convert("RGB"), (fw, H), Image.LANCZOS)
    x0 = (frames // 2) * fw
    given = Image.new("RGB", (W, H), (127, 127, 127))
    given.paste(front, (x0, 0))
    known = Image.new("L", (W, H), 0)
    known.paste(255, (x0 + 3, 0, x0 + fw - 3, H))
    given.save(out_given)
    known.save(out_known)
    return out_given, out_known


def add_side_views(root, p, wide_id, v, work):
    """Cut a wide view's two side frames and add each as a DRAFT picture of that side of the place, in the place's folder.
    The middle frame is the place's own picture already. -> [(item id, n)]"""
    from PIL import Image
    it = p["library"][wide_id]
    base = it["base"]
    frames = int((it.get("wide") or {}).get("frames") or WIDE_FRAMES)
    first = _approved(p["library"][base])
    out = []
    with Image.open(os.path.join(PR.folder(root, p["name"]), v["file"].replace("/", os.sep))) as im:
        wide = im.convert("RGB")
    fw = wide.size[0] // frames
    for index, side in ((0, -1), (frames - 1, 1)):
        view = ensure_view(p, base, side * SIDE)
        if not view.get("differs"):
            view["differs"] = f"the {'left' if side < 0 else 'right'} side of the wide view"
        tmp = os.path.join(work, f"side_{wide_id}_{v['n']}_{'left' if side < 0 else 'right'}.png")
        wide.crop((index * fw, 0, (index + 1) * fw, wide.size[1])).save(tmp)
        try:
            sv = PR.add_version(root, p, view["id"], tmp, source="studio",
                                provenance={"recipe": "wide_cut", "of": {"item": wide_id, "n": v["n"]}, "part": "left" if side < 0 else "right"},
                                checks=[{"level": "info", "text": f"Cut from the wide view (version {v['n']}): one picture with the front, so it cannot disagree with it"}])
        except ValueError:
            continue  # this exact cut is there already
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        if first:
            sv["inputs"] = {"items": {base: first["sha256"]}}
        sv["parent"] = {"item": wide_id, "n": v["n"], "file": v["file"]}
        out.append((view["id"], sv["n"]))
    return out



# ---------------------------------------------------------------- Move the camera: a place from another spot round it
# Beside Turn the camera, not in place of it. A turn keeps the camera where it stands and pastes back what was seen;
# a move walks the camera round the place, low or high, closer or further, and the model draws the whole picture again
# (Qwen-Image-Edit 2511 with the multiple-angles LoRA, the trial of 2026-11-19), so details differ. A moved view has
# `camera = {"move": {...}}` and no yaw: it never joins the set that Turn the camera builds on (yaw_of is None for it).
from . import recipes as _RC  # noqa: E402  (recipes does not import this module at its top)

MOVE_HEIGHTS = _RC.ANGLE_HEIGHTS
MOVE_DISTANCES = _RC.ANGLE_DISTANCES
# the one table of words for a move: the LoRA's word -> (as said in a view's name, as the dialog offers it). The page is
# sent this table and keeps no list of its own.
MOVE_LABELS = {
    "direction": {"front-right quarter": ("front-right", "Front right"), "right side": ("right", "Right side"), "back-right quarter": ("back-right", "Back right"),
                  "back": ("back", "Behind"), "back-left quarter": ("back-left", "Back left"), "left side": ("left", "Left side"),
                  "front-left quarter": ("front-left", "Front left")},
    "height": {"low-angle": ("low", "Low, looking up"), "eye-level": ("eye level", "Eye level"), "elevated": ("raised", "Raised, looking a little down"),
               "high-angle": ("high", "High, looking down")},
    "distance": {"close-up": ("close", "Close"), "medium shot": ("medium", "Medium"), "wide shot": ("wide", "Wide")},
}


def move_label(move):
    """A moved view's label: "from the front-left, low, close"."""
    m = _RC.move_of(move)
    _RC.angle_words(m)  # an unknown word, or straight in front, is refused in the words the dialog shows
    return f"from the {MOVE_LABELS['direction'][m['direction']][0]}, {MOVE_LABELS['height'][m['height']][0]}, {MOVE_LABELS['distance'][m['distance']][0]}"


def move_of_item(it):
    c = it.get("camera")
    return c.get("move") if isinstance(c, dict) and isinstance(c.get("move"), dict) else None


def find_move(p, base_id, move):
    """The view of this place made from this camera move, or None. Matched by the move, never by the id."""
    base = PR.base_of(p, base_id)
    want = _RC.move_of(move)
    return next((it for it in p["library"].values() if it.get("base") == base and move_of_item(it) and _RC.move_of(move_of_item(it)) == want), None)


def ensure_move(p, base_id, move):
    """The Library item for this place seen from this camera move: the one that exists, or a new version in the place's
    folder. -> (item id, existed)"""
    if base_id not in p["library"]:
        raise KeyError(base_id)
    asked = p["library"][base_id]
    base = PR.base_of(p, base_id)
    b = p["library"][base]
    if b["kind"] != "place":
        raise ValueError("Only a place's camera can be moved.")
    if asked.get("base") and (asked.get("camera") or asked.get("wide")):
        raise ValueError("Move the camera from the place itself, not from one of its views.")
    label = move_label(move)
    it = find_move(p, base, move)
    if it:
        return it["id"], True
    it = PR.add_follower(p, base, label, "")
    it["camera"] = {"move": _RC.move_of(move)}
    if b.get("light"):
        it.setdefault("light", b["light"])
    return it["id"], False
