import pytest
from ads import adaptive_qc as A, benchmark as BM, project as P, links, autofilm, production
from test_ads_autofilm import setup,drive
from test_ads_m5 import _png


def sample(tmp_path):
    service,b=setup(tmp_path)
    p=P.load(service.root,b["name"])
    t=P.add_take(service.root,p,"S01",_png(tmp_path/"clip.mp4",(10,20,7)),links.clip_inputs(p,"S01"),seed=1)
    t.update(frames=124,width=1080,height=1920,audio=True)
    return service,p,t


def warn(category,**kw):
    return dict(level="warn",text=category,category=category,**kw)


def test_opening_requires_independent_signals_and_current_source(tmp_path):
    service,p,t=sample(tmp_path)
    scores=dict(ssim=.75,edge_corr=.66,bg_ssim=.6,hist_corr=.9,colour_shift=3)
    def evaluate(**values):
        return A.classify(p,"S01",t,dict(lines=[warn("opening")],opening_scores=dict(scores,**values)),[])
    assert evaluate().advice and not evaluate().notes
    for key in scores:
        assert evaluate(**{key:20 if key=="colour_shift" else .1}).notes
    t["inputs"]["still"]="another"
    assert evaluate().notes


def test_cut_timing_only_softens_a_matched_landing(tmp_path):
    service,p,t=sample(tmp_path)
    m=dict(cuts=[dict(frame=30),dict(frame=70),dict(frame=102)])
    lines=A.T.cut_lines(m,[(2,24),(3,62)],evidence=True)
    assert lines[0]["offset"]==6 and lines[1]["offset"]==8 and "offset" not in lines[2]
    marks=[dict(reason="Sudden movement",frame=f) for f in (30,70,102,107)]
    marks.append(dict(reason="One-frame reversal",frame=30))
    d=A.classify(p,"S01",t,dict(lines=[dict(x,category="cut") for x in lines]),marks)
    assert len(d.advice)==1 and len(d.notes)==4 and d.retryable
    missing=A.T.cut_lines(dict(cuts=[]),[(2,50)],evidence=True)
    assert A.classify(p,"S01",t,dict(lines=[dict(missing[0],category="cut")]),[]).notes


def test_muting_does_not_hide_dialogue(tmp_path):
    service,p,t=sample(tmp_path)
    p["cut"]=dict(lanes=[dict(mute_clips=True)])
    def go():
        return A.classify(p,"S01",t,dict(lines=[warn("sound")]),[])
    sh=p["shots"]["S01"]
    sh.update(lines=[],narration=[])
    assert go().advice
    sh["lines"]=[dict(text="Hello")]
    assert go().notes
    sh["lines"]=[]
    p["cut"]["lanes"][0]["on"]=False
    assert go().notes


def test_intent_is_limited_to_person_view_and_action():
    windows=[(0,30,dict(subject="Girl",action="Girl runs out of frame")),
             (30,60,dict(subject="Father",action="Father smiles"))]
    numbers=[0,15,45,59]
    brief=dict(samples=numbers,allowed_changes=A.intentions(windows,numbers))
    def go(subject="Girl",sample=3,change="exit only"):
        d=A.Decision()
        A.interpret(dict(change=change,subject=subject,sample=sample,evidence="A visible change in the last picture"),brief,d)
        return d
    assert go().advice and go("Father",4,"expression only").advice
    assert go("Father").notes and go(sample=1).notes and go(sample=4).notes
    assert go(change="costume").notes and go(change="anatomy").notes
    assert not go(change="anatomy").retryable
    assert go(change="unclear").notes and not go(change="unclear").retryable
    for action in ["Girl never exits","Girl watches Father exit","Girl does not smile"]:
        windows[0][2]["action"]=action
        assert not any(a["subject"]=="Girl" for a in A.intentions(windows,numbers))
    with pytest.raises(ValueError):
        go(sample=5)
    with pytest.raises(ValueError):
        A.interpret({},brief,A.Decision())


def test_prior_rejections_are_local_to_source_and_respect_pause(tmp_path):
    service,p,t=sample(tmp_path)
    next_take=dict(t,n=2)
    t.update(status="rejected",reject_reason="hands")
    assert A.prior_risks(p,"S01",next_take)==[A.learning.TAKES["hands"]]
    assert not A.prior_risks(p,"S01",dict(next_take,inputs=dict(still="else")))
    p.setdefault("settings",{})["pause_continuity_learning"]=True
    assert not A.prior_risks(p,"S01",next_take)


def test_visible_views_and_hand_check_are_independent(tmp_path,monkeypatch):
    service,p,t=sample(tmp_path)
    sh=p["shots"]["S01"]
    sh.update(cuts=[dict(size="MS",start=0,action="Wait"),dict(size="CU",start=2,action="Two hands grip fingers")],
              trim={"take":1,"in":5,"out":92})
    samples=[]
    def frames(root,p,take,numbers,height):
        samples.append((numbers,height))
        return ["img"]*len(numbers)
    monkeypatch.setattr(A,"frames",frames)
    def vision(system,user,schema,images):
        if "anatomy" in schema["properties"]:
            return dict(evidence="Fingers merge",anatomy="defect",gesture="match")
        return dict(evidence="Looks good",subject="other",change="none",sample=1)
    d=A.Decision()
    A.visual_check(service.root,p,"S01",t,dict(landings=[dict(planned=48,frame=53)]),vision,d)
    assert samples==[([53,72,91],768),([5,28,72,91],480)]
    assert len(d.notes)==1 and "Fingers merge" in d.notes[0]
    assert not d.retryable and "Anatomy flagged, gesture matches" in d.notes[0]


def test_missing_source_stops_review(tmp_path,monkeypatch):
    service,p,t=sample(tmp_path)
    monkeypatch.setattr(A.T,"check",lambda *a,**kw:dict(measured=True,still={"n":1},lines=[]))
    with pytest.raises(ValueError,match="opening"):
        A.review(service.root,p,"S01",t,None,False)


@pytest.mark.parametrize("enabled",[True,False])
def test_uncertainty_holds_without_retry_and_classic_is_available(tmp_path,monkeypatch,enabled):
    service,b=setup(tmp_path)
    calls=[]
    async def render(name,p,row,job):
        calls.append(row["id"])
        t=P.add_take(service.root,p,row["id"],_png(tmp_path/"clip.mp4",(10,20,len(calls))),links.clip_inputs(p,row["id"]),seed=1)
        t.update(frames=124,width=1080,height=1920,audio=True)
        P.save(service.root,p)
        job["rev"]+=1
        return t["n"]
    def decision(*args):
        d=A.Decision()
        d.flag("Check this gesture",False)
        d.advice.append("Small offset")
        return d
    monkeypatch.setattr(service,"_render",render)
    monkeypatch.setattr(A,"review",decision)
    monkeypatch.setattr(production,"review",lambda *a:["Classic"])
    monkeypatch.setattr(autofilm.CR,"motion",lambda *a:dict(marks=[]))
    if not enabled:
        b["adaptive"]=False
    job=drive(service,b)
    assert job["status"]=="review",job["message"]
    assert len(calls)==(1 if enabled else 2)
    p=P.load(service.root,b["name"])
    assert not p["shots"]["S01"].get("kept")
    stats=BM.summarize(service.root,p)["adaptive"]
    assert stats==dict(tested=int(enabled),notices=int(enabled),manual=int(enabled),passed=0)

