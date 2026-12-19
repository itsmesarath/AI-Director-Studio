import numpy as np
from PIL import Image,ImageDraw
import pytest
from ads import depth_regeneration as D, cross_shot as X, spatial_edit as E
from test_ads_reconstruction import setup,grid


def pair():
    mask=Image.new("L",(112,112))
    pen=ImageDraw.Draw(mask)
    for x in (13,67):
        pen.rectangle((x,15,x+31,94),fill=255)
    frame=D.RM.pack(*setup(),grid())["frames"][1]
    result=dict(geometry=dict(kind="feet",parts=[dict(side="left",target="right",links=8),
                                                 dict(side="right",target="left",links=8)]),
                links=[[.5,.5,x,y] for x in (.7,.25) for y in np.linspace(.2,.8,8)],
                frame=dict(x=.5,y=.5,scale=1,points=[[0,0],[1,0],[1,1],[0,1]],mirror=False),
                stamp=dict(query="yellow boots"),source_mask=X.encode(mask),
                scene=dict(frames=[frame,frame],measurements=dict(screen_left_to_right_depth=1.01)))
    photo=Image.new("RGB",mask.size,"yellow")
    source=photo.copy()
    ImageDraw.Draw(source).rectangle((0,84,111,94),fill="black")
    return result,*D.RM.unpack(frame),mask,photo,source


def test_boot_sole_only_and_no_second_band():
    match,z,ok,mask,photo,src=pair()
    guide,cue,gate,info,preview=D.footwear(match,z,ok,mask,photo,src)
    assert info["sole_only"] and preview and "sole" in cue
    assert gate.getbbox()[1]>70 and not gate.getpixel((55,90)) and gate.getpixel((15,92))
    assert guide["cross"]==D.SQ.digest(match)
    _,_,gate,info,preview=D.footwear(match,z,ok,mask,src,src)
    assert not info["sole_only"] and not preview and gate.getbbox()[1]<22


def test_depth_limits_cross_shot_mask_and_refuses_occlusion():
    match,z,ok,mask,photo,src=pair()
    z[18:23,8:15]=10
    _,_,gate,info,_=D.footwear(match,z,ok,mask,src,src)
    assert not gate.getpixel((20,40)) and gate.getpixel((72,40))
    assert .7<info["retained"]<1
    z[:,:25]=10
    with pytest.raises(ValueError,match="consistent depth"):
        D.footwear(match,z,ok,mask,src,src)


def test_refuse_tampering_and_other_versions(monkeypatch):
    guide=dict(depth_key="a"*64,scale=1)
    monkeypatch.setattr(D,"plan",lambda *a:dict(guide=guide,n=3,sha256="b"))
    v=dict(n=3,sha256="b")
    assert D.bind(None,None,"S03",v,guide)
    with pytest.raises(D.P.Conflict):
        D.bind(None,None,"S03",dict(v,n=4),guide)
    with pytest.raises(D.P.Conflict):
        D.bind(None,None,"S03",v,dict(guide,scale=.7))


def test_conflicting_shoulder_uses_only_target_and_verified_depth():
    mask=Image.new("L",(112,112))
    ImageDraw.Draw(mask).polygon([(13,105),(34,30),(95,16),(111,18),(111,90)],fill=255)
    frame=D.RM.pack(*setup(),grid())["frames"][1]
    match=dict(geometry=dict(kind="torso",axis=.92,expected="left",view="front",visible="left",blocked=True),
               mask=X.encode(mask),scene=dict(frames=[frame,frame]))
    img=Image.new("RGB",mask.size,"#bbcce1")
    z,ok=D.RM.unpack(frame)
    guide,cue,matte,info=D.shoulder(match,z,ok,mask,img,"Rain beads on his left shoulder.")
    assert "cross" not in guide and guide["mirror"] and info["screen"]=="right" and matte is None
    E.validate(guide,dict(width=640,height=1120))
    with pytest.raises(ValueError):
        D.shoulder(match,z,ok,mask,img,"A dry shirt.")
