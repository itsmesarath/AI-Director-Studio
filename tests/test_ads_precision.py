"""Precision edits on disposable stills with simulated detector masks."""
import base64

import pytest
from PIL import Image,ImageChops

from ads import director_mark as mark, precision, project as P
from test_ads_director_mark import source
from test_ads_mark_loop import setup_loop,run,response

OUTLINE=[[.1,.1],[.9,.1],[.9,.9],[.1,.9]]
WATCH=(80,120,110,150)


def detected(bounds=WATCH,score=.9):
    mask=Image.new("L",(192,320))
    mask.paste(255,bounds)
    x,y,r,d=bounds
    return dict(mask=base64.b64encode(mark.repair.png(mask)).decode(),
                box=[x/192,y/320,(r-x)/192,(d-y)/320],score=score)


def test_same_mask_for_retries_and_approved_source_preserved(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[
        dict(response("edit","First"),target="watch"),response("failed","Replace the red fabric","Red sleeve"),
        response("fixed"),response("fixed")])
    b.update(points=OUTLINE)
    seen=[]
    def find(image,box,target,runner,point):
        seen.append((target,point))
        return [detected(),detected(),detected((0,0,9,10))]
    monkeypatch.setattr(precision,"infer",find)
    _,_,src=mark.resolve(manager.root,b)
    job=run(manager,b)
    assert job["status"]=="checked" and len(calls)==2 and seen==[("watch",None)]
    assert job["focus"]["pixels"]==900 and job["focus"]["method"]=="automatic"
    still=P.load(manager.root,b["name"])["shots"]["S01"]["still"]
    assert still["approved"]==1 and len(still["versions"])==2
    v=still["versions"][-1]
    info=v["provenance"]["focus"]
    assert info["bounds"]==list(WATCH) and "overlay" not in info
    with Image.open(src) as orig, Image.open(mark.visual_refs.verified(manager.root,b["name"],v)) as draft:
        assert ImageChops.difference(orig.convert("RGB"),draft.convert("RGB")).getbbox()==WATCH


@pytest.mark.parametrize("rows",[
    [],[detected(score=.15)],[detected((0,0,36,45))],
    [detected(),detected((120,124,145,145))],
    [dict(detected(),box=[0,0,.1,.1])]])
def test_uncertain_detail_never_expands_to_lasso(tmp_path,monkeypatch,rows):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[dict(response("edit","First"),target="watch")])
    b.update(points=OUTLINE)
    monkeypatch.setattr(precision,"infer",lambda *args:rows)
    job=run(manager,b)
    assert job["status"]=="review" and "Pin" in job["message"] and not calls


def test_pin_clips_to_drag_radius_and_is_bound_to_source(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[dict(response("edit","First"),target="hand"),
        response("fixed"),dict(anatomy="plausible",digits="occluded",anatomy_observation="Natural wrist."),
        response("fixed")])
    b.update(points=OUTLINE)
    def find(image,box,target,runner,point):
        assert point==(96,144)
        return [detected(score=None)]
    monkeypatch.setattr(precision,"infer",find)
    pin=mark.run(manager.root,dict(b,op="pin",pin=[.5,.45],radius=.02))["focus"]
    b["focus"]=pin["token"]
    mask=mark.region(OUTLINE,(192,320))[0]
    focused,_,info=precision.restore(b,mask)
    # The drag reaches y=150, but the detected object ends at y=149.
    assert focused.getbbox()==(90,138,103,150) and info["radius"]==6
    assert precision.closeup(mask,focused).size==(448,448)
    for change in (dict(rev=999),dict(sha="other"),dict(points=OUTLINE[::-1]),dict(focus="expired")):
        with pytest.raises(P.Conflict):
            precision.restore(dict(b,**change),mask)
    job=run(manager,b)
    assert job["status"]=="checked" and job["focus"]["sha256"]==pin["sha256"] and len(calls)==1
    assert job["attempts"][0]["contact"]["status"]=="pass"


@pytest.mark.parametrize("pin,radius",[([.01,.01],0),([True,.5],0),([.5,.5],-1),([.5,.5],2)])
def test_invalid_pin_is_refused_before_inference(tmp_path,pin,radius):
    root,_,b=source(tmp_path)
    with pytest.raises(ValueError,match="inside|radius"):
        mark.run(root,dict(b,op="pin",points=OUTLINE,pin=pin,radius=radius))


def test_opt_out_keeps_the_whole_outline(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[dict(response("edit","First"),target="cuff"),
                                                     response("fixed"),response("fixed")])
    b["precision"]=False
    monkeypatch.setattr(precision,"infer",lambda *args:pytest.fail("Detection should be off"))
    job=run(manager,b)
    assert job["status"]=="checked" and "focus" not in job and len(calls)==1
