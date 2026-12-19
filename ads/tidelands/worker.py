"""Isolated GPU worker. One disposable OpenGL context per approved render request.
The parent provides a validated shot description, a private cwd and the encoder path.
"""

import json
import sys
import math
import random
import subprocess
from pathlib import Path
from math import sin, cos, pi, exp
import numpy as np
from PIL import Image

if __name__ != "__main__":
    raise ImportError("Start this worker through ads.tide_render")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "vendor" / "tidegl313"))
import moderngl as gl  # noqa: E402

job = json.load(sys.stdin)
cfg = job["scene"]
fort = cfg["set"] == "sandcastle"
W, H = job["size"]
V = lambda *a: np.array(a, float)
Z = V(0, 0, 1)


def unit(v):
    return v / np.linalg.norm(v)


def ease(a, b, x):
    f = max(0, min(1, (x - a) / (b - a)))
    return f * f * (3 - 2 * f)


def mix(a, b, f):
    return a + (b - a) * f


def rz(a):
    return np.array(((cos(a), -sin(a), 0), (sin(a), cos(a), 0), (0, 0, 1)))


def rx(a):
    return np.array(((1, 0, 0), (0, cos(a), -sin(a)), (0, sin(a), cos(a))))


def ry(a):
    return np.array(((cos(a), 0, sin(a)), (0, 1, 0), (-sin(a), 0, cos(a))))


I = rz(0)


def view(center, dir, width, ratio):
    x = unit(np.cross(Z, dir))
    y = np.cross(dir, x)
    m = np.eye(4)
    m[:3, :3] = np.stack([x * 2 / width, y * 2 * ratio / width, -dir / 68])
    m[:3, 3] = -m[:3, :3] @ center
    return m.T.astype("f4").tobytes()


def rgb(s):
    return [int(s[i : i + 2], 16) / 255 for i in [0, 2, 4]]


def grid(m, n, shape="sphere"):
    a, b = np.meshgrid(np.linspace(0, 1, m + 1), np.linspace(0, 1, n + 1))
    idx = np.arange((m + 1) * (n + 1)).reshape(n + 1, m + 1)[:-1, :-1].reshape(-1, 1)
    faces = (idx + np.array([0, 1, m + 1, 1, m + 2, m + 1])).astype("i4")
    if shape == "fold":
        return np.array([[-1, 0, 0, 0, -1, 0], [1, 0, 0, 0, -1, 0], [0, 0, 1, 0, -1, 0]], "f4"), np.array(
            [0, 1, 2], "i4"
        )
    if shape == "beach":
        # concentrate vertices where the wall and the action are
        def d(x):
            return (x - 0.5) * 16 + np.sign(x - 0.5) * (2 * abs(x - 0.5)) ** 6 * 26

        x = d(a)
        y = d(b)
        z = 0 * a
    else:
        angle = 2 * pi * a
        r = np.sin(pi * b)
        x = np.cos(angle) * r
        y = np.sin(angle) * r
        z = -np.cos(pi * b)
    if shape == "beach":
        norm = [z, z, z + 1]
    else:
        norm = [x, y, z]
    if shape == "rock":
        k = 1.0 + 0.118 * np.sin(a * 6 * pi + z * 2) * np.sin(pi * b) + 0.064 * np.cos(y * 7 - x * 4)
        x = x * k
        y = y * k
        z = z * k
    if shape == "box":
        k = np.maximum(np.maximum(abs(x), abs(y)), abs(z)) ** 0.81
        x = x / k
        y = y / k
        z = z / k
        norm = [h**5 for h in [x, y, z]]
    if shape == "tower":
        r = 0.87 - 0.14 * z
        s = np.minimum(1, np.sin(b * pi) * 3.2)
        x = np.cos(angle) * r * s
        y = np.sin(angle) * r * s
        z = np.clip(z * 1.07, -1, 1)
        norm = [np.cos(angle) * s, np.sin(angle) * s, z * (1 - s) * 4 + 0.14]
    return np.stack([x, y, z, *norm], -1).astype("f4"), faces


ctx = gl.create_standalone_context(require=330)
src = Path(__file__).with_name("coast.glsl").read_text(encoding="utf-8-sig")
vs = src.replace("#version 330", "#version 330\n#define VERTEX")
main = ctx.program(vertex_shader=vs, fragment_shader=src)
shad = ctx.program(vertex_shader=vs, fragment_shader="#version 330\nvoid main(){}")
noise = ctx.texture(
    (128, 128), 1, np.random.default_rng(42).integers(0, 256, (128, 128), dtype="u1").tobytes()
)
noise.filter = (gl.LINEAR, gl.LINEAR)
noise.use(2)
shadow = ctx.depth_texture((3072, 3072))
shadow.repeat_x = shadow.repeat_y = False
sf = ctx.framebuffer(depth_attachment=shadow)
main["shade"] = 1
meshes = {}
for name, m, n in [
    ("beach", 620, 620),
    ("sphere", 24, 16),
    ("pebble", 10, 7),
    ("rock", 10, 7),
    ("box", 16, 12),
    ("tower", 22, 18),
    ("hex", 6, 10),
    ("fold", 1, 1),
]:
    v, f = grid(m, n, name)
    vb = ctx.buffer(v)
    ib = ctx.buffer(f)
    inst = ctx.buffer(reserve=64 * 8000)
    meshes[name] = (
        inst,
        {
            pg: ctx.vertex_array(
                pg,
                [(vb, "3f 3f", "pos", "norm"), (inst, "4f 4f 4f 4f /i", "b0", "b1", "b2", "paint")],
                ib,
                skip_errors=True,
            )
            for pg in [main, shad]
        },
    )
objects = {key: [] for key in meshes}


def obj(p, size, c, rot=I, kind=0, mesh="sphere"):
    m = rot * np.asarray(size)
    objects[mesh].append(
        (
            *m[:, 0],
            p[0],
            *m[:, 1],
            p[1],
            *m[:, 2],
            p[2],
            *colors.setdefault(c, rgb(c) if c not in colors else colors[c]),
            kind,
        )
    )


colors = {}


def rod(a, b, r, c, kind=2, mesh="sphere"):
    d = b - a
    z = unit(d)
    x = unit(np.cross(z, Z if abs(z[2]) < 0.9 else V(1, 0, 0)))
    obj(
        (a + b) * 0.5,
        (r, r, np.linalg.norm(d) * 0.53 + r * 0.25),
        c,
        np.stack([x, np.cross(z, x), z], 1),
        kind,
        mesh,
    )


def land(x, y, gap=0):
    r = math.hypot(x + 1, y)
    d = abs(r - 2.42)
    beach = (
        0.045
        - 0.167 * x
        + 0.16 * sin(0.77 * y - 0.25)
        + 0.095 * cos(1.4 * y + 0.5 * x)
        + 0.115 * sin(x * 1.35 + y * 1.6) * ease(3, 6, r)
    )
    if not fort:
        return beach
    z = mix(-0.35 + 0.095 * sin(y * 2 + x), beach, ease(2.35, 3.35, r))
    z = mix(max(mix(0.68, -0.29, ease(0.23, 0.94, d)), z), z, ease(0.78, 0.97, d))
    return mix(
        z,
        min(z, -0.295 - 0.044 * x),
        ease(0.04, 0.34, gap)
        * ease(-0.1, 0.69, x)
        * (1 - ease(0.07 + gap * 0.55, 0.36 + gap * 0.79, abs(y + 0.065 * sin(x * 6))))
        * gap,
    )


def scenery():
    rng = random.Random(cfg["seed"])
    U = rng.uniform
    choice = rng.choice
    obj((0, 0, 0), (1, 1, 1), "ffffff", kind=-1, mesh="beach")
    for i in range(220):
        x = U(-12, 17)
        y = U(-16, 16)
        if (x + 1) ** 2 + y * y < 3.6**2 or (x > 0 and abs(y) < 1.9):
            continue
        size = U(0.12, 0.95) * (1 if x > 3 else 0.65)
        for k in range(rng.randint(2, 7)):
            xx = x + U(-1, 1) * size
            yy = y + U(-1, 1) * size
            r = size * U(0.22, 0.91)
            if 2.45 - r < xx < 4.85 + r and abs(yy) < 3.85 + r:
                continue
            obj(
                (xx, yy, land(xx, yy) - 0.09 * r),
                (r, 0.78 * r, r * U(0.45, 1.12)),
                choice(["535566", "474450", "6c6766", "927e6a", "5d5e66"]),
                rz(U(-pi, pi)) @ rx(U(-0.31, 0.31)),
                0,
                "rock",
            )
        if x < -2.9:
            for j in range(23):
                theta = U(0, 6.28)
                r = U(0.18, 0.65)
                d = U(0.05, 0.4)
                obj(
                    (x + d * cos(theta), y + d * sin(theta), land(x, y) + 0.12),
                    (0.082, 0.043, r),
                    choice(["a6b75d", "658e53", "487846", "638e50", "809642"]),
                    rz(theta) @ ry(U(0.3, 1.38)),
                    0,
                    "pebble",
                )
    for i in range(1700):
        x = U(-8, 13)
        y = U(-10, 10)
        if abs(y) < 1.6 and -0.4 < x < 3:
            continue
        r = U(0.011, 0.072)
        obj(
            (x, y, land(x, y) + 0.008),
            (r, r * 0.76, r * 0.6),
            choice(["b17855", "fff1cd", "72534a", "f6b591", "f5ddaa"]),
            rz(x * 2),
            0,
            "pebble",
        )
    for i in range(14):
        x = U(-6, 4)
        y = choice([-1, 1]) * U(2, 6)
        z = land(x, y) + 0.02
        for j in range(5):
            a = 1.2566 * j + i
            obj(
                (x + 0.08 * cos(a), y + 0.08 * sin(a), z),
                (0.128, 0.051, 0.041),
                "fd7854",
                rz(a),
                0,
                "pebble",
            )
    if not fort:
        return
    # Cup-shaped little keeps set along the wall
    for i in range(13):
        a = (i - 6) * 0.46 + pi
        x = 2.42 * cos(a) - 1
        y = 2.42 * sin(a)
        if abs(y) < 1.50 and x > 0:
            continue
        h = 0.24 + 0.09 * (i % 3)
        turret(x, y, h, 0.68)
    for i in range(62):
        a = i * 2 * pi / 62
        x = 2.42 * cos(a) - 1
        y = 2.42 * sin(a)
        if x > 0 and abs(y) < 1.67:
            continue
        obj((x, y, 0.717), (0.118, 0.089, 0.125), "d7b380", rz(a), 1, "box")


def turret(x, y, h, z):
    obj((x, y, z + h * 0.61), (0.35, 0.35, h), "eec890", I, 1, "tower")
    for a in range(7):
        b = a * 2 * pi / 7
        obj(
            (x + 0.21 * cos(b), y + 0.21 * sin(b), z + h * 1.6),
            (0.07, 0.059, 0.085),
            "efd4a1",
            rz(b),
            1,
            "box",
        )


def scallop(pos, tilt, turn=0):
    m = rz(turn) @ rx(tilt)
    for j in range(-5, 6):
        a = j * 0.195
        obj(
            pos + m @ V(sin(a) * 0.161, cos(a) * 0.161, 0.015 * cos(1.9 * a)),
            (0.041, 0.183, 0.034),
            "ffb225" if j % 2 else "ffde52",
            m @ rz(-a),
            2,
        )
    obj(pos + m @ V(0, 0.026, 0), (0.116, 0.055, 0.036), "ff9c12", m, 2)


scenery()
static = {k: len(l) for k, l in objects.items()}


def crab_model(pos, angle, step, dig, reach, raiseclaw):
    m = rz(angle) @ rx(0.047 * sin(3 * t) + 0.18 * dig)
    bob = 0.028 * sin(t * 3.1) + 0.055 * step * abs(sin(t * 9)) + 0.046 * dig

    def at(x, y, z):
        return pos + m @ V(x, y, z)

    def o(x, y, z, size, c, r=I, k=2):
        obj(at(x, y, z), size, c, m @ r, k)

    o(0, 0, 0.298 + bob, (0.382, 0.289, 0.218), "ee4622")
    o(0, 0.018, 0.349 + bob, (0.399, 0.287, 0.2), "f84c24")
    o(0, -0.116, 0.239 + bob, (0.317, 0.169, 0.103), "ffab54")
    for i in (-1, 1):
        for j in range(3):
            a = step * sin(t * 12 + pi * (j + (i + 1) / 2))
            u = at(i * 0.204, (j - 1) * 0.114, 0.264 + bob)
            k = at(i * (0.448 - 0.022 * abs(j - 1) + a * 0.059), (j - 1) * 0.205 + 0.018, 0.224 + 0.05 * a)
            f = at(
                i * (0.572 - 0.039 * abs(j - 1) + a * 0.082),
                (j - 1) * 0.28 + 0.012,
                0.021 + max(a, 0) * 0.124,
            )
            f[2] = max(f[2] - 0.125, land(f[0], f[1], gap) + 0.017 + max(a, 0) * 0.069)
            rod(u, k, 0.048, "e63b1b")
            rod(k, f, 0.037, "ff6c30")
            obj(k, (0.052,) * 3, "ff8141", m, 2)
        lid = 1 - 0.93 * exp(-(((t % 3.73 - 0.88) / 0.084) ** 2))
        x = i * 0.14
        o(x, -0.152, 0.486 + bob, (0.05, 0.052, 0.109), "ef4720")
        o(x, -0.172, 0.575 + bob, (0.087, 0.077, 0.102 * lid), "fff2d6")
        o(x - 0.012 * i, -0.217, 0.594 + bob, (0.062, 0.056, 0.073 * lid), "211d32", I, 3)
        o(x - 0.026, -0.254, 0.623 + bob, (0.019, 0.017, 0.019 * lid), "fff9ef", I, 4)
        o(i * 0.236, -0.199, 0.391 + bob, (0.039, 0.021, 0.015), "ff9253")
        o(i * 0.258, 0.028, 0.503 + bob, (0.03, 0.024, 0.015), "ff8d51")
        o(i * 0.211, 0.102, 0.511 + bob, (0.022, 0.028, 0.015), "ff9c54")
        power = (0.5 + 0.5 * sin(t * 12 + i * 1.6)) * dig
        elbow = at(i * 0.415, -0.22, 0.279 + bob + 0.095 * raiseclaw)
        u = at(i * 0.263, -0.095, 0.254 + bob)
        center = V(
            i * (0.424 - reach * 0.235),
            -0.394 - 0.059 * reach,
            0.391 + 0.04 * sin(3 * t + i) + bob - 0.26 * power + 0.24 * raiseclaw + 0.115 * reach,
        )
        rod(u, elbow, 0.067, "dd351e")
        rod(elbow, pos + m @ center, 0.071, "ed5221")
        r = ry(-i * (0.18 + 0.28 * reach)) @ rx(0.34 + power * 0.78)
        o(*center, (0.165, 0.129, 0.15), "f7351c", r)
        for j in [-1, 1]:
            d = center + r @ V(j * 0.082, -0.022, 0.128)
            o(
                *d,
                (0.068, 0.089, 0.129 if i * j > 0 else 0.109),
                "ff5223" if i * j > 0 else "ff7840",
                r @ ry(-j * (0.3 - 0.22 * power)),
            )
    for i in (-1, 1):
        rod(at(0, -0.278, 0.283 + bob), at(0.052 * i, -0.277, 0.305 + bob), 0.009, "70221b")


def terrapin(pos, angle, scale, phase, mood, tilt):
    m = rz(angle) @ ry(tilt) @ rx(0.08 * sin(phase) * mood)

    def o(x, y, z, size, c, r=I, k=2, mesh="sphere"):
        obj(pos + m @ V(x, y, z) * scale, np.array(size) * scale, c, m @ r, k, mesh)

    o(-0.03, 0, 0, (0.406, 0.306, 0.138), "ffe9a7")
    o(-0.041, 0, 0.044, (0.376, 0.292, 0.177), "205d54")
    for j in range(3):
        for i in range(-1, 2):
            x = (j - 1) * 0.209
            y = i * 0.153
            z = 0.226 - 0.032 * ((x / 0.2) ** 2 + (y / 0.16) ** 2)
            o(
                x - 0.04,
                y,
                z,
                (0.119 if i == 0 else 0.104, 0.092, 0.032),
                "66ab63" if (j + i) % 2 else "429665",
                ry(x * 1.66) @ rx(-y * 2.97),
                2,
                "hex",
            )
    o(0.338, 0, 0.013, (0.195, 0.106, 0.08), "99b957")
    nod = 0.024 * sin(phase)
    o(0.461, 0, 0.082 + nod, (0.181, 0.163, 0.144), "9fc85e")
    o(0.489, 0, 0.028 + nod, (0.152, 0.147, 0.079), "ffe598")
    for i in [-1, 1]:
        o(0.54, i * 0.115, 0.117 + nod, (0.057, 0.05, 0.058), "152435", k=3)
        o(0.566, i * 0.141, 0.144 + nod, (0.015,) * 3, "ffffff", k=4)
        o(0.618, i * 0.033, 0.103 + nod, (0.012, 0.011, 0.01), "40664d")
        s = sin(phase + i * 0.11)
        sweep = 0.44 + 0.53 * s * mood
        arm = rz(i * sweep) @ rx(i * (0.41 * cos(phase) * mood - 0.16))
        o(
            0.198 - 0.18 * sin(sweep),
            i * (0.21 + 0.171 * cos(sweep)),
            -0.046 + 0.072 * cos(phase) * mood,
            (0.112, 0.26, 0.045),
            "84b65b",
            arm,
        )
        o(-0.313, i * 0.208, -0.061, (0.153, 0.086, 0.04), "89ae55", rz(i * (-0.66 + 0.23 * mood * s)))
        for j in range(2):
            o(0.427 + j * 0.054, i * 0.081, 0.193 + nod, (0.023, 0.022, 0.021), "719c50")
    o(-0.416, 0, -0.025, (0.104, 0.044, 0.032), "77a455")


def sailboat(pos, angle):
    # A little clinker hull, two folded fabric sails and a floating pennant.
    m = rz(angle) @ ry(0.09 * cos(t * 1.6)) @ rx(0.12 * sin(t * 2.1))

    def at(x, y, z):
        return pos + m @ V(x, y, z)

    obj(pos, (0.59, 0.23, 0.162), "a54c26", m, 2)
    obj(at(0, 0, 0.066), (0.592, 0.236, 0.127), "ffc649", m, 2)
    obj(at(0, 0, 0.105), (0.53, 0.19, 0.094), "c9743a", m, 2)
    rod(at(0, 0, 0.17), at(0, 0, 1.08), 0.018, "854a31")
    for side in (-1, 1):
        # Shear each triangular sail so its peak meets the mast.
        r = m @ np.array([[1, 0, -0.28 * side], [0, 1, 0.04], [0, 0, 1]])
        obj(
            at(side * 0.236, 0, 0.234),
            (0.207, 0.1, 0.76 if side < 0 else 0.58),
            "fff3cb" if side < 0 else "ff613c",
            r,
            5,
            "fold",
        )
    obj(
        at(-0.107, 0.018 * sin(t * 5), 1.028),
        (0.135, 0.021, 0.063),
        "f73826",
        m @ rz(0.23 * sin(t * 5)),
        2,
        "box",
    )


post = ctx.program(
    vertex_shader="""#version 330
out vec2 uv;
void main(){uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(uv*2.-1.,0.,1.);}""",
    fragment_shader="""#version 330
in vec2 uv;
out vec4 outColor;

uniform sampler2D img;
void main(){
 vec2 d=1./vec2(textureSize(img,0));
 float a=smoothstep(.22,.62,abs(uv.y-.54));
 vec3 c=texture(img,uv).rgb*.25;
 for(int i=0;i<12;i++){
  vec2 p=vec2(cos(float(i)*2.399),sin(float(i)*2.399))*sqrt(float(i)+.5);
  c+=texture(img,uv+p*d*(.215+a*1.45)).rgb*.0625;
 }
 float edge=dot(uv-.5,uv-.5);
 c*=1.067-edge*.37;
 c=mix(vec3(dot(c,vec3(.299,.587,.114))),c,1.105);
 c+=vec3(.018,.014,.026)*(1.-c);
 outColor=vec4(c,1.);
}""",
)
quad = ctx.vertex_array(post, [])
post["img"] = 0

scene = ctx.framebuffer([ctx.texture((W, H), 4)], ctx.depth_renderbuffer((W, H)))
frame = ctx.simple_framebuffer((W, H))


def render(sec):
    global t, gap
    for key, l in objects.items():
        del l[static[key] :]
    u = sec * 24 / job["frames"]
    s = u * u * (3 - 2 * u)
    t = sec + job["start"]
    dusk = float(cfg["light"] == "apricot_sunset")
    night = float(cfg["light"] == "blue_hour")
    swell = {"calm": 0.4, "rolling": 1.0, "surge": 1.32}[cfg["water"]]
    flood = 0.33 * (sin(pi * u) ** 4) if cfg["water"] == "surge" else 0.0
    level = -0.13 + 0.035 * sin(t * 0.4)
    gap = {"closed": 0.0, "opening": s, "open": 1.0}[cfg["gate"]] if fort else 0.0
    if fort:
        for i in [-1, 1]:
            turret(
                1.035 + 0.055 * gap, i * (1.35 - 0.31 * gap), 0.216 * (1 - 0.5 * gap), 0.665 - 0.91 * gap
            )
    cp = tp = V(40, 40, 0)
    subject = cfg["subject"]
    # The water phase follows film time. Horizontal paths use the same coordinates
    # on every shot so a camera cut can pick up exactly where the last take ended.
    y = mix(cfg["start_y"], cfg["end_y"], u)
    direction = 1 if cfg["end_y"] >= cfg["start_y"] else -1
    moving = abs(cfg["end_y"] - cfg["start_y"]) > 0.01
    target = V(1.1 if fort else 0.35, y, 0.21)
    if subject in ("crab", "shell", "duo"):
        if fort:
            # Leave the gate clear as it erodes.
            a = 0.53 + 0.22 * y
            x, cy = -1 + 2.42 * cos(a), 2.42 * sin(a)
        else:
            x, cy = -1.85 - 0.15 * cos(y), y
        cp = V(x, cy, land(x, cy, gap) + 0.021)
        if subject == "shell":
            scallop(cp + V(0, -0.104, 0.04), 0.82, 0.64)
        else:
            crab_model(cp, 1.23 if fort else 0.75, float(moving), 0.0, 0.0, 0.63 * sin(pi * u) ** 4)
        target = cp + V(0, 0, 0.34)
    if subject in ("turtle", "duo", "sailboat"):
        x = 3.82 + 0.19 * sin(y * 1.4)
        z = (
            level
            + swell
            * (
                0.084 * sin(t * 1.18 + x * 1.18 + 0.45 * sin(y * 1.7 + t * 0.38))
                + 0.037 * cos(0.81 * t + x * 2.8 - y * 1.83)
            )
            + flood * exp(-(((x - 1.6) * 0.19) ** 2))
        )
        tp = V(x, y, max(z, land(x, y, gap) + 0.09))
        if subject == "sailboat":
            sailboat(tp, direction * 1.39)
            target = tp + V(0, 0, 0.42)
        else:
            terrapin(
                tp,
                direction * 1.57 - 0.14 * cos(t),
                1.0,
                4.35 * t,
                0.88 if moving else 0.44,
                -0.095 * cos(t * 2.4),
            )
            target = (cp + tp) * 0.5 if subject == "duo" else tp
    # Set the narrower axis to the framing span to keep the subject inside the shot.
    move = cfg["camera"]
    angle = (cfg["azimuth"] + (s - 0.5) * 68 * (move == "orbit")) * pi / 180
    el = cfg["elevation"] * pi / 180
    eye = V(sin(angle) * cos(el), -cos(angle) * cos(el), sin(el))
    center = target
    if move == "locked":
        if "anchor" not in job:
            job["anchor"] = target.copy()
            if not fort or subject in ("turtle", "sailboat", "landscape"):
                job["anchor"][1] = (cfg["start_y"] + cfg["end_y"]) / 2
        center = job["anchor"]
    span = max(cfg["span"], 6.8 if subject == "duo" else 0.0)
    if move == "locked":
        span = max(span, abs(cfg["end_y"] - cfg["start_y"]) + 1.6)
    width = span * max(1.0, W / H) * ({"push": 1.23 - 0.43 * s, "pull": 0.88 + 0.67 * s}.get(move, 1.0))
    sunlight = unit(V(-0.92, -0.53, 1.31 - 0.53 * dusk))
    sm = view(V(0, 0, 0), sunlight, 26.0, 1.0)
    cam = view(center, eye, width, W / H)
    for key, l in objects.items():
        if len(l) > static[key]:
            meshes[key][0].write(np.asarray(l[static[key] :], dtype="f4").tobytes(), static[key] * 64)
    ctx.enable(gl.DEPTH_TEST)
    for pg, fb, m in [(shad, sf, sm), (main, scene, cam)]:
        fb.use()
        fb.clear(0.42, 0.75, 0.9)
        for key, val in dict(
            noiseMap=2,
            t=t,
            cut=gap,
            flood=flood,
            level=level,
            dusk=dusk,
            night=night,
            swell=swell,
            fort=float(fort),
            sun=tuple(sunlight),
            eye=tuple(eye),
            crab=tuple(cp),
            turtle=tuple(tp),
        ).items():
            if key in pg:
                pg[key].value = val
        pg["view"].write(m)
        if pg == main:
            pg["light"].write(sm)
            shadow.use(1)
        for key, l in objects.items():
            if l:
                meshes[key][1][pg].render(instances=len(l))
    ctx.disable(gl.DEPTH_TEST)
    frame.use()
    scene.color_attachments[0].use(0)
    quad.render(vertices=3)
    return frame.read(components=3)


for key, l in objects.items():
    if l:
        meshes[key][0].write(np.asarray(l, dtype="f4").tobytes())


def still(sec):
    return Image.frombytes("RGB", (W, H), render(sec)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)


if job["preview"]:
    for i, frame_id in enumerate((0, job["frames"] // 2, job["frames"] - 1)):
        still(frame_id / 24).save(f"frame{i}.jpg", quality=90)
else:
    cmd = [
        sys.argv[1],
        "-v",
        "error",
        "-nostdin",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        "24",
        "-i",
        "-",
        "-vf",
        "vflip,format=yuv420p",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "16",
        "-threads",
        "6",
        "-movflags",
        "+faststart",
        "take.mp4",
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        for i in range(job["frames"]):
            data = render(i / 24)
            if not i:
                Image.frombytes("RGB", (W, H), data).transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(
                    "opening.png"
                )
            encoder.stdin.write(data)
    if encoder.returncode:
        raise RuntimeError("The clip encoder failed.")
