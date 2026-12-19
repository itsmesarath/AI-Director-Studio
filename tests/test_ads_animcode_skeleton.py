"""Exercise skeletal commands through the same proposal path as Studio chat."""
from copy import deepcopy
import json
import pytest
from ads import animcode_director as D, animcode_skeleton as S, project as P


def ask(ctx,cmd,infer=None):
    original=deepcopy(ctx)
    result=D.propose(P.new("Test"),"AnimCode "+cmd,infer,"test",ctx)
    assert ctx==original
    assert result["op"]=="compose" and result["precise"]
    return result["plan"]


def start():
    ctx=dict(images=[dict(file="media/pair.png")],seconds=7,aspect="16:9",
             layers=[dict(kind="art",content="0",keys=[[0,50,50,100,0,100]])])
    return ask(ctx,"Rig Daughter eyes 40 14 47 14 root 43 50 neck 43 20 shoulder 34 21 elbow 31 34 wrist 29 44 "
               "shoulderb 52 21 elbowb 56 34 wristb 57 45 hip 38 51 knee 39 70 ankle 40 92 hipb 48 51 kneeb 49 70 ankleb 50 92")


def actor(ctx):
    return ctx["layers"][0]["actors"][0]


@pytest.mark.parametrize("prop",S.LIMITS)
def test_track_edits(prop):
    base=start()
    lo,hi=S.LIMITS[prop]
    out=ask(base,f"Set Daughter {prop} to {hi} at 65%")
    out=ask(out,f"Set Daughter {prop} to {lo} at 20%")
    assert actor(out)["tracks"][prop]==[[20,lo],[65,hi]]
    assert ask(out,"clear Daughter "+prop)==base
    with pytest.raises(ValueError):
        ask(out,f"Set Daughter {prop} to {hi+1}")
    pin=S.NEEDS[prop][0]
    cleared=ask(out,"clear Daughter "+pin+" pin")
    assert prop not in actor(cleared)["tracks"]
    with pytest.raises(ValueError,match=pin):
        ask(cleared,f"Set Daughter {prop} to {lo}")


def test_walk_and_cue_sheet():
    assert D.action("AnimCode open skeleton")==dict(op="skeleton")
    base=ask(start(),"Enable living characters")
    walk=ask(base,"Auto walk Daughter strength 52 pace 60")
    assert actor(walk)["tracks"]==dict(life=[[0,58]],walk=[[0,52]],pace=[[0,60]])
    assert ask(walk,"Clear walk for Daughter")==base
    out=ask(walk,"Direct skeletal animation. Daughter lean [[0,0],[50,4]], Daughter armbx [[20,-5]]")
    assert actor(out)["tracks"]["armbx"]==[[20,-5]]
    assert ask(out,"Clear skeletal motion")==base
    with pytest.raises(ValueError,match="pace"):
        ask(base,"Auto walk Daughter strength 90 pace 11")
    with pytest.raises(ValueError,match="Separate"):
        ask(walk,"Move Daughter ankle pin to 39 70")


def test_ai_retry_keeps_gaze_and_uses_actual_rig():
    ctx=ask(start(),"clear Daughter wristb pin")
    calls=[]
    def infer(system,user,schema,**kw):
        calls.append(json.loads(user))
        assert set(S.LIMITS)<=set(calls[-1]["limits"])
        assert "root" in calls[-1]["cast"][0]["pins"]
        return dict(moves=[dict(name="Daughter",control="lean" if len(calls)>1 else "armbx",keys=[[0,0],[60,2]])])
    out=ask(ctx,"Direct skeletal animation. Daughter leans to the right",infer)
    assert "wristb" in calls[1]["correction"]
    assert actor(out)["tracks"]==dict(lean=[[0,0],[60,2]])


def test_articulated_commands_preserve_body_tracks():
    assert D.action("AnimCode open articulated characters")==dict(op="joints")
    base=ask(start(),"Set Daughter lean to 3 at 65%")
    out=ask(base,"Set Daughter upper arm A to 10 degrees at 24%")
    out=ask(out,"Set Daughter hand B to -9° at 45%")
    out=ask(out,"Direct articulated characters. Daughter chest [[0,0],[45,3]], Daughter shinb [[50,-12]]")
    tracks=actor(out)["tracks"]
    assert tracks["upperarm"]==[[24,10]] and tracks["handb"]==[[45,-9]]
    assert tracks["shinb"]==[[50,-12]] and tracks["chest"]==[[0,0],[45,3]]
    assert ask(out,"Clear joint motion for Daughter")==base
    assert "handb" not in actor(ask(out,"Clear Daughter hand B at 45%"))["tracks"]


def test_articulated_agent_and_optional_endpoints():
    ctx=ask(start(),"Move Daughter tipb pin to 60 51")
    ctx=ask(ctx,"Set Daughter toe pin to 39 96")
    def infer(system,user,schema,**kw):
        assert "forearm" in system
        assert set(S.JOINTS)<=json.loads(user)["limits"].keys()
        return dict(moves=[dict(name="Daughter",control="forearmb",keys=[[0,0],[54,8],[100,0]])])
    out=ask(ctx,"Direct articulated characters. Daughter lifts her second forearm",infer)
    assert actor(out)["pins"]["tipb"]==[60,51] and actor(out)["pins"]["toe"]==[39,96]
    assert actor(out)["tracks"]["forearmb"][1]==[54,8]
