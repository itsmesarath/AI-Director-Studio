from pathlib import Path
import pytest
from ads import temporal as T, project as P
from test_ads_m5 import _film, _take


def test_trim_boundaries_and_budget():
    indices=T.sampling(11,1111,[7,100,777,2000],[{"frame":20}])
    assert len(indices)==24 and indices==sorted(set(indices))
    assert indices[0]==11 and indices[-1]==1110
    assert {31,99,100,776,777}.issubset(indices)
    assert T.sampling(13,14,[],[])==[13]
    with pytest.raises(ValueError):
        T.sampling(20,19,[],[])
    with pytest.raises(ValueError):
        T.sampling(0,200,list(range(4,200,4)),[])


def r(i,x=.1,h=.4,label="person",score=.8):
    return dict(label=label,score=score,index=i,box=[x,.1,.15,h])


def test_similar_ambiguous_pairs_are_unassigned():
    assert not list(T.pairs([r(0)],[r(1),r(2)],[[1,.9,.91]],True))
    assert not list(T.pairs([r(0)],[r(1,label="shirt")],[[1,.9]],False))


def test_false_lens_on_face_and_low_scores_are_excluded():
    face=dict(r(0,label="face"),box=[.1,.1,.5,.5])
    lens=r(1,.15,.06,"lens")
    assert T.reliable([face,lens,r(2,score=.31)])==[face]
    assert T.reliable([lens])==[lens]


def test_cut_resets_geometry_and_anchor():
    samples=[dict(regions=[r(0)]),dict(regions=[r(1,.7,.7)],cut="Directed cut"),
             dict(regions=[r(2,.7,.7)])]
    flags=T.analyse(samples,[[1,.4,.4],[.4,1,.95],[.4,.95,1]])
    assert [f["reason"] for f in flags]==["Appearance across cut"]
    assert samples[2]["regions"][0]["origin"]==1
    assert "dx" not in samples[1]["regions"][0]


def test_sustained_drift_and_temporary_excursions():
    def changes(values):
        samples=[dict(regions=[r(i)]) for i in range(len(values))]
        scores=[[.9]*len(values) for _ in values]
        scores[0]=values
        return T.analyse(samples,scores)
    assert not changes([1,.82,.49,.79])
    assert changes([1,.82,.49,.47,.45])==[
        dict(sample=3,region=0,label="person",reason="Gradual appearance change",prior=0)]


def test_motion_proportion_and_gap():
    samples=[dict(regions=[r(0),r(1,.65)]),dict(regions=[r(2,.36,.63),r(3,.65)])]
    scores=[[1,.1,.92,.1],[.1,1,.1,.94],[.92,.1,1,.1],[.1,.94,.1,1]]
    assert {f["reason"] for f in T.analyse(samples,scores)}=={"Relative height shift","Large screen movement","Size jump"}
    samples=[dict(regions=[r(0)]),dict(regions=[]),dict(regions=[r(1)])]
    assert T.analyse(samples,[[1,.9],[.9,1]])[0]["reason"]=="Detection gap"


def test_bridge_needs_shared_design_and_state(tmp_path):
    root=str(tmp_path/"projects")
    p=_film(root,tmp_path)
    _take(root,p,"S01",tmp_path)
    _take(root,p,"S02",tmp_path)
    prev=lambda s:T.bridge(p,s,T.targets(p,s,""))[0]
    assert prev("S02")=="S01" and prev("S03") is None
    p["shots"]["S02"]["continuity_intent"]={"transition":"time jump"}
    assert prev("S02") is None
    del p["shots"]["S02"]["continuity_intent"]
    p["shots"]["S02"]["continuity_pins"]={"CH_KESARI":dict(state="New coat",sha256="old")}
    assert prev("S02") is None
    p["shots"]["S02"]["continuity_pins"]["CH_KESARI"]["sha256"]=T.SQ.approved(p["library"]["CH_KESARI"])["sha256"]
    assert prev("S02") is None


def prepare(tmp_path,monkeypatch):
    root=str(tmp_path/"projects")
    p=_film(root,tmp_path,joins=("cut",)*3)
    _take(root,p,"S01",tmp_path)
    t=_take(root,p,"S02",tmp_path)
    P.save(root,p)
    p=P.load(root,p["name"])
    b=dict(name=p["name"],id="S02",created=p["created"],rev=p["rev"],action="scan",n=t["n"],sha=t["sha256"])
    monkeypatch.setattr(T.VI,"inventory",lambda:({"dino":"a","grounding":"b"},{}))
    monkeypatch.setattr(T.MR,"motion",lambda *a:dict(marks=[]))
    monkeypatch.setattr(T.VI,"extract",lambda path,indices,directory:[path]*len(indices))
    return root,p,b


def test_saved_checks_match_source_trim_and_query(tmp_path,monkeypatch):
    root,p,b=prepare(tmp_path,monkeypatch)
    calls=[]
    def invoke(job,runner):
        calls.append(job["query"])
        return dict(regions=[[] for _ in job["files"]],scores=[],seconds=1)
    monkeypatch.setattr(T.VI,"invoke",invoke)
    result=T.inspect(root,b,None)
    samples=result["report"]["samples"]
    assert samples[0]["id"]=="S01" and samples[0]["frame"]==119
    assert samples[1]["cut"]=="Shot boundary" and samples[-1]["frame"]==119
    assert any(s["frame"]==72 and s["cut"] for s in samples)
    assert T.inspect(root,b,None)["cached"] and len(calls)==1
    assert "report" not in T.inspect(root,dict(b,query="boot",action="open"),None)
    assert P.load(root,p["name"])==p
    T.C.set_trim(p,"S02",20,110)
    P.save(root,p)
    with pytest.raises(P.Conflict):
        T.inspect(root,b,None)
    b["rev"]=P.load(root,p["name"])["rev"]
    assert "report" not in T.inspect(root,dict(b,action="open"),None)
    T.inspect(root,b,None)
    assert len(calls)==2
    (Path(P.folder(root,p["name"]))/T.C.kept(p,"S01")["file"]).write_bytes(b"modified")
    with pytest.raises(ValueError):
        T.inspect(root,b,None)


def test_rejects_bad_queries_wrong_versions_and_worker_failure(tmp_path,monkeypatch):
    root,p,b=prepare(tmp_path,monkeypatch)
    for query in ("../lamp",["person"],"a"*40,"---"):
        with pytest.raises(ValueError):
            T.inspect(root,dict(b,query=query),None)
    with pytest.raises(P.Conflict):
        T.inspect(root,dict(b,sha="old"),None)
    monkeypatch.setattr(T.VI,"invoke",lambda *a:dict(errors={"dino":"missing"}))
    with pytest.raises(ValueError):
        T.inspect(root,b,None)
    assert "report" not in T.inspect(root,dict(b,action="open"),None)
    assert not T.R.LOCK.locked()

