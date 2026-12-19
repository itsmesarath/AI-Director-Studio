"""Neural landmark detection and tracked anime reconstruction on H3 drafts."""

import asyncio
import copy
import json
from pathlib import Path
import re
from . import (
    cinematic_render as C,
    precision_motion as M,
    cut,
    vision26 as V,
    visual_refs as VR,
    tide_render as T,
    project as P,
    runs,
)


def eligible(p, sid, source):
    for take in reversed(p["shots"][sid]["takes"]):
        meta = take.get("provenance") or {}
        data = meta.get("settings") or {}
        if (
            take.get("status") == "draft"
            and meta.get("engine") == C.ENGINE
            and data.get("take") == source["n"]
            and data.get("source") == source["sha256"]
            and data.get("transfer") in ("guided", "preserve")
            and data.get("style") == "anime_realistic"
            and data.get("tracks")
            and data.get("environment")
            and take.get("frames") == source["frames"]
            and not take.get("audio")
        ):
            yield take


def plan(p, sid, source, text, options):
    pick = re.search(r"\btake\s*#?(\d+)\b", text)
    candidates = list(eligible(p, sid, source))
    draft = next((x for x in candidates if not pick or x["n"] == int(pick[1])), None)
    if not draft:
        raise ValueError("Choose an Anime-Realistic H3 guided or preserved draft on the kept Blender take.")
    face = bool(re.search(r"\b(?:facial|faces?)\b", text)) and not re.search(
        r"\b(?:hands? only|only hands?|without faces?)\b", text
    )
    hands = bool(re.search(r"\bhands?\b", text)) and not re.search(
        r"\b(?:faces? only|only faces?|without hands?)\b", text
    )
    opts = dict(
        draft=draft["n"],
        face=face,
        hands=hands,
        gaze=face and not re.search(r"\b(?:no|without) gaze\b", text),
        blink=face and not re.search(r"\b(?:no|without) blink(?:s|ing)?\b", text),
    )
    return dict(
        shot=sid,
        source=source["n"],
        file=source["file"],
        frames=source["frames"],
        options=options,
        style="anime_realistic",
        notes="",
        seed=draft["seed"],
        keys=5,
        hd=draft["provenance"]["hd"],
        transfer="reconstruct",
        refine={},
        realism={},
        rebuild=opts,
        candidates=[x["n"] for x in candidates],
        lookOnly=bool(re.search(r"\b(?:check only|audit|preview)\b", text)),
        reply=f"{sid} · Track {'facial features and hands' if face and hands else 'facial features' if face else 'hands'} in take {draft['n']}. Inspect the redraw before keeping a new draft.",
    )


def validate(p, b, source):
    cfg = b.get("rebuild")
    if (
        not isinstance(cfg, dict)
        or set(cfg) != {"draft", "face", "hands", "blink", "gaze"}
        or type(cfg["draft"]) is not int
        or any(type(cfg[k]) is not bool for k in ("face", "hands", "blink", "gaze"))
        or not (cfg["face"] or cfg["hands"])
        or (not cfg["face"] and (cfg["blink"] or cfg["gaze"]))
    ):
        raise ValueError("Select faces or hands. Gaze and blink require faces.")
    take = next((x for x in eligible(p, b["id"], source) if x["n"] == cfg["draft"]), None)
    if not take:
        raise ValueError("Select a matching guided H3 draft.")
    actors = source["provenance"]["scene"]["actors"]
    if (
        not 1 <= len(actors) <= 2
        or take["frames"] > 192
        or take["width"] * take["height"] > 2100000
        or any(a["start"] != a["end"] or a["motion"] in ("capture", "run", "walk") for a in actors)
    ):
        raise ValueError(
            "Choose up to eight seconds of stationary performance with one or two actors at up to 1080p."
        )
    if "grounding" not in V.inventory()[0]:
        raise ValueError("Install Grounding DINO Tiny in Model Center.")
    return take


def crop(rows, w, h):
    xs = [a[k][0] for row in rows for a in row for k in ("Head", "LeftHand", "RightHand")]
    ys = [a[k][1] for row in rows for a in row for k in ("Head", "LeftHand", "RightHand", "Hips")]

    def span(coords, size):
        return max(0, int((min(coords) - 0.1) * size) // 2 * 2), min(
            size, int((max(coords) + 0.1) * size) // 2 * 2
        )

    x, r = span(xs, w)
    y, b = span(ys, h)
    return [r - x, b - y, x, y]


async def render(service, b, lib):
    from . import detail_rebuild as R

    j, root = service.job, service.root
    p = P.load(root, b["name"])
    runs.not_while_making(root, p["name"])
    source, _ = C.request(p, b, lib)
    take = validate(p, b, source)
    meta = take["provenance"]
    cfg = b["rebuild"]
    settings = copy.deepcopy(meta["settings"])
    actors = source["provenance"]["scene"]["actors"]

    def verified(x):
        return Path(VR.verified(root, p["name"], x))

    def prepare():
        rig = verified(source)
        video = verified(take)
        plate = verified(settings["environment"])
        rows = json.loads(verified(settings["tracks"]).read_text())
        if len(rows) != take["frames"]:
            raise ValueError("The projection tracks no longer match the film.")
        return rig, video, plate, rows

    rig, video, plate, rows = await asyncio.to_thread(prepare)
    n = len(rows)
    size = take["width"], take["height"]
    points = sorted(set([0, n // 4, n // 2, n * 3 // 4, n - 1]))
    j["total"] = len(points)
    j["stage"] = "Grounding DINO · tracking faces, hands and watches"
    service.guard(b)
    await asyncio.to_thread(service.runner.release_idle_models)
    inputs = dict(
        action="anatomy_tracks",
        models=V.inventory()[0],
        video=str(video),
        n=n,
        crop=crop(rows, *size),
        ffmpeg=cut.find_ffmpeg(),
    )
    hits = (await asyncio.to_thread(V.invoke, inputs, service.runner))["tracks"]
    if len(hits) != n:
        raise ValueError("Neural tracking did not finish.")

    def progress(i):
        service.guard(b)
        j["stage"] = f"Reconstructing anime details · {i + 1} of {n}"

    with T.render_workspace() as tmp:
        d = Path(tmp)
        regions = await asyncio.to_thread(
            R.run,
            video,
            size,
            plate,
            rows,
            hits,
            actors,
            cfg,
            d,
            cut.find_ffmpeg(),
            progress,
        )
        service.guard(b)
        settings.update(
            transfer="reconstruct",
            rebuild=cfg,
            inputHash=take["sha256"],
            detailVersion=1,
        )
        settings.pop("rigGuides", None)
        folder = C.cache(root, p, settings)
        guides = []
        for i in points:
            raw = d / f"frame{i:04d}.png"
            file = folder / f"detail_{i:04d}_{P.sha256_file(raw)[:14]}.png"
            await asyncio.to_thread(C.persist, raw, file)
            guides.append((i, file))
            j["images"].append(dict(frame=i, file=C.stored(root, p, file)))
        summary = dict(
            model="Grounding DINO Tiny",
            draft=take["n"],
            frames=n,
            regions=regions,
            changed=True,
            rebuild=True,
        )
        if b["lookOnly"]:
            j["detailPreview"] = summary
            j["stage"] = "Preview ready · no new take"
            return
        j["stage"] = "Encoding the reconstructed performance"
        movie, facts = await asyncio.to_thread(M.encode, d, lambda *_: service.guard(b))
        if any(facts.get(k) != take[k] for k in ("width", "height", "frames")) or facts.get("audio"):
            raise ValueError("The clip dimensions or timing changed.")
        score = await asyncio.to_thread(M.motion_score, rig, movie, n)
        report = dict(
            status="review",
            performance=summary,
            motion=dict(mode="reconstruct", frames=n, poses=points, overlap=score),
            notes="Inspect hand contacts, watch edges, gaze and skipped frames. A redraw count cannot verify correct anatomy.",
        )
        service.guard(b)
        j["result"] = await asyncio.to_thread(
            C.save,
            root,
            dict(b, hd=meta["hd"]),
            settings,
            [g[1] for g in guides],
            guides,
            movie,
            facts,
            dict(
                renderer="Grounding DINO + tracked anime detail rendering",
                prompt=meta["prompt"],
            ),
            report,
        )
        j["stage"] = "Reconstruction draft ready"
