import copy

import pytest

from ads import conversation,project as P,visual_development as D,recipes
from test_ads_pipeline import fixture
from test_ads_m5 import _take
from test_ads_guard_routes import _calls
from test_ads_development import writer,stamp


def test_camera_trim_grade_gain_and_sound(tmp_path):
    service,body=fixture(tmp_path)
    root=service.root
    p=P.load(root,body["name"])
    _take(root,p,"S01",tmp_path)
    P.save(root,p)
    before=copy.deepcopy(p)
    def ask(action,params):
        def infer(s,u,schema,**kw):
            if "action" in schema["properties"]:
                return dict(action=action,shot="S01")
            return params
        return conversation.suggest(root,dict(stamp(p),message="Edit S01"),[],infer,"local")["edit"]
    assert ask("camera_edit",dict(move="push",amount=6,dip="cut",span=8))["camera"]["amount"]==6
    assert ask("trim_clip",dict(start=12,end=100))=={"in":12,"out":100}
    assert ask("grade_clip",dict(look="silver",warmth=0,mix=62,ev=0,sat=0,contrast=6))["grade"]["mix"]==62
    assert ask("sound_cue",dict(preset="rain",tempo=80,seconds=4,offset=.5))["kind"]=="ambience"
    with pytest.raises(ValueError):ask("sound_cue",dict(preset="rain",tempo=80,seconds=6,offset=.5))
    with pytest.raises(ValueError):ask("camera_edit",dict(move="rotate",amount=6,dip="cut",span=8))
    with pytest.raises(ValueError):ask("trim_clip",dict(start=90,end=40))
    assert ask("clip_gain",dict(db=-5))["db"]==-5
    assert P.load(root,p["name"])==before
    request=("director/level",dict(stamp(p),id="S01",db=-5))
    done,stale=_calls(root,service.runner,tmp_path,[request,request])
    assert done[0]==200 and stale[0]==409,(done,stale)
    assert P.load(root,p["name"])["shots"]["S01"]["level_db"]==-5


def test_still_is_verified_before_sample(tmp_path):
    service,b=fixture(tmp_path)
    p=P.load(service.root,b["name"])
    d=D.propose(p,stamp(p),writer)
    assert d["hero"]["version"]==1
    assert D.preview_job(d,d["options"][0])["revision"]
    assert D._canvas(service.root,p,d,str(tmp_path))[0].endswith("canvas.png")
    p["shots"]["S01"]["still"]["versions"][0]["sha256"]="changed"
    with pytest.raises(ValueError):D._canvas(service.root,p,d,str(tmp_path))


def test_design_notes_do_not_cross_assets():
    p=P.new("test")
    d=D.propose(p,stamp(p),writer)
    D.apply(p,d,"A")
    for iid,item in p["library"].items():
        if item["kind"] in ("place","person"):
            prompt=recipes.plan(p,iid,"design")["prompt"]
            assert "Material treatment" in prompt
            assert ("Blue." in prompt)==(item["kind"]=="person")
