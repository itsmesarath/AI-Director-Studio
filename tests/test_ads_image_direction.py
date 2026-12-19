import json
from pathlib import Path
from ads import image_direction as direction, ideogram, project, shotruns, precision
from test_ads_blocking import _ready
from test_ads_desktop_refs import Local


def test_caption_is_exact_and_keeps_real_slots(tmp_path):
    root, p = _ready(tmp_path)
    p.setdefault("text", {})["style"] = "Watercolour and pencil."
    p["shots"]["S01"]["cuts"][0]["look"] = "Soft side light from the right"
    project.save(root,p)
    runner = Local(tmp_path)
    card = shotruns.still_dry_run(root,p["name"],runner,"S01")
    spec = card["plan"]["image_direction"]
    job, images = shotruns._still_job(root,p["name"],runner,dict(id="S01",seed=3))
    text, magic = ideogram.job_text(job,len(images))
    assert not magic and text == spec["caption"]
    assert len(spec["roles"]) == len(images) == len(job["evidence"]["order"])
    caption = json.loads(text)["instruction_caption"]
    assert list(caption) == ["high_level_instruction","content_change_instructions","content_that_stay_the_same",
                             "style_change_instructions","style_that_stay_the_same"]
    for rows in list(caption.values())[1:]:
        assert all(list(r) == ["type","desc"] for r in rows)
    assert "side light from the right" in text and "Watercolour" in text and "mm lens" not in text
    assert "Picture 1" not in text and "Image 1" in text
    graph = ideogram.graph(text, images, 3, "test", magic=magic, snapback=False)
    assert "magic" not in graph and "lora" not in graph and "snap" not in graph
    assert graph["pos"]["inputs"]["text"] == ["text",0]
    assert graph["text"]["inputs"]["value"] == text
    assert not runner.jobs


def test_manual_prompts_and_revisions_stay_on_their_own_paths():
    job = dict(prompt="Keep this wording",prompt_source="prompter",compose_frame=True,ideogram_caption="wrong")
    text, magic = ideogram.job_text(job,1)
    assert magic and "Keep this wording" in text and "wrong" not in text
    assert ideogram.job_text(dict(job,revision={"parent":1}),2) == (job["prompt"], True)
    assert ideogram.job_text(dict(prompt="A studio portrait"),0) == ("A studio portrait",True)


def test_opening_only_angle_and_prop_direction(tmp_path):
    _, p = _ready(tmp_path)
    sh=p["shots"]["S01"]
    sh["opens"]="Mili holds the closed umbrella in her hand."
    sh["cuts"][0].update(size="CU",framing="CU, low angle",angle="low angle",action="She opens the umbrella.")
    sh["cuts"][1:]=[dict(size="MS",action="A later surprise",look="Orange light")]
    p["library"]["OB_LANTERN"].update(name="Navy umbrella")
    plan=dict(inputs=[dict(item="OB_LANTERN")],prompt="Picture 1 is the umbrella. "+sh["opens"],
              reference_lines=["Picture 1 is the umbrella."])
    spec=direction.build(p,"S01",plan)
    assert "low angle" in spec["camera"] and "handle-up" in spec["caption"]
    assert "Orange light" not in spec["caption"] and "She opens" not in spec["caption"]
    sh["opens"]="Mili carries the closed umbrella by its strap."
    assert "handle-up" not in direction.build(p,"S01",plan)["caption"]


def test_detail_requires_independent_overlap_and_preserves_surroundings():
    rows=[dict(source="grounding",score=.82,box=[.2,.3,.2,.2]),dict(source="owl",score=.42,box=[.21,.31,.2,.2])]
    assert precision.region(rows[:1]) is None
    x,y,w,h=precision.region(rows)
    assert x<.2 and y<.3 and x+w>.4 and y+h>.5
    rows[1]["box"]=[.6,.6,.1,.1]
    assert precision.region(rows) is None
    assert precision.selected("auto","Check her fingers",{},None,None)=="hand"
    assert precision.selected("off","Check his boots",{},None,None)==""


def test_real_still_crop_handoff(tmp_path,monkeypatch):
    from PIL import Image
    path = tmp_path/"frame.png"
    Image.new("RGB",(300,400),"red").save(path)
    monkeypatch.setattr(precision.vision,"inventory",lambda:({"owl":"local","grounding":"local"},{}))
    class Runner:
        lane_dir=True
    monkeypatch.setattr(precision.vision,"invoke",lambda *a:dict(detections=[
        dict(source=key,score=.9,box=[.22,.3,.12,.32]) for key in ["grounding","owl"]]))
    crop,note=precision.inspect(Runner(),path,{},"S01","still",None,"shirt")
    assert crop[0]=="Still · shirt detail" and crop[1] and "OWLv2" in note
