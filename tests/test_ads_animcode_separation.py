import base64
import pytest
from ads import animcode_separation as S, animcode_character as C, animcode_director as D, project as P


def mask(*values):
    return dict(w=10,h=8,runs=base64.b64encode(b"".join(v.to_bytes(3,"big") for v in values)).decode(),z=1,arm=True)


def test_mask_survives_performance_edit():
    a=dict(name="Child",pins=dict(left=[20,40],right=[30,40]),cut=mask(0,5,20,45))
    ctx=dict(layers=[dict(kind="art",content="0",actors=[a],keys=[[0,50,50,100,0,100]])],
             images=[dict(file="media/pair.png")])
    result=D.propose(P.new("Test"),"AnimCode Set Child blink to 100 at 30%",None,"",ctx)
    assert result["plan"]["layers"][0]["actors"][0]["cut"]==a["cut"]
    assert "tracks" not in a


@pytest.mark.parametrize("bad",[mask(5,2),mask(0,81),mask(5,9,7,12),mask(1,1),
                                dict(mask(0,8),runs="invalid/"),dict(mask(1,5),z=6),
                                dict(mask(2,7),w=999999),dict(mask(1,8),arm=1),None])
def test_bad_masks(bad):
    with pytest.raises(ValueError):
        C.actor(dict(name="Child",pins=dict(left=[20,40],right=[30,40]),cut=bad))


@pytest.mark.parametrize("text,mode",[("open separation","open"),("separate characters","split"),
    ("bring Little Girl to front","front"),("send Father to the back","back"),
    ("split Little Girl's arm","splitArm"),("join Daughter arm","joinArm"),
    ("clear character separation","clear"),("mask Father exclude 20.25 90","point")])
def test_agent_routing(text,mode):
    result=D.propose(P.new("Test"),"AnimCode "+text,None,"",{})
    assert result["op"]=="separation" and result["mode"]==mode
    if mode=="point":
        assert result["point"]==[20.25,90,0]
    if mode=="splitArm":
        assert result["actor"]=="Little Girl"


def test_invalid_point_and_unrelated_direction():
    with pytest.raises(ValueError):
        S.command("AnimCode mask Girl include 104 5")
    assert S.command("AnimCode set Father lean to 1") is None


def mesh_cast():
    pins=dict(left=[20,40],right=[30,40],root=[25,80],neck=[25,44],cloth=[36,60])
    return [dict(name=name,pins=pins.copy(),cut=mask(0,5,20,45),tracks=dict(lean=[[0,2]]))
            for name in ("Child","Parent")]


def test_character_mesh_roundtrip():
    ctx=dict(layers=[dict(kind="art",content="0",actors=mesh_cast(),keys=[[0,50,50,100,0,100]])],
             images=[dict(file="media/pair.png")])
    def command(cmd):
        plan=D.propose(P.new("Test"),"AnimCode "+cmd,None,"",ctx)["plan"]
        ctx.update(plan)
        return plan["layers"][0]["actors"]
    assert D.action("AnimCode open character mesh")==dict(op="mesh")
    assert all(a["mesh"]==C.MESH for a in command("enable character mesh"))
    command("set all mesh fabric to 47")
    a,b=command("set Child mesh detail to 3")
    assert a["mesh"]["detail"]==3 and b["mesh"]["detail"]==2
    assert a["mesh"]["fabric"]==b["mesh"]["fabric"]==47
    a,b=command("clear Child cloth pin")
    assert a["mesh"]["fabric"]==0 and b["mesh"]["fabric"]==47
    a,b=command("clear Parent root pin")
    assert "mesh" not in b
    assert command("reset mesh for Child")[0]["mesh"]==C.MESH
    a,b=command("disable mesh")
    assert "mesh" not in a and a["tracks"]==dict(lean=[[0,2]])


@pytest.mark.parametrize("bad",[dict(detail=0),dict(detail=4),dict(fabric=101),dict(shape=-1),
                                dict(blend=True),dict(shape=3.5),dict(extra=1),None])
def test_bad_mesh(bad):
    with pytest.raises(ValueError):
        C.actor(dict(mesh_cast()[0],mesh=bad))


def test_mesh_requires_masks_and_pins():
    a,b=mesh_cast()
    a["mesh"]=dict(fabric=43)
    del a["pins"]["cloth"]
    with pytest.raises(ValueError,match="cloth"):
        C.actor(a)
    del b["cut"]
    with pytest.raises(ValueError,match="Separate"):
        C.cast([dict(actors=[a,b])])
    with pytest.raises(ValueError,match="Separate"):
        C.actor(dict(b,mesh={}))
