"""Pixel measurements for the world profile and the profile checks (v5). numpy only (scipy optional).

Everything here is deterministic: same pixels in, same numbers out (fixed sampling grid, fixed k-means seed).
Colour maths: sRGB D65 <-> CIELAB, CIEDE2000, McCamy CCT. No model, no GPU.
"""
import math

import numpy as np

try:  # optional speed-ups
    from scipy import ndimage as _ndi
    from scipy.optimize import linear_sum_assignment as _lsa
except Exception:  # pragma: no cover
    _ndi = None
    _lsa = None

_M = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
_MI = np.linalg.inv(_M)
_WHITE = np.array([0.95047, 1.0, 1.08883])


def to_array(img):
    """PIL image or array -> float32 RGB 0..1, HxWx3."""
    if hasattr(img, "convert"):
        img = np.asarray(img.convert("RGB"))
    a = np.asarray(img)
    if a.dtype == np.uint8:
        a = a.astype(np.float32) / 255.0
    a = a.astype(np.float32)
    if a.ndim == 2:
        a = np.stack([a] * 3, -1)
    return np.clip(a[..., :3], 0, 1)


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def rgb_to_xyz(rgb):
    return srgb_to_linear(rgb) @ _M.T


def xyz_to_lab(xyz):
    t = xyz / _WHITE
    d = 6 / 29
    f = np.where(t > d ** 3, np.cbrt(t), t / (3 * d * d) + 4 / 29)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], -1)


def rgb_to_lab(rgb):
    return xyz_to_lab(rgb_to_xyz(rgb)).astype(np.float32)


def lab_to_rgb(lab):
    lab = np.asarray(lab, dtype=np.float64)
    fy = (lab[..., 0] + 16) / 116
    fx = fy + lab[..., 1] / 500
    fz = fy - lab[..., 2] / 200
    d = 6 / 29

    def finv(f):
        return np.where(f > d, f ** 3, 3 * d * d * (f - 4 / 29))
    xyz = np.stack([finv(fx), finv(fy), finv(fz)], -1) * _WHITE
    return linear_to_srgb(xyz @ _MI.T).astype(np.float32)


def hex_to_lab(hx):
    hx = hx.lstrip("#")
    rgb = np.array([int(hx[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0
    return rgb_to_lab(rgb[None, None])[0, 0]


def lab_to_hex(lab):
    rgb = lab_to_rgb(np.asarray(lab)[None, None])[0, 0]
    return "#" + "".join(f"{int(round(float(x) * 255)):02X}" for x in np.clip(rgb, 0, 1))


def de2000(lab1, lab2):
    """CIEDE2000 between broadcastable LAB arrays (..., 3)."""
    L1, a1, b1 = [np.asarray(lab1, dtype=np.float64)[..., i] for i in range(3)]
    L2, a2, b2 = [np.asarray(lab2, dtype=np.float64)[..., i] for i in range(3)]
    C1 = np.hypot(a1, b1)
    C2 = np.hypot(a2, b2)
    Cb = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp = L2 - L1
    dCp = C2p - C1p
    dh = h2p - h1p
    dh = np.where(C1p * C2p == 0, 0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lbp = (L1 + L2) / 2
    Cbp = (C1p + C2p) / 2
    hs = h1p + h2p
    hbp = np.where(C1p * C2p == 0, hs, np.where(np.abs(h1p - h2p) <= 180, hs / 2, np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2)))
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp)) + 0.32 * np.cos(np.radians(3 * hbp + 6))
         - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dth = 30 * np.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25 ** 7))
    Sl = 1 + 0.015 * (Lbp - 50) ** 2 / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc = 1 + 0.045 * Cbp
    Sh = 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dth)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def sample_grid(h, w, n=40000):
    """Deterministic pixel sample: a regular grid (same every run)."""
    step = max(1, int(math.sqrt(h * w / float(n))))
    ys, xs = np.mgrid[step // 2:h:step, step // 2:w:step]
    return ys.ravel(), xs.ravel()


def kmeans(x, k=8, iters=25, seed=0):
    """Deterministic k-means (k-means++ init with a fixed seed). x: N x D float."""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    if n == 0:
        return np.zeros((0, x.shape[1])), np.zeros(0, int)
    k = min(k, n)
    rng = np.random.default_rng(seed)
    cent = [x[rng.integers(n)]]
    d2 = ((x - cent[0]) ** 2).sum(1)
    for _ in range(1, k):
        p = d2 / d2.sum() if d2.sum() > 0 else np.full(n, 1.0 / n)
        cent.append(x[rng.choice(n, p=p)])
        d2 = np.minimum(d2, ((x - cent[-1]) ** 2).sum(1))
    c = np.array(cent)
    lab = np.zeros(n, int)
    for _ in range(iters):
        dist = ((x[:, None, :] - c[None]) ** 2).sum(-1)
        new = dist.argmin(1)
        if (new == lab).all() and _ > 0:
            break
        lab = new
        for j in range(k):
            m = lab == j
            if m.any():
                c[j] = x[m].mean(0)
    return c, lab


def palette(rgb, mask=None, k=8, n=40000):
    """k-means in CIELAB. Returns [{lab, hex, weight}] sorted by weight (largest first)."""
    a = to_array(rgb)
    h, w = a.shape[:2]
    ys, xs = sample_grid(h, w, n)
    if mask is not None:
        m = np.asarray(mask)[ys, xs] > 0.5
        ys, xs = ys[m], xs[m]
    if len(ys) == 0:
        return []
    lab = rgb_to_lab(a[ys, xs])
    c, lb = kmeans(lab, k)
    out = []
    for j in range(len(c)):
        wgt = float((lb == j).mean())
        if wgt <= 0:
            continue
        out.append({"lab": [round(float(v), 2) for v in c[j]], "hex": lab_to_hex(c[j]), "weight": round(wgt, 4)})
    return sorted(out, key=lambda d: (-d["weight"], d["hex"]))


def lab_stats(rgb, mask=None):
    lab = rgb_to_lab(to_array(rgb))
    if mask is not None:
        lab = lab[np.asarray(mask) > 0.5]
    else:
        lab = lab.reshape(-1, 3)
    L = lab[:, 0]
    ch = np.hypot(lab[:, 1], lab[:, 2])
    return {"l_percentiles": {"p5": round(float(np.percentile(L, 5)), 2), "p50": round(float(np.percentile(L, 50)), 2), "p95": round(float(np.percentile(L, 95)), 2)},
            "mean_chroma": round(float(ch.mean()), 2), "mean_lab": [round(float(v), 2) for v in lab.mean(0)]}


def lab_hist(rgb, bins=8, mask=None):
    lab = rgb_to_lab(to_array(rgb))
    lab = lab[np.asarray(mask) > 0.5] if mask is not None else lab.reshape(-1, 3)
    rng = [(0, 100), (-80, 80), (-80, 80)]
    hst, _ = np.histogramdd(np.clip(lab, [r[0] for r in rng], [r[1] - 1e-6 for r in rng]), bins=bins, range=rng)
    s = hst.sum()
    return (hst / s if s else hst).astype(np.float32)


def hist_emd(h1, h2):
    """Earth mover's distance approximation: mean of the three 1-D marginal EMDs (in bins)."""
    d = 0.0
    for ax in range(3):
        o = tuple(i for i in range(3) if i != ax)
        c1 = np.cumsum(h1.sum(axis=o))
        c2 = np.cumsum(h2.sum(axis=o))
        d += float(np.abs(c1 - c2).sum())
    return round(d / 3, 4)


def palette_distance(p1, p2):
    """Weight-aware matched mean dE2000 between two palettes (Hungarian when scipy is present)."""
    if not p1 or not p2:
        return None
    A = np.array([d["lab"] for d in p1])
    B = np.array([d["lab"] for d in p2])
    D = de2000(A[:, None, :], B[None, :, :])
    if _lsa is not None:
        r, c = _lsa(D)
    else:  # greedy
        r, c, used = [], [], set()
        for i in np.argsort(D.min(1)):
            j = next(j for j in np.argsort(D[i]) if j not in used or len(used) >= len(B))
            used.add(j); r.append(i); c.append(j)
        r, c = np.array(r), np.array(c)
    wts = np.array([p1[i]["weight"] for i in r])
    return round(float((D[r, c] * wts).sum() / max(wts.sum(), 1e-9)), 3)


def nearest_de(palette_list, lab):
    if not palette_list:
        return None
    A = np.array([d["lab"] for d in palette_list])
    return round(float(de2000(A, np.asarray(lab)[None]).min()), 3)


def cct_mccamy(rgb_lin):
    """Correlated colour temperature (K) of a linear-RGB colour (McCamy 1992)."""
    xyz = np.asarray(rgb_lin, dtype=np.float64) @ _M.T
    s = xyz.sum(-1, keepdims=True)
    s = np.where(s == 0, 1e-9, s)
    x, y = xyz[..., 0] / s[..., 0], xyz[..., 1] / s[..., 0]
    n = (x - 0.3320) / (0.1858 - y)
    return 449 * n ** 3 + 3525 * n ** 2 + 6823.3 * n + 5520.33


def light_sources(rgb, top_pct=4.0, k=4, regions=None):
    """Bright-pixel clusters: [{cct_k, warm, lab, hex, share, centroid_xy, region}] (centroid in 0..1 frame units)."""
    a = to_array(rgb)
    h, w = a.shape[:2]
    ys, xs = sample_grid(h, w, 60000)
    lab = rgb_to_lab(a[ys, xs])
    thr = np.percentile(lab[:, 0], 100 - top_pct)
    m = lab[:, 0] >= max(thr, 8)
    if m.sum() < 10:
        return []
    ys, xs, lab = ys[m], xs[m], lab[m]
    feat = np.stack([lab[:, 1], lab[:, 2], (xs / w) * 60, (ys / h) * 60], 1)  # colour + place
    c, lb = kmeans(feat, k)
    out = []
    lin = srgb_to_linear(a[ys, xs])
    for j in range(len(c)):
        sel = lb == j
        if sel.mean() < 0.05:
            continue
        mean_lin = lin[sel].mean(0)
        cct = float(np.clip(cct_mccamy(mean_lin), 1000, 25000))
        ml = lab[sel].mean(0)
        chroma = float(np.hypot(ml[1], ml[2]))
        warm = bool(cct < 3600 and ml[2] > 12 and chroma > 18)
        cx, cy = float(xs[sel].mean() / w), float(ys[sel].mean() / h)
        reg = None
        for name, mk in (regions or {}).items():
            mk = np.asarray(mk)
            if mk.shape[:2] == (h, w) and (mk[ys[sel], xs[sel]] > 0.5).mean() > 0.5:
                reg = name
        out.append({"cct_k": int(round(cct, -1)), "warm": warm, "lab": [round(float(v), 2) for v in ml], "hex": lab_to_hex(ml),
                    "share": round(float(sel.mean()), 3), "centroid_xy": [round(cx, 3), round(cy, 3)], "region": reg})
    # merge clusters of the same kind that touch (one lamp split in two)
    out.sort(key=lambda d: -d["share"])
    merged = []
    for s in out:
        for t in merged:
            if t["warm"] == s["warm"] and abs(t["cct_k"] - s["cct_k"]) < 1500 and math.dist(t["centroid_xy"], s["centroid_xy"]) < 0.12:
                t["share"] = round(t["share"] + s["share"], 3)
                break
        else:
            merged.append(s)
    return merged


def normals_from_depth(depth):
    """Camera-space normals (x right, y up, z toward camera) from a depth/disparity map (larger = farther)."""
    d = np.asarray(depth, dtype=np.float64)
    gy, gx = np.gradient(d)
    n = np.stack([gx, -gy, np.full_like(d, 1.0 / max(d.shape) * 4)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-9
    return n


def key_light(rgb, normals=None, mask=None, sources=None):
    """Fit L = a + b.n (order-1 SH / Lambertian) on matte pixels. Returns key direction (camera frame).
    azimuth_cam_deg: 0 = from camera toward scene centre, +90 = from frame right, -90 = from frame left.
    Without normals, falls back to the brightest warm/large source position (low confidence)."""
    a = to_array(rgb)
    h, w = a.shape[:2]
    L = rgb_to_lab(a)[..., 0]
    if normals is not None:
        n = np.asarray(normals, dtype=np.float64)
        if n.shape[:2] != (h, w):
            n = None
    else:
        n = None
    if n is not None:
        ys, xs = sample_grid(h, w, 30000)
        sel = np.ones(len(ys), bool)
        if mask is not None:
            sel &= np.asarray(mask)[ys, xs] > 0.5
        lv = L[ys, xs]
        sel &= (lv > np.percentile(lv, 5)) & (lv < np.percentile(lv, 97))  # drop black + light sources
        if sel.sum() > 200:
            N = n[ys[sel], xs[sel]]
            A = np.concatenate([np.ones((len(N), 1)), N], 1)
            coef, *_ = np.linalg.lstsq(A, lv[sel], rcond=None)
            b = coef[1:]
            mag = float(np.linalg.norm(b))
            if mag > 1e-6:
                d = b / mag
                az = math.degrees(math.atan2(d[0], d[2]))
                el = math.degrees(math.asin(max(-1, min(1, d[1]))))
                pred = A @ coef
                r2 = 1 - float(((lv[sel] - pred) ** 2).sum() / max(((lv[sel] - lv[sel].mean()) ** 2).sum(), 1e-9))
                return {"azimuth_cam_deg": round(az, 1), "elevation_deg": round(el, 1), "ambient": round(float(coef[0]), 2),
                        "directional": round(mag, 2), "ambient_ratio": round(float(coef[0] / max(coef[0] + mag, 1e-6)), 3),
                        "confidence": round(max(0.0, min(1.0, r2 * 2)), 2), "method": "sh1_normals"}
    src = sorted(sources or [], key=lambda s: (-int(s["warm"]), -s["share"]))
    if src:
        cx, cy = src[0]["centroid_xy"]
        return {"azimuth_cam_deg": round((cx - 0.5) * 90, 1), "elevation_deg": round((0.5 - cy) * 60, 1), "ambient_ratio": None,
                "confidence": 0.3, "method": "brightest_source_position"}
    return {"azimuth_cam_deg": None, "elevation_deg": None, "confidence": 0.0, "method": "none"}


def gray(rgb):
    a = to_array(rgb)
    return (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]).astype(np.float64)


def _blur(x, sigma=1.5):
    r = int(3 * sigma)
    k = np.exp(-np.arange(-r, r + 1) ** 2 / (2 * sigma * sigma))
    k /= k.sum()
    if _ndi is not None:
        return _ndi.convolve1d(_ndi.convolve1d(x, k, axis=0, mode="reflect"), k, axis=1, mode="reflect")
    p = np.pad(x, r, mode="reflect")
    y = np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), 0, p)
    return np.apply_along_axis(lambda v: np.convolve(v, k, "valid"), 1, y)


def resize_to(arr, shape):
    from PIL import Image
    a = np.asarray(arr, dtype=np.float32)
    if a.shape[:2] == tuple(shape):
        return a
    if a.ndim == 2:
        return np.asarray(Image.fromarray(a, mode="F").resize((shape[1], shape[0]), Image.BILINEAR), dtype=np.float32)
    return np.stack([resize_to(a[..., i], shape) for i in range(a.shape[2])], -1)


def ssim(x, y, mask=None):
    """Mean SSIM (gaussian window) of two grey maps 0..1; optional mask of pixels to count."""
    x = np.asarray(x, dtype=np.float64)
    y = resize_to(y, x.shape).astype(np.float64)
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    mx, my = _blur(x), _blur(y)
    sxx = _blur(x * x) - mx * mx
    syy = _blur(y * y) - my * my
    sxy = _blur(x * y) - mx * my
    m = ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))
    if mask is not None:
        mk = resize_to(np.asarray(mask, dtype=np.float32), x.shape) > 0.5
        return round(float(m[mk].mean()) if mk.any() else float("nan"), 4)
    return round(float(m.mean()), 4)


def norm01(d):
    d = np.asarray(d, dtype=np.float64)
    lo, hi = np.percentile(d, 1), np.percentile(d, 99)
    return np.clip((d - lo) / max(hi - lo, 1e-9), 0, 1)


def si_log_rmse(d1, d2):
    a = np.log(np.clip(norm01(d1), 1e-3, 1) + 0.05)
    b = np.log(np.clip(resize_to(norm01(d2), a.shape), 1e-3, 1) + 0.05)
    e = a - b
    return round(float(np.sqrt((e ** 2).mean() - e.mean() ** 2)), 4)


def edges(rgb_or_gray, thr=None):
    g = gray(rgb_or_gray) if np.asarray(rgb_or_gray).ndim == 3 or hasattr(rgb_or_gray, "convert") else np.asarray(rgb_or_gray, dtype=np.float64)
    g = _blur(g, 1.0)
    gy, gx = np.gradient(g)
    mag = np.hypot(gx, gy)
    t = thr if thr is not None else np.percentile(mag, 90)
    return mag > t


def chamfer(e1, e2):
    """Symmetric mean chamfer distance between two edge maps, in % of the image diagonal."""
    e1 = np.asarray(e1, bool)
    e2 = resize_to(np.asarray(e2, np.float32), e1.shape) > 0.5
    if not e1.any() or not e2.any():
        return None
    diag = math.hypot(*e1.shape)
    if _ndi is not None:
        d1 = _ndi.distance_transform_edt(~e2)[e1].mean()
        d2 = _ndi.distance_transform_edt(~e1)[e2].mean()
    else:  # coarse fallback
        p1 = np.argwhere(e1)[::50]
        p2 = np.argwhere(e2)[::50]
        D = np.sqrt(((p1[:, None] - p2[None]) ** 2).sum(-1))
        d1, d2 = D.min(1).mean(), D.min(0).mean()
    return round(float((d1 + d2) / 2 / diag * 100), 3)


def horizon_from_edges(rgb):
    """Rough roll estimate from dominant near-horizontal edges (deg) - CPU fallback when no GeoCalib."""
    g = _blur(gray(rgb), 1.5)
    gy, gx = np.gradient(g)
    mag = np.hypot(gx, gy)
    sel = mag > np.percentile(mag, 95)
    ang = np.degrees(np.arctan2(gy[sel], gx[sel]))  # gradient direction; horizontal edge -> +-90
    near = ang[(np.abs(np.abs(ang) - 90) < 20)]
    if len(near) < 50:
        return None
    dev = np.where(near > 0, near - 90, near + 90)
    return round(float(np.median(dev)), 2)


def hist_match(rgb, ref_rgb, mask=None, ref_mask=None, strength=1.0):
    """Masked LAB histogram match (palette snap / 'grade, don't redraw'). Changes colour only, never shapes."""
    a = to_array(rgb)
    r = to_array(ref_rgb)
    la, lr = rgb_to_lab(a), rgb_to_lab(r)
    ma = (np.asarray(mask) > 0.5) if mask is not None else np.ones(a.shape[:2], bool)
    mr = (np.asarray(ref_mask) > 0.5) if ref_mask is not None else np.ones(r.shape[:2], bool)
    out = la.copy()
    q = np.linspace(0, 100, 257)
    for c in range(3):
        src = la[..., c][ma]
        ref = lr[..., c][mr]
        if src.size == 0 or ref.size == 0:
            continue
        sq = np.percentile(src, q)
        rq = np.percentile(ref, q)
        sq = np.maximum.accumulate(sq + np.arange(len(sq)) * 1e-6)
        mapped = np.interp(src, sq, rq)
        out[..., c][ma] = src + (mapped - src) * strength
    return lab_to_rgb(out)


def match_palette(rgb, target_palette, mask=None, strength=1.0):
    """Pull colours toward a profile palette: shift each pixel by its nearest-cluster offset (masked)."""
    a = to_array(rgb)
    lab = rgb_to_lab(a)
    own = palette(a, mask=mask, k=len(target_palette) or 8)
    if not own or not target_palette:
        return a
    A = np.array([d["lab"] for d in own])
    B = np.array([d["lab"] for d in target_palette])
    D = de2000(A[:, None], B[None])
    j = D.argmin(1)
    shift = B[j] - A
    flat = lab.reshape(-1, 3)
    idx = ((flat[:, None, :] - A[None]) ** 2).sum(-1).argmin(1)
    new = flat + shift[idx] * strength
    out = lab_to_rgb(new.reshape(lab.shape))
    if mask is not None:
        m = (np.asarray(mask) > 0.5)[..., None]
        out = np.where(m, out, a)
    return out


def grade(rgb, preset="night", mask=None):
    """Deterministic state grade (no redraw). night: darker and bluer."""
    a = to_array(rgb)
    lab = rgb_to_lab(a).astype(np.float64)
    if preset == "night":
        lab[..., 0] = lab[..., 0] * 0.58
        lab[..., 1] = lab[..., 1] * 0.75 + 2.0
        lab[..., 2] = lab[..., 2] * 0.6 - 14.0
    elif preset == "storm":
        lab[..., 0] = lab[..., 0] * 0.75
        lab[..., 1] *= 0.6
        lab[..., 2] = lab[..., 2] * 0.7 - 6.0
    elif preset == "dawn":
        lab[..., 0] = np.minimum(100, lab[..., 0] * 1.05 + 3)
        lab[..., 1] += 4
        lab[..., 2] += 8
    out = lab_to_rgb(lab)
    if mask is not None:
        m = (np.asarray(mask) > 0.5)[..., None]
        out = np.where(m, out, a)
    return out


def perturb(rgb, kind):
    """Synthetic perturbations for the profile sensitivity test (no generation)."""
    a = to_array(rgb)
    if kind == "hue+10":
        lab = rgb_to_lab(a).astype(np.float64)
        ang = math.radians(10)
        A, B = lab[..., 1].copy(), lab[..., 2].copy()
        lab[..., 1] = A * math.cos(ang) - B * math.sin(ang)
        lab[..., 2] = A * math.sin(ang) + B * math.cos(ang)
        return lab_to_rgb(lab)
    if kind == "exposure-20":
        return linear_to_srgb(srgb_to_linear(a) * 0.8)
    if kind == "crop10":
        h, w = a.shape[:2]
        dy, dx = int(h * 0.05), int(w * 0.05)
        return resize_to(a[dy:h - dy, dx:w - dx], (h, w))
    if kind == "flip":
        return a[:, ::-1].copy()
    raise ValueError(kind)


def to_uint8(a):
    return (np.clip(np.asarray(a), 0, 1) * 255 + 0.5).astype(np.uint8)
