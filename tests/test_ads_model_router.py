import asyncio
import pytest
from ads import model_router as M, local_ai as LA, providers as PV, web_routes
from test_ads_cloud import _cloud
from test_ads_pipeline import fixture
from cs_director import DirectorError


STATUS=dict(model=M.SMALL,available=list(LA.MODELS),adaptive=True)
FREE=dict(vram_free=14,ram_free=22)


def test_direct_navigation_requires_no_model(tmp_path):
    from ads import conversation
    service,b=fixture(tmp_path)
    a=conversation.suggest(service.root,dict(b,message="Open the Sound Studio for this film."),[],None,"local")
    assert a["tool"]=="open_tool" and a["panel"]=="Sound Studio" and not service.runner.started


@pytest.mark.parametrize("work,expected",[("vision",M.SMALL),("correction",M.SMALL),("quick",M.SMALL),
                                           ("planning",M.LARGE),("direction",M.LARGE),("reasoning",M.LARGE)])
def test_route(work,expected):
    assert M.route(STATUS,work,FREE)[0]==expected
    for memory in (None,dict(FREE,ram_free=5),dict(FREE,vram_free=3),dict(FREE,commit_free=1),dict(FREE,ram_free=18)):
        assert M.route(STATUS,work,memory)[0]==M.SMALL
    assert M.route(dict(STATUS,available=[M.SMALL]),work,FREE)[0]==M.SMALL
    assert M.route(dict(STATUS,adaptive=False,model=M.LARGE),work,None)[0]==M.LARGE


def test_task_selection():
    assert M.task(dict(message="Compare emotions across the scenes"))=="reasoning"
    assert M.task(dict(message="Compare",issue={}))=="correction"
    assert M.task(dict(message="Compare",inspect={}))=="vision"
    assert M.task(dict(message="How many clips?"))=="quick"


@pytest.mark.parametrize("reason",["timeout","offline","invalid","busy","yield"])
def test_fallback_only_for_a_failed_inference(monkeypatch,reason):
    monkeypatch.setattr(M,"_retry_after",0)
    calls=[]
    def call(m):
        calls.append(m)
        if m==M.LARGE:
            raise DirectorError(reason,"local failure")
        return "ok",dict(wall_s=2)
    def run(fresh=STATUS):
        return M.run(STATUS,"direction",call,lambda:fresh,DirectorError,FREE)
    with pytest.raises(DirectorError):
        run(dict(STATUS,adaptive=False))
    assert calls==[M.LARGE]
    calls.clear()
    if reason in ("busy","yield"):
        with pytest.raises(DirectorError):
            run()
        assert calls==[M.LARGE]
    else:
        _,stats=run()
        assert stats["model"]==M.SMALL and reason in stats["route"]["reason"]
        assert calls==[M.LARGE,M.SMALL]
        assert M.route(STATUS,"planning",FREE)[0]==M.SMALL


def test_settings_and_writer_provenance(tmp_path):
    cloud=_cloud(tmp_path)
    pref=dict(model=M.SMALL,fallback=False,adaptive=True)
    for bad in [dict(pref,adaptive=1),dict(pref,model=M.LARGE)]:
        with pytest.raises(ValueError):
            LA.configure(cloud,bad,lambda:STATUS)
    with pytest.raises(ValueError):
        LA.configure(cloud,pref,lambda:dict(available=[]))
    LA.configure(cloud,pref,lambda:STATUS)
    assert LA.preferences(cloud)==pref
    def infer(*args,**kw):
        assert kw["adaptive_task"]=="planning"
        return {"ok":True},dict(model=M.LARGE,route=dict(model=M.LARGE))
    writer=LA.Writer(cloud,infer)
    card=writer.card("s","u",30)
    assert card["model"]=="Adaptive Qwen" and card["cost"]==0
    writer.ask("plan the film","s","u",{},expect=PV.Cloud.shown(card))
    assert writer.last["model"]==M.LARGE and not writer.last["fallback"]
    LA.configure(cloud,dict(pref,adaptive=False),lambda:STATUS)
    with pytest.raises(PV.ProviderError):
        writer.ask("plan the film","s","u",{},expect=PV.Cloud.shown(card))


def test_route_report_through_conversation_and_settings(tmp_path,monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    manager,b=fixture(tmp_path)
    cloud=_cloud(tmp_path)
    monkeypatch.setattr(LA,"memory_snapshot",lambda:FREE)
    def infer(*args,**kw):
        assert kw["adaptive_task"]=="reasoning"
        return dict(action="answer",reply="Ready"),dict(route=dict(task="reasoning",model=M.LARGE,reason="Test"))
    async def verify():
        routes=web.RouteTableDef()
        web_routes.attach(routes,dict(root=manager.root,old_dir=manager.root,resolve=lambda _:None,
             cloud=cloud,runner=manager.runner,local_infer=infer,
             ai_status=lambda:dict(LA.preferences(cloud),available=list(LA.MODELS),installed=True)))
        app=web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            select=await cl.post("/ads/api/settings/local",json=dict(model=M.SMALL,adaptive=True,fallback=False))
            ai=(await select.json())["settings"]["local"]
            assert ai["planning_route"]["model"]==M.LARGE and ai["model"]==M.SMALL
            response=await cl.post("/ads/api/director/conversation",json=dict(b,message="Explain this story."))
            a=(await response.json())["proposal"]
            assert a["routes"][0]["model"]==M.LARGE and not manager.runner.started
    asyncio.run(verify())
