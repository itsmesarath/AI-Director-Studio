import pytest
from ads import generation_strategy as G, adaptive_qc as A, benchmark as BM, project as P
from ads import autofilm as F, take_selection as S, links
from test_ads_autofilm import setup,drive
from test_ads_take_selection import result,create
from test_ads_visual_repair import check
from test_ads_adaptive_qc import warn


def film(tmp):
    service,body=setup(tmp)
    service.visual=lambda *a:None
    service.reviewer=lambda:"local"
    body.update(visual=True,select_takes=True,adaptive_generation=True,repair_visual=True)
    return service,body


def queue(service,monkeypatch):
    runner=service.runner
    original=runner.start_clip
    async def render(*args,**kw):
        pid=await original(*args,**kw)
        runner.finish(pid)
        return pid
    monkeypatch.setattr(runner,"start_clip",render)


def issue(p,sid,t,category="sound"):
    d=A.classify(p,sid,t,dict(lines=[warn(category)]),[])
    d.grades=dict.fromkeys(S.AXES,"strong")
    return S.score(p,sid,t,d),d


def test_strategy_excludes_guesses_and_forbids_bypassing_review(tmp_path):
    service,b=film(tmp_path)
    p=P.load(service.root,b["name"])
    with pytest.raises(ValueError,match="selection"):
        drive(service,dict(b,select_takes=False))
    with pytest.raises(ValueError,match="Adaptive QC"):
        drive(service,dict(b,adaptive=False))
    t=create(tmp_path,service,p)
    entry,d=result(p,"S01",t,anatomy="unclear")
    def decide(**kw):
        return G.choose(p,"S01",t,entry,d,dict(b,**kw),"local",[])
    assert decide()[0]["action"]=="hold"
    d.hand_defects.add(1)
    d.details=[check(contact="wrong grip")]
    assert decide()[0]["action"]=="hold"
    t["provenance"]["prompt"]="[Shot 1] Hold hands."
    assert decide()[1]["reason"]=="hand contact"
    assert t["provenance"]["prompt"]=="[Shot 1] Hold hands."
    assert decide(repair_visual=False)[0]["action"]=="hold"
    d.technical.add("sound")
    assert decide()[0]["action"]=="retry" and decide()[1] is None
    assert decide(retry=False)[0]["action"]=="hold"


def test_repeated_failures_are_local_bounded_and_respect_pause(tmp_path):
    service,b=film(tmp_path)
    p=P.load(service.root,b["name"])
    t=create(tmp_path,service,p)
    t["provenance"].update(engine="h3",quality="preview")
    def decide(model="local",fault="sound"):
        return G.choose(p,"S01",t,*issue(p,"S01",t,fault),b,model,G.recent(service.root,p))[0]
    def archive(start,passed=False,state="review"):
        choice=dict(decide(),passed=passed)
        BM.archive(service.root,p["name"],dict(mode="film",started=start,created=p["created"],
            status="review",rows=[dict(kind="clip",id="S01",started=start,state=state,strategy=choice)]))
    archive(1)
    archive(2,state="failed")
    assert decide()["action"]=="retry"
    archive(3,True,"approved")
    archive(4)
    assert decide()["action"]=="retry"
    archive(5)
    assert decide()["action"]=="hold"
    assert decide(model="other")["action"]=="retry"
    assert decide(fault="drift")["action"]=="retry"
    p["shots"]["S01"]["cuts"].append({})
    assert decide()["action"]=="retry"
    p["shots"]["S01"]["cuts"].pop()
    t["provenance"]["engine"]="different"
    assert decide()["action"]=="retry"
    t["provenance"]["engine"]="h3"
    p.setdefault("settings",{})["pause_continuity_learning"]=True
    assert decide()["action"]=="retry" and "scope" not in decide()


@pytest.mark.parametrize("case",["uncertain","existing","off","pause","swap","changed","clean","repeat"])
def test_adaptive_checks_and_limits(tmp_path,monkeypatch,case):
    s,b=film(tmp_path)
    p=P.load(s.root,b["name"])
    if case=="existing":
        create(tmp_path,s,p)
        P.save(s.root,p)
        b.update(rev=p["rev"],use_drafts=True)
    if case=="off":b["retry"]=False
    if case=="repeat":
        # Match the single-view structure of the other shots.
        sh=p["shots"]["S02"]
        sh["cuts"]=[dict(sh["cuts"][0],end=5)]
        sh["still"]["versions"][0]["inputs"]=links.still_inputs(p,"S02")
        P.save(s.root,p)
        b.update(batch_review=True,rev=p["rev"])
    renders=[]
    async def render(name,p,row,job):
        sid=row["id"]
        t=create(tmp_path,s,p,sid)
        t["provenance"].update(engine="h3",quality="preview")
        renders.append(sid)
        P.save(s.root,p)
        job["rev"]+=1
        return t["n"]
    def inspect(root,p,sid,t,*a):
        if case in ("off","repeat","pause"):
            if case=="pause":s.stop(b["name"])
            return issue(p,sid,t)
        if case=="swap":s.reviewer=lambda:"other"
        if case=="changed":
            from pathlib import Path
            (Path(P.folder(root,p["name"]))/t["file"]).write_bytes(b"changed")
        return result(p,sid,t,anatomy="unclear" if case in ("uncertain","existing") else "strong")
    monkeypatch.setattr(s,"_render",render)
    monkeypatch.setattr(S,"inspect",inspect)
    monkeypatch.setattr(F.CUT,"export_film",lambda *a,**kw:dict(file="media/exports/film.mp4",**kw["size"]))
    monkeypatch.setattr(F.film_qc,"run",lambda *a:dict(report=dict(frames=360,verification=dict(ok=True),marks=[])))
    job=drive(s,b)
    p=P.load(s.root,b["name"])
    rows=[r for r in job["rows"] if r["kind"]=="clip"]
    assert job["status"]==dict(pause="paused",swap="failed",changed="failed",clean="done").get(case,"review"),job["message"]
    if case=="clean":
        assert renders==["S01","S02","S03"]
        assert all(r["selected"]==1 for r in rows)
        assert BM.summarize(s.root,p)["generation"]["accept"]==3
    else:
        assert not any(sh["kept"] for sh in p["shots"].values()) and "export" not in job
        if case=="repeat":
            assert renders==["S01","S01","S02","S02","S03"]
            assert [r["strategy"]["action"] for r in rows]==["retry","retry","hold"]
            assert "last two" in rows[-1]["strategy"]["reason"]
        else:
            assert renders==([] if case=="existing" else ["S01"])


def test_reopened_repair_must_show_the_correct_detail(tmp_path,monkeypatch):
    from ads import visual_verify as V
    service,b=film(tmp_path)
    p=P.load(service.root,b["name"])
    t=create(tmp_path,service,p)
    t["provenance"]["visual_repair"]=dict(view=1,label="hand",donor=2)
    monkeypatch.setattr(A.T,"check",lambda *a,**kw:dict(measured=True,lines=[]))
    monkeypatch.setattr(A,"visual_check",lambda *a:None)
    checks=[]
    def details(*a,flagged):
        assert flagged
        return checks,[]
    monkeypatch.setattr(V,"automatic",details)
    def review():
        return A.review(service.root,p,"S01",t,service.visual,False,service.runner).notes
    assert review()
    checks.append(check(view=2))
    assert review()
    checks.append(check(view=1))
    assert not review()


def test_real_queue_repair_retry_and_export(tmp_path,monkeypatch):
    service,b=film(tmp_path)
    queue(service,monkeypatch)
    def inspect(root,p,sid,t,*args):
        if sid=="S02" and t["n"]==1:
            return issue(p,sid,t,"burn")
        entry,d=result(p,sid,t)
        if sid=="S03":
            if t["n"]==1:
                d.flag("Framing",False)
                d.details=[check(signals=["framing"])]
            else:
                assert t["n"]==3
                d.details=[check(finding="consistent")]
            entry=S.score(p,sid,t,d)
        return entry,d
    monkeypatch.setattr(S,"inspect",inspect)
    job=drive(service,b)
    assert service.runner.started==5,job["message"]
    assert job.get("scan",{}).get("verified"),job["message"]
    assert job["scan"]["frames"]==360
    p=P.load(service.root,b["name"])
    assert [p["shots"][sid]["kept"] for sid in ("S01","S02","S03")]==[1,2,3]
    assert p["shots"]["S03"]["takes"][2]["provenance"]["visual_repair"]["donor"]==2
    stats=BM.summarize(service.root,p)
    assert stats["generation"]==dict(accept=1,hold=0,retry=1,repair=1,recovered=2)
    assert stats["renders"]==5 and stats["retries"]==2
    assert stats["first"]["clip"]==dict(passed=1,tested=3)

