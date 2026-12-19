import pytest
from ads import geometry as G, cross_shot as X, local_ai as LA, model_center, model_router
from test_ads_cross_shot import png


def stamp(kind="feet",opening=""):
    return dict(geometry=dict(kind=kind,opening=opening,action=""),current={},
                query="yellow boots" if kind=="feet" else "shirt")


def pair_report():
    left=png([(6,6),(40,6),(40,150),(6,150)])
    right=png([(54,6),(90,6),(90,150),(54,150)])
    regions=[dict(crop=[x,0,x+40,160],box=[x/100,.1,.36,.75],score=.8,mask=m)
             for x,m in [(5,left),(55,right)]]
    return dict(regions=[regions[::-1],regions],candidates=[
        dict(i=i,j=j,links=[[.1,.2,.3,.4,.8]]*10,similarity=.80+i*.01+j*.01,support=.8,
             coverage=r["mask"],verified=r["mask"]) for i in [0,1] for j,r in enumerate(regions)])


def test_front_back_foot_correspondence_and_opposite_lock():
    report=pair_report()
    settings=G.options(dict(earlier="front",target="back",side="left"))
    src,dst,best,geo=X.select(stamp(),settings,report)
    assert src["crop"][0]==55 and geo["parts"][0]["target"]=="left"
    assert X.bitmap(dst["mask"]).getpixel((15,50))==255
    assert X.bitmap(dst["mask"]).getpixel((68,50))==0
    src,dst,best,geo=X.select(stamp(),dict(settings,side=""),report)
    assert len(best["links"])==20 and src["crop"]==[5,0,95,160]
    assert [r["j"] for r in geo["parts"]]==[0,1]
    assert X.bitmap(dst["mask"]).getpixel((47,50))==0


def test_reject_weak_overlap_and_unconfirmed_feet():
    report=pair_report()
    settings=G.options(dict(earlier="front",target="front",side="left"))
    for bad in [None,dict(target="profile"),dict(side="screen left"),dict(other=3)]:
        with pytest.raises(ValueError):
            G.options(bad)
    with pytest.raises(ValueError):
        X.select(stamp(),G.options({}),report)
    with pytest.raises(ValueError):
        X.select(stamp(opening="her right yellow boot"),settings,report)
    report["candidates"][1]["links"]=[]
    with pytest.raises(ValueError):
        X.select(stamp(),settings,report)
    report["regions"][1][1]["box"]=[.20,.1,.36,.75]
    with pytest.raises(ValueError):
        G.pair(report["regions"][1])


def test_actor_left_requires_screen_right_in_a_front_view():
    assert G.detector_query("left yellow boot")=="yellow boots"
    assert G.detector_query("right shoulder")=="shirt"
    with pytest.raises(ValueError):
        G.requested(dict(stamp("torso","Left shoulder"),query="right shoulder"))
    data=stamp("torso","Young Father's left shoulder in the rain")
    region=dict(box=[.27,.1,.73,.9])
    anchors=[dict(label=k,score=.4,box=[.88,.08,.08,.1]) for k in ("neck","face","collar")]
    result=G.shoulder(data,G.options({}),region,anchors)
    assert result["blocked"] and result["actual"]=="right" and result["expected"]=="left"
    assert G.shoulder(data,G.options({}),region,anchors[:1])["blocked"]
    assert G.shoulder(data,G.options({}),region,[])["blocked"]
    assert not G.shoulder(data,G.options(dict(target="back")),region,anchors[:1])["blocked"]
    assert not G.shoulder(stamp("torso"),G.options({}),region,anchors)


def test_only_verified_missing_link_can_be_inherited():
    record=dict(stamp=dict(item="girl",design="current"))
    earlier=dict(inputs=dict(items={"girl":"current"}))
    assert X.restores(record,earlier,{})
    assert not X.restores(record,earlier,dict(inputs=dict(items={"girl":"old"})))
    assert not X.restores(record,dict(inputs=dict(items={"girl":"old"})),{})


def test_inkling_is_manual_and_qwen_remains_downloadable():
    assert model_router.LARGE=="qwen4:35b-a3b" and model_router.LARGE in LA.MODELS
    assert LA.valid_tag(LA.INKLING) and LA.INKLING in model_center.ESTIMATES
    assert not LA.valid_tag("untrusted:IQ4_NL")
    assert model_router.route(dict(model=LA.INKLING,adaptive=False),"vision")[0]==LA.INKLING
    assert model_router.route(dict(model=LA.MODELS[0],available=[LA.INKLING],adaptive=True),"planning")[0]==LA.MODELS[0]


def test_inkling_memory_budget_and_schema():
    available=dict(vram=16,vram_free=13,commit_free=32,ram_free=14)
    assert LA.inkling_options(available)==dict(num_gpu=12)
    assert LA.inkling_options(dict(available,vram=40))=={}
    for low in [dict(commit_free=8),dict(vram_free=4),dict(ram_free=3)]:
        with pytest.raises(RuntimeError):
            LA.inkling_options(dict(available,**low))
    assert "detail" in LA.inkling_prompt("Inspect",{"properties":{"detail":{"type":"string"}}})
    for placeholder in ("   ","...","…"):
        with pytest.raises(RuntimeError):
            LA.check_inkling_evidence({"checks":[{"evidence":placeholder}]})
    LA.check_inkling_evidence({"evidence":"Two boots, both facing forward."})
