import copy
import pytest
from ads import compile as CP, emotion as E, project as P, performance as A, rehearsal as R
from test_ads_choreography import stage
from test_ads_guard_routes import _calls
from test_ads_desktop_refs import Local


def sequence(tmp_path):
    root,p,b=stage(tmp_path)
    p["shots"]["S01"]["cuts"][0].update(subject="Tara",action="Tara smiles at Mili.")
    P.save(root,p)
    b.update(rev=p["rev"])
    return root,p,b


def test_preview_apply_and_undo_both_tracks(tmp_path):
    root,p,b=sequence(tmp_path)
    def post(path,body):
        (code,d),=_calls(root,Local(tmp_path),tmp_path,[("cinema/emotion"+path,body)])
        assert code==200,d
        return d
    plan=post("",b)
    assert P.load(root,p["name"])["rev"]==b["rev"]
    first,last=plan["rows"]
    assert last["previous"]["key"]=="S01/0" and "tilts" in last["motion"]
    assert last["play"]["entry"]=="warmth" and "same small smile" in last["play"]["words"]
    assert post("/apply",dict(b,token=plan["token"]))["changed"]==2
    saved=P.load(root,p["name"])
    prompt=CP.clip_prompt(saved,"S03")["text"]
    assert last["play"]["words"] in prompt and last["motion"] in prompt
    assert R.build(saved,{})["rows"][-1]["performance"]==last["play"]
    b.update(rev=saved["rev"])
    review=post("",b)
    assert review["undo"] and not review["rows"]
    assert len(review["timeline"])==2 and all(r["readonly"] for r in review["timeline"])
    assert review["timeline"][-1]["previous"]["key"]=="S01/0"
    post("/apply",dict(b,undo=True))
    assert P.load(root,p["name"])["shots"]==p["shots"]


def test_preserve_manual_stale_locked_and_kept(tmp_path):
    root,p,b=sequence(tmp_path)
    q=A.preview(root,dict(b,id="S01",index=0),None,lambda:"")["play"]["cue"]
    A.save(p,dict(b,id="S01",index=0,cue=dict(q,expression="tears")))
    original=copy.deepcopy(p["shots"]["S01"])
    d=E._plan(p,E._rows(p),b,{})
    assert len(d["rows"])==1 and d["rows"][0]["play"]["entry"]=="tears"
    E.commit(p,dict(b,token=d["token"]))
    assert p["shots"]["S01"]==original
    p["shots"]["S01"]["cuts"][0]["action"]="Tara waves."
    assert "entry" not in A.saved_play(p,p["shots"]["S03"],0)
    assert not E._plan(p,E._rows(p),b,{})["rows"]
    p["shots"]["S03"]["kept"]=1
    assert not E._undoable(p)
    p["scenes"][0]["locked"]=True
    assert not E._plan(p,E._rows(p),b,{})["rows"]


def test_story_boundary_and_actor_separation(tmp_path):
    root,p,b=sequence(tmp_path)
    p["shots"]["S03"]["continuity_intent"]=dict(transition="time jump")
    row=E._plan(p,E._rows(p),b,{})["rows"][-1]
    assert row["motion"] and not row["previous"] and not row["play"]
    del p["shots"]["S03"]["continuity_intent"]
    p["shots"]["S01"]["cuts"][0].update(subject="Mili",action="Mili smiles.")
    assert not E._plan(p,E._rows(p),b,{})["rows"][-1]["play"]


def test_selection_rebuild_and_stale_review(tmp_path):
    root,p,b=sequence(tmp_path)
    plan=E.preview(root,b,None,lambda:"")
    with pytest.raises(ValueError):
        E.commit(p,dict(b,token=plan["token"],movement=False))
    with pytest.raises(P.Conflict):
        E.commit(p,dict(b,rev=0,token=plan["token"]))
    with pytest.raises(ValueError):
        E.commit(p,dict(b,token=plan["token"],answers={"S02/0":"tears"}))
    edit=dict(b,skip=["S01/0"],movement=False)
    plan=E.preview(root,edit,None,lambda:"")
    assert E.commit(p,dict(edit,token=plan["token"]))["changed"]==1
    assert "performance" not in p["shots"]["S01"]
    assert "choreography" not in p["shots"]["S03"]
    p["shots"]["S03"]["cuts"][0]["action"]="New ending"
    with pytest.raises(ValueError):
        E.commit(p,dict(b,undo=True))


def test_ai_evidence_and_revision_checks(tmp_path):
    root,p,b=sequence(tmp_path)
    ask=dict(b,ai=True,model="qwen")
    def reply(*args):
        return {"1":dict(cut="S03/0",evidence="hand in hand",emotion="relief",words="Injected")},{}
    d=E.preview(root,ask,reply,lambda:"qwen")
    assert d["answers"]=={"S03/0":"relief"}
    assert "Injected" not in str(d)
    assert d["rows"][-1]["play"]["cue"]["breath"]=="release"
    for patch in (dict(evidence="invented"),dict(emotion="tears"),dict(cut="S01/0")):
        def wrong(*args):
            data=reply()[0]
            data["1"].update(patch)
            return data
        with pytest.raises(ValueError):
            E.preview(root,ask,wrong,lambda:"qwen")
    def stale(*args):
        P.save(root,p)
        return reply()
    with pytest.raises(P.Conflict):
        E.preview(root,ask,stale,lambda:"qwen")


def test_new_transition_breaks_the_saved_link(tmp_path):
    root,p,b=sequence(tmp_path)
    d=E.preview(root,b,None,lambda:"")
    E.commit(p,dict(b,token=d["token"]))
    p["shots"]["S02"]["continuity_intent"]=dict(transition="new sequence")
    assert "entry" not in A.saved_play(p,p["shots"]["S03"],0)


def test_detail_gaze_and_reversal(tmp_path):
    root,p,b=sequence(tmp_path)
    c=p["shots"]["S03"]["cuts"][0]
    c.update(action="Tara looks down at Mili's hand.")
    rows=E._rows(p)
    assert rows[-1]["script"]["gaze"]=="script"
    d=E._plan(p,rows,b,{"S03/0":"sadness"})
    assert d["rows"][-1]["play"]["cue"]["expression"]=="neutral"
    c.update(action="Tara's eyes fill with tears.")
    d=E._plan(p,E._rows(p),b,{})
    assert d["rows"][-1]["play"]["cue"]["expression"]=="tears"
    assert d["rows"][-1]["warning"]
