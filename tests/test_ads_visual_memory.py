import json
import pytest
from ads import film_memory as FM, predictive as PD, project as P, visual_memory as VM, still_review, shotruns
from test_ads_desktop_refs import Local, with_still
from test_ads_film_memory import plan
from test_ads_scene_review import setup_review, vision


def save(p, sid="S01", iid="A", phase="opening", **values):
    return FM.edit(p, dict(op="visual_state", created=p["created"], rev=p["rev"],
                           id=sid, item=iid, phase=phase, values=values))


def test_replay_each_axis_persistence_and_clear(tmp_path):
    p=plan()
    save(p, moisture="dry", detail="  single   blue cuff  ")
    save(p, phase="exit", moisture="wet")
    save(p, "S02", condition="torn")
    save(p, "S04", phase="exit", reset=True)
    P.save(tmp_path,p)
    p=P.load(tmp_path,p["name"])
    film=VM.timeline(p)
    assert film["S01"]["A"]["entry"]["moisture"]["value"]=="dry"
    assert film["S03"]["A"]["entry"]==dict(
        moisture=dict(shot="S01", phase="exit", source="saved", value="wet"),
        detail=dict(shot="S01", phase="opening", source="saved", value="single blue cuff"),
        condition=dict(shot="S02", phase="opening", source="saved", value="torn"))
    assert not film["S05"]["A"]["entry"]
    assert film["S04"]["A"]["entry"] and not film["S04"]["A"]["exit"]
    assert not film["S03"]["B"]["entry"]
    save(p,"S04",phase="exit")
    assert "visual_states" not in p["shots"]["S04"]
    assert VM.timeline(p)["S05"]["A"]["entry"]==film["S03"]["A"]["entry"]


def test_script_localized_and_no_rain_guessing():
    p=plan()
    p["shots"]["S01"].update(opens="Close on Ana's left shoulder outside the umbrella, her blue shirt beginning to darken with rain.",
                              cuts=[dict(action="Raindrops darken the blue cotton across Ana's left shoulder.")])
    p["shots"]["S02"].update(opens="Lee is not wet. Ana walks on wet paving. The red bag is torn.")
    p["shots"]["S03"].update(opens="Ana's coat is dry.")
    t=VM.timeline(p)
    assert t["S01"]["A"]["entry"]["moisture"]["value"]=="left shoulder damp"
    assert t["S02"]["A"]["entry"]["moisture"]["value"]=="left shoulder wet"
    assert not t["S02"]["B"]["entry"]
    assert t["S02"]["O"]["entry"]["condition"]["value"]=="torn"
    assert t["S03"]["A"]["entry"]["moisture"]["value"]=="coat dry"
    assert VM._read("Rain soaks Ana's cream shirt across the left shoulder.","Ana")=={"moisture":"left shoulder soaked"}
    request="When did Ana's shoulder get wet?"
    history=FM.evidence(FM.overview(p,request,["S02"]),request)
    assert history==["S01 opening · Ana · left shoulder damp","S01 exit · Ana · left shoulder wet","S03 opening · Ana · coat dry"]


@pytest.mark.parametrize("transition",["reflection","new sequence","time jump","flashback"])
def test_cutaway_later_entrance_and_boundaries(transition):
    p=plan()
    save(p, condition="scuffed")
    p["shots"]["S02"]["first"]=["B"]
    with pytest.raises(ValueError):
        save(p,"S02",moisture="wet")
    save(p,"S02",phase="exit",moisture="damp")
    p["shots"]["S04"]["continuity_intent"]=dict(transition=transition)
    t=VM.timeline(p)
    assert not t["S02"]["A"]["entry"]
    assert set(t["S03"]["A"]["entry"])=={"condition","moisture"}
    assert not t["S04"]["A"]["entry"]


def test_variant_and_project_guards():
    p=plan()
    save(p, detail="blue hat")
    p["library"]["X"]=dict(p["library"]["A"], id="X", base="A")
    p["shots"]["S02"]["uses"]=[dict(item="X", role="person")]
    t=VM.timeline(p)
    assert not t["S02"]["X"]["entry"] and not t["S03"]["A"]["entry"]
    for bad in [dict(moisture="unknown"),dict(detail="a"*161),dict(reset="no"),dict(owner="A")]:
        with pytest.raises(ValueError):
            save(p,**bad)
    with pytest.raises(P.Conflict):
        FM.edit(p,dict(op="visual_state",rev=-1,created=p["created"]))
    with pytest.raises(ValueError):
        save(p,iid="H",detail="foo")
    p["scenes"][0]["locked"]=True
    with pytest.raises(ValueError,match="Unlock"):
        save(p,detail="red")


def test_matching_approved_frame_only(tmp_path):
    _,p,v=with_still(tmp_path)
    def ref():
        return VM.timeline(p)["S03"]["CH_MILI"]["reference"]
    assert ref()["sha"]==v["sha256"]
    p["shots"]["S01"]["still"]["approved"]=None
    assert ref() is None
    p["shots"]["S01"]["still"]["approved"]=v["n"]
    p["library"]["CH_MILI"]["approved"]=1
    assert ref() is None


def test_handoff_in_director_context():
    p=plan()
    x=FM.panel(p,"S44")["current"]["visual_states"]["O"]
    assert (x["owner"],x["end_owner"])==("Ana","Lee")
    assert "end_owner" in FM.direction(p,"S44")


def test_review_key_prompt_and_manual_wording(tmp_path):
    root,p,b=setup_review(tmp_path)
    old=PD.report(p,"S01",plan={})
    save(p,iid="CH_MILI",detail="blue scarf tucked in")
    save(p,iid="CH_MILI",phase="exit",detail="scarf removed")
    c=still_review.context(p,"S01","local")
    assert c["key"]!=b["key"]
    def visual(system,user,schema,images):
        if "observed" in schema["properties"]:
            return dict(observed="described",visibility="visible",evidence="Blue scarf tucked into collar.")
        if "verdict" in schema["properties"]:
            return dict(verdict="match",visibility="visible",evidence="Blue scarf tucked into collar.")
        if "camera" not in schema["properties"]:
            assert "blue scarf tucked in" in json.dumps(json.loads(user)["opening_visual_states"])
            assert "scarf removed" not in user
        return vision(system,user,schema,images)
    still_review.compare(root,p,c,visual)
    assert PD.report(p,"S01",plan={})["key"]!=old["key"]
    assert PD.report(p,"S01",plan={},source="accepted")["guidance"]==""
    P.save(root,p)
    card=shotruns.still_dry_run(root,p["name"],Local(tmp_path),"S01")
    caption=card["plan"]["image_direction"]["caption"]
    assert "blue scarf tucked in" in caption and "scarf removed" not in caption
    assert "scarf removed" in PD.report(p,"S03",plan={})["guidance"]


def test_watch_removal_ends_at_explicit_return(tmp_path):
    from ads import accessories, blocking
    _,p,_=with_still(tmp_path)
    iid="CH_MILI"
    assert iid in blocking.frame_items(p,"S01")
    p["library"][iid]["descriptions"]={"FULL":"A silver wristwatch on the left wrist."}
    p["shots"]["S01"]["cuts"][0]["action"]="Mili removes her watch."
    t=VM.timeline(p)
    assert "wristwatch" not in t["S01"][iid]["entry"]
    records=VM.cues(t["S03"])
    assert "wristwatch removed" in VM.guidance(records)
    assert not accessories.designs(p,[iid],records=records)
    save(p,"S03",iid,wristwatch="worn")
    assert accessories.designs(p,[iid],records=VM.cues(VM.timeline(p)["S03"]))
    with pytest.raises(ValueError):
        save(p,"S03",iid,necklace="removed")


def test_no_automatic_watch_repair_after_removal(tmp_path):
    from test_ads_interactions import scene
    root,p,_=scene(tmp_path)
    iid="CH_TARA"
    p["library"][iid]["descriptions"]={"FULL":"White shirt; a silver wristwatch on the left wrist."}
    save(p,iid=iid,wristwatch="removed")
    P.save(root,p)
    job,images=shotruns._still_job(root,p["name"],Local(tmp_path),dict(id="S01",seed=101))
    assert "wristwatch removed" in job["ideogram_caption"]
    assert "exactly one wristwatch" not in job["ideogram_caption"]
    assert job["evidence"]["visual_states"]
    v=shotruns.collect_still(root,p,job,images[0])
    c=still_review.context(p,"S01","local",v["n"])
    assert not c["anatomy"]["wrists"] and not c["accessories"]
