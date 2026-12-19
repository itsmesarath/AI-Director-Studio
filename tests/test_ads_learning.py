import copy
import pytest
from PIL import Image

from ads import learning as LE, project as P, predictive as PD, links as LK, shotruns as SR, visual_refs as VR
from test_ads_desktop_refs import with_still, Local
from test_ads_guard_routes import _calls
from test_ads_m4 import Runner


def request(p,v,action="prefer",sid="S01",**opts):
    return dict(name=p["name"],created=p["created"],rev=p["rev"],id=sid,n=v["n"],sha256=v["sha256"],
                action=action,**opts)


def candidates(tmp_path):
    root,p,v=with_still(tmp_path)
    sh=copy.deepcopy(p["shots"]["S03"])
    sh["id"]="S04"
    p["shots"]["S04"]=sh
    p["scenes"][0]["shots"].append("S04")
    other=tmp_path/"second.png"
    Image.new("RGB",(96,128),"yellow").save(other)
    w=P.add_still(root,p,"S03",str(other),LK.still_inputs(p,"S03"))
    P.approve_still(p,"S03",w["n"])
    return root,p,v,w


def test_preference_and_exclusion_never_change_approval(tmp_path):
    root,p,v,w=candidates(tmp_path)
    assert VR.match_frame(p,"S04")["id"]=="S03"
    LE.save(root,p,request(p,v))
    assert VR.match_frame(p,"S04")["basis"]=="preferred frame"
    assert VR.connections(p)["S04"][0]["source"]["id"]=="S01"
    LE.save(root,p,request(p,v,"pause"))
    assert VR.match_frame(p,"S04")["id"]=="S03"
    LE.save(root,p,request(p,v,"resume"))
    p["shots"]["S03"]["scene_master"]=w["sha256"]
    assert VR.match_frame(p,"S04")["id"]=="S03"
    with pytest.raises(ValueError):
        LE.save(root,p,request(p,w,"avoid","S03"))
    del p["shots"]["S03"]["scene_master"]
    LE.save(root,p,request(p,v,"avoid"))
    assert VR.match_frame(p,"S03") is None
    assert VR.connections(p)["S03"][0]["source"] is None
    assert p["shots"]["S01"]["still"]["approved"]==1
    LE.save(root,p,request(p,v,"forget"))
    assert VR.match_frame(p,"S03")["id"]=="S01"


def test_approved_edit_and_historical_success_never_bypass_compatibility(tmp_path):
    root,p,v,w=candidates(tmp_path)
    v["provenance"]["revision"]={"change":"One-time change in this shot."}
    assert VR.match_frame(p,"S04")["basis"]=="approved edit"
    del v["provenance"]["revision"]
    w["inputs"]["anchor"]=dict(id="S01",sha256=v["sha256"])
    assert VR.match_frame(p,"S04")["basis"]=="used in 1 approved shot"
    LE.save(root,p,request(p,w,"avoid","S03"))
    assert VR.match_frame(p,"S03") is None
    assert VR.match_frame(p,"S04")["id"]=="S01"
    p["shots"]["S04"]["continuity_intent"]={"transition":"time jump"}
    assert VR.match_frame(p,"S04") is None


def test_feedback_route_is_version_bound_and_persists_into_still_job(tmp_path):
    root,p,v=with_still(tmp_path)
    P.save(root,p)
    p=P.load(root,p["name"])
    runner=Local(tmp_path)
    b=request(p,v,item="CH_MILI",category="clothing",note="Preserve the marigold fabric")
    path="continuity/feedback"
    invalid,ok,stale=_calls(root,runner,tmp_path,[(path,dict(b,sha256="wrong")),(path,b),(path,b)])
    assert invalid[0]==409 and ok[0]==200 and stale[0]==409,(invalid,ok,stale)
    q=P.load(root,p["name"])
    before=copy.deepcopy(q)
    overview=LE.overview(root,dict(b,rev=q["rev"]))
    assert overview["feedback"]["note"]==b["note"]
    job,_=SR._still_job(root,q["name"],runner,dict(id="S03",engine="ideogram_46_dev",seed=12),start=True)
    assert b["note"] in job["standing_scale"] and job["evidence"]["lessons"][0]["origin"]=="S01"
    assert before==P.load(root,p["name"]) and not runner.jobs
    assert PD.report(q,"S03",plan={},source="accepted",engine="ideogram_46_dev")["lessons"]==[]


def test_feedback_respects_state_version_and_transition(tmp_path):
    root,p,v=with_still(tmp_path)
    LE.save(root,p,request(p,v,item="OB_LANTERN",category="prop"))
    def active():
        return PD.report(p,"S03",plan={},engine="ideogram_46_dev")["lessons"]
    assert active()
    sh=p["shots"]["S03"]
    sh["opens"]="The open paper lantern"
    assert not active()
    sh.pop("opens")
    sh["continuity_intent"]=dict(transition="reflection")
    assert not active()
    sh.pop("continuity_intent")
    p["library"]["OB_LANTERN"]["approved"]=None
    assert not active()


def test_visual_rejection_is_bound_to_matching_opening_and_resolved_by_keep(tmp_path):
    root,p,v=with_still(tmp_path)
    sh=p["shots"]["S01"]
    for n,reason in enumerate(["face","face","sound","shape","hands"],1):
        sh["takes"].append(dict(n=n,status="rejected",inputs={"still":v["sha256"] if n!=5 else "old"},reject_reason=reason))
    card=PD.report(p,"S01",opening=v)
    assert [r["reason"] for r in card["lessons"]]==["face","shape"]
    assert card["lessons"][0]["takes"]==[2,1]
    assert "facial features" in card["guidance"]
    assert not PD.report(p,"S01",opening=v,source="prompter")["lessons"]
    assert not PD.report(p,"S01",opening=v,refs=[dict(item="CH_MILI")])["lessons"]
    P.keep_take(p,"S01",4)
    assert not LE.recent_failures(sh)


def test_real_retry_prompt_respects_pause_and_resume(tmp_path):
    root,p,v=with_still(tmp_path)
    take=P.add_take(root,p,"S01",str(tmp_path/"source.png"),LK.clip_inputs(p,"S01"))
    SR.take_action(p,"S01",take["n"],"reject","face")
    P.save(root,p)
    runner=Runner(tmp_path)
    def prompt():
        job,*_=SR._clip_job(root,p["name"],runner,dict(id="S01",quality="preview",seed=12),start=True)
        return job["prompt"]
    assert LE.TAKES["face"] in prompt()
    for action in ("pause","resume"):
        q=P.load(root,p["name"])
        response,=_calls(root,runner,tmp_path,[("continuity/feedback",request(q,v,action))])
        assert response[0]==200
        assert (LE.TAKES["face"] in prompt())==(action=="resume")
    assert not runner.jobs


def test_draft_is_neutral_until_reviewed(tmp_path):
    root,p,v,w=candidates(tmp_path)
    p["shots"]["S03"]["still"]["approved"]=None
    w["status"]="draft"
    b=request(p,w,"prefer","S03")
    with pytest.raises(ValueError):
        LE.save(root,p,b)
    with pytest.raises(ValueError):
        LE.save(root,p,dict(b,action="avoid",item="CH_MILI",category="prop"))
    LE.save(root,p,dict(b,action="teach",item="CH_MILI",category="clothing",note="Yellow trim"))
    assert LE.rank(p,w)==0 and LE.feedback(w)["note"]=="Yellow trim"
    LE.save(root,p,dict(b,action="avoid",item="CH_MILI",category="age"))
    LE.save(root,p,dict(b,action="teach",item="CH_MILI",category="age",note="Keep the small hands"))
    assert LE.rank(p,w)==-1
    assert w["status"]=="draft"
    assert PD.report(p,"S03",plan={},engine="ideogram_46_dev")["lessons"][0]["reason"]=="age"
