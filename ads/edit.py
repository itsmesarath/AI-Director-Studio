"""The one edit pipeline's finishers: what happens to a generated picture before it becomes a version.

An edit model works at about one megapixel and redraws everything, so its raw result is smaller than the parent and
slightly off everywhere. Each finisher puts the result back onto the parent at the parent's full size:

  paste_back   one thing changed: everything else is copied back from the parent, pixel for pixel (cs_nodrift)
  detail       light or colour changed: the light comes from the result, the fine detail from the parent
  stitch       a region fix: the edited box is set back into the full-size parent, feathered at its edge
  as_made      a new picture (a design, a new angle, a face close-up): kept as it came

Free, CPU, numpy + Pillow. Pure: paths in, a file and a report out.
"""
import os
import shutil

import numpy as np
from PIL import Image, ImageFilter

try:
    from .. import cs_nodrift as ND
except (ImportError, ValueError):  # tests and the dev server import `ads` as a top-level package
    import cs_nodrift as ND

FINISHERS = ("paste_back", "detail", "stitch", "resize", "as_made")


def _arr(im):
    return np.asarray(im.convert("RGB"), dtype=np.float32)


def _save(a, path):
    Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8)).save(path)


def _blur(a, radius):
    return _arr(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius)))


def fit_size(w, h, max_px=1024 * 1024 * 1.05, step=16, up=False):
    """The picture's own shape at about max_px on the grid: what the engine is asked to make. A picture smaller than
    that keeps its size, unless `up`: then it is enlarged to it (the film's full picture size, ads/picsize.py)."""
    w, h = int(w or 0), int(h or 0)
    if w <= 0 or h <= 0:
        return None
    k = (max_px / (w * h)) ** 0.5
    k = k if up else min(1.0, k)
    return max(step, round(w * k / step) * step), max(step, round(h * k / step) * step)


# ---------------------------------------------------------------- the engine's canvas: the picture's exact shape, padded to the grid
def canvas_for(w, h, grid=16, max_px=1024 * 1024 * 1.05, up=False):
    """An engine only works at sizes on its grid (16 px, or 32 px for MiniMax H3-Image), and those rarely have the
    picture's exact shape. So the picture is scaled to about one megapixel with its shape kept (the content) and set
    in the top-left of the next grid size up (the canvas); the spare strip is filled by mirroring and cut off again
    afterwards. Asking the engine for a nearby shape instead would stretch the result by up to a percent."""
    w, h = int(w), int(h)
    k = (max_px / float(w * h)) ** 0.5
    k = k if up else min(1.0, k)  # up: a small picture is enlarged to the engine's working size
    cw, ch = max(grid, int(round(w * k))), max(grid, int(round(h * k)))
    return {"canvas": [-(-cw // grid) * grid, -(-ch // grid) * grid], "content": [cw, ch], "grid": grid}


def pad_to_canvas(src_path, out_path, pad):
    (W, H), (cw, ch) = pad["canvas"], pad["content"]
    with Image.open(src_path) as im:
        a = np.asarray(im.convert("RGB").resize((cw, ch), Image.LANCZOS))
    a = np.pad(a, ((0, H - ch), (0, W - cw), (0, 0)), mode="reflect")
    Image.fromarray(a).save(out_path)
    return out_path


def crop_content(result_path, out_path, pad):
    """Cut the mirrored strip off a result. The result may come back at another size than the canvas; the cut scales with it."""
    (W, H), (cw, ch) = pad["canvas"], pad["content"]
    with Image.open(result_path) as im:
        sx, sy = im.width / float(W), im.height / float(H)
        im.convert("RGB").crop((0, 0, int(round(cw * sx)), int(round(ch * sy)))).save(out_path)
    return out_path


# ---------------------------------------------------------------- the first picture of a new picture
SHAPE_SLACK = 0.01  # a picture within one per cent of the output's shape is that shape: the grid moves a size by less
HEAD_MARGIN = 0.06  # air round the head and shoulders, as a share of the cut's width


def figure_box(im, level=22):
    """The box round the part of a reference picture that is not its plain background, and that background's colour
    (read near the top-left corner). -> ((x0, y0, x1, y1) or None, colour)."""
    from PIL import ImageChops
    im = im.convert("RGB")
    bg = im.getpixel((min(3, im.width - 1), min(3, im.height - 1)))
    diff = ImageChops.difference(im, Image.new("RGB", im.size, bg)).convert("L").point(lambda v: 255 if v > level else 0)
    return diff.getbbox(), bg


def same_shape(w, h, width, height, slack=SHAPE_SLACK):
    return abs((float(w) / float(h)) / (float(width) / float(height)) - 1.0) <= slack


def plain_ground(im, bg, level=22, share=0.85):
    """Is this a reference sheet, one figure on a plain ground? True when most of the picture's outer edge is the
    background's colour. A place's picture is not: it fills its frame."""
    a = np.asarray(im.convert("RGB"), dtype=np.int16)
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    return float((np.abs(edge - np.asarray(bg, dtype=np.int16)).max(axis=1) <= level).mean()) >= share


def first_picture(src_path, out_path, width, height, part="whole"):
    """The first picture of a new picture (finisher as_made), as the engine should be given it.

    The graph scales picture 1 to the output's size and cuts off what does not fit, about the middle. So a full-body
    sheet given to a square Face close-up reached the engine without its head, and a square thing given to a tall
    still lost both its ends. When the picture's shape is not the output's, a work picture is written at exactly
    width x height, so nothing is left for the graph to cut:
      "head"   the head and shoulders: a cut of the output's shape from the top of the figure, as wide as the figure
               (for a figure that is taller than it is wide; any other is treated as "whole")
      "whole"  the whole picture, fitted inside a canvas of its own background colour. Only for a figure on a plain
               ground: a picture that fills its frame (a place) is left as it is, and the graph fills the new frame
               from its middle, as before. Bars beside a place would be drawn into the result.
    -> the path to give the engine: src_path itself, with nothing written, when the picture is to go in as it is."""
    width, height = int(width), int(height)
    with Image.open(src_path) as src:
        if same_shape(src.width, src.height, width, height):
            return src_path
        im = src.convert("RGB")
    box, bg = figure_box(im)
    out = None
    if part == "head" and box:
        x0, y0, x1, y1 = box
        fw, fh = x1 - x0, y1 - y0
        cw = min(float(im.width), fw * (1 + 2 * HEAD_MARGIN))
        ch = cw * height / float(width)
        if fw <= fh and ch <= im.height:
            left = min(max(0.0, (x0 + x1) / 2.0 - cw / 2.0), im.width - cw)
            top = min(max(0.0, y0 - HEAD_MARGIN * cw), im.height - ch)
            out = im.resize((width, height), Image.LANCZOS, box=(left, top, left + cw, top + ch))
    if out is None:
        if not plain_ground(im, bg):
            return src_path
        k = min(width / float(im.width), height / float(im.height))
        nw, nh = max(1, min(width, int(round(im.width * k)))), max(1, min(height, int(round(im.height * k))))
        out = Image.new("RGB", (width, height), bg)
        out.paste(im.resize((nw, nh), Image.LANCZOS), ((width - nw) // 2, (height - nh) // 2))
    out.save(out_path)
    return out_path


# ---------------------------------------------------------------- region fix: crop and stitch
def crop_box(mask, context=1.5, min_side=1024, step=16):
    """The box to edit around a painted mask (white = repaint): the mask's bounds grown by `context`, at least
    `min_side` wide and high where the picture allows, sides on the 16 px grid. -> (x0, y0, x1, y1)."""
    m = np.asarray(mask.convert("L"), dtype=np.uint8) > 127
    if not m.any():
        raise ValueError("the mask is empty: paint the area to change")
    H, W = m.shape
    ys, xs = np.nonzero(m)
    cx, cy = (xs.min() + xs.max() + 1) / 2.0, (ys.min() + ys.max() + 1) / 2.0
    bw = min(W, max((xs.max() - xs.min() + 1) * context, min_side))
    bh = min(H, max((ys.max() - ys.min() + 1) * context, min_side))
    bw, bh = max(step, int(bw // step * step)), max(step, int(bh // step * step))
    x0 = int(min(max(0, round(cx - bw / 2)), W - bw))
    y0 = int(min(max(0, round(cy - bh / 2)), H - bh))
    return x0, y0, x0 + bw, y0 + bh


def crop(src_path, box, out_path):
    with Image.open(src_path) as im:
        im.convert("RGB").crop(box).save(out_path)
    return out_path


def stitch(parent_path, edited_path, box, out_path, mask_path=None, feather=12):
    """Set the edited box back into the full-size parent. Inside the box only the painted area (grown and feathered)
    is taken from the edit; with no mask the whole box is, feathered at its edge. Everything else is the parent."""
    with Image.open(parent_path) as P, Image.open(edited_path) as E:
        a = _arr(P)
        x0, y0, x1, y1 = box
        e = _arr(E.convert("RGB").resize((x1 - x0, y1 - y0), Image.LANCZOS))
        if mask_path:
            with Image.open(mask_path) as M:
                m = M.convert("L").resize(P.size, Image.LANCZOS).crop(box)
            m = m.filter(ImageFilter.MaxFilter(2 * (feather // 2) + 1)).filter(ImageFilter.GaussianBlur(feather / 2.0))
        else:
            m = Image.new("L", (x1 - x0, y1 - y0), 0)
            inner = Image.new("L", (max(1, x1 - x0 - 2 * feather), max(1, y1 - y0 - 2 * feather)), 255)
            m.paste(inner, (feather, feather))
            m = m.filter(ImageFilter.GaussianBlur(feather / 2.0))
        w = (np.asarray(m, dtype=np.float32) / 255.0)[..., None]
    out = a.copy()
    out[y0:y1, x0:x1] = a[y0:y1, x0:x1] * (1 - w) + e * w
    _save(out, out_path)
    changed = float((w[..., 0] > 0.5).sum()) / (a.shape[0] * a.shape[1])
    return {"applied": True, "box": [int(v) for v in box], "changed": round(changed, 4), "size": [a.shape[1], a.shape[0]]}


# ---------------------------------------------------------------- relight: light from the edit, detail from the parent
def restore_detail(parent_path, result_path, out_path, radius=None, limit=(0.5, 2.0)):
    """The result gives the light and colour; the parent gives the fine detail, scaled to the new local brightness
    (so a darker relight gets proportionally quieter texture). Output is the parent's full size."""
    with Image.open(parent_path) as P, Image.open(result_path) as R:
        size = P.size
        a = _arr(P)
        scale = size[0] / float(R.size[0])
        b = _arr(R if R.size == size else R.convert("RGB").resize(size, Image.LANCZOS))
    r = float(radius) if radius else max(3.0, 2.0 * scale + 3.0)
    low_a = _blur(a, r)
    detail = np.clip((a + 8.0) / (low_a + 8.0), limit[0], limit[1])
    out = (_blur(b, r) + 8.0) * detail - 8.0
    _save(out, out_path)
    return {"applied": True, "radius": round(r, 1), "size": [size[0], size[1]], "upscaled_by": round(scale, 2)}


# ---------------------------------------------------------------- one entry point
def finish(kind, parent_path, result_path, out_path, mask_path=None, box=None):
    """Apply a finisher. -> {finisher, report, check: {level, text}, size: [w, h], size_kept}."""
    if kind not in FINISHERS:
        raise ValueError(f"unknown finisher {kind}")
    if kind != "as_made" and not parent_path:
        raise ValueError(f"the {kind} finisher needs the parent picture")
    psize = None
    if parent_path:
        with Image.open(parent_path) as P:
            psize = P.size
    if kind == "paste_back":
        rep = ND.keep_unchanged(parent_path, result_path, out_path, mask_path=mask_path)
        check = ND.report_text(rep, "the parent")
    elif kind == "detail":
        rep = restore_detail(parent_path, result_path, out_path)
        check = {"level": "info", "text": "Relight: the light comes from the new picture, the fine detail from the parent, at the parent's full size"}
    elif kind == "resize":
        with Image.open(result_path) as R:
            scale = psize[0] / float(R.size[0])
            (R.convert("RGB") if R.size == psize else R.convert("RGB").resize(psize, Image.LANCZOS)).save(out_path)
        rep = {"applied": False, "upscaled_by": round(scale, 2)}
        check = {"level": "info", "text": "Relight: kept as the engine made it, at the parent's size. Nothing was taken from the parent, so weather it removed stays removed"}
    elif kind == "stitch":
        if not box:
            raise ValueError("a region fix needs its box")
        rep = stitch(parent_path, result_path, box, out_path, mask_path=mask_path)
        check = {"level": "info", "text": f"Region fix: {rep['changed']:.1%} of the picture was repainted; the rest is the parent pixel for pixel"}
    else:
        if os.path.abspath(result_path) != os.path.abspath(out_path):
            shutil.copyfile(result_path, out_path)
        rep = {"applied": False}
        check = {"level": "info", "text": "A new picture, kept as it was made"}
    with Image.open(out_path) as O:
        size = O.size
    return {"finisher": kind, "report": rep, "check": check, "size": [size[0], size[1]], "size_kept": bool(psize) and tuple(size) == tuple(psize)}


def colour_shift(a_path, b_path):
    """How far the overall colour moved between two pictures (0 = none; above about 25 is worth a look)."""
    with Image.open(a_path) as A, Image.open(b_path) as B:
        x = np.asarray(A.convert("RGB").resize((96, 96)), dtype=np.float32)
        y = np.asarray(B.convert("RGB").resize((96, 96)), dtype=np.float32)
    return float(np.abs(x.mean((0, 1)) - y.mean((0, 1))).mean())
