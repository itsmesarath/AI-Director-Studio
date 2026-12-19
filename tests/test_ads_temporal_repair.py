import pytest
from ads import temporal_repair as A, temporal as T, repair, project as P
from test_ads_temporal import prepare
from test_ads_m5 import _take, _png


def ready(tmp_path,monkeypatch,real=False):
    extract=T.VI.extract
    root,p,b=prepare(tmp_path,monkeypatch)
    P.add_item(p,"OB_LAMP","object","Lamp")
    P.add_version(root,p,"OB_LAMP",_png(tmp_path/"lamp.png",(250,199,54)),source="upload")
    P.approve(p,"OB_LAMP",1)
    for sid in ("S01","S02"):
        p["shots"][sid]["uses"].append(dict(item="OB_LAMP",role="object"))
    alt=_take(root,p,"S02",tmp_path,n="b")
    p["shots"]["S02"]["kept"]=b["n"]
    if real:
        monkeypatch.setattr(T.VI,"extract",extract)
        path=tmp_path/"pattern.mp4"
        result=T.C._run([T.C.find_ffmpeg(),"-v","error","-f","lavfi","-i",
                         "testsrc2=size=320x180:rate=24:duration=5","-an",str(path)],timeout=30)
        assert result.returncode==0
        for sid in ("S01","S02"):
            t=P.add_take(root,p,sid,str(path),inputs={})
            t.update(T.C.probe(str(path)))
            P.keep_take(p,sid,t["n"])
        b.update(n=t["n"],sha=t["sha256"])
    P.save(root,p)
    b.update(rev=p["rev"])
    def invoke(job,runner):
        count=len(job["files"])
        rows=[[dict(index=i,label="lamp",box=[.3,.3,.2,.3],score=.9)] for i in range(count)]
        scores=[[1 if i==j else .48 for i in range(count)] for j in range(count)]
        return dict(regions=rows,scores=scores,seconds=1)
    monkeypatch.setattr(T.VI,"invoke",invoke)
    result=T.inspect(root,b,None)
    b.update(index=1,query="",scan=result["report"]["key"])
    return root,p,b,alt


def defect(*args):
    return dict(verdict="defect",evidence="The brass guard is missing.",cause="design drift",
                correction="Restore the curved brass guard.",patch=True)


def test_same_take_plan_requires_the_real_saved_evidence(tmp_path,monkeypatch):
    root,p,b,alt=ready(tmp_path,monkeypatch)
    result=A.run(root,b,defect,"local")
    assert result==A.run(root,b,None,"local")
    plan=result["plan"]
    a,d=plan["pair"]
    assert a["id"]==d["id"]=="S02"
    assert a["frame"]<plan["start"]<=d["frame"]<plan["stop"]<=72
    assert 0<=plan["mask"]["left"]<plan["mask"]["right"]<=1
    request=dict(b,**plan,seed=1,temporal=dict(b,key=result["key"]))
    assert repair.prepare(root,p,request,"local")[0]["investigation"]==result["key"]
    with pytest.raises(P.Conflict):
        repair.prepare(root,p,dict(request,pair=[a,dict(d,x=.99)]),"local")
    with pytest.raises(P.Conflict):
        repair.prepare(root,p,request,"changed")
    with pytest.raises(ValueError):
        repair.prepare(root,p,dict(request,stop=120),"local")
    assert not P.load(root,p["name"]).get("frame_matches")


def test_cross_shot_preserves_previous_and_bounds_tracking(tmp_path,monkeypatch):
    root,p,b,_=ready(tmp_path,monkeypatch)
    result=A.run(root,dict(b,index=0),defect,"local")
    assert [s["id"] for s in result["plan"]["pair"]]==["S01","S02"]
    assert result["plan"]["start"]==0 and result["plan"]["stop"]==13
    assert P.load(root,p["name"])["shots"]["S02"]["kept"]==b["n"]


def test_investigation_ignores_client_media_and_rejects_stale_requests(tmp_path,monkeypatch):
    root,p,b,_=ready(tmp_path,monkeypatch)
    def inspect(system,brief,schema,images):
        assert len(images)==5 and all(images) and "malicious" not in brief
        return defect()
    A.run(root,dict(b,file="malicious",box=[0,0,1,1]),inspect,"test")
    for change in (dict(index=-1),dict(index=True),dict(item="CH_KESARI")):
        with pytest.raises(ValueError):
            A.run(root,dict(b,**change),defect,"test")
    for change in (dict(rev=-1),dict(scan="bad"),dict(sha="bad")):
        with pytest.raises(P.Conflict):
            A.run(root,dict(b,**change),defect,"test")


def test_candidate_review_never_creates_a_plan(tmp_path,monkeypatch):
    root,p,b,alt=ready(tmp_path,monkeypatch)
    request=dict(b,candidate=alt["n"],candidate_sha=alt["sha256"])
    def improved(system,brief,schema,images):
        assert len(images)==6
        return dict(defect(),verdict="improved")
    result=A.run(root,request,improved,"local")
    assert not result["plan"] and not result["opinion"]["correction"]
    assert result["candidate_frame"]==result["case"]["frame"]
    with pytest.raises(P.Conflict):
        A.run(root,dict(request,candidate_sha="old"),improved,"local")
    assert P.load(root,p["name"])["shots"]["S02"]["kept"]==b["n"]


@pytest.mark.parametrize("change",[dict(cause="lighting"),dict(verdict="uncertain"),dict(correction="")])
def test_ambiguous_evidence_cannot_draft(change):
    report=A.assess(lambda *a:dict(defect(),**change),{},[],False)
    assert report["verdict"]=="uncertain" and not report["patch"] and not report["correction"]


def test_gap_is_the_missing_sample_and_motion_is_trim_relative():
    report=dict(samples=[dict(id="S02",frame=i,regions=[dict(box=[.1]*4,track=1)]) for i in (12,23,36)],
                flags=[dict(reason="Detection gap",label="lamp",region=0,sample=2,prior=0)],
                marks=[dict(frame=3,reason="Sudden movement")])
    gap,motion=A.cases(dict(report=report,start=12,end=44,labels={"lamp":["OB_LAMP"]}))
    assert (gap["before"],gap["frame"],gap["after"])==(12,23,36)
    assert motion["frame"]==15 and motion["index"]==1


@pytest.mark.skipif(not T.C.find_ffmpeg(),reason="FFmpeg needed")
def test_tracked_repair_encodes_a_separate_draft(tmp_path,monkeypatch):
    from PIL import Image
    root,p,b,_=ready(tmp_path,monkeypatch,real=True)
    result=A.run(root,b,defect,"local")
    plan=result["plan"]
    request=dict(b,**plan,seed=1,temporal=dict(b,key=result["key"]))
    _,folder=repair.prepare(root,p,request,"local")
    # Stand in for the generated image. Exercise real source decoding, tracking and encoding.
    Image.new("RGB",(196,120),"green").save(folder/"edit.png")
    preview=repair.run(root,request,model="local")
    response=repair.run(root,dict(request,key=preview["key"],**plan["mask"]),True,"local")
    after=P.load(root,p["name"])
    assert T.C.kept(after,"S02")["sha256"]==b["sha"]
    draft=after["shots"]["S02"]["takes"][-1]
    assert draft["status"]=="draft" and draft["n"]==response["take"]
    assert draft["frames"]==120 and draft["sha256"]!=b["sha"]
    candidate=A.run(root,dict(b,candidate=draft["n"],candidate_sha=draft["sha256"],rev=after["rev"]),
                    lambda *a:dict(defect(),verdict="improved"),"local")
    assert candidate["candidate_frame"]==plan["pair"][1]["frame"]

