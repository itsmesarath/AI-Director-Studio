import copy
import math
import pytest
from ads import choreography as CH, compile as CP, rehearsal as R, project as P, previz as V
from test_ads_cinema import film
from test_ads_guard_routes import _calls
from test_ads_desktop_refs import Local


def stage(tmp_path,passing=False):
    root,p,b=film(tmp_path)
    sh=p["shots"]["S03"]
    sh["first"]=["CH_MILI","CH_TARA","OB_LANTERN"]
    p["library"]["OB_LANTERN"]["name"]="Navy umbrella"
    sh["blocking"]=dict(boxes={"CH_MILI":dict(x=.28,y=.83,h=.44),
        "CH_TARA":dict(x=.7,y=.83,h=.65),"OB_LANTERN":dict(x=.5,y=.3,h=.32)})
    c=sh["cuts"][0]
    c["subject"]="Tara"
    c["action"]="Mili and Tara walk toward the camera hand in hand. Tara tilts the navy umbrella in her left hand toward Mili."
    if passing:
        sh["facing"]={"CH_TARA":"frame left","CH_MILI":"frame right"}
        c["action"]="Mili reaches with her right hand and takes the handle of the navy umbrella from Tara's right hand."
    p["aspect"]="9:16"
    P.save(root,p)
    b.update(key="S03/0",rev=p["rev"])
    return root,p,b


def wrist(actor,side,f,n):
    t=f/(n-1)
    x,y=CH._mix(actor["start"],actor["end"],t)
    size=actor["height"]*(1+(actor["scale"]-1)*t)
    dx,dy=actor["arms"][side][f][2:]
    return x+dx*size*16/9,y+size*(dy-.5)


def test_tilt_keeps_contact_at_every_frame(tmp_path):
    root,p,b=stage(tmp_path)
    r=CH.preview(root,b)["row"]
    assert r["cue"]["grip"]=="tilt" and r["cue"]["hand"]=="left" and r["reachable"]
    actors={a["id"]:a for a in r["actors"]}
    n=r["spec"]["frames"]
    path=actors["OB_LANTERN"]["gripPath"]
    assert path[0][2]==0 and path[-1][2]<0
    for f in range(n):
        assert math.dist(wrist(actors["CH_MILI"],"1",f,n),wrist(actors["CH_TARA"],"-1",f,n))<.00003
        assert math.dist(wrist(actors["CH_TARA"],"1",f,n),path[f][:2])<.00003
    assert P.load(root,p["name"])==p


def test_transfer_has_shared_grip_and_no_jump(tmp_path):
    root,p,b=stage(tmp_path,True)
    r=CH.preview(root,b)["row"]
    actors={a["id"]:a for a in r["actors"]}
    assert r["cue"]["grip"]=="pass" and r["reachable"]
    path=actors["OB_LANTERN"]["gripPath"]
    n=len(path)
    for f in range(n):
        a,bside=("CH_TARA","-1") if f<.55*n else ("CH_MILI","1")
        assert math.dist(wrist(actors[a],bside,f,n),path[f][:2])<.00003
        if .51<f/(n-1)<.59:
            assert math.dist(wrist(actors["CH_MILI"],"1",f,n),wrist(actors["CH_TARA"],"-1",f,n))<.00003
    assert max(math.dist(a[:2],b[:2]) for a,b in zip(path,path[1:]))<.04


def test_routes_prompt_lifecycle(tmp_path):
    root,p,b=stage(tmp_path)
    old=CP.clip_prompt(p,"S03")["text"]
    runner=Local(tmp_path)
    (code,data),=_calls(root,runner,tmp_path,[("cinema/choreography",b)])
    assert code==200
    q=dict(data["row"]["cue"],at=75)
    (code,result),=_calls(root,runner,tmp_path,[("cinema/choreography/save",dict(b,cue=q))])
    assert code==200 and "3.00 seconds" in result["direction"]
    saved=P.load(root,p["name"])
    assert saved["shots"]["S03"]["cuts"]==p["shots"]["S03"]["cuts"]
    assert result["direction"] in CP.clip_prompt(saved,"S03")["text"]
    assert result["direction"] in CP.clip_prompt(saved,"S03",refs=[dict(item="CH_TARA",role="person",k=1)],form="plain")["text"]
    assert R.build(saved,{})["rows"][-1]["saved"]
    with pytest.raises(P.Conflict):
        CH.save(saved,dict(b,cue=q))
    changed=copy.deepcopy(saved)
    changed["shots"]["S03"]["cuts"][0]["action"]="A different action"
    assert CH.words(changed,changed["shots"]["S03"],0)==""
    assert R.build(changed,{})["rows"][-1]["staleCue"]
    CH.save(saved,dict(b,rev=saved["rev"],clear=True))
    assert CP.clip_prompt(saved,"S03")["text"]==old
    assert saved["shots"]==p["shots"]


def test_unreachable_and_invalid_cues_never_saved(tmp_path):
    root,p,b=stage(tmp_path)
    cue=CH.preview(root,b)["row"]["cue"]
    sh=p["shots"]["S03"]
    for change in (dict(at=True),dict(at=99),dict(prop="CH_TARA"),dict(grip="pass"),
                   dict(grip="invent"),dict(partner="CH_TARA")):
        with pytest.raises(ValueError):
            CH.save(p,dict(b,cue=dict(cue,**change)))
    sh["blocking"]["boxes"]["CH_MILI"]["x"]=.02
    sh["blocking"]["boxes"]["CH_TARA"]["x"]=.98
    assert not CH._plan(p,b)["row"]["reachable"]
    with pytest.raises(ValueError,match="reachable"):
        CH.save(p,dict(b,cue=cue))
    p["scenes"][0]["locked"]=True
    with pytest.raises(ValueError,match="locked"):
        CH.save(p,dict(b,cue=cue))
    assert "choreography" not in sh


def test_wave_walk_and_guide_export(tmp_path):
    root,p,b=stage(tmp_path)
    cue=dict(CH.preview(root,b)["row"]["cue"],touch="wave",grip="none",prop="",pace="brisk")
    CH.save(p,dict(b,cue=cue))
    r=CH._plan(p,b)["row"]
    assert "waves" in r["direction"]
    assert next(a for a in r["actors"] if a["id"]=="CH_TARA")["cadence"]==18
    d=R.build(p,{})
    pixels=next(V.frames(root,p,dict(d,rows=d["rows"][-1:]),True))
    assert len(pixels)==720*1280*3
