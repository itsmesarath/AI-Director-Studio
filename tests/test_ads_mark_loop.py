"""Automatic outline repair on disposable projects, no network or GPU."""
import threading
import time

import pytest
from PIL import Image,ImageChops,ImageOps

from ads import director_mark as mark, mark_loop as loop, project as P
from test_ads_director_mark import source


def response(verdict,prompt="",defect=""):
    return dict(verdict=verdict,evidence="I see "+verdict,instruction=prompt,remaining_defect=defect,preserved=True)


def setup_loop(tmp_path,monkeypatch,reviews):
    root,p,b=source(tmp_path)
    b.update(confirm="AUTO_DRAFT",problem=b["message"],limit=3)
    calls=[]
    def infer(system,user,schema,images,expected_model,ranking):
        assert ranking and expected_model=="local" and len(images) in (0,1,2)
        if "subjects" in schema["properties"]:
            assert len(images)==1 and b["problem"] not in user and "scripted_action" not in user
            return {k:"visible detail" for k in schema["properties"]}
        if "unsuccessful_prompt" in user:
            assert not images and b["problem"] in user
            assert "Detached hand" not in user
            return response("edit","Move the button slightly higher" if "Button too low" in user else "Replace the red fabric")
        if "preserved" in schema["properties"]:
            assert not images and "scripted_action" not in user and "visible detail" in user
        assert b["problem"] in user
        return reviews.pop(0),{}
    def generate(crop,message,folder,seed):
        calls.append((message,crop.getpixel((68,68))))
        return Image.new("RGB",crop.size,("blue","green","red")[len(calls)-1])
    monkeypatch.setattr(mark,"generate",generate)
    return loop.MarkLoop(root,infer,lambda:"local"),b,calls


def finish(manager,b):
    until=time.monotonic()+8
    while manager.busy(b["name"]) and time.monotonic()<until:
        time.sleep(.01)
    assert not manager.busy(b["name"])
    return manager.status(b)


def run(manager,b):
    manager.start(b)
    return finish(manager,b)


def test_failed_retry_verified_one_draft_and_no_outside_change(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[
        response("edit","First"),response("failed","Replace the red fabric","Red sleeve"),
        response("fixed"),response("fixed")])
    _,_,src=mark.resolve(manager.root,b)
    job=run(manager,b)
    assert job["status"]=="checked" and job["selected"]==2
    assert [a[0] for a in calls]==["First","Replace the red fabric"] and calls[0][1]==calls[1][1]
    p=P.load(manager.root,b["name"])
    still=p["shots"]["S01"]["still"]
    assert still["approved"]==1 and len(still["versions"])==2
    v=still["versions"][-1]
    assert v["provenance"]["verified"] and len(v["provenance"]["attempts"])==2
    with Image.open(src) as original, Image.open(mark.visual_refs.verified(manager.root,b["name"],v)) as final:
        delta=ImageChops.difference(original.convert("RGB"),final.convert("RGB"))
        mask=mark.region(b["points"],original.size)[0]
        assert delta.getbbox() and not ImageChops.multiply(delta,ImageOps.invert(mask).convert("RGB")).getbbox()


@pytest.mark.parametrize("final",["unsure","wider","failed"])
def test_failed_second_check_cannot_pass(tmp_path,monkeypatch,final):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[
        response("edit","First"),response("fixed"),response(final)])
    job=run(manager,b)
    assert job["status"]=="review" and "draft" not in job and len(calls)==1


@pytest.mark.parametrize("verdict",["unsure","wider","invalid"])
def test_uncertain_plan_stops_before_render(tmp_path,monkeypatch,verdict):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response(verdict,"Draw sleeve")])
    job=run(manager,b)
    assert job["status"]=="review" and not calls and "draft" not in job


def test_preserves_first_improvement_and_stops_repeated_suggestion(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","Change the cuff"),
        response("improved"),response("retry","Move the button slightly higher","Button too low"),
        response("improved"),response("retry","Move the button slightly higher.","Button too low")])
    job=run(manager,b)
    assert len(calls)==2 and job["status"]=="review" and job["selected"]==1
    assert job["attempts"][1]["base"]==1
    v=P.load(manager.root,b["name"])["shots"]["S01"]["still"]["versions"][-1]
    assert v["provenance"]["selected"]==1 and not v["provenance"]["verified"]


def test_stop_during_render_prevents_retry_and_commit(tmp_path,monkeypatch):
    manager,b,_=setup_loop(tmp_path,monkeypatch,[response("edit","First")])
    started=threading.Event()
    release=threading.Event()
    def generate(crop,*args):
        started.set()
        release.wait(5)
        return Image.new("RGB",crop.size,"blue")
    monkeypatch.setattr(mark,"generate",generate)
    job=manager.start(b)
    try:
        assert started.wait(3)
        with pytest.raises(ValueError):
            manager.start(b)
        with pytest.raises(ValueError):
            manager.stop(dict(job,token="different"))
        assert manager.stop(job)["stopping"]
    finally:
        release.set()
    assert finish(manager,b)["status"]=="stopped"
    mark.resolve(manager.root,b)


def test_stale_edit_and_limit_guard(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","First")])
    for overrides in [dict(limit=4),dict(limit=True),dict(confirm="DRAFT"),dict(source="clip")]:
        with pytest.raises(ValueError):
            manager.start(dict(b,**overrides))
    def generate(crop,*args):
        P.save(manager.root,P.load(manager.root,b["name"]))
        return Image.new("RGB",crop.size,"green")
    monkeypatch.setattr(mark,"generate",generate)
    assert run(manager,b)["status"]=="error"
    assert len(P.load(manager.root,b["name"])["shots"]["S01"]["still"]["versions"])==1


def test_manual_instruction_and_single_render_cap(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","Proposed"),
        response("failed","Retry in blue","The sleeve is grey")])
    job=run(manager,dict(b,message="My change",limit=1))
    assert len(calls)==1 and calls[0][0]=="My change" and job["status"]=="review"


def test_false_positive_with_missing_contact_is_discarded(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","First"),response("fixed"),
        dict(response("retry","Keep the joined hands","Detached hand"),preserved=False),
        response("fixed"),response("fixed")])
    job=run(manager,b)
    assert job["attempts"][0]["verdict"]=="failed" and job["attempts"][1]["base"] is None
    assert job["selected"]==2 and calls[1][1]==calls[0][1]


def test_library_auto_repair_keeps_original_and_source(tmp_path,monkeypatch):
    manager,b,_=setup_loop(tmp_path,monkeypatch,[response("edit","Fix"),response("fixed"),response("fixed")])
    p=P.load(manager.root,b["name"])
    P.add_item(p,"CH_NEW","person","New")
    v=P.add_version(manager.root,p,"CH_NEW",str(tmp_path/"source.png"),"studio")
    P.approve(p,"CH_NEW",v["n"])
    P.save(manager.root,p)
    b.update(source="library",id="CH_NEW",n=v["n"],sha=v["sha256"],rev=P.load(manager.root,b["name"])["rev"])
    assert run(manager,b)["status"]=="checked"
    item=P.load(manager.root,b["name"])["library"]["CH_NEW"]
    assert item["approved"]==1 and item["versions"][-1]["status"]=="draft"


def test_reviewer_change_stops_before_render(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","First")])
    versions=iter(["local","local","other"])
    manager.reviewer=lambda:next(versions)
    assert run(manager,b)["status"]=="error" and not calls
