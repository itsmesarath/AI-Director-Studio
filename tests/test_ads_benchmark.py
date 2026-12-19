import pytest
from ads import benchmark as BM, hand_review as HR, autofilm, project as P, links, cut
from test_ads_autofilm import setup, drive
from test_ads_m5 import _png


def test_history_first_decision_retries_and_stale_export(tmp_path,monkeypatch):
    service,b=setup(tmp_path)
    root,name=service.root,b["name"]
    p=P.load(root,name)
    first=dict(b,status="review",started=1,rows=[
        dict(kind="clip",id="S01",started=2,n=2,run="two",state="review",retry=dict(run="one",n=1)),
        dict(kind="still",id="S02",state="approved")])
    BM.archive(root,name,first)
    BM.archive(root,name,first)
    BM.archive(root,name,dict(first,started=2,created="other"))
    BM.archive(root,name,dict(first,started=3,status="done",scan={"verified":True},
                              rows=[dict(kind="clip",id="S01",n=2,started=3,state="approved")]))
    (BM.directory(root,name)/"bad.json").write_text("{")
    monkeypatch.setattr(BM.runlog,"read",lambda *a:[
        dict(id=k,target={"id":"S01"},status="done",seconds=n)
        for k,n in [("one",22),("two",32),("foreign",99)]])
    stats=BM.summarize(root,p)
    assert stats["verified"] and stats["passes"]==2
    assert stats["first"]["clip"]=={"tested":1,"passed":0}
    assert stats["first"]["still"]["tested"]==0
    assert stats["render_seconds"]==54 and stats["median_seconds"]==27
    assert stats["reviews"]==stats["retries"]==1
    assert BM.summarize(root,dict(p,rev=p["rev"]+1))["scan"] is None


@pytest.mark.parametrize("linked",[True,False])
def test_review_batch_stops_at_dependency_or_export(tmp_path,monkeypatch,linked):
    service,b=setup(tmp_path)
    calls=[]
    async def render(name,p,row,job):
        sid=row["id"]
        calls.append(sid)
        t=P.add_take(service.root,p,sid,_png(tmp_path/"clip.mp4",(10,20,len(calls))),
                     links.clip_inputs(p,sid),seed=len(calls))
        t.update(frames=124,width=1080,height=1920,audio=True)
        P.save(service.root,p)
        job["rev"]+=1
        return t["n"]
    monkeypatch.setattr(service,"_render",render)
    monkeypatch.setattr(autofilm,"clip",lambda manager,p,sid,n,job:["Review"] if sid=="S01" else [])
    if linked:
        monkeypatch.setattr(cut,"carry_plan",lambda p,sid:{"from":"S01"} if sid=="S02" else None)
    job=drive(service,dict(b,batch_review=True,retry=False))
    assert job["status"]=="review" and "export" not in job
    assert calls==(["S01"] if linked else ["S01","S02","S03"])
    assert P.load(service.root,b["name"])["shots"]["S01"]["kept"] is None


def test_hand_insert_is_not_a_wide_shot_or_an_unrelated_closeup():
    shot=dict(cuts=[dict(size="WS",action="Father holds her hand"),
                    dict(size="CU",action="The door opens")])
    assert not HR.detail(shot)
    shot["cuts"][1]["action"]="Child closes her hand around two fingers"
    assert not HR.detail(shot,opening=True)
    hand=HR.detail(shot)
    assert "two fingers" in hand["action"]
    for answer,expected in [({},"unclear"),(dict(anatomy="match",gesture="match"),"unclear"),
                            (dict(anatomy="defect",gesture="match",evidence="Only four digits"),"discrepancy"),
                            (dict(anatomy="match",gesture="defect",evidence="No contact"),"discrepancy"),
                            (dict(anatomy="match",gesture="match",evidence="Five digits and two held"),"match")]:
        assert HR.assessment(lambda *a:answer,["1","2","3"],hand,True)[0]==expected


def test_muting_is_reversible(tmp_path):
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    t=P.add_take(service.root,p,"S01",_png(tmp_path/"clip.mp4",(50,70,120)),
                 links.clip_inputs(p,"S01"),seed=4)
    t.update(frames=124,width=1080,height=1920,audio=True)
    P.keep_take(p,"S01",t["n"])
    p["cut"]={"lanes":[dict(n=1,on=True)]}
    cut.set_lane(p,1,mute_clips=True)
    assert not cut.edit_list(p)["clips"][0]["audio"]
    cut.set_lane(p,1,on=False)
    assert cut.edit_list(p)["clips"][0]["audio"]


def test_ending_guide_is_bound_to_shot_and_hash(tmp_path):
    from ads import shotruns
    from pathlib import Path
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    still=p["shots"]["S01"]["still"]
    v=P.add_still(service.root,p,"S01",_png(tmp_path/"pose.png",(22,36,64)),
                  inputs=links.still_inputs(p,"S01"),source="upload")
    for bad in [still["approved"],None,"../pose.png",False,"3.2",99999]:
        with pytest.raises(ValueError):
            shotruns.end_guide(service.root,p,"S01",bad)
    guide,path=shotruns.end_guide(service.root,p,"S01",v["n"])
    assert guide["sha256"]==v["sha256"]
    Path(path).write_bytes(b"modified")
    with pytest.raises(ValueError):
        shotruns.end_guide(service.root,p,"S01",v["n"])


def test_pi_h3_ending_uses_visible_frames():
    from ads.clipgraph import time_ending
    g={"9":{"inputs":{"length":124,"first_frame":["1",0],"last_frame":["2",0]}},
       "13":{"inputs":{"conditioning":["9",0]}}}
    with pytest.raises(ValueError):
        time_ending(g,124)
    assert "43" not in time_ending(g,123)
    time_ending(g,71)
    assert g["43"]["inputs"]["frame_idx"]==71 and g["43"]["inputs"]["image"]==["2",0]
    assert "last_frame" not in g["9"]["inputs"] and g["9"]["inputs"]["first_frame"]==["1",0]
    assert g["13"]["inputs"]["conditioning"]==["43",0]


def test_score_timing_and_current_scan(tmp_path,monkeypatch):
    from ads import film_qc as F
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    e=dict(recorded_rev=p["rev"],file="media/exports/review.mp4",
           edit=[dict(shot="S01",take=1,in_f=10,out_f=130,output_frames=144)])
    p["cut"]={"exports":[e]}
    row=F.timeline(e,144)[0]
    assert row["time_scale"]==1.2 and row["end"]==144 and row["offset"]==10
    report=dict(frames=144,marks=[dict(level=2,key="flag")],verification={"ok":True})
    monkeypatch.setattr(F,"run",lambda *a:dict(report=report))
    assert not BM.summarize(service.root,p)["verified"]
    report["done"]=["flag"]
    assert BM.summarize(service.root,p)["verified"]
    p["rev"]+=1
    assert not BM.summarize(service.root,p)["verified"]
