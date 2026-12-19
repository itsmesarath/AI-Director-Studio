import pytest
import json
from ads import location_worker as L, scene_memory as SM, reconstruction_math as R, cross_shot as X
from test_ads_reconstruction import setup,grid
from test_ads_cross_shot import scene


def test_registration_excludes_actors_and_bad_depth():
    pair=R.pack(*setup(),grid())
    frame=pair["frames"][0]
    stats,pose=L.registration(frame,pair,[])
    assert pose["scale"]==1 and stats["coverage"]==9
    assert not L.registration(frame,pair,[dict(box=[0,0,1,1])])[1]
    varied=setup()
    varied[0][0,:,:47]*=2
    assert not L.registration(R.pack(*varied,[])["frames"][0],pair,[])[1]
    marks=L.observations(frame,[dict(label="tree",score=.8,box=[.4,.4,.2,.2])])
    assert marks[0]["xyz"]==pytest.approx([0,0,2])


def test_associations_require_registration_staging_and_depth():
    cast=[dict(name="Child",kind="person",sha="a",side="left",size_cm=110),
          dict(name="Parent",kind="person",sha="b",side="right",size_cm=170),
          dict(name="Red umbrella",kind="object",sha="c")]
    a=dict(label="person",score=.8,box=[.2,.4,.2,.4],xyz=[0,0,1],extent=[.4,.8])
    b=dict(a,box=[.6,.3,.2,.5])
    c=dict(label="umbrella",score=.9,box=[.1,.2,.8,.25],xyz=[0,0,3])
    view=dict(aligned=False,objects=[b,c,a])
    assert not SM.subjects(dict(cast=cast),view)
    view["aligned"]=True
    assert [r["design"]["name"] for r in SM.subjects(dict(cast=cast),view)]==["Child","Parent"]
    assert view["uncertain"] and view["proportions"]["review"]
    c["xyz"][2]=1.05
    cast[0]["side"]=None
    assert [r["label"] for r in SM.subjects(dict(cast=cast),view)]==["umbrella"]


def test_persistent_recall_revalidates_inputs_and_rehydrates(tmp_path,monkeypatch):
    root,p,b,r,loop,match=scene(tmp_path,monkeypatch)
    record=X.AR._read(X.cache(root,p,b["guide"]["cross"]))
    stamp=record["stamp"]
    orientation=record["orientation"]
    record["scene"]=dict(summary="Local",measurements={},**R.pack(*setup(),grid()))
    key=X.SQ.digest(record)
    card=dict(match=record,guide=dict(record["frame"],cross=key))
    assert SM.remember(root,p,card)["remembered"]
    assert SM.recall(root,p,stamp,orientation)["recalled"]
    assert X.cache(root,p,key).exists()
    assert not SM.recall(root,p,stamp,dict(orientation,target="front"))
    assert not SM.recall(root,p,dict(stamp,design="changed"),orientation)
    assert SM.latest(root,p,b["id"])
    p["shots"][b["id"]]["action"]="move"
    assert not SM.latest(root,p,b["id"])
    assert not SM.recall(root,p,stamp,orientation)


def test_location_offline_reuse_and_invalidation(tmp_path,monkeypatch):
    root,p,b,r,loop,match=scene(tmp_path,monkeypatch)
    calls=[]
    frame=R.pack(*setup(),[])["frames"][0]
    def invoke(job,runner):
        calls.append(len(job["files"]))
        return dict(location=dict(plate=frame,landmarks=[],
            views=[dict(frame=frame,aligned=False,objects=[]) for _ in job["files"][1:]]))
    monkeypatch.setattr(X,"depth_model",lambda:"local")
    monkeypatch.setattr(X.V,"invoke",invoke)
    req=dict(b,op="build")
    assert SM.request(root,req,r)["computed"]
    assert not SM.request(root,req,None)["computed"]
    assert len(calls)==1 and calls[0]>=3
    data=SM.overview(root,p,b["id"])
    assert data["available"] and not data["view"]["aligned"]
    p["shots"][b["id"]]["action"]="new arrangement"
    assert "view" not in SM.overview(root,p,b["id"])
    p["library"][data["location"]["item"]]["description"]="different"
    assert not SM.overview(root,p,b["id"])["available"]


def test_tamper_and_blocked_guides(tmp_path,monkeypatch):
    root,p,b,r,loop,match=scene(tmp_path,monkeypatch)
    record=X.AR._read(X.cache(root,p,b["guide"]["cross"]))
    stamp=record["stamp"]
    record.update(scene=dict(summary="Local",measurements={},**R.pack(*setup(),grid())),
                  geometry=dict(blocked=True,expected="left"))
    SM.remember(root,p,dict(match=record,blocked=True))
    saved=SM.recall(root,p,stamp,record["orientation"])
    assert saved["blocked"] and "guide" not in saved
    assert "left shoulder" in SM.guidance(root,p,b["id"])
    key=X.SQ.digest(record)
    X.AR._write(X.cache(root,p,key),record)
    with pytest.raises(ValueError,match="orientation conflict"):
        X.resolve(root,p,b["id"],None,dict(record["frame"],cross=key))
    file=SM.path(root,p,"details",SM.detail_key(p,stamp,record["orientation"]))
    data=json.loads(file.read_text())
    data["data"]["card"]["blocked"]=False
    file.write_text(json.dumps(data))
    assert not SM.latest(root,p,b["id"])
