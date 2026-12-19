import copy
from pathlib import Path

import pytest
from PIL import Image

from ads import autonomous as AD, project as P, predictive as PD, spatial as SP
from ads import recipes as RC, sequence as SQ, visual_refs as VR
from test_ads_desktop_refs import Local, with_still
from test_ads_guard_routes import _calls


def prop(tmp_path):
    root,p,_=with_still(tmp_path)
    p["library"]["OB_LANTERN"]["description"]="An open paper lantern."
    p["shots"]["S03"]["opens"]="Mili holds the closed paper lantern."
    P.save(root,p)
    return root,P.load(root,p["name"])


def task(p):
    row=PD.flow(p)["S03"]["OB_LANTERN"]
    return AD.variant(p,row)


def request(p,t):
    return dict(name=p["name"],rev=p["rev"],created=p["created"],
                id="S03",item=t["item"],key=SQ.digest(t))


def test_guarded_variant_flow_with_true_approval_and_single_shot_link(tmp_path):
    root,p=prop(tmp_path)
    before=copy.deepcopy(p)
    runner=Local(tmp_path)
    route="continuity/autonomous"
    t=task(p)
    assert t["action"]=="prepare" and t["change"]=="closed" and before==p
    body=request(p,t)
    calls=[(route,dict(body,key="wrong")),(route,dict(body,change="a different lamp")),(route,body)]
    a,b,c=_calls(root,runner,tmp_path,calls)
    assert a[0]==409 and b[0]==200 and c[0]==409,(a,b,c)
    key=b[1]["item"]
    q=P.load(root,p["name"])
    assert task(q)["action"]=="library"
    assert q["shots"]==p["shots"]
    assert q["library"][key]["differs"]=="closed"
    plan=RC.plan(q,key,"state")
    assert plan["inputs"][0]["item"]=="OB_LANTERN" and "closed" in plan["prompt"]
    pic=tmp_path/"folded.png"
    Image.new("RGB",(35,52),"red").save(pic)
    v=P.add_version(root,q,key,str(pic),"upload")
    assert task(q)["action"]=="library"
    P.approve(q,key,v["n"])
    P.save(root,q)
    q=P.load(root,p["name"])
    t=task(q)
    assert t["action"]=="link"
    response,=_calls(root,runner,tmp_path,[(route,request(q,t))])
    assert response[0]==200,response
    q=P.load(root,p["name"])
    assert q["shots"]["S01"]==p["shots"]["S01"]
    assert key in PD.flow(q)["S03"] and not any(r["code"]=="design" for r in PD.report(q,"S03")["risks"])
    assert not runner.jobs


def test_duplicate_candidates_and_changed_files_are_not_silently_used(tmp_path):
    root,p=prop(tmp_path)
    t=task(p)
    path=Path(P.folder(root,p["name"]))/SQ.approved(p["library"][t["item"]])["file"]
    path.write_bytes(b"changed")
    with pytest.raises(ValueError,match="reference file"):
        AD.apply(root,p,request(p,t))
    P.add_follower(p,"OB_LANTERN","one","closed")
    P.add_follower(p,"OB_LANTERN","two","closed")
    assert task(p)["action"]=="choose"


def shoes(tmp_path):
    root,p,_=with_still(tmp_path)
    p["library"]["CH_MILI"]["descriptions"]["FULL"]="A child in black leather school shoes."
    p["library"]["CH_TARA"]["descriptions"]["FULL"]="An adult in black leather sandals."
    sh=p["shots"]["S03"]
    sh["opens"]="Black leather school shoes at the edge of a reflection showing Mili and Tara."
    sh["cuts"][0].update(size="CU",framing="CU",action=sh["opens"])
    return root,p


@pytest.mark.parametrize("opening",[
    "Shoes at the edge of the reflection",
    "Tara's black leather school shoes reflected in water",
    "Black shoes beside brown sandals",
    "No black leather school shoes"
])
def test_unsupported_ownership_is_never_guessed(tmp_path,opening):
    root,p=shoes(tmp_path)
    p["shots"]["S03"]["opens"]=opening
    assert not AD.footwear(p,"S03",["CH_MILI","CH_TARA"])


def test_reflection_crop_keeps_both_cast_and_respects_budget(tmp_path):
    root,p=shoes(tmp_path)
    people=["CH_MILI","CH_TARA"]
    pl=dict(inputs=[dict(SQ.approved(p["library"][i]),item=i) for i in people],detail_prompt="reflection")
    VR.insert(p,"S03",pl)
    assert pl["footwear"]["item"]=="CH_MILI" and all(not i.get("detail") for i in pl["inputs"])
    PD.support(p,"S03",pl,2)
    assert "support" not in pl
    PD.support(p,"S03",pl,3)
    assert SQ.slots(pl)[2]["detail_of"]==1 and RC.picture_count(pl)==3
    assert "Image 3" in PD.report(p,"S03",plan=pl)["guidance"]
    cropped=VR.reference_image(root,p["name"],pl["support"][0],str(tmp_path))
    assert Path(cropped).is_file()
    p["library"]["CH_TARA"]["descriptions"]=p["library"]["CH_MILI"]["descriptions"]
    assert not AD.footwear(p,"S03",people)


def test_low_angle_contact_preserves_heights_and_respects_depth(tmp_path):
    root,p=shoes(tmp_path)
    ids=["CH_MILI","CH_TARA"]
    sh=p["shots"]["S03"]
    sh["opens"]="From below, Mili and Tara walk arm in arm"
    sh["cuts"][0].update(size="WS",framing="WS, low angle")
    for i in ids:
        p["library"][i]["size_cm"]=155
    boxes={i:dict(x=x,y=.8,h=h) for i,x,h in zip(ids,[.2,.8],[.31,.27])}
    before=copy.deepcopy(boxes)
    report=SP.refine(p,sh,boxes,ids,"WS")
    assert report["after"]<report["before"] and boxes[ids[0]]["x"]<boxes[ids[1]]["x"]
    assert [boxes[i]["h"] for i in ids]==[.31,.27]
    sh["opens"]+=" in the background"
    assert not SP.refine(p,sh,before,ids,"WS")
    assert before[ids[0]]["x"]==.2


def test_luggage_follows_explicit_hand_but_never_a_release_or_jump(tmp_path):
    _,p,_=with_still(tmp_path)
    people=["CH_MILI","CH_TARA"]
    p["library"]["OB_LANTERN"]["name"]="Small suitcase"
    previous=p["shots"]["S02"]
    previous["uses"]=copy.deepcopy(p["shots"]["S03"]["uses"])
    previous["opens"]="The small suitcase hanging from Mili's left hand"
    previous["cuts"]=[dict(action="Tara holds her right hand over the water.")]
    p["shots"]["S03"]["opens"]="Seen from behind, Tara and Mili walk away arm in arm."
    assert AD.luggage(p,"S03",people,"OB_LANTERN")==dict(item="OB_LANTERN",owner="CH_MILI",hand="left",previous="S02")
    previous["cuts"][0]["action"]="Mili puts down the suitcase."
    assert not AD.luggage(p,"S03",people,"OB_LANTERN")
    previous["cuts"]=[]
    p["shots"]["S03"]["continuity_intent"]={"transition":"time jump"}
    assert not AD.luggage(p,"S03",people,"OB_LANTERN")
