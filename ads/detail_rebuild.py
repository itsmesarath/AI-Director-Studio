"""Tracked Anime-Realistic detail pass. Coordinates are in the H3 frame, never the source portrait."""

import math
import subprocess
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

INK = (38, 21, 32)
S = 4


def center(box):
    x, y, w, h = box
    return np.array([x + w * 0.5, y + h * 0.5])


def pigment(rgb, scale=1, add=0):
    return tuple(np.clip(np.array(rgb) * scale + add, 0, 255).astype(int).tolist())


def linked(rows, hits, width, height, actors):
    out = []
    for i, actor in enumerate(actors):
        frames = []
        for row, detections in zip(rows, hits):

            def candidates(label, score):
                return [
                    np.array(box, dtype=float)
                    for kind, c, *box in detections
                    if kind == label and c >= score
                ]

            def near(box, bone):
                return np.linalg.norm((center(box) - np.array(row[i][bone][:2]) * [width, height]) / height)

            def owner(box):
                return min(
                    range(len(row)),
                    key=lambda j: abs(row[j]["Hips"][0] * width - center(box)[0]),
                )

            face = min(
                (
                    b
                    for b in candidates("face", 0.23)
                    if owner(b) == i and near(b, "Face") < 0.13 and 0.5 < b[2] / b[3] < 1.4 and b[2] >= 34
                ),
                key=lambda b: near(b, "Face"),
                default=None,
            )
            data = {}
            if face is not None:
                x, y, w, h = face

                def local(b):
                    return (center(b) - [x, y]) / [w, h]

                eyes = []
                for sign in (-1, 1):
                    eye = next(
                        (
                            b
                            for b in candidates("eye", 0.16)
                            if 0.09 < b[2] / w < 0.39
                            and 0.15 < local(b)[1] < 0.69
                            and 0.015 < (local(b)[0] - 0.5) * sign < 0.57
                        ),
                        None,
                    )
                    if eye is not None:
                        eyes.append(center(eye))
                data["face"] = face
                if (
                    len(eyes) == 2
                    and 0.29 * w < eyes[1][0] - eyes[0][0] < 0.76 * w
                    and abs(eyes[1][1] - eyes[0][1]) < 0.13 * h
                ):
                    data["eyes"] = np.array(eyes)
                mouth = next(
                    (
                        b
                        for b in candidates("mouth", 0.18)
                        if 0.13 < b[2] / w < 0.75 and 0.59 < local(b)[1] < 0.89 and 0.2 < local(b)[0] < 0.8
                    ),
                    None,
                )
                if mouth is not None:
                    data["mouth"] = center(mouth)
                for side, bone in ((1, "LeftHand"), (-1, "RightHand")):
                    hand = next(
                        (
                            b
                            for b in candidates("hand", 0.22)
                            if owner(b) == i
                            and (center(b)[0] - x - 0.5 * w) * side > 0.33 * w
                            and near(b, bone) < 0.205
                            and 0.21 * w < b[2] < 1.12 * w
                            and 0.21 * h < b[3] < 1.19 * h
                            and center(b)[1] > y + 0.26 * h
                        ),
                        None,
                    )
                    if hand is not None:
                        data[bone] = hand
                watch = next(
                    (b for b in candidates("wristwatch", 0.35) if owner(b) == i and b[3] < 0.6 * h),
                    None,
                )
                if watch is not None:
                    data["watch"] = watch
            frames.append(data)
        # A long box between two compact palm observations may include the sleeve.
        for key in ("LeftHand", "RightHand"):
            sizes = [f[key][3] for f in frames if key in f]
            if not sizes:
                continue
            typical = np.percentile(sizes, 65)
            for j, f in enumerate(frames):
                if key not in f or f[key][3] < typical * 1.63:
                    continue
                if j and j + 1 < len(frames) and key in frames[j - 1] and key in frames[j + 1]:
                    prev, nxt = frames[j - 1][key], frames[j + 1][key]
                    if max(prev[3], nxt[3]) <= typical * 1.4 and abs(prev[1] - nxt[1]) < typical * 0.5:
                        f[key][3] = (prev[3] + nxt[3]) / 2
                        continue
                del f[key]
        # Stabilize neural landmark jitter relative to the moving face. Never move a hand across a missing observation.
        for key in ["eyes", "mouth"]:
            ids = [j for j, f in enumerate(frames) if key in f]
            if not ids:
                continue
            local = np.array(
                [(frames[j][key] - frames[j]["face"][:2]) / frames[j]["face"][2:] for j in ids]
            )
            local = ndi.median_filter(local, size=(3,) + (1,) * (local.ndim - 1), mode="nearest")
            for j, f in enumerate(frames):
                if "face" not in f:
                    continue
                k = int(np.argmin(np.abs(np.array(ids) - j)))
                if abs(j - ids[k]) <= 3:
                    f[key] = f["face"][:2] + local[k] * f["face"][2:]
        out.append(frames)
    return out


class Cel:
    """Supersampled local ink and fill primitives."""

    def __init__(self, img, x, y):
        self.x = x
        self.y = y
        self.base = img
        self.layer = Image.new("RGBA", (img.width * S, img.height * S))
        self.d = ImageDraw.Draw(self.layer)

    def pt(self, p):
        return (round((p[0] - self.x) * S), round((p[1] - self.y) * S))

    def fill(self, pts, col):
        self.d.polygon([self.pt(p) for p in pts], fill=col)

    def oval(self, x, y, rx, ry, col):
        self.d.ellipse([self.pt((x - rx, y - ry)), self.pt((x + rx, y + ry))], fill=col)

    def line(self, pts, size, col=INK):
        self.d.line(
            [self.pt(p) for p in pts],
            fill=col,
            width=max(1, round(size * S)),
            joint="curve",
        )

    def finish(self):
        return Image.alpha_composite(
            self.base.convert("RGBA"),
            self.layer.resize(self.base.size, Image.Resampling.LANCZOS),
        ).convert("RGB")


def face(frame, f, actor, i, n, partner, opts):
    if "eyes" not in f or "face" not in f:
        return False
    design = actor["character"][0]
    if design.get("glasses"):
        return False
    x, y, w, h = f["face"]

    eyes = f["eyes"]
    mid = eyes.mean(0)
    span = np.linalg.norm(eyes[1] - eyes[0])
    if not 0.32 * w < span < 0.69 * w:
        return False
    child = design["headScale"] > 0.72
    moustache = design.get("facialHair") == "moustache"
    lip = f.get("mouth", mid + [0, 0.31 * h])
    if not 0.19 * h < lip[1] - mid[1] < 0.48 * h:
        lip = mid + [0, 0.31 * h]
    bounds = tuple(round(q) for q in (x - 0.14 * w, y, x + 1.14 * w, y + h))
    patch = frame.crop(bounds)
    pix = np.asarray(patch).astype(float)
    yy, xx = np.indices(pix.shape[:2])
    xx += bounds[0]
    yy += bounds[1]
    core = (abs(xx - mid[0]) < w * 0.26) & (abs(yy - (mid[1] + 0.16 * h)) < 0.09 * h)
    if core.sum() < 16:
        return False
    skin = np.percentile(pix[core], 68, axis=0)
    if skin[0] < 65 or skin[0] < skin[2] * 0.94:
        return False
    # Softly remove damaged ink only inside the identified features, leaving the face contour and hair intact.
    shade = np.clip((xx - mid[0]) / (0.55 * w), -1, 1)
    tone = skin[None, None, :] * (1 + (0.018 if child else 0.068) * shade[:, :, None])

    def oval(cx, cy, rx, ry):
        return ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 < 1

    mask = oval(*lip, w * (0.335 if moustache else 0.19), h * (0.143 if moustache else 0.112))
    for ex, ey in eyes:
        mask |= oval(ex, ey - 0.035 * h, w * 0.211, h * (0.18 if child else 0.165))
    # Protect the hairline and outline of the head, especially when the far eye is foreshortened.
    margin = np.minimum(xx - (x + 0.015 * w), x + w * 0.99 - xx)
    mask = ndi.gaussian_filter(mask.astype(float), max(1, h * 0.014)) * np.clip(margin / (w * 0.06), 0, 1)
    patch = Image.fromarray(np.clip(pix + (tone - pix) * mask[:, :, None], 0, 255).astype(np.uint8))
    c = Cel(patch, *bounds[:2])
    u = i / (n - 1)
    look = math.sin(math.pi * max(0, min(1, (u - 0.18) / 0.78))) ** 2 if opts["gaze"] else 0
    blink = 0
    if opts["blink"] and design.get("blink"):
        blink = max(0, 1 - abs(i - round((0.21 if child else 0.39) * (n - 1))) / 2.3)
    mood = 1 if design.get("finish") == "smile" else 0
    smile = 0.36 + 0.64 * mood * min(1, max(0, (u - 0.32) / 0.43))
    eye_color = tuple(bytes.fromhex(design["eyes"].lstrip("#")))
    for j, (ex, ey) in enumerate(eyes):
        side = 2 * j - 1
        radius = span * (0.238 if child else 0.252)
        radius *= np.clip(1 - (mid[0] - x - w * 0.5) / w * side * 0.75, 0.74, 1.12)
        top = radius * (0.79 if child else 0.43)
        bottom = top * 0.9

        def arc(t, upper):
            lift = math.sqrt(max(0, 1 - t * t))
            return (
                ex + t * radius,
                ey
                - side * t * radius * 0.11
                + (((-top if upper else bottom) * (1 - blink)) + 0.24 * radius * blink) * lift,
            )

        ts = np.linspace(-1, 1, 25)
        lid = [arc(t, True) for t in ts]
        under = [arc(t, False) for t in ts]
        if blink < 0.94:
            c.fill(lid + under[::-1], (255, 244, 238) if child else (227, 203, 195))
            iris = radius * (0.665 if child else 0.485)
            cx = ex + partner[0] * radius * look * 0.32
            cy = ey + partner[1] * radius * look * 0.22 - 0.06 * radius
            # Clip iris and paired catchlights to the animated eyelid.
            iris_layer = Cel(patch, *bounds[:2])
            iris_layer.oval(cx, cy, iris, iris * 1.12, INK)
            iris_layer.oval(
                cx,
                cy + iris * 0.09,
                iris * 0.85,
                iris * 0.91,
                pigment(eye_color, 1.25, 12),
            )
            iris_layer.oval(cx, cy - iris * 0.16, iris * 0.54, iris * 0.79, (27, 19, 32))
            iris_layer.oval(
                cx - iris * 0.39,
                cy - iris * 0.44,
                iris * 0.22,
                iris * 0.22,
                (255, 255, 248),
            )
            iris_layer.oval(
                cx + iris * 0.38,
                cy + iris * 0.48,
                iris * 0.13,
                iris * 0.1,
                (255, 201, 138),
            )
            clip = Image.new("L", c.layer.size)
            ImageDraw.Draw(clip).polygon([c.pt(q) for q in lid + under[::-1]], fill=255)
            clipped = Image.new("RGBA", c.layer.size)
            clipped.paste(iris_layer.layer, (0, 0), clip)
            c.layer.alpha_composite(clipped)
        c.line(lid, radius * 0.19)
        c.line(under[1:9] if side < 0 else under[-9:-1], radius * 0.095)
        brow = [
            (
                ex + radius * t * 1.19,
                ey - top - radius * (0.46 + 0.25 * (1 - t * t) + side * t * 0.025),
            )
            for t in ts
        ]
        c.line(brow, radius * (0.12 if child else 0.37), pigment(INK, 1.3))
    lx, ly = lip
    if moustache:
        c.fill(
            [
                (lx + w * a, ly + h * b)
                for a, b in [
                    (-0.26, 0.012),
                    (-0.21, -0.055),
                    (-0.06, -0.097),
                    (0, -0.078),
                    (0.06, -0.097),
                    (0.21, -0.055),
                    (0.26, 0.012),
                    (0.12, -0.007),
                    (0, -0.019),
                    (-0.12, -0.007),
                ]
            ],
            (36, 21, 28),
        )
        ly += h * 0.042
    lips = [(lx + q * w * 0.115, ly + h * 0.033 * smile * (1 - q * q)) for q in np.linspace(-1, 1, 17)]
    c.line(lips, w * 0.016, (76, 30, 39))
    if not child:
        c.line(
            [(lx - w * 0.034, ly + h * 0.067), (lx + w * 0.04, ly + h * 0.067)],
            w * 0.012,
            pigment(skin, 0.69),
        )
    frame.paste(c.finish(), bounds[:2])
    return True


def hand(frame, opening, f, bone, plate_bg):
    if bone not in f or "face" not in f:
        return False
    box = f[bone]
    x, y, w, h = box
    fx, fy, fw, fh = f["face"]
    side = 1 if bone == "LeftHand" else -1
    raised = (y < fy + 1.87 * fh or (w > 1.3 * h and y < fy + 2.18 * fh)) and (
        h < 0.82 * fh or w > 0.54 * fw
    )
    if raised and (w / h < 0.54 or w / h > 1.82):
        return False
    # Keep a neural watch detection completely outside the replacement.
    watch = f.get("watch")
    if (
        watch is not None
        and abs(center(watch)[0] - x - w * 0.5) < w * 0.78
        and y < watch[1] + watch[3] < y + 0.46 * h
    ):
        h -= watch[1] + watch[3] - y
        y = watch[1] + watch[3]
    c0 = np.array([x + w * 0.5, y + h * 0.5])
    length = max(w, h)
    if length < 23 or length > 1.23 * fh:
        return False
    radius = round(length * 1.14)
    x0, y0 = np.rint(c0 - radius).astype(int).tolist()
    extent = (x0, y0, x0 + 2 * radius, y0 + 2 * radius)
    if x0 < 0 or y0 < 0 or extent[2] > frame.width or extent[3] > frame.height:
        return False
    patch = frame.crop(extent)
    pix = np.asarray(patch).astype(float)
    yy, xx = np.indices(pix.shape[:2])
    xx += x0
    yy += y0
    dx = xx - c0[0]
    dy = yy - c0[1]
    core = (abs(dx) < 0.26 * w) & (abs(dy) < 0.2 * h)
    # A spread hand can be mostly background. Estimate the palette from the warm
    # foreground cluster, then validate its area against the detected rectangle.
    sample = core & (pix[:, :, 0] - pix[:, :, 1] > 18) & (pix[:, :, 0] - pix[:, :, 2] > 3)
    if sample.sum() < max(8, 0.035 * w * h):
        return False
    skin = np.percentile(pix[sample], 64, axis=0)
    if skin[0] < 72 or skin[0] - skin[1] < 16 or skin[0] - skin[2] < 4:
        return False
    red = (
        (pix[:, :, 0] > skin[0] * 0.63)
        & (pix[:, :, 0] - pix[:, :, 1] > 19)
        & (pix[:, :, 0] - pix[:, :, 2] > 3)
    )
    red &= np.linalg.norm(pix - skin, axis=-1) < max(51, skin[0] * 0.38)
    face_zone = (xx > fx - 3) & (xx < fx + fw + 3) & (yy < fy + fh + 2)
    red &= ~face_zone
    if raised:
        # Locate the wrist from the incoming forearm in a ring outside the neural hand box.
        ring = (dx * dx + dy * dy > (length * 0.61) ** 2) & (dx * dx + dy * dy < (length * 0.92) ** 2)
        inward = red & ring & (dx * side < 0.36 * length) & (dy > -0.51 * length)
        if inward.sum() < 0.028 * length**2:
            return False
        axis = -np.array([np.median(dx[inward]), np.median(dy[inward])])
        if np.linalg.norm(axis) < length * 0.32:
            return False
        axis /= np.linalg.norm(axis)
    else:
        axis = np.array([side * 0.4, 1.0]) if h < 0.55 * fh else np.array([-0.13, 1.0])
        axis /= np.linalg.norm(axis)
    cross = np.array([-axis[1], axis[0]])
    along = dx * axis[0] + dy * axis[1]
    across = dx * cross[0] + dy * cross[1]
    at_wrist = red & (along > -0.44 * length) & (along < -0.31 * length) & (abs(across) < length * 0.43)
    if at_wrist.sum() < 6:
        return False
    offset = float(np.median(across[at_wrist]))
    if abs(offset) > length * 0.31:
        return False
    wrist = c0 + cross * offset - axis * length * 0.38
    size = min(length, 0.65 * fh) * 0.93 if raised else length * 0.91
    wrist_radius = 0.15
    if not raised and h > 0.56 * fh:
        strip = red & (yy >= y + 0.055 * h) & (yy <= y + 0.15 * h) & (abs(dx) < 0.54 * w)
        if strip.sum() < 8:
            return False
        a1, a2 = np.percentile(xx[strip], [2, 98])
        wrist = np.array([0.5 * (a1 + a2), y + 0.115 * h])
        wrist_radius = float(np.clip((a2 - a1 + 1) / size * 0.53, 0.13, 0.245))
    if raised:
        # A lifted hand can rotate independently of the forearm.
        axis = axis + np.array([-offset / length, -0.24])
        axis /= np.linalg.norm(axis)
    elif h > 0.54 * fh:
        axis = np.array([np.clip((c0[0] - wrist[0]) / size * 2, -0.39, 0.39), 1.0])
        axis /= np.linalg.norm(axis)
    cross = np.array([-axis[1], axis[0]])
    width_scale = np.clip(np.ptp(across[at_wrist]) / (0.35 * size), 0.86, 1.17)
    # Clean only the old hand silhouette and its thin ink outline.
    inside = (abs(dx) < 0.54 * w + 1) & (abs(dy) < 0.54 * h + 1)
    old = red & inside & (along > -0.36 * length)
    if old.sum() < w * h * 0.082:
        return False
    erase = ndi.binary_dilation(ndi.binary_fill_holes(old), iterations=max(4, round(length * 0.095)))
    erase |= inside & (along > -0.23 * length) & (abs(across) < length * 0.61)
    # Preserve the incoming forearm while removing stray ink beside the wrist.
    erase &= ~face_zone & (
        (along > -0.34 * length) | ((along > -0.5 * length) & (abs(across - offset) > 0.205 * size))
    )
    if not raised and h > 0.56 * fh:
        erase |= inside & (yy > wrist[1] + 1)
    if watch is not None:
        a, b, u, v = watch
        erase &= ~((xx >= a - 2) & (xx <= a + u + 2) & (yy >= b - 2) & (yy <= b + v + 2))
    if raised and y < fy + 1.48 * fh:
        bg = np.asarray(opening.crop(extent))
    elif plate_bg is not None:
        bg = np.asarray(plate_bg.crop(extent)).astype(float)
        # Match the empty plate to the exposure beside the arm.
        border = (
            (abs(dx) > 0.55 * w)
            & (abs(dx) < 0.8 * w)
            & (abs(dy) < 0.44 * h)
            & (pix[:, :, 1] > pix[:, :, 0] + 5)
        )
        if border.sum() > 24:
            bg = np.clip(
                bg + np.clip(np.median(pix[border] - bg[border], axis=0), -35, 35),
                0,
                255,
            )
        erase &= ~((pix[:, :, 2] > pix[:, :, 0] + 14) & (pix[:, :, 0] > 40))
    else:
        # Extrapolate neighbouring background on either side of a resting hand.
        holes = ndi.binary_dilation(
            erase | old | (inside & red) | (inside & (along > -0.39 * length)),
            iterations=6,
        )
        idx = ndi.distance_transform_edt(holes, return_distances=False, return_indices=True)
        bg = ndi.gaussian_filter(pix[tuple(idx)], (1.6, 1.6, 0))
    alpha = ndi.gaussian_filter(erase.astype(float), 0.8)[:, :, None]
    pix = pix + (bg - pix) * alpha
    patch = Image.fromarray(pix.astype(np.uint8))
    cel = Cel(patch, x0, y0)
    orientation = side if raised else -side

    def point(a, z, depth=0):
        # Local palm coordinates with slight foreshortening around the long axis.
        turn = 0.32 if raised else 0.48
        width = (a * math.cos(turn) + depth * math.sin(turn)) * width_scale
        return wrist + size * (cross * width * orientation + axis * z)

    def plate(pts, col):
        cel.fill([point(*p) for p in pts], col)

    base = pigment(skin)
    shade = pigment(skin, 0.84)
    light = pigment(skin, 1, 7)
    line = pigment(skin, 0.33, 5)

    def finger(path, radii):
        # Tapered articulated segments with rounded knuckles and fingertips.
        verts = [point(*v) for v in path]

        def tube(extra, col):
            for a, b, r0, r1 in zip(verts, verts[1:], radii, radii[1:]):
                normal = np.array([b[1] - a[1], a[0] - b[0]])
                normal /= max(0.01, np.linalg.norm(normal))
                r0 = r0 * size + extra
                r1 = r1 * size + extra
                cel.fill(
                    [
                        a + normal * r0,
                        b + normal * r1,
                        b - normal * r1,
                        a - normal * r0,
                    ],
                    col,
                )
                cel.oval(*b, r1, r1, col)

        tube(max(0.8, 0.017 * size), line)
        tube(0, base)
        cel.line([v + cross * 0.023 * size for v in verts], max(0.45, size * 0.012), light)

    for j in (3, 2, 1, 0):
        start = (j - 1.5) * 0.117
        spread = (j - 1.5) * (0.127 if raised else 0.009)
        long = [0.43, 0.47, 0.42, 0.33][j] if raised else [0.334, 0.39, 0.336, 0.248][j]
        z = 0.407 - abs(j - 1) * 0.025
        path = [
            (
                start + spread * t,
                z + long * t - (0.012 if raised else 0.042) * t * t,
                (0.015 if raised else -0.13) * t * t,
            )
            for t in (0, 0.44, 0.77, 1)
        ]
        radius = [0.05, 0.05, 0.047, 0.042][j]
        finger(path, [radius * 1.14, radius, radius * 0.92, radius * 0.77])
    thumb = (
        [
            (-0.148, 0.105, 0),
            (-0.249, 0.217, -0.04),
            (-0.35, 0.308, -0.03),
            (-0.433, 0.378, 0),
        ]
        if raised
        else [
            (-0.14, 0.11, 0),
            (-0.244, 0.27, -0.04),
            (-0.263, 0.421, -0.02),
            (-0.238, 0.535, -0.06),
        ]
    )
    finger(thumb, [0.073, 0.067, 0.059, 0.049])
    wrist_radius /= width_scale
    palm = [
        (-wrist_radius, -0.043),
        (-0.171, 0.125),
        (-0.234, 0.23),
        (-0.222, 0.389),
        (-0.12, 0.451),
        (0.045, 0.469),
        (0.205, 0.4),
        (0.221, 0.231),
        (wrist_radius, -0.043),
    ]
    plate(palm, base)
    plate(
        [
            (0.12, -0.035),
            (0.145, 0.26),
            (0.106, 0.397),
            (0.191, 0.388),
            (0.221, 0.231),
            (0.165, -0.066),
        ],
        shade,
    )
    for path in [palm[:2], palm[-3:]]:
        cel.line([point(*v) for v in path], max(0.8, 0.017 * size), line)
    if raised:
        cel.line(
            [point(*v) for v in [(-0.192, 0.24), (-0.104, 0.198), (-0.065, 0.11)]],
            size * 0.013,
            pigment(skin, 0.68),
        )
    rendered = cel.finish()
    if watch is not None:
        a, b, u, v = np.rint(watch).astype(int)
        if abs(a + u / 2 - c0[0]) < w * 0.8:
            area = (a - 2, b - 2, a + u + 2, b + v)
            rendered.paste(frame.crop(area), (a - 2 - x0, b - 2 - y0))
    frame.paste(rendered, extent[:2])
    return True


def repair(frame, opening, tracks, actors, i, opts, plate_bg=None):
    done = []
    for j, actor in enumerate(actors):
        f = tracks[j][i]
        partner = (0, 0)
        if len(actors) == 2:
            other = actors[1 - j]
            partner = (
                np.sign(other["start"][0] - actor["start"][0]),
                np.sign(actor["height"] - other["height"]),
            )
        if opts["hands"]:
            for bone in ("LeftHand", "RightHand"):
                if hand(frame, opening, f, bone, plate_bg):
                    done.append((j, bone))
        if opts["face"] and face(frame, f, actor, i, len(tracks[j]), partner, opts):
            done.append((j, "face"))
    return done


def run(video, size, plate, rows, hits, actors, opts, d, ffmpeg, guard):
    w, h = size
    tracks = linked(rows, hits, w, h, actors)
    with Image.open(plate) as im:
        background = im.convert("RGB").resize(size, Image.Resampling.LANCZOS)
    records = {}
    for j in range(len(actors)):
        for part in ("face", "LeftHand", "RightHand"):
            if opts["face" if part == "face" else "hands"]:
                records[j, part] = []
    cmd = [
        ffmpeg,
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(video),
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    with subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as movie:
        for i in range(len(rows)):
            if not i % 12:
                guard(i)
            pixels = movie.stdout.read(w * h * 3)
            if len(pixels) != w * h * 3:
                raise ValueError("Incomplete source frames.")
            frame = Image.frombytes("RGB", size, pixels)
            if i == 0:
                opening = frame.copy()
            for item in repair(frame, opening, tracks, actors, i, opts, background):
                records[item].append(i)
            frame.save(d / f"frame{i:04d}.png", compress_level=1)
        if movie.stdout.read(1) or movie.wait():
            raise ValueError("Source length no longer matches Blender.")
    result = []
    for (j, key), indices in records.items():
        missing = sorted(set(range(len(rows))) - set(indices))
        boxes = [tracks[j][i][key] for i in indices]
        bounds = None
        if boxes:
            x, y, a, b = np.transpose(boxes)
            bounds = [
                float(np.clip(v, 0, 1)) for v in (min(x) / w, min(y) / h, max(x + a) / w, max(y + b) / h)
            ]
        result.append(
            dict(
                actor=actors[j]["character"][0]["name"],
                region=key,
                frames=len(indices),
                skipped=missing,
                box=bounds,
                inspect=sorted(set(missing[:3] + indices[:: max(1, len(indices) // 3)][:3])),
            )
        )
    if not any(r["frames"] for r in result):
        raise ValueError("No matching visible details. Try a closer, unobstructed performance.")
    return result
