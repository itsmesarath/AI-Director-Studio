import base64
import copy
import pytest
from PIL import Image
from ads import filmset as FS, links as LK, project as P
from ads import set_depth as D, model_center as M
from ads import set_surfaces as A, set_surfaces_worker as W


def setup_lane(tmp_path):
    root, path = str(tmp_path), tmp_path / "source.png"
    p = P.new("lane")
    P.add_item(p, "PL_LANE", "place", "Lane", description="Tiled lane.", view="From the gate")
    P.add_item(p, "GIRL", "person", "Mili")
    P.add_scene(p, "1")
    for sid in ("S01","S02"):
        P.add_shot(p, sid, "1", uses=[{"role":"place","item":"PL_LANE"},{"role":"person","item":"GIRL"}])
    Image.new("RGB",(64,112),"white").save(path)
    source = P.add_version(root,p,"PL_LANE",path,"upload")
    P.approve(p,"PL_LANE",1)
    P.save(root,p)
    Image.new("RGB",(64,112),"gray").save(path)
    lamp = dict(x=55, y=40, power=30, radius=45)
    return root, dict(name="lane", id="PL_LANE", sha=source["sha256"], label="Dusk", settings=dict(
        exposure=-25, warmth=10, mist=8, rain=33, wind=-10, warm=lamp, cool=lamp.copy()),
        png=base64.b64encode(path.read_bytes()).decode())


def test_look_approval_scope_and_stale_parent(tmp_path):
    root, b = setup_lane(tmp_path)
    before = P.load(root,"lane")
    iid = FS.save(root,b)["item"]
    p = P.load(root,"lane")
    assert before["shots"] == p["shots"] and before["library"]["PL_LANE"] == p["library"]["PL_LANE"]
    assert LK.item_state(p,iid)["state"] == "draft"
    v = P.approve(p,iid,1)
    assert v["provenance"]["settings"] == b["settings"] and v["inputs"]["items"] == {"PL_LANE":b["sha"]}
    assert p["library"][iid]["view"] == "From the gate" and "rain" in P.full_text(p,iid)
    assert LK.item_state(p,iid)["state"] == "approved"
    assert P.swap_use(p,"S01","PL_LANE",iid) == ["S01"]
    assert p["shots"]["S02"] == before["shots"]["S02"]
    P.add_version(root,p,"PL_LANE",tmp_path / "source.png","upload")
    P.approve(p,"PL_LANE",2)
    assert LK.item_state(p,iid)["state"] == "needs_redoing"
    P.save(root,p)
    with pytest.raises(ValueError,match="changed"):
        FS.save(root,b)


def test_draft_rejects_bad_inputs_without_adding_a_follower(tmp_path):
    root, b = setup_lane(tmp_path)
    for patch in (dict(id="GIRL"),dict(sha="wrong"),dict(label="   "),dict(png="%%%"),dict(settings={}),
                  dict(settings=dict(b["settings"], rain=101)),dict(settings=dict(b["settings"],wind=False))):
        with pytest.raises(ValueError):
            FS.save(root,dict(b,**patch))
    path = tmp_path / "wrong.png"
    Image.new("RGB",(32,32)).save(path)
    with pytest.raises(ValueError,match="original size"):
        FS.save(root,dict(b,png=base64.b64encode(path.read_bytes()).decode()))
    assert len(P.load(root,"lane")["library"]) == 2


def test_frame_uses_blocking_and_refuses_stale_edit(tmp_path):
    root,b = setup_lane(tmp_path)
    p = P.load(root,"lane")
    boxes = {"GIRL":{"x":.3,"y":.8,"h":.4,"guess":False}}
    p["shots"]["S01"]["blocking"] = dict(frame=[0,0,1,1],boxes=boxes)
    b.update(shot="S01",ratio=1,previous=copy.deepcopy(p["shots"]["S01"]["blocking"]),frame=[.1,.2,.7,.7])
    result = FS.frame(p,b)
    assert result["blocking"]["boxes"] == boxes and result["blocking"]["frame"] == b["frame"]
    assert "blocking" not in p["shots"]["S02"]
    with pytest.raises(ValueError,match="framing changed"):
        FS.frame(p,b)
    with pytest.raises(ValueError,match="different set"):
        FS.frame_info(p,dict(b,shot="S03"))


def test_depth_reuse_and_saved_provenance(tmp_path,monkeypatch):
    root,b=setup_lane(tmp_path)
    calls=[]
    def estimate(src,target):
        calls.append(src)
        Image.new("L",(32,56),127).save(target)
    monkeypatch.setattr(D,"_infer",estimate)
    assert not D.resolve(root,b)["cached"] and calls==[]
    first=D.resolve(root,dict(b,generate=True))
    cached=D.resolve(root,b)
    assert not first["cached"] and cached["cached"] and first["digest"]==cached["digest"]
    assert len(calls)==1
    depth={"digest":first["digest"],"amount":90,"dry":[[[0,0],[.2,.7],[.3,.1]]]}
    b["settings"]["depth"]=depth
    draft=FS.save(root,b)
    p=P.load(root,"lane")
    meta=p["library"][draft["item"]]["versions"][0]["provenance"]
    assert meta["settings"]["depth"]==depth and meta["renderer"]==2
    assert meta["depth_revision"]==D.REVISION
    with pytest.raises(ValueError,match="depth map changed"):
        FS.save(root,dict(b,settings=dict(b["settings"],depth=dict(depth,digest="0"*64))))
    v=P.add_version(root,p,"PL_LANE",tmp_path/"source.png","upload")
    P.approve(p,"PL_LANE",v["n"])
    P.save(root,p)
    assert not D.resolve(root,dict(b,sha=v["sha256"]))["cached"]
    with pytest.raises(ValueError,match="changed"):
        D.resolve(root,b)


def test_model_center_depth_path_is_the_worker_path(tmp_path,monkeypatch):
    monkeypatch.setenv("ADS_VISION_MODELS",str(tmp_path/"vision"))
    c=M.Center(None,tmp_path/"models",tmp_path/"other")
    review=c.review({"key":"depth"})
    assert review["size"]==99175385 and review["destination"]==str(D.model_folder())
    assert not D.available()
    with pytest.raises(ValueError,match="Model Center"):
        D._infer("ignored","unused")


@pytest.mark.parametrize("bad",[
    dict(dry=[[[0,0],[1,1]]]),dict(dry=[[[0,0],[1,1],[0,2]]]),
    dict(dry=[[[0,0],[0,1],[.5,.5]]]*13),dict(amount=True),dict(amount=0),dict(digest="wrong")
])
def test_bad_depth_settings(bad):
    with pytest.raises(ValueError):
        D.settings(dict({"amount":90,"digest":"a"*64,"dry":[]},**bad))


def test_depth_rechecks_approval_before_publishing(tmp_path,monkeypatch):
    root,b=setup_lane(tmp_path)
    def estimate(src,target):
        Image.new("L",(32,56),127).save(target)
        p=P.load(root,"lane")
        P.add_version(root,p,"PL_LANE",tmp_path/"source.png","upload")
        P.approve(p,"PL_LANE",2)
        P.save(root,p)
    monkeypatch.setattr(D,"_infer",estimate)
    with pytest.raises(ValueError,match="changed"):
        D.resolve(root,dict(b,generate=True))
    assert not D._path(root,"lane",b["sha"]).exists()


def test_surface_proposals_suppress_duplicates_and_false_positives():
    rows=[dict(label=k,score=s,box=b) for k,s,b in [
        ("umbrella",.45,[.03,.04,.94,.87]), ("umbrella",.41,[.03,.05,.94,.44]),
        ("roof",.34,[.03,.05,.94,.44]),
        ("puddle",.39,[.3,.88,.37,.06]), ("street lamp",.23,[.51,.39,.46,.31]),
        ("sky",.38,[0,0,.99,.99])]]
    assert W.candidates(rows)==[("umbrella",.45,rows[0]["box"])]


def test_puddle_takes_precedence_over_paving():
    import numpy as np
    ground=np.zeros((100,100),bool)
    ground[50:]=True
    water=np.zeros_like(ground)
    water[70:80,30:60]=True
    atlas,items=W.combine((100,100),[("puddle",.57,[.3,.7,.3,.1]),("ground",.65,[0,.5,1,.5])],[water,ground])
    assert [i["kind"] for i in items]==["ground","puddle"]
    assert atlas[55,30]==1 and atlas[73,40]==2 and atlas[20,40]==0


def test_surface_cache_provenance_and_shelter_validation(tmp_path,monkeypatch):
    import io,json
    root,b=setup_lane(tmp_path)
    def depth(src,dst):
        Image.new("L",(32,56),127).save(dst)
    calls=[]
    def scan(src,dst):
        calls.append(src)
        buf=io.BytesIO()
        im=Image.new("L",(32,56),1)
        im.putpixel((0,0),2)
        im.save(buf,format="PNG")
        dst.write_text(json.dumps(dict(png=base64.b64encode(buf.getvalue()).decode(),
            items=[dict(kind=k,x=.5,y=.3,score=.7) for k in ("umbrella","ground")])))
    monkeypatch.setattr(D,"_infer",depth)
    monkeypatch.setattr(A,"_infer",scan)
    assert A.resolve(root,b)==dict(cached=False) and not calls
    record=A.resolve(root,dict(b,generate=True))
    assert not record["cached"] and A.resolve(root,b)["cached"] and len(calls)==1
    cfg=dict(digest=record["digest"],enabled=[1,2],shelter=[1])
    b["settings"]["depth"]=dict(amount=90,digest=D.resolve(root,dict(b,generate=True))["digest"],surfaces=cfg)
    for bad in (dict(enabled=[1,1]),dict(enabled=[2]),dict(shelter=[2]),dict(enabled=[True]),dict(shelter=[3]),dict(digest="0"*64)):
        with pytest.raises(ValueError):
            A.settings(root,"lane",b["sha"],dict(cfg,**bad))
    iid=FS.save(root,b)["item"]
    v=P.load(root,"lane")["library"][iid]["versions"][0]["provenance"]
    assert v["renderer"]==3 and v["settings"]["depth"]["surfaces"]==cfg
    A._path(root,"lane",b["sha"]).write_bytes(b"partial")
    assert not A.resolve(root,b)["cached"]
    with pytest.raises(ValueError,match="surface map changed"):
        FS.save(root,b)
