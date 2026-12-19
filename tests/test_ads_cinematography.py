import copy
import json

import pytest
from ads import cinematography as D, compile as CP, project as P
from test_ads_cinema import film
from test_ads_desktop_refs import Local
from test_ads_guard_routes import _calls


def setup(tmp_path):
    root, p, b = film(tmp_path)
    b.update(mode="balanced",model="local")
    P.add_scene(p, "2",place="HOLLOW",light="NIGHT")
    p["scenes"][0]["shots"].remove("S03")
    p["scenes"][1]["shots"]=["S03"]
    p["shots"]["S03"]["scene"]="2"
    P.save(root,p)
    b["rev"]=p["rev"]
    return root,p,b


def test_preview_is_read_only_and_respects_protections(tmp_path):
    root,p,b=setup(tmp_path)
    data=D.preview(root,b,None,lambda:"local")
    assert P.load(root,p["name"])==p
    first,second=data["scenes"]
    assert first["rows"][0]["protected"]=="Approved opening"
    assert first["rows"][1]["next_camera"]=="static"
    assert second["rows"][0]["match"]=="S01"
    assert second["rows"][0]["next_camera"].startswith("slow push")
    assert D.preview(root,dict(b,mode="still"),None,lambda:"local")["scenes"][1]["rows"][0]["next_camera"]=="static"
    for extra in [dict(kept=1),dict(continuity_intent={"transition":"time jump"})]:
        q=copy.deepcopy(p)
        q["shots"]["S03"].update(extra)
        last=D._plan(D._timeline(q),"fluid",{})[-1]["rows"][0]
        if "kept" in extra:
            assert last["protected"]=="Kept take"
        else:
            assert last["match"]==""
    p["scenes"][1]["locked"]=True
    assert D._timeline(p)[1]["rows"][0]["protected"]=="Scene locked"


def test_repeated_plan_keeps_existing_words_and_moves(tmp_path):
    _,p,b=setup(tmp_path)
    shot=p["shots"]["S03"]["cuts"][0]
    shot["camera"]="track left"
    D.commit(p,dict(b,selected=["S03.1"]))
    assert shot["camera"]=="track left"
    assert "Blue-grey moonlight" in shot["look"]
    assert D._timeline(p)[1]["rows"][0]["protected"]=="Existing look"
    with pytest.raises(ValueError):
        D.commit(p,dict(b,selected=["S03.1"]))


def test_guarded_routes_undo_and_render_paths(tmp_path):
    root,p,b=setup(tmp_path)
    runner=Local(tmp_path)
    (code,plan),(status,result)=_calls(root,runner,tmp_path,[
        ("cinema/film",b),("cinema/commit",dict(b,selected=["S02.1","S03.1"]))])
    assert code==status==200 and result["changed"]==2
    saved=P.load(root,p["name"])
    assert saved["shots"]["S01"]==p["shots"]["S01"]
    row=plan["scenes"][1]["rows"][0]
    assert row["next_look"]==saved["shots"]["S03"]["cuts"][0]["look"]
    assert row["next_look"][:24] in CP.still_plan(saved,"S03")["prompt"]
    assert row["next_camera"] in CP.clip_prompt(saved,"S03")["text"]
    with pytest.raises(P.Conflict):
        D.commit(saved,dict(b,undo=True))
    b["rev"]=saved["rev"]
    q=copy.deepcopy(saved)
    q["shots"]["S03"]["cuts"][0]["camera"]="pan"
    with pytest.raises(ValueError):
        D.commit(q,dict(b,undo=True))
    assert _calls(root,runner,tmp_path,[("cinema/commit",dict(b,undo=True))])[0][0]==200
    assert P.load(root,p["name"])["shots"]==p["shots"]


def test_ai_validates_scene_and_only_quotes_action(tmp_path):
    root,p,b=setup(tmp_path)
    b["ai"]=True
    def answer(system,user,schema):
        assert len(json.loads(user)["scenes"])==2 and set(schema["required"])=={"1","2"}
        return {"1":dict(cut="S02.1",move="hold",focus="the wrong umbrella"),
                "2":dict(cut="S03.1",move="hold",focus="the lantern")},{}
    result=D.preview(root,b,answer,lambda:"local")
    assert result["beats"]["1"]["focus"]==""
    assert "wrong umbrella" not in str(result)
    r=result["scenes"][1]["rows"][0]
    assert "the lantern" in r["next_look"] and r["next_camera"]=="static"
    D.commit(p,dict(b,beats=result["beats"],selected=["S03.1"]))
    assert p["shots"]["S03"]["cuts"][0]["look"]==r["next_look"]
    with pytest.raises(ValueError):
        D.preview(root,b,answer,iter(["local","local","other"]).__next__)
    with pytest.raises(ValueError):
        D.preview(root,b,lambda *a:{"1":dict(cut="S03.1",move="hold",focus="the lantern")},lambda:"local")


def test_no_partial_edits_or_adjacent_camera_moves(tmp_path):
    _,p,b=setup(tmp_path)
    original=copy.deepcopy(p)
    for selected in (["S03.1","S01.1"],["S03.1","S03.1"],["S03.1","missing"],[]):
        with pytest.raises(ValueError):
            D.commit(p,dict(b,selected=selected))
        assert p==original
    p["shots"]["S02"]["cuts"][0]["camera"]="track left"
    last=D._plan(D._timeline(p),"fluid",{})[-1]["rows"][0]
    assert last["next_camera"]=="static"
    assert "neighboring" in last["why"]


def test_direction_span_rejects_mismatched_identity_or_side():
    action="Greying Father tilts the umbrella. His left shoulder is wet."
    assert not D._focus(action,"his right shoulder")
    assert not D._focus(action,"Young Father")
    assert "His left shoulder" in D._focus(action,"his left shoulder")
    assert not D._focus(action,"left should")


def test_location_light_flows_into_insert_until_time_jump(tmp_path):
    _,p,b=setup(tmp_path)
    p["text"]["lights"]["NIGHT"]="Daylight"
    p["shots"]["S01"]["cuts"][0]["action"]="Heavy rain falls."
    rows=D._plan(D._timeline(p),"balanced",{})
    assert "Diffuse skylight" in rows[0]["rows"][1]["next_look"]
    assert "Diffuse skylight" in rows[1]["rows"][0]["next_look"]
    p["shots"]["S03"]["continuity_intent"]={"transition":"time jump"}
    assert "Diffuse skylight" not in D._plan(D._timeline(p),"balanced",{})[1]["rows"][0]["next_look"]
