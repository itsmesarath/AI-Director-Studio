import asyncio
import json
import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from ads import conversation as C, project as P, web_routes
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer


@pytest.fixture
def film(tmp_path):
    root = str(tmp_path / "films")
    P.save(root, P.new("rain"))
    p = P.load(root, "rain")
    return root, dict(name="rain", created=p["created"], rev=p["rev"], message="Make a rainy film.")


def test_local_route_does_not_save_or_call_cloud(film):
    root, b = film
    before = P.load(root, "rain")
    calls = []

    def infer(system, prompt, schema, **options):
        calls.append((json.loads(prompt), options))
        assert "produce" not in schema["properties"]["action"]["enum"]
        return dict(reply="A proposal", action="brief", style="watercolour_storybook",
                    director=True, brief="Three minutes of rain.", path="ignore"), {}

    async def run():
        routes = web.RouteTableDef()
        web_routes.attach(routes, dict(root=root, old_dir=root, resolve=lambda t: None, local_infer=infer))
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            route = "/ads/api/director/conversation"
            r = await cl.post(route, json=dict(b, history=[{"message":"Rain", "reply":"Yes"}], brief="Old draft"))
            proposal = (await r.json())["proposal"]
            assert proposal["director"] and proposal["style_name"] and "path" not in proposal
            assert (await cl.post(route, json=dict(b, rev=-1))).status == 409
            assert (await cl.post(route, json=dict(b, message=" "))).status == 400
    asyncio.run(run())
    assert len(calls) == 1
    assert calls[0][0]["prior_brief"] == "Old draft"
    assert calls[0][0]["conversation"][0]["user"] == "Rain"
    assert calls[0][1]["expected_model"]
    assert P.load(root, "rain") == before


@pytest.mark.parametrize("reply", [None, dict(reply="Done", action="delete"), dict(reply="x", action="brief", brief="")])
def test_bad_proposals(film, reply):
    root, b = film
    with pytest.raises(ValueError):
        C.suggest(root, b, [], lambda *a, **k: reply, "qwen")


def test_revision_changes_while_waiting(film):
    root, b = film

    def change(*a, **k):
        p = P.load(root, "rain")
        p["title"] = "Dawn"
        P.save(root, p)
        return dict(action="answer", reply="Hi")
    with pytest.raises(P.Conflict):
        C.suggest(root, b, [], change, "qwen")


def test_unknown_style_and_unavailable_model(film):
    root, b = film
    with pytest.raises(ValueError, match="Ollama"):
        C.suggest(root, b, [], None, "qwen")
    result = C.suggest(root, b, [], lambda *a, **k: dict(action="brief", style="../", brief="Rain", reply="New style", director="true"), "qwen")
    assert result["style"] == "" and not result["director"]
