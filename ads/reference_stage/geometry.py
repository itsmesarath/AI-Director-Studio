"""Local meshes and road coordinates. Metres, Z up, vehicle forward along X."""

from math import cos, sin, pi
import numpy as np, random, functools

V = lambda *x: np.array(x, float)
X, Y, Z = np.eye(3)
I = np.eye(4)


def T(x=0, y=0, z=0):
    m = I.copy()
    m[:3, 3] = (x, y, z)
    return m


def R(a, axis=2):
    m = I.copy()
    i, j = (axis + 1) % 3, (axis + 2) % 3
    m[i, i] = m[j, j] = cos(a)
    m[i, j] = -sin(a)
    m[j, i] = sin(a)
    return m


def unit(x):
    return x / max(1e-8, np.linalg.norm(x))


def ease(a, b, t):
    x = max(0, min(1, (t - a) / (b - a)))
    return x * x * (3 - 2 * x)


def axes(h):
    return V(cos(h), sin(h), 0), V(-sin(h), cos(h), 0)


rad = 45.0
turn = 2.76
end = turn * rad


def road(s):
    a = min(turn, max(0, s / rad))
    f, l = axes(-a)
    pos = rad * l + f * (s - a * rad)
    # exit crests beyond the camera and disappears down a slope
    d = max(0, s - end - 31)
    z = -0.004 * d * d if d < 25 else -2.5 - 0.20 * (d - 25)
    return pos + Z * z, f, l


@functools.lru_cache(None)
def rgb(c):
    return tuple(x / 255 for x in bytes.fromhex(c)) if isinstance(c, str) else c


def tone(c, k):
    return tuple(min(1, v * k) for v in rgb(c))


class Geo:
    def __init__(self):
        self.verts = []

    def tri(self, a, b, c, col):
        self.verts.extend([(*v, *rgb(col)) for v in (a, b, c)])

    def q(self, a, b, c, d, col):
        self.tri(a, b, c, col)
        self.tri(a, c, d, col)

    def bridge(self, u, v, c, closed=True):
        for j in range(len(u) if closed else len(u) - 1):
            k = (j + 1) % len(u)
            self.q(u[j], u[k], v[k], v[j], c[j % len(c)] if isinstance(c, list) else c)

    def box(self, p, size, c, m=I):
        x, y, z = np.array(size) / 2

        def side(d):
            return [
                (m @ V(*np.add(p, (u, v, d)), 1))[:3]
                for u, v in [(-x, -y), (x, -y), (x, y), (-x, y)]
            ]

        a, b = side(-z), side(z)
        self.q(*a, tone(c, 0.56))
        self.q(*b, tone(c, 1.09))
        self.bridge(a, b, [tone(c, k) for k in [1, 0.89, 0.84, 0.74]])

    def tube(self, a, b, r, c, n=8, r2=None):
        a, b = V(*a), V(*b)
        d = unit(b - a)
        u = unit(np.cross(d, Z if abs(d[2]) < 0.9 else Y))
        v = np.cross(d, u)
        ring = [cos(i * 2 * pi / n) * u + sin(i * 2 * pi / n) * v for i in range(n)]
        x = [a + r * w for w in ring]
        y = [b + (r if r2 is None else r2) * w for w in ring]
        self.bridge(
            x, y, [tone(c, 0.88 + 0.13 * cos(i * 2 * pi / n)) for i in range(n)]
        )
        for i in range(n):
            self.tri(y[i - 1], y[i], b, c)
            self.tri(x[i], x[i - 1], a, c)

    def mesh(self):
        return np.array(self.verts, "f4")


def coupe():
    g = Geo()
    # Loft separate shoulders, sill, bonnet and glasshouse.
    white = "fff4e2"
    dark = "202438"
    glass = "283852"
    sections = [
        (-2.27, 0.77, 0.75),
        (-2.13, 0.91, 0.85),
        (-1.64, 0.94, 0.87),
        (-0.98, 0.93, 0.84),
        (0.7, 0.925, 0.83),
        (1.54, 0.935, 0.786),
        (2.08, 0.88, 0.685),
        (2.26, 0.78, 0.563),
    ]

    def shell(x, w, h):
        side = [
            (0, h),
            (0.70 * w, h - 0.015),
            (0.94 * w, h - 0.06),
            (w, h - 0.155),
            (w, 0.39),
            (0.96 * w, 0.30),
            (0.98 * w, 0.17),
            (0.84 * w, 0.136),
            (0, 0.14),
        ]
        return [V(x, y, z) for y, z in side] + [
            V(x, -y, z) for y, z in side[1:-1][::-1]
        ]

    for left, right in zip(sections, sections[1:]):
        colors = [
            white,
            "ffebcf",
            "dedbe0",
            "ebe4df",
            "bdc0d0",
            "ddddea",
            "999eb7",
            "303346",
        ]
        g.bridge(shell(*left), shell(*right), colors + colors[::-1])
    for row in [sections[0], sections[-1]]:
        v = shell(*row)
        for i in range(len(v)):
            g.tri(v[i - 1], v[i], V(row[0], 0, 0.44), "ded8d9")
    for s in (-1, 1):
        # body details
        g.box((-0.06, s * 0.938, 0.218), (1.96, 0.053, 0.1), "d5d6e5")
        g.box((-0.6, s * 0.944, 0.734), (0.185, 0.021, 0.037), "41455a")
        g.box((-0.84, s * 0.94, 0.531), (0.012, 0.009, 0.485), "817e8e")
        g.box((0.82, s * 0.941, 0.52), (0.011, 0.013, 0.43), "817e8e")
        g.box((0.65, s * 0.989, 0.86), (0.16, 0.18, 0.082), white)
        g.box((0.56, s * 0.988, 0.866), (0.014, 0.15, 0.058), glass)
        for x in [-1.32, 1.34]:
            for i in range(16):
                f = lambda a, r: V(x + r * cos(a), s * 0.948, 0.314 + r * sin(a))
                a = i * pi / 16
                b = a + pi / 16
                g.q(f(a, 0.36), f(b, 0.36), f(b, 0.39), f(a, 0.39), "adb1c3")
            g.tube((x, s * 0.91, 0.333), (x, s * 0.95, 0.333), 0.358, "161928", 28)
        g.box((-2.277, s * 0.51, 0.638), (0.047, 0.579, 0.17), "461829")
        g.box((-2.307, s * 0.51, 0.633), (0.025, 0.55, 0.124), "e1272b")
        g.box((-2.324, s * 0.708, 0.637), (0.012, 0.106, 0.102), "fd7327")
        g.box((-2.33, s * 0.467, 0.66), (0.012, 0.35, 0.024), "ff9c6c")
        g.box((2.26, s * 0.518, 0.494), (0.04, 0.44, 0.121), dark)
        g.box((2.287, s * 0.524, 0.494), (0.024, 0.394, 0.091), "ffebb3")
        g.box((2.086, s * 0.775, 0.265), (0.292, 0.18, 0.083), "242538")
    g.box((2.269, 0, 0.303), (0.048, 0.89, 0.109), dark)
    g.box((-2.291, 0, 0.344), (0.025, 0.36, 0.19), "fff1dc")
    g.box((-2.25, 0, 0.83), (0.18, 1.734, 0.055), white)
    g.box((-2.236, 0, 0.791), (0.07, 1.66, 0.038), dark)
    g.tube((-2.22, 0.55, 0.163), (-2.392, 0.55, 0.163), 0.092, "737181", 14)
    g.tube((-2.391, 0.55, 0.163), (-2.396, 0.55, 0.163), 0.072, "101326", 14)
    # side windows
    sides = [
        (-1.74, 0.81, 0.787, 0.81),
        (-1.14, 0.786, 1.112, 0.698),
        (-0.684, 0.787, 1.278, 0.605),
        (0.316, 0.778, 1.263, 0.611),
        (1.064, 0.765, 0.8, 0.767),
    ]

    def ring(x, w, z, t):
        return [
            V(x, w, 0.783),
            V(x, t, z),
            V(x, 0, z + 0.023),
            V(x, -t, z),
            V(x, -w, 0.783),
        ]

    for i, (l, r) in enumerate(zip(sides, sides[1:])):
        roof = white if i == 2 else ["31415e", "26344f", "273c57", "384a63"][i]
        side = white if i == 0 else "243349"
        g.bridge(ring(*l), ring(*r), [side, roof, roof, side], False)
        for sign in (-1, 1):
            a, b = (0, 1) if sign > 0 else (4, 3)
            g.tube(ring(*l)[a], ring(*r)[a], 0.027, dark)
            g.tube(ring(*l)[b], ring(*r)[b], 0.035, white)
            if i < 3:
                g.tube(
                    ring(*l)[a],
                    ring(*l)[b],
                    0.052 if i == 1 else 0.027,
                    white if i == 1 else dark,
                )
    for sign in (-1, 1):
        g.tube((-0.6, sign * 0.787, 0.79), (-0.47, sign * 0.625, 1.264), 0.036, dark)
    return g


def tire(i):
    g = Geo()
    s = 1 if i % 2 == 0 else -1
    g.tube((0, -0.137, 0), (0, 0.137, 0), 0.323, "151727", 28)

    def hub(a, b, r, c):
        g.tube((0, s * a, 0), (0, s * b, 0), r, c, 28)

    hub(0.136, 0.149, 0.257, "af8658")
    hub(0.148, 0.151, 0.22, "282537")
    hub(0.15, 0.153, 0.158, "625969")
    for k in range(5):
        g.box(
            (0.111, s * 0.16, 0), (0.211, 0.038, 0.06), "ae7b46", R(2 * pi * k / 5, 1)
        )
    hub(0.151, 0.181, 0.074, "edba79")
    hub(0.179, 0.184, 0.042, "382d35")
    return g


def inside():
    g = Geo()
    g.box((0.92, 0, 0.529), (1.2, 2.52, 0.493), "222c40")
    g.box((0.91, 0, 0.774), (1.14, 2.54, 0.044), "414862")
    g.box((0.31, 0, 0.706), (0.03, 2.33, 0.047), "555163")
    g.box((0.545, -0.394, 0.821), (0.269, 0.638, 0.178), "171e30")
    g.box((0.54, -0.394, 0.916), (0.33, 0.56, 0.035), "303144")
    for y in (0.045, 0.165, 0.67):
        g.box((0.292, y, 0.685), (0.035, 0.107, 0.079), "101525")
        for j in range(4):
            g.box((0.27, y, 0.66 + j * 0.015), (0.012, 0.103, 0.005), "4a4756")
    for y, r in [(-0.304, 0.073), (-0.473, 0.073), (-0.591, 0.033), (-0.196, 0.032)]:
        g.tube((0.428, y, 0.83), (0.378, y, 0.83), r, "0e1020", 24)
        for j in range(17):
            a = -0.75 + j * 0.283
            g.tube(
                (0.376, y + 0.86 * r * cos(a), 0.83 + 0.86 * r * sin(a)),
                (0.376, y + 0.72 * r * cos(a), 0.83 + 0.72 * r * sin(a)),
                0.002,
                "ffbf55",
                4,
            )
        g.tube(
            (0.368, y, 0.83), (0.368, y + 0.29 * r, 0.83 + 0.64 * r), 0.0025, "fa5927"
        )
    for i in [-1, 1]:
        g.tube((0.12, i * 0.586, 1.435), (0.785, i * 1.22, 0.69), 0.083, "151b29")
        g.tube((0.128, i * 0.56, 1.407), (0.768, i * 1.195, 0.69), 0.03, "40364a")
    g.box((0.22, 0, 1.493), (0.58, 2, 0.119), "14182a")
    g.box((0.232, 0.026, 1.354), (0.072, 0.326, 0.086), "101528")
    g.box((0.193, 0.026, 1.353), (0.008, 0.296, 0.057), "455069")
    g.box((0.195, 0.017, 1.402), (0.035, 0.047, 0.09), "161827")
    wh = Geo()
    for i in range(30):
        pt = lambda j: V(0, 0.177 * cos(2 * pi * j / 30), 0.177 * sin(2 * pi * j / 30))
        wh.tube(pt(i), pt(i + 1), 0.019, "171523", 7)
    for j in [0, pi, pi * 1.5]:
        wh.tube((0, 0, 0), (0.003, 0.166 * cos(j), 0.166 * sin(j)), 0.025, "2a2934", 6)
    wh.tube((0, 0, 0), (-0.047, 0, 0), 0.067, "171922", 14)
    wh.tube((0, 0, 0), (-0.05, 0, 0), 0.027, "50505b", 12)
    for s in [-1, 1]:
        wh.tube(
            (-0.36, s * 0.221, -0.29),
            (-0.038, s * 0.18, -0.021),
            0.068,
            "283448",
            9,
            0.045,
        )
        wh.tube(
            (-0.078, s * 0.189, -0.062), (-0.048, s * 0.184, -0.031), 0.05, "b0532a", 8
        )
        wh.tube(
            (-0.044, s * 0.179, -0.05), (-0.01, s * 0.17, 0.054), 0.046, "1b1a2a", 10
        )
        for i in range(4):
            wh.tube(
                (-0.024, s * 0.196, 0.05 - i * 0.019),
                (0.021, s * 0.153, 0.05 - i * 0.019),
                0.014,
                "332b32",
                7,
            )
    return g, wh


def landscape():
    g = Geo()
    rng = random.Random(107)
    u = rng.uniform

    def pt(s, w, z=0):
        c, f, l = road(s)
        return c + w * l + z * Z

    for j in range(-130, 266):
        for sign in (-1, 1):
            for a, b, h, c in [
                (0, 5.25, 0, "50546c"),
                (4.79, 4.92, 0.013, "f7deb9"),
                (5.25, 6.65, -0.018, "97644a"),
                (6.65, 13, -0.04, "515136"),
                (13, 25, -0.11, "324333"),
            ]:
                a *= sign
                b *= sign
                g.q(pt(j, a, h), pt(j, b, h), pt(j + 1, b, h), pt(j + 1, a, h), c)
        if j % 7 in (0, 1, 2):
            g.q(
                pt(j, -0.042, 0.009),
                pt(j, 0.042, 0.009),
                pt(j + 1, 0.042, 0.009),
                pt(j + 1, -0.042, 0.009),
                "d69543",
            )
        for z0, z1, col in [
            (0.42, 0.52, "514f59"),
            (0.52, 0.63, "a9a4a1"),
            (0.63, 0.675, "ffce8b"),
            (0.67, 0.75, "94949a"),
        ]:
            g.q(
                pt(j, 5.65, z0),
                pt(j, 5.65, z1),
                pt(j + 1, 5.65, z1),
                pt(j + 1, 5.65, z0),
                col,
            )
        g.q(
            pt(j, 5.65, 0.75),
            pt(j, 5.86, 0.75),
            pt(j + 1, 5.86, 0.75),
            pt(j + 1, 5.65, 0.75),
            "d9c9ad",
        )
        if j % 3 == 0:
            g.box(pt(j, 5.8, 0.37), (0.15, 0.16, 0.74), "8e8985")
            g.box(pt(j, 5.619, 0.62), (0.13, 0.095, 0.105), "ff7b32")
    # direction boards facing the approach
    for s in [-4, 16, 36, 55, 77, 97, 115]:
        c, f, l = road(s)
        p = pt(s, 5.83, 1.62)
        d = unit(l - 0.62 * f)
        g.tube(p - Z * 1.6, p, 0.06, "656876")

        def point(a, b):
            return p + d * a + Z * b

        g.q(
            point(-1.04, -0.48),
            point(1.04, -0.48),
            point(1.04, 0.48),
            point(-1.04, 0.48),
            "fff0d6",
        )
        for x in [-0.63, 0, 0.63]:
            for i in [-1, 1]:

                def m(a, b):
                    return point(x + a, b) - 0.042 * (f + l)

                g.q(
                    m(-0.34, 0),
                    m(-0.05, 0),
                    m(0.26, i * 0.43),
                    m(-0.025, i * 0.43),
                    "dc3422",
                )

    def pine(p, h, k=1):
        w = 0.134 * h
        g.tube(p - Z * 0.5, p + Z * h, 0.016 * h, "3a2830", 6, 0.034)
        for n in range(4):
            z = h * (0.25 + 0.152 * n)
            r = w * (1 - 0.178 * n) * k
            a = p + Z * z
            top = a + Z * h * (0.33 if n < 3 else 0.31)
            c = rng.choice(["143a3d", "19444a", "265046", "20343c", "202f40", "2d4943"])
            prev = None
            for j in range(10):
                ang = 2 * pi * j / 9
                q = a + V(cos(ang) * r, sin(ang) * r, u(-0.09, 0.076) * h)
                if prev is not None:
                    g.tri(prev, top, q, tone(c, u(0.86, 1.18)))
                prev = q

    for side in (-1, 1):
        for j in range(-120, 241, 3):
            for count in range(2):
                dist = u(8, 19) if count == 0 else u(18, 33)
                if side < 0 and -25 < j < 150:
                    dist = max(dist, 16.9)
                if side > 0 and -100 < j < 150 and rng.random() < 0.54:
                    continue
                p = pt(j + u(0, 2.9), side * dist, -0.34)
                pine(p, u(8, 21), u(0.9, 1.6))
                if rng.random() < 0.18:
                    for k in range(6):
                        o = p + V(u(-1.9, 1.9), u(-1.9, 1.9), u(3, 8))
                        g.tube(
                            o,
                            o + Z * u(0.7, 1.8),
                            u(1.1, 2.32),
                            rng.choice(["d05024", "ec8729", "b13125", "ffad3e"]),
                            6,
                            0.54,
                        )
    for s in [81]:
        b = pt(s, 7.19, 0)
        for i in (-1, 1):
            g.tube(b, b + V(i * 2.7, 0.3, 13), 0.71, "55352d", 8, 0.29)
        pine(b, 19)
    # moss bank and rocks on uphill side
    for s in range(-117, 230, 2):
        r = 7.8 if s < -19 or s > 139 else 15.0
        h = u(3, 6)
        g.tube(
            pt(s, -r, -0.56),
            pt(s, -r - 1, h),
            u(1.5, 2.2),
            rng.choice(["423e44", "464849", "2e4343", "3d404a"]),
            6,
            1.46,
        )
        g.tube(pt(s, -r - 1, h - 0.04), pt(s, -r - 1, h + 0.38), 1.51, "696329", 7, 1)
    for j in range(2600):
        s = u(-118, 240)
        a = rng.choice([-1, 1]) * u(4.9, 6.28)
        r = u(0.04, 0.31)
        c = pt(s, a, 0.032)
        g.tri(
            c - X * r,
            c + X * r,
            c + Z * u(0.05, 0.49) + Y * 0.07,
            rng.choice(["9f4624", "f98132", "5c602c", "c68b28", "3a4536"]),
        )
    return g


def motor_scene():
    g, wh = inside()
    return {
        "Pearl": coupe(),
        "Cabin": g,
        "Steering": wh,
        **{"Wheel" + str(i): tire(i) for i in range(4)},
        "Pass": landscape(),
    }
