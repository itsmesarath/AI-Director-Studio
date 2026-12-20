"""Reference generation, review and guided LTX jobs. No model or GPU required."""

import asyncio
from pathlib import Path

import numpy as np
import pytest

from ads import (
    conversation,
    ltx_graph as LG,
    project as P,
    reference3d as R,
    shotruns as SR,
)
from ads.reference_stage import scene
from ads import aiplan
from test_film_direction import drive, BRIEF
from test_ltx import Runner, request
from test_ads_w2_graph import runner as read_runner


@pytest.fixture
def film(tmp_path):
    p = P.new("Road", aspect="16:9")
    aiplan.apply(p, aiplan.to_plan(p, drive(), BRIEF), BRIEF)
    P.save(tmp_path, p)
    return tmp_path, "Road", Runner()


def options(args, mode="cinematic", quality="ltx25"):
    card = SR.clip_dry_run(*args, "S01", count=4, reference_mode=mode, quality=quality)
    return card, dict(
        request(card), name=args[1], reference_mode=mode, confirm="BUILD_3D_REFERENCE"
    )


def fake_worker(plan, folder):
    for role, frames in (("input", plan["frames"]), ("preview", plan["displayed"])):
        (folder / f"{role}.mp4").write_bytes(str(frames).encode())


def test_agent_stages_sequence_without_running(film, monkeypatch):
    root, name, runner = film
    p = P.load(root, name)
    body = dict(
        name=name,
        rev=p["rev"],
        created=p["created"],
        message="Make a 3D reference video for S01 through S04 and guide LTX 2.5",
    )
    reply = conversation.suggest(root, body, [], None, "test", runner)
    card, req = options(film)
    assert (
        reply["tool"] == "ltx_reference"
        and reply["sequence_key"] == card["sequence_key"]
    )
    assert reply["count"] == 4 and not reply["blocked"]
    plan = card["reference_plan"]
    assert "eye level" not in card["prompt"]["text"]
    assert "high above" in card["prompt"]["text"]
    assert "from low behind" in card["prompt"]["text"]
    assert R.request(p,"3D guide S02",None)["reference_mode"]=="close"
    assert R.request(p,"Cinematic 3D guide S02",None)["reference_mode"]=="cinematic"
    assert (plan["displayed"], plan["frames"], plan["subject"]) == (480, 481, "coupe")
    assert [(v["start"], v["view"], v["move"]) for v in plan["views"]] == [
        (0, "cockpit", "mount"),
        (144, "high", "track"),
        (288, "high", "push"),
        (384, "rear", "hold"),
    ]
    monkeypatch.setattr(scene, "motor_scene", lambda: {})
    stage = scene.Scene(plan)

    def camera(i, n):
        return stage.camera(n, plan["views"][i])

    assert np.allclose(camera(1, 288)[0], camera(2, 288)[0])
    assert np.linalg.norm(camera(2, 383)[0] - camera(2, 383)[1]) < 8
    assert np.allclose(camera(3, 384)[0], camera(3, 479)[0])
    assert (
        np.linalg.norm(
            stage.matrices(479)["Pearl"][:3, 3] - stage.matrices(384)["Pearl"][:3, 3]
        )
        > 60
    )
    assert not (root / name / "media" / "previz").exists()
    with pytest.raises(PermissionError):
        R.build(root, runner, dict(req, confirm="QUEUE"))
    with pytest.raises(ValueError, match="consecutive"):
        R.request(p, "3D guide S01 and S04", None)


@pytest.mark.parametrize(
    "quality,mode,size,noise",
    [
        ("ltx25", "cinematic", (768, 448), 0.963),
        ("ltx25_hd", "close", (640, 352), 0.909375),
    ],
)
def test_verified_video_flows_to_sampler(film, monkeypatch, quality, mode, size, noise):
    root, name, runner = film
    card, body = options(film, mode, quality)
    assert card["clip_from"] == "reference_3d"
    monkeypatch.setattr(R, "_worker", fake_worker)
    result = R.build(root, runner, body)
    body.update(result)
    monkeypatch.setattr(
        R, "_worker", lambda *_: pytest.fail("re-rendered cached guide")
    )
    assert R.build(root, runner, body) == result
    assert (root / name / result["file"]).read_bytes() == b"480"
    job, image, more = SR._clip_job(*film, body, start=True)
    ref = job["reference_3d"]
    assert image is None and (ref["width"], ref["height"]) == size
    rel = R.stage_input(root, ref, more["reference_path"])
    assert (root / rel).read_bytes() == b"481"
    g = LG.graph(job, None, "test", reference=rel)

    def node(link):
        return g[link[0]]

    def inputs(t):
        return [n["inputs"] for n in g.values() if n["class_type"] == t]

    sample = inputs("SamplerCustomAdvanced")[0]
    av = node(sample["latent_image"])["inputs"]
    vae = node(av["video_latent"])
    assert vae["class_type"] == "VAEEncodeTiled"
    video = node(vae["inputs"]["pixels"])
    assert video["class_type"] == "GetVideoComponents"
    assert node(video["inputs"]["video"]) == dict(
        class_type="LoadVideo", inputs={"file": rel}
    )
    assert float(node(sample["sigmas"])["inputs"]["sigmas"].split(",")[0]) == noise
    assert not inputs("EmptyLTXVLatentVideo") and not inputs("LTXVImgToVideoInplace")
    assert len(inputs("SaveVideo")) == 4
    assert [i["length"] for i in inputs("ImageFromBatch")] == [144, 144, 96, 96]
    with pytest.raises(ValueError):
        LG.graph(job, None, "missing")
    with pytest.raises(ValueError):
        LG.graph(job, "still.png", "test", reference=rel)
    with pytest.raises(P.Conflict):
        SR._clip_job(*film, dict(body, reference_sha="changed"))
    with pytest.raises(PermissionError):
        asyncio.run(SR.start_clip(*film, body))
    Path(more["reference_path"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        SR._clip_job(*film, body)
    monkeypatch.setattr(R, "_worker", fake_worker)
    assert R.build(root, runner, body) == result


def test_reject_stale_and_bad_settings(film, monkeypatch):
    root, name, runner = film
    card, body = options(film)
    with pytest.raises(ValueError):
        options(film, "arbitrary")
    with pytest.raises(ValueError):
        options(film, "close", "preview")
    with pytest.raises(P.Conflict):
        R.build(root, runner, dict(body, reference_mode="close"))

    def edit(plan, folder):
        fake_worker(plan, folder)
        p = P.load(root, name)
        p["shots"]["S02"]["cuts"][0]["camera"] = "Orbit the car from below"
        P.save(root, p)

    monkeypatch.setattr(R, "_worker", edit)
    with pytest.raises(P.Conflict):
        R.build(root, runner, body)
    assert not list((root / name / "media" / "previz").glob("*/input.mp4"))
    assert not R.tide_render.LANE.locked()
    assert not P.load(root, name)["shots"]["S01"]["takes"]


def test_figure_has_a_different_set_and_physical_motion():
    sh = dict(
        cuts=[
            dict(
                action="A runner sprints through a forest",
                camera="Side tracking",
                end=1,
            ),
            dict(action="He walks", camera="orbit", end=2),
        ]
    )
    plan = R.plan(
        dict(shots={"S01": sh}),
        [dict(id="S01", frames=48, continuing=False)],
        448,
        768,
        49,
    )
    assert (plan["subject"], plan["stage"]) == ("figure", "grove")
    assert [v["move"] for v in plan["views"]] == ["track", "orbit"]
    stage = scene.Scene(plan)
    assert stage.matrices(24)["Pearl"][0, 3] - stage.matrices(0)["Pearl"][
        0, 3
    ] == pytest.approx(3.3)
    assert not np.allclose(stage.matrices(2)["leg1"], stage.matrices(2)["leg-1"])
    assert stage.meshes["Pass"].mesh().shape[1] == 6


def test_comfy_uses_verified_input_and_collects_only_output(film, monkeypatch):
    root, name, engine = film
    _, req = options(film)
    monkeypatch.setattr(R, "_worker", fake_worker)
    req.update(R.build(root, engine, req))
    job, first, more = SR._clip_job(*film, req)
    runner, folders = read_runner(root, ltx=True)
    assert "ltx25" in runner.clip_profiles()
    Path(folders.get_input_directory()).mkdir()
    graph = runner._clip_graph(name, job, first, **more)
    (source,) = [
        node["inputs"]["file"]
        for node in graph.values()
        if node["class_type"] == "LoadVideo"
    ]
    assert source == "ads-guide-" + req["reference_sha"] + ".mp4"
    outputs = {"11": {"images": [dict(filename=source, type="input")]}}
    for i in [3, 1, 2, 4]:
        outputs[str(i)] = {
            "images": [dict(filename=f"clip_part{i:02d}_00001_.mp4", type="output")]
        }
    runner._where = lambda _: ("history", dict(outputs=outputs))
    status, paths, _, _ = runner.clip_status("mock")
    assert status == "done"
    assert [Path(path).name for path in paths] == [
        f"clip_part{i:02d}_00001_.mp4" for i in range(1, 5)
    ]
