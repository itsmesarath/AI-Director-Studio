"""AI Director Studio: blocking. A still is shown to the engine, not only described: the frame is a crop of the place's
own picture, and each character and thing is a picture that shows it where it stands and at the size it has."""
import asyncio
import os

import pytest
from PIL import Image

from ads import blocking as BL
from ads import compile as CP
from ads import picsize as PS
from ads import project as PR
from ads import shotruns as SR
from test_ads_m4 import Runner
from test_ads_sizes import _film

GREY = (128, 128, 128)


def _sheet(path, colour, box, size=(768, 1344)):
    """A reference picture: one plain figure on plain grey."""
    im = Image.new("RGB", size, GREY)
    im.paste(Image.new("RGB", (box[2] - box[0], box[3] - box[1]), colour), (box[0], box[1]))
    im.save(path)
    return str(path)


def _figure_box(path):
    from PIL import ImageChops
    im = Image.open(path).convert("RGB")
    return im.size, ImageChops.difference(im, Image.new("RGB", im.size, im.getpixel((2, 2)))).convert("L").point(lambda v: 255 if v > 22 else 0).getbbox()


def _ready(tmp_path):
    root, p = _film(tmp_path)
    for iid, colour, box in (("CH_MILI", (230, 180, 20), (284, 200, 484, 1200)), ("CH_TARA", (240, 160, 40), (234, 572, 534, 772)), ("OB_LANTERN", (240, 235, 210), (312, 312, 712, 712))):
        size = (1024, 1024) if iid.startswith("OB_") else (768, 1344)
        PR.add_version(root, p, iid, _sheet(tmp_path / f"{iid}_fig.png", colour, box, size), source="upload")
        PR.approve(p, iid, 2)
    return root, p


def test_a_blocking_is_proposed_from_the_first_cuts_size_and_words(tmp_path):
    root, p = _ready(tmp_path)
    b = BL.auto(p, "S01")  # a wide shot: "Mili stands on the left holding the paper lantern and Tara hovers on the right"
    assert b["size"] == "WS" and b["frame"] == [0.0, 0.0, 1.0, 1.0] and list(b["boxes"]) == ["CH_MILI", "CH_TARA", "OB_LANTERN"]
    mili, tara, lantern = b["boxes"]["CH_MILI"], b["boxes"]["CH_TARA"], b["boxes"]["OB_LANTERN"]
    # sizes are arithmetic: a standing person takes three tenths of a wide frame's height, and everything else follows from the centimetres
    assert mili == {"x": 0.27, "y": 0.86, "h": 0.3, "guess": False} and tara["h"] == round(1.5 * 0.3 / 115, 4) and lantern["h"] == round(20 * 0.3 / 115, 4)
    assert tara["x"] == 0.73 and mili["y"] - mili["h"] < tara["y"] < mili["y"] - 0.5 * mili["h"]  # in the air, near her eye level
    assert 0.27 < lantern["x"] < 0.45 and mili["y"] - mili["h"] < lantern["y"] < mili["y"]  # in her hand: beside her, between head and feet
    # a thing alone in an extreme close-up fills the frame, and has no place picture behind it
    leaf = BL.auto(p, "S02")
    assert leaf["frame"] is None and leaf["boxes"] == {"OB_LEAF": {"x": 0.5, "y": round(0.58 + 0.7312 / 2, 3), "h": round(1.3 * 9 / 16, 4), "guess": False}}
    # a medium shot is a crop of the place, and the person is taller than the frame: the frame cuts them at the waist
    p["shots"]["S01"]["cuts"][0].update(size="MS", framing="MS")
    ms = BL.auto(p, "S01")
    assert ms["frame"] == [0.25, 0.46, 0.5, 0.5] and ms["boxes"]["CH_MILI"]["h"] == 1.6 and ms["boxes"]["CH_MILI"]["y"] == 1.66
    # a close-up of a thing someone holds is framed on the thing; the person is beside and above it, mostly outside the frame
    p["shots"]["S01"]["cuts"][0].update(size="CU", framing="CU", subject="", action="The paper lantern sways in Mili's hand")
    p["shots"]["S01"]["first"] = ["CH_MILI", "OB_LANTERN"]
    cu = BL.auto(p, "S01")
    assert cu["frame"] is None and cu["boxes"]["OB_LANTERN"] == {"x": 0.5, "y": round(0.5 + 0.3938 / 2, 3), "h": round(0.7 * 9 / 16, 4), "guess": False}
    assert cu["boxes"]["CH_MILI"]["h"] == pytest.approx(115 / 20 * 0.39375, abs=0.001) and cu["boxes"]["CH_MILI"]["x"] == 0.82 and cu["boxes"]["CH_MILI"]["y"] > 1.2
    # a close-up of feet keeps the feet in the frame, not the head
    p["shots"]["S01"]["cuts"][0].update(size="ECU", framing="ECU", subject="Mili", action="Mili's bare left foot with its anklet steps down onto the leaves")
    p["shots"]["S01"]["first"] = ["CH_MILI"]
    assert BL.auto(p, "S01")["boxes"]["CH_MILI"] == {"x": 0.5, "y": 0.9, "h": 7.0, "guess": False}
    # a small creature beside a bigger thing sits at its lower edge
    p["shots"]["S02"]["uses"].append({"item": "CH_TARA", "role": "person"})
    p["shots"]["S02"]["cuts"][0].update(size="CU", framing="CU", action="Tara peeks out from under the edge of the peepal leaf")
    under = BL.auto(p, "S02")["boxes"]
    assert under["OB_LEAF"]["x"] == under["CH_TARA"]["x"] == 0.5 and under["OB_LEAF"]["h"] == round(0.7 * 9 / 16, 4) and under["CH_TARA"]["h"] == pytest.approx(under["OB_LEAF"]["h"] * 1.5 / 14, abs=0.0002) and under["CH_TARA"]["y"] > under["OB_LEAF"]["y"]
    p["shots"]["S02"]["uses"].pop()
    p["shots"]["S02"]["cuts"][0].update(size="ECU", framing="ECU", action="In the centre, the peepal leaf lies on the copper leaves")
    p["shots"]["S01"]["cuts"][0].update(size="WS", framing="WS", subject="Mili", action="Mili stands on the left holding the paper lantern and Tara hovers on the right")
    # "her left foot" is not the left of the frame, and a foot named in a wider shot does not drop the head out of it
    p["shots"]["S01"]["cuts"][0].update(size="MS", framing="MS", action="Mili takes one step and her left foot catches on a root")
    assert BL.auto(p, "S01")["boxes"]["CH_MILI"] == {"x": 0.5, "y": 1.66, "h": 1.6, "guess": False}
    # a creature that flies low is near the ground where the words put it, not at eye level
    p["shots"]["S01"]["first"] = ["CH_MILI", "CH_TARA"]
    p["shots"]["S01"]["cuts"][0].update(size="WS", framing="WS", action="Tara flies low over the leaves in the right foreground and Mili follows in the middle ground")
    low = BL.auto(p, "S01")["boxes"]
    assert low["CH_TARA"]["x"] == 0.73 and low["CH_TARA"]["y"] == 0.89 and low["CH_MILI"]["y"] == 0.74
    p["shots"]["S01"]["first"] = ["CH_MILI"]
    p["shots"]["S01"]["cuts"][0].update(size="WS", framing="WS", subject="Mili", action="Mili stands on the left holding the paper lantern and Tara hovers on the right")
    # a size the Studio only guessed is marked; who comes in later has no box
    del p["library"]["OB_LANTERN"]["size_cm"]
    p["shots"]["S01"]["first"] = ["CH_MILI", "OB_LANTERN"]
    g = BL.auto(p, "S01")
    assert list(g["boxes"]) == ["CH_MILI", "OB_LANTERN"] and g["boxes"]["OB_LANTERN"]["guess"] is True and g["boxes"]["CH_MILI"]["guess"] is False


def test_a_blocking_is_kept_checked_and_removed(tmp_path):
    root, p = _ready(tmp_path)
    assert BL.set_blocking(p, "S01", auto_it=True) == BL.auto(p, "S01") == p["shots"]["S01"]["blocking"]
    mine = {"size": "WS", "frame": [0.9, 0.3, 0.5, 0.2], "boxes": {"CH_MILI": {"x": 0.4, "y": 0.9, "h": 0.25}, "CH_AMMA": {"x": 0.5, "y": 0.9, "h": 0.3}, "OB_LANTERN": {"x": "0.5", "y": 0.7, "h": 0.05, "guess": True}}}
    kept = BL.set_blocking(p, "S01", mine)
    # the frame stays inside the place's picture and keeps the film's shape; someone who is not in the shot has no box
    assert kept["frame"] == [0.5, 0.3, 0.5, 0.5] and list(kept["boxes"]) == ["CH_MILI", "OB_LANTERN"] and kept["boxes"]["OB_LANTERN"] == {"x": 0.5, "y": 0.7, "h": 0.05, "guess": True}
    for bad, why in (({"frame": [0, 0, 0.01, 1], "boxes": {}}, "The frame's width has to be between 10 and 100 per cent."), ({"frame": [0, 0], "boxes": {}}, "The frame is four numbers"),
                     ({"frame": None, "boxes": {"CH_MILI": {"x": 0.5, "y": 0.9, "h": "tall"}}}, "Mili's height has to be a number."), ("no", "A blocking is the frame")):
        with pytest.raises(ValueError, match=why):
            BL.set_blocking(p, "S01", bad)
    assert BL.set_blocking(p, "S01") is None and "blocking" not in p["shots"]["S01"]
    assert PS.size(p, "still") == (1536, 2688)  # a still is made at the film's full size
    p["settings"]["picture_size"] = "draft"
    assert PS.size(p, "still") == (768, 1344)


def test_a_blocked_still_shows_the_engine_where_everyone_is_and_how_big(tmp_path):
    root, p = _ready(tmp_path)
    plain = CP.still_plan(p, "S01")
    assert "blocking" not in plain and "Picture 1 is the place, fully preserved: keep its layout, materials and light exactly." in plain["prompt"]  # a shot without a blocking is described, as before
    BL.set_blocking(p, "S01", auto_it=True)
    pl = CP.still_plan(p, "S01")
    assert [i["item"] for i in pl["inputs"]] == ["PL_HOLLOW_NIGHT", "CH_MILI", "CH_TARA", "OB_LANTERN"] and pl["inputs"][0]["crop"] == [0.0, 0.0, 1.0, 1.0] and pl["inputs"][1]["box"] == {"x": 0.27, "y": 0.86, "h": 0.3}
    assert pl["label"] == "The shot's still, blocked" and pl["blocking"] == p["shots"]["S01"]["blocking"] and (pl["width"], pl["height"]) == (1536, 2688)
    assert pl["prompt"].startswith("One film frame, vertical 9:16. Picture 1 is the place as this shot frames it, fully preserved: keep its layout, materials and light exactly. "
                                   "Picture 2 shows Mili exactly where Mili is in the frame and at the size Mili has in it: keep Mili at that place and that size, in the pose of this shot. "
                                   "Mili is fully preserved: keep the face, proportions and costume exactly. Only the plain background of that picture is replaced.")
    # a firefly in a wide shot would be a few pixels: it is shown at the smallest size a picture can carry, and the run card says so
    assert "Tara is very small in this frame, on the right of the frame." in pl["prompt"] and len(pl["warnings"]) == 1 and pl["warnings"][0].startswith("Tara would be only a few pixels high in this frame")
    assert BL.where({"x": 0.2, "y": 0.95, "h": 0.1}) == "in the lower left of the frame" and BL.where({"x": 0.5, "y": 0.3, "h": 0.1}) == "in the upper middle of the frame" and BL.where({"x": 0.5, "y": 0.6, "h": 0.1}) == "in the middle of the frame"
    assert "Picture 4 shows the paper lantern exactly where it is in the frame and at the size it has in it" in pl["prompt"] and "True sizes, kept beside each other: Mili is about 115 cm tall." in pl["prompt"]
    assert "The frame is a wide shot of Mili. Mili stands on the left holding the paper lantern" in pl["prompt"] and "Mili is clearly in the frame." in pl["prompt"] and "Tara is about 1.5 cm long" in pl["prompt"]
    # the pictures the engine gets: the place's crop at the frame's size, then each figure on a plain canvas, at its box
    out = tmp_path / "work"
    out.mkdir()
    files = BL.render(root, "light", p, "S01", pl, str(out))
    assert len(files) == 4 and all(Image.open(f).size == (1536, 2688) for f in files)
    (_, mili), (_, tara), (_, lantern) = _figure_box(files[1]), _figure_box(files[2]), _figure_box(files[3])
    assert abs((mili[3] - mili[1]) - 0.3 * 2688) <= 3 and abs(mili[3] - 0.86 * 2688) <= 3 and abs((mili[0] + mili[2]) / 2 - 0.27 * 1536) <= 3  # her height, her feet, her place across
    assert abs((lantern[3] - lantern[1]) - 20 * 0.3 / 115 * 2688) <= 3 and abs((tara[3] - tara[1]) - 0.035 * 2688) <= 3  # a lantern the size of her head; a firefly at the smallest size
    assert (lantern[3] - lantern[1]) / (mili[3] - mili[1]) == pytest.approx(20 / 115, abs=0.01)
    # a close frame has no place picture: the place and its light are in words, and the leaf fills the frame
    BL.set_blocking(p, "S02", auto_it=True)
    close = CP.still_plan(p, "S02")
    assert [i["item"] for i in close["inputs"]] == ["OB_LEAF"] and "The ground, and what is behind out of focus, belong to this place: An old forest floor under a banyan tree. Blue-grey moonlight." in close["prompt"]
    # a medium shot: the place is cropped and enlarged, and the frame cuts the figure off
    p["shots"]["S01"]["cuts"][0].update(size="MS", framing="MS")
    BL.set_blocking(p, "S01", auto_it=True)
    p["settings"]["picture_size"] = "draft"  # a film set to drafts: the canvases are the draft size too
    ms = CP.still_plan(p, "S01")
    assert ms["inputs"][0]["crop"] == [0.25, 0.46, 0.5, 0.5] and (ms["width"], ms["height"]) == (768, 1344)
    big = BL.render(root, "light", p, "S01", ms, str(out))
    size, fig = _figure_box(big[1])
    assert size == (768, 1344) and fig[3] == 1344 and fig[1] == pytest.approx(0.06 * 1344, abs=3)  # her head near the top, the rest below the frame's lower edge
    assert os.path.exists(BL.preview(root, "light", p, "S01", ms, str(out / "preview.png"))) and Image.open(out / "preview.png").size == (432, 768)
    # a picture that is not approved is asked for by name; an empty blocking says so
    p["library"]["CH_MILI"]["approved"] = None
    with pytest.raises(ValueError, match="Mili has no approved picture"):
        CP.still_plan(p, "S01")
    p["library"]["CH_MILI"]["approved"] = 2
    p["shots"]["S02"]["blocking"] = {"size": "ECU", "frame": None, "boxes": {}}
    with pytest.raises(ValueError, match="blocking has nothing in it"):
        CP.still_plan(p, "S02")


def test_the_run_is_given_the_blocked_pictures_and_the_routes_keep_a_blocking(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    root, p = _ready(tmp_path)
    PR.save(root, p)
    runner = Runner(str(tmp_path / "out"))

    async def go():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": root, "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "runner": runner})
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            post = lambda path, body: cl.post("/ads/api/" + path, json=dict(body, name="light"))
            j = await (await post("shot/blocking", {"id": "S01", "auto": True})).json()
            assert j["ok"], j
            assert j["blocking"]["boxes"]["CH_MILI"]["h"] == 0.3
            j["blocking"]["boxes"]["CH_MILI"]["x"] = 0.6
            j = await (await post("shot/blocking", {"id": "S01", "blocking": j["blocking"]})).json()
            assert j["blocking"]["boxes"]["CH_MILI"]["x"] == 0.6 and PR.load(root, "light")["shots"]["S01"]["blocking"]["boxes"]["CH_MILI"]["x"] == 0.6
            pic = await cl.get("/ads/api/shot/blocking_preview?name=light&id=S01")
            assert pic.status == 200 and pic.headers["Content-Type"] == "image/png" and len(await pic.read()) > 500
            plan = await (await cl.get("/ads/api/shot/still_plan?name=light&id=S01")).json()
            assert plan["plan"]["label"] == "The shot's still, blocked" and plan["plan"]["inputs"][1]["box"]["x"] == 0.6
            assert (await (await cl.get("/ads/api/shot/still_plan?name=light&id=S01")).json())["plan"]["width"] == 1536
            assert (await (await post("project/picture_size", {"size": "draft"})).json())["picture_size"] == "draft"
            assert (await (await cl.get("/ads/api/shot/still_plan?name=light&id=S01")).json())["plan"]["width"] == 768
            assert (await (await post("project/picture_size", {"size": "full"})).json())["picture_size"] == "full"
            assert runner.started == 0  # nothing so far made a picture
            run = await (await post("shot/still_run", {"id": "S01", "confirm": "GENERATE"})).json()
            assert run["ok"] and runner.started == 1
            imgs = runner.jobs["p1"]["images"]
            assert len(imgs) == 4 and all(os.path.basename(f).startswith("block_S01_") and Image.open(f).size == (1536, 2688) for f in imgs)
            j = await (await post("shot/blocking", {"id": "S01"})).json()
            assert j["blocking"] is None and "blocking" not in PR.load(root, "light")["shots"]["S01"]
    asyncio.run(go())
