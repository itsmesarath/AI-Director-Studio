import copy
from pathlib import Path
import pytest
from ads import compile as CP, emotion as E, project as P, unified as U, rehearsal as R
from test_ads_choreography import stage
from test_ads_autonomous import prop
from test_ads_guard_routes import _calls
from test_ads_desktop_refs import Local


def direct(tmp_path):
    root,p,b=stage(tmp_path)
    b.update(answers={"S01/0":"carry","S03/0":"relief"},
             beats={"1":dict(cut="S03.1",move="approach",focus="")})
    return root,p,b,Local(tmp_path)


def test_combined_apply_and_undo_routes(tmp_path):
    root,p,b,runner=direct(tmp_path)
    def post(path,body):
        (code,d),=_calls(root,runner,tmp_path,[("cinema/direct"+path,body)])
        assert code==200,d
        return d
    d=post("",b)
    assert len(d["timeline"])==3 and len(d["visuals"])==3
    assert P.load(root,p["name"])==p
    assert d["visuals"]["S01"]["automatic"]
    assert d["visuals"]["S01"]["images"][0]["composite"]
    assert d["visuals"]["S03"]["guide"]=="Saved blocking"
    row=d["rows"][-1]
    assert row["key"]=="S03/0" and row["camera"]["camera"].startswith("slow push")
    assert post("/apply",dict(b,token=d["token"]))["changed"]==1
    saved=P.load(root,p["name"])
    prompt=CP.clip_prompt(saved,"S03")["text"]
    assert row["motion"] in prompt and row["play"]["words"] in prompt
    assert "slow push" in prompt
    assert saved["shots"]["S03"]["cuts"][0]["look"]==row["camera"]["look"]
    assert R.build(saved,{})["rows"][-1]["performance"]==row["play"]
    assert saved["shots"]["S03"]["blocking"]==p["shots"]["S03"]["blocking"]
    post("/apply",dict(b,rev=saved["rev"],undo=True))
    assert P.load(root,p["name"])["shots"]==p["shots"]


def test_ai_drives_both_from_one_validated_beat(tmp_path):
    root,p,b,runner=direct(tmp_path)
    calls=[]
    def chat(system,context,schema):
        calls.append(context)
        assert "move" in schema["properties"]["1"]["required"]
        return {"1":dict(cut="S03/0",evidence="hand in hand",emotion="relief",move="approach")}
    d=U.preview(root,dict(b,ai=True,model="local"),runner,chat,lambda:"local")
    assert len(calls)==1 and d["beats"]==b["beats"] and d["answers"]==b["answers"]
    assert d["token"]==U.preview(root,b,runner,None,lambda:"")["token"]
    b["beats"]["1"]["move"]="whip pan"
    with pytest.raises(ValueError):
        U.preview(root,b,runner,None,lambda:"")


def test_exclusions_and_camera_protections(tmp_path):
    root,p,b,runner=direct(tmp_path)
    for change in (dict(camera=False),dict(skip=["S03/0"])):
        body=dict(b,**change)
        d=U.preview(root,body,runner,None,lambda:"")
        if "skip" in body:
            with pytest.raises(ValueError):
                U.commit(root,p,dict(body,token=d["token"]),runner)
        else:
            assert not d["cameras"]["S03/0"]["changes"] and d["rows"][-1]["play"]
    sh=p["shots"]["S03"]
    for field in ("performance","choreography","previz"):
        sh[field]={"0":{}}
        assert not U._cameras(p,b,b["beats"])["S03/0"]["changes"]
        del sh[field]
    sh["cuts"][0]["look"]="Existing direction"
    assert not U._cameras(p,b,b["beats"])["S03/0"]["changes"]
    assert not U._cameras(p,b,b["beats"])["S01/0"]["changes"]


def test_recheck_files_and_revision_before_writing(tmp_path):
    root,p,b,runner=direct(tmp_path)
    d=U.preview(root,b,runner,None,lambda:"")
    before=copy.deepcopy(p)
    ref=d["visuals"]["S03"]["images"][0]["refs"][0]
    path=Path(P.folder(root,p["name"]))/ref["file"]
    path.write_bytes(b"changed")
    d2=U.preview(root,b,runner,None,lambda:"")
    assert any(r["code"]=="file" and r["stop"] for r in d2["visuals"]["S03"]["risks"])
    with pytest.raises(ValueError):
        U.commit(root,p,dict(b,token=d["token"]),runner)
    with pytest.raises(P.Conflict):
        U.commit(root,p,dict(b,rev=0,token=d2["token"]),runner)
    assert before==p


def test_prop_fix_preview_never_changes_library(tmp_path):
    root,p=prop(tmp_path)
    b={k:p[k] for k in ("name","created","rev")}
    d=U.preview(root,b,Local(tmp_path),None,lambda:"")
    card=d["visuals"]["S03"]
    assert card["fixes"][0]["action"]=="prepare" and card["fixes"][0]["state"]=="closed"
    assert P.load(root,p["name"])["library"]==p["library"]


def test_camera_only_undo_and_edit_conflict(tmp_path):
    root,p,b,runner=direct(tmp_path)
    b.update(movement=False,answers={})
    d=U.preview(root,b,runner,None,lambda:"")
    work=copy.deepcopy(p)
    U.commit(root,work,dict(b,token=d["token"]),runner)
    assert E._undoable(work)
    assert "performance" not in work["shots"]["S03"]
    U.commit(root,work,dict(b,undo=True),runner)
    assert work==p
    U.commit(root,work,dict(b,token=d["token"]),runner)
    work["shots"]["S03"]["cuts"][0]["look"]="My new look"
    with pytest.raises(ValueError):
        U.commit(root,work,dict(b,undo=True),runner)
