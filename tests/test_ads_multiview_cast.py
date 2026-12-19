import base64
import io
import pytest
from PIL import Image, ImageDraw
from ads import (
    blender_stage as B,
    character_views as V,
    clipgraph as G,
    conversation,
    project as P,
    shotruns as S,
)
from test_ads_character_reconstruction import film, measurement

cast_film = film


@pytest.fixture
def sheet(cast_film):
    root, p = cast_film
    key = "CH_RAE"
    sh = key + "_TURNAROUND_SHEET"
    P.add_item(p, sh, "person", "Rae", turnaround="person", base=key)
    img = root / "sheet.png"
    Image.new("RGB", (300, 300), "#eeeeee").save(img)
    v = P.add_version(root, p, sh, img, "upload")
    v["inputs"] = {"items": {key: p["library"][key]["versions"][0]["sha256"]}}
    P.approve(p, sh, v["n"])
    P.save(root, p)
    return root, p, v


def mock_vision(system, user, schema, *args, **kwargs):
    if "front" in schema["properties"]:
        return dict(front=[0, 0, 500, 1000], back=[500, 0, 1000, 1000], profile=[0] * 4, portrait=[0] * 4)
    return measurement()


def segment(job, runner):
    masks = {}
    for label, x in [("front", 75), ("back", 225)]:
        m = Image.new("L", (300, 300))
        draw = ImageDraw.Draw(m)
        draw.ellipse((x - 20, 6, x + 20, 55), fill=255)
        draw.polygon([(x - 44, 55), (x - 34, 293), (x + 34, 293), (x + 44, 55)], fill=255)
        buf = io.BytesIO()
        m.save(buf, "PNG")
        masks[label] = base64.b64encode(buf.getvalue()).decode()
    return dict(masks=masks)


def test_live_agent_shape_and_source(sheet, monkeypatch):
    root, p, v = sheet
    monkeypatch.setattr(V.vision26, "invoke", segment)
    monkeypatch.setattr(V.vision26, "inventory", lambda: ({"sam": "test"}, {}))
    b = dict(
        name=p["name"],
        created=p["created"],
        rev=p["rev"],
        message="Reconstruct Rae for S01 using multi-view",
    )
    r = conversation.suggest(root, b, [], mock_vision, "local")
    assert r["reconstruction"][0]["angles"] == ["front", "back"]
    assert "profile" in r["reconstruction"][0]["warnings"][0]
    h = r["scene"]["actors"][0]["character"][0]
    assert h["views"] == V.signature({"sheet": v}) and h["rearFit"][3] != 1
    assert P.load(root, p["name"]) == p
    b["message"] = "Reconstruct Rae for S01 as a multi-view turntable"
    turn = conversation.suggest(root, b, [], mock_vision, "local")
    assert turn["scene"]["actors"][0]["motion"] == "spin" and turn["scene"]["camera"] == "locked"
    (root / p["name"] / v["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        conversation.suggest(root, b, [], mock_vision, "local")


def test_stale_sheet_and_single(sheet):
    root, p, v = sheet
    v["inputs"]["items"]["CH_RAE"] = "stale"
    assert not V.sources(p, "CH_RAE")
    with pytest.raises(ValueError, match="current turnaround"):
        B.plan(root, p, "S01", "Reconstruct Rae multi-view", visual=mock_vision)
    assert (
        B.plan(root, p, "S01", "Reconstruct Rae single view", visual=mock_vision)["scene"]["actors"][0][
            "character"
        ][0]["views"]
        == "none"
    )


def test_no_fabricated_views():
    box = [100, 50, 450, 960]
    assert V.valid_regions(dict(front=box, back=box, profile=[0] * 4, portrait=[-1, 4, 50, 500])) == {
        "front": box
    }
    with pytest.raises(ValueError, match="incomplete"):
        V.measure(Image.new("L", (120, 120)), box)
    with pytest.raises(ValueError, match="rear"):
        V.geometry({}, {"front": {"widths": [0.2] * 100}}, 0.2)


def test_approved_profile_in_identity_bank(cast_film):
    root, p = cast_film
    item = p["library"]["CH_RAE"]
    base = item["versions"][0]
    profile = dict(
        n=2, sha256="b" * 64, parent=base["sha256"], parent_n=base["n"], file="profile.png", region=None
    )
    item["identity_views"] = {"profile": {"approved": 2, "versions": [profile]}}
    assert V.sources(p, "CH_RAE") == {"profile": profile}
    profile["region"] = [0, 0, 0.4, 0.7]
    assert not V.sources(p, "CH_RAE")
    profile.update(region=None, parent_n=5)
    assert not V.sources(p, "CH_RAE")
    shape = B.look()
    V.geometry(shape, {"front": {"widths": [0.23] * 100}, "profile": {"widths": [0.16] * 100}}, 0.24)
    assert 1 < shape["depth"] <= 1.19


def test_h3_anchor_order():
    def graph():
        return {
            "9": dict(class_type="MiniMaxH3ImageToVideo", inputs=dict(length=107, first_frame=["1", 0])),
            "13": dict(class_type="BasicGuider", inputs=dict(conditioning=["9", 0])),
        }

    r = G.blender_anchors(graph(), [(24, "a"), (48, "b"), (72, "c"), (95, "d")])
    assert r["13"]["inputs"]["conditioning"] == ["77", 0] and r["77"]["inputs"]["positive"] == ["75", 0]
    assert r["71"]["inputs"]["positive"] == ["9", 0] and r["77"]["inputs"]["frame_idx"] == 95
    for anchors in ([], [(1, "a"), (1, "a")], [(107, "a")]):
        with pytest.raises(ValueError):
            G.blender_anchors(graph(), anchors)


def test_blender_guide_aspect_ratio():
    base = dict(preview=dict(width=544, height=960))
    for w, h in ((1920, 1080), (1080, 1920), (1024, 1024)):
        prof = S.blender_sizes(base, dict(width=w, height=h))["preview"]
        assert abs(prof["width"] / prof["height"] - w / h) < 0.02
        assert prof["width"] * prof["height"] <= 544 * 960
    assert base["preview"]["width"] == 544


def test_unpaired_take(cast_film):
    root, p = cast_film
    sh = p["shots"]["S01"]
    sh.update(kept=1, takes=[dict(n=1, sha256="test", provenance=dict(engine=B.ENGINE, opening=2, fps=24))])
    with pytest.raises(ValueError, match="matching"):
        S.blender_source(p, "S01", 1)
    sh["still"]["approved"] = 2
    assert S.blender_source(p, "S01", 1)["n"] == 1
