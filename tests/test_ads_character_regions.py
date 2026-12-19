import numpy as np
from PIL import Image,ImageDraw
import pytest
from ads import character_regions as C, adaptive_depth as A, spatial_edit as E, project as P


def pair(tone,cloth=210):
    return [dict(tone=np.array(tone),cloth=np.array([cloth]*3)) for _ in range(2)]


def test_footwear_and_duplicate_costume_queries_follow_project():
    assert C.footwear_query("red sneakers","A green pleated skirt.")[2:4]==["red sneaker","green skirt"]
    assert C.footwear_query("yellow boots","A navy blue cotton pinafore dress.")[2:4]==["yellow boot","blue skirt"]


def test_references_require_two_independent_matches_and_skip_lighting_drift():
    design=pair([150,95,65])
    samples={"a":pair([140,85,55],200),"b":pair([155,100,70],215),"c":pair([225,188,176]),"d":None}
    value,used=C.target_for(design,samples)
    assert set(used)=={"a","b"}
    assert value==pytest.approx([150,95,65])
    del samples["b"]
    assert C.target_for(design,samples)[0] is None


def fixture(tmp_path):
    im=Image.new("RGB",(400,600),"white")
    rows=[]
    for x in (80,240):
        for label,y,h,color in (("boot",120,180,(225,184,30)),("white sock",68,52,(210,204,192)),
                                ("above cuff",0,70,(224,188,176))):
            mask=Image.new("L",im.size)
            ImageDraw.Draw(mask).rectangle([x,y,x+79,y+h-1],fill=255)
            im.paste(color,(0,0,*im.size),mask)
            rows.append(dict(label=label,score=.7,box=[x/400,y/600,.2,h/600],mask=C.X.encode(mask)))
    file=tmp_path/"test.png"
    im.save(file)
    return file,rows


def test_clipped_legs_use_independent_cuffs_and_never_admit_socks(tmp_path):
    frame=fixture(tmp_path)
    left,right=C.lower(frame)
    assert left["mask"].getbbox()==(80,0,160,68)
    assert right["mask"].getbbox()==(240,0,320,68)
    assert not C.lower(frame,[[0,0,.1,.4],[.2,0,.1,.4]])
    frame[1].pop()
    assert not C.lower(frame)


def test_separate_actors_and_bad_footprints_are_rejected(tmp_path):
    frame=fixture(tmp_path)
    ref=dict(query="boots",design=dict(rgb=[225,184,30],boxes=[r["box"] for r in C.candidates(frame[1],"boot")]))
    regions,checks,_=C.check_legs([frame,frame],ref,{},Image.new("L",(400,600)))
    assert not regions and checks[0]["review"]
    for x in (.12,.56):
        frame[1].append(dict(label="blue skirt",score=.6,box=[x,0,.3,.2]))
    assert not C.lower(frame)


def test_only_out_of_range_skin_changes(tmp_path):
    frame=fixture(tmp_path)
    base=Image.open(frame[0]).convert("RGB")
    rows=[dict(kind="skin",target=target,tolerance=16,mask=C.X.encode(r["mask"]),label=str(i))
          for i,(r,target) in enumerate(zip(C.lower(frame),[[149,93,65],[224,188,176]]))]
    before=A.assess(base,rows)
    output=A.balance(base,Image.new("RGB",base.size,"black"),dict(regions=rows,before=before))
    assert A.progress(before,A.assess(output,rows))=="within"
    assert np.array_equal(np.asarray(output)[68:],np.asarray(base)[68:])
    assert np.array_equal(np.asarray(output)[:,200:],np.asarray(base)[:,200:])


def test_reject_stale_character_guidance(monkeypatch):
    guide=dict(character="c"*64,sequence="a"*64,adaptive="b"*64,x=.5,y=.5,scale=1,mirror=False,
               points=[[0,0],[1,0],[1,1],[0,1]],zones=[])
    card=dict(guide=guide,n=3,sha256="current")
    monkeypatch.setattr(C,"plan",lambda *a:card)
    assert A.bind(None,None,"S03",card,guide)==card
    with pytest.raises(P.Conflict):
        A.bind(None,None,"S03",card,dict(guide,sequence="b"*64))
    for edit in [dict(guide,character=None),dict(guide,character="x"),{k:v for k,v in guide.items() if k!="sequence"}]:
        with pytest.raises(ValueError):
            E.validate(edit,dict(width=640,height=1120))
