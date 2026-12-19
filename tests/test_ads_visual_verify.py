from pathlib import Path
import pytest
from ads import visual_verify as VV, vision26 as V, project as P, still_review as SR, adaptive_qc as A
from test_ads_vision26 import setup
from test_ads_adaptive_qc import sample


def target(label="hand",**kw):
    return dict(dict(label=label,frames=list(range(5)),grip=True,locked=True),**kw)


def box(x=.2,w=.15,h=.25,label="hand",i=0):
    return dict(box=[x,.2,w,h],label=label,index=i,score=.76)


def test_sampling_respects_view_and_opening_action(monkeypatch):
    monkeypatch.setattr(V,"reference_choices",lambda *a:[])
    sh=dict(opens="Father's hand is held open, palm up.")
    p=dict(shots=dict(S01=sh))
    hand=dict(size="CU",camera="static",action="Child's hand closes around two fingers and holds tight")
    views=[(5,25,hand),(25,50,dict(size="CU",camera="tilt",action="Rain boots hit the ground"))]
    first,second=VV.targets(p,"S01",views)
    assert first["grip"] and first["locked"] and first["frames"]==[5,10,15,19,24]
    assert second["label"]=="boot" and not second["locked"] and second["frames"][0]==25
    assert not VV.targets(p,"S01",[(0,1,hand)],True)[0]["grip"]
    hand["action"]+=" then lets go"
    assert not VV.targets(p,"S01",views)[0]["grip"]


def test_reference_must_belong_to_visible_subject(monkeypatch):
    p=dict(shots=dict(S01={}),library={"a":{"kind":"person"},"b":{"kind":"person"}})
    choices=[dict(id=k,name=k,query="shirt",changed=False) for k in ("a","b")]
    monkeypatch.setattr(V,"reference_choices",lambda *a:choices)
    shot=dict(size="CU",action="Wet sleeve")
    def plan():
        return VV.targets(p,"S01",[(0,30,shot)])[0]
    assert not plan()["ref"]
    shot["subject"]="b"
    assert plan()["ref"]["id"]=="b"
    choices[1]["changed"]=True
    with pytest.raises(P.Conflict):
        plan()


def test_contact_requires_two_sustained_detections_and_scripted_grip():
    groups={i:[box(),box(.71)] for i in range(5)}
    assert VV.measure(target(),groups,[])[1]
    assert not VV.measure(target(grip=False),groups,[])[1]
    groups[4]=[]
    assert not VV.measure(target(),groups,[])[1]
    groups[4]=[box(),box(.28)]
    assert not VV.measure(target(),groups,[])[1]
    groups[3]=groups[4]=[box(w=.05),box(.71,w=.05)]
    flags=VV.measure(target(),groups,[])[1]
    assert len(flags)==1 and "shrinks" in flags[0]


def test_lock_and_shape_need_multiple_signals():
    sizes={i:[box(w=.15 if i<3 else .04,h=.24 if i<3 else .1)] for i in range(5)}
    assert VV.measure(target(),sizes,[])[1]
    assert not VV.measure(target(locked=False),sizes,[])[1]
    sizes[4]=[]
    assert not VV.measure(target(),sizes,[])[1]
    prop={i:[box(w=.15 if i<3 else .32,label="umbrella",i=i)] for i in range(5)}
    t=target("umbrella",grip=False)
    assert VV.measure(t,prop,[[.3]*5]*5)[1]
    assert not VV.measure(t,prop,[[.89]*5]*5)[1]
    prop[3].append(box(.5,label="umbrella"))
    assert not VV.measure(t,prop,[[.3]*5]*5)[1]


def test_occlusion_is_not_a_finger_count_or_proof_of_contact():
    result=dict(observation="The wrist partly hides the thumb",digits="hidden",detail="consistent",contact="as directed")
    assert not VV.interpret(result,target())[0]
    assert VV.interpret(dict(result,digits="fewer than five"),target())[0]
    assert VV.interpret(dict(result,contact="unclear"),target())[0]
    assert "contact" not in VV.schema(target(grip=False))["properties"]
    assert "wrong prop" not in VV.schema(target("shirt"))["properties"]["detail"]["enum"]
    with pytest.raises(ValueError):
        VV.interpret({},target())


def test_manual_check_is_bound_to_source_and_no_mutation(tmp_path,monkeypatch):
    root,p,b=setup(tmp_path)
    b.update(action="verify",item="CH_MILI")
    monkeypatch.setattr(V,"inventory",lambda:({"grounding":"a","dino":"b"},{}))
    def worker(job,runner):
        assert len(job["files"])==1 and Path(job["files"][0]).is_file()
        return dict(regions=[[]],scores=[],errors={})
    monkeypatch.setattr(V,"invoke",worker)
    def reviewer(system,brief,schema,images):
        assert len(images)==3
        return dict(observation="The garment is visible.",detail="consistent")
    c=V.inspect(root,b,None,reviewer,"local")["checks"][0]
    assert c["examples"][0]["image"] and not c["matches"] and c["metrics"]
    assert P.load(root,b["name"])==p
    with pytest.raises(P.Conflict):
        V.inspect(root,dict(b,sha="old"),None,reviewer,"local")
    with pytest.raises(ValueError):
        V.inspect(root,dict(b,item="../other"),None,reviewer,"local")
    def edited(*args):
        P.save(root,p)
        return reviewer(*args)
    with pytest.raises(P.Conflict):
        V.inspect(root,b,None,edited,"local")
    assert not SR.LOCK.locked()


def test_review_failure_never_converts_to_approval_or_retry(tmp_path,monkeypatch):
    service,p,t=sample(tmp_path)
    monkeypatch.setattr(A.T,"check",lambda *a,**kw:dict(measured=True,lines=[]))
    t["inputs"]={}
    monkeypatch.setattr(A,"visual_check",lambda *a:None)
    def fail(*a,**kw):
        raise ValueError("Detector offline")
    monkeypatch.setattr(VV,"verify",fail)
    d=A.review(service.root,p,"S01",t,True,False,service.runner)
    assert not d.retryable and "Detector offline" in d.notes[0]
    assert not SR.LOCK.locked()
    assert not A.review(service.root,p,"S01",t,None,False,service.runner).notes


def test_visual_conflict_stays_visible(tmp_path,monkeypatch):
    service,p,t=sample(tmp_path)
    monkeypatch.setattr(A.T,"check",lambda *a,**kw:dict(measured=True,lines=[]))
    t["inputs"]={}
    monkeypatch.setattr(A,"visual_check",lambda *a:a[-1].flag("First check disagrees",False))
    def clear(*args,**kw):
        assert not kw["priority_only"]
        return [dict(flags=[],observation="No obvious change")]
    monkeypatch.setattr(VV,"verify",clear)
    d=A.review(service.root,p,"S01",t,True,False,service.runner)
    assert d.notes==["First check disagrees"] and d.details and not d.retryable

