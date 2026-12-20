"""Frozen, locally rendered motion references for native LTX clip cards."""

import json
import logging
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

from . import (
    cut,
    ltx_graph as LG,
    project as P,
    runs,
    sequence,
    tide_render,
    visual_refs,
)

WORKER = Path(__file__).with_name("reference_stage") / "worker.py"


def stage_input(inputs, ref, path):
    """LoadVideo enumerates only files directly in the ComfyUI input folder."""
    digest = ref["sha256"]
    if (
        not path
        or not re.fullmatch("[a-f0-9]{64}", digest)
        or P.sha256_file(path) != digest
    ):
        raise ValueError("Check the rendered 3D reference before sampling.")
    target = Path(inputs) / f"ads-guide-{digest}.mp4"
    if target.is_file() and P.sha256_file(target) == digest:
        return target.name
    with tempfile.TemporaryDirectory(dir=inputs) as tmp:
        copy = Path(tmp) / "guide.mp4"
        shutil.copyfile(path, copy)
        if P.sha256_file(copy) != digest:
            raise ValueError("The 3D reference changed during staging.")
        copy.replace(target)
    return target.name


def wants(message):
    return (
        re.search(r"\b(?:3d|previ[sz]|blender)\b", message, re.I)
        and re.search(
            r"\b(?:ltx(?:-?2)?|reference video|video guide|guided video|video reference|3d (?:motion )?guide)\b",
            message,
            re.I,
        )
        and not re.search(
            r"\b(?:h3|prompt only|(?:draft|rewrite|write) (?:an? |the )?.{0,30}prompt)\b",
            message,
            re.I,
        )
    )


def request(p, message, suggested):
    order = list(P.film_order(p))
    numbers = re.findall(r"\b(?:s|shot\s*#?\s*)(\d+)\b", message, re.I)
    ids = list(dict.fromkeys(f"S{int(n):02d}" for n in numbers))
    if not ids and suggested:
        ids = [suggested]
    if not order or any(s not in order for s in ids):
        raise ValueError("Choose existing shots for the 3D reference.")
    start = order.index(ids[0]) if ids else 0
    if len(ids) == 2 and re.search(
        r"(?:through|\bto\b|[-–—])\s*(?:s|shot\s*)\d+", message, re.I
    ):
        ids = order[start : order.index(ids[-1]) + 1]
        if not ids:
            raise ValueError("Choose the shots in film order.")
    if ids and ids != order[start : start + len(ids)]:
        raise ValueError("Use consecutive shots in film order for one reference.")
    if not ids or (
        len(ids) == 1 and re.search(r"\b(?:sequence|multi[- ]?shot)\b", message, re.I)
    ):
        ids = order[start : start + 4]
    if len(ids) > 4:
        raise ValueError("Select up to four shots per guided LTX generation.")
    quality = (
        LG.HD if re.search(r"\b(?:hd|final quality)\b", message, re.I) else LG.DEFAULT
    )
    short = sum(p["shots"][sid]["length_s"] for sid in ids) < 10
    mode = "close" if short else "cinematic"
    if re.search(r"\b(?:strict|closely|close match)\b", message, re.I):
        mode = "close"
    elif re.search(r"\bcinematic\b", message, re.I):
        mode = "cinematic"
    return dict(shot=ids[0], count=len(ids), quality=quality, reference_mode=mode)


def _camera(text, car):
    if car and re.search(
        r"cockpit|dashcam|passenger seat|cabin|windshield|inside (?:the |a )?car", text
    ):
        return "cockpit"
    if re.search(
        r"directly behind|rear view|speeds? away|vanish|launches away|exit\b", text
    ):
        return "rear"
    if re.search(r"overhead|aerial|top.down|high.angle|above", text):
        return "high"
    if re.search(r"side|profile|lateral", text):
        return "side"
    if re.search(r"low.angle|ground level|ankle", text):
        return "low"
    if re.search(r"behind|rear quarter", text):
        return "rear"
    if car and re.search(r"drift|slides?", text):
        return "high"
    return "follow" if car else "front"


def framing(scene, view, size):
    """Keep automatic shot labels consistent with the physical camera."""
    angle = {
        "cockpit": "from inside the cockpit looking through the windshield",
        "rear": "from low behind the subject"
        if scene["subject"] == "coupe"
        else "from behind",
        "high": "from high above the side of the subject",
        "side": "in profile",
        "low": "from a low angle",
        "front": "from the front",
        "follow": "from the rear quarter",
    }[view["view"]]
    if view["move"] == "push":
        size = "closer"
    elif view["move"] == "pull":
        size = "wider"
    return f"{size} view {angle}"


def plan(p, segments, width, height, frames):
    """Compile the agent's existing shot directions into bounded local camera keyframes."""
    shots = [p["shots"][part["id"]] for part in segments]
    uses = [entry for sh in shots for entry in sh.get("uses", [])]
    words = " ".join(
        str(sh.get(k) or "")
        for sh in shots
        for k in ("title", "opens", "action", "cuts")
    ).lower()
    words += (
        " "
        + " ".join(
            str(p["library"].get(entry["item"], {}).get("name", "")) for entry in uses
        ).lower()
    )
    car = bool(
        re.search(
            r"\b(?:cars?|coupe|sedan|fastback|vehicle|cockpit|windshield|driver|drift car)\b",
            words,
        )
    )
    subject = (
        "coupe"
        if car
        else "figure"
        if re.search(
            r"\b(?:man|woman|child|boy|girl|person|people|actor|runner|walk\w*|run\w*|sprint\w*|he|she)\b",
            words,
        )
        or any(entry.get("role") == "person" for entry in uses)
        else "prop"
    )
    stage = (
        "mountain pass"
        if car
        else "grove"
        if re.search(r"forest|wood|outdoor|grove|tree|park|mountain", words)
        else "studio"
    )
    views = []
    offset = 0
    for part, sh in zip(segments, shots):
        cuts = sh.get("cuts") or [{}]
        first = offset
        for j, c in enumerate(cuts):
            last = offset + (
                round(c["end"] * LG.FPS) if j + 1 < len(cuts) else part["frames"]
            )
            if not first < last <= offset + part["frames"]:
                raise ValueError(
                    "Check camera cut times before building the 3D reference."
                )
            camera = " ".join(
                str(c.get(k) or "") for k in ("camera", "framing", "angle")
            ).lower()
            action = " ".join(
                str(x or "")
                for x in (
                    sh.get("title"),
                    sh.get("opens"),
                    c.get("action") or sh.get("action"),
                    c.get("moments"),
                )
            ).lower()
            text = camera + " " + action
            if (
                car
                and not views
                and re.search(
                    r"\b(?:cockpit|inside the car|dashcam)\b",
                    str(p.get("script", ""))[:160],
                    re.I,
                )
                and re.search("approach|cockpit|interior", action)
                and not re.search("exterior|outside|high.angle", camera)
            ):
                text += " cockpit"
            carry = bool(views and j == 0 and part["continuing"])
            view = views[-1]["view"] if carry else _camera(text, car)
            move = "track" if car else "hold"
            if re.search("push|dolly in|move closer|moves toward|zoom in", camera):
                move = "push"
            elif re.search("pull|dolly out|widen|zoom out", camera):
                move = "pull"
            elif re.search("orbit|arc around|circle", camera):
                move = "orbit"
            elif re.search(r"static|locked|hold still|stationary|fixed", camera):
                move = "hold"
            elif re.search(r"pan|track|follow|dolly", camera):
                move = "track"
            elif view == "rear":
                move = "hold"
            if view == "cockpit":
                move = "mount"
            scale = {
                "EWS": 1.45,
                "WS": 1,
                "MWS": 0.86,
                "MS": 0.74,
                "MCU": 0.59,
                "CU": 0.49,
                "ECU": 0.39,
            }.get(c.get("size"), 1)
            distance = views[-1]["end_scale"] if carry else scale
            finish = max(
                0.38, min(1.7, distance * {"push": 0.54, "pull": 1.52}.get(move, 1))
            )
            yaw = views[-1]["end_yaw"] if carry else 0
            spin = (-55 if "right" in camera else 55) if move == "orbit" else 0
            motion = "still"
            if car:
                motion = (
                    "exit"
                    if view == "rear" and move == "hold"
                    else "slide"
                    if re.search("drift|slid|apex|steps out|skid|countersteer", text)
                    else "still"
                    if re.search("parked|motionless|stopped", action)
                    else "drive"
                )
            elif re.search(
                r"\b(?:run|sprint|walk|cross|stride|march|roll|slide)\w*", action
            ):
                motion = "run" if re.search("run|sprint", action) else "walk"
            views.append(
                dict(
                    id=part["id"],
                    start=first,
                    end=last,
                    continue_view=carry,
                    view=view,
                    move=move,
                    scale=distance,
                    end_scale=finish,
                    yaw=yaw,
                    end_yaw=yaw + spin,
                    motion=motion,
                )
            )
            first = last
        offset += part["frames"]
    return dict(
        version=1,
        subject=subject,
        stage=stage,
        views=views,
        frames=frames,
        displayed=offset,
        width=width,
        height=height,
        fps=LG.FPS,
        mirror=bool(
            re.search(
                r"left(?:-hand)? (?:bend|turn|curve|hairpin)|right to left", words
            )
        ),
    )


def _worker(scene, folder):
    ff = cut.find_ffmpeg()
    if not ff:
        raise ValueError("Install FFmpeg and ffprobe for 3D video guidance.")
    try:
        job = subprocess.run(
            [sys.executable, "-I", "-B", str(WORKER.resolve()), ff],
            input=json.dumps(scene).encode(),
            cwd=folder,
            capture_output=True,
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise ValueError("3D reference timed out. Try fewer shots.") from None
    if job.returncode:
        logging.getLogger(__name__).error("3D guide failed: %s", job.stderr[-1800:])
        raise ValueError(
            "3D reference failed. Check ModernGL, glcontext, OpenGL 3.3 and FFmpeg in Studio's log."
        )
    for filename, count in (
        ("preview.mp4", scene["displayed"]),
        ("input.mp4", scene["frames"]),
    ):
        facts = cut.probe(folder / filename, ff)
        if (
            not facts
            or (facts["frames"], facts["width"], facts["height"], facts["audio"])
            != (count, scene["width"], scene["height"], False)
            or abs(facts["seconds"] - count / LG.FPS) > 0.002
        ):
            raise ValueError(
                "The rendered 3D video failed verification. Check ffprobe and the shot timing."
            )


def _directory(root, name, key):
    return Path(P.folder(root, name)) / "media" / "previz" / key


def _files(root, name, key):
    d = _directory(root, name, key)
    meta = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or sequence.digest(meta.get("plan")) != key:
        raise ValueError("The reference manifest is out of date.")
    result = {}
    for role in ("input", "preview"):
        version = dict(file=f"media/previz/{key}/{role}.mp4", sha256=meta[role])
        visual_refs.verified(root, name, version)
        result[role] = version
    return result


def build(root, runner, body):
    """Only the server can supply scene data. Publish both verified videos atomically."""
    from . import shotruns

    if body.get("confirm") != "BUILD_3D_REFERENCE":
        raise PermissionError("Confirm the 3D reference before rendering.")
    name = body["name"]

    def current():
        card = shotruns.clip_dry_run(
            root,
            name,
            runner,
            body["id"],
            quality=body["quality"],
            count=body.get("count", 1),
            reference_mode=body.get("reference_mode"),
        )
        if not card.get("reference_plan") or card["sequence_key"] != body.get(
            "sequence_key"
        ):
            raise P.Conflict("The camera plan changed. Reopen the clip card.")
        if card["blocked"]:
            raise ValueError(card["blocked"])
        return card["reference_plan"]

    scene = current()
    key = sequence.digest(scene)
    directory = _directory(root, name, key)
    if not tide_render.LANE.acquire(blocking=False):
        raise ValueError("A 3D reference is rendering. Try again when it finishes.")
    try:
        if directory.exists():
            try:
                _files(root, name, key)
            except (OSError, ValueError, TypeError, KeyError):
                # Retain damaged media for inspection. Never overwrite an existing take.
                directory.rename(directory.with_name("damaged-" + uuid.uuid4().hex))
        if not directory.exists():
            runs.not_while_making(root, name)
            directory.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
                folder = Path(tmp) / "ready"
                folder.mkdir()
                _worker(scene, folder)
                hashes = {
                    role: P.sha256_file(folder / (role + ".mp4"))
                    for role in ("preview", "input")
                }
                (folder / "manifest.json").write_text(
                    json.dumps(dict(hashes, plan=scene)), encoding="utf-8"
                )
                current()
                folder.rename(directory)
        files = _files(root, name, key)
        current()
        return dict(
            file=files["preview"]["file"], reference_sha=files["input"]["sha256"]
        )
    finally:
        tide_render.LANE.release()


def verify(root, name, card, body):
    scene = card["reference_plan"]
    try:
        files = _files(root, name, sequence.digest(scene))
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError(
            "The 3D reference changed or is missing. Rebuild it on the clip card."
        ) from None
    ref = files["input"]
    if body.get("reference_sha") != ref["sha256"]:
        raise P.Conflict("Review the current 3D video before generation.")
    return dict(
        ref,
        preview=files["preview"]["file"],
        mode=card["reference_mode"],
        width=scene["width"],
        height=scene["height"],
        frames=scene["frames"],
        plan=scene,
    )
