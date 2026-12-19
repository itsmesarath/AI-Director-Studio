import copy
import pytest
from ads import previz as V, project as P, cut as C
from test_ads_m5 import _film


def setup(tmp_path):
    root=str(tmp_path/"projects")
    p=_film(root,tmp_path,joins=("cut",)*3)
    return root,p,dict(name=p["name"],rev=p["rev"],created=p["created"])


def test_paper_cut_before_video_and_independent_changes(tmp_path):
    root,p,b=setup(tmp_path)
    assert not C.edit_list(p)["clips"]
    original=copy.deepcopy(p)
    d=V.plan(p)
    assert d["frames"]==360 and len(d["rows"])==4
    assert [r["start"] for r in d["rows"]]==[0,120,192,240]
    assert p==original
    first=d["rows"][0]
    changes={first["key"]:dict(first["spec"],frames=72,move="up")}
    V.save(p,dict(b,changes=changes))
    assert V.plan(p)["frames"]==312
    assert original["shots"]["S01"]["cuts"]==p["shots"]["S01"]["cuts"]
    V.save(p,dict(b,changes=changes,key=first["key"],apply=True))
    assert p["shots"]["S01"]["cuts"][0]["camera"]=="tilt up"
    assert V.plan(p)["rows"][0]["spec"]["frames"]==72
    assert p["shots"]["S01"]["length_s"]==5
    with pytest.raises(P.Conflict):
        V.save(p,dict(b,changes=changes,rev=-2))


def test_dialogue_and_audio_follow_board_timing(tmp_path):
    root,p,b=setup(tmp_path)
    p.setdefault("cut",{})["lanes"]=[dict(kind="voice",shot="S02",text="Listen.",start_s=6,seconds=5),
                                      dict(kind="music",on=False,start_s=2)]
    p["shots"]["S01"]["lines"]=[dict(speaker="Mira",text="Testing dialogue")]
    spec=V.plan(p)["rows"][0]["spec"]
    d=V.plan(p,{"S01/0":dict(spec,frames=72)})
    assert len(d["lanes"])==1 and d["lanes"][0]["start_s"]==4
    assert d["cues"][0]["recorded"] is False
    assert d["cues"][1]["start"]==96
    assert any("Voice runs" in w for w in d["warnings"])


def test_second_board_keeps_timing_and_switches_picture(tmp_path):
    root,p,b=setup(tmp_path)
    data=V.plan(p)
    r=data["rows"][0]
    key=next(k for k in data["art"] if data["art"][k]["file"]!=r["file"])
    spec=dict(r["spec"],frames=4,alternate=key,change=50,move="locked")
    d=V.plan(p,{r["key"]:spec})
    assert d["rows"][1]["start"]==4
    d["rows"]=d["rows"][:1]
    a,b,c,d=list(V.frames(root,p,d,False))
    assert a==b and c==d and b!=c


@pytest.mark.parametrize("move",V.MOVES)
def test_camera_inside_image(move):
    for x in (0,50,100):
        for t in (0,.25,.5,.75,1):
            u,v,z=V.view(dict(x=x,y=100-x,move=move,amount=40),t)
            assert 0<=u<=1 and 0<=v<=1 and 0<z<=1 and u+z<=1 and v+z<=1


def test_reject_invalid_board_and_incomplete_camera(tmp_path):
    root,p,b=setup(tmp_path)
    r=V.plan(p)["rows"][0]
    for invalid in [dict(frames=-1),dict(art="../other"),dict(paths={"wrong":[0,0,50,50]}),dict(x=150)]:
        with pytest.raises(ValueError):
            V.plan(p,{r["key"]:dict(r["spec"],**invalid)})
    req=dict(b,key=r["key"])
    with pytest.raises(ValueError):
        V.suggest(p,req,lambda *a:dict(panels=[]))
    out=V.suggest(p,req,lambda *a:dict(panels=[dict(key=r["key"],move="push",amount=9,x=42,y=52)]))
    assert out["panels"][r["key"]]["spec"]["move"]=="locked"


@pytest.mark.skipif(not C.find_ffmpeg(),reason="Needs FFmpeg")
def test_export_with_no_stills_footage_or_audio(tmp_path):
    root,p,b=setup(tmp_path)
    for sh in p["shots"].values():
        sh["still"]["approved"]=None
    for item in p["library"].values():
        item["approved"]=None
    P.save(root,p)
    changes={r["key"]:dict(r["spec"],frames=6) for r in V.plan(p)["rows"]}
    d=V.plan(p,changes)
    assert all(not r["file"] for r in d["rows"])
    result=V.render(root,p,d,True)
    assert result["verification"]["ok"] and result["verification"]["frames"]==24
    assert not P.load(root,p["name"]).get("cut",{}).get("exports")
