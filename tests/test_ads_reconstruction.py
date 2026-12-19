import numpy as np
from PIL import Image
import pytest
from ads import reconstruction_math as R, cross_shot as X,model_center as MC


def setup(depth=2.):
    z=np.full((2,112,112),depth,dtype=np.float32)
    pose=np.stack([np.eye(4)[:3]]*2)
    k=np.stack([[[112,0,56],[0,112,56],[0,0,1]]]*2)
    return z,np.ones_like(z),pose,k


def grid(dx=0):
    return [[x,y,x+dx,y] for x in (.12,.32,.5,.75,.9) for y in (.1,.3,.5,.7,.9)]


def test_registration_needs_distributed_background_and_depth():
    blank=[Image.new("L",(56,56))]*2
    scene=R.pack(*setup(),grid())
    r=R.measure(scene,blank,[],{})
    assert r["aligned"] and r["background"]["coverage"]==9
    masked=R.measure(scene,[Image.new("L",(56,56),255)]*2,grid(),{})
    assert not masked["aligned"] and masked["subject"]["inliers"]==25
    assert not R.measure(dict(scene,anchors=grid(.08)),blank,[],{})["aligned"]
    assert not R.measure(dict(scene,anchors=grid()[:3]*8),blank,[],{})["aligned"]
    z,c,p,k=setup()
    z[1]=5
    assert not R.measure(R.pack(z,c,p,k,grid()),blank,[],{})["aligned"]


def test_camera_to_world_and_reverse_projection():
    z,c,p,k=setup()
    p[1,0,3]=.1
    scene=R.pack(z,c,p,k,grid(-.05))
    assert R.measure(scene,[Image.new("L",(56,56))]*2,[],{})["aligned"]
    a,b=scene["frames"]
    out,depth=R.project(a,b,np.array([[.5,.5]]),np.array([2.]))
    assert np.allclose(out,[[25.2,28.]]) and np.allclose(depth,2)


def test_relative_boot_separation_and_units():
    z,c,p,k=setup()
    z[1,:,56:]=4
    m=Image.new("L",(56,56))
    m.paste(255,(0,0,24,56))
    m.paste(255,(32,0,56,56))
    g=dict(kind="feet",parts=[dict(target="right",links=1),dict(target="left",links=1)])
    scene=R.pack(z,c,p,k,[])
    result=R.measure(scene,[m,m],[[.8,.5,.8,.5],[.2,.5,.2,.5]],g)
    assert result["measurements"]["screen_left_to_right_depth"]==.5
    assert not result["aligned"] and "screen left" in result["summary"]


def test_bad_depth_and_tampered_weights(tmp_path,monkeypatch):
    for value in (0,-1,float("nan"),float("inf")):
        with pytest.raises(ValueError):
            R.pack(*setup(value),[])
    monkeypatch.setenv("ADS_VISION_MODELS",str(tmp_path))
    assert X.depth_model() is None
    d=tmp_path/"DA3-SMALL"
    d.mkdir()
    (d/"model.safetensors").write_bytes(b"bad")
    with pytest.raises(ValueError):
        X.depth_model()
    assert MC.PACKS["da3"]["files"][0]["bytes"]==137248940
