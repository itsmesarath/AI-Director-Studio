"""Studio's Blender subprocess only. Reuse the animated rigs and camera exactly."""

import json
import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view


def cel(mat, lighting=None):
    tree = mat.node_tree
    bs = tree.nodes.get("Principled BSDF")
    if not bs:
        return
    color = tuple(bs.inputs["Base Color"].default_value)[:3]
    tree.nodes.clear()
    link = tree.links.new

    def node(t):
        return tree.nodes.new("ShaderNode" + t)

    geom = node("NewGeometry")
    dot = node("VectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (-0.53, -0.45, 0.72)
    if lighting:
        dot.inputs[1].default_value = Vector(lighting["key"]).normalized()
    link(geom.outputs["Normal"], dot.inputs[0])
    light = node("ValToRGB")
    light.color_ramp.interpolation = "CONSTANT"
    dark, lit = light.color_ramp.elements
    dark.position = 0
    dark.color = (*[x * y + 0.006 for x, y in zip(color, (0.48, 0.5, 0.61))], 1)
    lit.position = 0.17
    lit.color = (*[x * y + 0.002 for x, y in zip(color, (1.04, 0.97, 0.9))], 1)
    if lighting:
        bounce = lighting["bounce"]
        dark.color = (*[x * (0.50 + 0.19 * b) + 0.005 * b for x, b in zip(color, bounce)], 1)
        lit.position = 0.24
        lit.color = (
            *[x * gain * y + 0.002 for x, y, gain in zip(color, lighting["tint"], (1.09, 1, 0.97))],
            1,
        )
        soft = light.color_ramp.elements.new(0.055)
        soft.color = (*[a * 0.48 + b * 0.52 for a, b in zip(dark.color[:3], lit.color[:3])], 1)
        gleam = light.color_ramp.elements.new(0.86)
        gleam.color = (*[x * 1.07 + 0.028 * y for x, y in zip(lit.color[:3], lighting["tint"])], 1)
    link(dot.outputs["Value"], light.inputs[0])
    edge = node("LayerWeight")
    edge.inputs["Blend"].default_value = 0.5
    contour = node("Math")
    contour.operation = "GREATER_THAN"
    contour.inputs[1].default_value = 0.73 if lighting else 0.76
    link(edge.outputs["Facing"], contour.inputs[0])
    tint = node("MixRGB")
    tint.inputs[2].default_value = (0.014, 0.009, 0.019, 1)
    link(contour.outputs[0], tint.inputs[0])
    link(light.outputs[0], tint.inputs[1])
    paint = node("Emission")
    link(tint.outputs[0], paint.inputs[0])
    link(paint.outputs[0], node("OutputMaterial").inputs[0])


def contact(root):
    # A soft grounding shadow follows each actor across the floor in world space.
    bpy.ops.mesh.primitive_plane_add(size=2)
    plane = bpy.context.object
    plane.parent = root
    plane.location = (0, 0.025, 0.002)
    plane.scale = (0.57, 0.35, 1)
    m = bpy.data.materials.new("Ground contact")
    m.use_nodes = True
    plane.data.materials.append(m)
    t = m.node_tree
    t.nodes.clear()
    v = t.nodes.new("ShaderNodeVectorMath")
    v.operation = "DISTANCE"
    v.inputs[1].default_value = (0.5, 0.5, 0)
    t.links.new(t.nodes.new("ShaderNodeTexCoord").outputs["UV"], v.inputs[0])
    fade = t.nodes.new("ShaderNodeMapRange")
    fade.inputs[2].default_value = 0.5
    fade.inputs[3].default_value = 0.29
    fade.inputs[4].default_value = 1
    t.links.new(v.outputs["Value"], fade.inputs[0])
    shader = t.nodes.new("ShaderNodeBsdfTransparent")
    t.links.new(fade.outputs[0], shader.inputs[0])
    t.links.new(shader.outputs[0], t.nodes.new("ShaderNodeOutputMaterial").inputs[0])


def track(s, cam, rigs):
    points = []
    for _, root, rig in rigs:
        arm = rig["arm"]
        row = {}

        def add(key, world):
            v = world_to_camera_view(s, cam, world)
            row[key] = [round(v.x, 6), round(1 - v.y, 6), round(v.z, 5)]

        for name in (
            "Head",
            "LeftHand",
            "RightHand",
            "LeftFoot",
            "RightFoot",
            "Hips",
            "LeftArm",
            "RightArm",
        ):
            bone = arm.pose.bones[name]
            add(name, arm.matrix_world @ bone.tail)
        head = arm.pose.bones["Head"]
        forward = head.matrix.to_quaternion() @ Vector((0, 0, 1))
        add("Face", arm.matrix_world @ ((head.head + head.tail) * 0.5 + forward * 0.27))
        row["pitch"] = round(head.matrix_basis.to_euler("XYZ").x, 6)
        points.append(row)
    return points


def render(s, cam, rigs, set_objects, job, folder):
    cast = [o for o in bpy.data.objects if o not in set_objects and o.type == "MESH"]
    if job["precision"] == "plate":
        for o in cast:
            o.hide_render = True
        s.render.filepath = str(folder / "empty.png")
        bpy.ops.render.render(write_still=True)
        return
    for o in set_objects:
        if o.type == "MESH":
            o.hide_render = True
    for m in {m for o in cast for m in o.data.materials if m}:
        cel(m, job.get("lighting"))
    if job["scene"]["set"] != "space":
        for _, root, _ in rigs:
            contact(root)
    s.view_settings.view_transform = "Standard"
    s.view_settings.look = "None"
    s.cycles.use_denoising = False
    s.cycles.samples = 12 if job.get("refine") else 6
    cam.data.dof.use_dof = False
    t = s.world.node_tree
    tex = t.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(folder / "plate.png"))
    tex.extension = "EXTEND"
    t.links.new(t.nodes.new("ShaderNodeTexCoord").outputs["Window"], tex.inputs[0])
    sky = t.nodes.get("Background")
    t.links.new(tex.outputs[0], sky.inputs[0])
    sky.inputs["Strength"].default_value = 1
    samples = []
    for index in range(job["frames"]):
        s.frame_set(index + 1)
        samples.append(track(s, cam, rigs))
        if job.get("only") is not None and index not in job["only"]:
            continue
        s.render.filepath = str(folder / f"frame{index:04d}.png")
        bpy.ops.render.render(write_still=True)
    (folder / "tracks.json").write_text(json.dumps(samples))
