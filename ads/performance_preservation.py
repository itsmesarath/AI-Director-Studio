"""Neural timing alignment for existing locked-camera Studio H3 performances."""

import asyncio
import copy
import json
from pathlib import Path

import numpy as np
from . import (
    cinematic_render as C,
    precision_motion as M,
    cut,
    vision26 as V,
    visual_refs as VR,
    tide_render as T,
    project as P,
    shotruns as SR,
    runs,
)


def regions(scene, rows, width, height):
    w, h = (768, round(768 * height / width)) if width >= height else (round(768 * width / height), 768)
    boxes, channels = [], []

    def add(i, kind, coords, target):
        box = [int(np.clip(round(v * d), 0, d)) for v, d in zip(coords, (w, h, w, h))]
        if min(box[2] - box[0], box[3] - box[1]) < 20:
            raise ValueError("An actor is outside the frame or too small for performance tracking.")
        boxes.append(box)
        channels.append((i, kind, np.array(target)))

    for i, actor in enumerate(scene["actors"]):
        track = [r[i] for r in rows]
        a = track[0]
        x, y = a["Head"][:2]
        size = abs(a["Hips"][1] - y) * 0.46
        dx = size * h / w
        add(
            i,
            "head",
            (x - dx, y - size * 0.6, x + dx, y + size * 1.65),
            [
                abs(r["pitch"] - a["pitch"]) + 3 * abs(r["Face"][0] - r["Head"][0] - a["Face"][0] + x)
                for r in track
            ],
        )
        if actor["motion"] == "wave":
            hand = np.array([r["LeftHand"][:2] for r in track])
            x0 = x + np.sign(hand[:, 0].mean() - x) * dx * 0.44
            add(
                i,
                "wave",
                (
                    min(x0, hand[:, 0].min() - dx * 0.5),
                    hand[:, 1].min() - size * 0.55,
                    max(x0, hand[:, 0].max() + dx * 0.5),
                    y + size * 1.95,
                ),
                hand[0, 1] - hand[:, 1],
            )
    return dict(size=[w, h], boxes=boxes, frames=len(rows)), channels


def beat(curve, minimum):
    lo, hi = np.percentile(curve, [12, 92])
    if hi - lo < minimum:
        return None
    strength = np.clip((np.asarray(curve) - lo) / (hi - lo), 0, 1) ** 5
    return float(np.average(np.arange(len(curve)), weights=strength))


def split(scene, rows, obs):
    if len(scene["actors"]) != 2:
        return None
    order = sorted(range(2), key=lambda i: rows[0][i]["Hips"][0])

    def edge(i, side):
        points = [
            r[i][k][0]
            for r in rows
            for k in (
                "Head",
                "Hips",
                "LeftArm",
                "RightArm",
                "LeftHand",
                "RightHand",
                "LeftFoot",
                "RightFoot",
            )
        ]
        return side(points)

    lo, hi = edge(order[0], max), edge(order[1], min)
    if hi - lo < 0.012:
        return None
    activity = obs["activity"]
    width = len(activity)
    # Search around the centre of the gap. A moving or occluded background requires one shared clock.
    x = round(width * np.mean([a["Hips"][0] for a in rows[0]]))
    region = range(
        max(5, x - 14, round(width * lo) - 18),
        min(width - 5, x + 15, round(width * hi) + 18),
    )
    if not region:
        return None
    center = min(region, key=lambda z: np.mean(activity[z - 4 : z + 5]) + 0.003 * abs(z - x))
    if np.mean(activity[center - 4 : center + 5]) > 0.035:
        return None
    return order, center / width


def align(n, observations, limit, jumps):
    """Monotonic source frame selection, step 0/1/2, never hold more than two frames."""
    native = np.arange(n)
    valid = [x for x in observations if x["rig"] is not None and x["input"] is not None]
    if not valid:
        return native

    def loss(indices):
        return sum(abs(x["rig"] - beat_at(x, indices)) * x["weight"] for x in valid)

    def beat_at(x, indices):
        val = beat(x["curve"][indices], 0.008)
        return val if val is not None else -n

    shift = np.average([x["input"] - x["rig"] for x in valid], weights=[x["weight"] for x in valid])
    target = np.average([x["rig"] for x in valid], weights=[x["weight"] for x in valid])
    if abs(shift) < 2.5:
        return native
    # Reach the requested displacement before the centre of a sustained gesture.
    # Preserve the speed of the central beat and ease back to the original end frame.
    shift = np.clip(shift, -limit, limit)
    window = min(0.13 * n, target / 2, (n - 1 - target) / 2)
    ramp = np.interp(native, [0, target - window, target + window, n - 1], [0, shift, shift, 0])
    desired = native + np.clip(
        ramp,
        -np.minimum(native * 0.48, n - 1 - native),
        np.minimum(native, (n - 1 - native) * 0.48),
    )
    paths = {(0, 1): (0.0, [0])}
    for i in range(1, n):
        new = {}
        for (prev, last), (cost, seq) in paths.items():
            for step in (0, 1, 2):
                k = prev + step
                if k >= n or abs(k - i) > limit or abs(k - desired[i]) > 2.25 or (step == last == 0):
                    continue
                # Avoid holding a changing face, or skipping a large performance change.
                penalty = float(jumps[max(0, k - 1)]) if step != 1 else 0
                score = cost + (k - desired[i]) ** 2 + 0.15 * (step - 1) ** 2 + 15 * penalty
                if (k, step) not in new or score < new[k, step][0]:
                    new[k, step] = (score, seq + [k])
        paths = new
    options = [x for (k, _), x in paths.items() if k == n - 1]
    if not options:
        return native
    result = np.array(min(options)[1])
    return result if loss(result) + 0.5 < loss(native) else native


def timing(scene, rows, channels, obs, settings):
    n = len(rows)
    separate = split(scene, rows, obs) if settings["independent"] else None
    groups = [[i] for i in separate[0]] if separate else [list(range(len(scene["actors"])))]
    maps, checks = [], []
    for group in groups:
        observations = []
        jumps = []
        for j, (i, kind, curve) in enumerate(channels):
            if i not in group or not settings[kind]:
                continue
            observed = np.asarray(obs["curves"][j])
            observations.append(
                dict(
                    channel=j,
                    actor=scene["actors"][i]["character"][0]["name"],
                    region=kind,
                    rig=beat(curve, 0.04),
                    input=beat(observed, 0.012),
                    curve=observed,
                    weight=2 if kind == "wave" else 1,
                )
            )
            jumps.append(obs["jumps"][j])
        clock = align(n, observations, settings["limit"], np.max(jumps, axis=0) if jumps else None)
        maps.append(clock.tolist())
        for item in observations:
            curve = item.pop("curve")
            item.pop("weight")
            item["output"] = beat(curve[clock], 0.012)
            for k in ("rig", "input", "output"):
                if item[k] is not None:
                    item[k] = round(item[k], 1)
            checks.append(item)
    return dict(
        model="DINOv2 Small",
        regions=checks,
        maps=maps,
        seam=separate[1] if separate else None,
        changed=any(clock != list(range(n)) for clock in maps),
        lumaJump95=round(obs["flicker"], 2),
    )


def drafts(p, sid, source):
    out = []
    for take in reversed(p["shots"][sid]["takes"]):
        meta = take.get("provenance") or {}
        data = meta.get("settings") or {}
        if (
            take.get("status") == "draft"
            and meta.get("engine") == C.ENGINE
            and data.get("take") == source["n"]
            and data.get("source") == source["sha256"]
            and data.get("transfer") == "guided"
            and data.get("style") == "anime_realistic"
            and data.get("tracks")
            and meta.get("guides")
            and take.get("frames") == source["frames"]
            and not take.get("audio")
        ):
            out.append(take)
    return out


def validate(p, b, source):
    M.validate(p, b, source)
    opts = b.get("preserve")
    if (
        not isinstance(opts, dict)
        or set(opts) != {"draft", "head", "wave", "limit", "independent"}
        or any(type(opts[k]) is not bool for k in ("head", "wave", "independent"))
        or not (opts["head"] or opts["wave"])
        or type(opts["draft"]) is not int
        or type(opts["limit"]) is not int
        or not 1 <= opts["limit"] <= 24
    ):
        raise ValueError("Choose head or wave timing and a correction limit from 1 to 24 frames.")
    take = next((x for x in drafts(p, b["id"], source) if x["n"] == opts["draft"]), None)
    if not take:
        raise ValueError("Choose a guided Anime-Realistic H3 draft from this Blender take.")
    actors = source["provenance"]["scene"]["actors"]
    if (
        len(actors) > 2
        or source["frames"] > 240
        or any(a["start"] != a["end"] or a["motion"] in ("capture", "run", "walk") for a in actors)
    ):
        raise ValueError("Choose a locked shot up to ten seconds with one or two stationary actors.")
    if not opts["head"] and not any(a["motion"] == "wave" for a in actors):
        raise ValueError("Enable head timing or choose a wave performance.")
    if "dino" not in V.inventory()[0]:
        raise ValueError("Install DINOv2 Small in Model Center to check performance timing.")
    return take


def encode(video, take, report, d, guard):
    import subprocess

    w, h, n = (take[k] for k in ("width", "height", "frames"))
    if w * h > 2100000 or w % 2 or h % 2:
        raise ValueError("Use an even frame size up to 1080p.")
    size = w * h * 3 // 2
    raw = d / "input.yuv"
    output = d / "aligned.yuv"
    ff = [cut.find_ffmpeg(), "-nostdin", "-v", "error", "-xerror", "-y"]

    def run(args):
        subprocess.run(
            ff + args,
            check=True,
            timeout=150,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    run(["-i", str(video), "-an", "-pix_fmt", "yuv420p", "-f", "rawvideo", str(raw)])
    if raw.stat().st_size != size * n:
        raise ValueError("The H3 file no longer matches the tracked duration.")
    maps = report["maps"]
    seam = report["seam"]

    def read(f, k):
        f.seek(k * size)
        return f.read(size)

    with raw.open("rb") as f, output.open("wb") as out:
        for i, k in enumerate(maps[0]):
            if i % 24 == 0:
                guard()
            frame = read(f, k)
            if seam is None or k == maps[-1][i]:
                out.write(frame)
                continue
            other = read(f, maps[-1][i])
            offset = 0
            for scale in (1, 2, 2):
                width = w // scale
                shape = h // scale, width
                center = round(width * seam)
                span = max(2, round(width * 0.004))
                left, right = center - span, center + span

                def plane(buf):
                    return np.frombuffer(buf, np.uint8, count=shape[0] * width, offset=offset).reshape(
                        shape
                    )

                a = plane(frame).copy()
                b = plane(other)
                weight = np.linspace(0, 1, right - left, dtype=np.float32)
                a[:, left:right] = np.rint(a[:, left:right] * (1 - weight) + b[:, left:right] * weight)
                a[:, right:] = b[:, right:]
                out.write(a.tobytes())
                offset += a.size
    guard()
    movie = d / "aligned.mp4"
    run(
        [
            "-f",
            "rawvideo",
            "-s",
            f"{w}x{h}",
            "-pix_fmt",
            "yuv420p",
            "-framerate",
            "24",
            "-i",
            str(output),
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "14",
            "-movflags",
            "+faststart",
            str(movie),
        ]
    )
    facts = SR.clip_facts(str(movie))
    if any(facts.get(key) != take[key] for key in ("width", "height", "frames")):
        raise ValueError("The encoded shot dimensions or timing changed.")
    return movie, facts


def inspection(obs, config, report):
    w, h = config["size"]
    for item in report["regions"]:
        i = item["channel"]
        item["box"] = [round(v / d, 5) for v, d in zip(config["boxes"][i], (w, h, w, h))]
        peaks = []
        for j in np.argsort(obs["jumps"][i])[::-1]:
            if obs["jumps"][i][j] < 0.005 or len(peaks) == 3:
                break
            if all(abs(j + 1 - f) >= 6 for f in peaks):
                peaks.append(int(j) + 1)
        item["inspect"] = sorted(peaks)


def measured(obs, report):
    # Re-check the encoded video rather than reporting the estimated map as the result.
    before, after = [], []
    for item in report["regions"]:
        val = beat(obs["curves"][item["channel"]], 0.012)
        item["output"] = None if val is None else round(val, 1)
        if item["rig"] is None or item["input"] is None:
            continue
        if val is None:
            return False
        before.append(abs(item["input"] - item["rig"]))
        after.append(abs(val - item["rig"]))
    report["outputLumaJump95"] = round(obs["flicker"], 2)
    return bool(
        before
        and sum(after) + 0.5 < sum(before)
        and all(y <= x + 2 for x, y in zip(before, after))
        and obs["flicker"] <= max(report["lumaJump95"] * 1.6, 2)
    )


async def render(service, b, lib):
    j = service.job
    root = service.root
    p = P.load(root, b["name"])
    runs.not_while_making(root, p["name"])
    source, _ = C.request(p, b, lib)
    take = validate(p, b, source)
    meta = take["provenance"]
    settings = copy.deepcopy(meta["settings"])
    scene = meta["scene"]

    def verified(x):
        return Path(VR.verified(root, p["name"], x))

    def guard():
        service.guard(b)

    def prepare():
        rig = verified(source)
        video = verified(take)
        guides = [(g["frame"], verified(g)) for g in meta["guides"]]
        for x in settings.get("rigGuides", []) + settings.get("portraits", []):
            verified(x)
        rows = json.loads(verified(settings["tracks"]).read_text())
        if len(rows) != take["frames"] or len(rows) < 16:
            raise ValueError("Choose a guided performance with matching tracks and at least 16 frames.")
        return rig, video, guides, rows

    rig, video, guides, rows = await asyncio.to_thread(prepare)
    config, channels = regions(scene, rows, take["width"], take["height"])

    async def infer(path):
        guard()
        return await asyncio.to_thread(
            V.invoke,
            dict(
                config,
                action="performance",
                models=V.inventory()[0],
                video=str(path),
                ffmpeg=cut.find_ffmpeg(),
            ),
            service.runner,
        )

    j["stage"] = "DINOv2 · measuring heads and gestures in H3 take " + str(take["n"])
    j["portraits"] = meta["review"].get("portraits", [])
    await asyncio.to_thread(service.runner.release_idle_models)
    obs = await infer(video)
    guard()
    report = timing(scene, rows, channels, obs, b["preserve"])
    inspection(obs, config, report)
    report.update(draft=take["n"], frames=len(rows), audit=b["lookOnly"])
    if b["lookOnly"] or not report["changed"]:
        report["changed"] = False
        for item in report["regions"]:
            item["output"] = item["input"]
        j["audit"] = report
        j["stage"] = (
            "Timing check only"
            if b["lookOnly"]
            else "No reliable timing correction found. Original retained."
        )
        return
    with T.render_workspace() as tmp:
        j["stage"] = "Aligning the H3 performance to the Blender tracks"
        movie, facts = await asyncio.to_thread(encode, video, take, report, Path(tmp), guard)
        j["stage"] = "DINOv2 · verifying the encoded shot"
        verification = await infer(movie)
        guard()
        if not measured(verification, report):
            report["changed"] = False
            j["audit"] = report
            j["stage"] = "Retiming did not pass review. Original retained."
            return
        inspection(verification, config, report)
        score = await asyncio.to_thread(M.motion_score, rig, movie, len(rows))
        settings.update(transfer="preserve", preserve=b["preserve"], inputHash=take["sha256"])
        motion = dict(
            mode="preserve",
            frames=len(rows),
            poses=[g[0] for g in guides],
            overlap=score,
        )
        review = dict(
            status="review",
            motion=motion,
            performance=report,
            portraits=j["portraits"],
            notes="Review fingers, eyes and the timing of the reaction. Neural activity measures visual change, not anatomical accuracy.",
        )
        job = dict(renderer="H3 + DINOv2 performance alignment", prompt=meta["prompt"])
        guard()
        j["result"] = await asyncio.to_thread(
            C.save,
            root,
            dict(b, hd=meta["hd"]),
            settings,
            [g[1] for g in guides],
            guides,
            movie,
            facts,
            job,
            review,
        )
        j["stage"] = "Performance draft ready"
