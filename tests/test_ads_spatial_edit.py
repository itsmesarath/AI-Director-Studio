import asyncio
from PIL import Image,ImageChops
import pytest
from ads import conversation,project as P,spatial_edit as E
from test_ads_quality_loop import setup,execute,vision


GUIDE=dict(x=.35,y=.5,scale=.65,mirror=True,
           points=[[.1,.1],[.8,.1],[.8,.75],[.1,.75]],
           zones=[dict(color="#202060",points=[[0,0],[.6,0],[.6,.6],[0,.6]])])


def plan(tmp_path):
    def checked(*args):
        return dict(vision(*args),reported_issue=dict(result="match",evidence="Visible wet seam."))
    root,p,b,r,loop=setup(tmp_path,[checked])
    b.update(strategy="feedback",confirm="SPATIAL_DRAFT",change="Wet seam",reference="CH_MILI",guide=GUIDE)
    b["key"]=loop.plan(b)["key"]
    return root,p,b,r,loop


def test_reframe_composite_and_verify(tmp_path):
    root,p,b,r,loop=plan(tmp_path)
    j=execute(loop,b)
    assert j["attempts"]==1 and j["n"]==2 and j["checked_change"]["result"]=="match",j
    after=P.load(root,p["name"])["shots"]["S01"]["still"]
    assert after["approved"]==1 and after["versions"][1]["status"]=="draft"
    new=after["versions"][1]
    revision=new["provenance"]["revision"]
    spec=revision["spatial_edit"]
    assert spec["box"]==[5,56,130,264] and revision["parent"]==1
    assert spec["guide_sha"]==P.sha256_file(r.jobs["p1"]["images"][0])
    with Image.open(r.jobs["p1"]["images"][0]) as guide:
        assert guide.getpixel((guide.width//3,guide.height//3))==(32,32,96)
        assert guide.getpixel((0,0))==(162,118,86)
    with Image.open(E.visual_refs.verified(root,p["name"],new)) as im:
        assert im.size==(192,320) and im.getpixel((90,125))==(50,80,40)
        diff=ImageChops.difference(im,Image.new("RGB",im.size,"#a27656"))
        mask=E.director_mark.region(GUIDE["points"],im.size)[0]
        diff.paste((0,0,0),(0,0,*im.size),mask)
        assert not diff.getbbox()


def test_preview_is_bound_to_exact_drawing(tmp_path):
    root,p,b,r,loop=plan(tmp_path)
    for k in [dict(limit=2),dict(confirm="DRAFT"),dict(guide=dict(GUIDE,mirror=False)),
              dict(guide=dict(GUIDE,zones=[])),dict(guide=dict(GUIDE,x=.5))]:
        with pytest.raises((P.Conflict,ValueError)):
            asyncio.run(loop.start(dict(b,**k)))
    assert not r.jobs


@pytest.mark.parametrize("bad",[dict(mirror=1),dict(scale=True),dict(x=-.1),dict(scale=.05),dict(points=None),
    dict(points=[[0,0],[1,1]]),dict(zones=[{"color":"navy","points":GUIDE["points"]}]),dict(zones=GUIDE["zones"]*7)])
def test_bad_selection(bad):
    with pytest.raises(ValueError):
        E.validate(dict(GUIDE,**bad),dict(width=800,height=1024))


def test_agent_opens_source_without_rendering(tmp_path):
    root,p,b,r,loop=plan(tmp_path)
    for message in ["Reframe S01","Spatial edit shot 1","Open spatially guided Ideogram editing for S01 v1"]:
        answer=conversation.suggest(root,dict(b,message=message),[],None,"local",r)
        assert answer["strategy"]=="spatial" and answer["shot"]=="S01" and answer["version"]==1
    assert not r.jobs


def test_mirror_is_applied_after_cropping(tmp_path):
    src=Image.new("RGB",(200,160),"red")
    src.paste("blue",(0,0,50,160))
    src.save(tmp_path/"src.png")
    spec=E.validate(dict(GUIDE,x=.25,y=.25,scale=.5),dict(width=200,height=160))
    im=E.canvas(tmp_path/"src.png",spec)
    assert im.getpixel((0,0))==(255,0,0) and im.getpixel((199,0))==(0,0,255)
