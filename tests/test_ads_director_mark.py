import base64
import io
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageDraw
import pytest

from ads import director_mark as mark, project as P, dynamic_weather_worker as effects
from test_ads_scene_review import setup_review


def source(tmp_path):
    root,p,b=setup_review(tmp_path)
    v=p["shots"]["S01"]["still"]["versions"][0]
    b.update(source="still",sha=v["sha256"],message="Show a blue sleeve.",
             points=[[.12,.15],[.58,.22],[.42,.61],[.18,.4]])
    return root,p,b


def test_inspection_sends_marked_overview_and_clean_crop(tmp_path):
    root,p,b=source(tmp_path)
    def infer(system,user,schema,images,expected_model,ranking):
        assert ranking and expected_model=="local" and b["message"] in user
        first,second=[Image.open(io.BytesIO(base64.b64decode(x))) for x in images]
        assert first.size==(192,320) and second.height<first.height
        assert first.getextrema()[1][1]>160 and second.getextrema()[1][1]<140
        assert "scripted_action" in user and "widen" in schema["required"]
        return dict(change="Keep the sleeve blue.",observation="Brown.",widen=True),{}
    out=mark.run(root,dict(b,op="inspect"),infer=infer,model="local")
    assert out["change"]=="Keep the sleeve blue." and out["widen"]
    assert P.load(root,p["name"])["rev"]==p["rev"]


@pytest.mark.parametrize("kind",["still","library"])
def test_full_size_draft_protects_unmarked_pixels_and_approval(kind,tmp_path,monkeypatch):
    root,p,b=source(tmp_path)
    if kind=="library":
        P.add_item(p,"CH_NEW","person","New")
        v=P.add_version(root,p,"CH_NEW",str(tmp_path/"source.png"),"studio")
        P.approve(p,"CH_NEW",v["n"])
        P.save(root,p)
        b.update(source=kind,id="CH_NEW",rev=P.load(root,p["name"])["rev"],sha=v["sha256"],n=v["n"])
    monkeypatch.setattr(mark,"generate",lambda crop,*a:Image.new("RGB",crop.size,"blue"))
    _,v,path=mark.resolve(root,b)
    original=Image.open(path).convert("RGB")
    out=mark.run(root,dict(b,op="edit",confirm="DRAFT"))
    now=P.load(root,p["name"])
    group=now["library"][b["id"]] if kind=="library" else now["shots"]["S01"]["still"]
    assert group["approved"]==b["n"] and group["versions"][-1]["status"]=="draft"
    assert P.sha256_file(path)==b["sha"] and out["n"]!=b["n"]
    result=Image.open(Path(P.folder(root,p["name"]))/out["file"])
    mask=mark.region(b["points"],original.size)[0]
    delta=np.asarray(ImageChops.difference(original,result))
    assert delta.max()>100 and not delta[np.asarray(mask)==0].any()
    with pytest.raises(P.Conflict):
        mark.run(root,dict(b,op="edit",confirm="DRAFT"))


def test_exact_version_confirmation_and_mid_render_change(tmp_path,monkeypatch):
    root,p,b=source(tmp_path)
    with pytest.raises(ValueError,match="Confirm"):
        mark.run(root,dict(b,op="edit"))
    with pytest.raises(P.Conflict):
        mark.run(root,dict(b,op="inspect",sha="other"))
    def interrupted(crop,*args):
        P.save(root,P.load(root,p["name"]))
        return Image.new("RGB",crop.size,"red")
    monkeypatch.setattr(mark,"generate",interrupted)
    with pytest.raises(P.Conflict):
        mark.run(root,dict(b,op="edit",confirm="DRAFT"))
    assert len(P.load(root,p["name"])["shots"]["S01"]["still"]["versions"])==1


@pytest.mark.parametrize("points",[None,[],[[0,0]]*3,[[0,0],[1,1],[1,-.5]],[[0,0],[1,1],[float("nan"),1]],[[0,0]]*257])
def test_bad_marks(points):
    with pytest.raises(ValueError):
        mark.region(points,(512,512))


def test_shelter_and_reflection_follow_motion_without_a_stationary_ghost():
    fx=effects.Interaction("person",0,"25/1")
    original=Image.new("RGB",(200,200),"white")
    for x in [30,110]:
        mask=Image.new("L",original.size)
        ImageDraw.Draw(mask).rectangle((x,30,x+28,145),fill=255)
        protected=effects.shelter(mask)
        assert protected.getpixel((x+14,175))==255 and protected.getpixel((x+14,10))==0
        frame=original.copy()
        frame.paste("black",(x,30,x+29,146))
        result=fx.apply(frame,mask,1)
        assert result.getpixel((x+14,155))[0]<250 and result.getpixel((85,155))[0]==255
        assert fx.apply(frame,None,2) is frame


def test_rain_is_deterministic_but_advances_with_time():
    fx=effects.Interaction("umbrella",.4,"24000/1001")
    frame=Image.new("RGB",(200,200),"black")
    canopy=Image.new("L",frame.size)
    ImageDraw.Draw(canopy).rectangle((60,30,140,45),fill=255)
    a=fx.apply(frame,canopy,10)
    assert a.tobytes()==fx.apply(frame,canopy,10).tobytes()
    assert a.tobytes()!=fx.apply(frame,canopy,11).tobytes()
    assert a.crop((80,80,120,190)).getextrema()[0][1]<5
