import copy
import pytest
from ads import animcode_director as D, project as P


def start():
    cut=dict(w=10,h=8,runs="AAAAAAAF",z=0,arm=False)
    actor=dict(name="Father",pins=dict(left=[45,35],right=[53,36],mouth=[49,39],root=[49,90],neck=[49,46]),cut=cut,
               poses=[dict(image=1,name="Turn",cut=cut,pins={})],tracks=dict(lean=[[0,3]]))
    return dict(title="After rain",images=[dict(file="media/a.png"),dict(file="media/b.png")],
                layers=[dict(kind="art",content="0",actors=[actor,dict(actor,name="Daughter")],keys=[[0,50,50,100,0,100]])])


def ask(ctx,cmd):
    before=copy.deepcopy(ctx)
    try:
        return D.propose(P.new("Test"),"AnimCode "+cmd,None,"",ctx)
    finally:
        assert before==ctx


def test_capture_and_cast_direction():
    ctx=start()
    assert ask(ctx,"Open multi-pose characters")["op"]=="poses"
    cmd=ask(ctx,"Capture pose Smile from image 1 for Daughter")
    assert cmd["image"]==1 and cmd["pose"]=="Smile" and cmd["actor"]=="Daughter"
    plan=ask(ctx,"Pose sequence Father pose Turn at 20% over 7%, Daughter pose turn at 38%, Father pose Original at 70%")["plan"]
    a,b=plan["layers"][0]["actors"]
    assert a["poseKeys"]==[[20,"Turn",7],[70,"Original",0]]
    assert b["poseKeys"]==[[38,"Turn",0]]
    out=ask(plan,"set Father pose Turn mouth pin to 52 43")["plan"]
    out=ask(out,"set Father blink to 100 at 32%")["plan"]
    assert out["layers"][0]["actors"][0]["poses"][0]["pins"]["mouth"]==[52,43]
    out=ask(out,"clear Father pose at 20%")["plan"]
    assert out["layers"][0]["actors"][0]["poseKeys"]==[[70,"Original",0]]
    out=ask(out,"delete Daughter pose Turn")["plan"]
    assert "poses" not in out["layers"][0]["actors"][1]


@pytest.mark.parametrize("cmd",[
    "set Father pose Turn at 98% over 5%",
    "pose sequence Father pose Turn at 10% over 30%, Father pose Original at 35%",
    "set Father pose Absent at 70%",
    "set Daughter pose Turn right pin to 45 35",
    "set Daughter pose Turn shoulder pin to 30 88",
    "clear Daughter pose at 101%",
])
def test_bad_cues(cmd):
    with pytest.raises(ValueError):
        ask(start(),cmd)


@pytest.mark.parametrize("image",[-1,0,2,True,12,"1"])
def test_invalid_tray_image(image):
    ctx=start()
    ctx["layers"][0]["actors"][0]["poses"][0]["image"]=image
    with pytest.raises(ValueError):
        ask(ctx,"Set Father lean to 1")
