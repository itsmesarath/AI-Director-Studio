"""Automatic shot composition through the same planner as the still card."""
import copy

from ads import blocking as BL
from ads import recipes as RC
from ads import shotruns as SR
from test_ads_blocking import _ready


def test_automatic_collage_matches_actual_files_and_never_mutates_read(tmp_path):
    root, p = _ready(tmp_path)
    before = copy.deepcopy(p)
    pl = SR._studio_plan(p, "S01", None, None, 4)
    assert pl["automatic"] and pl["collage"] and pl["blocking"]["frame"]
    files = BL.render(root, p["name"], p, "S01", pl, str(tmp_path))
    assert len(files) == RC.picture_count(pl)
    assert not SR._studio_plan(p, "S01", False, None, 4).get("blocking")
    assert not SR._studio_plan(p, "S02", None, None, 4).get("automatic")
    assert before == p


def test_manual_blocking_and_inserts_keep_their_own_framing(tmp_path):
    _, p = _ready(tmp_path)
    manual = BL.set_blocking(p, "S01", auto_it=True)
    manual["boxes"]["CH_MILI"]["x"] = 0.39
    pl = SR._studio_plan(p, "S01", None, None, 4)
    assert not pl.get("automatic") and pl["blocking"] == manual
    BL.set_blocking(p, "S01", None)
    sh = p["shots"]["S01"]
    sh["cuts"][0].update(size="CU", framing="CU", action="Mili's little hand touches the lantern")
    pl = SR._studio_plan(p, "S01", None, None, 4)
    assert "Only the described detail" in pl["prompt"]
    assert "head and shoulders" not in pl["prompt"] and not pl.get("collage")
    insert = SR._studio_plan(p, "S01", None, None, 4, engine="ideogram_46_dev")
    assert insert["insert"] and not insert["inputs"][0].get("detail") and "Mili's little hand" in insert["prompt"]
    sh["opens"] = "Mili's little right hand touches the lantern"
    insert = SR._studio_plan(p, "S01", None, None, 4, engine="ideogram_46_dev")
    assert insert["inputs"][0]["detail"]=="hands_right" and "Mili's little right hand" in insert["prompt"]
    assert SR._studio_plan(p, "S01", False, None, 4, engine="ideogram_46_dev")["inputs"]
    sh["opens"] = "Mili's yellow rain boots stand at the edge of a puddle"
    boots = SR._studio_plan(p, "S01", None, None, 4, engine="ideogram_46_dev")
    assert "being worn" in boots["prompt"]


def test_wide_collage_uses_wide_place_crop(tmp_path):
    _, p = _ready(tmp_path)
    p["aspect"] = "16:9"
    pl = SR._studio_plan(p, "S01", None, None, 4)
    assert pl.get("collage") and pl["width"] > pl["height"]
    assert "horizontal 16:9" in pl["prompt"]


def test_overhead_prop_and_composite_count(tmp_path):
    root, p = _ready(tmp_path)
    sh = p["shots"]["S01"]
    p["library"]["OB_LANTERN"]["name"] = "Blue umbrella"
    sh["cuts"][0].update(action="Mili walks under the blue umbrella and Tara hovers above")
    sh["uses"].append({"item": "OB_LEAF", "role": "object"})
    pl = SR._studio_plan(p, "S01", None, None, 4)
    assert len(pl["inputs"]) == 5
    assert "continuous shaft" in pl["prompt"]
    assert not next(i for i in pl["inputs"] if i["item"] == "OB_LANTERN").get("box")
    files = BL.render(root, p["name"], p, "S01", pl, str(tmp_path))
    assert len(files) == RC.picture_count(pl) == 4
    engine = dict(id="test", usable=True, steps=["frames"], max_refs=4)
    assert RC.pick_engine([engine], pl) == "test"
    p["library"]["OB_LANTERN"]["size_cm"] = 78
    pl = SR._studio_plan(p, "S01", None, None, 4)
    assert pl["blocking"]["overhead"]["OB_LANTERN"] == "CH_MILI"
    assert RC.picture_count(pl) == 3
