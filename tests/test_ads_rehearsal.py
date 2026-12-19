import copy
import pytest
from ads import rehearsal as R, previz as V, project as P
from test_ads_previz import setup
from test_ads_cinematography import setup as through_film


def test_rehearsal_is_ephemeral_and_preserves_frame_and_audio_timing(tmp_path):
    root,p,b=setup(tmp_path)
    p.setdefault("cut",{})["lanes"]=[dict(kind="music",start_s=1,seconds=4)]
    before=copy.deepcopy(p)
    rehearsal=R.build(p,b,root)
    assert p==before
    assert rehearsal["frames"]==360
    assert rehearsal["lanes"][0]["start_s"]==1
    assert [r["start"] for r in rehearsal["rows"]]==[0,120,192,240]
    assert all(r["diagram"] and not r["file"] for r in rehearsal["rows"] if r["index"])


def test_draft_opt_in_and_saved_art_take_precedence(tmp_path):
    root,p,b=through_film(tmp_path)
    p["shots"]["S01"]["still"]["approved"]=None
    assert R.build(p,b)["rows"][0]["diagram"]
    assert R.build(p,dict(b,drafts=True))["rows"][0]["source"]=="Draft v1"
    spec=V.plan(p)["rows"][0]["spec"]
    changes={"S01/0":dict(spec,art="CH_MILI",move="left",frames=11)}
    r=R.build(p,dict(b,drafts=True,changes=changes))["rows"][0]
    assert r["file"]==V.approved(p["library"]["CH_MILI"])["file"]
    assert r["board"] and r["spec"]["move"]=="left" and r["end"]==11


def test_uses_only_selected_proposals_and_keeps_stored_camera(tmp_path):
    root,p,b=through_film(tmp_path)
    film=dict(mode="balanced",selected=["S03.1"])
    b.update(film=film)
    data=V.action(root,dict(b,rehearsal=True,op="load"))
    last=data["rows"][-1]
    assert last["proposed"] and last["spec"]["move"]=="push"
    assert all(not r["proposed"] for r in data["rows"][:-1])
    assert last["plate"] and last["source"]=="Library layout"
    assert P.load(root,p["name"])==p
    p["shots"]["S03"]["camera_fx"]=dict(move="down")
    assert R.build(p,b)["rows"][-1]["spec"]["move"]=="down"
    with pytest.raises(ValueError):
        R.build(p,dict(b,film=dict(film,selected=["S01.1"])))
    with pytest.raises(P.Conflict):
        V.action(root,dict(b,rehearsal=True,op="load",rev=-1))


def test_scene_dips_respect_motion_carry_and_override(tmp_path):
    _,p,b=through_film(tmp_path)
    assert "fade_in" not in R.build(p,b)["rows"][-1]
    rows=R.build(p,dict(b,transition="scene"))["rows"]
    assert rows[-1]["fade_in"]==rows[-2]["fade_out"]==dict(color="black",frames=8)
    p["shots"]["S03"]["join"]="motion"
    assert "fade_in" not in R.build(p,dict(b,transition="scene"))["rows"][-1]
    p["shots"]["S03"]["camera_fx"]=dict(dip="white",span=5)
    assert R.build(p,b)["rows"][-1]["fade_in"]==dict(color="white",frames=5)


def test_projection_and_direction_words():
    assert R._walk("Mili walks toward the camera", "Mili","Mili")==2
    assert R._walk("Mili looks left and points to the right", "Mili","Mili")==0
    assert R._walk("Mili walks to the left", "Tara","Tara")==0
    assert R._walk("Mili walks to the left", "Mili","Mili")==-1
    assert len(R.poses())==25


def test_rehearsal_can_finish_on_a_closing_connection(tmp_path):
    import asyncio
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes
    root,p,b=through_film(tmp_path)
    async def check():
        routes=web.RouteTableDef()
        web_routes.attach(routes,dict(root=root,old_dir=str(tmp_path/"old"),resolve=lambda t:None))
        app=web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as client:
            response=await client.post("/ads/api/previz",headers={"Connection":"close"},
                                       json=dict(b,op="load",rehearsal=True))
            result=await response.json()
            assert result["ok"] and result["rows"][-1]["plate"]
    asyncio.run(check())


def test_shelter_tilt_tracks_the_named_character_only(tmp_path):
    _,p,b=through_film(tmp_path)
    sh=p["shots"]["S03"]
    p["library"]["OB_LANTERN"]["name"]="Navy umbrella"
    sh["cuts"][0]["action"]="Mili stands to the left. Tara tilts the navy umbrella toward Mili."
    sh["blocking"]={"boxes":{"CH_MILI":{"x":.2,"y":.8,"h":.4},"OB_LANTERN":{"x":.6,"y":.35,"h":.2}}}
    actors=R.build(p,b)["rows"][-1]["actors"]
    prop=next(a for a in actors if a["name"]=="Navy umbrella")
    assert prop["tilt"]==-1 and prop["end"][0]==pytest.approx(.4)
    assert next(a for a in actors if a["name"]=="Mili")["start"]==[.2,pytest.approx(.6)]


@pytest.mark.skipif(not V.C.find_ffmpeg(),reason="Needs FFmpeg")
def test_export_rehearsal_is_frame_accurate(tmp_path):
    root,p,b=through_film(tmp_path)
    data=R.build(p,dict(b,transition="scene"),root)
    for r in data["rows"]:
        r["spec"]["frames"]=12
    data["frames"]=12*len(data["rows"])
    result=V.render(root,p,data,False)
    assert result["verification"]["ok"] and result["verification"]["frames"]==data["frames"]
    assert p==P.load(root,p["name"])
