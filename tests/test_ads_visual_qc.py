import json
from PIL import Image,ImageDraw
import pytest
from ads import visual_qc as qc, director_mark as mark, conversation, project as P
from test_ads_director_mark import source
from test_ads_mark_loop import setup_loop,run,response

def solid(color):
    return Image.new("RGB",(160,240),color)

def check(**kw):
    return dict(anatomy="pass",joins="pass",framing="pass",evidence="fabric extends to frame",defect="",**kw)

def test_shaded_edge_cannot_pass_on_model_confidence_alone():
    mask=Image.new("L",(160,240),255)
    ref=solid((45,62,88))
    ImageDraw.Draw(ref).rectangle((80,0,159,239),fill=(160,170,208))
    bad=solid("gray")
    report=qc.audit(lambda *a,**k:check(),"local",bad,mask,"top",ref)
    assert report["status"]=="failed" and report["colour_match_percent"]==0 and "top" in report["defect"]
    assert qc.audit(lambda *a,**k:check(),"local",ref,mask,"top",ref)["status"]=="pass"

@pytest.mark.parametrize("edge",qc.EDGES)
def test_requested_edge_must_change(edge):
    im=solid("white")
    mask=Image.new("L",im.size,255)
    result=qc.edge_test(im,mask,edge,original=im)
    assert result["changed_percent"]==0 and "issue" in result
    assert "issue" not in qc.edge_test(im,mask,edge,original=solid("navy"))

def test_ambiguous_evidence_stops_selection_and_outside_pixel_is_rejected():
    im=solid("white")
    mask=Image.new("L",im.size)
    ImageDraw.Draw(mask).rectangle((12,12,100,100),fill=255)
    assert qc.audit(lambda *a,**k:{},"local",im,mask)["status"]=="unclear"
    other=im.copy()
    other.putpixel((0,0),(255,255,254))
    with pytest.raises(ValueError,match="outside"):qc.locked(im,other,mask)
    with pytest.raises(ValueError,match="Extend"):qc.validate(mask,"top")
    with pytest.raises(ValueError,match="valid"):qc.validate(mask,"bogus")

def test_reader_rechecks_exact_version_without_editing(tmp_path):
    root,p,b=source(tmp_path)
    def infer(s,u,schema,images,**kwargs):
        assert len(images)==2 and b["message"] not in u
        return check()
    q=conversation.suggest(root,dict(b,message="Check visual quality S01 v1"),[],infer,"local")
    assert q["tool"]=="visual_quality" and q["quality"]["status"]=="pass"
    assert P.load(root,p["name"])==p

def test_full_frame_is_independent_and_reaches_blind_auditor(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","First"),response("fixed"),response("fixed")])
    old=manager.infer
    def infer(s,u,schema,**kw):
        if "joins" in schema["properties"]:
            assert b["message"] not in u and len(kw["images"])==2
            return check()
        if "preserved" in schema["properties"]:
            assert json.loads(u)["full_frame_observations"]=="fabric extends to frame"
        return old(s,u,schema,**kw)
    manager.infer=infer
    j=run(manager,dict(b,quality=True))
    assert j["status"]=="checked" and j["attempts"][0]["quality"]["changed_bounds"]

def test_defect_retry_uses_original_and_stops_at_bound(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","First")])
    old=manager.infer
    def infer(s,u,schema,**kw):
        if "joins" in schema["properties"]:
            return dict(check(),joins="defect",defect="double hem")
        if "unsuccessful_prompt" in u:
            assert json.loads(u)["avoid_repeating"]=="double hem"
        return old(s,u,schema,**kw)
    manager.infer=infer
    j=run(manager,dict(b,quality=True,limit=2))
    assert j["status"]=="review" and "draft" not in j
    assert len(calls)==2 and calls[0][1]==calls[1][1] and j["selected"] is None

def test_edge_guard_reaches_real_planner_and_retry_input(tmp_path,monkeypatch):
    manager,b,calls=setup_loop(tmp_path,monkeypatch,[response("edit","Continue cloth"),response("fixed"),response("fixed")])
    old=manager.infer
    def infer(s,u,schema,**kw):
        if "joins" in schema["properties"]:return check()
        if "subjects" not in schema["properties"]:
            assert json.loads(u)["required_edge"]=="top"
        return old(s,u,schema,**kw)
    manager.infer=infer
    b.update(points=[[0,0],[1,0],[1,.5],[0,.5]],edge="top")
    j=run(manager,b)
    assert j["status"]=="checked" and "top edge" in calls[0][0],j["message"]
    assert j["attempts"][0]["quality"]["changed_percent"]>90

def test_half_of_uniform_hue_missing_vetoes_pass():
    mask=Image.new("L",(160,240),255)
    ref=solid((40,60,95))
    other=ref.copy()
    ImageDraw.Draw(other).rectangle((0,0,79,239),fill=(65,65,65))
    q=qc.edge_test(other,mask,"top",ref)
    assert q["colour_match_percent"]==50 and "issue" in q
