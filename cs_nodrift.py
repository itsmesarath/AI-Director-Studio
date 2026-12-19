"""No-drift edits: after an edit, everything the edit did not mean to change is pasted back from the parent, pixel for pixel.

Why: image-edit models redraw the whole picture. Even when they keep the layout, the untouched parts come back a little
shifted, softer or re-coloured ("pixel drift"), so a plate variant no longer matches its parent and clips cut badly.

How (free, CPU, numpy + Pillow only, no model):
1. the result is resized to the parent's size;
2. a small whole-image zoom (best match 0.97-1.03) and shift (phase correlation) are measured and undone;
3. the change mask = where the two still differ (blurred colour difference over a threshold, small specks dropped,
   grown a little and feathered) - or the owner's own mask when one was painted;
4. output = parent outside the mask, aligned result inside it.
If the edit changed most of the picture (a relight, a new angle) nothing is pasted back: the result is kept as made and
the check says so. Pure: no ComfyUI, no I/O except the paths given.
"""
import numpy as np
from PIL import Image, ImageFilter

MAX_SHIFT = 24          # px: a larger "shift" is a different picture, not drift
DIFF_THRESHOLD = 18.0   # mean RGB difference (0-255) after a light blur that counts as "changed"
MIN_BLOB_FRAC = 0.0015  # changed specks smaller than this share of the picture are treated as drift
GROW = 12               # px the change mask is grown so the edges of the change are kept whole
FEATHER = 6             # px soft edge
MAX_CHANGED = 0.60      # more than this share changed: keep the result as made (relight, new angle)


def _arr(im):
    return np.asarray(im.convert("RGB"), dtype=np.float32)


def estimate_shift(a, b, max_shift=MAX_SHIFT):
    """Whole-pixel (dy, dx) to move b so it lines up with a (phase correlation on grey). (0, 0) when unsure."""
    ga, gb = a.mean(2), b.mean(2)
    ga, gb = ga - ga.mean(), gb - gb.mean()
    h, w = ga.shape
    win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    Fa, Fb = np.fft.fft2(ga * win), np.fft.fft2(gb * win)
    r = Fa * np.conj(Fb)
    r /= np.abs(r) + 1e-6
    c = np.abs(np.fft.ifft2(r))
    dy, dx = np.unravel_index(int(np.argmax(c)), c.shape)
    if dy > h // 2:
        dy -= h
    if dx > w // 2:
        dx -= w
    peak = float(c.max() / (c.mean() + 1e-9))
    if abs(dy) > max_shift or abs(dx) > max_shift or peak < 8.0:
        return 0, 0
    return int(dy), int(dx)


def zoom_image(b, k):
    """Scale b by k about its centre, same size out (k > 1 = zoom in)."""
    if abs(k - 1.0) < 1e-6:
        return b
    h, w = b.shape[:2]
    im = Image.fromarray(np.clip(b, 0, 255).astype(np.uint8))
    cx, cy = w / 2.0, h / 2.0
    im = im.transform((w, h), Image.AFFINE, (1 / k, 0, cx - cx / k, 0, 1 / k, cy - cy / k), resample=Image.BICUBIC)
    return np.asarray(im, dtype=np.float32)


def estimate_zoom(a, b, lo=0.97, hi=1.03, step=0.002, width=320):
    """The centre zoom k that makes b line up best with a (edit models often come back ~1 % bigger or smaller).
    Searched on small grey copies, so it stays well under a second on a full plate."""
    def small(x):
        im = Image.fromarray(np.clip(x, 0, 255).astype(np.uint8)).convert("L")
        return np.asarray(im.resize((width, max(16, int(width * x.shape[0] / x.shape[1]))), Image.BILINEAR), dtype=np.float32)
    sa, sb0 = small(a), small(b)
    m = max(4, sa.shape[1] // 25)  # ignore the border the zoom uncovers
    best, best_k = None, 1.0
    for k in np.arange(lo, hi + 1e-9, step):
        e = float(np.abs(sa - zoom_image(sb0, float(k)))[m:-m, m:-m].mean())
        if best is None or e < best - 1e-6 or (abs(e - best) <= 1e-6 and abs(k - 1) < abs(best_k - 1)):
            best, best_k = e, float(k)
    return round(best_k, 4)


def shift_image(b, dy, dx):
    """Move b by (dy, dx); the uncovered edge repeats the nearest row/column (it is pasted back from the parent anyway)."""
    if not dy and not dx:
        return b
    h, w = b.shape[:2]
    ys = np.clip(np.arange(h) - dy, 0, h - 1)
    xs = np.clip(np.arange(w) - dx, 0, w - 1)
    return b[ys][:, xs]


def change_mask(a, b, threshold=DIFF_THRESHOLD, min_blob_frac=MIN_BLOB_FRAC, grow=GROW, feather=FEATHER):
    """0..1 float mask, 1 = the edit changed this. a, b: float RGB arrays of the same size."""
    h, w = a.shape[:2]
    blur = lambda x: _arr(Image.fromarray(x.astype(np.uint8)).filter(ImageFilter.GaussianBlur(2)))
    d = np.abs(blur(a) - blur(b)).mean(2)
    m = Image.fromarray(((d > threshold) * 255).astype(np.uint8))
    m = m.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))  # open: drop single-pixel noise
    m = _drop_small(np.asarray(m) > 127, int(min_blob_frac * h * w))
    m = Image.fromarray((m * 255).astype(np.uint8))
    if grow:
        m = m.filter(ImageFilter.MaxFilter(2 * (grow // 2) + 1))
    if feather:
        m = m.filter(ImageFilter.GaussianBlur(feather))
    return np.asarray(m, dtype=np.float32) / 255.0


def _drop_small(m, min_px):
    """Keep only connected regions of at least min_px pixels (4-connected flood fill on a coarse grid for speed)."""
    if min_px <= 1 or not m.any():
        return m
    s = 4
    h, w = m.shape
    small = m[: h - h % s, : w - w % s].reshape(h // s, s, w // s, s).any((1, 3))
    lab = np.zeros(small.shape, np.int32)
    keep = np.zeros(small.shape, bool)
    n = 0
    for y0, x0 in zip(*np.nonzero(small)):
        if lab[y0, x0]:
            continue
        n += 1
        stack, cells = [(y0, x0)], []
        lab[y0, x0] = n
        while stack:
            y, x = stack.pop()
            cells.append((y, x))
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < small.shape[0] and 0 <= xx < small.shape[1] and small[yy, xx] and not lab[yy, xx]:
                    lab[yy, xx] = n
                    stack.append((yy, xx))
        if len(cells) * s * s >= min_px:
            for y, x in cells:
                keep[y, x] = True
    big = np.repeat(np.repeat(keep, s, 0), s, 1)
    out = np.zeros_like(m)
    out[: big.shape[0], : big.shape[1]] = big
    return m & out


def keep_unchanged(parent_path, result_path, out_path, mask_path=None, max_changed=MAX_CHANGED):
    """Write the no-drift image to out_path. -> report {applied, shift, changed, drift_before, drift_after, reason}.

    drift = mean colour difference outside the change mask (0 = identical to the parent there)."""
    with Image.open(parent_path) as P, Image.open(result_path) as R:
        size = P.size
        a = _arr(P)
        b = _arr(R if R.size == size else R.convert("RGB").resize(size, Image.LANCZOS))
    k = estimate_zoom(a, b)
    ones = np.full(a.shape, 255.0, np.float32)
    valid = zoom_image(ones, k)  # where the zoomed result still has real pixels
    b = zoom_image(b, k)
    dy, dx = estimate_shift(a, b)
    b = shift_image(b, dy, dx)
    valid = shift_image(valid, dy, dx)
    if dy or dx:  # rows/columns shifted in from outside carry no real pixels either
        h, w = a.shape[:2]
        valid[max(0, -dy) if dy < 0 else 0: dy if dy > 0 else 0] = 0
        valid[h + dy if dy < 0 else h: h] = 0
        valid[:, 0: dx if dx > 0 else 0] = 0
        valid[:, w + dx if dx < 0 else w: w] = 0
    b = np.where(valid > 250, b, a)  # uncovered edges come from the parent
    if mask_path:
        with Image.open(mask_path) as M:
            m = np.asarray(M.convert("L").resize(size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(FEATHER)), dtype=np.float32) / 255.0
    else:
        m = change_mask(a, b)
    changed = float((m > 0.5).mean())
    outside = m < 0.5
    drift = float(np.abs(a - b).mean(2)[outside].mean()) if outside.any() else 0.0
    rep = {"shift": [dy, dx], "zoom": k, "changed": round(changed, 3), "drift_before": round(drift, 1)}
    if changed > max_changed and not mask_path:
        Image.fromarray(np.clip(b, 0, 255).astype(np.uint8)).save(out_path)
        return dict(rep, applied=False, drift_after=round(drift, 1),
                    reason=f"the edit changed {changed:.0%} of the picture (a relight or a new angle), so nothing was pasted back")
    if changed == 0.0:
        rep["reason"] = "no change found: the result is the parent image"
    m3 = m[..., None]
    out = a * (1 - m3) + b * m3
    Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8)).save(out_path)
    return dict(rep, applied=True, drift_after=0.0, reason=rep.get("reason", ""))


def report_text(rep, parent_ref):
    """One plain line for the version's checks."""
    sh = rep["shift"]
    moved = f", moved back {abs(sh[1])} px across and {abs(sh[0])} px down/up" if any(sh) else ""
    if abs(rep.get("zoom", 1.0) - 1.0) > 1e-6:
        moved += f", rescaled by {rep['zoom']:.3f}"
    if not rep["applied"]:
        return {"level": "info", "text": f"No-drift paste-back skipped: {rep['reason']}. Drift from {parent_ref}: {rep['drift_before']}"}
    return {"level": "info", "text": f"No-drift: {rep['changed']:.0%} of the picture changed; the rest is {parent_ref} pixel for pixel "
                                     f"(drift there was {rep['drift_before']}{moved})"}
