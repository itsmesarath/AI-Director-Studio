import pytest
from PIL import Image
from ads import conversation, links, project as P, tide_render as T


@pytest.fixture
def film(tmp_path):
    p = P.new("Tide test")
    P.add_scene(p, 1)
    P.add_shot(p, "S01", 1, length_s=2.5, action="A turtle crosses a lagoon.")
    P.add_shot(p, "S02", 1, length_s=4, title="Another angle")
    P.save(tmp_path, p)
    return tmp_path, p, dict(name=p["name"], rev=p["rev"], created=p["created"], id="S01")


def test_offline_agent_plans_without_rendering(film):
    root, p, b = film
    r = conversation.suggest(
        root,
        dict(b, message="Render shot 1 with Tidelands 3D, orbit a sailboat at sunset, seed 72."),
        [],
        None,
        "local",
    )
    assert r["tool"] == "render_3d" and r["shot"] == "S01" and r["size"] == [1080, 1920]
    assert r["scene"]["seed"] == 72 and r["scene"]["subject"] == "sailboat"
    assert r["scene"]["camera"] == "orbit" and r["scene"]["light"] == "apricot_sunset"
    assert P.load(root, p["name"]) == p
    with pytest.raises(ValueError, match="one shot"):
        conversation.suggest(root, dict(b, message="Render S01 and S02 in 3D"), [], None, "local")


def test_agent_can_choose_renderer(film):
    root, p, b = film

    def infer(system, user, schema, **kw):
        assert "render_3d" in schema["properties"]["action"]["enum"]
        return dict(action="render_3d", shot="S01", change="calm water, overhead", reply="done")

    r = conversation.suggest(
        root, dict(b, message="Animate the turtle on the beach for S01"), [], infer, "local"
    )
    assert r["scene"]["water"] == "calm" and r["scene"]["elevation"] == 78 and r["reply"] != "done"


def test_invalid_or_unconfirmed_never_renders(film, monkeypatch):
    root, p, b = film
    scene = T.plan(p, "S01", "")["scene"]
    monkeypatch.setattr(T.MG,"measure",lambda path: {"rhythm":"even"})
    monkeypatch.setattr(T, "worker", lambda *a: pytest.fail("unexpected worker"))
    for override in [
        dict(cmd="dir"),
        dict(span=float("nan")),
        dict(set="../"),
        dict(seed=True),
        dict(elevation=0),
    ]:
        with pytest.raises(ValueError):
            T.render(root, dict(b, scene={**scene, **override}, op="preview"))
    with pytest.raises(ValueError, match="Confirm"):
        T.render(root, dict(b, scene=scene, op="draft"))
    with pytest.raises(P.Conflict):
        T.render(root, dict(b, scene=scene, op="preview", rev=0))
    p["shots"]["S02"]["join"] = "motion"
    with pytest.raises(ValueError, match="straight cut"):
        T.plan(p, "S02", "")


def mock_render(job, folder):
    if job["preview"]:
        for i in range(3):
            (folder / f"frame{i}.jpg").write_bytes(b"preview")
        return
    Image.new("RGB", (28, 36)).save(folder / "opening.png")
    (folder / "take.mp4").write_bytes(b"test")
    return dict(width=1080, height=1920, frames=job["frames"], seconds=2.5, audio=False)


def test_motion_only_replaces_nothing_and_continues(film, monkeypatch):
    root, p, b = film
    monkeypatch.setattr(T.MG,"measure",lambda path: {"rhythm":"even"})
    monkeypatch.setattr(T, "worker", mock_render)
    scene = T.plan(p, "S01", "sandcastle, opening gate at blue hour")["scene"]
    scene.update(seed=87, start_y=-2.2, end_y=0.3, azimuth=-20)
    assert len(T.render(root, dict(b, op="preview", scene=scene))["images"]) == 3
    assert P.load(root, p["name"]) == p
    draft = dict(b, op="guide", scene=scene, confirm="SAVE_H3_MOTION")
    out = T.render(root, draft)
    assert not P.load(root, p["name"])["shots"]["S01"]["kept"]
    assert out["guide"]==1 and "take" not in out
    p=P.load(root,p["name"])
    assert links.clip_state(p,"S01")["state"]=="missing"
    assert T.plan(p, "S01", "Render S01 with Tidelands 3D")["scene"] == scene
    assert T.plan(p, "S01", "Render S01 at sunset")["scene"] == dict(scene, light="apricot_sunset")
    r = T.plan(p, "S02", "")
    assert r["start"] == 2.5 and r["scene"]["gate"] == "open"
    assert r["scene"]["seed"] == scene["seed"] and r["scene"]["start_y"] == scene["end_y"]
    assert r["scene"]["light"] == "blue_hour"
    T.render(root, dict(draft, rev=p["rev"]))
    sh = P.load(root, p["name"])["shots"]["S01"]
    assert not sh["takes"] and not sh["still"]["versions"] and sh["motion_id"]==2


def test_concurrent_edit_discards_result(film, monkeypatch):
    root, p, b = film

    def edit(job, folder):
        p["shots"]["S01"]["title"] = "Changed my mind"
        P.save(root, p)
        return mock_render(job, folder)

    monkeypatch.setattr(T.MG,"measure",lambda path: {"rhythm":"even"})
    monkeypatch.setattr(T, "worker", edit)
    with pytest.raises(P.Conflict):
        T.render(root, dict(b, scene=T.plan(p, "S01", "")["scene"], op="guide", confirm="SAVE_H3_MOTION"))
    assert P.load(root, p["name"]) == p and not T.LANE.locked()
