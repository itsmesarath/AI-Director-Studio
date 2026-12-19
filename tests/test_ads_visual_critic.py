import numpy as np
from PIL import Image
import pytest
from ads import visual_critic as C, adaptive_depth as A, evidence_repair as ER, project as P
from test_ads_refinement import ready, execute
from test_ads_adaptive_depth import region


def test_equal_coverage_does_not_hide_block_steps_or_gaps():
    mask=np.ones((80,160),bool)
    smooth=mask.copy()
    smooth[:40]=False
    broken=smooth.copy()
    broken[:,48:64]=False
    broken[20:40,80:112]=True
    assert smooth.sum()==broken.sum()
    good=C.trace(smooth,mask)
    bad=C.trace(broken,mask)
    assert good==dict(steps=0,gaps=0,splits=0)
    assert bad["gaps"]>5 and bad["steps"]>=2
    assert C.faults([dict(bad,texture=1,label="Toe")],[dict(texture=1,steps=0,splits=0)])


def test_tiny_or_fragmented_regions_cannot_claim_a_pass():
    mask=np.ones((40,90),bool)
    mask[:,35:45]=False
    with pytest.raises(ValueError):
        C.trace(mask,mask)


@pytest.mark.parametrize("texture",[.1,3.8])
def test_washout_or_noise_counts_as_a_defect(texture):
    assert C.faults([dict(label="Shirt",texture=texture)],[dict(texture=1.6)])


def test_no_latest_version_bias_and_no_winner_if_all_fail():
    rows=[dict(n=n,flags=[],misses=0,error=.1,changed=(n-1)*25) for n in [3,2,1]]
    rows[0]["error"]=0
    rows[0]["flags"]=["gaps"]
    assert C.order(rows)==1
    for row in rows:
        row["misses"]=1
    assert C.order(rows) is None


def test_position_bias_cannot_win_and_reference_is_always_last():
    calls=[]
    def infer(system,user,schema,**kw):
        calls.append(kw["images"])
        assert "v10" not in user
        return dict(a="Smooth sole",b="Broken toe",difference="A has a smoother edge",limit="Heel hidden",pick="A")
    reviews=C.blind_review(infer,"test","A rainy street","footwear",{9:"first",10:"second"},"design")
    assert calls==[["first","second","design"],["second","first","design"]]
    assert [r["pick"] for r in reviews]==[9,10]
    assert C.decision(dict(pick=9),reviews)[0] is None


def test_critic_checks_its_own_claim_on_reversed_order():
    card=dict(pick=10,focus="footwear",rows=[dict(areas=[dict(gaps=0)])])
    reviews=[dict(pick=10,order=[9,10],views=["Dark toe","Both boots show a stepped gap"]),
             dict(pick=10,order=[10,9],views=["Continuous, with no gaps or breaks","Broken"])]
    card["concerns"]=C.objections(card,reviews)
    assert card["concerns"] and C.decision(card,reviews)[0] is None
    reviews[0]["views"][1]="Smooth, continuous curve"
    card["concerns"]=C.objections(card,reviews)
    assert not card["concerns"] and C.decision(card,reviews)[0]==10


@pytest.mark.parametrize("votes",[[],[1],[2,2],["tie","tie"],["unsure",1]])
def test_incomplete_or_conflicting_votes_never_override_measurements(votes):
    assert C.decision(dict(pick=1),[dict(pick=n) for n in votes])[0] is None


def test_unavailable_model_keeps_measurements_advisory():
    reviews=C.blind_review(None,"offline","","shoulder",{1:"abc",2:"def"},"xyz")
    assert reviews[0]["error"]
    assert C.decision(dict(pick=2),reviews)[0] is None


def test_automatic_refinement_withholds_a_broken_repair(tmp_path,monkeypatch):
    root,p,b,runner,loop=ready(tmp_path,["match"],1)
    v=A.SQ.approved(p["shots"]["S01"]["still"])
    r=region()
    guide=dict(adaptive="a"*64,x=.5,y=.5,scale=1,mirror=False,points=[[0,0],[1,0],[1,1],[0,1]],zones=[],
               evidence=dict(versions=[1,2],item="CH_MILI"))
    before=A.assess(Image.new("RGB",(96,160),(80,)*3),[r])
    card=dict(guide=guide,n=v["n"],sha256=v["sha256"],change="Adjust sole",summary="Band",mask=r["mask"],
              before=before,correction=dict(regions=[r],before=before))
    monkeypatch.setattr(ER,"suggest",lambda *a:card)
    b.update(guide=guide,change=card["change"],reference="")
    b["key"]=loop.plan(b)["key"]
    async def check(*args):
        return dict(valid=True)
    runner.check=check
    monkeypatch.setattr(A,"compare_file",lambda *a:A.assess(Image.new("RGB",(96,160),(50,)*3),[r]))
    monkeypatch.setattr(C,"rank",lambda *a:(dict(rows=[dict(n=2,flags=["Broken edge."])],pick=None),{},None))
    job=execute(loop,b)
    assert job["history"][-1]["progress"]=="within"
    assert job["status"]=="review" and "Broken edge" in job["message"]
    assert not job.get("recommendation")
    assert P.load(root,p["name"])["shots"]["S01"]["still"]["approved"]==1
