import asyncio
import pytest
from ads import visual_repair as R, adaptive_qc as A, visual_verify as V, project as P, cut as C
from ads import autofilm as F, links as L, production as PROD, shotruns as SR
from test_ads_autofilm import setup,drive
from test_ads_adaptive_qc import sample
from test_ads_m5 import _png


def check(**kw):
    return dict(dict(view=1,frames=[0,24,48,72,119],label="hand",signals=[],flags=[],
                     matches=5,finding="unclear",contact="unclear"),**kw)


def test_clip_plan_requires_corroboration_and_respects_locked_inputs(tmp_path):
    service,p,t=sample(tmp_path)
    t["provenance"]["prompt_source"]="built"
    d=A.Decision()
    d.details=[check(contact="wrong grip")]
    assert not R.clip_fix(p,"S01",t,d)
    d.hand_defects.add(1)
    assert R.clip_fix(p,"S01",t,d)["reason"]=="hand contact"
    d.details=[check(item="A",finding="wrong wardrobe",label="shirt")]
    d.finding=(2,"costume")
    assert not R.clip_fix(p,"S01",t,d)
    d.finding=(1,"costume")
    assert R.clip_fix(p,"S01",t,d)["reason"]=="costume"
    d.details.append(check(signals=["framing"]))
    assert not R.clip_fix(p,"S01",t,d)
    d.details.pop()
    for change in (dict(inputs={}),dict(status="rejected"),dict(carry={"frames":2}),dict(provenance={"prompt_source":"edited"})):
        assert not R.clip_fix(p,"S01",dict(t,**change),d)


def test_cut_must_actually_be_missing(tmp_path):
    service,p,t=sample(tmp_path)
    t["provenance"]["prompt_source"]="built"
    p["shots"]["S01"]["cuts"]=[dict(start=0),dict(start=2)]
    d=A.Decision()
    d.details=[check(view=2,frames=[48,91,119],signals=["unseen grip"],matches=0)]
    fix=R.clip_fix(p,"S01",t,d)
    assert fix["reason"]=="missing view" and (fix["start"],fix["stop"])==(48,120)
    d.landings=[dict(planned=48,frame=50)]
    assert not R.clip_fix(p,"S01",t,d)
    prompt="[Shot 1] Rain. [Shot 2] At 00:02.000, Two hands."
    job=dict(prompt=prompt,prompt_source="built")
    R.guide(job,fix)
    assert job["prompt"].startswith("[Shot 1] Rain. [Shot 2] At 00:02.000, Cut immediately")
    assert job["prompt"].endswith("Two hands.")
    with pytest.raises(ValueError):
        R.guide(dict(prompt=prompt,prompt_source="edited"),fix)


def footage(path,pattern):
    ff=C.find_ffmpeg()
    if not ff:
        pytest.skip("FFmpeg unavailable")
    r=C._run([ff,"-nostdin","-v","error","-f","lavfi","-i",pattern+"=size=180x320:rate=24:duration=5",
         "-f","lavfi","-i","sine=frequency=250:duration=5","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(path)])
    assert r.returncode==0
    return str(path)


def hashes(path):
    result=C._run([C.find_ffmpeg(),"-v","error","-i",str(path),"-an","-f","framemd5","-"])
    return [l.split(b",")[-1] for l in result.stdout.splitlines() if not l.startswith(b"#")]


def test_preview_is_read_only_and_save_is_version_bound(tmp_path,monkeypatch):
    s,b=setup(tmp_path)
    root=s.root
    p=P.load(root,b["name"])
    sid="S01"
    sh=p["shots"][sid]
    sh["cuts"]=[dict(start=0),dict(start=2)]
    x=footage(tmp_path/"one.mp4","testsrc2")
    y=footage(tmp_path/"two.mp4","testsrc")
    for f in (x,y):
        t=P.add_take(root,p,sid,f,L.clip_inputs(p,sid))
        t.update(C.probe(f))
    P.keep_take(p,sid,1)
    P.save(root,p)
    p=P.load(root,b["name"])
    b.update(id=sid,rev=p["rev"])
    source=C.kept(p,sid)
    gap=check(view=2,signals=["unseen grip"],frames=[48,91,119])
    monkeypatch.setattr(R,"locate",lambda *a:24)
    monkeypatch.setattr(V,"verify",lambda *a,**kw:[check()])
    offer=R.offer(root,p,sid,source,[gap],[],"local")
    assert offer and offer["donor"]==2
    assert not R.offer(root,p,sid,source,[gap],[{"planned":48,"frame":49}],"local")
    with pytest.raises(ValueError):
        R.preview(root,dict(b,key="../"),None,None,"local")
    b.update(key=offer["key"])
    result=R.preview(root,b,None,None,"local")
    assert result["video"] and P.load(root,b["name"])==p
    b.update(confirm="SAVE_DRAFT",sha=result["sha"])
    with pytest.raises(ValueError):
        R.preview(root,dict(b,sha="wrong"),None,None,"local",True)
    with pytest.raises(P.Conflict):
        R.preview(root,b,None,None,"other",True)
    assert R.preview(root,b,None,None,"local",True)["n"]==3
    q=P.load(root,b["name"])
    repaired=q["shots"][sid]["takes"][2]
    assert repaired["status"]=="draft" and q["shots"][sid]["kept"]==1 and repaired["audio"]
    assert hashes(R.VR.verified(root,p["name"],repaired))==hashes(x)[:48]+hashes(y)[24:96]
    with pytest.raises(P.Conflict):
        R.preview(root,b,None,None,"local",True)


@pytest.mark.parametrize("case",["off","repair","uncertain","short","pause"])
def test_autonomous_repair_with_one_retry_and_full_recheck(tmp_path,monkeypatch,case):
    s,b=setup(tmp_path)
    s.visual=lambda *a:None
    calls=[]
    async def render(name,p,row,job):
        sid=row["id"]
        calls.append(sid)
        if len(calls)>2 or sid!="S01":
            raise ValueError("Reached next shot")
        v=P.add_take(s.root,p,sid,_png(tmp_path/"t.mp4",(3,4,len(calls))),L.clip_inputs(p,sid),
                     provenance=dict(prompt_source="built",visual_repair=row.get("repair")))
        v.update(frames=120,width=180,height=320,audio=True)
        P.save(s.root,p)
        job["rev"]+=1
        if case=="pause" and len(calls)==2:
            s.stop(name)
        return v["n"]
    def review(service,p,sid,n,job):
        d=A.Decision()
        if n==1:
            d.flag("Unexpected pullback",False)
            d.details=[check(signals=["framing"])]
        else:
            assert n==3
            d.details=[check(matches=0 if case=="uncertain" else 5)]
        return d
    def splice(x,y,path,*args):
        path.write_bytes(b"joined")
        return dict(frames=120,width=180,height=320,audio=True)
    monkeypatch.setattr(s,"_render",render)
    monkeypatch.setattr(F,"clip",review)
    monkeypatch.setattr(R,"splice",splice)
    monkeypatch.setattr(R,"locate",lambda *a:None if case=="short" else 0)
    job=drive(s,dict(b,visual=True,repair_visual=case!="off"))
    sh=P.load(s.root,b["name"])["shots"]["S01"]
    if case=="repair":
        assert sh["kept"]==3 and calls==["S01","S01","S02"],job["message"]
        assert sh["takes"][-1]["provenance"]["visual_repair"]["source"]==1
    else:
        assert not sh.get("kept") and len(calls)==(1 if case=="off" else 2),job["message"]
        assert job["status"]==("paused" if case=="pause" else "review"),job["message"]


def test_still_repair_edits_the_verified_parent(tmp_path):
    from test_ads_quality_loop import setup as still_setup,flagged
    root,p,b,runner,loop=still_setup(tmp_path,[flagged])
    sid="S01"
    st=p["shots"][sid]["still"]
    st["approved"]=None
    st["versions"][0]["status"]="draft"
    P.save(root,p)
    p=P.load(root,p["name"])
    runner.still_reviews.enqueue(p["name"],sid,1,force=True).result(timeout=15)
    s=PROD.Production(root,runner,lambda *a:None,every=.001,reviewer=lambda:"local")
    checks=[check(label="shirt",item="CH_MILI",finding="wrong wardrobe")]
    assert not R.still_fix(s,p,sid,1,[check(label="shirt",item="CH_MILI",finding="unclear")])
    fix=R.still_fix(s,p,sid,1,checks)
    assert fix and fix["item"]=="CH_MILI"
    row=dict(id=sid,kind="still",details=checks,repair=fix)
    job=dict(repair_visual=True,rev=p["rev"],created=p["created"],stopping=False)
    n=asyncio.run(s._render(p["name"],p,row,job))
    v=P.load(root,p["name"])["shots"][sid]["still"]["versions"][n-1]
    assert v["status"]=="draft" and v["provenance"]["revision"]["parent"]==1


def test_targeted_retry_survives_queue_and_collection(tmp_path,monkeypatch):
    s,b=setup(tmp_path)
    p=P.load(s.root,b["name"])
    runner=s.runner
    original=runner.start_clip
    async def render(*args,**kw):
        pid=await original(*args,**kw)
        runner.finish(pid)
        return pid
    monkeypatch.setattr(runner,"start_clip",render)
    job=dict(mode="film",created=p["created"],rev=p["rev"],stopping=False,repair_visual=True)
    row=dict(id="S01",kind="clip")
    async def go():
        await s._render(p["name"],p,row,job)
        current=P.load(s.root,p["name"])
        t=current["shots"]["S01"]["takes"][0]
        decision=A.Decision()
        decision.details=[check(signals=["framing"])]
        row["repair"]=dict(R.clip_fix(current,"S01",t,decision),model="")
        await s._render(p["name"],current,row,job)
        return P.load(s.root,p["name"])
    after=asyncio.run(go())
    first,second=after["shots"]["S01"]["takes"]
    assert second["provenance"]["visual_repair"]==row["repair"]
    assert "No pullback" in second["provenance"]["prompt"] and "No pullback" not in first["provenance"]["prompt"]
    assert second["inputs"]==first["inputs"] and not after["shots"]["S01"]["kept"]
