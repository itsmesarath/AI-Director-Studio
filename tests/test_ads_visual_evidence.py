import numpy as np
from PIL import Image
import pytest
from ads import visual_evidence as V


def evidence():
    return dict(zones=[dict(label="Toe and sole",changed=30),dict(label="Sock folds",changed=72)],
                metrics=[V.metrics("Cuff thickness / boot height",[30,15,14]),
                         V.metrics("Dark pixels in lower fifth of boots",[43,56,51])])


@pytest.mark.parametrize("difference,views,label",[
    ("No clear difference",[], "Toe and sole"),
    ("Sock folds are otherwise identical.",[],"Sock folds"),
    ("Leg color changed.",["White socks folded similarly high."],"Sock folds"),
    ("The same sock height is visible.",[],"Sock folds"),
    ("Leg color changed.",["Tall socks","Short socks"],None),
    ("Both have dark soles.",[],None),
])
def test_claim_audit(difference,views,label):
    data=evidence()
    V.verify([dict(model="reviewer",difference=difference,views=views,pick=7),dict(error="offline")],data)
    assert [r["label"] for r in data["checks"]]==([label] if label else [])


def test_no_claim_when_masks_drift():
    data=evidence()
    data["zones"]=[]
    V.verify([dict(model="x",difference="No clear difference",views=[],pick="tie")],data)
    assert not data["checks"]
    m=np.eye(10,dtype=bool)
    assert not V.aligned(m,np.fliplr(m))
    assert not V.aligned(m,m[:8])
    assert V.aligned(m,m)


def test_shared_boot_window_prevents_reversed_darkness():
    def row(y,dark):
        pixels=np.full((100,100,3),245,np.uint8)
        pixels[dark:90]=10
        a=np.zeros((100,100),bool)
        a[10:y,10:40]=True
        return dict(boots=[a,np.fliplr(a)],pixels=pixels,thickness=[10,10])
    a,b=row(90,83),row(82,80)
    V.common_boot_area(a,b)
    assert a["dark"]<b["dark"]
    assert a["cuff"]==b["cuff"] and np.array_equal(a["toes"],b["toes"])


def test_zoom_contains_the_only_change(tmp_path):
    a,b=tmp_path/"a.png",tmp_path/"b.png"
    im=Image.new("RGB",(300,500),"white")
    im.save(a)
    assert not V.detail(V.difference([a,a]))
    im.paste("black",(185,120,223,160))
    im.save(b)
    diff=V.difference([a,b])
    left,top,right,bottom=V.detail(diff)[0]["rect"]
    assert left<185/300<223/300<right and top<120/500<160/500<bottom
    assert V.percent(diff)==1.013
    assert V.detail(None)==[]


def test_color_is_signed_safe():
    assert V.colors("A",[[0,0,0],[255,245,235],[255,255,255]])["distance"]==[255,10]
