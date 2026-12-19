"""Blender-only scene compiler. Reads the validated numeric plan from a private job folder."""

import bpy
import sys
import json
import random
import math
from pathlib import Path
from math import sin, cos, pi, radians
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import character_rig  # noqa: E402
import performance_cues

folder = Path(sys.argv[-1])
job = json.loads((folder / "scene.json").read_text())
cfg = job["scene"]
N = job["frames"]
preview = job["preview"]
rng = random.Random(cfg["seed"])
U = rng.uniform
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.frame_start = 1
s.frame_end = N
s.render.fps = 24
s.render.engine = "CYCLES"
s.render.resolution_percentage = 100
s.render.resolution_x, s.render.resolution_y = job["size"]
s.render.use_persistent_data = True
s.cycles.samples = 4 if preview else (8 if cfg["quality"] == "fast" else 36)
s.cycles.max_bounces = 4
s.cycles.use_denoising = True
s.render.film_transparent = False
s.view_settings.view_transform = "AgX"
s.view_settings.look = "AgX - Medium High Contrast"
s.render.image_settings.color_mode = "RGB"
s.render.image_settings.file_format = "JPEG" if preview else "PNG"
s.render.image_settings.compression = 12
s.render.image_settings.quality = 91
s.render.filepath = "//renders/shot_"
prefs = bpy.context.preferences.addons["cycles"].preferences
try:
    prefs.compute_device_type = "OPTIX"
    prefs.refresh_devices()
    if any(d.type == "OPTIX" for d in prefs.devices):
        for d in prefs.devices:
            d.use = d.type == "OPTIX"
        s.cycles.device = "GPU"
        s.cycles.denoiser = "OPTIX"
except (RuntimeError, TypeError):
    s.cycles.device = "CPU"
s.world = bpy.data.worlds.new("Sky")
s.world.use_nodes = True
sky = s.world.node_tree.nodes.get("Background")


def rgb(h):
    return tuple((int(h[i : i + 2], 16) / 255) ** 2.2 for i in [1, 3, 5])


def mat(c, metal=0, emit=0):
    name = f"{c} / {metal} / {emit}"
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = (*rgb(c), 1)
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = 0.31 if metal else 0.6
    if emit:
        bs.inputs["Emission Color"].default_value = (*rgb(c), 1)
        bs.inputs["Emission Strength"].default_value = emit
    return m


def empty(name, pos=(0, 0, 0), parent=None):
    o = bpy.data.objects.new(name, None)
    s.collection.objects.link(o)
    o.parent = parent
    o.location = pos
    o.empty_display_size = 0.15
    return o


# Shared mesh instances keep dense sets cheap to animate.
templates = {}


def shape(kind, pos, size, c, parent=None, rot=(0, 0, 0), bevel=0, metal=0, emit=0):
    key = kind, c, metal, emit
    if key not in templates:
        if kind == "sphere":
            bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14)
        elif kind == "rock":
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1)
        elif kind == "cone":
            bpy.ops.mesh.primitive_cone_add(vertices=10, radius1=1, radius2=0.04)
        elif kind == "cylinder":
            bpy.ops.mesh.primitive_cylinder_add(vertices=36)
        elif kind == "torus":
            bpy.ops.mesh.primitive_torus_add(major_radius=0.78, minor_radius=0.22)
        else:
            bpy.ops.mesh.primitive_cube_add()
        o = bpy.context.object
        if kind in ("sphere", "torus"):
            for poly in o.data.polygons:
                poly.use_smooth = True
        o.data.materials.append(mat(c, metal, emit))
        templates[key] = o.data
    else:
        o = bpy.data.objects.new(kind, templates[key])
        s.collection.objects.link(o)
    o.parent = parent
    o.location = pos
    o.scale = size if isinstance(size, tuple) else (size,) * 3
    o.rotation_euler = rot
    if bevel:
        mod = o.modifiers.new("Soft edges", "BEVEL")
        mod.width = bevel
        mod.segments = 5
        o.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return o


def light(name, kind, pos, color, power, radius, parent=None):
    data = bpy.data.lights.new(name, kind)
    data.energy = power
    data.color = rgb(color)
    if kind == "AREA":
        data.shape = "DISK"
        data.size = radius
    if kind == "POINT":
        data.shadow_soft_size = radius
    if kind == "SUN":
        data.angle = radius
    o = bpy.data.objects.new(name, data)
    s.collection.objects.link(o)
    o.parent = parent
    o.location = pos
    if kind != "POINT":
        o.rotation_euler = (-Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    return o


world, sun, accent, fill, intensity = {
    "daylight": ("#bcdfff", "#fff4d8", "#8bcdff", "#fff2ee", 3.3),
    "sunset": ("#f5a474", "#ffb456", "#ff9950", "#b1d6ff", 2.5),
    "moonlight": ("#394e89", "#749cff", "#fea450", "#91aaff", 0.85),
    "neon": ("#291445", "#42edff", "#ff357c", "#6b94ff", 1.3),
}[cfg["light"]]
env = cfg["set"]
sky.inputs["Color"].default_value = (*rgb(world if env != "space" else "#0a1027"), 1)
sky.inputs["Strength"].default_value = 0.54
light("Key", "SUN", (-6, 3, 6), sun, intensity, 0.16)
light("Softbox", "AREA", (3, -5, 6), fill, 610, 5)
light("Rim", "AREA", (-3, 4, 4), accent, 850, 3)
light("Bounce", "AREA", (-4, -2, 3), "#ffe6c3", 240, 4)
if env != "space":
    ground = {"forest": "#497560", "city": "#293353", "studio": "#596887", "desert": "#e1985a"}[env]
    shape("box", (0, 0, -0.08), (90, 90, 0.08), ground)
if env == "forest":
    for i in range(90):
        x, y = U(-17, 17), U(3.2, 21)
        if i % 4 == 0:
            x, y = rng.choice((-1, 1)) * U(5, 14), U(-6, 4)
        h = U(3, 10)
        shape("cylinder", (x, y, h * 0.22), (0.16, 0.16, h * 0.23), "#553632")
        shade = rng.choice(["#184746", "#28776b", "#294951", "#538b6c", "#416565"])
        for j in range(3):
            shape(
                "cone",
                (x, y, h * (0.42 + 0.2 * j)),
                (h * (0.23 - 0.031 * j), h * (0.23 - 0.031 * j), h * 0.24),
                shade,
                rot=(0, 0, j),
            )
    for i in range(210):
        x, y = U(-9, 9), U(-4, 8)
        if abs(y) < 1.07 and abs(x) < 4.2:
            continue
        k = U(0.12, 0.48)
        shape(
            "rock",
            (x, y, 0),
            (k * 1.6, k, k * 0.8),
            rng.choice(["#4a7564", "#79994c", "#2d554a", "#456462"]),
        )
        if i % 2:
            for j in (-1, 0, 1):
                shape(
                    "sphere",
                    (x + j * 0.135, y, k * 0.7),
                    (0.065, 0.065, k * 0.95),
                    "#91ad53",
                    rot=(0, j * 0.57, 0),
                )
    for i in range(110):
        x, y = U(-4.6, 4.6), U(-1.3, 1.3)
        shape(
            "rock",
            (x, y, 0.008),
            (U(0.024, 0.12), 0.046, 0.009),
            rng.choice(["#e9944c", "#ffbf58", "#7b9346"]),
            rot=(0, 0, U(0, 6)),
        )
    for i in range(90):
        shape("rock", (U(-8, 8), U(1.7, 9), U(0.3, 5)), U(0.009, 0.036), "#ffd674", emit=5)
elif env == "city":
    for i in range(-8, 9):
        for row in (0, 1):
            x = i * 2.35 + row * 1.3
            y = 5.5 + row * 5
            h = U(3, 10) + row * 4
            shape(
                "box",
                (x, y, h / 2),
                (1, 1, h / 2),
                rng.choice(["#182943", "#364679", "#39455a"]),
                bevel=0.04,
            )
            for floor in range(1, int(h * 1.5)):
                for dx in (-0.6, 0, 0.6):
                    if rng.random() < 0.54:
                        shape(
                            "box",
                            (x + dx, y - 1.01, floor * 0.62),
                            (0.16, 0.016, 0.105),
                            rng.choice([accent, fill, "#ffdd9e"]),
                            emit=2,
                        )
    for i in range(-5, 6):
        shape("box", (i * 2, -1.7, 0.01), (0.65, 0.04, 0.01), "#ffb945")
elif env == "desert":
    for i in range(48):
        x, y, h = U(-35, 35), U(6, 35), U(1.4, 6)
        shape(
            "rock",
            (x, y, 0),
            (h * 1.55, h * 0.94, h),
            rng.choice(["#a25640", "#d67d46", "#f3ab64"]),
            rot=(0, 0, U(-1, 1)),
        )
    for i in range(105):
        shape("rock", (U(-9, 9), U(1.3, 6), 0), U(0.04, 0.31), "#c07142")
elif env == "space":
    for i in range(850):
        shape("rock", (U(-48, 48), U(12, 48), U(-20, 28)), U(0.008, 0.066), "#d8eaff", emit=5)
    shape("sphere", (-6, 19, 5), 4, "#bd7556")
    shape("torus", (-6, 19, 5), (8, 8, 0.35), "#ffce98", rot=(0.25, 0.25, 0))


def robot(root, c):
    # Joint hierarchy with separate shoulder, elbow, hip, knee and neck controls.
    dark = "#172943"
    ivory = "#fff1d2"
    hips = empty("Hips", (0, 0, 0.39), root)
    shape("box", (0, 0, 0.14), (0.225, 0.151, 0.208), c, hips, bevel=0.46, metal=0.28)
    shape("box", (0, -0.151, 0.14), (0.116, 0.016, 0.081), ivory, hips, bevel=0.24)
    shape("sphere", (0, -0.174, 0.14), (0.047, 0.012, 0.047), "#37e9ff", hips, emit=2)
    head = empty("Neck", (0, 0, 0.345), hips)
    shape("box", (0, 0, 0.192), (0.326, 0.231, 0.244), ivory, head, bevel=0.68, metal=0.13)
    shape("box", (0, -0.144, 0.181), (0.284, 0.12, 0.187), dark, head, bevel=0.76, metal=0.3)
    shape("cylinder", (0, 0, 0.484), (0.015, 0.015, 0.066), dark, head)
    shape("sphere", (0, 0, 0.552), 0.044, c, head, metal=0.3)
    joints = []
    for side in (-1, 1):
        shape("sphere", (side * 0.314, 0, 0.18), (0.049, 0.118, 0.121), c, head, metal=0.26)
        eye = shape(
            "sphere", (side * 0.103, -0.261, 0.186), (0.029, 0.013, 0.055), "#73f4ff", head, emit=3.3
        )
        arm = empty("Shoulder", (0.247 * side, 0, 0.241), hips)
        shape("sphere", (0, 0, 0), 0.071, dark, arm, metal=0.46)
        shape("cylinder", (0, 0, -0.101), (0.063, 0.063, 0.078), ivory, arm)
        wrist = empty("Elbow", (0, 0, -0.195), arm)
        shape("sphere", (0, 0, 0), 0.059, dark, wrist)
        shape("box", (0, 0, -0.109), (0.079, 0.081, 0.105), c, wrist, bevel=0.56)
        shape("sphere", (0, 0, -0.218), (0.075, 0.072, 0.077), dark, wrist)
        shape("sphere", (-side * 0.062, -0.026, -0.197), 0.037, dark, wrist)
        leg = empty("Hip", (side * 0.124, 0, -0.058), hips)
        shape("cylinder", (0, 0, -0.071), (0.062, 0.062, 0.079), dark, leg)
        knee = empty("Knee", (0, 0, -0.138), leg)
        shape("cylinder", (0, 0, -0.071), (0.081, 0.081, 0.075), ivory, knee)
        shape("box", (0, -0.035, -0.139), (0.104, 0.145, 0.055), dark, knee, bevel=0.46)
        joints.append((side, eye, arm, wrist, leg, knee))
    return hips, head, joints


def key(o, path, value, f):
    setattr(o, path, value)
    o.keyframe_insert(data_path=path, frame=f)


def pose(rig, motion, t, u, f):
    hips, head, joints = rig
    walk = motion == "walk"
    wave = sin(pi * u) ** 0.52 if motion == "wave" else 0
    phase = t * 6.28
    key(head, "rotation_euler", (0.045 * sin(3 * t), 0.17 * wave, 0.19 * sin(t * 1.94)), f)
    for side, eye, arm, wrist, leg, knee in joints:
        a = side * sin(phase) if walk else 0
        raise_arm = wave if side == 1 else 0
        key(arm, "rotation_euler", (-0.45 * a, -side * (0.18 + raise_arm * 2.03), 0), f)
        key(wrist, "rotation_euler", (-0.25, -raise_arm * (0.58 + 0.49 * sin(11 * t)), 0), f)
        key(leg, "rotation_euler", (0.47 * a, 0, 0), f)
        key(knee, "rotation_euler", (-0.46 * max(0, side * cos(phase)) if walk else 0, 0, 0), f)
        key(
            eye,
            "scale",
            (0.029, 0.013, 0.055 * (1 - 0.92 * math.exp(-(((t % 3.1 - 1.42) / 0.07) ** 2)))),
            f,
        )
    key(hips, "location", (0, 0, 0.39 - (0.019 * sin(phase) ** 2 if walk else 0)), f)


def imported(i, root, a):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(folder / f"model{i}.glb"), import_pack_images=True)
    objs = set(bpy.data.objects) - before
    bpy.context.view_layer.update()
    coords = [o.matrix_world @ Vector(pt) for o in objs if o.type == "MESH" for pt in o.bound_box]
    if not coords:
        raise ValueError("The GLB contains no visible mesh")
    lo = Vector(min(x[k] for x in coords) for k in range(3))
    hi = Vector(max(x[k] for x in coords) for k in range(3))
    asset = empty("Model base", parent=root)
    for o in objs:
        if not o.parent:
            o.parent = asset
        if o.type in ("CAMERA", "LIGHT"):
            o.hide_render = True
        if a["kind"] == "lantern" and o.type == "MESH" and o.name.split(".")[0] == "part0":
            o.data.materials.clear()
            o.data.materials.append(mat("#ffb833", emit=4))
    asset.location = (-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)
    root.scale = (a["height"] / max(0.001, hi.z - lo.z),) * 3
    if a["kind"] == "lantern":
        light("Lantern glow", "POINT", (0, -0.35, 0.5), "#ff9b32", 70, 0.4, root)


set_objects = set(bpy.data.objects)
rigs = []
for i, a in enumerate(cfg["actors"]):
    kind = a["kind"]
    root = empty(f"{i + 1:02} · {kind}")
    rig = None
    if kind == "character":
        realism = job.get("realism", {}) if job.get("precision") == "cel" else {}
        if realism.get("proportions"):
            a = dict(a, character=[performance_cues.calibrated(a)])
        source = json.loads((folder / f"motion{i}.json").read_text()) if a["motion"] == "capture" else None
        rig = character_rig.build(
            root, a, shape, source, job.get("refine") if job.get("precision") == "cel" else None, i
        )
        if realism:
            rig["performance"] = (cfg["actors"], i, realism)
    elif kind == "robot":
        rig = robot(root, a["color"])
        root.scale = (a["height"] / 1.33,) * 3
    elif kind in ("box", "sphere", "cone", "torus", "cylinder"):
        shape(
            kind,
            (0, 0, 0.5),
            0.5,
            a["color"],
            root,
            bevel=0.14 if kind == "box" else 0,
            metal=0.34,
            rot=(pi / 2, 0, 0) if kind == "torus" else (0, 0, 0),
        )
        root.scale = (a["height"],) * 3
    else:
        imported(i, root, a)
    if a["motion"] == "launch":
        shape("cone", (0, 0, -0.23), (0.119, 0.119, 0.32), "#ffad38", root, rot=(pi, 0, 0), emit=5)
        light("Jet", "POINT", (0, 0, -0.35), "#ff8c35", 100, 0.18, root)
    rigs.append((a, root, rig))

camera = bpy.data.cameras.new("Cinema")
cam = bpy.data.objects.new("Camera", camera)
s.collection.objects.link(cam)
s.camera = cam
camera.lens = cfg["lens"]
camera.dof.use_dof = True
camera.dof.aperture_fstop = 4.5
camera.sensor_fit = "HORIZONTAL" if job["size"][0] > job["size"][1] else "VERTICAL"
move = cfg["camera"]
start = None
for f in range(1, N + 1):
    u = (f - 1) / max(1, N - 1)
    t = job["start"] + (f - 1) / 24
    ease = u * u * (3 - 2 * u)
    for idx, (a, root, rig) in enumerate(rigs):
        motion = a["motion"]
        pt = Vector(a["start"]).lerp(Vector(a["end"]), u * u if motion == "launch" else u)
        heading = radians(a["heading"])
        if motion == "hover":
            pt.z += a["height"] * (0.25 + 0.089 * sin(3 * t))
        if motion == "bounce":
            pt.z += a["height"] * 0.75 * abs(sin(t * pi * 1.5))
        if motion == "spin":
            heading += u * 2 * pi
        if motion in ("walk", "run"):
            d = Vector(a["end"]) - Vector(a["start"])
            if d.xy.length > 0.001:
                heading += math.atan2(d.x, -d.y)
        key(root, "location", pt, f)
        key(root, "rotation_euler", (0, 0, heading), f)
        if a["kind"] == "character":
            shift = character_rig.animate(rig, a, t, u, f, N / 24)
            if motion == "capture":
                pt += root.rotation_euler.to_matrix() @ shift * root.scale.x
        elif rig:
            pose(rig, motion, t, u, f)
        if idx == cfg["focus"]:
            target = pt + Vector((0, 0, a["height"] * 0.52))
            framing = "body"
            if a["kind"] == "character":
                framing = a["character"][0]["framing"]
                if framing != "body":
                    eye = 1.36 + 0.23 * a["character"][0].get("headScale", 1)
                    target = pt + Vector((0, 0, root.scale.x * (eye if framing == "face" else 1.37)))
    if (
        framing == "body"
        and move == "locked"
        and len(rigs) > 1
        and all(
            actor["kind"] == "character" and actor["character"][0].get("source", "none") != "none"
            for actor, _, _ in rigs
        )
    ):
        target.x = (min(o.location.x for _, o, _ in rigs) + max(o.location.x for _, o, _ in rigs)) / 2
    if start is None:
        start = target.copy()
    if move == "locked":
        target = start
    angle = radians(cfg["angle"] + (ease - 0.5) * 68 * (move == "orbit"))
    el = radians(min(87, cfg["elevation"] + ease * 24 * (move == "crane")))
    dist = cfg["distance"] * {"push": 1.18 - 0.32 * ease, "pull": 0.94 + 0.56 * ease}.get(move, 1)
    dist *= {"portrait": 0.69, "face": 0.47}.get(framing, 1)
    offset = Vector((sin(angle) * cos(el), -cos(angle) * cos(el), sin(el))) * dist
    key(cam, "location", target + offset, f)
    key(cam, "rotation_euler", (-offset).to_track_quat("-Z", "Y").to_euler(), f)
    key(camera.dof, "focus_distance", dist, f)
s.frame_set(1)
bpy.context.view_layer.objects.active = cam
if job.get("precision"):
    import precision_worker

    precision_worker.render(s, cam, rigs, set_objects, job, folder)
elif not preview:
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "scene.blend"), compress=True)
for idx, f in enumerate([] if job.get("precision") else (1, 1 + N // 2, N) if preview else range(1, N + 1)):
    s.frame_set(f)
    s.render.filepath = str(folder / (f"frame{idx}.jpg" if preview else f"frame{f:04d}.png"))
    bpy.ops.render.render(write_still=True)
