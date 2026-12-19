"""Cinematic settings, Director commands and scene round trips."""
from copy import deepcopy
import json
import pytest
from ads import animcode as A, animcode_cinematic as C, animcode_director as D
from ads import conversation,project as P


def test_save_and_reopen(tmp_path):
    p=P.new("Light",aspect="16:9")
    P.save(tmp_path,p)
    doc=dict(title="Rain",fps=24,frames=48,aspect="16:9",size=1080,images=[],code="ctx.fillRect(0,0,W,H);")
    assert A.scene(tmp_path,p["name"],doc)==doc
    doc["cinematic"]=dict(look="moonlight",subject="orbit",roughness=60,surface="lake",camera=[key(12)])
    clean=A.scene(tmp_path,p["name"],doc)
    assert clean["cinematic"]=={**C.DEFAULT,**doc["cinematic"]}
    saved=A.store_scene(p,dict(created=p["created"]),clean)
    P.save(tmp_path,p)
    assert P.load(tmp_path,p["name"])["animcode"]["scenes"][saved["scene"]["id"]]["cinematic"]==clean["cinematic"]


@pytest.mark.parametrize("bad",[dict(wind=-.01),dict(wind=float("nan")),dict(wind=101),dict(wind=True),
                                dict(subject="arbitrary"),dict(look="wrong"),dict(shader="usercode"),[]])
def test_bad_options(bad):
    with pytest.raises(ValueError):
        C.settings(bad)


def test_values_and_offline_modes():
    p=P.new("Test")
    for option in C.RANGES:
        r=D.propose(p,"AnimCode cinematic "+option+" 91",None,"")
        assert r["op"]=="cinematic" and r["cinematic"][option]==91
    for name,options in C.CHOICES.items():
        for option in options:
            r=D.propose(p,"AnimCode apply cinematic engine "+option,None,"")
            assert r["cinematic"][name]==option
    assert D.propose(p,"AnimCode auto balance cinematic",None,"")["op"]=="cinematicTune"
    assert D.propose(p,"AnimCode disable cinematic engine",None,"")["op"]=="cinematicOff"
    with pytest.raises(ValueError):
        D.propose(p,"AnimCode cinematic haze 218",None,"")


def test_local_director_keeps_unrelated_properties(tmp_path):
    p=P.new("Film")
    P.save(tmp_path,p)
    ctx=dict(title="Portrait",layers=[dict(name="Butterfly")],cinematic=dict(scale=41))
    original=deepcopy(ctx)
    def infer(system,user,schema,**kw):
        assert json.loads(user)["layers"]==["Butterfly"]
        assert set(schema["required"])==set(C.DEFAULT)
        return dict(look="anime realistic",subject="tracked",lightX=78),{}
    msg=dict(name=p["name"],created=p["created"],rev=p["rev"],animcode=ctx,
             message="AnimCode direct cinematography for our actors in the afternoon rain.")
    proposal=conversation.suggest(tmp_path,msg,[],infer,"test")
    assert ctx==original
    assert proposal["tool"]=="animcode" and proposal["op"]=="cinematic"
    assert proposal["cinematic"]["scale"]==41 and proposal["cinematic"]["lightX"]==78
    assert P.load(tmp_path,p["name"])["rev"]==p["rev"]

def key(time, **patch):
    return {**dict(time=time,x=50,y=40,zoom=140,blur=35,target="frame"),**patch}


@pytest.mark.parametrize("bad",[[key(0),key(0)], [key(.0001),key(0)], [key(50,zoom=99)],
    [key(0,blur=True)],[key(-1)],[key(0,x=float("nan"))],[key(0,target="wall")],
    [key(0,shader="x")],[key(t) for t in range(17)],"raw",None])
def test_bad_keys(bad):
    with pytest.raises(ValueError):
        C.settings(dict(camera=bad))


def test_camera_commands():
    ctx=dict(cinematic=dict(look="neutral",camera=[key(80)]),layers=[dict(visible=True,kind="butterfly")])
    original=deepcopy(ctx)
    def ask(cmd):
        return D.propose(P.new("Test"),"AnimCode "+cmd,None,"",ctx)
    assert ask("open camera")["cameraPanel"]
    r=ask("set camera key at 40% x 35 y 52 zoom 150 blur 42 focus butterfly")
    assert ctx==original
    assert r["cinematic"]["look"]=="neutral"
    assert r["cinematic"]["camera"]==[key(40,x=35,y=52,zoom=150,blur=42,target="butterfly"),key(80)]
    assert ask("camera key 80 zoom 200")["cinematic"]["camera"]==[key(80,zoom=200)]
    for cmd in ["delete camera key at 80%","clear camera"]:
        assert "camera" not in ask(cmd)["cinematic"]
    for cmd in ["set camera key 40 focus hand Guest","delete camera key at 3","camera key 35 zoom 500"]:
        with pytest.raises(ValueError):
            ask(cmd)


def test_camera_uses_available_animated_targets():
    actor=dict(name="Child",pins=dict(left=[20,40],right=[30,44],tip=[40,50],elbow=[28,55],wrist=[33,51]))
    ctx=dict(code="private",layers=[dict(actors=[actor]),dict(kind="butterfly",visible=False)])
    def infer(prompt,request,schema,**kw):
        payload=json.loads(request)
        assert payload["targets"]=={"frame":[50,50],"face Child":[25,42],"hand Child":[40,50]}
        assert "private" not in request
        if "correction" not in payload:
            return dict(keys=[key(0),key(70,target="butterfly")])
        return dict(keys=[key(70,target="hand Child"),key(0,target="face Child")]),{}
    r=D.propose(P.new("Test"),"AnimCode direct camera toward the hand",infer,"model",ctx)
    assert r["cinematic"]["camera"]==[key(0,target="face Child"),key(70,target="hand Child")]
