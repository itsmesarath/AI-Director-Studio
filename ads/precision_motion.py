"""Motion transfer from a validated Studio character scene with a fixed camera."""

import asyncio
import copy
import json
import logging
from pathlib import Path
import shutil
import uuid
from PIL import Image, ImageStat
from . import project as P, blender_stage as B, cinematic_render as C, tide_render as T
from . import shotruns as SR, visual_refs as VR, cut, runs
from . import character_realism as realism


def plate_light(path, angle=0):
    """Estimate a broad key direction and diffuse tint once for the entire take."""
    from math import sin, cos, radians

    with Image.open(path) as src:
        im = src.convert("RGB").resize((64, 36), Image.Resampling.BOX)

    def avg(box):
        return ImageStat.Stat(im.crop(box)).mean

    def tint(c, amount):
        return [round(1 + amount * (v / max(1, max(c)) - 1), 4) for v in c]

    left, right = avg((0, 0, 32, 19)), avg((32, 0, 64, 19))
    sign = -1 if sum(left) >= sum(right) else 1
    a = radians(angle)
    return dict(
        key=[0.54 * sign * cos(a) + 0.52 * sin(a), 0.54 * sign * sin(a) - 0.52 * cos(a), 0.66],
        tint=tint(left if sign < 0 else right, 0.19),
        bounce=tint(avg((0, 20, 64, 36)), 0.62),
    )


def validate(p, b, take):
    scene = take["provenance"]["scene"]
    if b.get("style") != "anime_realistic" or (b.get("transfer") == "exact" and not b.get("hd")):
        raise ValueError("Choose Anime-Realistic and use full project resolution for exact motion.")
    if (
        scene["camera"] != "locked"
        or not scene["actors"]
        or any(a["kind"] != "character" for a in scene["actors"])
    ):
        raise ValueError(
            "Precision motion needs a locked Blender camera with character actors only. Use Cinematic for other scenes."
        )
    timing = T.timing(p, b["id"])
    if (
        take.get("frames") != timing["frames"]
        or timing["frames"] < 8
        or timing["size"] != [take.get("width"), take.get("height")]
    ):
        raise ValueError("The shot timing or size changed. Keep a matching Blender take first.")
    if b.get("reviewedGuides"):
        raise ValueError("Start a fresh precision render.")


def anchors(tracks, count):
    """Split at the largest screen-space or angular interpolation error."""
    last = len(tracks) - 1
    if count not in (3, 5, 7) or last < count - 1:
        raise ValueError("The shot needs enough frames for the chosen guides.")

    def features(row):
        return [
            v
            for a in row
            for v in [
                a["pitch"],
                *[
                    coord
                    for k in (
                        "Head",
                        "Face",
                        "LeftHand",
                        "RightHand",
                        "LeftFoot",
                        "RightFoot",
                        "Hips",
                        "LeftArm",
                        "RightArm",
                    )
                    for coord in a[k][:2]
                ],
            ]
        ]

    vectors = [features(row) for row in tracks]
    gap = max(1, min(6, last // (2 * count)))
    points = [0, last]
    while len(points) < count:
        scores = []
        for left, right in zip(points, points[1:]):
            for f in range(left + gap, right - gap + 1):
                u = (f - left) / (right - left)
                error = max(
                    abs(v - (a + (b - a) * u)) for a, v, b in zip(vectors[left], vectors[f], vectors[right])
                )
                scores.append((error + 0.028 * min(f - left, right - f) / last, f))
        if not scores:
            gap -= 1
            continue
        points.append(max(scores)[1])
        points.sort()
    return points


def plate_prompt(scene, notes):
    return (
        "Create a cinematic empty environment photograph using this image as the composition. "
        "Replace the geometric placeholders with natural lifelike surfaces, beautiful depth, soft atmospheric perspective, rich natural hues and finely detailed textures. "
        f"Location is a {scene['set']} in {scene['light']} light. {notes} "
        "Leave the foreground floor clear and level for characters to be added later. Keep the horizon, perspective and original framing. "
        "Empty scenery only, no people, animals, typography, borders or effects."
    )


def guide_prompt(scene, points):
    lines = []
    for a in scene["actors"]:
        h = a["character"][0]
        action = {
            "wave": "raises one hand, waves gently once and lowers it, keeping the other arm relaxed",
            "nod": "nods vertically with a subtle chin lift and dip, facing forward throughout",
        }.get(a["motion"], a["motion"])
        lines.append(f"{h['name']} ({a['height']:.2f} m) performs this motion: {action}.")
    return (
        " ".join(lines)
        + f" Match the pose timing at {', '.join(f'{i / 24:.2f}' for i in points)} seconds. Maintain the fixed camera, steady daylight or scene illumination and the same environment. Preserve the line art, clothing, footwear and facial features."
    )


def prepare(root, b, runner, lib):
    p = P.load(root, b["name"])
    take, data = C.request(p, b, lib)
    runs.not_while_making(root, p["name"])
    if not any(x["id"] == C.IDEOGRAM and x["usable"] for x in runner.engines()):
        raise ValueError("Enable Ideogram 4.6 in Model Center first.")
    if not B.binaries()[0] or not cut.find_ffmpeg():
        raise ValueError("Install Blender and FFmpeg for precision motion.")
    source = VR.verified(root, p["name"], take)
    meta = take["provenance"]
    scene = B.validate(copy.deepcopy(meta["scene"]), root, p)
    if b.get("realism", {}).get("portraits"):
        realism.cast(p, b["id"], scene)
    cfg = dict(T.timing(p, b["id"]), scene=scene, preview=False)
    cfg["start"] = float(meta["start"])
    data.update(platePrompt=plate_prompt(scene, data["notes"]), precisionVersion=1)
    folder = C.cache(root, p, data)
    if any(b.get("refine", {}).values()):
        cfg["refine"] = dict(b["refine"])
        data["refine"] = dict(b["refine"])
    if any(b.get("realism", {}).values()):
        cfg["realism"] = data["realism"] = dict(b["realism"])
        if cfg["realism"].get("proportions"):
            cfg.setdefault("refine", {})["proportions"] = True
    data.update(transfer=b["transfer"])
    job = dict(renderer="Blender cel render + Ideogram 4.6", prompt=data["platePrompt"])
    if b["transfer"] == "guided" and not b["lookOnly"]:
        job, _, _ = SR._clip_job(
            root,
            p["name"],
            runner,
            dict(id=b["id"], seed=b["seed"], quality="preview", blender_take=take["n"]),
            start=True,
        )
        job["renderer"] = "Blender cel guides + Ideogram 4.6 + H3 Preview"
        if b["hd"]:
            job["cinematic_hd"] = dict(cut.film_sizes(p)[0], model=C.CG.HD_MODEL)
    return p, take, data, cfg, source, folder, job


def animate(root, p, cfg, d, mode, progress):
    if not T.LANE.acquire(blocking=False):
        raise ValueError("Another Blender render is running.")
    try:
        B.worker(dict(cfg, precision=mode), d, root, p, progress)
    finally:
        T.LANE.release()


def encode(d, progress):
    path = d / "performance.mp4"
    B.run(
        [
            cut.find_ffmpeg(),
            "-nostdin",
            "-v",
            "error",
            "-framerate",
            "24",
            "-start_number",
            "0",
            "-i",
            "frame%04d.png",
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(path),
        ],
        d,
        300,
        progress,
        "Encoding",
    )
    return path, SR.clip_facts(str(path))


async def environment(s, b, p, cfg, d, folder, data, progress):
    file = folder / "plate.png"
    r = s.runner
    if not C.cached(file):
        s.job["stage"] = "Blender · framing the empty set"
        await asyncio.to_thread(r.release_idle_models)
        await asyncio.to_thread(animate, s.root, p, cfg, d, "plate", progress)
        s.guard(b)
        s.job["stage"] = "Ideogram · creating the environment"
        src = d / "canvas.png"
        w, h = C.canvas(d / "empty.png", src)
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
            prompt=data["platePrompt"],
            seed=data["seed"],
        )
        check = await r.check(p["name"], req, [str(src)])
        if not check["valid"]:
            raise ValueError(check.get("error") or "Check Ideogram.")
        s.guard(b)
        path = await s.wait(await r.start(p["name"], req, [str(src)]))
        await asyncio.to_thread(C.persist, path, file)
    shutil.copyfile(file, d / "plate.png")
    data["environment"] = dict(file=C.stored(s.root, p, file), sha256=P.sha256_file(file))
    await asyncio.to_thread(r.release_idle_models)


def motion_score(source, movie, n):
    """Cosine overlap of changed regions in time. No identity or anatomy claim."""
    import numpy as np
    import subprocess

    def energy(path):
        cmd = [
            cut.find_ffmpeg(),
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-frames:v",
            str(n),
            "-vf",
            "scale=192:108:flags=area,format=gray",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
        buf = subprocess.run(
            cmd, stdout=subprocess.PIPE, check=True, timeout=90, creationflags=B.HIDE
        ).stdout
        gray = np.frombuffer(buf, np.uint8).reshape(n, 108, 192).astype(np.int16)
        changes = np.clip(abs(gray[3:] - gray[:-3]) - 10, 0, 45)
        return changes.reshape(n - 3, 9, 12, 16, 12).mean(axis=(2, 4))

    a, b = energy(source), energy(movie)
    denom = (np.sum(a * a) * np.sum(b * b)) ** 0.5
    return round(float(np.sum(a * b) / denom), 3) if denom > 0 else None


async def render(s, b, lib):
    j, r = s.job, s.runner
    p, take, data, cfg, source, folder, job = await asyncio.to_thread(prepare, s.root, b, r, lib)
    scene = cfg["scene"]
    n = cfg["frames"]
    guided = b["transfer"] == "guided"

    def progress(stage, done):
        if j["stop"]:
            raise InterruptedError("Stopped the precision render. The kept take is unchanged.")
        if done and stage != "Encoding":
            j["stage"] = f"Blender · transferring frame {done} of {n}"

    s.guard(b)
    with T.render_workspace() as tmp:
        d = Path(tmp)
        await environment(s, b, p, cfg, d, folder, data, progress)
        photos = []
        if cfg.get("realism", {}).get("portraits"):
            photos = await realism.portraits(s, b, p, cfg, d, data)
            await asyncio.to_thread(r.release_idle_models)
            job["renderer"] = "Ideogram photographic cast + Blender pose redraws + H3 Preview"
        if cfg.get("refine", {}).get("lighting"):
            cfg["lighting"] = data["lighting"] = plate_light(d / "plate.png", scene["angle"])
        s.guard(b)
        j["stage"] = "Blender · projecting rig motion"
        if b["lookOnly"]:
            cfg["only"] = [0]
        await asyncio.to_thread(animate, s.root, p, cfg, d, "cel", progress)
        s.guard(b)
        tracks = json.loads((d / "tracks.json").read_text())
        if len(tracks) != n:
            raise ValueError("Missing rig frames. Retry the Blender performance.")
        points = [0] if b["lookOnly"] else anchors(tracks, b["keys"])
        paths = []
        for index, i in enumerate(points):
            s.guard(b)
            raw = d / f"frame{i:04d}.png"
            file = folder / f"pose_{i:04d}_{P.sha256_file(raw)[:14]}.png"
            await asyncio.to_thread(C.persist, raw, file)
            if photos:
                data.setdefault("rigGuides", []).append(
                    dict(frame=i, file=C.stored(s.root, p, file), sha256=P.sha256_file(file))
                )
                file = await realism.guide(
                    s,
                    b,
                    p,
                    cfg,
                    d,
                    data,
                    photos,
                    file,
                    tracks[i],
                    index,
                    paths[0] if paths else None,
                    tracks[0],
                    i,
                )
            paths.append(file)
            j["images"].append(dict(frame=i, file=C.stored(s.root, p, file)))
        if photos:
            await asyncio.to_thread(r.release_idle_models)
            s.guard(b)
        if b["lookOnly"]:
            j["stage"] = "Anime-Realistic look test ready"
            return
        trackfile = folder / ("tracks_" + uuid.uuid4().hex + ".json")
        shutil.copyfile(d / "tracks.json", trackfile)
        data["tracks"] = dict(
            file=C.stored(s.root, p, trackfile), sha256=P.sha256_file(trackfile), frames=n
        )
        s.guard(b)
        if guided:
            job["blender_guide"]["frames"] = points[1:]
            job["blender_paths"] = [str(x) for x in paths[1:]]
            notes = guide_prompt(scene, points)
            if cfg.get("realism", {}).get("gaze") and len(scene["actors"]) == 2:
                notes = notes.replace("facing forward throughout", "turning gently toward the other person")
                notes += " The two characters exchange a glance, then settle back."
            job["prompt"] = C.direction(job, dict(data, notes=notes))
            check = await r.check_clip(p["name"], job, str(paths[0]))
            if not check["valid"]:
                raise ValueError(check.get("error") or "Check H3 Preview.")
            s.guard(b)
            j["stage"] = "H3 · animating from the selected rig poses"
            path = await s.wait(await r.start_clip(p["name"], job, str(paths[0])), True)
            s.guard(b)
            movie, facts = await asyncio.to_thread(C.finish_clip, path, d, n)
            await asyncio.to_thread(r.release_idle_models)
        else:
            j["stage"] = "Encoding the frame-accurate performance"
            movie, facts = await asyncio.to_thread(encode, d, progress)
        if facts.get("frames") != n or (
            b["hd"] and [facts.get("width"), facts.get("height")] != cfg["size"]
        ):
            raise ValueError("Motion transfer changed the shot length or output size.")
        s.guard(b)
        j["stage"] = "Director · comparing motion with the source"
        reference = list(zip(points, paths))
        score = await asyncio.to_thread(motion_score, source, movie, n)
        try:
            # Show the raw performance to the reviewer alongside the finished animation.
            mid = points[len(points) // 2]
            extract = d / "original.png"
            await asyncio.to_thread(
                B.run,
                [
                    cut.find_ffmpeg(),
                    "-nostdin",
                    "-v",
                    "error",
                    "-ss",
                    f"{mid / 24:.8f}",
                    "-i",
                    str(source),
                    "-frames:v",
                    "1",
                    str(extract),
                ],
                d,
                60,
                progress,
                "Encoding",
            )
            first = VR.verified(s.root, p["name"], SR._approved_still(p, b["id"]))
            report = await asyncio.to_thread(
                C.review, s.visual, [(0, first), (mid, extract), (n - 1, None)], paths, movie, d
            )
        except Exception:
            logging.exception("Precision review unavailable")
            report = dict(status="unchecked", notes="Inspect the performance manually.")
        report["motion"] = dict(mode=b["transfer"], frames=n, poses=points, overlap=score)
        if cfg.get("refine"):
            report["refine"] = [k for k, v in cfg["refine"].items() if v]
        if cfg.get("realism"):
            report["realism"] = [k for k, v in cfg["realism"].items() if v]
            report["portraits"] = j.get("portraits", [])
            report["retriedFrames"] = data.get("retriedFrames", [])
        s.guard(b)
        j["result"] = await asyncio.to_thread(
            C.save, s.root, b, data, paths, reference, movie, facts, job, report
        )
        j["stage"] = "Precision motion draft ready"
