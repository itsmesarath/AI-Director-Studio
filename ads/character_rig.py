"""Blender-only articulated character builder and Generic BVH retargeter."""

import bpy
import math
from math import sin, cos, pi, exp, radians
from mathutils import Matrix, Vector, Quaternion


def skeleton(name, root, width, head_scale):
    data = bpy.data.armatures.new(name + " Skeleton")
    arm = bpy.data.objects.new(name + " · Body", data)
    bpy.context.scene.collection.objects.link(arm)
    arm.parent = root
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(n, parent, a, b):
        x = data.edit_bones.new(n)
        x.head = a
        x.tail = b
        if parent:
            x.parent = data.edit_bones[parent]

    last = None
    for n, z, h in (
        ("Hips", 0.81, 0.94),
        ("Spine", 0.94, 1.05),
        ("Spine1", 1.05, 1.17),
        ("Spine2", 1.17, 1.28),
        ("Neck", 1.28, 1.4),
        ("Head", 1.4, 1.36 + 0.58 * head_scale),
    ):
        bone(n, last, (0, 0, z), (0, 0, h))
        last = n
    for i, side in ((1, "Left"), (-1, "Right")):
        x = 0.117 * i * width
        bone(side + "UpLeg", "Hips", (x, 0, 0.81), (x, 0, 0.46))
        bone(side + "Leg", side + "UpLeg", (x, 0, 0.46), (x, 0, 0.12))
        bone(side + "Foot", side + "Leg", (x, 0, 0.12), (x, -0.15, 0.048))
        bone(side + "ToeBase", side + "Foot", (x, -0.15, 0.048), (x, -0.21, 0.045))
        x = 0.207 * i * width
        bone(side + "Shoulder", "Spine2", (0, 0, 1.23), (x, 0, 1.23))
        for n, parent, start, end in (
            ("Arm", "Shoulder", 0, 0.284),
            ("ForeArm", "Arm", 0.284, 0.53),
            ("Hand", "ForeArm", 0.53, 0.68),
        ):
            bone(side + n, side + parent, (x + start * i, 0, 1.23), (x + end * i, 0, 1.23))
    bpy.ops.object.mode_set(mode="OBJECT")
    data.display_type = "STICK"
    return arm


def stature(h):
    return 1.36 + (
        (2.22 if h["style"] == "bun" else 1.97 if h["style"] == "bald" else 2.05) - 1.36
    ) * h.get("headScale", 1)


def build(root, a, shape, source, refine=None, actor_index=0):
    look = a["character"][0]
    w = {"slim": 0.89, "regular": 1.0, "broad": 1.17}[look["build"]] * look.get("shoulders", 1)
    hs = look.get("headScale", 1)
    arm = skeleton(look["name"], root, w, hs)
    arm["Reference SHA256"] = look.get("source", "none")
    arm["Multi-view SHA256"] = look.get("views", "none")
    arm["Height (m)"] = a["height"]
    pivot = Matrix.Translation((0, 0, 1.36))
    fit = pivot @ Matrix.Diagonal((hs * look.get("faceWidth", 1), hs, hs, 1)) @ pivot.inverted()
    skin, hair, coat, trim = look["skin"], look["hair"], a["color"], look["trim"]
    denim = look.get("lower", "#253044")
    footwear = look.get("footwear", "classic")
    shoes = trim if footwear == "classic" else look["shoeColor"]
    short = look.get("sleeves") == "short"
    skirt = look["outfit"] in ("dress", "pinafore")
    shirt = look["outfit"] in ("shirt", "pinafore")

    def bind(o, b):
        bone = arm.data.bones[b]
        o.parent = arm
        o.parent_type = "BONE"
        o.parent_bone = b
        o.matrix_parent_inverse = (bone.matrix_local @ Matrix.Translation((0, bone.length, 0))).inverted()
        if b == "Head":
            o.matrix_parent_inverse = o.matrix_parent_inverse @ fit
        return o

    def add(b, pos, scale, col, rot=(0, 0, 0), kind="sphere", edge=0, glint=0):
        return bind(shape(kind, pos, scale, col, None, rot, bevel=edge, emit=glint), b)

    def head(*args, **kw):
        return add("Head", *args, **kw)

    detail = None
    if refine:
        import character_detail

        detail = character_detail.Detail(refine, actor_index, a, w, add, bind)

    add("Hips", (0, 0, 0.825), (0.207 * w, 0.145, 0.145), denim)
    if look.get("views", "none") != "none":
        sections = [
            (0.835, 0.21, 0.148, 3),
            (0.91, 0.237, 0.167, 3),
            (1.012, 0.238, 0.166, 2),
            (1.138, 0.244, 0.16, 1),
            (1.222, 0.242, 0.136, 0),
            (1.275, 0.183, 0.118, 0),
            (1.316, 0.088, 0.08, 0),
        ]
        verts = []
        n = 40
        for z, rx, ry, k in sections:
            for j in range(n):
                angle = j * 2 * pi / n
                blend = (sin(angle) + 1) / 2
                contour = look["frontFit"][k] * (1 - blend) + look["rearFit"][k] * blend
                verts.append((cos(angle) * rx * w * contour, sin(angle) * ry * look["depth"], z))
        polys = [
            (q + i, q + (i + 1) % n, q + n + (i + 1) % n, q + n + i)
            for q in range(0, len(verts) - n, n)
            for i in range(n)
        ]
        polys.extend([tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))])
        mesh = bpy.data.meshes.new("Multi-view garment")
        mesh.from_pydata(verts, [], polys)
        obj = bpy.data.objects.new(look["name"] + " · fitted torso", mesh)
        bpy.context.scene.collection.objects.link(obj)
        # A shallow shirt placket or an internal seam carries the material.
        seam = add("Spine1", (0, 0, 1.04), (0.01, 0.01, 0.01), coat)
        mesh.materials.append(seam.data.materials[0])
        for poly in mesh.polygons:
            poly.use_smooth = True
        bind(obj, "Spine1")
    else:
        add("Spine1", (0, 0, 1.05), (0.241 * w, 0.17, 0.298), coat)
        add("Spine", (0, 0, 0.919), (0.237 * w, 0.168, 0.135), coat)
    if look.get("views", "none") != "none" and not skirt:
        add(
            "Spine",
            (0, 0, 0.86),
            (0.264 * w, 0.178 * look["depth"], 0.032),
            trim,
            kind="cylinder",
            edge=0.17,
        )
    else:
        add("Spine", (0, 0, 0.869), (0.237 * w, 0.17, 0.044), denim if skirt else trim)
    add("Neck", (0, 0, 1.325), (0.089, 0.09, 0.133), skin)
    if look.get("scarf", True):
        add("Spine2", (0, 0, 1.267), (0.214 * w, 0.179, 0.088), trim)
        add("Spine2", (0, 0, 1.31), (0.176 * w, 0.159, 0.079), trim)
        add("Spine2", (-0.113 * w, -0.16, 1.19), (0.052, 0.031, 0.128), trim, (0, 0.27, -0.11))
    elif shirt:
        for i in (-1, 1):
            add(
                "Spine2",
                (i * 0.069, -0.11, 1.268),
                (0.078, 0.039, 0.042),
                coat,
                (0.25, i * 0.36, 0),
                kind="box",
                edge=0.24,
            )
        add("Spine1", (0, -0.165, 1.056), (0.009, 0.009, 0.15), coat)
        for z in (0.94, 1.025, 1.11, 1.195):
            add("Spine1", (0, -0.178, z), 0.012, "#f8f6e8")
        if not skirt:
            add("Spine", (0, -0.172, 0.869), (0.035, 0.013, 0.024), "#bfaf92", kind="box", edge=0.22)
    if look.get("bag") == "backpack":
        pack = look.get("packScale", 1)
        add(
            "Spine1", (0, 0.17, 1.075), (0.226 * w * pack, 0.108, 0.228 * pack), trim, kind="box", edge=0.55
        )
        if look.get("views", "none") != "none":
            add(
                "Spine1",
                (0, 0.271, 1.014),
                (0.181 * w * pack, 0.038, 0.087 * pack),
                trim,
                kind="box",
                edge=0.36,
            )
            add("Spine1", (0, 0.311, 1.039), (0.16 * w * pack, 0.007, 0.006), "#743142")
            add(
                "Spine1", (-0.08 * w, 0.319, 1.032), (0.009, 0.007, 0.016), "#e6b679", kind="box", edge=0.38
            )
            add(
                "Spine1",
                (0, 0.175, 1.073 + 0.222 * pack),
                (0.068, 0.056, 0.059),
                trim,
                (pi / 2, 0, 0),
                kind="torus",
            )
        for i in (-1, 1):
            add("Spine2", (i * 0.174 * w, -0.114, 1.157), (0.025, 0.027, 0.154), trim, (0, i * 0.16, 0))
            add("Spine2", (i * 0.184 * w, 0, 1.262), (0.037, 0.135, 0.043), trim)
            if look.get("views", "none") != "none":
                add("Spine2", (i * 0.155 * w, 0.12, 1.176), (0.034, 0.04, 0.143), trim, (0.32, i * 0.28, 0))
    if skirt:
        # A continuous pleated bell with a narrow waistband and a folded hem.
        fabric = denim
        rings = [(0.54, 0.308, 0.21), (0.555, 0.316, 0.218), (0.82, 0.242, 0.182), (0.914, 0.238, 0.172)]
        verts = []
        for z, rx, ry in rings:
            for j in range(72):
                angle = j * pi / 36
                radius = 1 + 0.048 * cos(18 * angle) * (0.93 - z) / 0.39
                verts.append((rx * w * radius * cos(angle), ry * radius * sin(angle), z))
        faces = [
            (k + j, k + (j + 1) % 72, k + 72 + (j + 1) % 72, k + 72 + j)
            for k in (0, 72, 144)
            for j in range(72)
        ]
        mesh = bpy.data.meshes.new("Pleats")
        mesh.from_pydata(verts, [], faces)
        hem = bpy.data.objects.new("Pleated skirt", mesh)
        bpy.context.scene.collection.objects.link(hem)
        band = add("Spine", (0, 0, 0.902), (0.253 * w, 0.181, 0.045), fabric)
        mesh.materials.append(band.data.materials[0])
        bind(hem, "Hips")
        if look["outfit"] == "pinafore":
            add("Spine1", (0, -0.141, 1.012), (0.164 * w, 0.051, 0.116), fabric, kind="box", edge=0.32)
            for i in (-1, 1):
                add(
                    "Spine2", (i * 0.108 * w, -0.144, 1.178), (0.03, 0.025, 0.134), fabric, (0, i * 0.15, 0)
                )
                add("Spine1", (i * 0.097 * w, -0.193, 1.1), 0.012, "#b6ad89")
    if look["outfit"] == "jacket":
        add("Spine1", (0, -0.165, 1.056), (0.015, 0.014, 0.17), denim)
        for z in (0.94, 1.025, 1.11, 1.195):
            add("Spine1", (0, -0.182, z), 0.017, trim)
    if look["outfit"] == "overalls":
        add("Spine1", (0, -0.137, 1.019), (0.148 * w, 0.042, 0.131), denim, kind="box", edge=0.24)
        add("Spine1", (0, -0.179, 1.009), (0.079, 0.012, 0.05), "#43658c", kind="box", edge=0.32)
    if look["outfit"] == "sweater":
        for z in (1, 1.068, 1.136):
            add("Spine1", (0, 0, z), (0.244 * w, 0.174, 0.021), trim)
    eyes = []
    for i, side in ((1, "Left"), (-1, "Right")):
        if look["outfit"] == "overalls":
            add("Spine2", (i * 0.115 * w, -0.137, 1.173), (0.036, 0.029, 0.114), denim)
            add("Spine1", (i * 0.112 * w, -0.181, 1.128), 0.022, trim)
        if look["outfit"] == "jacket":
            add("Spine", (i * 0.139 * w, -0.132, 0.965), (0.056, 0.013, 0.024), trim, (0, -0.48 * i, 0))
        x = i * 0.117 * w
        leg = skin if skirt else denim
        trousers = not skirt and look.get("source", "none") != "none"
        if trousers:
            add(side + "UpLeg", (x, 0, 0.634), (0.114 * w, 0.118, 0.24), leg, kind="cylinder", edge=0.36)
            add(side + "Leg", (x, 0, 0.323), (0.104 * w, 0.108, 0.198), leg, kind="cylinder", edge=0.36)
            add(side + "Leg", (x, 0, 0.165), (0.107 * w, 0.111, 0.032), leg, kind="cylinder", edge=0.21)
        else:
            add(side + "UpLeg", (x, 0, 0.634), (0.094 * w, 0.1, 0.239), leg)
            add(side + "Leg", (x, 0, 0.354), (0.078 * w, 0.085, 0.168), leg)
        if footwear in ("boots", "classic"):
            add(side + "Leg", (x, 0, 0.215), (0.09, 0.097, 0.124), shoes)
            add(side + "Leg", (x, 0, 0.294), (0.096, 0.105, 0.035), shoes)
            if footwear == "boots":
                add(side + "Leg", (x, 0, 0.334), (0.085, 0.091, 0.032), "#f9f2e6")
        elif not trousers:
            add(side + "Leg", (x, 0, 0.227), (0.085 * w, 0.085, 0.134), leg)
        if footwear == "sandals":
            add(side + "Foot", (x, -0.061, 0.091), (0.092, 0.15, 0.058), skin)
            for y in (-0.127, -0.025):
                add(side + "Foot", (x, y, 0.11), (0.099, 0.031, 0.053), shoes, (0, 0, 0.32 * i))
        else:
            add(side + "Foot", (x, -0.066, 0.099), (0.102, 0.157, 0.088), shoes)
        add(side + "Foot", (x, -0.061, 0.04), (0.106, 0.164, 0.035), "#402934", kind="box", edge=0.64)
        x = i * 0.207 * w

        def sleeve(b, d, sc, col, y=0, z=0):
            return add(side + b, (x + i * d, y, 1.23 + z), sc, col)

        if short:
            sleeve("Arm", 0.215, (0.143, 0.073, 0.071), skin)
            sleeve("Arm", 0.077, (0.155, 0.109, 0.106), coat)
            sleeve("Arm", 0.17, (0.032, 0.101, 0.1), coat)
        elif shirt:
            add(
                side + "Arm",
                (x + i * 0.135, 0, 1.23),
                (0.091, 0.095, 0.193),
                coat,
                (0, pi / 2, 0),
                kind="cylinder",
                edge=0.48,
            )
            add(
                side + "ForeArm",
                (x + i * 0.389, 0, 1.23),
                (0.085, 0.089, 0.148),
                coat,
                (0, pi / 2, 0),
                kind="cylinder",
                edge=0.43,
            )
        else:
            sleeve("Arm", 0.137, (0.215, 0.096, 0.096), coat)
        sleeve("ForeArm", 0.395, (0.165, 0.081, 0.081), skin if short else coat)
        if not short:
            sleeve("ForeArm", 0.499, (0.045, 0.084, 0.085), coat if shirt else trim)
        if look.get("watch") == side.lower():
            sleeve("ForeArm", 0.516, (0.031, 0.088, 0.085), "#392d29")
            sleeve("ForeArm", 0.516, (0.041, 0.018, 0.042), "#c9b797", -0.083)
            sleeve("ForeArm", 0.516, (0.032, 0.013, 0.032), "#fffae5", -0.097)
        if detail and detail.enabled("hands"):
            detail.hand(side, i, x)
            continue
        sleeve("Hand", 0.581, (0.089, 0.041, 0.065), skin)
        for j in range(4):
            sleeve(
                "Hand",
                0.645 - 0.008 * abs(j - 1.6),
                (0.053 - 0.005 * abs(j - 1.6), 0.022, 0.017),
                skin,
                -0.008,
                (j - 1.5) * 0.029,
            )
        sleeve("Hand", 0.588, (0.049, 0.029, 0.027), skin, -0.019, 0.054)
    # Face, ears, hair cap and layered fringe.
    head((0, 0, 1.628), (0.32, 0.288, 0.34), skin)
    head((0, -0.04, 1.548), (0.295 * look.get("jaw", 1), 0.261, 0.222), skin)
    head((0, -0.306, 1.543), (0.036, 0.028, 0.028), skin)
    style = look["style"]
    if style != "bald":
        extension = 0.10 * (look.get("nape", 1) - 1)
        head((0, 0.079, 1.734 - extension), (0.351, 0.305, 0.315 + extension), hair)
        if look.get("views", "none") != "none":
            head((0, 0.135, 1.65 - extension), (0.302, 0.219, 0.226 + extension), hair)
        head((0, 0.012, 1.852), (0.329, 0.308, 0.181), hair)
    if look.get("facialHair") == "beard":
        head((0, -0.053, 1.433), (0.255, 0.209, 0.154), hair)
    if look.get("glasses"):
        head((0, -0.332, 1.618), (0.054, 0.01, 0.01), hair)
    if style == "bun":
        head((0.126, 0.091, 1.994), (0.145, 0.118, 0.08), trim)
        head((0.146, 0.115, 2.067), (0.16, 0.149, 0.153), hair)
    if style == "bob":
        head((0, 0.135, 1.563), (0.348, 0.217, 0.279), hair)
    for i in (-1, 1):
        head((0.298 * i, -0.028, 1.56), (0.06, 0.046, 0.078), skin)
        head((0.314 * i, -0.061, 1.563), (0.028, 0.017, 0.041), "#b15f47")
        if style != "bald":
            head((0.301 * i, -0.088, 1.718), (0.049, 0.111, 0.151), hair, (0, 0.16 * i, 0))
        if style == "braids":
            for j in range(6):
                braid = head(
                    (i * (0.306 + 0.013 * j + 0.018 * (-1) ** j), 0.032, 1.53 - 0.057 * j),
                    (0.059, 0.073, 0.071),
                    hair,
                )
                if detail:
                    detail.braid(braid, i, j)
            for d in (-1, 1):
                bow = head(
                    (i * 0.365 + d * 0.046, -0.016, 1.309), (0.066, 0.038, 0.037), trim, (0, d * 0.41, 0)
                )
                if detail:
                    detail.braid(bow, i, 4)
        if look.get("facialHair") in ("beard", "moustache"):
            head((i * 0.055, -0.309, 1.518), (0.062, 0.016, 0.013), hair, (0, 0.20 * i, 0))
        if style == "bob":
            head((0.296 * i, 0.016, 1.538), (0.079, 0.153, 0.244), hair)
        if style == "curls":
            for j in range(5):
                head((i * (0.266 + 0.048 * sin(j)), 0.014, 1.57 + j * 0.091), (0.105, 0.156, 0.121), hair)
        if style == "bun":
            head((i * 0.31, -0.069, 1.499), 0.023, trim)
        x = i * 0.122 * look.get("eyeSpacing", 1)
        if look.get("glasses"):
            head((x, -0.328, 1.616), (0.121, 0.112, 0.049), hair, (pi / 2, 0, 0), kind="torus")
            head((i * 0.254, -0.176, 1.622), (0.012, 0.16, 0.012), hair, (0, 0, -0.23 * i))
        white = head((x, -0.269, 1.614), (0.069, 0.033, 0.08), "#fff5dc")
        iris = head((x, -0.295, 1.612), (0.048, 0.014, 0.063), look["eyes"])
        pupil = head((x, -0.306, 1.613), (0.032, 0.009, 0.046), "#1c1425")
        glow = head((x - 0.013, -0.316, 1.642), (0.014, 0.007, 0.015), "#fffdef", glint=0.55)
        brow = head((i * 0.125, -0.262, 1.733), (0.065, 0.015, 0.013), hair)
        layers = [white, iris, pupil, glow]
        if detail and detail.enabled("face"):
            layers.extend(detail.eye(x, i, iris, pupil, glow))
        eyes.append((i, [(ob, ob.location.copy(), ob.scale.copy()) for ob in layers], brow))
    if style in ("parted", "braids"):
        part = 0.086 if style == "parted" else 0
        for i in (-1, 1):
            span = 0.327 - i * part
            for j in range(3):
                head(
                    (part + i * span * 0.48, -0.192 + j * 0.04, 1.858 + j * 0.027),
                    (span * 0.595, 0.107, 0.081),
                    hair,
                    (0, i * 0.45, 0),
                )
    for j in range(0 if style in ("parted", "braids", "bald") else 6):
        x = (j - 2.5) * 0.097
        z = 1.862 + 0.022 * cos(j * 1.41)
        if style == "crop":
            z += 0.04
        head(
            (x, -0.236 + 0.097 * (x / 0.25) ** 2, z),
            (0.087, 0.084, 0.117 if style == "curls" else 0.095),
            hair,
            (0, 0.61, 0),
        )
    mouth = []
    for j in range(-6, 7):
        x = j / 6
        ob = head((x * 0.071, -0.272 + 0.009 * x * x, 1.461), (0.011, 0.009, 0.009), "#672631")
        mouth.append((x, ob))
    opening = head((0, -0.273, 1.46), (0.01, 0.01, 0.01), "#572437")
    if detail:
        detail.finish()
    root.scale = (a["height"] / stature(look),) * 3
    return dict(
        arm=arm,
        detail=detail,
        eyes=eyes,
        mouth=mouth,
        opening=opening,
        look=look,
        source=source,
        bases={b.name: b.matrix_local.to_quaternion() for b in arm.data.bones},
    )


def key(obj, k, v, f):
    setattr(obj, k, v)
    obj.keyframe_insert(data_path=k, frame=f)


def face(r, t, u, f):
    h = r["look"]
    curve = u * u * (3 - 2 * u)
    cue = r.get("cue", {})
    if cue.get("respond") is not None:
        curve = cue["respond"]

    def weight(m):
        return h["intensity"] * ((1 - curve) * (h["expression"] == m) + curve * (h["finish"] == m))

    smile, sad, wow, anger, drowsy = [weight(x) for x in ("smile", "sad", "surprise", "angry", "sleepy")]
    detail = r.get("detail")
    refined = detail and detail.enabled("face")
    blink_time = t - detail.index * 1.22 if refined else t
    blink = exp(-(((blink_time % 3.8 - 0.96) / 0.068) ** 2)) if h["blink"] else 0
    lid = max(0.035, (1 - 0.95 * blink) * (1 - 0.69 * drowsy - 0.16 * smile - 0.18 * anger + 0.1 * wow))
    gaze = h["gaze"]
    dx = 0.014 * ((gaze == "right") - (gaze == "left"))
    dz = 0.012 * ((gaze == "up") - (gaze == "down"))
    if refined:
        dx += 0.004 * sin(2.4 * t + detail.index) * sin(pi * u)
        dz += 0.003 * cos(3.1 * t + detail.index) * sin(pi * u)
        lid *= 1 - 0.085 * smile
    if detail:
        detail.animate(t, u, f, key, lid, smile)
    dx += cue.get("dx", 0)
    dz += cue.get("dz", 0)
    scale = 0.84 if r.get("performance") and r["performance"][2].get("proportions") else 1
    for i, parts, brow in r["eyes"]:
        for n, (obj, p, sc) in enumerate(parts):
            depth = 0.47 if scale < 1 else 1
            key(obj, "scale", (sc.x * scale, sc.y * depth, sc.z * lid * scale), f)
            surface_y = -0.27 + (p.y + 0.269) * depth if scale < 1 else p.y
            key(
                obj,
                "location",
                (p.x + (dx if n else 0), surface_y, 1.614 + lid * ((p.z - 1.614) * scale + dz * (n != 0))),
                f,
            )
        lift = (
            (0.011 * smile + 0.007 * sin(pi * u) * sin(3 * t + i * 0.45 + detail.index) - 0.009 * blink)
            if refined
            else 0
        )
        key(
            brow,
            "rotation_euler",
            (0, i * (0.34 * sad - 0.38 * anger + (0.12 * smile if refined else 0)), 0),
            f,
        )
        key(
            brow,
            "location",
            (i * 0.125, -0.269, 1.728 + 0.03 * wow - 0.027 * anger + 0.009 * sad + lift),
            f,
        )

    def surface(x, z):
        return -0.044 - 0.261 * math.sqrt(max(0.01, 1 - (x / 0.295) ** 2 - ((z - 1.548) / 0.222) ** 2))

    for k, obj in r["mouth"]:
        x = k * 0.072 * (1 - 0.65 * wow + (0.18 * smile if refined else 0))
        z = 1.465 + (0.036 * smile - 0.032 * sad - 0.013 * anger) * k * k
        if refined:
            z += 0.006 * smile * k
        key(obj, "location", (x, surface(x, z), z), f)
    key(r["opening"], "scale", (0.002 + 0.037 * wow, 0.008, 0.002 + 0.04 * wow), f)
    key(r["opening"], "location", (0, surface(0, 1.465), 1.465), f)


def rot(axis, angle):
    return Quaternion(axis, angle)


def capture(r, elapsed):
    src = r["source"]
    h = r["look"]
    rows = src["rows"]
    x = (elapsed * h["speed"] + h["offset"]) / src["dt"]
    x = x % len(rows) if h["loop"] else min(x, len(rows) - 1)
    lo = int(x)
    hi = (lo + 1) % len(rows) if h["loop"] else min(lo + 1, len(rows) - 1)
    a, b = rows[lo], rows[hi]
    # Convert the source's right-handed Y-up coordinates to Blender Z-up.
    axes = {"X": (1, 0, 0), "Y": (0, 0, 1), "Z": (0, -1, 0)}
    rotations = {}
    for bone, (j, order, _, _) in src["joints"].items():

        def sample(row):
            q = Quaternion()
            for k, axis in enumerate(order):
                q = q @ rot(axes[axis], radians(row[j + k]))
            return q

        rotations[bone] = sample(a).slerp(sample(b), x - lo)
    root = Vector(a[:3]).lerp(Vector(b[:3]), x - lo) - Vector(rows[0][:3])
    length = sum(Vector(src["joints"]["Left" + k][2]).length for k in ("Leg", "Foot"))
    root *= 0.69 / max(0.01, length)
    return rotations, Vector((root.x if h["travel"] else 0, -root.z if h["travel"] else 0, root.y))


def animate(r, a, t, u, f, seconds):
    h = r["look"]
    motion = a["motion"]
    arm = r["arm"]
    X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    elapsed = (f - 1) / 24
    if r.get("performance"):
        from performance_cues import performance

        cast, idx, opts = r["performance"]
        r["cue"] = performance(cast, idx, u, opts)
    face(r, t, u, f)
    if motion == "capture":
        angles, shift = capture(r, elapsed)
    else:
        running = motion == "run"
        gait = running or motion == "walk"
        distance = (Vector(a["end"]) - Vector(a["start"])).length
        stride = (1.03 if running else 0.68) * a["height"]
        phase = (
            2 * pi * u * (distance / stride if distance > 0.01 else seconds * (1.55 if running else 0.98))
        )
        pulse = sin(pi * u) ** 1.5
        # Plant alternating feet. Shorten the effective hip-to-ankle reach at foot strike.
        travel = stride / (a["height"] / stature(h))
        contact = 0.36 if running else 0.5
        progress = (phase / (2 * pi)) % 0.5
        separation = travel * min(contact / 2, abs(progress - 0.25))
        lift = math.sqrt(max(0.01, 0.685**2 - separation**2)) - 0.69 if gait else 0
        if running and progress > contact:
            lift += 0.10 * sin(pi * (progress - contact) / (0.5 - contact))
        shift = Vector((0.026 * cos(phase) if gait else 0, 0, lift))
        gaze = h["gaze"]
        look = 0.33 * ((gaze == "right") - (gaze == "left"))
        incline = 0.22 * ((gaze == "down") - (gaze == "up"))
        angles = {
            "Spine1": rot(
                X, 0.015 * sin(3 * t) + (0.62 * pulse if motion == "bow" else 0.11 if running else 0)
            ),
            "Spine2": rot(Z, 0.09 * sin(phase) if gait else 0.033 * sin(2 * t)),
            "Head": rot(Z, look + 0.036 * sin(1.7 * t))
            @ rot(Y, 0.105 * pulse * (motion == "wave"))
            @ rot(X, incline + (0.24 * sin(4 * pi * u) * pulse if motion == "nod" else 0)),
        }
        for i, side in ((1, "Left"), (-1, "Right")):
            swing = i * sin(phase) if gait else 0
            wave = pulse if i == 1 and motion == "wave" else 0
            reach = pulse if i == 1 and motion == "reach" else 0
            angle = 1.36 - 1.67 * wave
            angles[side + "Arm"] = rot(X, -0.47 * swing + 1.23 * reach) @ rot(Y, i * angle)
            angles[side + "ForeArm"] = rot(Y, -i * wave * (0.95 + 0.34 * sin(t * 9))) @ rot(
                Z, -i * (0.18 + 0.13 * reach + 0.71 * running)
            )
            angles[side + "Hand"] = rot(Y, i * 0.16 * wave * cos(9 * t))
            if gait:
                # Solve two linked segments against a fixed floor during stance.
                v = (phase / (2 * pi) + (0 if i == 1 else 0.5)) % 1
                swing_u = max(0, (v - contact) / (1 - contact))
                forward = travel * (
                    (contact / 2 - v)
                    if v <= contact
                    else contact * (swing_u * swing_u * (3 - 2 * swing_u) - 0.5)
                )
                high = 0.69 + lift - (0.25 if running else 0.12) * sin(pi * swing_u) ** 2
                bend = math.acos(
                    max(
                        -1,
                        min(1, (forward * forward + high * high - 0.35**2 - 0.34**2) / (2 * 0.35 * 0.34)),
                    )
                )
                hip = math.atan2(forward, high) + math.atan2(0.34 * sin(bend), 0.35 + 0.34 * cos(bend))
                angles[side + "UpLeg"] = rot(X, hip)
                angles[side + "Leg"] = rot(X, -bend)
                angles[side + "Foot"] = rot(X, bend - hip)
    if r.get("cue") and motion != "capture":
        cue = r["cue"]
        lean = cue["weight"]
        angles["Spine"] = rot(Y, lean)
        angles["Spine1"] = rot(Y, lean * 0.48) @ angles["Spine1"]
        angles["Spine2"] = rot(Z, cue["yaw"] * 0.21) @ rot(Y, -lean * 0.7) @ angles["Spine2"]
        angles["Head"] = rot(Z, cue["yaw"]) @ rot(X, cue["pitch"]) @ rot(Y, -lean * 0.78) @ angles["Head"]
    for bone in arm.pose.bones:
        basis = r["bases"][bone.name]
        q = basis.inverted() @ angles.get(bone.name, Quaternion()) @ basis
        if q.dot(bone.rotation_quaternion) < 0:
            q.negate()
        key(bone, "rotation_quaternion", q, f)
    key(arm.pose.bones["Hips"], "location", r["bases"]["Hips"].inverted() @ shift, f)
    return shift
