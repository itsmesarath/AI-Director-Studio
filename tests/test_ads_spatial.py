import copy
import pytest
from ads import spatial as SP, automatic_review as AR, blocking as BL, project as P, still_review as R
from test_ads_scene_review import setup_review


def sample(level=True):
    return dict(level=level,contact=[],subjects=[
        dict(id="child",kind="person",measurable=True,cm=110,axis="height",side="left",name="Girl",holder=None),
        dict(id="adult",kind="person",measurable=True,cm=170,axis="height",side="right",name="Father",holder=None),
        dict(id="prop",kind="object",measurable=True,cm=100,axis="width",side="",name="Umbrella",holder="adult")])


def test_equal_distance_and_perspective_are_distinct():
    marks={"child":[.1,.20,.25,.55],"adult":[.55,.05,.35,.85]}
    result=SP.measure(sample(),marks,"equal",.4,9/16)
    assert not result["findings"] and result["metrics"][0]["delta"]==0
    marks["child"]=[.1,.375,.25,.275]
    assert SP.measure(sample(),marks,"equal",.4,9/16)["findings"]
    assert not SP.measure(sample(),marks,"floor",.4,9/16)["findings"]
    assert not SP.measure(sample(),marks,"observe",.4,9/16)["metrics"]
    with pytest.raises(ValueError):
        SP.measure(sample(False),marks,"floor",.4,9/16)
    with pytest.raises(ValueError):
        SP.measure(sample(),marks,"floor",.62,9/16)


def test_props_use_pixel_aspect_and_folded_props_are_excluded():
    plan=sample()
    for aspect in [16/9,9/16,1]:
        marks={"adult":[.5,.1,.25,.85],"prop":[.09,.12,.5/aspect,.18]}
        result=SP.measure(plan,marks,"equal",.45,aspect)
        assert result["metrics"][0]["delta"]==0
    plan["subjects"][2]["measurable"]=False
    assert not SP.measure(plan,marks,"equal",.45,1)["metrics"]


def test_separated_outlines_side_and_contact():
    plan=sample()
    plan["contact"]=["child","adult"]
    marks={"child":[.7,.3,.2,.4],"adult":[.1,.1,.2,.7],"prop":[.6,0,.2,.15]}
    checks=SP.measure(plan,marks,"observe",.45,1)["findings"]
    assert len(checks)==4
    assert any("detached" in r["observation"] for r in checks)
    for extra in [{"missing":[.1,.1,.1,.1]},{"prop":[.9,.1,.2,.3]},{"child":[0,0,float("nan"),1]}]:
        with pytest.raises(ValueError):
            SP.measure(plan,extra,"observe",.45,1)


def test_confirmed_pair_reach_preserves_sides_and_height_ratio(tmp_path):
    root,p,b=setup_review(tmp_path)
    ids=["CH_MILI","CH_TARA"]
    for i,cm in zip(ids,[112,172]):
        p["library"][i].update(size_cm=cm,description="standing",descriptions={})
    sh=p["shots"]["S01"]
    sh["opens"]="Mili and Tara are hand in hand"
    initial={i:dict(x=x,y=.86,h=h) for i,x,h in zip(ids,[.27,.73],[.19,.3])}
    for aspect,ratio in [("16:9",16/9),("9:16",9/16)]:
        boxes=copy.deepcopy(initial)
        p["aspect"]=aspect
        SP.refine(p,sh,boxes,ids,"WS")
        a,c=boxes.values()
        assert a["x"]<c["x"] and (c["x"]-a["x"])*ratio<.154
        assert abs(a["h"]/c["h"]-112/172)<.001
    for words in ["Mili sits hand in hand with Tara","Mili and Tara walk separately"]:
        boxes=copy.deepcopy(initial)
        SP.refine(p,dict(sh,opens=words),boxes,ids,"WS")
        assert boxes==initial


def test_saved_blocking_and_sequence_resets(tmp_path):
    root,p,b=setup_review(tmp_path)
    sh=p["shots"]["S01"]
    sh["blocking"]=BL.auto(p,"S01")
    sh["sides"]={"CH_MILI":"left"}
    second=p["shots"]["S03"]
    second["sides"]={"CH_MILI":"right"}
    p["scenes"][0]["shots"]=["S01","S03"]
    old=copy.deepcopy(p)
    assert SP.plan(p,"S01")["guide"]=="Saved blocking"
    assert p==old
    assert any("screen left" in text for text in SP.plan(p,"S03")["notes"])
    second["continuity_intent"]={"transition":"time jump"}
    assert SP.preceding(p,"S03") is None


def test_suggestions_require_distinct_supported_boxes():
    people=["child","adult"]
    rows=[dict(label="person",source=s,score=.7,box=[x,.05,.2,.85]) for x in [.68,.05] for s in ["owl","grounding"]]
    result=SP.suggest(people,rows)
    assert result["child"][0]==.05
    assert not SP.suggest(people,rows[:-1])
    assert not SP.suggest(people,rows[:2]*2)
    assert not SP.suggest([],rows)
    rows[-1]["score"]=.01
    assert not SP.suggest(people,rows)


def test_camera_contact_and_open_diameter_in_engine_guidance(tmp_path):
    root,p,b=setup_review(tmp_path)
    sh=p["shots"]["S01"]
    p["library"]["OB_LANTERN"].update(name="Navy umbrella",size_cm=100)
    sh["opens"]="Mili and Tara are hand in hand with a closed umbrella in the foreground"
    sh["cuts"][0].update(size="WS",framing="WS, high angle",angle="high angle")
    words=SP.guidance(p,sh,BL.frame_items(p,"S01"))
    assert "diameter only" in words and "contact" in words and "foreshortening" in words
    assert "farther" in words and not SP.level(sh)
    assert next(r for r in SP.plan(p,"S01")["subjects"] if r["id"]=="OB_LANTERN")["axis"]=="folded"


def test_high_angle_and_seated_actors_have_no_automatic_scale_projection():
    plan=sample()
    plan["subjects"][0]["measurable"]=False
    assert SP.measure(plan,{"child":[.1,.2,.3,.2],"adult":[.6,.1,.2,.8]},"equal",.45,1)["metrics"]==[]
    assert SP.ordered_pair(dict(plan,size="WS"))==[]
    assert SP.ordered_pair(dict(sample(),size="CU"))==[]


def test_measurements_bound_to_exact_version_and_plan(tmp_path):
    root,p,b=setup_review(tmp_path)
    p["shots"]["S01"]["sides"]={"CH_MILI":"left"}
    P.save(root,p)
    p=P.load(root,p["name"])
    request=dict(b,sha=R.current(p,"S01")["sha256"],rev=p["rev"],mode="observe",horizon=.45,marks={"CH_MILI":[.6,.2,.3,.5]})
    auto=AR.Automatic(root,None,None,lambda:"local")
    assert SP.inspect(root,dict(request,action="check"))["findings"]
    assert not auto.before_clip(p,"S01")
    record=SP.inspect(root,dict(request,action="save"))
    assert auto.before_clip(p,"S01")
    assert SP.inspect(root,request)["saved"]==record
    assert p==P.load(root,p["name"])
    with pytest.raises(P.Conflict):
        SP.inspect(root,dict(request,action="clear",previous="stale"))
    with pytest.raises(P.Conflict):
        SP.inspect(root,dict(request,action="save",sha="wrong"))
    with pytest.raises(P.Conflict):
        SP.inspect(root,dict(request,action="clear",rev=-1))
    SP.inspect(root,dict(request,action="clear",previous=record["key"]))
    assert not auto.before_clip(p,"S01")
    SP.inspect(root,dict(request,action="save"))
    p["shots"]["S01"]["sides"]["CH_MILI"]="right"
    assert not auto.before_clip(p,"S01")
