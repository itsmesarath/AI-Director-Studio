"""How big the Studio's pictures are made.

MiniMax H3-Image works from about 4 megapixels up (MiniMax's note in ComfyUI's own template: "doesn't work well in low
resolution"; its working range is about 4 to 20 megapixels). The Studio used to make every picture at about 1. Tested
here 2026-11-16 on one still: 108 s at 4 megapixels against 74 s at 1, and the face came back clean and the Library's
own (plan section 20).

So a film has a picture size, one of two:

- full (the default): a still, a place or a person at 1536 x 2688, a thing at 2048 x 2048. Exactly twice the draft
  size each way, so a picture made at one size has the shape of a picture made at the other.
- draft: 768 x 1344 and 1024 x 1024, as the Studio made them before. Quicker, and rough when looked at closely.

An edit of a picture that exists (a variant, a relight, a region fix) is made at the engine's working size and
handed back at its parent's size, as edits always were: at the full size a small parent is enlarged for the engine.
"""

DRAFT = {"still": (768, 1344), "place": (768, 1344), "person": (768, 1344), "object": (1024, 1024), "face": (1024, 1024),
         # a place three frames wide (ads/placeset.py): at the full size each third is 1024 x 1792. The same picture at
         # 4608 x 2688 took ten minutes on a 16 GB card.
         "wide": (1536, 896),
         # a three-view sheet (recipes "turnaround"): its views side by side; at the full size 2688 x 1536, about 4 megapixels
         "sheet": (1344, 768)}
FULL = {k: (2 * w, 2 * h) for k, (w, h) in DRAFT.items()}
SIZES = {"draft": DRAFT, "full": FULL}
# what an edit is scaled to for the engine: a whole picture, and the box of a region fix
EDIT_PX = {"draft": 1024 * 1024 * 1.05, "full": 1536 * 2688}
BOX_PX = {"draft": 1024 * 1024 * 1.05, "full": 1536 * 1536}


def mode(p):
    """This film's picture size: "full" unless the film is set to "draft"."""
    return "draft" if ((p or {}).get("settings") or {}).get("picture_size") == "draft" else "full"


def size(p, kind):
    """(width, height) of a new picture of this kind: still, place, person, object or face."""
    return SIZES[mode(p)][kind]


def fit(p, box=False):
    """How edit.fit_size scales a parent (or a region's box) for the engine in this film."""
    m = mode(p)
    # 32 px in both modes: MiniMax H3-Image, the Studio's picture engine, works on a 32 px grid. A draft film used to
    # round to 16, and a turned view of a 1080 x 1920 place was then asked for at a size the engine cannot make.
    return {"max_px": (BOX_PX if box else EDIT_PX)[m], "up": m == "full", "step": 32}


def canvas(p, box=False):
    """The same for edit.canvas_for, which takes its grid from the engine."""
    f = fit(p, box)
    return {"max_px": f["max_px"], "up": f["up"]}


def set_mode(p, m):
    if m not in SIZES:
        raise ValueError("the picture size is full or draft")
    p.setdefault("settings", {})["picture_size"] = m
    p["settings"].pop("still_size", None)  # the first name of this setting, for stills only
    return m


def view(p):
    """What the pages show."""
    return {"mode": mode(p), "draft": list(DRAFT["still"]), "full": list(FULL["still"]), "still": list(size(p, "still"))}


# ---------------------------------------------------------------- the sizes the two Qwen helpers work at
# Copied from ComfyUI's comfy_extras/nodes_flux.py (PREFERRED_KONTEXT_RESOLUTIONS): the sizes Qwen-Image-Edit and FLUX
# Kontext were trained at. Move the camera gives the engine its place at the one nearest the place's own shape, as
# ComfyUI's FluxKontextImageScale did in the trial of 2026-11-19, and keeps the result at that size.
KONTEXT_RESOLUTIONS = [
    (672, 1568), (688, 1504), (720, 1456), (752, 1392), (800, 1328), (832, 1248), (880, 1184), (944, 1104), (1024, 1024),
    (1104, 944), (1184, 880), (1248, 832), (1328, 800), (1392, 752), (1456, 720), (1504, 688), (1568, 672),
]


def kontext_size(w, h):
    """The working size nearest a w x h picture's shape: the same measure and the same order as ComfyUI's own pick."""
    ar = float(w) / float(h)
    return min((abs(ar - a / b), a, b) for a, b in KONTEXT_RESOLUTIONS)[1:]


def cover_crop_share(w, h, W, H):
    """How much of a w x h picture is cut away when it is scaled to cover W x H and cut about its middle: the share of its
    height (when it is taller than W x H's shape) or of its width. 1536 x 2688 into 800 x 1328: 72 of 1400 rows, about 5%."""
    s = max(W / float(w), H / float(h))
    sw, sh = w * s, h * s
    return max(0.0, (sh - H) / sh) if sh - H > sw - W else max(0.0, (sw - W) / sw)


def layout_size(p, resolution=1024):
    """The size a layout is drawn at: about resolution x resolution pixels in the still's shape, on a 32 px grid. It is the
    size Qwen Image 2.1's encoder gives its first picture (nodes_qwen.TextEncodeQwenImage21), so the empty latent and the
    place's picture agree, as in the trial. 4:7 gives 768 x 1344, 9:16 768 x 1376, 1:1 1024 x 1024."""
    return layout_dims(*size(p, "still"), resolution=resolution)


def layout_dims(W, H, resolution=1024):
    """layout_size for a still of W x H. The encoder sizes its first picture (already at this size) by the same rule, so the
    rule is applied until it gives back what it is given: the empty latent then matches the reference latent for any shape."""
    import math
    for _ in range(8):
        r = W / float(H)
        nw, nh = max(32, round(math.sqrt(resolution * resolution * r) / 32) * 32), max(32, round(math.sqrt(resolution * resolution / r) / 32) * 32)
        if (nw, nh) == (W, H):
            break
        W, H = nw, nh
    return (W, H)


def shape_words(W, H):
    """A frame's shape in words, from its own size: vertical, horizontal or square."""
    r = W / float(H)
    return "square" if abs(r - 1.0) <= 0.02 else "vertical" if r < 1 else "horizontal"
