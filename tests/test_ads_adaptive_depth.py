import asyncio
import io
import base64
import numpy as np
from PIL import Image,ImageDraw
import pytest
from ads import adaptive_depth as A, cross_shot as X, spatial_edit as E, project as P
from test_ads_refinement import ready,execute


def region(n=50):
    mask=Image.new("L",(96,160))
    ImageDraw.Draw(mask).rectangle((10,20,78,100),fill=255)
    return dict(label="Left sole",mask=X.encode(mask),kind="sole",target=[n]*3,tolerance=7.)


def test_recall_compares_pixels_across_png_encoders():
    a=region()["mask"]
    im=X.bitmap(a)
    buf=io.BytesIO()
    im.save(buf,format="PNG",compress_level=0)
    b=base64.b64encode(buf.getvalue()).decode()
    assert a!=b and A.same_mask(a,b)
    im.putpixel((0,0),255)
    assert not A.same_mask(a,X.encode(im))
    assert not A.same_mask(a,"invalid")


def test_dark_contact_excludes_bright_paving_and_does_not_cross_sides():
    rgb=np.full((120,120,3),200,dtype="uint8")
    shape=np.zeros((120,120),bool)
    shape[12:91,10:44]=shape[12:91,70:102]=True
    rgb[86:94,10:44]=[30,32,31]
    rgb[86:94,70:102]=[55,56,54]
    left,area=A.contact(rgb,shape,"left",.5)
    assert list(left)==[30,32,31] and not area[:,60:].any()
    assert list(A.contact(rgb,shape,"right",.5)[0])==[55,56,54]
    rgb[86:94]=230
    with pytest.raises(ValueError):
        A.contact(rgb,shape,"left",.5)


def test_balance_preserves_already_correct_region():
    r=region()
    base=Image.new("RGB",(192,320),(67,65,66))
    data=dict(regions=[r],before=A.assess(base,[r]))
    out=A.balance(base,Image.new("RGB",base.size,(26,30,31)),data)
    assert out.getpixel((1,1))==base.getpixel((1,1))
    after=A.assess(out,[r])
    assert A.progress(data["before"],after)=="within"
    assert A.balance(out,base,dict(data,before=after)).tobytes()==out.tobytes()


def test_retry_directions_are_bounded_and_no_lost_checks():
    reading=lambda val:A.assess(Image.new("RGB",(96,160),(val,)*3),[region()])
    assert A.retry_strength(reading(90),reading(70))>1
    assert A.retry_strength(reading(90),reading(25))<1
    assert A.progress(reading(80),reading(90))=="regressed"
    assert A.progress(reading(80),reading(65))=="improved"
    assert A.progress(reading(80),reading(80))=="unchanged"
    assert A.lost_checks({"camera":"match","prop":"unclear"},{"camera":"unclear","prop":"discrepancy"})==["camera","prop"]
    with pytest.raises(ValueError):
        A.progress(reading(90),[])


def test_correction_is_bound_to_matching_draft(monkeypatch):
    guide=dict(adaptive="a"*64,x=.5,y=.5,scale=1,mirror=False,points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    card=dict(guide=guide,n=3,sha256="b")
    monkeypatch.setattr(A,"plan",lambda *a:card)
    assert A.bind(None,None,"S03",card,guide)==card
    for new in [dict(guide,mirror=True),dict(guide,adaptive="a"),dict(guide,points=[])]:
        with pytest.raises(P.Conflict):
            A.bind(None,None,"S03",card,new)
    with pytest.raises(ValueError):
        E.validate(dict(guide,cross="a"*64),dict(width=640,height=1120))
    with pytest.raises(ValueError):
        A.M.area(guide,(96,160))


def test_approval_and_rejection_invalidate_adaptive_source():
    v=dict(n=2,status="draft",provenance=dict(revision=dict(parent=1,sha256="x",depth_guidance=dict(match="y"),spatial_edit=dict(depth_key="z"))))
    still=dict(approved=1,versions=[dict(n=1,sha256="x"),v])
    p=dict(shots=dict(S01=dict(still=still)))
    assert A.original(p,"S01","y")==v
    with pytest.raises(ValueError):
        A.original(p,"S01","new")
    v["status"]="rejected"
    with pytest.raises(ValueError):
        A.original(p,"S01","y")


def test_two_pass_loop_uses_same_anchor_and_respects_budget(tmp_path,monkeypatch):
    root,p,b,runner,loop=ready(tmp_path,["unclear","match"],2)
    v=A.SQ.approved(p["shots"]["S01"]["still"])
    r=region()
    guide=dict(adaptive="a"*64,x=.5,y=.5,scale=1,mirror=False,points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    before=A.assess(Image.new("RGB",(96,160),(80,)*3),[r])
    card=dict(guide=guide,n=v["n"],sha256=v["sha256"],change="Adjust sole",summary="Band",mask=r["mask"],
              before=before,correction=dict(regions=[r],before=before))
    monkeypatch.setattr(A,"plan",lambda *a:card)
    b.update(guide=guide,change=card["change"],reference="")
    b["key"]=loop.plan(b)["key"]
    with pytest.raises(ValueError):
        asyncio.run(loop.start(dict(b,limit=3,confirm="REFINE_3")))
    async def check(name,job,images):
        assert len(images)==1
        return dict(valid=True)
    runner.check=check
    values=iter([68,52])
    monkeypatch.setattr(A,"compare_file",lambda *a:A.assess(Image.new("RGB",(96,160),(next(values),)*3),[r]))
    job=execute(loop,b)
    assert job["attempts"]==2,job.get("message")
    a,b=job["history"][1:]
    assert a["anchor"]==b["anchor"]==1 and a["strength"]==1 and b["strength"]>1
    assert a["progress"]=="improved" and b["progress"]=="within"
    assert a["metrics"]["protected"] and b["metrics"]["protected"]
    assert P.load(root,p["name"])["shots"]["S01"]["still"]["approved"]==1
