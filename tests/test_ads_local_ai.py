"""Exercise credit exhaustion with a fake cloud and a separate local inference function."""
import asyncio
import pytest
from ads import local_ai as LA, providers as PV, project as PR, web_routes
from test_ads_auto import answer, _talking_film, DA, STY, AP, Runner, _folder
from test_ads_cloud import KEY, Wire, _cloud


def local(system, user, schema, **options):
    assert isinstance(system, str) and options["expected_model"] in LA.MODELS
    return answer({"output_config":{"format":{"schema":schema}}, "messages":[{"content":user}]}), {}


def paid(tmp_path):
    wire = Wire(answer)
    cloud = _cloud(tmp_path, wire)
    cloud.connect("claude", KEY)
    cloud.choose("cloud", "claude", "claude-opus-5-5")
    return cloud, wire


def test_switch_mid_batch_saves_real_sources_and_charges_only_the_first_shot(tmp_path):
    root, _ = _talking_film(tmp_path)
    cloud, wire = paid(tmp_path)
    styles = STY.load(None, _folder(tmp_path))
    def after_first(body):
        wire.reply = 400, {"error":{"message":"Your credit balance is too low to access this API"}}
        return answer(body)
    wire.answer = after_first
    writer = LA.Writer(cloud, local)
    job = DA.DirectAll().start(root, "boat", Runner(str(tmp_path / "out")), writer,
                              lambda:styles, AP.skill_text(), wait=True)
    assert job["status"] == "done" and job["done"] == 3 and job["fallback_at"] == "S02", job
    assert len([r for r in wire.calls if r["method"] == "POST"]) == 2
    assert cloud.spend()["calls"] == 1 and job["cost"] > 0
    drafts = PR.load(root,"boat")["word_drafts"]
    assert drafts["S01"][0]["ai"] == "Claude Opus 5.5"
    for sid in ("S02","S03"):
        d = drafts[sid][0]
        assert d["ai"] == LA.MODELS[0] and d["cost"] == 0 and not d.get("read")
    assert cloud.active()["provider"] == "claude"


@pytest.mark.parametrize("status,message", [(401, "bad key"), (429, "rate limit exceeded"),
    (429, "You exceeded your current quota for requests per minute"), (503,"offline"), (403,"forbidden")])
def test_other_failures_never_switch(tmp_path, status, message):
    cloud, wire = paid(tmp_path)
    wire.reply = status, {"error":{"message":message}}
    writer = LA.Writer(cloud, lambda *a, **k: pytest.fail("unexpected local call"))
    with pytest.raises(PV.ProviderError):
        writer.ask("test", "rules", "hello", {})
    assert not writer.fallback


def test_local_preferences_quota_and_stale_price(tmp_path):
    cloud, wire = paid(tmp_path)
    with pytest.raises(ValueError):
        LA.configure(cloud,dict(model=LA.MODELS[1],fallback=True),lambda:{"available":[LA.MODELS[0]]})
    LA.configure(cloud,dict(model=LA.MODELS[1],fallback=False),lambda:{"available":LA.MODELS})
    wire.reply = 429, {"error":{"type":"insufficient_quota"}}
    with pytest.raises(PV.Exhausted):
        LA.Writer(cloud,local).ask("test","s","u",{})
    expect = PV.Cloud.shown(cloud.active())
    cloud.choose("local")
    writer = LA.Writer(cloud,local)
    assert writer.active()["model"] == LA.MODELS[1]
    with pytest.raises(PV.ProviderError):
        writer.ask("test","s","u",{},expect=expect)
    assert writer.ask("test","s","u",None)=={"ok":True}
    assert not cloud.spend()["calls"]


def test_local_confirmation_and_held_plan(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    root = str(tmp_path / "test")
    PR.save(root,PR.new("sample"))
    cloud = _cloud(tmp_path)
    async def verify():
        routes = web.RouteTableDef()
        web_routes.attach(routes,dict(root=root,old_dir=root,resolve=lambda _:None,cloud=cloud,
                                    runner=Runner(str(tmp_path / "out")),local_infer=local))
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            body = {"name":"sample","text":"EXT. FOREST - NIGHT. Kesari leaps."}
            card = await (await cl.post("/ads/api/story/ai_card",json=body)).json()
            assert card["card"]["cost"] == 0 and card["card"]["provider"] == "local"
            body["card"] = card["token"]
            result = await (await cl.post("/ads/api/story/propose_ai",json=body)).json()
            assert result["ai"]["provider"] == "local" and result["plan"]["scenes"], result
            assert "paid" not in result["words"]
            assert (await cl.post("/ads/api/story/propose_ai",json=body)).status != 200
            assert not PR.load(root,"sample")["shots"] and cloud.spend()["calls"] == 0
    asyncio.run(verify())
