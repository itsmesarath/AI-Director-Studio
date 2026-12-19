"""Visual review exercises real local extraction with simulated AI transports."""
import asyncio
import base64
import io
import json
import subprocess
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
import pytest

from ads import creative as C, visual as V, project as PR, cut as CUT, providers as PV, web_routes as WR
from test_ads_m5 import _film, _take


@pytest.fixture
def film(tmp_path):
    ff = CUT.find_ffmpeg()
    if not ff:
        pytest.skip("needs FFmpeg")
    root = str(tmp_path / "films")
    p = _film(root,tmp_path,joins=("cut","cut","cut"))
    for sid in ("S01","S02"):
        t = _take(root,p,sid,tmp_path,frames=24)
        path = Path(root,"joins",t["file"])
        subprocess.run([ff,"-nostdin","-v","error","-y","-f","lavfi","-i","color=black:s=96x64:r=24:d=1",
                        "-vf","drawbox=color=white:t=fill:enable='between(n,6,12)'","-c:v","libx264",str(path)],check=True)
    CUT.set_trim(p,"S02",6,20)
    PR.save(root,p)
    return root,p,dict(name="joins",start="S02",rev=p["rev"],visual=True,previous=True,reference="CH_KESARI")


def test_exact_trim_and_no_cross_scene_or_other_assets(film):
    root,p,b = film
    data,text,images = V.request(root,p,b)
    assert len(images) == 5
    assert [s.split("Frame ")[1] for s in data["images"][:4]] == ["23","6","12","19"]
    assert "media/" not in text and "screenplay" not in text
    values = [Image.open(io.BytesIO(base64.b64decode(x))).getpixel((256,256))[0] for x in images[:4]]
    assert max(values[0],values[3]) < 5 and min(values[1],values[2]) > 245
    for changes in (dict(start="S03"),dict(reference="PL_CAVE")):
        with pytest.raises(ValueError):
            V.request(root,p,dict(b,**changes))
    p["shots"]["S02"]["takes"][0]["file"] = "../outside.mp4"
    with pytest.raises(ValueError):
        V.request(root,p,b)


def test_preview_is_bound_to_images_and_revisions(film):
    root,p,b = film
    calls = []
    def local(system,user,schema,images):
        calls.append(images)
        return {"strategy":"Hold.", "shots":[{k:"S02" if k=="id" else "Match." for k in C.VISUAL_FIELDS}]}, {}
    async def go():
        routes = web.RouteTableDef()
        WR.attach(routes,dict(root=root,old_dir=root,resolve=lambda _:None,chat=local,visual_chat=local))
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as client:
            async def post(path,body,code=200):
                r = await client.post("/ads/api/creative/"+path,json=body)
                out = await r.json()
                assert r.status == code, out
                return out
            preview = await post("card",b)
            assert not calls and len(preview["images"])==5
            body = dict(b,card=preview["token"])
            await post("review",dict(body,previous=False),409)
            portrait = Path(root,"joins",p["library"]["CH_KESARI"]["versions"][0]["file"])
            before = portrait.read_bytes()
            Image.new("RGB",(32,32),"red").save(portrait)
            await post("review",body,409)
            assert not calls
            portrait.write_bytes(before)
            await post("review",body)
            await post("review",body,409)
            assert calls == [preview["images"]]
            assert PR.load(root,"joins")["rev"] == b["rev"]
            history = C.Reviews().read(root,"joins")
            assert history[0]["images"] == preview["labels"]
            assert preview["images"][0] not in json.dumps(history)
            PR.save(root,p)
            assert C.Reviews().status(root,"joins")["reviews"][0]["unchanged"] == []
    asyncio.run(go())


@pytest.mark.parametrize("provider",["claude","openai","gemini"])
def test_image_payload_and_spending(tmp_path,provider):
    from tools.ads_dev.serve import standin_http
    sent = []
    def http(method,url,headers,body,timeout):
        if method=="POST":
            if provider=="claude":
                sent.extend(part["source"]["data"] for part in body["messages"][0]["content"][1:])
            if provider=="openai":
                sent.extend(part["image_url"].split(",")[1] for part in body["input"][0]["content"][1:])
            if provider=="gemini":
                sent.extend(part["inlineData"]["data"] for part in body["contents"][0]["parts"][1:])
        return standin_http(method,url,headers,body,timeout)
    cloud = PV.Cloud(PV.MemoryKeys(),str(tmp_path/"settings.json"),str(tmp_path/"log.jsonl"),http=http)
    cloud.connect(provider,"dev-visual-director-standin-123456")
    model = cloud.models(provider)[0]["id"]
    cloud.choose("cloud",provider,model)
    images = [V._jpeg(Image.new("RGB",(20,20),c)) for c in ("red","blue")]
    out = cloud.ask("visual direction",V.SYSTEM,json.dumps({"target_ids":["S01"]}),
                    C.VISUAL_SCHEMA,2400,expect=(provider,model),images=images)
    assert sent == images and cloud.last["usage"]["in"] > 0
    assert C.validate(out,["S01"],visual=True)["shots"][0]["correction"]
