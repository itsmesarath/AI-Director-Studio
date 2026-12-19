from copy import deepcopy
import json
import pytest
from ads import critic_learning as CL, director_learning as D, visual_critic as VC, project as P


def frame(n,sha):
    return dict(n=n,sha256=sha,status="draft")


def project():
    return dict(name="Rain",rev=1,created="one",library={"G":dict(approved=1,versions=[frame(1,"design")])},
                shots={sid:dict(still=dict(versions=[frame(1,sid+"a"),frame(2,sid+"b")])) for sid in ("S01","S02")})


def sample(sid,focus="footwear"):
    return dict(item="G",focus=focus,source=1,memory=dict(paused=False),
        rows=[dict(n=n,sha256=sid+sha,flags=[],misses=0,changed=n,error=error,
                   values=[dict(error=error,tolerance=1)],areas=[dict(steps=jumps,texture=1.5)])
              for n,sha,jumps,error in [(1,"a",2,.1),(2,"b",0,.11)]])


@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setattr(CL.VR,"verified",lambda *a:True)
    p=project()
    director=D.DirectorLearning(tmp_path)
    card=sample("S01")
    director.critic_receipt(p,dict(critic=card,shot="S01"))
    b=dict(rev=1,operation="critic",token=card["token"],n=2,choice="prefer",reason="edges")
    return tmp_path,p,director,b


def test_learning_changes_close_ranking_in_another_shot_and_respects_hard_limits(env):
    root,p,d,b=env
    other=sample("S02")
    assert VC.order(other["rows"])==1
    d.update(p,b)
    d.update(p,b)
    assert len(D.DirectorLearning(root).report(p)["critic"])==1
    hint=CL.apply(root,p,"S02",other,100)
    assert "toe curve" in hint and "S01" not in hint
    assert VC.order(other["rows"])==2 and other["memory"]["shots"]==["S01"]
    other["rows"][0]["misses"]=1
    assert VC.order(other["rows"])==1
    shirt=sample("S02","shoulder")
    assert not CL.apply(root,p,"S02",shirt,100)
    assert not shirt["memory"]["count"]
    d.update(p,dict(b,choice="undo"))
    assert not CL.apply(root,p,"S02",other,100)
    assert all(not x["penalty"] for x in other["rows"])


def test_direct_preference_reversible_and_never_approves(env):
    root,p,d,b=env
    before=deepcopy(p)
    c=sample("S01")
    d.update(p,dict(b,reason="overall"))
    CL.apply(root,p,"S01",c,100)
    assert VC.order(c["rows"])==2
    c["rows"][0]["flags"]=["gap"]
    assert VC.order(c["rows"])==1
    d.update(p,dict(b,n=1,choice="avoid"))
    CL.apply(root,p,"S01",c,100)
    assert VC.order(c["rows"]) is None
    d.update(p,dict(b,n=1,choice="prefer"))
    assert len(d.report(p)["critic"])==1
    assert p==before


@pytest.mark.parametrize("change",[dict(n=4),dict(n=True),dict(reason="seam"),dict(reason="untrusted"),
                                    dict(token="foreign"),dict(choice="approve"),dict(operation="rate",helpful=True)])
def test_bad_votes_rejected(env,change):
    _,p,d,b=env
    with pytest.raises(ValueError):
        d.update(p,dict(b,**change))
    assert not d.report(p)["critic"]


def test_old_version_and_replaced_design_are_invalidated(env):
    _,p,d,b=env
    d.update(p,b)
    with pytest.raises(P.Conflict):
        d.update(dict(p,rev=2),b)
    for v in (p["library"]["G"]["versions"][0],p["shots"]["S01"]["still"]["versions"][1]):
        sha=v["sha256"]
        v["sha256"]="changed"
        assert not d.report(p)["critic"]
        with pytest.raises(P.Conflict):
            d.update(p,b)
        v["sha256"]=sha


def test_studio_defaults_are_opt_in_aggregate_only_and_pauseable(env):
    root,p,d,b=env
    d.update(p,b)
    other=dict(p,name="Other film",created="two")
    assert not CL.apply(root,other,"S01",sample("S01"),100)
    d.update(p,dict(b,operation="save_priorities"))
    assert json.loads((root/".critic-priorities.json").read_text())=={"footwear":{"edges":1}}
    c=sample("S01")
    assert CL.apply(root,other,"S01",c,100) and c["memory"]["shared"]
    assert not c["memory"]["shots"] and not any(r["preference"] for r in c["rows"])
    d.update(p,dict(b,operation="pause"))
    assert not CL.apply(root,p,"S01",c,100) and c["memory"]["paused"]
    d.update(p,dict(b,operation="resume"))
    with pytest.raises(ValueError):
        d.update(p,b)
    d.update(p,dict(b,operation="clear_priorities"))
    assert not CL.apply(root,other,"S01",c,100)
    assert CL.apply(root,p,"S01",c,100)
    d.update(p,dict(b,operation="forget_critic"))
    assert not CL.apply(root,p,"S01",c,100)


def test_explicit_continuity_exclusion_cannot_be_overwritten(env):
    root,p,d,b=env
    p["shots"]["S01"]["still"]["versions"][1]["continuity_feedback"]=dict(action="avoid",sha="S01b")
    with pytest.raises(ValueError):
        d.update(p,b)
    c=sample("S01")
    CL.apply(root,p,"S01",c,100)
    assert c["rows"][1]["excluded"]
