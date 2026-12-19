"""Local photographic identity references for Anime-Realistic Blender performances."""

import asyncio
import hashlib
from PIL import Image, ImageChops
from . import character_reconstruction as CR, cinematic_render as C, project as P, visual_refs as VR


def cast(p, sid, scene):
    refs = CR.references(p, sid)
    out = []
    for a in scene["actors"]:
        h = a["character"][0]
        ref = next((x for x in refs if x["sha"] == h.get("source")), None)
        if not ref:
            raise ValueError(
                f"Reconstruct {h['name']} from their current approved Library image before creating realistic portraits."
            )
        out.append(ref)
    if not 1 <= len(out) <= 2 or len({x["sha"] for x in out}) != len(out):
        raise ValueError("Choose one or two distinct approved characters for portrait-guided rendering.")
    return out


def portrait_prompt(a):
    h = a["character"][0]
    return (
        f"Transform the drawn character in image 1 into one photorealistic full-length studio casting photograph of the same fictional person. {h['name']}, height {a['height']:.2f} m. "
        "Match their age and natural age-appropriate proportions, face shape, complexion, hairstyle, facial hair if present, full outfit, fabrics, exact colors, accessories and footwear. "
        "Keep the person fully clothed and alone in the original standing pose with relaxed natural hands. Gentle expression, looking at the camera. "
        "Soft window light, natural skin texture, a neutral light gray studio backdrop, fine realistic detail. Show the entire figure including both shoes and top of the head. Single photograph, no writing or frame."
    )


def portrait_plan(root, p, sid, scene, seed):
    plans = []
    for ref, actor in zip(cast(p, sid, scene), scene["actors"]):
        source = VR.verified(root, p["name"], CR.SQ.approved(p["library"][ref["id"]]))
        prompt = portrait_prompt(actor)
        settings = dict(
            kind="photographic_cast", version=1, sha=ref["sha"], seed=seed, prompt=prompt, engine=C.IDEOGRAM
        )
        file = C.cache(root, p, settings) / "portrait.png"
        plans.append((ref, source, file, prompt))
    return plans


async def edit(s, b, d, file, inputs, prompt, seed):
    if C.cached(file):
        return
    src = d / "edit-canvas.png"
    w, h = C.canvas(inputs[0], src)
    req = dict(
        target=dict(kind="shot", id=b["id"]),
        engine=C.IDEOGRAM,
        recipe="cinematic",
        width=w,
        height=h,
        revision=True,
        inputs=[],
        finisher="as_made",
        snapback=False,
        prompt=prompt,
        seed=seed,
    )
    names = [str(src)] + [str(x) for x in inputs[1:]]
    check = await s.runner.check(b["name"], req, names)
    if not check["valid"]:
        raise ValueError(check.get("error") or "Check Ideogram.")
    s.guard(b)
    path = await s.wait(await s.runner.start(b["name"], req, names))
    await asyncio.to_thread(C.persist, path, file)


async def portraits(s, b, p, cfg, d, data):
    refs = portrait_plan(s.root, p, b["id"], cfg["scene"], b["seed"])
    out = []
    data["portraits"] = []
    s.job["portraits"] = []
    for ref, source, file, prompt in refs:
        s.guard(b)
        s.job["stage"] = "Ideogram · casting " + ref["name"]
        await edit(s, b, d, file, [source], prompt, b["seed"])
        out.append(file)
        row = dict(
            name=ref["name"],
            id=ref["id"],
            source=ref["sha"],
            file=C.stored(s.root, p, file),
            sha256=P.sha256_file(file),
        )
        data["portraits"].append(dict(row, prompt=prompt))
        s.job["portraits"].append(row)
    return out


def frame_prompt(scene, row, refs):
    order = sorted(range(len(row)), key=lambda i: row[i]["Hips"][0])
    people = []
    for rank, i in enumerate(order):
        loc = ("left" if rank == 0 else "right") if len(order) > 1 else "center"
        a = scene["actors"][i]
        h = a["character"][0]
        wave = ""
        if a["motion"] == "wave":
            wave = (
                " One hand raised to wave, other arm by the side."
                if row[i]["LeftHand"][1] < row[i]["LeftArm"][1]
                else " Arms in the exact pose in image 1."
            )
        people.append(
            f"On the {loc}, {refs[i]['name']}, {a['height']:.2f} metres tall: image {i + 2} supplies the face, age, body proportions, {h['outfit']}, {h['footwear']} and hairstyle.{wave}"
        )
    return (
        "Turn image 1 into a finished cinematic anime film frame. Keep the existing detailed photographic environment, light, horizon and camera composition of image 1 intact. "
        "Replace the simple puppet figures with expressive, naturally proportioned, beautifully drawn 2D anime characters, fine dark ink, detailed hair strands, two-tone cel shadows and realistic fabric folds. "
        + " ".join(people)
        + " Follow only image 1 for gaze, gestures, head tilt, foot locations and character scale. Match the facial identities in the casting photographs in anime style. Keep young children childlike. "
        "Draw each person exactly once, wearing the same clothes. Single shot without captions, borders or panels."
    )


def pose_hash(path):
    # Blender adds render timestamps to PNG metadata even for identical frames.
    with Image.open(path) as src:
        rgb = src.convert("RGB")
        key = hashlib.sha256(str(rgb.size).encode())
        key.update(rgb.tobytes())
        return key.hexdigest()


def equivalent_pose(first, second):
    """Allow sparse single-level GPU rounding noise only in pose lookup, never in asset verification."""
    with Image.open(first) as a, Image.open(second) as b:
        if a.size != b.size:
            return False
        diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
        if any(hi > 1 for lo, hi in diff.getextrema()):
            return False
        return sum(diff.histogram()[1::256]) <= 128


def stable_hash(root, p, b, raw, frame):
    # Reuse the previous frame only when both the exact image hashes on disk and
    # the current pose comparison pass. A changed portrait, prompt or seed still misses.
    for take in reversed(p["shots"][b["id"]]["takes"][-10:]):
        meta = take.get("provenance") or {}
        settings = meta.get("settings") or {}
        if meta.get("engine") != C.ENGINE or settings.get("take") != b.get("source"):
            continue
        for g in settings.get("rigGuides", []):
            if g.get("frame") != frame:
                continue
            try:
                prev = VR.verified(root, p["name"], g)
                if equivalent_pose(prev, raw):
                    return pose_hash(prev)
            except (ValueError, OSError):
                continue
    return pose_hash(raw)


def missing_wave(scene, start, row, first, guide):
    """Detect an unchanged background at the expected forearm, not a count of fingers."""
    import numpy as np

    for i, actor in enumerate(scene["actors"]):
        a = row[i]
        if (
            actor["motion"] != "wave"
            or a["LeftHand"][1] >= a["LeftArm"][1]
            or start[i]["LeftHand"][1] - a["LeftHand"][1] < 0.12
        ):
            continue
        x, y = [(v + w) / 2 for v, w in zip(a["LeftArm"][:2], a["LeftHand"][:2])]
        if not (0.05 < x < 0.95 and 0.08 < y < 0.92):
            continue

        def patch(path):
            with Image.open(path) as src:
                w, h = src.size
                radius = round(h * 0.063)
                cx, cy = round(w * x), round(h * y)
                return np.asarray(
                    src.crop((cx - radius, cy - radius, cx + radius, cy + radius))
                    .convert("RGB")
                    .resize((48, 48)),
                    dtype=np.int16,
                )

        delta = abs(patch(first) - patch(guide)).mean(axis=2)
        if (delta > 48).mean() < 0.018:
            return i
    return None


async def guide(s, b, p, cfg, d, data, photos, raw, row, index, first, start, frame):
    prompt = frame_prompt(cfg["scene"], row, data["portraits"])
    ident = dict(
        kind="identity_pose",
        pose=await asyncio.to_thread(stable_hash, s.root, p, b, raw, frame),
        refs=[x["sha256"] for x in data["portraits"]],
        prompt=prompt,
        seed=b["seed"],
    )
    file = C.cache(s.root, p, ident) / "cast.png"
    s.job["stage"] = f"Ideogram · matching cast to Blender pose {index + 1} of {s.job['total']}"
    await edit(s, b, d, file, [raw, *photos], prompt, b["seed"])
    if first:
        s.guard(b)
        missed = missing_wave(cfg["scene"], start, row, first, file)
        if missed is not None:
            s.job["stage"] = f"Ideogram · recovering the missing wave at frame {frame}"
            who = data["portraits"][missed]["name"]
            side = "right" if row[missed]["LeftHand"][0] > row[missed]["Hips"][0] else "left"
            relation = ""
            if len(photos) == 2:
                other = 1 - missed
                toward = (row[other]["Hips"][0] > row[missed]["Hips"][0]) == (side == "right")
                partner = data["portraits"][other]["name"]
                relation = f" closest to {partner}" if toward else f" farthest from {partner}"
                if toward:
                    relation += ", in the gap between the two figures"
            prompt = (
                f"Edit image 1. Raise the arm of {who}{relation}. The arm on the viewer's {side} of this person's body is lifted, "
                "elbow bent, open palm at eye height with five fingers spread in a friendly wave. The opposite arm stays lowered. "
                "Image 2 shows the exact pose to copy. Keep the anime rendering, faces, clothes, character sizes, feet and entire background from image 1 unchanged."
            )
            retry = C.cache(s.root, p, dict(ident, prompt=prompt, base=P.sha256_file(file))) / "cast.png"
            await edit(s, b, d, retry, [file, raw], prompt, b["seed"])
            if missing_wave(cfg["scene"], start, row, first, retry) is not None:
                raise ValueError(
                    f"No clear wave at frame {frame} after a second pose render. Change seed or use Exact rig timing."
                )
            file = retry
            data.setdefault("retriedFrames", []).append(frame)
    data.setdefault("castPrompts", []).append(prompt)
    return file
