import asyncio
import copy
import pytest
from PIL import Image
from ads import refinement as F, conversation, project as P, spatial_edit as E
from test_ads_quality_loop import setup,execute,vision
from test_ads_spatial_edit import GUIDE


def response(result):
    def answer(*args):
        return dict(vision(*args),reported_issue=dict(result=result,evidence="Wet patch checked"))
    return answer


def ready(tmp_path,answers,limit=3):
    root,p,b,r,loop=setup(tmp_path,[response(a) for a in answers])
    b.update(strategy="refine",guide=copy.deepcopy(GUIDE),reference="CH_MILI",seed=48,
             change="Wet shoulder seam",limit=limit,confirm="REFINE_"+str(limit))
    b["key"]=loop.plan(b)["key"]
    return root,p,b,r,loop


def test_retries_start_from_parent_and_preserve_approval(tmp_path):
    root,p,b,r,loop=ready(tmp_path,["discrepancy","match"])
    j=execute(loop,b)
    assert j["status"]=="match" and j["recommendation"]["n"]==3,j
    assert j["attempts"]==2 and j["history"][1]["next"] and j["history"][2]["cue"]
    still=P.load(root,p["name"])["shots"]["S01"]["still"]
    assert still["approved"]==1 and len(still["versions"])==3
    for v in still["versions"][1:]:
        assert v["status"]=="draft" and v["provenance"]["seed"]==48
        rev=v["provenance"]["revision"]
        assert rev["parent"]==1 and rev["quality_target"]["expected"]==b["change"]
        assert all(rev["spatial_edit"][k]==v0 for k,v0 in GUIDE.items())


@pytest.mark.parametrize("verdict,status",[("match","match"),("unclear","review")])
def test_stop_early(tmp_path,verdict,status):
    root,p,b,r,loop=ready(tmp_path,[verdict])
    j=execute(loop,b)
    assert j["status"]==status and j["attempts"]==1 and r.started==1,j
    assert bool(j["recommendation"])==(status=="match")


def test_budget_and_cancellation(tmp_path):
    root,p,b,r,loop=ready(tmp_path,["discrepancy"]*2,2)
    for change in (dict(confirm="SPATIAL_DRAFT"),dict(limit=True),dict(limit=0),dict(limit=5,confirm="REFINE_5"),
                   dict(limit=3),dict(seed=49),dict(guide=dict(GUIDE,points=[])),dict(guide=dict(GUIDE,mirror=False))):
        with pytest.raises((ValueError,P.Conflict)):
            asyncio.run(loop.start(dict(b,**change)))
    assert not r.jobs
    j=execute(loop,b)
    assert r.started==2 and j["status"]=="review" and not j["recommendation"],j


def test_cancel_before_queue(tmp_path):
    root,p,b,r,loop=ready(tmp_path,[])
    async def cancel(*args):
        loop.stop(dict(b,token=loop.job["token"]))
        return dict(valid=True)
    r.check=cancel
    j=execute(loop,b)
    assert j["status"]=="stopped" and not r.jobs


def test_darkening_is_relative_to_the_unchanged_guide(tmp_path):
    spec=E.validate(dict(GUIDE,scale=1,x=.5,y=.5,zones=[dict(GUIDE["zones"][0],role="fabric",color="#888888")]),
                    dict(width=200,height=300))
    before=tmp_path/"before.png"
    after=tmp_path/"after.png"
    im=Image.new("RGB",(200,300),(208,208,208))
    im.save(before)
    mask=E.director_mark.region(spec["points"],im.size)[0]
    im.paste("#7c7c7c",(0,0,200,300),mask)
    im.save(after)
    level=F.intensity("The fabric is beginning to darken with rain")
    m=F.measure(before,after,spec,level)
    assert m["tone"]=="dark" and F.measure(before,after,spec,"normal")["tone"]=="within"
    assert F.intensity("Soaked through")=="soaked"
    assert F.fault({"result":"match"},m)=="dark"
    fixed,_,_=F.adjust(spec,"dark",m,0)
    assert fixed["points"]==spec["points"] and fixed["zones"][0]["color"]>spec["zones"][0]["color"]
    im.putpixel((0,0),(0,0,0))
    im.save(after)
    with pytest.raises(ValueError,match="Protected"):
        F.measure(before,after,spec)


def test_overshoot_uses_midpoint_without_another_prompt_change():
    guide=dict(zones=[dict(color="#808080",role="fabric"),dict(color="#ffee22",role="canopy")])
    tones={}
    lighter,_,_=F.adjust(guide,"dark",dict(zone=0,level="subtle",ratio=1.2),0,tones)
    balanced,label,cue=F.adjust(lighter,"light",dict(zone=0,level="subtle",ratio=.2),0,tones)
    assert balanced["zones"][0]["color"]=="#898989"
    assert balanced["zones"][1]==guide["zones"][1]
    assert label=="Balance the wet patch" and not cue


def test_refinement_agent_and_comparison(tmp_path):
    root,p,b,r,loop=ready(tmp_path,[])
    for text in ["Refine S01","Run autonomous visual refinement on shot 1","Refine S01 v1, wet shoulder"]:
        result=conversation.suggest(root,dict(b,message=text),[],None,"local",r)
        assert result["refine"] and result["autoGuide"] and result["version"]==1
    assert result["note"]=="wet shoulder" and not r.jobs
    assert not F.prefer(dict(checks=dict(prop="match",detail="discrepancy")),
                        dict(checks=dict(prop="unclear",detail="match")))
