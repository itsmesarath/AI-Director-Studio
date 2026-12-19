import numpy as np
from PIL import Image
import pytest
from ads import multi_shot as M, adaptive_depth as A, spatial_edit as E, project as P


def test_remaining_frame_warning_is_independent_of_color_match():
    status=dict(report=dict(result="match",reported_issue=dict(result="discrepancy",evidence="Check the socks.")))
    assert M.review_warning(status)=="Check the socks."
    assert not M.review_warning(dict(report=dict(result="match")))
    assert M.review_warning(dict(warning="Pending"))=="Pending"


def test_same_costume_at_three_exposures_and_outlier():
    design=[198,159,30]
    rows=[dict(rgb=c) for c in [design,[218,179,50],[178,139,10],[198,210,35]]]
    assert M.consensus(design,rows)==pytest.approx(M.chroma(design))
    assert [r.get("reason") for r in rows]==[None,None,None,"Color outlier"]
    with pytest.raises(ValueError):
        M.consensus(design,rows[:1])
    with pytest.raises(ValueError):
        M.consensus(design,[rows[3]]*3)


def test_paper_skin_and_shadows_do_not_vote():
    assert M.material([[220,178,15],[255]*3,[20]*3,[220,154,136]],[214,170,23]).tolist()==[True,False,False,False]
    with pytest.raises(ValueError):
        M.material([[40]*3],[130]*3)


def test_require_visible_owner_and_correct_height():
    def row(x,y,label):
        return dict(label=label,box=[x,y,.35,.9 if label=="person" else .1],score=.9)
    left,right=row(.05,.04,"person"),row(.55,.04,"person")
    shoe,other,shirt=row(.06,.78,"boot"),row(.56,.78,"boot"),row(.06,.25,"shirt")
    rows=[left,right,shoe,other,shirt]
    assert M.owned(rows,"left","feet")==[shoe]
    assert [r for r in M.owned(rows,"left","torso") if r["label"]!="person"]==[shirt]
    assert not M.owned(rows[1:],"right","feet")


def test_lighting_and_locked_pixels_survive_engine_drift():
    base=Image.new("RGB",(32,32),(215,198,39))
    generated=Image.new("RGB",base.size,(150,80,40))
    mask=Image.new("L",base.size)
    mask.paste(255,(0,0,16,16))
    region=dict(kind="palette",mask=M.X.encode(mask),target=[235,188,37],tolerance=6,label="Boot")
    prior=A.assess(base,[region])
    result=A.balance(base,generated,dict(regions=[region],before=prior))
    assert np.array_equal(np.asarray(result)[16:],np.asarray(base)[16:])
    assert np.max(abs((np.asarray(result,dtype=float)-np.asarray(base))@M.WEIGHTS))<1
    assert A.progress(prior,A.assess(result,[region]))=="within"


def test_sequence_excludes_duplicate_images_and_changed_story_states(monkeypatch):
    p=dict(library={"actor":dict(kind="person",sha256="design")},shots={})
    for i,sha in enumerate(["self","a","a","b","outfit","self","design"]):
        p["shots"][str(i)]=dict(still=dict(sha256=sha,width=200,height=300))
    monkeypatch.setattr(P,"film_order",lambda p:list(p["shots"]))
    monkeypatch.setattr(M.X,"shared",lambda *a:["actor"])
    monkeypatch.setattr(M.VR,"_focus",lambda *a:None)
    monkeypatch.setattr(M.SQ,"approved",lambda v:v)
    monkeypatch.setattr(M.R,"valid_source",lambda *a:True)
    monkeypatch.setattr(M.SQ,"state",lambda p,k,item:("changed" if k=="4" else "original",None))
    assert [r[1] for r in M.selected(p,"0","actor","feet")]==["1","3"]


def test_curved_toe_keeps_its_pigment_but_dark_sole_is_locked(monkeypatch):
    shape=np.zeros((130,120),bool)
    shape[10:110,10:50]=shape[10:110,70:110]=True
    rgb=np.zeros((*shape.shape,3),dtype="uint8")
    rgb[shape]=[215,175,25]
    rgb[101:110]=25
    rgb[95:101,25:34]=25
    m=dict(mask=M.X.encode(A.binary(shape)),geometry=dict(kind="feet",parts=[
        dict(side="left",target="right"),dict(side="right",target="left")]),scene=dict(frames=[None,None]))
    monkeypatch.setattr(M.SM,"regions",lambda m:[dict(xyz=[0,0,1])]*2)
    monkeypatch.setattr(M.RM,"unpack",lambda f:(np.ones(shape.shape),shape))
    monkeypatch.setattr(A,"split_views",lambda m:(.5,.5))
    regions=list(M.region_masks(m,{},Image.fromarray(rgb),dict(design=dict(rgb=[215,175,25]))))
    right=np.asarray(regions[1][1])
    assert right[96,18] and not right[96,30] and not right[104,18] and not right[96,78]


def test_rebind_after_reference_change_refuses_stale_guide(monkeypatch):
    guide=dict(sequence="a"*64,adaptive="c"*64,x=.5,y=.5,scale=1,mirror=False,points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    card=dict(guide=guide,n=3,sha256="current")
    monkeypatch.setattr(M,"plan",lambda *a:card)
    assert A.bind(None,None,"S03",card,guide)==card
    with pytest.raises(P.Conflict):
        A.bind(None,None,"S03",card,dict(guide,sequence="b"*64))
    for edit in [dict(guide,sequence=None),dict(guide,sequence="x"),{k:v for k,v in guide.items() if k!="adaptive"}]:
        with pytest.raises(ValueError):
            E.validate(edit,dict(width=640,height=1120))
