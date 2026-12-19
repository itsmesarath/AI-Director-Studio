"""Exercise the same local-only route used by Ask Director on real FFmpeg frames."""
import asyncio
import base64
import io
import json
from pathlib import Path

import pytest
from PIL import Image
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from ads import conversation as C, project as P, web_routes
from test_ads_visual import film


@pytest.fixture
def project(film):
    root, p, _ = film
    # The shared fixture replaces generated dummy files with a real black/white clip.
    for sid in ("S01", "S02"):
        t = p["shots"][sid]["takes"][0]
        t["sha256"] = P.sha256_file(Path(root, p["name"], t["file"]))
    P.save(root, p)
    return root, dict(name=p["name"], created=p["created"], rev=p["rev"], message="Compare the two views",
                      inspect=dict(source="clip", version=1, shot="S02", compare="shot:S01"))


def response():
    return dict(observation="The middle is white.", comparison="The last frame differs.",
                verdict="concern", repair="Keep the lighting constant.")


def test_real_trim_and_comparison_route(project):
    root, b = project
    before = P.load(root, b["name"])
    calls = []

    def infer(system, prompt, schema, **options):
        calls.append(options)
        assert "media/" not in prompt
        if len(options["images"]) == 1:
            return {"visible":"Black exit frame."}
        assert json.loads(prompt)["reference_observation"] == "Black exit frame."
        assert json.loads(prompt)["images"][-1]["role"] == "comparison"
        return response(), {}

    async def run():
        routes = web.RouteTableDef()
        web_routes.attach(routes, dict(root=root, old_dir=root, resolve=lambda t: None, local_infer=infer))
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            r = await cl.post("/ads/api/director/conversation", json=b)
            data = await r.json()
            assert r.status == 200, data
            return data["proposal"]
    result = asyncio.run(run())
    assert result["images"] == calls[1]["images"]
    assert calls[0]["images"] == result["images"][-1:]
    assert result["reference_note"] == "Black exit frame."
    assert [s.split("Frame ")[1] for s in result["labels"]] == ["6", "12", "19", "23"]
    colors = [Image.open(io.BytesIO(base64.b64decode(j))).getpixel((384, 384))[0] for j in result["images"]]
    assert min(colors[:2]) > 245 and max(colors[2:]) < 5
    assert result["repair"] and result["reference"] is None
    assert P.load(root, b["name"]) == before


def test_still_library_and_occlusion(project):
    root, b = project
    b.update(message="Are the hands right?", inspect=dict(source="still", version=1, shot="S02", compare="item:CH_KESARI"))

    def local(system, prompt, schema, **kw):
        if len(kw["images"]) == 1:
            return {"visible":"A design."}
        assert "scripted_motion" not in json.loads(prompt)
        assert "thumb" in system and len(kw["images"]) == 2
        return dict(response(), verdict="consistent")
    r = C.suggest(root, b, [], local, "local")
    assert r["verdict"] == "uncertain" and r["hands"] and r["repair"] == ""
    assert r["reference"] == "CH_KESARI"


def test_observation_alone_cannot_propose_a_repair(project):
    root,b=project
    b["inspect"].update(frame=12,compare="")
    result=C.suggest(root,b,[],lambda *a,**kw:dict(response(),comparison=" "),"local")
    assert result["verdict"]=="uncertain" and not result["repair"]
    assert "middle is white" in result["reply"] and "Observation only" in result["reply"]
    b["message"]="Only describe what is visibly in this crop."
    result=C.suggest(root,b,[],lambda *a,**kw:response(),"local")
    assert result["verdict"]=="uncertain" and not result["repair"]
    with pytest.raises(ValueError,match="too little evidence"):
        C.suggest(root,b,[],lambda *a,**kw:dict(response(),observation=""),"local")


def test_single_frame_and_late_result(project):
    root, b = project
    b["inspect"].update(frame=12, compare="")
    r = C.suggest(root, b, [], lambda *a, **k: response(), "local")
    assert len(r["images"]) == 1 and r["labels"][0].endswith("Frame 12")
    def edit(*a, **kw):
        P.save(root, P.load(root, b["name"]))
        return response()
    with pytest.raises(P.Conflict):
        C.suggest(root, b, [], edit, "local")


def test_reject_stale_invalid_and_tampered_sources_before_inference(project):
    root, b = project
    def forbidden(*a, **kw):
        pytest.fail("No model call for invalid media")
    for options in [dict(frame=5),dict(frame=20),dict(frame=True),dict(version=99),
                    dict(shot="S99"),dict(source="file"),dict(compare="shot:S02"),
                    dict(compare="item:../../a"),dict(source="still",version=99)]:
        with pytest.raises((ValueError, P.Conflict)):
            C.suggest(root, dict(b, inspect=dict(b["inspect"], **options)), [], forbidden, "local")
    p = P.load(root, b["name"])
    Path(root, b["name"], p["shots"]["S02"]["takes"][0]["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="missing or changed"):
        C.suggest(root, b, [], forbidden, "local")
