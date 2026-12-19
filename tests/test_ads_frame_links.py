import json
from pathlib import Path
import pytest
from ads import ideogram as ID, recipes, sizes, project, repair


def test_four_reference_frame_links_and_capacity():
    engine = json.loads((Path(__file__).parents[1] / "engines_image/ideogram_46_dev.json").read_text())
    engine["usable"] = True
    names = ["porch", "girl", "father", "umbrella"]
    plan = {"step": "frames", "inputs": names}
    assert recipes.pick_engine([engine], plan) == engine["id"]
    graph = ID.graph(ID.frame_instruction("Close view"), names, 12, "test", snapback=False)
    for i, name in enumerate(names):
        assert graph[f"img{i}"]["inputs"]["image"] == name
        assert graph["magic"]["inputs"][f"images.image{i+1}"] == [f"img{i}", 0]
        assert graph["ref"]["inputs"][f"images.image{i}"] == [f"rs{i}", 0]
    assert "snap" not in graph
    registry = {node["class_type"]: {} for node in graph.values()}
    assert not ID.graph_issues(graph, registry)
    registry["ReferenceMultiLatent"] = {"input": {"optional": {"images": ["grow", {"template": {"max": 3}}]}}}
    assert "received 4" in ID.graph_issues(graph, registry)[0]
    engine["max_refs"] = 3
    assert "needs 4" in recipes.unavailable_picture([engine], plan)


def test_scale_uses_confirmed_heights_and_excludes_props():
    p = project.new("scale")
    for key, name, cm in [("CH_GIRL", "Girl", 112), ("CH_FATHER", "Father", 172), ("OB_PROP", "Prop", 250)]:
        project.add_item(p, key, "object" if key.startswith("OB") else "person", name)
        sizes.set_size(p["library"][key], cm)
    assert "Girl is 65% of Father's standing height" in sizes.standing_scale(p, p["library"])
    assert not sizes.standing_scale(p, ["CH_GIRL", "OB_PROP"])
    from ads.compile import opening_continuity
    shot = {"first": list(p["library"]), "opens": "Father holds Prop in his left hand."}
    text = opening_continuity(p, shot, {"camera": "static"})
    assert "65%" in text and "left hand" in text and "stays locked" in text
    assert "stays locked" not in opening_continuity(p, shot, {"camera": "pan left"})


def test_textured_sheet_margins_do_not_shrink_the_character():
    from PIL import Image, ImageDraw
    from ads import blocking
    sheet = Image.new("RGB", (192, 336), "white")
    draw = ImageDraw.Draw(sheet)
    for y in range(sheet.height):
        shade = 160 + y // 6
        draw.line((0, y, 191, y), fill=(shade, shade, shade))
    draw.rectangle((50, 51, 142, 288), fill="navy")
    draw.rectangle((0, 0, 6, 6), fill="black")
    fig, _, mask = blocking._figure_mask(sheet)
    assert 235 <= fig.height <= 245
    assert mask.size == fig.size


def test_repair_checks_confirmation_before_touching_media():
    with pytest.raises(PermissionError):
        repair.generate(None, None, None, None, {})
