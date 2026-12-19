"""Automatic poses, without a model server or a real project."""
import copy
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from ads import animcode_director as director, animcode_pose_generation as auto
from ads import animcode_separation, animcode_matte_worker as matte, project as P


def test_director_proposal_only():
    result = director.propose(P.new("Test"), "AnimCode generate pose Turn back at 22% over 3% heads only seed 0 style Anime Realistic — Both look up.", None, "", {})
    assert result["op"]=="poses" and result["generate"]
    assert (result["pose"],result["start"],result["blend"],result["mode"])==("Turn back",22,3,"heads")
    assert result["seed"]==0 and result["style"]=="Anime Realistic"
    assert result["direction"]=="Both look up" and "confirm" not in result
    with pytest.raises(ValueError):
        director.propose(P.new("Test"), "Generate pose Wave at 98% over 7% — Wave", None, "", {})


@pytest.fixture()
def sample(tmp_path,monkeypatch):
    p=P.new("Moon")
    P.save(tmp_path,p)
    file="media/a.png"
    path=Path(P.folder(tmp_path,p["name"]))/file
    path.parent.mkdir(exist_ok=True,parents=True)
    Image.new("RGB",(256,144),"brown").save(path)
    cut=dict(w=256,h=144,runs=matte.encode(np.ones((144,256),dtype=bool)),z=0,arm=True)
    actor=dict(name="Child",pins=dict(left=[46,32],right=[54,32],tip=[20,71]),cut=cut)
    b=dict(name=p["name"],created=p["created"],confirm="GENERATE",file=file,direction="Turn",
           mode="heads",actors=[actor],style="Anime Realistic",seed=0)
    def render(source,direction,style,seed,folder,runner):
        assert Path(source)==path and (direction,style,seed)==("Turn","Anime Realistic",0)
        new=folder/"edit.png"
        Image.new("RGB",(256,144),"navy").save(new)
        return new
    monkeypatch.setattr(auto,"render",render)
    monkeypatch.setattr(animcode_separation,"separate",lambda *_:dict(mattes=[dict(cut,arm=False)]))
    return b,path


@pytest.mark.parametrize("mode",["full","heads"])
def test_generate_copy(tmp_path,sample,mode):
    b,path=sample
    b["mode"]=mode
    old=path.read_bytes()
    before=copy.deepcopy(b)
    result=auto.generate(tmp_path,b,None)
    assert b==before and result["seed"]==0 and path.read_bytes()==old
    assert result["mattes"][0]["arm"] and result["review"]
    with Image.open(path.parent.parent/result["file"]) as out:
        assert out.getpixel((128,48))==(0,0,128)
        assert out.getpixel((50,101))==((165,42,42) if mode=="heads" else (0,0,128))


def test_keep_art_if_sam_fails(tmp_path,sample,monkeypatch):
    b,path=sample
    def fail(*args):
        raise ValueError("Check SAM")
    monkeypatch.setattr(animcode_separation,"separate",fail)
    result=auto.generate(tmp_path,b,None)
    assert result["warning"]=="Check SAM" and "mattes" not in result
    assert (path.parent.parent/result["file"]).is_file()


def test_no_generation_on_bad_data(tmp_path,sample,monkeypatch):
    b,path=sample
    monkeypatch.setattr(auto,"render",lambda *_:pytest.fail("unexpected generation"))
    for override in [dict(confirm=""),dict(seed=True),dict(seed=-1),dict(style=""),dict(mode="other"),
                     dict(direction=" "),dict(actors=[]),dict(actors=b["actors"]*2)]:
        with pytest.raises(ValueError):
            auto.generate(tmp_path,{**b,**override},None)
    with pytest.raises(P.Conflict):
        auto.generate(tmp_path,dict(b,created="old"),None)


def test_track_small_translation(tmp_path):
    a=np.random.default_rng(42).integers(0,256,(150,300),dtype=np.uint8)
    Image.fromarray(a).save(tmp_path/"a.png")
    Image.fromarray(np.roll(a,6,axis=1)).save(tmp_path/"b.png")
    actor=dict(name="Actor",pins=dict(left=[35,30],right=[45,30],tip=[32,65]))
    changes,review=auto.track(tmp_path/"a.png",tmp_path/"b.png",[actor],True)
    assert changes==[dict(left=[37,30],right=[47,30])] and not review
