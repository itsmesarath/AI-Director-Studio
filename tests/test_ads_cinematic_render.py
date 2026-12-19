import asyncio
from types import SimpleNamespace
import pytest
from PIL import Image
from ads import (
    blender_stage as B,
    cinematic_render as C,
    clipgraph as CG,
    conversation,
    project as P,
    links,
    styles,
    studio_agent,
)


@pytest.fixture
def film(tmp_path, monkeypatch):
    root = tmp_path
    p = P.new("Demo", aspect="16:9")
    P.add_scene(p, 1)
    P.add_shot(p, "S01", 1, length_s=4, title="Forest robot waves to a hovering lantern")
    P.save(root, p)
    b = dict(name=p["name"], created=p["created"], rev=p["rev"], id="S01")

    def worker(job, folder, *args):
        Image.new("RGB", (128, 64)).save(folder / "opening.png")
        for filename in ["take.mp4", "scene.blend", "scene.json"]:
            (folder / filename).write_bytes(b"test")
        return dict(width=1920, height=1080, frames=96, seconds=4, audio=False)

    monkeypatch.setattr(B, "worker", worker)
    scene = B.plan(root, p, "S01", "")["scene"]
    # Recreate an archived project saved before 3D became motion-only.
    worker({},root)
    meta=dict(engine=B.ENGINE,scene=scene,start=0,fps=24,opening=1,frames=96)
    v=P.add_still(root,p,"S01",str(root/"opening.png"),links.still_inputs(p,"S01"),source="upload",provenance=meta)
    sh=p["shots"]["S01"]
    v["status"]="approved"
    sh["still"]["approved"]=1
    t=P.add_take(root,p,"S01",str(root/"take.mp4"),links.clip_inputs(p,"S01"),provenance=meta)
    t.update(status="kept",width=1920,height=1080,frames=96,seconds=4)
    sh["kept"]=1
    P.save(root,p)
    p = P.load(root, p["name"])
    b.update(
        rev=p["rev"],
        keys=3,
        seed=12,
        style=C.DEFAULT,
        hd=False,
        lookOnly=False,
        source=1,
        confirm="RENDER_CINEMATIC_DRAFT",
    )
    return root, p, b, styles.load()["styles"]


def test_agent_tools(film):
    root, p, b, lib = film
    message = (
        "AI-guided cinematic rendering on S01, five poses, native, seed 117, look test. Lighting: sunset"
    )
    assert C.wants(message)
    r = conversation.suggest(root, dict(b, message=message), lib, None, "test")
    assert r["tool"] == "cinematic_render" and r["tool"] in studio_agent.TOOLS
    assert "keys" not in r and "Approve an Ideogram" in r["reply"]
    r=C.plan(p,"S01",lib,message)
    assert (r["keys"], r["seed"], r["hd"], r["lookOnly"], r["notes"]) == (5, 117, False, True, "sunset")
    assert r["source"] == 1 and P.load(root, p["name"]) == p


@pytest.mark.parametrize(
    "bad",
    [
        dict(seed=True),
        dict(keys=4),
        dict(style="missing"),
        dict(source=2),
        dict(hd="no"),
        dict(notes="s" * 651),
    ],
)
def test_bad_request(film, bad):
    root, p, b, lib = film
    with pytest.raises(ValueError):
        C.request(p, dict(b, **bad), lib)


def test_guards_and_cache(film):
    root, p, b, lib = film
    with pytest.raises(P.Conflict):
        C.request(p, dict(b, rev=0), lib)
    with pytest.raises(ValueError):
        C.Service(root, None, None).start(p, dict(b, confirm=""), lib)
    _, data = C.request(p, b, lib)
    folder = C.cache(root, p, data)
    for k in ("take", "source", "seed", "notes", "look", "version"):
        assert folder != C.cache(root, p, dict(data, **{k: "changed"}))
    file = folder / "guide.png"
    Image.new("RGB", (64, 64)).save(root / "src.png")
    C.persist(root / "src.png", file)
    assert C.cached(file)
    file.write_bytes(b"changed")
    assert not C.cached(file)


def test_upscale_graph():
    g = {"17": {"inputs": {"images": ["15", 0]}}}
    hd = dict(width=1920, height=1080, model=CG.HD_MODEL)
    CG.finish_hd(g, hd)
    assert g["17"]["inputs"]["images"] == ["28", 0]
    assert g["28"]["class_type"] == "ADSUpscaleClip" and g["28"]["inputs"]["images"] == ["15", 0]
    with pytest.raises(ValueError):
        CG.finish_hd(g, hd)


@pytest.mark.parametrize("defect", [True, False])
def test_render_and_review(film, monkeypatch, defect):
    root, p, b, lib = film
    take, data = C.request(p, b, lib)
    folder = C.cache(root, p, data)
    opening = root / "raw.png"
    Image.new("RGB", (96, 64)).save(opening)
    frames = [(i, opening) for i in [0, 48, 95]]
    job = dict(prompt="wave")
    monkeypatch.setattr(C, "prepare", lambda *a: (p, take, data, folder, frames, job))

    def finish(*args):
        f = folder / "video.mp4"
        f.write_bytes(b"clip")
        return f, dict(frames=96, width=960, height=540, seconds=4)

    monkeypatch.setattr(C, "finish_clip", finish)
    monkeypatch.setattr(C, "review", lambda *a: dict(status="review", notes="Inspect"))
    calls = []

    async def check(*args):
        return dict(valid=True)

    async def start(name, req, images):
        assert len(images) == 1 and req["seed"] == 12
        calls.append(req["prompt"])
        return "still"

    async def clip(name, job, src):
        assert src.endswith("guide_0000.png") and len(job["blender_paths"]) == 2
        calls.append("h3")
        return "movie"

    def vision(system, user, schema, images):
        assert len(images) == 6
        return dict(
            limbs="defect" if defect else "clear", cast="clear", gesture="clear", notes="Inspect arm"
        )

    runner = SimpleNamespace(
        check=check,
        check_clip=check,
        start=start,
        start_clip=clip,
        release_idle_models=lambda: None,
        status=lambda pid: ("done", [opening]),
        clip_status=lambda pid: ("done", ["clip"]),
    )
    service = C.Service(root, runner, vision)

    async def go():
        service.start(p, b, lib)
        with pytest.raises(ValueError):
            service.start(p, b, lib)
        assert not service.status(dict(b, id="S02"))["running"]
        await service.task

    asyncio.run(go())
    status = service.status(b)
    assert not status["running"] and calls[:3] == [C.prompt(data, take)] * 3
    if defect:
        assert len(calls) == 3 and "stopped H3" in status["error"]
        assert P.load(root, p["name"]) == p
        with pytest.raises(ValueError, match="Review the current guides"):
            service.start(p, dict(b, reviewedGuides="old"), lib)

        async def resume():
            service.start(p, dict(b, reviewedGuides=status["token"]), lib)
            await service.task

        asyncio.run(resume())
        assert service.status(b)["result"]["review"]["poses"]["status"] == "manually reviewed"
        assert len(calls) == 4 and calls[-1] == "h3"
    else:
        assert calls[-1] == "h3" and "result" in status, status
        saved = P.load(root, p["name"])
        assert saved["shots"]["S01"]["kept"] == 1
        kept=saved
        P.approve_still(kept,"S01",2)
        P.keep_take(kept,"S01",2)
        assert kept["shots"]["S01"]["kept"]==2
        assert links.clip_state(kept, "S01")["state"] == "approved"


def test_new_portrait_draft_exposes_side_by_side_guides(film):
    root, p, b, lib = film
    _, settings = C.request(p, b, lib)
    folder = C.cache(root, p, settings)
    opening = folder / "cast.png"
    Image.new("RGB", (96, 64)).save(opening)
    video = folder / "clip.mp4"
    video.write_bytes(b"clip")
    settings["rigGuides"] = [dict(frame=0, file="rig.png")]
    result = C.save(
        root, b, settings, [opening], [(0, opening)], video, dict(frames=96), dict(prompt="wave"), {}
    )
    assert result["source"] == 1 and result["rigGuides"] == settings["rigGuides"]
    assert result["guides"][0]["frame"] == 0 and result["guides"][0]["file"].endswith("cast.png")
    assert P.load(root, p["name"])["shots"]["S01"]["kept"] == 1


def test_static_protection(tmp_path):
    imgs = []
    for i, color in enumerate(["black", "black", "blue", "red"]):
        im = Image.new("RGB", (384, 216), color)
        if i == 1:
            im.paste("white", (120, 50, 175, 114))
        f = tmp_path / f"{i}.png"
        im.save(f)
        imgs.append(f)
    locked = C.lock_static(*imgs)
    assert locked.getpixel((0, 0)) == (0, 0, 255)
    assert locked.getpixel((140, 70)) == (255, 0, 0)
    assert C.lock_static(imgs[0], imgs[0], *imgs[2:]).getpixel((140, 70)) == (0, 0, 255)


def test_stop_only_own_render(film):
    root, p, b, lib = film
    service = C.Service(root, None, None)
    service.job = dict(b, running=True, stop=False, token="test")
    with pytest.raises(ValueError):
        service.stop(dict(b, token="old"))
    service.stop(dict(b, token="test"))
    with pytest.raises(InterruptedError):
        service.guard(b)


@pytest.mark.parametrize("keys,expected", [(3, [0, 48, 95]), (5, [0, 24, 48, 72, 95])])
def test_guide_selection(film, monkeypatch, keys, expected):
    root, p, b, lib = film
    runner = SimpleNamespace(engines=lambda: [dict(id=C.IDEOGRAM, usable=True)])
    monkeypatch.setattr(
        C.SR,
        "_clip_job",
        lambda *a, **kw: (
            dict(
                prompt="[Shot 1] Wave",
                blender_paths=list("abcd"),
                blender_guide=dict(frames=[24, 48, 72, 95]),
            ),
            None,
            None,
        ),
    )
    *_, frames, job = C.prepare(root, dict(b, keys=keys, hd=True), runner, lib)
    assert [n for n, _ in frames] == expected
    assert job["blender_guide"]["frames"] == expected[1:]
    assert job["cinematic_hd"]["width"] == 1920
    *_, frames, job = C.prepare(root, dict(b, lookOnly=True), runner, lib)
    assert len(frames) == 1 and job is None


def test_precision_agent_modes(film):
    root, p, b, lib = film
    for message, mode in [
        ("Precision motion transfer S01, anime realistic, seven poses", "exact"),
        ("Precision motion with H3 S01 dense", "guided"),
    ]:
        result = conversation.suggest(root, dict(b, message=message), lib, None, "local")
        assert result["tool"] == "cinematic_render" and "transfer" not in result
        result=C.plan(p,"S01",lib,message)
        assert result["transfer"]==mode
        assert result["keys"] == 7 and result["style"] == "anime_realistic"
    assert C.plan(p, "S01", lib, "Cinematic render S01 anime realistic")["style"] == "anime_realistic"
    with pytest.raises(ValueError, match="Anime-Realistic"):
        C.plan(p, "S01", lib, "Precision motion transfer S01 hand-painted anime")


def test_precision_validates_dependencies(film):
    root, p, b, lib = film
    b.update(transfer="exact", keys=7, style="anime_realistic", hd=True)
    t = p["shots"]["S01"]["takes"][0]
    with pytest.raises(ValueError, match="locked"):
        C.request(p, b, lib)
    scene = t["provenance"]["scene"]
    scene.update(actors=[B.actor("character")], camera="locked")
    assert C.request(p, b, lib)[0] == t
    with pytest.raises(ValueError, match="resolution"):
        C.request(p, dict(b, hd=False), lib)
    with pytest.raises(ValueError, match="fresh"):
        C.request(p, dict(b, reviewedGuides="x"), lib)
    with pytest.raises(ValueError, match="motion transfer mode"):
        C.request(p, dict(b, transfer="raw"), lib)
    with pytest.raises(ValueError, match="supported guide count"):
        C.request(p, dict(b, transfer="cinematic"), lib)
    scene["camera"] = "push"
    with pytest.raises(ValueError, match="locked"):
        C.request(p, b, lib)
    scene["camera"] = "locked"
    t["frames"] = 48
    with pytest.raises(ValueError, match="timing"):
        C.request(p, b, lib)


def _track(pitch=0, hand=0):
    row = {
        k: [0.25, 0.25, 1]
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
    }
    row["LeftHand"][1] += hand
    row["pitch"] = pitch
    return row


def test_adaptive_nod_and_wave():
    from ads import precision_motion as M

    tracks = [
        [_track(hand=0.45 if i == 43 else 0), _track(pitch=0.2 if i == 19 else -0.2 if i == 65 else 0)]
        for i in range(96)
    ]
    poses = M.anchors(tracks, 7)
    assert poses == sorted(set(poses)) and len(poses) == 7
    assert {0, 19, 43, 65, 95}.issubset(poses)
    assert M.anchors(tracks, 3) == [0, 43, 95]
    assert len(M.anchors(tracks[:8], 7)) == 7
    with pytest.raises(ValueError):
        M.anchors(tracks[:6], 7)


def test_motion_overlap(monkeypatch):
    from ads import precision_motion as M
    import numpy as np
    import subprocess

    data = np.zeros((24, 108, 192), dtype=np.uint8)
    data[8:16, 25:45, 55:90] = 200
    files = {"base": data, "other": np.flip(data, axis=2), "empty": data * 0}
    monkeypatch.setattr(M.cut, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **kw: SimpleNamespace(stdout=files[cmd[cmd.index("-i") + 1]].tobytes()),
    )
    assert M.motion_score("base", "base", 24) == 1
    assert M.motion_score("base", "other", 24) < 0.1
    assert M.motion_score("empty", "empty", 24) is None


def test_motion_direction_and_plate():
    from ads import precision_motion as M

    a = B.actor("character")
    a.update(motion="nod")
    scene = dict(set="forest", light="daylight", actors=[a])
    assert "chin" in M.guide_prompt(scene, [0, 24, 48])
    assert "1.00" in M.guide_prompt(scene, [0, 24, 48])
    assert "cedar" in M.plate_prompt(scene, "cedar")
    assert a["character"][0]["name"] not in M.plate_prompt(scene, "cedar")


@pytest.mark.parametrize(
    "phrase,features",
    [
        ("Cinematic character refinement S01", set(C.DETAILS)),
        ("Refine the cast S01 only hands and hair", {"hands", "hair"}),
        ("Refine characters S01 only eyes and wardrobe. Direction: hair salon", {"face", "wardrobe"}),
        ("Character refinement S01 without lighting", set(C.DETAILS) - {"lighting"}),
        ("Character refinement S01 only fingers", {"hands"}),
    ],
)
def test_character_refinement_agent(film, phrase, features):
    root, p, b, lib = film
    r = conversation.suggest(root, dict(b, message=phrase), lib, None, "local")
    assert r["tool"] == "cinematic_render" and "transfer" not in r
    r=C.plan(p,"S01",lib,phrase)
    assert r["transfer"] == "exact"
    assert r["style"] == "anime_realistic"
    assert {k for k, v in r["refine"].items() if v} == features
    assert P.load(root, p["name"]) == p


def test_refinement_guided_and_legacy(film):
    root, p, b, lib = film
    preview = C.plan(
        p,
        "S01",
        lib,
        "Cinematic character refinement S01 opening only. Direction: realistic light in a forest",
    )
    assert preview["lookOnly"] and all(preview["refine"].values()) and preview["style"] == "anime_realistic"
    r = C.plan(p, "S01", lib, "Cinematic character refinement S01 with H3, seven poses, look test")
    assert r["transfer"] == "guided" and r["keys"] == 7 and r["lookOnly"]
    assert C.plan(p, "S01", lib, "Precision motion transfer S01")["refine"] == {}
    for bad in (dict(eyes=True), dict(hair=1), [], None, dict(face=True)):
        with pytest.raises(ValueError, match="refinement"):
            C.request(p, dict(b, refine=bad), lib)


def test_light_follows_plate_and_camera(tmp_path):
    from ads.precision_motion import plate_light

    image = Image.new("RGB", (64, 36), "#083810")
    image.paste("#fff0bf", (32, 0, 64, 19))
    plate = tmp_path / "test.png"
    image.save(plate)
    light = plate_light(plate)
    assert light["key"][0] > 0
    assert light["tint"][0] > light["tint"][2]
    assert light["bounce"][1] > light["bounce"][0]
    assert plate_light(plate, 180)["key"][0] < 0


def test_character_refinement_shared_environment(film, monkeypatch):
    from ads import precision_motion as M

    root, p, b, lib = film
    scene = p["shots"]["S01"]["takes"][0]["provenance"]["scene"]
    scene.update(actors=[B.actor("character")], camera="locked")
    monkeypatch.setattr(M.P, "load", lambda *a: p)
    monkeypatch.setattr(M.B, "binaries", lambda: ("blender", None))
    monkeypatch.setattr(M.cut, "find_ffmpeg", lambda: "ffmpeg")
    b.update(transfer="exact", style="anime_realistic", hd=True)
    runner = SimpleNamespace(engines=lambda: [dict(id=C.IDEOGRAM, usable=True)])
    old = M.prepare(root, b, runner, lib)
    new = M.prepare(root, dict(b, refine={"hands": True}), runner, lib)
    assert old[5] == new[5] and "refine" not in old[3]
    assert new[2]["refine"] == new[3]["refine"] == dict(hands=True)


@pytest.mark.parametrize(
    "phrase,mode,portrait",
    [
        ("Cinematic character realism S01, Anime-Realistic", "exact", False),
        ("Character realism S01 with H3", "guided", False),
        ("Character realism S01 realistic portraits with H3", "guided", True),
        ("Portrait-guided S01, look test", "guided", True),
        ("Character realism S01 without portraits and without H3", "exact", False),
    ],
)
def test_character_realism_route(film, phrase, mode, portrait):
    root, p, b, lib = film
    r = conversation.suggest(root, dict(b, message=phrase), lib, None, "local")
    assert r["tool"] == "cinematic_render" and "transfer" not in r
    r=C.plan(p,"S01",lib,phrase)
    assert r["transfer"] == mode and r["style"] == "anime_realistic"
    assert r["realism"]["portraits"] == portrait and r["realism"]["gaze"]
    assert P.load(root, p["name"]) == p


def test_realism_input_rejection(film):
    root, p, b, lib = film
    for bad in (None, {"unknown": True}, {"gaze": "yes"}, {"portraits": True}, {"balance": True}):
        with pytest.raises(ValueError):
            C.request(p, dict(b, realism=bad), lib)
    v = C.plan(p, "S01", lib, "Cinematic character realism without gaze, without weight")
    assert not v["realism"]["balance"] and not v["realism"]["gaze"]


def test_partner_performance():
    from ads.performance_cues import performance, calibrated

    a, b = B.actor("character", -0.47), B.actor("character", 0.47)
    a.update(height=1.12, motion="wave")
    b.update(height=1.72, motion="nod")
    opts = dict(gaze=True, reaction=True, balance=True)
    child = performance([a, b], 0, 0.55, opts)
    adult = performance([a, b], 1, 0.55, opts)
    assert child["yaw"] > 0 > adult["yaw"] and child["pitch"] < 0 < adult["pitch"]
    assert child["dz"] > 0 > adult["dz"] and child["respond"] > adult["respond"]
    assert child["weight"] > 0 > adult["weight"]
    assert performance([a, b], 0, 0, opts)["yaw"] == performance([a, b], 0, 1, opts)["yaw"] == 0
    assert performance([a], 0, 0.5, opts)["yaw"] == 0
    assert performance([a, b], 0, 0.5, {})["respond"] is None
    assert calibrated(a)["headScale"] < a["character"][0]["headScale"]
    assert a["height"] == 1.12
    a["motion"] = "capture"
    assert performance([a, b], 0, 0.4, opts)["weight"] == 0


def test_photographic_identity_by_hash(monkeypatch):
    from ads import character_realism as M

    a, b = B.actor("character", -0.3), B.actor("character", 0.3)
    a["character"][0].update(source="a", name="A")
    b["character"][0].update(source="b", name="B")
    refs = [dict(sha="b", name="B"), dict(sha="a", name="A")]
    monkeypatch.setattr(M.CR, "references", lambda *_: refs)
    scene = dict(actors=[a, b])
    assigned = M.cast({}, "S01", scene)
    assert [r["name"] for r in assigned] == ["A", "B"]
    prompt = M.frame_prompt(scene, [dict(Hips=[0.8]), dict(Hips=[0.2])], assigned)
    assert "On the left, B" in prompt and "image 3 supplies" in prompt.split("On the right")[0]
    with pytest.raises(ValueError):
        M.cast({}, "S01", dict(actors=[a, a]))
    refs.pop()
    with pytest.raises(ValueError, match="approved"):
        M.cast({}, "S01", scene)


def test_pose_hash_excludes_timestamp(tmp_path):
    from PIL.PngImagePlugin import PngInfo
    from ads import character_realism as M

    stamps = []
    for i, colour in enumerate(("blue", "blue", "red")):
        meta = PngInfo()
        meta.add_text("Date", str(i))
        f = tmp_path / f"{i}.png"
        Image.new("RGB", (32, 32), colour).save(f, pnginfo=meta)
        stamps.append(M.pose_hash(f))
    assert stamps[0] == stamps[1] != stamps[2]


def test_realism_agent_respects_individual_controls(film):
    root, p, b, lib = film
    r = C.plan(
        p, "S01", lib, "Character realism without the hands, no gaze, skip lighting, no realistic portraits"
    )
    assert r["transfer"] == "exact" and r["refine"]["wardrobe"]
    assert not r["refine"]["hands"] and not r["refine"]["lighting"]
    assert not r["realism"]["gaze"] and not r["realism"]["portraits"]


def test_wave_check_rejects_empty_background(tmp_path):
    from ads import character_realism as M

    scene = dict(actors=[dict(motion="wave")])
    start = [dict(LeftHand=[0.5, 0.75])]
    row = [dict(LeftHand=[0.5, 0.42], LeftArm=[0.52, 0.55])]
    base = Image.new("RGB", (640, 360), "green")
    first = tmp_path / "a.png"
    second = tmp_path / "b.png"
    base.save(first)
    base.paste("#dab594", (311, 148, 340, 193))
    base.save(second)
    assert M.missing_wave(scene, start, row, first, first) == 0
    assert M.missing_wave(scene, start, row, first, second) is None
    assert M.missing_wave(dict(actors=[dict(motion="nod")]), start, row, first, first) is None


def test_missing_pose_retry(film, monkeypatch):
    from ads import character_realism as M

    root, p, b, lib = film
    raw = root / "raw.png"
    Image.new("RGB", (320, 192), "green").save(raw)
    actor = B.actor("character")
    actor["motion"] = "wave"
    actor["character"][0]["name"] = "A"
    cfg = dict(scene=dict(actors=[actor]))
    row = [dict(Hips=[0.35, 0.67], LeftHand=[0.5, 0.40], LeftArm=[0.5, 0.52])]
    start = [dict(LeftHand=[0.4, 0.7])]
    service = SimpleNamespace(root=root, guard=lambda b: None, job={"total": 3})
    data = dict(portraits=[dict(name="A", sha256="test")])
    calls = []

    async def edit(s, b, d, file, inputs, prompt, seed):
        calls.append(prompt)
        image = Image.new("RGB", (320, 192), "green")
        if "elbow bent" in prompt:
            assert inputs[0].name == "cast.png" and inputs[1] == raw
            assert "viewer's right" in prompt
            image.paste("#f4ac80", (150, 79, 167, 105))
        image.save(file)

    monkeypatch.setattr(M, "edit", edit)
    asyncio.run(M.guide(service, b, p, cfg, root, data, [raw], raw, row, 1, raw, start, 42))
    assert len(calls) == 2 and data["retriedFrames"] == [42]
    cfg["scene"]["actors"].append(B.actor("character"))
    row.append(dict(Hips=[0.7, 0.6]))
    data["portraits"].append(dict(name="Partner", sha256="test2"))
    asyncio.run(M.guide(service, b, p, cfg, root, data, [raw, raw], raw, row, 1, raw, start, 43))
    assert "closest to Partner" in calls[-1] and "gap between" in calls[-1]
    row[1]["Hips"][0] = 0.2
    asyncio.run(M.guide(service, b, p, cfg, root, data, [raw, raw], raw, row, 1, raw, start, 44))
    assert "farthest from Partner" in calls[-1]
    monkeypatch.setattr(M, "missing_wave", lambda *a: 0)
    with pytest.raises(ValueError, match="No clear wave"):
        asyncio.run(M.guide(service, b, p, cfg, root, data, [raw, raw], raw, row, 1, raw, start, 42))


def test_pose_cache_allows_only_sparse_rounding_noise(tmp_path):
    from ads import character_realism as M

    a, b = tmp_path / "a.png", tmp_path / "b.png"
    img = Image.new("RGB", (96, 96), "black")
    img.save(a)
    img.putpixel((13, 32), (0, 1, 1))
    img.save(b)
    assert M.equivalent_pose(a, b)
    img.putpixel((13, 32), (0, 1, 2))
    img.save(b)
    assert not M.equivalent_pose(a, b)
    img.paste((1, 1, 1), (0, 0, 96, 96))
    img.save(b)
    assert not M.equivalent_pose(a, b)


def test_preservation_agent_settings_and_source(film, monkeypatch):
    from ads import performance_preservation as N

    root, p, b, lib = film
    takes = p["shots"]["S01"]["takes"]
    src = takes[0]
    scene = src["provenance"]["scene"]
    scene["camera"] = "locked"
    actor = B.actor("character")
    actor.update(motion="wave", end=actor["start"])
    scene["actors"] = [actor]
    msg = "Neural character performance preservation S01 take 2, wave only, shared timing, audit, limit 9 frames"
    assert C.wants(msg)
    with pytest.raises(ValueError, match="guided"):
        C.plan(p, "S01", lib, msg)
    meta = dict(
        engine=C.ENGINE,
        guides=[{}],
        hd=True,
        settings=dict(
            take=1,
            source=src["sha256"],
            transfer="guided",
            style="anime_realistic",
            tracks={"file": "rig.json"},
        ),
    )
    takes.append(dict(status="draft", n=2, seed=5, frames=96, provenance=meta))
    proposal = C.plan(p, "S01", lib, msg)
    opts = proposal["preserve"]
    assert opts == dict(draft=2, head=False, wave=True, independent=False, limit=9)
    assert proposal["lookOnly"] and proposal["transfer"] == "preserve"
    monkeypatch.setattr(N.V, "inventory", lambda: ({"dino": "path"}, {}))
    b.update(transfer="preserve", style="anime_realistic", preserve=opts)
    C.request(p, b, lib)
    for change in (
        dict(limit=0),
        dict(limit=True),
        dict(limit=25),
        dict(draft=3),
        dict(wave=False),
        dict(head="off"),
        dict(path="file"),
    ):
        with pytest.raises(ValueError):
            C.request(p, dict(b, preserve=dict(opts, **change)), lib)
    meta["settings"]["source"] = "other"
    assert not N.drafts(p, "S01", src)


def test_timing_bounded_monotone_and_inactive():
    import numpy as np
    from ads import performance_preservation as N

    n = 96
    native = np.arange(n)
    shifted = np.exp(-(((native - 65) / 12) ** 2))
    item = dict(rig=48, input=N.beat(shifted, 0.012), curve=shifted, weight=1)
    result = N.align(n, [item], 12, np.zeros(95))
    assert result[0] == 0 and result[-1] == 95
    assert np.abs(result - native).max() <= 12 and set(np.diff(result)) <= {0, 1, 2}
    assert (result[2:] > result[:-2]).all()
    assert abs(N.beat(shifted[result], 0.012) - 48) < 10
    assert N.beat(np.zeros(n), 0.012) is None
    assert np.array_equal(N.align(n, [dict(item, rig=64)], 12, np.zeros(95)), native)
    assert np.array_equal(N.align(n, [], 12, None), native)


def test_independent_timing_requires_clear_gap():
    from ads import performance_preservation as N

    scene = {"actors": [{}, {}]}

    def skeleton(x):
        return {
            k: [x, 0.5]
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
        }

    rows = [[skeleton(0.7), skeleton(0.3)]]
    obs = dict(activity=[0] * 768)
    assert N.split(scene, rows, obs) == ([1, 0], 0.5)
    assert N.split(scene, rows, dict(activity=[0.12] * 768)) is None
    rows[0][1]["LeftHand"] = [0.71, 0.5]
    assert N.split(scene, rows, obs) is None


def test_recheck_timing_rejects_lost_motion_or_flicker():
    import numpy as np
    from ads import performance_preservation as N

    report = dict(regions=[dict(channel=0, input=49, rig=39)], lumaJump95=0.6)
    c = np.exp(-(((np.arange(96) - 38) / 10) ** 2))
    assert N.measured(dict(curves=[c], flicker=0.8), report)
    assert not N.measured(dict(curves=[c], flicker=4), report)
    assert not N.measured(dict(curves=[np.zeros(96)], flicker=0), report)
    assert not N.measured(dict(curves=[np.roll(c, 18)], flicker=0), report)
    obs = dict(jumps=[[0.01, 0.5, 0.4] + [0] * 9 + [0.3]])
    N.inspection(obs, dict(size=[100, 200], boxes=[[22, 24, 55, 60]]), report)
    assert report["regions"][0]["inspect"] == [2, 13]
    assert report["regions"][0]["box"] == [0.22, 0.12, 0.55, 0.3]


def test_anime_detail_plan_and_sources(film, monkeypatch):
    from ads import anatomy_render as A

    root, p, b, lib = film
    takes = p["shots"]["S01"]["takes"]
    src = takes[0]
    scene = src["provenance"]["scene"]
    scene["camera"] = "locked"
    actor = B.actor("character")
    actor.update(motion="wave", end=actor["start"])
    scene["actors"] = [actor]
    msg = "Neural facial and hand reconstruction S01 take 2, Anime-Realistic, preview, faces only, without blink"
    assert C.wants(msg)
    with pytest.raises(ValueError, match="guided"):
        C.plan(p, "S01", lib, msg)
    meta = dict(
        engine=C.ENGINE,
        guides=[{}],
        hd=True,
        settings=dict(
            take=1,
            source=src["sha256"],
            transfer="preserve",
            style="anime_realistic",
            tracks={"file": "rig.json"},
            environment={"file": "env.png"},
        ),
    )
    takes.append(dict(status="draft", n=2, seed=5, frames=96, width=1920, height=1080, provenance=meta))
    proposal = C.plan(p, "S01", lib, msg)
    opts = proposal["rebuild"]
    assert opts == dict(draft=2, face=True, hands=False, gaze=True, blink=False)
    assert proposal["lookOnly"] and proposal["transfer"] == "reconstruct"
    assert not C.plan(p, "S01", lib, "Neural hand reconstruction S01")["rebuild"]["face"]
    assert not C.plan(p, "S01", lib, "Reconstruct the faces in S01")["rebuild"]["hands"]
    hands = C.plan(p, "S01", lib, "Neural facial and hand reconstruction S01 hands only")
    assert hands["rebuild"] == dict(face=False, hands=True, gaze=False, blink=False, draft=2)
    monkeypatch.setattr(A.V, "inventory", lambda: ({"grounding": "mock"}, {}))
    b.update(transfer="reconstruct", style="anime_realistic", rebuild=opts)
    C.request(p, b, lib)
    for change in (
        dict(face=False),
        dict(draft=1),
        dict(draft=True),
        dict(hands=1),
        dict(file="input.png"),
    ):
        with pytest.raises(ValueError):
            C.request(p, dict(b, rebuild=dict(opts, **change)), lib)
    meta["settings"]["source"] = "other"
    assert not list(A.eligible(p, "S01", src))


def test_anatomy_face_tracking_and_occlusion():
    pytest.importorskip("scipy")
    from ads import detail_rebuild as R

    actor = B.actor("character")
    actor["character"][0].update(eyes="#513523", glasses=False, headScale=0.83)
    row = [dict(Hips=[0.5, 0.65], Face=[0.5, 0.45], LeftHand=[0.7, 0.6], RightHand=[0.3, 0.6])]
    hits = [["face", 0.9, 75, 60, 90, 90], ["eye", 0.45, 87, 94, 18, 14], ["eye", 0.44, 130, 94, 18, 14]]
    tracks = R.linked([row] * 8, [hits] * 4 + [[]] * 4, 240, 240, [actor])
    frame = Image.new("RGB", (240, 240), "#e6b390")
    before = frame.copy()
    opts = dict(hands=True, face=True, blink=True, gaze=True)
    assert R.repair(frame, before, tracks, [actor], 6, opts) == []
    assert frame.tobytes() == before.tobytes()
    assert R.repair(frame, before, tracks, [actor], 1, opts) == [(0, "face")]
    assert frame.crop((0, 0, 50, 240)).tobytes() == before.crop((0, 0, 50, 240)).tobytes()
    assert frame.tobytes() != before.tobytes()


def test_rebuild_refuses_unmatched_hand():
    pytest.importorskip("scipy")
    from ads import detail_rebuild as R
    import numpy as np

    frame = Image.new("RGB", (600, 400), "#0032A1")
    before = frame.copy()
    f = dict(face=np.array([180.0, 50.0, 74.0, 85.0]), LeftHand=np.array([300.0, 120.0, 46.0, 60.0]))
    assert not R.hand(frame, before, f, "LeftHand", None)
    assert frame.tobytes() == before.tobytes()
