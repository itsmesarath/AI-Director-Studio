import pytest
from ads import take_selection as S,adaptive_qc as A,benchmark as BM,project as P,links as L
from ads import autofilm as F,production as PROD
from test_ads_autofilm import setup,drive
from test_ads_m5 import _png


def create(tmp,service,p,sid="S01"):
    n=len(p["shots"][sid]["takes"])+1
    t=P.add_take(service.root,p,sid,_png(tmp/"clip.mp4",(14,28,n)),L.clip_inputs(p,sid),seed=n,
                 provenance=dict(prompt_source="built"))
    t.update(frames=124,width=180,height=320,audio=True)
    return t


def result(p,sid,t,**grades):
    d=A.Decision()
    S.record(dict(dict.fromkeys(S.AXES,"sound"),evidence="Visible action and stable staging",**grades),d)
    return S.score(p,sid,t,d),d


def test_grades_are_relative_and_never_clear_qc(tmp_path):
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    one,two=create(tmp_path,service,p),create(tmp_path,service,p)
    a,d=result(p,"S01",one,script="strong")
    b,_=result(p,"S01",two,camera="strong")
    assert S.rank([b,a])["winner"]==1
    d.flag("Wrong sleeve",False)
    failed=S.score(p,"S01",one,d)
    assert S.rank([failed,b])["winner"]==2
    d.details=[dict(label="hand",flags=["Contact unclear"],view=1,matches=5,frames=[1,2,3,4,5])]
    assert S.score(p,"S01",one,d)["grades"]["anatomy"]=="unclear"
    uncertain,_=result(p,"S01",two,anatomy="unclear")
    assert S.rank([failed,uncertain])["winner"] is None
    short,_=result(p,"S01",dict(one,frames=50))
    assert not short["passed"]
    assert S.rank([b,dict(b,n=1)])["winner"]==1
    assert S.rank([b,dict(b,n=1,cut_error=5)])["winner"]==2
    assert S.rank([dict(a,opening=.76),dict(a,n=2,opening=.89)])["winner"]==2
    with pytest.raises(ValueError):
        S.record({"script":"strong"},A.Decision())
    with pytest.raises(ValueError):
        S.record(dict.fromkeys(S.AXES,"absent"),A.Decision())


def test_eligibility_and_explicit_consent(tmp_path):
    s,b=setup(tmp_path)
    p=P.load(s.root,b["name"])
    first,second,old,rejected,manual=[create(tmp_path,s,p) for i in range(5)]
    old["inputs"]["still"]="expired"
    rejected["status"]="rejected"
    manual["provenance"]["visual_repair"]={"rejected":True,"donor":4}
    assert S.candidates(p,"S01")==[1,2]
    for args in [dict(visual=False,select_takes=True),dict(visual=True,select_takes=True,adaptive=False),
                 dict(visual=True,use_drafts=True),dict(visual=True,select_takes=True)]:
        with pytest.raises(ValueError):
            F.configure(p,PROD.steps(p),args)
    rows=F.configure(p,PROD.steps(p),dict(visual=True,select_takes=True,use_drafts=True))
    assert next(row for row in rows if row["kind"]=="clip")["pool"]==[1,2]
    P.keep_take(p,"S01",1)
    assert not S.candidates(p,"S01")
    assert S.eligible(p,"S01",first,compare=True)


def test_comparison_does_not_change_approvals_or_accept_stale_input(tmp_path,monkeypatch):
    s,b=setup(tmp_path)
    p=P.load(s.root,b["name"])
    for i in range(3):
        create(tmp_path,s,p)
    P.keep_take(p,"S01",1)
    P.reject_take(p,"S01",3)
    P.save(s.root,p)
    b.update(id="S01",takes=[1,2],rev=p["rev"])
    def compare(root,p,sid,t,*a):
        return result(p,sid,t,script="strong" if t["n"]==2 else "sound")
    monkeypatch.setattr(S,"inspect",compare)
    assert S.compare(s,b)["winner"]==2
    assert P.load(s.root,b["name"])["shots"]["S01"]["kept"]==1
    for bad in ([2,2],[1,3],[True,2],[1,2,3],[1,4]):
        with pytest.raises(ValueError):
            S.compare(s,dict(b,takes=bad))
    with pytest.raises(P.Conflict):
        S.compare(s,dict(b,rev=-1))
    def change(root,p,*args):
        P.save(root,p)
        return compare(root,p,*args)
    monkeypatch.setattr(S,"inspect",change)
    with pytest.raises(P.Conflict):
        S.compare(s,b)


@pytest.mark.parametrize("case",["first","second","existing","held","pause","change","reject","swap"])
def test_full_production_comparison(tmp_path,monkeypatch,case):
    s,b=setup(tmp_path)
    p=P.load(s.root,b["name"])
    s.visual=lambda *a:None
    calls=[]
    reviewed=[]
    for sid in ("S02","S03"):
        create(tmp_path,s,p,sid)
        P.keep_take(p,sid,1)
    if case=="existing":
        for i in range(3):
            create(tmp_path,s,p)
    P.save(s.root,p)
    b.update(visual=True,select_takes=True,use_drafts=True,rev=p["rev"])
    async def render(name,p,row,job):
        t=create(tmp_path,s,p)
        calls.append(t["n"])
        row["run"]="run"+str(t["n"])
        job["rev"]+=1
        P.save(s.root,p)
        return t["n"]
    def inspect(root,p,sid,t,*args):
        n=t["n"]
        reviewed.append(n)
        if case=="pause" and n==1:s.stop(b["name"])
        if case=="change":P.save(root,p)
        if case=="swap":s.reviewer=lambda:"another"
        if case=="reject" and n==2:
            from pathlib import Path
            (Path(P.folder(root,p["name"]))/t["file"]).write_bytes(b"changed")
        if case=="held":return result(p,sid,t,camera="weak")
        return result(p,sid,t,script="strong" if n==(1 if case=="first" else 2) else "sound")
    monkeypatch.setattr(s,"_render",render)
    monkeypatch.setattr(S,"inspect",inspect)
    monkeypatch.setattr(F,"clip",lambda *a:[])
    monkeypatch.setattr(F.CUT,"export_film",lambda *a,**kw:dict(file="media/exports/film.mp4",**kw["size"]))
    monkeypatch.setattr(F.film_qc,"run",lambda *a:dict(report=dict(frames=360,verification=dict(ok=True),marks=[])))
    job=drive(s,b)
    p=P.load(s.root,b["name"])
    sh=p["shots"]["S01"]
    row=next(r for r in job["rows"] if r["kind"]=="clip")
    assert p["shots"]["S02"]["kept"]==1
    if case in ("first","second","existing"):
        assert job["status"]=="done",job["message"]
        assert row["selected"]==sh["kept"]==(1 if case=="first" else 2)
        assert reviewed==([1,2,3] if case=="existing" else [1,2])
        assert calls==([] if case=="existing" else [1,2])
        assert row["assessed"][0]["n"]==sh["kept"]
        stats=BM.summarize(s.root,p)
        assert stats["selection"]==dict(sets=1,takes=len(reviewed),selected=1,held=0)
        assert not stats["retries"]
    else:
        assert not sh.get("kept") and "export" not in job
        assert job["status"]=={"held":"review","pause":"paused"}.get(case,"failed"),job["message"]
        if case=="pause":assert calls==[1]
        if case=="held":assert len(row["assessed"])==2 and len(calls)==2


def test_two_render_queue_to_real_export(tmp_path,monkeypatch):
    service,b=setup(tmp_path)
    runner=service.runner
    original=runner.start_clip
    async def render(*args,**kw):
        pid=await original(*args,**kw)
        runner.finish(pid)
        return pid
    monkeypatch.setattr(runner,"start_clip",render)
    service.visual=lambda *a:None
    def inspect(root,p,sid,t,*a):
        return result(p,sid,t,script="strong" if t["n"]==2 else "sound")
    monkeypatch.setattr(S,"inspect",inspect)
    job=drive(service,dict(b,visual=True,select_takes=True))
    assert runner.started==6,job["message"]
    assert job["status"] in ("review","done"),job["message"]
    assert job["scan"]["verified"] and job["scan"]["frames"]==360
    p=P.load(service.root,b["name"])
    assert all(sh["kept"]==2 and sh["takes"][0]["status"]=="draft" for sh in p["shots"].values())
    assert BM.summarize(service.root,p)["renders"]==6

