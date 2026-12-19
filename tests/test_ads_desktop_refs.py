import copy
from pathlib import Path
import pytest
from PIL import Image

from ads import visual_refs as VR, project as PR, shotruns as SR, links as LK, recipes as RC
from test_ads_blocking import _ready
from test_ads_m4 import Runner


class Local(Runner):
    def engines(self):
        return [dict(id="ideogram_46_dev", family="ideogram46", usable=True, steps=["frames"], max_refs=4)]


def with_still(tmp_path):
    root, p = _ready(tmp_path)
    src = tmp_path / "source.png"
    Image.new("RGB", (192, 320), "#a27656").save(src)
    v = PR.add_still(root, p, "S01", str(src), LK.still_inputs(p, "S01"))
    PR.approve_still(p, "S01", v["n"])
    sh=copy.deepcopy(p["shots"]["S01"])
    sh.update(id="S03", still=dict(versions=[],approved=None))
    p["shots"]["S03"]=sh
    p["scenes"][0]["shots"].append("S03")
    return root,p,v


def test_connections_match_versions_not_names(tmp_path):
    root,p,v = with_still(tmp_path)
    rows=VR.connections(p)["S03"]
    assert rows[0]["source"]["id"]=="S01" and "match S01" in VR.brief(p,"S03")
    assert VR.match_frame(p,"S03")["sha256"] == v["sha256"]
    p["library"]["CH_MILI"]["approved"]=1
    assert VR.connections(p)["S03"][0]["source"] is None
    assert VR.match_frame(p,"S03") is None
    p["shots"]["S01"]["still"]["versions"][0]["inputs"]=None
    assert VR.connections(p)["S03"][0]["source"] is None


def test_shot_edit_keeps_source_and_checks_every_reference(tmp_path):
    root,p,v = with_still(tmp_path)
    PR.save(root,p)
    p=PR.load(root,p["name"])
    runner=Local(tmp_path)
    body=dict(id="S01",rev=p["rev"],created=p["created"],sha256=v["sha256"],n=v["n"],refs=["CH_MILI"],change="Change the sleeve")
    job,images=SR.revision_job(root,p["name"],runner,body)
    assert job["snapback"] and "image 1" in job["prompt"]
    assert len(images)==2 and Path(images[0]).name==Path(v["file"]).name
    child=SR.collect_still(root,p,job,images[0])
    assert child["n"]==2 and child["status"]=="draft" and p["shots"]["S01"]["still"]["approved"]==1
    assert child["provenance"]["revision"]["parent"]==1
    for extra in [dict(refs=["../unsafe"]),dict(refs=["CH_MILI"]*4),dict(sha256="old"),dict(change=" ")]:
        with pytest.raises(ValueError):
            SR.revision_job(root,p["name"],runner,dict(body,**extra))
    with pytest.raises(PR.Conflict):
        SR.revision_job(root,p["name"],runner,dict(body,rev=-1))


def test_anchor_and_crop_obey_limits(tmp_path):
    root,p,v=with_still(tmp_path)
    runner=Local(tmp_path)
    p["shots"]["S03"]["cuts"][0].update(action="Mili and Tara are standing beside the lantern")
    pl=SR._studio_plan(p,"S03",None,None,4,runner.engines())
    assert pl.get("anchor") and RC.picture_count(pl)==4
    assert not SR._studio_plan(p,"S03",None,None,3,runner.engines()).get("anchor")
    p["shots"]["S03"]["cuts"][0].update(size="CU",framing="CU",action="Close on Mili's left shoulder")
    pl=SR._studio_plan(p,"S03",None,None,4,runner.engines())
    assert pl["inputs"][0]["detail"]=="shoulder_left"
    path=VR.image_path(root,p["name"],pl,0,str(tmp_path))
    assert Image.open(path).size == (pl["width"],pl["height"])
    assert VR.image_path(root,p["name"],pl,0,str(tmp_path)) == path


def test_two_hands_have_distinct_owners_and_ambiguous_sides_are_not_guessed(tmp_path):
    root,p,v = with_still(tmp_path)
    sh = p["shots"]["S03"]
    sh["cuts"][0].update(size="CU",framing="CU")
    sh["opens"] = "Mili's large brown right hand is open, and Tara's small left hand is reaching."
    assert VR.crop_for(p,"S03","CH_MILI") == "hands_right"
    assert VR.crop_for(p,"S03","CH_TARA") == "hands_left"
    sh["opens"] = "Tara's left hand at the right of frame. Mili holds out a hand."
    assert VR.crop_for(p,"S03","CH_MILI") == ""
    assert VR.crop_for(p,"S03","CH_TARA") == "hands_left"
    sh["opens"] = "Mili's left hand and right hand."
    assert not VR.crop_for(p,"S03","CH_MILI")


def test_stale_frames_and_changed_prop_states_do_not_supply_anchors(tmp_path):
    root,p,v = with_still(tmp_path)
    lantern = next(u for u in p["shots"]["S03"]["uses"] if u["item"]=="OB_LANTERN")
    lantern["job"]="folded shut"
    assert VR.match_frame(p,"S03") is None
    rows={r["id"]:r for r in VR.connections(p)["S03"]}
    assert rows["OB_LANTERN"]["source"] is None
    assert rows["CH_MILI"]["source"]["id"]=="S01"
    v["inputs"]["items"]["CH_TARA"]="stale"
    assert LK.still_state(p,"S01")["state"]=="needs_redoing"
    assert not any(r["source"] for r in VR.connections(p)["S03"])


def test_revision_uses_detail_crop_and_tracks_approved_source_change(tmp_path):
    root,p,v = with_still(tmp_path)
    sh=p["shots"]["S03"]
    sh["opens"]="Mili's left shoulder."
    sh["cuts"][0].update(size="CU",framing="CU")
    parent=PR.add_still(root,p,"S03",str(tmp_path/"source.png"),{"items":{}})
    PR.save(root,p)
    p=PR.load(root,p["name"])
    body=dict(id="S03",rev=p["rev"],created=p["created"],sha256=parent["sha256"],n=parent["n"],
              refs=["CH_MILI","shot:S01"],change="Restore the sleeve",detail_refs=True)
    job,images=SR.revision_job(root,p["name"],Local(tmp_path),body)
    assert Path(images[1]).name.startswith("crop_")
    assert job["revision"]["references"][0]["detail"]=="shoulder_left"
    child=SR.collect_still(root,p,job,images[0])
    assert child["inputs"]["matches"]=={"S01":v["sha256"]}
    PR.approve_still(p,"S03",child["n"])
    assert LK.still_state(p,"S03")["state"]=="approved"
    p["shots"]["S01"]["still"]["approved"]=None
    assert LK.still_state(p,"S03")["state"]=="needs_redoing"
