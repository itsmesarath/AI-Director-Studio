import json
from pathlib import Path
import pytest
from ads import motion_guide as MG, project as P, shotruns as SR, clipgraph as CG, links, conversation
from test_ads_production import setup_queue
from test_ads_w2_graph import runner


@pytest.fixture
def film(tmp_path):
    root, _, _ = setup_queue(tmp_path)
    r, _ = runner(tmp_path)
    profiles = r.clip_profiles()
    hd = dict(CG.pih3_profile(profiles["preview"], 4), hd=dict(model=CG.HD_MODEL, width=1080, height=1920))
    r.clip_profiles = lambda: dict(profiles, pih3_1080=hd)
    p = P.load(root, "joins")
    sh = p["shots"]["S01"]
    before = json.dumps([sh["still"], sh["takes"]])
    file = tmp_path / "source.mp4"
    file.write_bytes(b"motion")
    scene = dict(
        camera="locked",
        angle=0,
        light="forbidden_look",
        actors=[
            dict(start=[-1, 0, 0], end=[0, 0, 0], motion="wave", color="forbidden_color"),
            dict(start=[1, 0, 0], end=[1, 0, 0], motion="nod"),
        ],
    )
    g = MG.save(root, p, "S01", file, "Blender Stage", scene, 120, dict(rhythm="accent", peak=2.1))
    assert json.dumps([sh["still"], sh["takes"]]) == before
    P.save(root, p)
    return root, r, p, g, dict(name="joins", created=p["created"], rev=p["rev"], id="S01", seed=7)


@pytest.mark.parametrize("quality", [None, "preview", "final"])
def test_guided_h3_graph(film, quality):
    root, r, p, g, b = film
    job, first, more = SR._clip_job(root, "joins", r, dict(b, quality=quality))
    assert job["quality"] == (quality or "pih3_1080")
    assert job["motion_guide"]["sha256"] == g["sha256"]
    assert job["made_from"]["motion"]["sha256"] == g["sha256"]
    assert first.endswith(".png") and not more and "blender_paths" not in job
    assert "waves a hand rightward" in job["prompt"] and "nods" in job["prompt"]
    assert "2.1s" in job["prompt"] and "forbidden" not in job["prompt"]
    graph = r._clip_graph("joins", job, first)
    data = json.dumps(graph)
    assert "waves a hand rightward" in data and "motion001.mp4" not in data and "forbidden" not in data
    assert "MiniMaxH3AddGuide" not in data
    with pytest.raises(ValueError, match="motion cues"):
        r._clip_graph("joins", dict(job, blender_paths=["render.png"]), first)


def test_switch_and_stale(film):
    root, r, p, g, b = film
    reply = conversation.suggest(root, dict(b, message="Animate S01 with H3"), [], None, "test")
    assert reply["guide"] == 1 and g["cue"] in reply["reply"]
    MG.select(root, dict(b, guide=None))
    job, _, _ = SR._clip_job(root, "joins", r, b)
    assert "motion_guide" not in job and "2.1s" not in job["prompt"]
    with pytest.raises(P.Conflict):
        SR._clip_job(root, "joins", r, dict(b, motion_id=1))
    MG.select(root, dict(b, rev=P.load(root, "joins")["rev"], guide=1))
    p = P.load(root, "joins")
    p["shots"]["S01"]["length_s"] = 6
    P.save(root, p)
    assert "original shot length" in SR.clip_dry_run(root, "joins", r, "S01")["blocked"]


def test_integrity_and_archived_opening(film):
    root, r, p, g, b = film
    (Path(P.folder(root, "joins")) / g["file"]).write_bytes(b"changed")
    assert "missing or changed" in SR.clip_dry_run(root, "joins", r, "S01")["blocked"]
    v = SR._approved_still(p, "S01")
    v["provenance"] = {"engine": "Blender Stage"}
    P.save(root, p)
    with pytest.raises(ValueError, match="3D frames"):
        SR._clip_job(root, "joins", r, b)
    with pytest.raises(ValueError, match="3D frames"):
        P.approve_still(p, "S01", v["n"])
    assert links.clip_inputs(p, "S01")["motion"]["cue"] == g["cue"]
