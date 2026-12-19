import numpy as np
from PIL import Image
import pytest
from ads import evidence_repair as E, adaptive_depth as A, project as P, spatial_edit


def pair():
    approved=dict(n=1,sha256="original",status="approved")
    draft=dict(n=3,sha256="draft",status="draft",
               provenance=dict(revision=dict(parent=1,sha256="original")))
    return dict(shots={"S01":dict(still=dict(versions=[approved,draft],approved=1))}),draft


@pytest.mark.parametrize("versions",[[True,3],[1,1],[1,4],[2,3],[],None,[3,1,3]])
def test_pair_requires_approval_and_a_real_draft(versions):
    p,_=pair()
    with pytest.raises(ValueError):
        E.plan(None,p,"S01",dict(versions=versions,item="FATHER"))


def test_independent_or_replaced_stills_cannot_drive_an_edit():
    p,v=pair()
    args=(None,p,"S01",dict(versions=[1,3],item="FATHER"))
    v["provenance"]["revision"]["sha256"]="different"
    with pytest.raises(P.Conflict):
        E.plan(*args)
    v["provenance"]={}
    assert not E.plan(*args)["available"]


def test_evidence_cannot_be_combined_with_a_manual_mask_or_replayed(monkeypatch):
    guide=dict(x=.5,y=.5,scale=1,mirror=False,points=[[0,0],[1,0],[1,1],[0,1]],
               zones=[],adaptive="a"*64,evidence=dict(item="GIRL",versions=[1,3]))
    with pytest.raises(ValueError,match="evidence"):
        spatial_edit.validate(dict(guide,locks=[]),None)
    p,v=pair()
    monkeypatch.setattr(E,"suggest",lambda *a:E.hold(v,"Already attempted"))
    with pytest.raises(P.Conflict):
        A.bind(None,p,"S01",v,guide)


def boots(height):
    y,x=np.indices((240,180))
    image=np.full((240,180,3),255,dtype="uint8")
    feet=[]
    for center in (45,135):
        bottom=220-((x-center)/10)**2
        foot=(abs(x-center)<32)&(y>20)&(y<bottom)
        image[foot]=[240,180,18]
        image[foot&(y>=bottom-height)]=[30,25,26]
        feet.append(foot)
    return dict(pixels=image,boots=feet)


@pytest.mark.parametrize("a,b,design,restore",[(17,27,17,True),(1,9,19,False)])
def test_both_feet_improve_without_touching_protected_pixels(a,b,design,restore):
    approved,source,ref=map(boots,(a,b,design))
    regions,mode=E.sole_regions(approved,source,ref,1.)
    assert mode==restore and len(regions)==2
    original=Image.fromarray(approved["pixels"])
    frame=Image.fromarray(source["pixels"])
    before=A.assess(frame,regions)
    assert not any(row["within"] for row in before)
    result=A.balance(frame,Image.new("RGB",frame.size,"white"),dict(regions=regions,before=before),original)
    union=np.logical_or.reduce([np.asarray(E.X.bitmap(r["mask"]))>0 for r in regions])
    assert np.array_equal(np.asarray(result)[~union],source["pixels"][~union])
    assert A.progress(before,A.assess(result,regions))=="within"
    with pytest.raises(P.Conflict):
        E.condition(frame,regions[0])
    if not restore:
        for foot in source["boots"]:
            # No yellow islands in the middle of the reconstructed sole.
            ink=(np.asarray(result).max(2)<90)&foot
            for column in ink.T:
                assert np.all(np.diff(np.flatnonzero(column))==1)


def test_partial_or_unregistered_boot_is_held():
    source=boots(9)
    foot=source["boots"][0]
    foot[:,0]=True
    assert E.contour(foot,E.V.band(foot,.8,1),source["pixels"],55) is None
    assert not E.sole_regions(boots(9),source,boots(19),35)[0]
    source["boots"].reverse()
    assert not E.sole_regions(boots(9),source,boots(19),1)[0]


def test_shoulder_holds_inside_target_and_binds_an_outlier(monkeypatch):
    p,v=pair()
    selection=dict(versions=[1,3],item="FATHER")
    monkeypatch.setattr(A,"plan",lambda *a:dict(n=3,available=True,guide=dict(adaptive="a"*64),
                        correction=dict(regions=[dict(kind="cloth")])))
    args=(None,p,"S01",v,[(None,),("path",)],selection,"stamp")
    monkeypatch.setattr(A,"compare_file",lambda *a:[dict(within=True)])
    assert not E.shoulder(*args)["available"]
    monkeypatch.setattr(A,"compare_file",lambda *a:[dict(within=False)])
    card=E.shoulder(*args)
    assert card["guide"]["evidence"]==selection
    assert card["guide"]["adaptive"]!="a"*64


def test_existing_rgb_sole_guides_remain_compatible():
    region=dict(kind="sole",mask=E.mask_data(np.ones((48,48),bool)))
    assert A.read_value(Image.new("RGB",(48,48),(10,22,44)),region)==[10,22,44]
