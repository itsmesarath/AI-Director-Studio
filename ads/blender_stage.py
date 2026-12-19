"""Director's bounded scene language. No Python, paths or Sculta programs come from chat."""

import base64
import copy
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path
from . import project as P, links, cut, tide_render as T
from . import character_motion as CM
from . import character_reconstruction as CR

ENGINE = "Blender Stage"
HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SETS = ["studio", "forest", "city", "desert", "space"]
LIGHTS = ["daylight", "sunset", "moonlight", "neon"]
MOVES = ["locked", "follow", "push", "pull", "orbit", "crane"]
KINDS = [
    "character",
    "robot",
    "box",
    "sphere",
    "cone",
    "cylinder",
    "torus",
    "rocket",
    "lantern",
    "assembly",
]
HUMAN_ACTIONS = ["run", "bow", "nod", "reach", "capture"]
MOTION = ["still", "walk", "wave", "hover", "spin", "bounce", "launch", *HUMAN_ACTIONS]
SHAPES = ["box", "sphere", "cylinder", "cone", "torus"]
LIMIT = 16 * 1024 * 1024


def binaries():
    blender = os.getenv("BLENDER_BIN") or shutil.which("blender")
    if not blender:
        base = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Blender Foundation"
        blender = next(iter(sorted(base.glob("Blender */blender.exe"), reverse=True)), None)
    cli = os.getenv("SCULTA_BIN") or shutil.which("sculta.exe")
    node = shutil.which("node")
    js = Path(
        os.getenv("ADS_SCULTA_JS") or "C:/AI/DirectorModels/Sculta/node_modules/sculta-3d/bin/sculta.mjs"
    )
    sc = [cli] if cli and Path(cli).is_file() else ([node, str(js)] if node and js.is_file() else [])
    return (str(blender) if blender and Path(blender).is_file() else ""), sc


def library(root, p):
    return Path(P.folder(root, p["name"])) / "media" / "models"


def models(root, p):
    d = library(root, p)
    if d.is_symlink() or d.resolve().parent != Path(P.folder(root, p["name"])).resolve() / "media":
        return []
    return sorted(
        "glb:" + f.stem
        for f in d.glob("*.glb")
        if f.is_file()
        and f.resolve().parent == d.resolve()
        and re.fullmatch(r"[a-zA-Z0-9_-]{1,70}", f.stem)
        and f.stat().st_size <= LIMIT
    )[:50]


def inspect_glb(raw):
    if not 28 <= len(raw) <= LIMIT or struct.unpack_from("<4sII", raw) != (b"glTF", 2, len(raw)):
        raise ValueError("Use a self-contained GLB 2.0 under 16 MiB.")
    n, kind = struct.unpack_from("<I4s", raw, 12)
    if kind != b"JSON" or n > 2 * 1024 * 1024 or n + 28 > len(raw):
        raise ValueError("Invalid GLB header.")
    obj = json.loads(raw[20 : 20 + n])

    def check(v):
        if isinstance(v, dict):
            if "uri" in v or "extensionsRequired" in v:
                raise ValueError("Embed all textures and buffers and use core glTF.")
            for x in v.values():
                check(x)
        elif isinstance(v, list):
            for x in v:
                check(x)

    check(obj)
    if (
        not obj.get("meshes")
        or len(obj.get("nodes", [])) > 500
        or sum(x.get("count", 0) for x in obj.get("accessors", [])) > 4000000
    ):
        raise ValueError("Choose a smaller GLB with mesh geometry.")
    if any(img.get("mimeType") not in ("image/png", "image/jpeg") for img in obj.get("images", [])):
        raise ValueError("Embed PNG or JPEG textures.")
    return raw


def upload(root, p, b):
    if b.get("confirm") != "ADD_MODEL" or len(b["data"]) > LIMIT * 1.35:
        raise ValueError("Choose a GLB up to 16 MiB.")
    raw = inspect_glb(base64.b64decode(b["data"], validate=True))
    stem = (
        re.sub("[^A-Za-z0-9_-]", "_", str(b.get("label", "model"))[:40])
        + "_"
        + hashlib.sha256(raw).hexdigest()[:16]
    )
    with P.locked(root, p["name"]):
        T.check(P.load(root, p["name"]), b)
        d = library(root, p)
        if d.resolve().parent != Path(P.folder(root, p["name"])).resolve() / "media" or d.is_symlink():
            raise ValueError("Invalid model folder.")
        d.mkdir(exist_ok=True)
        dst = d / (stem + ".glb")
        if not dst.exists():
            if len(models(root, p)) >= 50:
                raise ValueError("Project model limit reached.")
            with dst.open("xb") as f:
                f.write(raw)
    return dict(model="glb:" + stem)


def number(lo, hi, integer=False):
    return dict(type="integer" if integer else "number", minimum=lo, maximum=hi)


def choice(values):
    return dict(type="string", enum=values)


def record(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def array(item, lo, hi):
    return dict(type="array", items=item, minItems=lo, maxItems=hi)


def look():
    return dict(
        name="Mira",
        skin="#bd754f",
        hair="#361e2a",
        style="bun",
        outfit="jacket",
        trim="#ffd875",
        eyes="#352335",
        build="regular",
        expression="neutral",
        finish="smile",
        gaze="front",
        framing="body",
        intensity=0.85,
        blink=True,
        clip="none",
        speed=1,
        offset=0,
        loop=False,
        travel=False,
        **CR.EXTRA,
    )


def schema(assets, motions=()):
    vec = array(number(-30, 30), 3, 3)
    color = dict(type="string", pattern="^#[0-9A-Fa-f]{6}$")
    part = record(
        shape=choice(SHAPES),
        size=array(number(0.005, 10), 3, 3),
        position=vec,
        rotation=array(number(-360, 360), 3, 3),
        color=color,
    )
    moods = choice(["neutral", "smile", "sad", "surprise", "angry", "sleepy"])
    boolean = dict(type="boolean")
    person = record(
        name=dict(type="string", pattern=r"^[a-zA-Z0-9 _-]{1,28}$"),
        skin=color,
        hair=color,
        eyes=color,
        trim=color,
        source=dict(type="string", pattern="^(none|[a-f0-9]{64})$"),
        views=dict(type="string", pattern="^(none|[a-f0-9]{64})$"),
        frontFit=array(number(0.9, 1.1), 4, 4),
        rearFit=array(number(0.9, 1.1), 4, 4),
        depth=number(0.86, 1.19),
        jaw=number(0.9, 1.06),
        shoulders=number(0.9, 1.1),
        nape=number(0.68, 1.22),
        packScale=number(0.76, 1.14),
        headScale=number(0.55, 1.12),
        faceWidth=number(0.84, 1.13),
        eyeSpacing=number(0.89, 1.11),
        lower=color,
        shoeColor=color,
        **{**CR.attributes(), "footwear": choice(["classic", *CR.CHOICES["footwear"]])},
        expression=moods,
        finish=moods,
        gaze=choice(["front", "left", "right", "up", "down"]),
        framing=choice(["body", "portrait", "face"]),
        intensity=number(0, 1),
        blink=boolean,
        clip=choice(["none", *motions]),
        speed=number(0.25, 3),
        offset=number(0, 7200),
        loop=boolean,
        travel=boolean,
    )
    actor = record(
        kind=choice(KINDS + assets),
        color=color,
        height=number(0.1, 12),
        heading=number(-360, 360),
        motion=choice(MOTION),
        start=vec,
        end=vec,
        parts=array(part, 0, 24),
        character=array(person, 0, 1),
    )
    return record(
        set=choice(SETS),
        light=choice(LIGHTS),
        seed=number(1, 999999, True),
        camera=choice(MOVES),
        lens=number(18, 120),
        distance=number(1, 60),
        angle=number(-180, 180),
        elevation=number(-10, 85),
        focus=number(0, 7, True),
        quality=choice(["fast", "fine"]),
        actors=array(actor, 1, 8),
    )


def enforce(v, s, path="Scene"):
    kind = s["type"]
    if kind == "boolean" and type(v) is bool:
        return
    if kind == "object" and type(v) is dict and set(v) == set(s["properties"]):
        for k, r in s["properties"].items():
            enforce(v[k], r, path + "." + k)
        return
    if kind == "array" and type(v) is list and s["minItems"] <= len(v) <= s["maxItems"]:
        for i, x in enumerate(v):
            enforce(x, s["items"], path + f"[{i}]")
        return
    if (
        kind == "string"
        and isinstance(v, str)
        and (v in s["enum"] if "enum" in s else re.fullmatch(s["pattern"], v))
    ):
        return
    if (
        kind in ("integer", "number")
        and type(v) in (float, int)
        and s["minimum"] <= v <= s["maximum"]
        and (kind == "number" or type(v) is int)
    ):
        return
    raise ValueError("Check " + path + " in the Blender plan.")


def upgrade(a):
    a.setdefault("character", [])
    if isinstance(a["character"], list):
        for h in a["character"]:
            if isinstance(h, dict):
                for k, v in CR.EXTRA.items():
                    h.setdefault(k, v)


def validate(scene, root, p):
    if isinstance(scene, dict) and isinstance(scene.get("actors"), list):
        for a in scene["actors"]:
            if isinstance(a, dict):
                upgrade(a)
    enforce(scene, schema(models(root, p), CM.library(root, p)))
    if scene["focus"] >= len(scene["actors"]):
        raise ValueError("Select an existing camera subject, starting at index 0.")
    for actor in scene["actors"]:
        if bool(actor["parts"]) != (actor["kind"] == "assembly"):
            raise ValueError("Only assembly actors take a nonempty parts list.")
        if bool(actor["character"]) != (actor["kind"] == "character"):
            raise ValueError("Choose one character design per human actor.")
        if actor["motion"] in ("wave", "walk") and actor["kind"] not in ("robot", "character"):
            raise ValueError("Walk and wave need a character or robot.")
        if actor["motion"] in HUMAN_ACTIONS and actor["kind"] != "character":
            raise ValueError("Choose a character for this performance.")
        if actor["motion"] == "capture" and actor["character"][0]["clip"] == "none":
            raise ValueError("Import or choose a motion clip first.")
        for part in actor["parts"]:
            if part["shape"] == "torus" and part["size"][1] >= part["size"][0]:
                raise ValueError("A ring’s tube must be narrower than its radius.")
    return scene


def actor(kind="robot", x=0):
    return dict(
        kind=kind,
        color="#ef763a",
        height=1.8,
        heading=0,
        motion="still",
        start=[x, 0, 0],
        end=[x, 0, 0],
        parts=[],
        character=[look()] if kind == "character" else [],
    )


def _performances(sh):
    from .motion_guide import active
    guide=active(sh)
    if guide and guide["engine"]==ENGINE:
        return [guide]
    return [t.get("provenance") or {} for t in sh["takes"] if t["n"]==sh.get("kept")]


def starting(p, sid):
    for src in (sid, links.previous_shot(p, sid)):
        sh = p["shots"].get(src)
        if not sh or sh["scene"] != p["shots"][sid]["scene"]:
            continue
        for meta in _performances(sh):
            if meta.get("engine") == ENGINE:
                scene = copy.deepcopy(meta["scene"])
                if src != sid:
                    for a in scene["actors"]:
                        a["start"] = list(a["end"])
                        if a["motion"] in ("walk", "run", "launch", "capture"):
                            a["motion"] = "still"
                        if a.get("character"):
                            h = a["character"][0]
                            h.update(expression=h["finish"], clip="none", offset=0)
                return scene
    return None


def cast(p):
    """Keep the last approved look for each name, independent of the current performance."""
    out = {}
    for sid in P.film_order(p):
        sh = p["shots"][sid]
        for meta in _performances(sh):
            if meta.get("engine") != ENGINE:
                continue
            for a in (meta.get("scene") or {}).get("actors", []):
                if a.get("kind") == "character" and a.get("character"):
                    h = a["character"][0]
                    out[h["name"]] = dict(
                        height=a["height"],
                        color=a["color"],
                        look={k: v for k, v in {**CR.EXTRA, **h}.items() if k in CR.IDENTITY},
                    )
    return dict(list(out.items())[:32])


def stack_parts(parts):
    """Resolve centers from actual extents for an explicitly vertical, unrotated stack."""
    heights = []
    for part in parts:
        if any(part["rotation"]):
            return
        x, y, z = part["size"]
        heights.append({"sphere": 2 * x, "torus": 2 * y}.get(part["shape"], z))
    if sum(heights) > 30:
        return
    floor = 0
    for part, h in zip(parts, heights):
        part["position"] = [0, 0, round(floor + h / 2, 6)]
        floor += h


GUIDE = """You direct Blender shots. Return only the full structured scene. Preserve unspecified details in revisions.
For vertical stacks specify parts in bottom-to-top order. Positions are [X,Y,Z] centers. Two successive 1 m sections sit at [0,0,0.5] and [0,0,1.5]. Height is always the third coordinate. Keep a miniature prop smaller than its actor.
Z up, metres. Each actor has a base at start and moves to end over the shot even with motion still. Objects face -Y, heading degrees around Z. Use walk and wave only on a character or robot. Use launch for rockets. Use rocket or lantern for Sculta props.
For a human set kind character and supply one design in character, parts empty. For other actors character is []. Use the same appearance for returning cast. The color is the clothing. Keep eyes visible and preserve the requested skin and hairstyle. Set initial expression, finish expression, intensity, automatic blink and gaze. Use run, reach, nod, bow, walk, wave or still. For a library BVH use motion capture, select clip, offset in seconds, speed, loop, and travel for root motion. Never invent clip IDs.
Design custom props as kind assembly with 1 to 24 colored Sculta parts. Box size is XYZ; sphere uses first radius; cylinder first radius and third height; cone first bottom radius, second top radius, third height; torus first major then tube radius. Position and XYZ rotation in degrees relative to assembly origin. All other actors have parts []. Assembly is scaled to height. GLBs use their own materials.
Available sets, motion, lens, lighting, quality and models are defined by schema. Camera focus is a zero-based actor index. Camera angle 0 sees the front. Aim to fit the actors using distance ~3 times subject height for a 45 mm lens, further away for a group. Use fast quality by default. Never invent file paths."""


def character_cues(scene, text, spec, motions):
    """Keep concrete control values and library selections even when a model copies the draft."""
    people = [a for a in scene["actors"] if a["kind"] == "character" and a["character"]]
    if not people:
        return

    def numbers(target, keys):
        for key in keys:
            m = re.search(r"\b" + key + r"\s*(?:to |of |[=:]\s*|\s)(-?\d+(?:\.\d+)?)\b", text)
            if m:
                target[key] = float(m[1]) if "." in m[1] else int(m[1])

    numbers(scene, ("lens", "seed", "angle", "elevation", "distance", "focus"))

    def mentioned(word):
        return re.search(r"\b" + re.escape(word.lower()) + r"\b", text)

    if len(people) > 1:
        people = [a for a in people if mentioned(a["character"][0]["name"])]
    if len(people) != 1:
        return
    a = people[0]
    h = a["character"][0]
    numbers(a, ("height", "heading"))
    numbers(h, ("offset", "speed", "intensity"))
    for label, key in (
        ("jaw width", "jaw"),
        ("shoulder span", "shoulders"),
        ("torso depth", "depth"),
        ("nape", "nape"),
        ("backpack size", "packScale"),
    ):
        value = re.search(r"\b" + label + r"\s+(?:to )?(\d*\.\d+|\d+)\b", text)
        if value:
            h[key] = float(value[1])
    props = spec["properties"]["actors"]["items"]["properties"]["character"]["items"]["properties"]
    for label, key in (
        ("face width", "faceWidth"),
        ("head scale", "headScale"),
        ("eye spacing", "eyeSpacing"),
    ):
        m = re.search(r"\b" + label + r"\s+(?:to )?(\d*\.\d+|\d+)\b", text)
        if m:
            h[key] = float(m[1])
    for flag in ("glasses", "scarf"):
        if mentioned(flag):
            h[flag] = not re.search(
                r"\b(?:without|no|remove|off) (?:a |the |his |her )?" + flag + r"\b", text
            )
    if mentioned("backpack"):
        h["bag"] = (
            "none" if re.search(r"\b(?:without|no|remove) (?:a |the )?backpack\b", text) else "backpack"
        )
    for key in ("style", "outfit", "build", "framing", "footwear", "facialHair"):
        matches = [w for w in props[key]["enum"] if mentioned(w)]
        if len(matches) == 1:
            h[key] = matches[0]
    gaze = re.search(r"\b(?:look(?:ing)?|gaze)\s+(?:to the )?(front|left|right|up|down)\b", text)
    if gaze:
        h["gaze"] = gaze[1]
    for key, tone in re.findall(
        r"\b(skin|hair|eyes|trim|lower|trousers|skirt|boots|shoes|sandals|shirt|top|jacket|overalls|sweater|clothing|color)\s+#([a-f0-9]{6})\b",
        text,
    ):
        if key in ("skin", "hair", "eyes", "trim"):
            h[key] = "#" + tone
        elif key in ("boots", "shoes", "sandals"):
            h["shoeColor"] = "#" + tone
        elif key in ("trousers", "skirt", "lower"):
            h["lower"] = "#" + tone
        else:
            a["color"] = "#" + tone
    moods = re.findall(
        r"\b(" + "|".join(props["expression"]["enum"]) + r")\b",
        text.replace("surprised", "surprise").replace("smiling", "smile"),
    )
    if len(moods) == 2:
        h["expression"], h["finish"] = moods
    for mode, keys in re.findall(
        r"\b(off|on|disable|enable|no) ((?:travel|loop|blink)(?: and (?:travel|loop|blink))*)\b", text
    ):
        for key in keys.split(" and "):
            h[key] = mode in ("on", "enable")
    clips = [c for c in motions if mentioned(c)]
    if not clips and re.search(r"\b(bvh|clip|capture|mocap)\b", text):
        clips = [c for c in motions if mentioned(c.rsplit("_", 1)[0])]
        if not clips and len(motions) == 1 and "capture" in text:
            clips = motions
    if len(clips) > 1:
        raise ValueError("Select one motion by its full clip ID.")
    if clips:
        a["motion"] = "capture"
        h["clip"] = clips[0]


def apply_fit(a, design):
    a.update(height=design["height"], color=design["color"])
    a["character"][0].update(design["look"])


def reconstruct(
    root, p, scene, visual, refs, index=None, fresh=False, reuse=None, runner=None, mode="auto"
):
    if index is not None and (
        type(index) is not int
        or not 0 <= index < len(scene["actors"])
        or scene["actors"][index]["kind"] != "character"
        or len(refs) != 1
    ):
        raise ValueError("Choose one character to reconstruct.")
    if fresh:
        scene["actors"] = []
        scene["focus"] = 0
    reports = []
    used = set()
    for ref in refs:
        design, report = CR.fit(root, p, ref, visual, (reuse or {}).get(CR.rig_name(ref)), runner, mode)
        name = design["look"]["name"]
        if name in used:
            raise ValueError("Give each Library person a distinct character name.")
        used.add(name)
        a = (
            scene["actors"][index]
            if index is not None
            else next(
                (a for a in scene["actors"] if a["character"] and a["character"][0]["name"] == name), None
            )
        )
        if a is None:
            if len(scene["actors"]) >= 8:
                raise ValueError("Make room in this shot before adding another person.")
            x = (
                (len(scene["actors"]) - (len(refs) - 1) / 2) * 0.94
                if fresh
                else max([a["end"][0] for a in scene["actors"]] + [0]) + 1
            )
            a = actor("character", x)
            scene["actors"].append(a)
        apply_fit(a, design)
        reports.append(report)
    if fresh:
        count = len(scene["actors"])
        h = max(a["height"] for a in scene["actors"])
        scene.update(
            camera="locked",
            angle=0,
            elevation=4,
            light="daylight",
            set="studio",
            focus=max(range(count), key=lambda i: scene["actors"][i]["height"]),
            distance=round(
                min(60, max(2.4, h * 2.85, count * 1.65 * (1.85 if p["aspect"] == "9:16" else 1))), 2
            ),
        )
    return reports


def plan(
    root, p, sid, message, infer=None, model=None, base=None, visual=None, selection=None, runner=None
):
    timing = T.timing(p, sid)
    sh = p["shots"][sid]
    assets = models(root, p)
    saved = base or starting(p, sid)
    scene = (
        copy.deepcopy(saved)
        if saved
        else dict(
            set="forest",
            light="sunset",
            seed=37,
            camera="push",
            lens=44,
            distance=5.8,
            angle=12,
            elevation=11,
            focus=0,
            quality="fast",
            actors=[actor()],
        )
    )
    motions = CM.library(root, p)
    spec = schema(assets, motions)
    direction = re.sub(r"\b(?:(?:3d )?character studio|blender stage)\b", "", message.lower())
    for a in scene["actors"]:
        upgrade(a)
    refs = CR.references(p, sid)
    reports = []
    rebuilding = selection is not None or CR.wants(message)
    bank = cast(p)
    requested = bool(
        re.search(r"\b(?:3d character|character studio|humanoid|rgb ?mocap|bvh)\b", message, re.I)
    )
    if rebuilding:
        requested = True
        if selection is not None:
            chosen = [
                r for r in refs if r["id"] == selection.get("ref") and r["sha"] == selection.get("sha")
            ]
            if not chosen or type(selection.get("actor")) is not int:
                raise ValueError("Choose a current approved reference and a character.")
        else:
            chosen = CR.select(refs, message, p)
        placeholder = bool(
            base
            and len(scene["actors"]) == 1
            and scene["actors"][0]["character"]
            and scene["actors"][0]["character"][0]["name"] == "Mira"
            and scene["actors"][0]["character"][0]["source"] == "none"
        )
        reports = reconstruct(
            root,
            p,
            scene,
            visual,
            chosen,
            selection.get("actor") if selection else None,
            not saved or (placeholder and selection is None),
            None
            if selection or re.search(r"\b(?:fresh|again|remeasure|refit|from scratch)\b", message, re.I)
            else bank,
            runner,
            selection.get("mode", "auto")
            if selection
            else "multi"
            if re.search(r"\bmulti[ -]?view\b", direction)
            else "single"
            if re.search(r"\bsingle[ -]?view\b", direction)
            else "auto",
        )
    elif requested and not any(a["kind"] == "character" for a in scene["actors"]):
        scene["actors"][scene["focus"]] = actor("character")
    if infer and not rebuilding:
        brief = dict(
            request=message[:2000],
            cast=bank,
            motion_library=motions,
            title=sh["title"],
            action=sh["action"],
            seconds=timing["frames"] / 24,
            aspect=p["aspect"],
            scene=scene,
        )
        answer = infer(GUIDE, json.dumps(brief), spec, expected_model=model, ranking=True)
        scene = answer[0] if isinstance(answer, tuple) else answer
        enforce(scene, spec)
        sources = {
            a["character"][0]["name"]: a["character"][0] for a in brief["scene"]["actors"] if a["character"]
        }
        for a in scene["actors"]:
            if a["character"]:
                h = a["character"][0]
                original = sources.get(h["name"], bank.get(h["name"], {}).get("look", {}))
                for k in ("source", "views", "frontFit", "rearFit"):
                    h[k] = original.get(k, CR.EXTRA[k])
    elif not selection:
        text = direction
        if not saved and not rebuilding:
            text = (sh["title"] + " " + sh["action"]).lower() + " " + text

        def last(words, default):
            found = re.findall(r"\b(" + "|".join(words) + r")\b", text)
            return found[-1] if found else default

        for key, words in [
            ("light", LIGHTS),
            ("set", SETS),
            ("camera", MOVES),
            ("quality", ["fine", "fast"]),
        ]:
            scene[key] = last(words, scene[key])
        if "moonlight" not in text and "night" in text:
            scene["light"] = "moonlight"
        kinds = (
            []
            if requested
            else list(dict.fromkeys(re.findall(r"\b(" + "|".join(KINDS[:-1]) + r")s?\b", text)))[:8]
        )
        if kinds and kinds != [a["kind"] for a in scene["actors"]]:
            scene["actors"] = [actor(k, (i - (len(kinds) - 1) / 2) * 1.8) for i, k in enumerate(kinds)]
            scene.update(focus=0, distance=5.8 + 1.5 * (len(kinds) - 1))
        for a in scene["actors"]:
            if rebuilding and (
                not a["character"] or a["character"][0]["name"] not in [r["name"] for r in reports]
            ):
                continue
            choices = [k for k in MOTION if k not in HUMAN_ACTIONS + ["launch", "walk", "wave"]]
            if a["kind"] in ("robot", "character"):
                choices += ["walk", "wave"]
            if a["kind"] == "character":
                choices += HUMAN_ACTIONS[:-1]
                h = a["character"][0]
                for name, profile in [] if rebuilding else bank.items():
                    if re.search(r"\b" + re.escape(name.lower()) + r"\b", message.lower()):
                        if len(scene["actors"]) > 1 and h["name"] != name:
                            continue
                        a.update(height=profile["height"], color=profile["color"])
                        h.update(profile["look"])
                props = spec["properties"]["actors"]["items"]["properties"]["character"]["items"][
                    "properties"
                ]
                for key in ("style", "outfit", "build", "finish"):
                    h[key] = last(props[key]["enum"], h[key])
            if a["kind"] == "rocket":
                choices = choices + ["launch"]
            cues = text
            if a["character"] and len(scene["actors"]) > 1:
                names = [
                    other["character"][0]["name"].lower() for other in scene["actors"] if other["character"]
                ]
                parts = re.split(r"\b(" + "|".join(map(re.escape, names)) + r")\b", text)
                if len(parts) > 1:
                    cues = " ".join(
                        line
                        for name, line in zip(parts[1::2], parts[2::2])
                        if name == a["character"][0]["name"].lower()
                    )
            if a["character"] and re.search(r"\bturntable\b", text):
                cues = "spin"
            words = re.findall(
                r"\b(" + "|".join(choices) + r")(?:s|ing|es)?\b",
                cues.replace("waving", "wave")
                .replace("spinning", "spin")
                .replace("running", "run")
                .replace("nodding", "nod"),
            )
            if words:
                gestures = [w for w in words if w in ("walk", "wave")]
                a["motion"] = gestures[-1] if gestures else words[-1]
                if a["motion"] in ("walk", "run"):
                    a["end"] = [a["start"][0] + 2, *a["start"][1:]]
                if a["motion"] == "launch":
                    a["end"] = [*a["start"][:2], a["start"][2] + 5]
        for field in ("lens", "seed", "angle", "elevation", "distance", "focus"):
            m = re.search(r"\b" + field + r"\s+(-?\d+)\b", text)
            if m:
                scene[field] = int(m[1])
    if infer and re.search(
        r"\b(?:stack(?:ed|ing)?|directly above|on top of|vertical stack)\b", message, re.I
    ):
        enforce(scene, spec)
        for a in scene["actors"]:
            if a["kind"] == "assembly":
                stack_parts(a["parts"])
    enforce(scene, spec)
    character_cues(scene, direction, spec, motions)
    validate(scene, root, p)
    blender, sculta = binaries()
    return dict(
        shot=sid,
        scene=scene,
        cast=bank,
        references=refs,
        reconstruction=reports,
        characterDefault=look(),
        characterMode=requested,
        schema=spec,
        **timing,
        blender=bool(blender),
        sculta=bool(sculta),
        reply=(
            f"{sid} · Reconstructed {', '.join(r['name'] for r in reports)}. Review the stylized fit and preview the performance."
            if reports
            else f"{sid} · 3D Character Studio · {timing['frames'] / 24:g} s. Direct the performance and review the preview. Save the movement as an H3 guide."
            if requested
            else f"{sid} · Blender Stage · {timing['frames'] / 24:g} s. Review the scene, preview three frames and save motion cues for H3. The shot’s artwork stays independent."
        ),
    )


def sculta_source(a):
    rows = []

    def add(shape, pos, c, r=(0, 0, 0)):
        rows.append(
            f"part{len(rows)} = {shape} | rot({r[0]},{r[1]},{r[2]}) | move({pos[0]},{pos[1]},{pos[2]}) | color({','.join(str(round(i / 255, 5)) for i in bytes.fromhex(c[1:]))})"
        )

    accent = a["color"]
    if a["kind"] == "rocket":
        add("cyl(0.35,1)", (0, 0, 0.7), "#fcf2ce")
        add("cone(0.35,0.008,0.6)", (0, 0, 1.5), accent)
        add("cone(0.26,0.18,0.24)", (0, 0, 0.15), "#24334b")
        for z in (0.26, 1.16):
            add("cyl(0.36,0.066)", (0, 0, z), accent)
        add("cyl(0.148,0.042)", (0, -0.353, 0.8), "#186183", (90, 0, 0))
        add("torus(0.15,0.028)", (0, -0.375, 0.8), "#ffbf57", (90, 0, 0))
        for sign in (-1, 1):
            add("box(0.15,0.18,0.64)", (0.405 * sign, 0, 0.34), accent, (0, -21 * sign, 0))
    elif a["kind"] == "lantern":
        add("cyl(0.27,0.68)", (0, 0, 0.5), "#ffb733")
        for z in (0.115, 0.89):
            add("cyl(0.35,0.13)", (0, 0, z), accent)
        for i in range(8):
            add(
                "cyl(0.015,0.74)",
                (0.292 * math.cos(i * math.pi / 4), 0.292 * math.sin(i * math.pi / 4), 0.5),
                "#362445",
            )
        add("cone(0.39,0.1,0.2)", (0, 0, 1.05), accent)
        add("torus(0.113,0.018)", (0, 0, 1.23), "#edbd65", (90, 0, 0))
    else:
        for part in a["parts"]:
            x, y, z = part["size"]
            shape = {
                "box": f"box({x},{y},{z})",
                "cylinder": f"cyl({x},{z})",
                "cone": f"cone({x},{y},{z})",
                "sphere": f"sphere({x})",
                "torus": f"torus({x},{y})",
            }[part["shape"]]
            add(shape, part["position"], part["color"], part["rotation"])
    return "\n".join(rows) + "\n"


def run(args, folder, timeout, progress, stage):
    with (folder / "worker.log").open("ab") as log:
        proc = subprocess.Popen(args, cwd=folder, stdout=log, stderr=subprocess.STDOUT, creationflags=HIDE)
        started = time.monotonic()
        try:
            while proc.poll() is None:
                if progress:
                    progress(
                        stage, len(list(folder.glob("frame*.png"))) + len(list(folder.glob("frame*.jpg")))
                    )
                if time.monotonic() - started > timeout:
                    raise ValueError(stage + " timed out. Try a shorter shot.")
                time.sleep(0.2)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    if proc.returncode:
        import logging

        reason = (folder / "worker.log").read_text(errors="replace")[-1800:]
        logging.getLogger(__name__).error("%s failed: %s", stage, reason)
        raise ValueError(stage + " failed. Check the Studio log and the scene settings.")


def worker(job, folder, root, p, progress):
    blender, sc = binaries()
    if not blender:
        raise ValueError("Install Blender 5.3 or set BLENDER_BIN and restart Studio.")
    ff = cut.find_ffmpeg()
    if not ff and not job["preview"]:
        raise ValueError("Install FFmpeg and ffprobe first.")
    for i, a in enumerate(job["scene"]["actors"]):
        if a["motion"] == "capture":
            data = CM.stage(root, p, a["character"][0]["clip"])
            (folder / f"motion{i}.json").write_text(json.dumps(data), encoding="ascii")
        if a["kind"] in ("assembly", "lantern", "rocket"):
            if not sc:
                raise ValueError("Sculta is unavailable. Set SCULTA_BIN or ADS_SCULTA_JS and restart.")
            src = f"model{i}.sculta"
            (folder / src).write_text(sculta_source(a), encoding="ascii")
            run(
                [*sc, "eval", "--strict", "--scene", "--out", f"model{i}.glb", src],
                folder,
                40,
                progress,
                "Sculta modeling",
            )
        elif a["kind"].startswith("glb:"):
            f = library(root, p) / (a["kind"][4:] + ".glb")
            if f.resolve().parent != library(root, p).resolve():
                raise ValueError("Invalid asset.")
            (folder / f"model{i}.glb").write_bytes(inspect_glb(f.read_bytes()))
    (folder / "scene.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    run(
        [
            blender,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(Path(__file__).with_name("blender_worker.py").resolve()),
            "--",
            str(folder),
        ],
        folder,
        3600,
        progress,
        "Blender rendering",
    )
    if job["preview"] or job.get("precision"):
        return
    shutil.copyfile(folder / "frame0001.png", folder / "opening.png")
    run(
        [
            ff,
            "-nostdin",
            "-v",
            "error",
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-i",
            "frame%04d.png",
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "take.mp4",
        ],
        folder,
        300,
        progress,
        "Encoding",
    )
    facts = cut.probe(str(folder / "take.mp4"), ff)
    if not facts or facts["frames"] != job["frames"] or [facts["width"], facts["height"]] != job["size"]:
        raise ValueError("The clip did not pass frame verification. Check ffprobe.")
    return facts


def archive(root, p, sid, t, folder):
    files = {}
    for path in [
        folder / "scene.blend",
        folder / "scene.json",
        *sorted(folder.glob("model*.glb")),
        *sorted(folder.glob("model*.sculta")),
    ]:
        rel, _ = P._store(root, p, str(path), f"blender/{sid}", f"{sid}_motion{t['n']:03d}_{path.stem}_", 1)
        files[path.name] = rel
    return files


_lock = threading.Lock()
_jobs = {}


def task(root, p, b, guarded):
    op = b["op"]
    key = (p["name"], p["created"])
    if op in ("status", "stop"):
        with _lock:
            j = _jobs.get(key)
            if not j or j["token"] != b.get("token"):
                raise ValueError("This render is no longer active.")
            if op == "stop" and j["state"] == "running" and j["stage"] != "Saving":
                j["cancel"] = True
            return dict(j)
    T.check(p, b)
    if op == "upload":
        return upload(root, p, b)
    if op == "motion":
        return CM.upload(root, p, b)
    if op not in ("preview", "guide") or (op == "guide" and b.get("confirm") != "SAVE_H3_MOTION"):
        raise ValueError("Choose preview or confirm an H3 motion guide.")
    validate(b.get("scene"), root, p)
    spec = T.timing(p, b["id"])
    job = dict(
        token=uuid.uuid4().hex,
        shot=b["id"],
        operation=op,
        state="running",
        stage="Preparing",
        done=0,
        total=3 if op == "preview" else spec["frames"],
    )
    with _lock:
        if any(j["state"] == "running" for j in _jobs.values()):
            raise ValueError("Wait for the current Blender render.")
        for k in list(_jobs):
            if time.monotonic() - _jobs[k]["began"] > 1200:
                del _jobs[k]
        _jobs[key] = job
        job["began"] = time.monotonic()

    def report(stage, n):
        with _lock:
            if job.get("cancel"):
                raise ValueError("Render stopped.")
            job.update(stage=stage, done=n)

    def work():
        import sys

        try:
            result = T.render(root, b, backend=sys.modules[__name__], progress=report)
            with _lock:
                job.update(state="done", result=result, done=job["total"])
        except Exception as e:
            import logging

            logging.getLogger(__name__).exception("Blender Stage")
            with _lock:
                job.update(
                    state="failed",
                    error=str(e)
                    if isinstance(e, (ValueError, P.Conflict))
                    else "Blender could not finish. Check the Studio log.",
                )

    threading.Thread(target=work, daemon=True).start()
    return dict(token=job["token"])


def status(p):
    with _lock:
        j = _jobs.get((p["name"], p["created"]))
        if not j:
            return dict(reply="No Blender render in this Studio session.")
        if j["state"] == "failed":
            return dict(reply=j["shot"] + " · " + j["error"])
        if j["state"] == "done":
            return dict(
                reply=j["shot"]
                + " · Blender "
                + j["operation"]
                + " complete. Open Blender Stage for this shot to review motion guides."
            )
        return dict(
            shot=j["shot"],
            token=j["token"],
            reply=j["shot"] + " · " + j["stage"] + " · " + str(j["done"]) + " / " + str(j["total"]),
        )


def busy(name):
    with _lock:
        return any(key[0] == name and j["state"] == "running" for key, j in _jobs.items())
