import asyncio
from pathlib import Path
import pytest
from PIL import Image
from ads import character_identity as C, project as P, model_router as MR, shotruns as SR
from ads import sequence as SQ, links as LK, conversation
from test_ads_blocking import _ready
from test_ads_desktop_refs import Local

ID="CH_MILI"


class Render(Local):
    async def start(self,name,job,images):
        assert len(images)==1 and job["engine"]==C.ENGINE and job["revision"]
        assert Path(images[0]).exists()
        pid=await super().start(name,job,images)
        path=self.out/(pid+".png")
        Image.new("RGB",(256,384),(90,self.started,20)).save(path)
        self.jobs[pid]["file"]=str(path)
        return pid


def setup(tmp_path):
    root,p=_ready(tmp_path)
    sh=p["shots"]["S01"]
    sh["uses"]=[u for u in sh["uses"] if u["item"] in ("PL_HOLLOW_NIGHT",ID)]
    sh["opens"]="Mili stands in profile."
    sh["cuts"][0]["action"]=sh["opens"]
    P.save(root,p)
    return C.Studio(root,Render(tmp_path)),p


def request(s,p,**kw):
    d=s.card(p,ID)
    return dict({k:d[k] for k in ("name","id","created","rev","sha256","n")},**kw)


def render(s,p,*views):
    async def go():
        b=request(s,p,views=list(views),confirm="RENDER_CHARACTER_VIEWS")
        s.start(p,b)
        with pytest.raises(ValueError,match="current character"):
            s.start(p,b)
        await s.task
        assert s.job["done"]==len(views),s.job
    asyncio.run(go())
    return P.load(s.root,p["name"])


def select(s,p,op="approve"):
    row=next(x for x in s.card(p,ID)["rows"] if x["key"]=="profile")
    v=row["versions"][-1]
    b=request(s,p,op=op,view=row["key"],version=v["n"],view_sha=v["sha256"])
    C.decide(s.root,b)
    with pytest.raises(P.Conflict):
        C.decide(s.root,b)
    return P.load(s.root,p["name"])


def test_reference_end_to_end(tmp_path):
    s,p=setup(tmp_path)
    original=SQ.approved(p["library"][ID])
    p=render(s,p,"profile","back")
    assert SQ.approved(p["library"][ID])==original and not C.active(p["library"][ID],"profile")
    assert C.wanted(p,"S01",ID)=="profile"
    p=select(s,p)
    ref=C.active(p["library"][ID],"profile")
    body=dict(id="S01",engine=C.ENGINE)
    job,images=SR._still_job(s.root,p["name"],s.runner,body)
    assert job["identity_views"][0]["sha256"]==ref["sha256"]
    assert P.sha256_file(images[-1])==ref["sha256"] and "profile" in job["ideogram_caption"].lower()
    assert len(images)<=4
    still=SR.collect_still(s.root,p,job,images[0])
    P.save(s.root,p)
    p=select(s,p,"unlink")
    assert any("profile" in msg for msg in LK._still_reasons(p,"S01",still["inputs"]))
    assert not C.active(p["library"][ID],"profile")


def test_parent_and_capacity(tmp_path):
    s,p=setup(tmp_path)
    p=select(s,render(s,p,"profile"))
    p=render(s,p,"profile")
    it=p["library"][ID]
    assert C.active(it,"profile")["n"]==1
    plan={"inputs":[dict(item=ID,**SQ.approved(it))]}
    C.support(p,"S01",plan,1)
    assert not plan.get("support")
    C.support(p,"S01",plan,4)
    C.support(p,"S01",plan,4)
    assert len(plan["support"])==1
    it["approved"]=1
    assert C.active(it,"profile") is None
    assert not any(r["versions"] for r in s.card(p,ID)["rows"])


def test_guarded_actions(tmp_path):
    s,p=setup(tmp_path)
    b=request(s,p,views=["hands"])
    with pytest.raises(PermissionError):
        s.start(p,b)
    b.update(confirm="RENDER_CHARACTER_VIEWS")
    for bad in ([],["hands","hands"],["../file"],[{}],"front"):
        with pytest.raises(ValueError):
            s.start(p,dict(b,views=bad))
    with pytest.raises(P.Conflict):
        s.start(p,dict(b,sha256="wrong"))
    p["library"][ID]["locked"]=True
    with pytest.raises(ValueError,match="Unlock"):
        s.start(p,b)
    assert not s.runner.started


def test_pause_and_failed_reference(tmp_path):
    s,p=setup(tmp_path)
    async def pause():
        s.start(p,request(s,p,views=["hands"],confirm="RENDER_CHARACTER_VIEWS"))
        s.job["pause"]=True
        await s.task
        assert s.job["done"]==0 and not s.runner.started
    asyncio.run(pause())
    p=render(s,p,"profile")
    v=p["library"][ID]["identity_views"]["profile"]["versions"][0]
    (Path(s.root)/p["name"]/v["file"]).write_bytes(b"corrupt")
    with pytest.raises((ValueError,P.Conflict)):
        select(s,p)


def test_detail_owner_and_agent(tmp_path):
    root,p=_ready(tmp_path)
    sh=p["shots"]["S01"]
    sh["opens"]="Mili's small left hand reaches toward Tara's bright yellow boots."
    sh["cuts"][0].update(size="CU",framing="CU")
    assert C.wanted(p,"S01",ID)=="hands"
    assert C.wanted(p,"S01","CH_TARA")=="footwear"
    P.save(root,p)
    out=conversation.suggest(root,dict(name=p["name"],created=p["created"],rev=p["rev"],
        message="Open Character Identity for Mili"),[],None,MR.SMALL)
    assert out["character"]==ID and out["tool"]=="character_identity"


def test_original_detail_draft(tmp_path):
    s,p=setup(tmp_path)
    b=request(s,p,view="hands",region=[.1,.37,.8,.27])
    for bad in (dict(b,region=[0,0,1,2]),dict(b,view="profile")):
        with pytest.raises(ValueError):
            s.crop(bad)
    s.crop(b)
    p=P.load(s.root,p["name"])
    row=next(x for x in s.card(p,ID)["rows"] if x["key"]=="hands")
    v=row["versions"][0]
    assert v["region"]==b["region"] and not row["approved"] and not s.runner.started
    with Image.open(Path(s.root)/p["name"]/v["file"]) as thumb:
        assert thumb.size==(614,363)


def test_one_message_choice():
    pref=dict(available=[MR.LARGE,MR.SMALL],adaptive=True,model=MR.SMALL)
    memory=dict(commit_free=40,vram_free=13,ram_free=15)
    assert MR.agent_choice(MR.LARGE,pref,memory)==MR.LARGE
    assert MR.route(pref,"reasoning",memory)[0]==MR.SMALL
    for m in (None,dict(memory,ram_free=4),dict(memory,commit_free=12),dict(memory,vram_free=0)):
        with pytest.raises(ValueError):
            MR.agent_choice(MR.LARGE,pref,m)
    with pytest.raises(ValueError):
        MR.agent_choice("unsafe",pref,memory)
