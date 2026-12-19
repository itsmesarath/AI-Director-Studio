"""Blender-only performance details attached to the existing skeleton."""

from math import sin, cos, pi
import bpy
from mathutils import Vector


def shade(color, factor, add=0):
    return "#" + "".join(
        f"{min(255, max(0, round(int(color[k : k + 2], 16) * factor + add))):02x}" for k in (1, 3, 5)
    )


class Detail:
    def __init__(self, options, index, actor, width, add, bind):
        self.options, self.index, self.actor = options, index, actor
        self.look = actor["character"][0]
        self.w, self.add, self.bind = width, add, bind
        self.braids = []
        self.hair = []
        self.lashes = []
        self.fingers = []
        self.palette = {}

    def enabled(self, k):
        return self.options.get(k, False)

    def stroke(self, bone, name, path, radii, color, flat=0.78):
        """A tapered strip with an elliptical cross section along a 3D path."""
        points = list(map(Vector, path))
        verts = []
        n = 10
        for i, p in enumerate(points):
            tangent = (points[min(i + 1, len(points) - 1)] - points[max(0, i - 1)]).normalized()
            axis = tangent.cross(Vector((0, 1, 0))).normalized()
            across = tangent.cross(axis)
            for k in range(n):
                theta = 2 * pi * k / n
                verts.append(p - points[0] + radii[i] * (axis * cos(theta) + flat * across * sin(theta)))
        faces = [
            (q + k, q + (k + 1) % n, q + n + (k + 1) % n, q + n + k)
            for q in range(0, len(verts) - n, n)
            for k in range(n)
        ]
        faces.extend([tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))])
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        for poly in mesh.polygons:
            poly.use_smooth = True
        ob = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = points[0]
        if color not in self.palette:
            sample = self.add(bone, path[0], 0.001, color)
            self.palette[color] = sample.data.materials[0]
            bpy.data.objects.remove(sample, do_unlink=True)
        mesh.materials.append(self.palette[color])
        return self.bind(ob, bone)

    def hand(self, side, i, x):
        bone = side + "Hand"
        skin = self.look["skin"]
        wave = side == "Left" and self.actor["motion"] == "wave"

        def pt(d, y, z):
            return (x + i * d, y, 1.23 + z)

        self.add(bone, pt(0.572, 0, 0), (0.074, 0.038, 0.061), skin)
        # The palm faces outward on a wave. The thumb occupies the radial edge.
        radial = 1
        for j, length in enumerate((0.079, 0.089, 0.082, 0.065)):
            z = (1.5 - j) * 0.029 * radial
            r = (0.015, 0.015, 0.0145, 0.013)[j]
            base = 0.607 - 0.005 * abs(j - 1)
            path = [
                pt(base + u * length, -0.009 - 0.016 * u * u, z * (1 + 0.07 * u))
                for u in (0, 0.28, 0.59, 0.84, 0.96, 1)
            ]
            digit = self.stroke(
                bone,
                side + " " + ("index", "middle", "ring", "little")[j],
                path,
                [r * k for k in (1, 1, 0.93, 0.84, 0.61, 0.16)],
                skin,
                1.08,
            )
            self.fingers.append((digit, i, j, wave, radial))
        thumb = self.stroke(
            bone,
            side + " thumb",
            [
                pt(d, y, z * radial)
                for d, y, z in (
                    (0.544, -0.01, 0.026),
                    (0.559, -0.018, 0.046),
                    (0.579, -0.024, 0.061),
                    (0.601, -0.025, 0.071),
                    (0.615, -0.023, 0.074),
                    (0.62, -0.021, 0.074),
                )
            ],
            [0.024, 0.025, 0.02, 0.017, 0.013, 0.004],
            skin,
            1,
        )
        self.fingers.append((thumb, i, -1, wave, radial))

    def eye(self, x, i, iris, pupil, glow):
        iris.scale.x = 0.052
        pupil.scale.x = 0.028
        pupil.scale.z = 0.039
        glow.location.x = x - 0.016
        glow.location.z = 1.643
        glow.location.y = -0.32
        glow.scale = (0.014, 0.006, 0.014)
        gold = shade(self.look["eyes"], 1.45, 25)
        gleam = self.add("Head", (x, -0.309, 1.576), (0.031, 0.004, 0.016), gold)
        glint = self.add("Head", (x + 0.022, -0.318, 1.586), (0.007, 0.004, 0.007), "#fff5d5")
        liner = self.stroke(
            "Head",
            "Lid line",
            [
                (x + i * a, -0.312, 1.614 + z)
                for a, z in (
                    (-0.067, 0.005),
                    (-0.052, 0.049),
                    (-0.027, 0.073),
                    (0.005, 0.078),
                    (0.035, 0.07),
                    (0.06, 0.046),
                    (0.08, 0.048),
                )
            ],
            [0.0009, 0.006, 0.008, 0.009, 0.009, 0.009, 0.0008],
            "#291725",
        )
        self.lashes.append((liner, liner.location.copy()))
        return [gleam, glint]

    def braid(self, ob, i, j):
        if self.enabled("hair"):
            self.braids.append((ob, ob.location.copy(), i, j))

    def finish(self):
        h = self.look
        if self.enabled("hair") and h["style"] != "bald":
            hair = h["hair"]
            part = 0.086 if h["style"] == "parted" else 0
            for i in (-1, 1):
                for k in range(3):
                    span = 0.316 - i * part
                    path = [
                        (
                            part + i * span * q,
                            -0.306 + 0.104 * q * q + 0.013 * k,
                            1.914 - 0.155 * q * q - 0.038 * k,
                        )
                        for q in (0.04, 0.23, 0.55, 0.81, 1)
                    ]
                    lock = self.stroke(
                        "Head",
                        "Swept fringe",
                        path,
                        [0.006, 0.032, 0.043, 0.03, 0.001],
                        shade(hair, 1.08, 4 * k),
                    )
                    self.hair.append((lock, i, k))
                for k in range(3):
                    path = [
                        (
                            part + i * span * q,
                            -0.344 + 0.11 * q * q + 0.012 * k,
                            1.92 - 0.143 * q * q - 0.033 * k,
                        )
                        for q in (0.16, 0.28, 0.46, 0.64, 0.78)
                    ]
                    self.stroke(
                        "Head",
                        "Hair sheen",
                        path,
                        [0.0006, 0.004, 0.009 - k * 0.002, 0.004, 0.0005],
                        shade(hair, 1.3, 19),
                    )
        if self.enabled("wardrobe"):
            self.costume()

    def costume(self):
        h = self.look
        coat = self.actor["color"]
        fabric = h["lower"]
        seam = shade(coat, 0.73)
        w = self.w
        depth = h.get("depth", 1)
        if h["outfit"] == "shirt":
            for i in (-1, 1):
                self.stroke(
                    "Spine1",
                    "Placket",
                    [
                        (i * 0.018, -y * depth - 0.002, z)
                        for z, y in ((0.89, 0.167), (1.01, 0.167), (1.14, 0.161), (1.22, 0.136))
                    ],
                    [0.002, 0.003, 0.003, 0.002],
                    seam,
                )
                self.stroke(
                    "Spine1",
                    "Waist fold",
                    [
                        (i * a * w, -b * depth, c)
                        for a, b, c in ((0.223, 0.10, 0.953), (0.17, 0.14, 0.933), (0.072, 0.164, 0.911))
                    ],
                    [0.001, 0.008, 0.001],
                    shade(coat, 0.86),
                )
            self.add(
                "Spine1",
                (0.131 * w, -0.147 * depth, 1.099),
                (0.069 * w, 0.013, 0.062),
                shade(coat, 0.94),
                (0, 0, 0.26),
                kind="box",
                edge=0.24,
            )
            self.stroke(
                "Spine1",
                "Pocket edge",
                [
                    (a * w, -b * depth, c)
                    for a, b, c in ((0.063, 0.177, 1.151), (0.127, 0.164, 1.148), (0.198, 0.139, 1.15))
                ],
                [0.003, 0.005, 0.003],
                seam,
            )
            self.add("Spine1", (0.128 * w, -0.166 * depth, 1.125), 0.008, "#fff4d6")
        if h["outfit"] == "pinafore":
            self.stroke(
                "Spine1",
                "Bib topstitch",
                [(x, -0.194, 1.071) for x in (-0.127, 0, 0.127)],
                [0.002, 0.003, 0.002],
                shade(fabric, 1.45),
            )
            for i in (-1, 1):
                self.add("Spine1", (i * 0.097 * w, -0.197, 1.1), (0.016, 0.006, 0.016), "#e4be6c")
        for i, side in ((1, "Left"), (-1, "Right")):
            x = i * 0.207 * w
            if h.get("sleeves") == "long" and h["outfit"] == "shirt":
                self.add(
                    side + "ForeArm",
                    (x + i * 0.469, 0, 1.23),
                    (0.087, 0.091, 0.005),
                    seam,
                    (0, pi / 2, 0),
                    kind="cylinder",
                )
                self.add(side + "ForeArm", (x + i * 0.49, -0.085, 1.206), 0.009, "#fff5db")
            if h.get("watch") == side.lower():
                for length, dz in ((0.018, 0.013), (-0.009, 0.013)):
                    self.stroke(
                        side + "ForeArm",
                        "Watch hand",
                        [(x + i * 0.516, -0.112, 1.23), (x + i * 0.516 + length, -0.111, 1.23 + dz)],
                        [0.003, 0.002],
                        "#47302b",
                    )
            if h.get("footwear") == "boots":
                self.add(
                    side + "Leg",
                    (i * 0.117 * w, 0, 0.304),
                    (0.096, 0.105, 0.006),
                    shade(h["shoeColor"], 0.79),
                    kind="cylinder",
                )
                self.add(
                    side + "Foot", (i * 0.117 * w - 0.035, -0.193, 0.141), (0.023, 0.009, 0.009), "#fff5bd"
                )

    def animate(self, t, u, f, key, lid, smile):
        pulse = sin(pi * u) ** 1.5
        for line, p in self.lashes:
            scale = 0.84 if self.enabled("proportions") else 1
            key(line, "scale", (scale, 1, max(0.08, lid) * scale), f)
            key(
                line,
                "location",
                (
                    p.x + (0.067 if p.x > 0 else -0.067) * (1 - scale),
                    -0.291 if scale < 1 else p.y,
                    1.614 + (p.z - 1.614) * lid * scale,
                ),
                f,
            )
        for obj, i, j, wave, sign in self.fingers:
            spread = pulse * (0.83 + 0.17 * sin(9 * t)) if wave else 0
            curl = -(0.13 + 0.055 * (j + 1)) * (1 - spread) if j >= 0 else -0.07
            fan = (1.5 - j) * (0.011 + 0.097 * spread) if j >= 0 else 0.44 * spread
            key(obj, "rotation_euler", (0, -i * sign * fan, i * curl), f)
        for obj, p, i, j in self.braids:
            weight = (j / 5) ** 1.6
            swing = weight * (0.032 * sin(3.2 * t - 0.17 * j + i * 0.45) + 0.042 * pulse)
            key(
                obj,
                "location",
                (p.x + i * swing, p.y + weight * 0.024 * sin(4 * t + i), p.z + weight * 0.008 * sin(6 * t)),
                f,
            )
        for obj, i, k in self.hair:
            bend = 0.023 * sin(3.4 * t + i * 0.2 - k * 0.28) + 0.012 * pulse * cos(7 * t)
            key(obj, "rotation_euler", (bend, i * bend, 0.015 * sin(4 * t)), f)
