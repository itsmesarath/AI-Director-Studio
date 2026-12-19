import numpy as np
from PIL import Image
import pytest
from ads import garment_fit as G, cast_fit as W, adaptive_depth as A, spatial_edit as E
from ads import project as P


def cuff(gap=1):
    sock=np.zeros((300,160),bool)
    sock[75:120,25:135]=True
    leg=np.zeros_like(sock)
    leg[:75-gap,25:135]=True
    shoe=np.zeros_like(sock)
    shoe[120:280,20:140]=True
    props=dict(height=45/160,span=160,cuff=sock,leg=leg,shoe=shoe,
               cloth=np.array([220,218,191]),skin=np.array([148,94,65]),cols=np.arange(55,105))
    image=np.full((*sock.shape,3),235,dtype="uint8")
    image[leg]=props["skin"]
    image[sock]=props["cloth"]
    image[shoe]=[235,180,40]
    return G.contour(props,"Right cuff",.15),Image.fromarray(image)


def test_separated_contours_join_only_at_a_small_seam_and_keep_shoes():
    r,frame=cuff()
    before=A.assess(frame,[r])
    assert not before[0]["within"] and before[0]["old_edge"]==1
    guide=frame.copy()
    data=dict(regions=[r],before=before)
    A.condition(guide,data,1)
    assert A.assess(guide,[r])[0]["within"]
    corrected=A.balance(frame,Image.new("RGB",frame.size,"red"),data)
    result=A.assess(corrected,[r])[0]
    assert result["within"] and result["old_edge"]==0
    assert np.array_equal(np.asarray(corrected)[120:],np.asarray(frame)[120:])
    assert np.array_equal(np.asarray(corrected)[:,:25],np.asarray(frame)[:,:25])
    # Even a good height cannot conceal a leftover white line.
    corrected.paste("white",(25,74,135,75))
    assert not A.assess(corrected,[r])[0]["within"]
    invalid,_=cuff(10)
    assert not G.X.bitmap(invalid["mask"]).getpixel((80,70))


def test_agreement_is_by_shot_and_both_feet_must_be_supported():
    pair=lambda height:[dict(height=height,calf=.9)]*2
    target,views=G.consensus(pair(.15),dict(a=pair(.16),b=pair(.14),c=pair(.30)))
    assert set(views)=={"a","b"} and target["height"]==pytest.approx(.15)
    assert G.consensus(pair(.15),dict(a=pair(.14),b=None))[0] is None


def test_changing_scope_cannot_reuse_a_fit_token(monkeypatch):
    guide=dict(fit="c"*64,sequence="a"*64,adaptive="b"*64,x=.5,y=.5,scale=1,mirror=False,
               points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    card=dict(guide=guide,n=3,sha256="current")
    monkeypatch.setattr(G,"plan",lambda *a:card)
    assert A.bind(None,None,"S03",card,guide)==card
    with pytest.raises(P.Conflict):
        A.bind(None,None,"S03",card,dict(guide,sequence="b"*64))
    for edit in [dict(guide,fit=None),dict(guide,character="a"*64),{k:v for k,v in guide.items() if k!="sequence"}]:
        with pytest.raises(ValueError):
            E.validate(edit,dict(width=640,height=1120))


def test_cast_scale_prefers_depth_and_never_treats_crops_as_full_length():
    pair=[[.11,.45,.28,.45],[.42,.21,.33,.69]]
    assert not W.scale_check(pair,[112,172])["review"]
    assert W.scale_check(pair,[80,172])["review"]
    pair[0][1]=.2
    assert W.scale_check(pair,[112,172])["review"]
    assert not W.scale_check(pair,[112,172],dict(measured=.65,expected=.65,review=False))["review"]
    rows=[dict(label="person",score=.90,box=b) for b in pair]
    assert W.people(rows,2)==pair
    assert not W.people(rows,1)
    pair[0][1]=0
    assert not W.people(rows,2)


def test_visible_hand_only_supports_location():
    rows=[dict(label="hand",score=.85,box=[.48,.45,.05,.05])]
    result=W.contact(rows,[[.11,.23,.35,.60],[.52,.11,.34,.72]],"Walk hand in hand.")
    assert result[0]["review"] and "fingers" in result[0]["detail"]
