"""Anatomical repair and accessory continuity on disposable projects."""
import pytest
from PIL import Image,ImageChops,ImageOps

from ads import accessories as X, anatomy as A, director_mark as mark, mark_loop, project as P, shotruns as S
from ads import anatomical_repair as AR, still_review as R
from test_ads_anatomy import response,locate
from test_ads_interactions import scene
from test_ads_desktop_refs import Local
from test_ads_mark_loop import run


@pytest.fixture
def prepared(tmp_path):
    root,p,_ = scene(tmp_path)
    p["library"]["CH_TARA"]["descriptions"]={"FULL":"White shirt; a silver wristwatch on the left wrist."}
    P.save(root,p)
    runner = Local(tmp_path)
    job,images = S._still_job(root,p["name"],runner,dict(id="S01",seed=101))
    assert "exactly one wristwatch" in job["ideogram_caption"]
    assert job["evidence"]["accessories"][0]["side"]=="left"
    v = S.collect_still(root,p,job,images[0])
    P.save(root,p)
    c = R.context(p,"S01","local",v["n"])
    plan = c["anatomy"]
    spec = plan["wrists"][0]
    return root,p,runner,v,c,plan,spec


def detection(plan,spec,side):
    a,b,c,d = plan["body"]
    x,y = spec["positions"][side]["center"]
    return dict(label="wristwatch",score=.84,box=[(x-a)/(c-a)-.02,(y-b)/(d-b)-.015,.04,.03])


def test_design_identity_scope_and_negative_cues(tmp_path):
    _,p,_ = scene(tmp_path)
    it = p["library"]["CH_TARA"]
    it["description"]="A wristwatch on the left wrist; gold stud earrings; thin glasses."
    it["descriptions"]={}
    rows = X.designs(p,["CH_TARA","CH_TARA"])
    assert [r["kind"] for r in rows]==["wristwatch","earrings","glasses"]
    assert [r["kind"] for r in X.designs(p,["CH_TARA"],"Father removes his watch.")]==["earrings","glasses"]
    it["description"]="A girl watches the sky without glasses."
    assert X.designs(p,["CH_TARA"])==[]
    it["description"]="A thin bangle on the right wrist."
    assert X.designs(p,["CH_TARA"])[0]["side"]=="right"
    it["approved"]=None
    assert X.designs(p,["CH_TARA"])==[]


def test_locations_and_duplicate_removal(prepared):
    root,p,runner,v,c,plan,spec = prepared
    left,right = [detection(plan,spec,k) for k in ("left","right")]
    assert X.check(spec,plan,[left])["result"]=="match"
    assert X.check(spec,plan,[dict(left,score=.31)])["result"]=="unclear"
    extra = X.check(spec,plan,[left,right])
    assert extra["result"]=="discrepancy" and extra["target"]=="right"
    assert "Remove only" in extra["prompt"]
    assert extra["points"]==spec["positions"]["right"]["points"]
    assert not X.check(spec,plan,[])["points"]==extra["points"]
    p["library"]["CH_TARA"]["approved"]=1
    with pytest.raises(ValueError,match="reference changed"):
        X.reference(root,p,extra,runner)


def guided(prepared,monkeypatch):
    root,p,runner,v,c,plan,spec = prepared
    hands = locate(plan)
    after = False
    def locate_rows(*args):
        return hands+([detection(plan,spec,"left")] if after else [])
    monkeypatch.setattr(X.contact_review,"locate",locate_rows)
    monkeypatch.setattr(X,"reference",lambda *_:Image.new("RGB",(96,96),"navy"))
    def visual(system,user,schema,images):
        if "visible_in_first" in schema["properties"]:
            assert len(images)==2
            return dict(observation="Round white dial" if after else "Bare wrist",visible_in_first=after,
                        same_design=after,wrist_obscured=False,visible_difference="")
        return response(system,user,schema,images)
    report = R.compare(root,p,c,visual,runner=runner)
    R.write(root,p,c,report)
    row = report["anatomy"][-1]
    assert row["result"]=="discrepancy" and row["target"]=="left"
    b = dict(name=p["name"],created=p["created"],rev=p["rev"],id="S01",source="still",n=v["n"],sha=v["sha256"],
             points=row["points"],message=row["prompt"],problem=row["prompt"],confirm="AUTO_DRAFT",limit=1,
             guided=dict(key=c["key"],checked=report["checked"],index=len(report["anatomy"])-1))
    def generate(crop,message,folder,seed,reference):
        nonlocal after
        assert reference.getpixel((0,0))==(0,0,128)
        after = True
        return Image.new("RGB",crop.size,"blue")
    monkeypatch.setattr(mark,"generate",generate)
    loop = mark_loop.MarkLoop(root,lambda s,u,sc,images,**_:visual(s,u,sc,images),lambda:"local",runner)
    return loop,b


def test_automatic_watch_repair_preserves_outside_and_approval(prepared,monkeypatch):
    root,p,runner,v,c,plan,spec = prepared
    loop,b = guided(prepared,monkeypatch)
    original = Image.open(mark.resolve(root,b)[2]).convert("RGB")
    job = run(loop,b)
    assert job["status"]=="checked",job["message"]
    current = P.load(root,p["name"])
    still = current["shots"]["S01"]["still"]
    assert still["approved"]==p["shots"]["S01"]["still"]["approved"]
    draft = still["versions"][-1]
    assert draft["status"]=="draft" and draft["provenance"]["verified"]
    assert A.recorded_pose(current,"S01",draft)==plan
    result = Image.open(R.VR.verified(root,p["name"],draft)).convert("RGB")
    mask=mark.region(b["points"],original.size)[0]
    diff=ImageChops.difference(original,result)
    assert diff.getbbox() and not ImageChops.multiply(diff,ImageOps.invert(mask).convert("RGB")).getbbox()


def test_stale_report_and_modified_outline_refused(prepared,monkeypatch):
    root,p,runner,v,c,plan,spec = prepared
    _,b = guided(prepared,monkeypatch)
    for field in ("index","checked","key"):
        with pytest.raises(ValueError):
            AR.selection(root,p,dict(b,guided={**b["guided"],field:None}),"local")
    with pytest.raises(ValueError):
        AR.selection(root,p,dict(b,points=b["points"][1:]),"local")
    with pytest.raises(ValueError):
        AR.selection(root,p,dict(b,message="Change everything"),"local")


def test_outside_change_is_rejected(prepared,monkeypatch):
    loop,b = guided(prepared,monkeypatch)
    def spill(image,*args):
        result=image.copy()
        result.putpixel((0,0),(1,3,7))
        return result
    monkeypatch.setattr(mark,"render_patch",spill)
    job = run(loop,b)
    assert job["status"]=="error" and "outside" in job["message"] and not job.get("draft")


def test_contact_area_tracks_detected_hand_within_reach():
    row=dict(center=[.45,.56],reach=.5,points=[[.42,.54],[.46,.60],[.47,.54]])
    A._corroborate(row,[(.47,.55)],1)
    assert row["location"]=="nearby" and row["points"][0]==[.44,.53]


def test_ambiguous_detection_does_not_pass_or_auto_approve(prepared,monkeypatch):
    root,p,runner,v,c,plan,spec = prepared
    loop,b = guided(prepared,monkeypatch)
    monkeypatch.setattr(X.contact_review,"locate",lambda *_:locate(plan))
    job = run(loop,b)
    assert job["status"]=="review" and job["draft"]
    new = P.load(root,p["name"])["shots"]["S01"]["still"]["versions"][-1]
    assert not new["provenance"]["verified"] and new["status"]=="draft"


def test_duplicate_after_repair_is_discarded(prepared,monkeypatch):
    root,p,runner,v,c,plan,spec = prepared
    loop,b = guided(prepared,monkeypatch)
    both = [detection(plan,spec,side) for side in ("left","right")]
    monkeypatch.setattr(X.contact_review,"locate",lambda *_:locate(plan)+both)
    job = run(loop,b)
    assert job["status"]=="review" and not job.get("draft")
    assert job["attempts"][0]["verdict"]=="failed"
    assert P.load(root,p["name"])["shots"]["S01"]["still"]["versions"][-1]["n"]==v["n"]
