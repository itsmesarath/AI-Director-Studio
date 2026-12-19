"""AnimCode project isolation, encoded output, timeline and cancellation."""

import base64
import io
from pathlib import Path
import pytest
from PIL import Image
from ads import animcode as A, cut, links, project as P


def frame(width=1280, height=720, color="navy"):
    stream = io.BytesIO()
    Image.new("RGB", (width, height), color).save(stream, "PNG")
    return base64.b64encode(stream.getvalue()).decode()


@pytest.fixture
def film(tmp_path):
    p = P.new("Moon", aspect="16:9")
    P.add_scene(p, 1)
    P.add_shot(p, "S01", 1, title="Existing")
    P.save(tmp_path, p)
    studio = A.Studio(tmp_path)
    b = dict(name=p["name"], created=p["created"])

    def call(op, **data):
        return studio.request(dict(b, op=op, **data))

    doc = dict(
        code="circle(W*u,H/2,80,'red')", title="Moon", size=720, aspect="16:9", fps=24, frames=4, images=[]
    )
    yield call, studio, doc, p
    studio.stop()


def test_save_conflicts_and_assets(film, tmp_path):
    call, studio, doc, p = film
    image = call("image", image=frame(200, 100))["file"]
    doc["images"] = [dict(file=image, label="A")]
    row = call("save", doc=doc)["scene"]
    assert row["images"] == doc["images"] and row["version"] == 1
    with pytest.raises(P.Conflict):
        call("save", sceneId=row["id"], version=0, doc=doc)
    with pytest.raises(P.Conflict):
        studio.request(dict(name=p["name"], created="expired", op="save", doc=doc))
    for bad in (
        dict(fps=100),
        dict(aspect="wide"),
        dict(size=0),
        dict(frames=0),
        dict(frames=4321),
        dict(code=""),
    ):
        with pytest.raises(ValueError):
            call("save", doc={**doc, **bad})
    with pytest.raises((ValueError, FileNotFoundError)):
        call("save", doc=dict(doc, images=[dict(file="project.json", label="bad")]))
    saved = P.load(tmp_path, "Moon")
    assert saved["shots"] == p["shots"] and len(saved["animcode"]["scenes"]) == 1


@pytest.mark.skipif(not cut.find_ffmpeg(), reason="Local FFmpeg is required")
def test_export_and_append(film, tmp_path):
    call, studio, doc, p = film

    def load():
        return P.load(tmp_path, p["name"])

    row = call("save", doc=doc)["scene"]
    token = call("begin", sceneId=row["id"], version=1)["token"]
    call("batch", token=token, start=0, batch=[frame(color=c) for c in ("red", "blue", "teal", "black")])
    result = call("finish", token=token)["video"]
    assert result["source"] == row and result["frames"] == 4
    assert Path(tmp_path, p["name"], result["file"]).stat().st_size > 100
    assert load()["shots"] == p["shots"]
    with pytest.raises(P.Conflict):
        call("append", videoId=result["id"], rev=p["rev"])
    sid = call("append", videoId=result["id"], rev=load()["rev"])["shot"]
    final = load()
    assert sid == "S02" and final["shots"]["S01"] == p["shots"]["S01"]
    assert links.clip_state(final, sid)["state"] == "approved"
    assert final["shots"][sid]["takes"][0]["provenance"]["engine"] == "AnimCode"


@pytest.mark.skipif(not cut.find_ffmpeg(), reason="Local FFmpeg is required")
def test_bad_streams_and_cancel(film, tmp_path):
    call, studio, doc, p = film
    row = call("save", doc=doc)["scene"]
    for op, data in [
        ("batch", dict(start=1, batch=[frame()])),
        ("batch", dict(start=0, batch=[frame(8, 8)])),
        ("finish", {}),
    ]:
        token = call("begin", sceneId=row["id"], version=1)["token"]
        with pytest.raises(ValueError):
            call(op, token=token, **data)
        assert not studio.job
    token = call("begin", sceneId=row["id"], version=1)["token"]
    with pytest.raises(ValueError):
        call("cancel", token="bad-token")
    assert call("cancel", token=token)["cancelled"]
    assert not P.load(tmp_path, p["name"])["animcode"].get("exports")
