import copy
import json

import pytest
from PIL import Image

from ads import cinema as C, project as P, compile as CP, links as LK
from test_ads_desktop_refs import with_still, Local
from test_ads_guard_routes import _calls


def film(tmp_path):
    root, p, _ = with_still(tmp_path)
    p["scenes"][0].update(turn="Mili lifts the lantern", intent="A light in the dark")
    p["shots"]["S03"]["cuts"][0].update(action="Mili lifts the lantern")
    P.save(root, p)
    p = P.load(root, p["name"])
    return root, p, dict(name=p["name"], created=p["created"], rev=p["rev"], scene="1")


def test_review_and_light(tmp_path):
    root, p, b = film(tmp_path)
    src = tmp_path / "bright.png"
    Image.new("RGB", (192, 320), "#fcfcff").save(src)
    P.add_still(root, p, "S03", str(src), LK.still_inputs(p, "S03"))
    P.save(root, p)
    b["rev"] = P.load(root, p["name"])["rev"]
    rows = C.scene(root, b, "local")["rows"]
    assert rows[0]["frame"]["colors"] == ["#a27656"]
    assert rows[0]["frame"]["approved"] and not rows[-1]["frame"]["approved"]
    assert [r["phase"] for r in rows] == ["Opening", "Build", "Turn"]
    assert rows[-1]["start"] == 8
    assert "brightness" in str(rows[-1]["notes"])
    p = P.load(root, p["name"])
    p["shots"]["S03"]["continuity_intent"] = dict(transition="time jump")
    P.save(root, p)
    b["rev"] = P.load(root, p["name"])["rev"]
    assert "brightness" not in str(C.scene(root, b, "local")["rows"][-1]["notes"])


def test_save_and_undo_routes(tmp_path):
    root, p, b = film(tmp_path)
    changes = [dict(id=s, index=0, camera="slow push in", look="Soft silver shadows") for s in ("S01","S03")]
    code, answer = _calls(root, Local(tmp_path), tmp_path, [("cinema/apply",dict(b,changes=changes))])[0]
    assert code == 200 and answer["changed"] == 2, answer
    saved = P.load(root, p["name"])
    assert saved["shots"]["S01"]["cuts"][0]["look"] == "Soft silver shadows"
    assert saved["shots"]["S01"]["still"] == p["shots"]["S01"]["still"]
    with pytest.raises(P.Conflict):
        C.apply(saved, dict(b,undo=True))
    b["rev"] = saved["rev"]
    assert C.scene(root, b, "local")["undo"]
    wrong = copy.deepcopy(saved)
    wrong["shots"]["S01"]["cuts"][0]["action"] = "New beat"
    with pytest.raises(ValueError):
        C.apply(wrong, dict(b,undo=True))
    C.apply(saved, dict(b,undo=True))
    assert saved["shots"] == p["shots"]


def test_reject_invalid_batch_before_change(tmp_path):
    _, p, b = film(tmp_path)
    shot = dict(id="S01", index=0, camera="static", look="Diffused light")
    original = copy.deepcopy(p)
    for extra in [shot, dict(shot,id="S99"), dict(shot,index=-1), dict(shot,id="S03", look="x"*401)]:
        with pytest.raises(ValueError):
            C.apply(p, dict(b,changes=[shot,extra]))
        assert p == original
    p["scenes"][0]["locked"] = True
    with pytest.raises(ValueError):
        C.apply(p,dict(b,changes=[shot]))


def test_direction_keeps_insert_look(tmp_path):
    _, p, b = film(tmp_path)
    sh = p["shots"]["S03"]
    sh["opens"] = "Close on Mili's left shoulder in the rain."
    sh["cuts"][0].update(size="ECU",framing="ECU",action=sh["opens"])
    C.apply(p,dict(b,changes=[dict(id="S03",index=0,camera="slow push in",look="Soft silver shadows")]))
    assert "Soft silver shadows" in CP.still_plan(p,"S03")["detail_prompt"]
    clip = CP.clip_prompt(p,"S03")["text"]
    assert "Soft silver shadows" in clip and "slow push in" in clip


def test_local_suggestion_is_preview_only(tmp_path):
    root, p, b = film(tmp_path)
    b.update(model="local",id="S02",index=0)
    def chat(system,user,schema):
        context = json.loads(user)
        assert context["turn"] == "Mili lifts the lantern"
        assert context["target"]["id"] == "S02" and len(context["sequence"]) == 3
        return dict(camera="static",look="Backlit",reason="Emphasize the leaf"), {}
    assert C.suggest(root,b,chat,lambda:"local")["look"] == "Backlit"
    assert P.load(root,p["name"]) == p
    with pytest.raises(ValueError):
        C.suggest(root,b,lambda *a: {},lambda:"local")
    with pytest.raises(ValueError):
        C.suggest(root,b,chat,iter(["local","other"]).__next__)


def test_fast_reversal_and_no_invented_turn():
    def row(move):
        return dict(action="Rain falls",purpose="",size="MS",notes=[],index=0,frame=None,
                    transition="continuous",subject="",camera=move,angle="",seconds=1,look="")
    rows=[row("slow push in"),row("pull out"),row("static")]
    C._review(rows,"Day","")
    assert "reverses" in str(rows[1]["notes"]) and "two seconds" in str(rows[1]["notes"])
    assert "similar" in str(rows[2]["notes"])
    assert rows[1]["proposal"]["camera"] == "static"
    assert all(r["phase"]!="Turn" for r in rows)


def test_vision_sees_only_a_verified_opening_frame(tmp_path):
    root, p, b = film(tmp_path)
    b.update(model="local",id="S01",index=0,draft=dict(camera="pan left",look="Soft light"))
    def vision(system,user,schema,images):
        assert len(images)==1 and images[0]
        assert json.loads(user)["target"]["camera"] == "pan left"
        return dict(camera="static",look="Backlit",reason="Reveal the lantern")
    assert C.suggest(root,b,None,lambda:"local",vision)["with_image"]
    with pytest.raises(ValueError):
        C.suggest(root,dict(b,id="S03"),None,lambda:"local",vision)
