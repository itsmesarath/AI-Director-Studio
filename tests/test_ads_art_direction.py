import asyncio
import copy
import json

import pytest
from ads import art_direction as A, conversation, film_memory as FM, project as P, recipes, shotruns
from test_ads_desktop_refs import Local, with_still
from test_ads_film_memory import plan
from test_ads_pipeline import fixture


def request(p,**changes):
    card=A.panel(p)
    return dict(dict(name=p["name"],created=p["created"],rev=p["rev"],key=card["key"],board=card["board"],op="approve"),**changes)


def test_draft_review_approve_and_revoke():
    p=plan()
    b=request(p)
    b["board"]["intent"]="The child sees the sacrifice."
    A.edit(p,dict(b,op="draft"))
    assert not A.guidance(p,"S01") and A.panel(p)["status"]=="saved"
    A.edit(p,b)
    assert not A.panel(p)["has_draft"]
    assert FM.treatment(p,"S01")["art_intent"]==b["board"]["intent"]
    draft=copy.deepcopy(b)
    draft["board"]["intent"]="New idea"
    A.edit(p,dict(draft,op="draft"))
    assert A.panel(p)["board"]["intent"]=="New idea"
    assert A.approved(p)["intent"]!= "New idea"
    A.edit(p,dict(b,op="discard"))
    assert A.panel(p)["status"]=="approved"
    p["shots"]["S01"]["opens"]="Updated wording"
    assert A.approved(p)
    p["text"]["style"]="Changed medium"
    assert A.approved(p) is None and A.panel(p)["status"]=="changed"
    with pytest.raises(P.Conflict):
        A.edit(p,b)
    A.edit(p,request(p,op="clear"))
    assert not p.get("art_direction")


def test_generation_uses_real_references_and_keeps_actions_out_of_stills(tmp_path):
    root,p,v=with_still(tmp_path)
    card=A.panel(p)
    assert card["scenes"][0]["frames"][0]["file"]==v["file"]
    assert any(r["file"] for r in card["scenes"][0]["references"])
    b=request(p)
    b["board"]["scenes"][str(p["shots"]["S01"]["scene"])]=dict(lighting="Soft bounced daylight.",performance="Let go after the pause.")
    b["board"]["texture"]="Granular ink edges."
    b["board"]["motif"]="Echo a distant tower."
    A.edit(p,b)
    P.save(root,p)
    runner=Local(tmp_path)
    card=shotruns.still_dry_run(root,p["name"],runner,"S01")
    caption=card["plan"]["image_direction"]["caption"]
    assert "Soft bounced daylight" in caption and "Granular ink edges" in caption
    assert "Let go" not in caption and "distant tower" not in caption
    assert "Let go after the pause" in FM.direction(p,"S01")
    p["library"]["CH_MILI"]["description"]="A child in a yellow coat"
    design=recipes.plan(p,"CH_MILI","design",new_design=True)
    assert "Granular ink edges" in design["prompt"] and "bounced daylight" not in design["prompt"]
    p["shots"]["S01"].setdefault("prompter",{})["still"]={"accepted":{"prompt":"Manual"}}
    from ads import compile as CP
    assert "art_direction" not in CP.still_plan(p,"S01")


@pytest.mark.parametrize("bad",["palette","missing","extra","blank","length","invalid"])
def test_reject_incomplete_board_without_changing_film(bad):
    p=plan()
    b=request(p)
    x=b["board"]
    if bad=="palette":x["palette"]["shadow"]="pink"
    if bad=="missing":x["scenes"].pop("1")
    if bad=="extra":x["scenes"]["bogus"]={}
    if bad=="blank":x["motif"]="   "
    if bad=="length":x["texture"]="x"*181
    if bad=="invalid":x["composition"]=None
    with pytest.raises(ValueError):A.edit(p,b)
    assert "art_direction" not in p


def test_local_generation_batches_and_unapproved_appearances():
    p=plan()
    for i in range(3,14):
        P.add_scene(p,str(i),title="Stop "+str(i))
        P.add_shot(p,"T"+str(i),i,opens="A door opens",cuts=[dict(action="A pause")])
    before=copy.deepcopy(p)
    calls=[]
    def infer(system,user,schema,creative):
        data=json.loads(user)
        calls.append(data)
        assert creative and len(data["scenes"])<=10 and "media/" not in user
        out={} if len(calls)>1 else {**data["treatment"],"intent":"Shared shelter"}
        if len(calls)>1:assert data["treatment"]["intent"]=="Shared shelter"
        out["scenes"]={s["id"]:dict(lighting=A.LIGHTING[0],performance="Wait") for s in data["scenes"]}
        return out,{}
    answer=A.suggest(p,request(p),infer)
    assert len(calls)==2 and len(answer["scenes"])==13 and before==p
    assert all(not x["file"] for x in A.panel(p)["scenes"][0]["references"])
    with pytest.raises(ValueError):A.suggest(p,request(p),lambda *a,**kw:{})
    with pytest.raises(ValueError):A.suggest(p,request(p),None)


def test_ai_lighting_cannot_move_a_prop_between_shots():
    p=plan()
    b=request(p)
    b["board"]["scenes"]["1"]["lighting"]="Yellow boots in a puddle"
    with pytest.raises(ValueError,match="lighting"):
        A.suggest(p,b,lambda *a,**kw:b["board"])
    assert not A.approved(p)


def test_agent_and_routes_preserve_user_control(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    from ads import web_routes
    service,b=fixture(tmp_path)
    p=P.load(service.root,b["name"])
    req=request(p)
    for s in req["board"]["scenes"].values():
        s["lighting"]=A.LIGHTING[0]
    answer=conversation.suggest(service.root,dict(b,message="Create a mood board: focus on the mist"),[],None,"local")
    assert answer["tool"]=="art_direction" and answer["notes"]=="focus on the mist"
    async def verify():
        routes=web.RouteTableDef()
        web_routes.attach(routes,dict(root=service.root,old_dir=service.root,resolve=lambda x:None,runner=service.runner,
                                     local_infer=lambda *args,**kw:req["board"]))
        app=web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            path="/ads/api/director/art"
            response=await cl.get(path,params=dict(name=p["name"],created=p["created"]))
            assert (await response.json())["status"]=="draft"
            assert (await cl.post(path,json=dict(req,op="suggest"))).status==200
            assert p==P.load(service.root,p["name"])
            assert (await cl.post(path,json=req)).status==200
            assert (await cl.post(path,json=req)).status==409
            assert (await cl.get(path,params=dict(name=p["name"],created="old"))).status==409
    asyncio.run(verify())
    assert A.approved(P.load(service.root,p["name"])) and not service.runner.started
