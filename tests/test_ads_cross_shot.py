import asyncio
import copy
import pytest
from PIL import Image,ImageDraw
from ads import project as P, still_review as R, cross_shot as X, conversation, links
from test_ads_quality_loop import setup,execute,vision


def png(shape):
    im=Image.new("L",(96,160))
    ImageDraw.Draw(im).polygon(shape,fill=255)
    buf=X.io.BytesIO()
    im.save(buf,format="PNG")
    return X.base64.b64encode(buf.getvalue()).decode("ascii")


def scene(tmp_path,monkeypatch):
    def review(*args):
        return dict(vision(*args),reported_issue=dict(result="match",evidence="Visible match"))
    root,p,b,runner,loop=setup(tmp_path,[review])
    sid="S03"
    base=tmp_path/"target.png"
    Image.new("RGB",(192,320),"#c0c0c0").save(base)
    v=P.add_still(root,p,sid,str(base),links.still_inputs(p,sid))
    P.approve_still(p,sid,v["n"])
    P.save(root,p)
    p=P.load(root,p["name"])
    b.update(id=sid,n=v["n"],sha256=v["sha256"],rev=p["rev"])
    proposal=conversation.suggest(root,dict(b,message="Match S03 Mili shirt from S01"),[],None,"local",runner)
    assert proposal["tool"]=="cross_shot" and not runner.jobs
    box=png([(6,6),(90,6),(90,155),(6,155)])
    triangle=png([(6,6),(90,6),(6,155)])
    row=dict(mask=box,crop=[10,20,110,220],score=.8)
    match=dict(regions=[[row],[row]],candidates=[dict(i=0,j=0,similarity=.86,support=.84,
        links=[[.1,.2,.3,.4,.8]]*10,coverage=box,verified=triangle)])
    monkeypatch.setattr(X.V,"inventory",lambda:({k:k for k in X.MODELS},{k:"fixture" for k in X.MODELS}))
    monkeypatch.setattr(X.V,"invoke",lambda *a:dict(match=match))
    card=X.plan(root,dict(b,**proposal["cross"]),runner)
    b.update(strategy="refine",guide=card["guide"],change=card["change"],reference="",confirm="REFINE_1",limit=1)
    b["key"]=loop.plan(b)["key"]
    return root,p,b,runner,loop,match


def test_cross_shot_uses_second_crop_and_locks_unmatched_pixels(tmp_path,monkeypatch):
    root,p,b,r,loop,_=scene(tmp_path,monkeypatch)
    async def check(name,job,images):
        assert len(images)==2 and job["revision"]["references"][0]["key"]=="shot:S01"
        with Image.open(images[1]) as crop:
            assert crop.size==(100,200)
        return dict(valid=True)
    r.check=check
    job=execute(loop,b)
    assert job["attempts"]==1 and job["history"][-1]["metrics"]["protected"],job
    still=P.load(root,p["name"])["shots"]["S03"]["still"]
    draft=still["versions"][-1]
    assert still["approved"]==1 and draft["status"]=="draft"
    assert draft["inputs"]["matches"]=={"S01":X.SQ.approved(p["shots"]["S01"]["still"])["sha256"]}
    with Image.open(X.VR.verified(root,p["name"],draft)) as result:
        assert result.getpixel((140,220))==(192,192,192)
        assert result.getpixel((40,60))==(50,80,40)


def test_match_is_bound_to_source_target_state_mask_and_confirmation(tmp_path,monkeypatch):
    root,p,b,r,loop,_=scene(tmp_path,monkeypatch)
    guide=b["guide"]
    for change in (dict(guide=dict(guide,mirror=True)),dict(guide=dict(guide,cross="../old")),
                   dict(reference="CH_MILI"),dict(guide=dict(guide,points=[])),dict(confirm="DRAFT"),
                   dict(guide=dict(guide,locks=[[[.2,.2],[.4,.2],[.4,.45]]]))):
        with pytest.raises((ValueError,P.Conflict)):
            asyncio.run(loop.start(dict(b,**change)))
    v=R.current(p,"S03",1)
    other=copy.deepcopy(p)
    other["shots"]["S01"]["still"]["approved"]=None
    with pytest.raises(ValueError):
        X.resolve(root,other,"S03",v,guide)
    with pytest.raises((ValueError,P.Conflict)):
        X.resolve(root,p,"S03",dict(v,sha256="swapped"),guide)
    with pytest.raises(ValueError):
        X.identity(p,"S03",v,"S03","CH_MILI","shirt")
    with pytest.raises(ValueError):
        X.identity(p,"S03",v,"S01","CH_OTHER","shirt")
    monkeypatch.setattr(X.SQ,"state",lambda p,s,i:(s,""))
    with pytest.raises(ValueError,match="state"):
        X.resolve(root,p,"S03",v,guide)
    assert not r.jobs


def test_ambiguous_or_weak_regions_are_not_matched(tmp_path,monkeypatch):
    *_,report=scene(tmp_path,monkeypatch)
    row=report["candidates"][0]
    for candidates in ([],[row,dict(row,similarity=.83)],[dict(row,support=.3)],[dict(row,links=[])]):
        with pytest.raises(ValueError):
            X.pick(dict(report,candidates=candidates))
