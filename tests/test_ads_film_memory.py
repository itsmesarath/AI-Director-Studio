import asyncio
import json
import pytest
from ads import film_memory as FM, conversation, project as P, still_review, shotwords, agent_work
from test_ads_scene_review import setup_review, vision
from test_ads_pipeline import fixture


def plan():
    p=P.new("film")
    P.add_scene(p,"1",title="Outside")
    P.add_scene(p,"2",title="Years later")
    for iid,name,kind in [("A","Ana","person"),("B","Lee","person"),("O","Red bag","object"),("H","Porch","place")]:
        p["library"][iid]=dict(id=iid,name=name,kind=kind,versions=[],approved=None)
    p["library"]["H"]["chosen"]=["Blue doorway on the left"]
    uses=[dict(item=k,role=x["kind"]) for k,x in p["library"].items()]
    for i in range(1,48):
        P.add_shot(p,f"S{i:02}",1 if i<=45 else 2,uses=uses,opens="Ana holds the red bag in her right hand.",
                   cuts=[dict(action="Ana walks.")])
    p["shots"]["S44"].update(title="Brass buckle",cuts=[dict(action="Lee takes the bag from Ana's right hand into his left hand.")])
    return p


def test_whole_film_retrieval_and_explicit_handoff(tmp_path):
    p=plan()
    r=conversation._facts(tmp_path,p,"What about the brass buckle?",{})
    assert r["film_memory"]["focus"]["id"]=="S44" and "S44" in r["staging"]
    assert "Ana (right hand) to Lee (left hand)" in r["film_memory"]["planned_transfers"][0]
    assert FM.evidence(r["film_memory"],"Who takes the bag?")==r["film_memory"]["planned_transfers"]
    row=FM.panel(p,"S01")["current"]
    assert row["props"][0]["transfers"][0]["id"]=="S44"
    assert "Ana holds" in row["props"][0]["grip"]
    assert "doorway" in row["places"][0]["landmarks"]
    assert len(row["cast"][0]["shots"])==47
    assert not FM._grip("Ana and Lee stand near the red bag.",["Lee","Ana"],"Red bag")


def test_carried_umbrella_keeps_physical_orientation_only_when_applicable():
    from ads.image_direction import carried_state
    note="Tips at the bottom above the handle"
    text=carried_state("Closed umbrella in his hand","Navy umbrella",note)
    assert "metal tip down" in text and "above" not in text
    assert carried_state("Closed umbrella in his hand, handle down","Navy umbrella",note)==note
    assert carried_state("Closed umbrella in his hand","Red bag",note)==note


def test_boundaries_and_stale_performance():
    p=plan()
    p["shots"]["S45"]["performance"]={"0":{"stamp":"stale","cue":{"actor":"A","expression":"panic"}}}
    r=FM.panel(p,"S45")["current"]
    assert [x["id"] for x in r["neighbors"]]==["S44"] and not r["emotion"]
    p["shots"]["S45"]["continuity_intent"]={"transition":"time jump"}
    assert [x["id"] for x in FM.context(p,"S44")["adjacent_only"]]==["S43"]
    assert FM.select(p,"What happens in shot 46?")[0]=="S46"
    assert not FM.shot(p,"S45")["neighbors"]


def test_scopes_clear_and_guard():
    p=plan()
    req=dict(id="S44",created=p["created"],rev=0)
    for scope in ("film","scene","shot"):
        FM.edit(p,dict(req,scope=scope,note=scope))
    assert set(FM.decisions(p,"S44"))=={"film","scene","shot"}
    assert set(FM.decisions(p,"S45"))=={"film","scene"}
    assert FM.decisions(p,"S46")==dict(film="film")
    FM.edit(p,dict(req,scope="shot",note=""))
    assert "shot" not in FM.decisions(p,"S44")
    with pytest.raises(P.Conflict):
        FM.edit(p,dict(req,scope="film",note="different",rev=1))
    for note in (None,False,"X"*241):
        with pytest.raises(ValueError):
            FM.edit(p,dict(req,scope="film",note=note))
    p["scenes"][0]["locked"]=True
    with pytest.raises(ValueError):
        FM.edit(p,dict(req,scope="scene",note="different"))


def test_decisions_reach_direction_correction_and_review(tmp_path):
    root,p,b=setup_review(tmp_path)
    note="Keep the cuff blue."
    FM.edit(p,dict(b,scope="shot",note=note))
    P.save(root,p)
    p=P.load(root,p["name"])
    context=still_review.context(p,"S01","local")
    assert context["key"]!=b["key"]
    def visual(system,user,schema,images):
        if "camera" not in schema["properties"]:
            assert json.loads(user)["filmmaker_decisions"]["shot"]==note
        return vision(system,user,schema,images)
    still_review.compare(root,p,context,visual)
    def infer(system,user,*args,**kw):
        assert json.loads(user)["planned_continuity"]["decisions"]["shot"]==note
        return dict(change="Keep it blue.",reference="",view=1)
    agent_work.feedback(root,p,"S01","still",1,"Cuff",infer,"local")
    _,user,_=shotwords.request(p,"S01",shotwords.present(p,"S01"),"","",step="direct")
    assert note in user and "PROJECT MEMORY" in user


def test_dialog_does_not_write_and_api_scopes_to_project(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    from ads import web_routes
    service,b=fixture(tmp_path)
    p=P.load(service.root,b["name"])
    answer=conversation.suggest(service.root,dict(b,message="Remember for S02: Keep his coat dry."),[],None,"local")
    assert answer["shot"]=="S02" and answer["scope"]=="shot" and answer["draft"]=="Keep his coat dry."
    assert p==P.load(service.root,b["name"])
    async def verify():
        routes=web.RouteTableDef()
        web_routes.attach(routes,dict(root=service.root,old_dir=service.root,resolve=lambda x:None,runner=service.runner))
        app=web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            path="/ads/api/director/film_memory"
            req=dict(b,id="S02",scope="shot",note=answer["draft"])
            assert (await cl.post(path,json=req)).status==200
            assert (await cl.post(path,json=req)).status==409
            params=dict(name=p["name"],created=p["created"],id="S02")
            r=await (await cl.get(path,params=params)).json()
            assert r["current"]["decisions"]=={"shot":answer["draft"]}
            assert (await cl.get(path,params=dict(params,created="old"))).status==409
    asyncio.run(verify())
    assert not service.runner.started
