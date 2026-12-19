"""AI Director Studio: the faults the first real film found (The Paper Boat, 2026-11-15), each with its test.
  1. a still's wording names everyone in the shot, and warns when it does not say where they are
  2. a picture of a place is asked for by what is in view, and a look that names people is flagged
  3. a relight can be kept as the engine made it, so weather it took away stays away
  4. a shot can be changed by hand, and taken out while nothing is made for it
(5, the export's peak limit, is in test_ads_m5.py with the real export.)"""
import copy

import numpy as np
import pytest
from PIL import Image

from ads import compile as CP
from ads import edit as ED
from ads import lint as LN
from ads import links as LK
from ads import project as PR
from ads import recipes as RC


def _png(path, colour, size=(72, 128)):
    Image.new("RGB", size, colour).save(str(path), format="PNG")
    return str(path)


def _film(root, tmp_path, style="Hand-painted 2D animation: a soft watercolour painting with clean dark line art"):
    p = PR.new("boat")
    p["text"]["style"] = style
    PR.add_item(p, "PL_LANE", "place", "Lane", description="a narrow lane between whitewashed houses", place="LANE", light="DAY")
    PR.add_item(p, "PL_POND", "place", "Pond", description="a small still pond ringed with reeds", place="POND", light="DUSK")
    PR.add_item(p, "CH_MIRA", "person", "Mira", descriptions={"FULL": "a girl in a yellow dress"})
    PR.add_scene(p, "1", place="LANE", light="DAY")
    PR.add_scene(p, "2", place="POND", light="DUSK")
    lane = [{"item": "PL_LANE", "role": "place"}, {"item": "CH_MIRA", "role": "person"}]
    cut = lambda start, end, size, subject, action: {"start": start, "end": end, "size": size, "framing": size, "camera": "static", "subject": subject, "action": action}
    PR.add_shot(p, "S01", "1", length_s=10, uses=lane, cuts=[cut(0, 4, "WS", "", "Rain falls on a narrow village lane"), cut(4, 10, "MWS", "Mira", "Mira sits on a doorstep and folds a sheet of paper")])
    PR.add_shot(p, "S02", "1", length_s=6, uses=lane, cuts=[cut(0, 6, "MWS", "Mira", "Mira watches the paper boat slide away")])
    PR.add_shot(p, "S03", "2", length_s=6, uses=[{"item": "PL_POND", "role": "place"}], join="motion", cuts=[cut(0, 6, "WS", "", "The paper boat drifts between the lanterns")])
    for i, iid in enumerate(p["library"]):
        PR.add_version(root, p, iid, _png(tmp_path / f"{iid}.png", (40 * i, 80, 120)), source="upload")
        PR.approve(p, iid, 1)
    PR.save(root, p)
    return p


# ---------------------------------------------------------------- 1. stills name who is in them
def test_a_still_names_everyone_in_the_shot_and_warns_when_it_does_not_say_where(tmp_path):
    p = _film(str(tmp_path / "pr"), tmp_path)
    a = CP.still_plan(p, "S01")  # the first cut is the empty lane: what Mira does comes from the cut that is about her
    assert "The frame is a wide shot. Rain falls on a narrow village lane. Mira is clearly in the frame: Mira sits on a doorstep and folds a sheet of paper." in a["prompt"]
    assert not any("where Mira is" in w for w in a["warnings"])  # "on a doorstep" says where
    b = CP.still_plan(p, "S02")
    assert "The frame is a medium wide shot of Mira. Mira watches the paper boat slide away. Mira is clearly in the frame." in b["prompt"]
    assert any("does not say where Mira is in the frame" in w and "can come back without Mira" in w for w in b["warnings"])
    c = CP.still_plan(p, "S03")  # nobody in the shot: nobody named
    assert "clearly in the frame" not in c["prompt"] and c["warnings"] == []
    assert not CP.BAN.search(a["prompt"]) and not CP.BAN.search(b["prompt"])


# ---------------------------------------------------------------- 2. places without people
def test_a_place_is_asked_for_by_what_is_in_view_and_a_look_that_names_people_is_flagged(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    p["library"]["PL_POND"]["versions"], p["library"]["PL_POND"]["approved"] = [], None
    d = RC.plan(p, "PL_POND", "design")
    assert "Only the place itself is in view." in d["prompt"] and "nobody" not in d["prompt"].lower() and not CP.BAN.search(d["prompt"])
    assert not any("look says" in w for w in d["warnings"])
    q = _film(str(tmp_path / "pr2"), tmp_path, style="Soft watercolour backgrounds, clean line art and flat cel-shaded figures")
    assert LN.people_in_look(q["text"]["style"]) == ["figures"] and LN.people_in_look("a watercolour painting, configured softly") == []
    # the word is flagged on a still with nobody in it, and left alone where a person is in the shot
    assert any('look says "figures" and nobody is in this shot' in x for x in CP.still_plan(q, "S03")["warnings"])
    assert not any("look says" in x for x in CP.still_plan(q, "S01")["warnings"])
    q["library"]["PL_POND"]["versions"], q["library"]["PL_POND"]["approved"] = [], None
    w = RC.plan(q, "PL_POND", "design")["warnings"]
    assert any('look says "figures"' in x and "can add a person" in x for x in w)
    with pytest.raises(ValueError, match="Pond has no approved picture"):  # a plain reason, even for a shot that needs no still of its own
        CP.still_plan(q, "S03")


# ---------------------------------------------------------------- 3. a relight that can take weather away
def test_a_relight_can_be_kept_as_the_engine_made_it_so_the_rain_stays_gone(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_item(p, "PL_LANE_MORNING", "place", "Lane, morning", place="LANE", light="MORNING")
    assert RC.plan(p, "PL_LANE_MORNING", "relight", change="clear morning")["finisher"] == "detail"
    plain = RC.plan(p, "PL_LANE_MORNING", "relight", change="clear morning", keep_detail=False)
    assert plain["finisher"] == "resize" and plain["inputs"][0]["item"] == "PL_LANE"
    # a parent with streaks of rain, and an engine result twice as dark with the streaks gone
    a = np.full((128, 96, 3), 150, np.uint8)
    a[:, ::8] = 245
    parent, result = str(tmp_path / "rain.png"), str(tmp_path / "clear.png")
    Image.fromarray(a).save(parent)
    Image.new("RGB", (48, 64), (75, 75, 75)).save(result)
    kept = ED.finish("detail", parent, result, str(tmp_path / "detail.png"))
    made = ED.finish("resize", parent, result, str(tmp_path / "resize.png"))
    assert made["size"] == [96, 128] and made["size_kept"] and "Nothing was taken from the parent" in made["check"]["text"]
    streaks = lambda f: float(np.asarray(Image.open(f).convert("L"), np.float32).std())
    assert streaks(str(tmp_path / "detail.png")) > 8 and streaks(str(tmp_path / "resize.png")) < 1  # the detail finisher puts the rain back; this one does not
    assert kept["size"] == [96, 128]


# ---------------------------------------------------------------- 4. change a shot by hand, or take it out
def test_a_shot_can_be_changed_by_hand_and_nothing_is_saved_when_one_part_is_wrong(tmp_path):
    p = _film(str(tmp_path / "pr"), tmp_path)
    sh = PR.edit_shot(p, "S02", {"length_s": 8.2, "sound": " rain   on the lane ", "narration": [], "lines": [{"speaker": "Mira", "text": "Go on.", "delivery": "softly"}],
                                 "cuts": [{"start": 0, "size": "ws", "camera": "", "action": "Mira stands by the door"}, {"start": 5, "size": "CU", "camera": "slow push in", "subject": "Mira", "action": "Mira speaks, softly"}]})
    assert sh["length_s"] == 8.0 and sh["sound"] == "rain on the lane" and sh["lines"] == [{"speaker": "Mira", "text": "Go on.", "delivery": "softly"}]
    assert [(c["start"], c["end"], c["size"], c["camera"]) for c in sh["cuts"]] == [(0.0, 5.0, "WS", "static"), (5.0, 8.0, "CU", "slow push in")] and sh["action"] == "Mira stands by the door"
    text = CP.clip_prompt(p, "S02")["text"]
    assert "At 00:05.000, the camera cuts to a close-up of Mira" in text and "(S1) says, softly: <d>[English] Go on.</d>" in text and "overall_soundscape: Rain on the lane." in text
    before = copy.deepcopy(p["shots"]["S02"])
    for bad, why in (({"length_s": 2}, "between 3 and 15"), ({"length_s": 20}, "between 3 and 15"),
                     ({"cuts": []}, "one to 3 cuts"), ({"cuts": [{"start": 1, "size": "WS", "action": "x"}]}, "first cut starts at 0"),
                     ({"cuts": [{"start": 0, "size": "WS", "action": "x"}, {"start": 9, "size": "CU", "action": "y"}]}, "inside the shot"),
                     ({"cuts": [{"start": 0, "size": "HUGE", "action": "x"}]}, "choose the framing"), ({"cuts": [{"start": 0, "size": "WS", "action": " "}]}, "needs what happens"),
                     ({"sound": "wind", "lines": [{"speaker": "Mira", "text": "a"}, {"speaker": "Anjana", "text": "b"}]}, "one speaker per shot"),
                     ({"sound": "wind", "lines": [{"speaker": "", "text": "a"}]}, "who says it"), ({"length_s": 4}, "a cut starts after 4 s")):
        with pytest.raises(ValueError, match=why):
            PR.edit_shot(p, "S02", bad)
        assert p["shots"]["S02"] == before, bad  # all or nothing
    assert PR.edit_shot(p, "S02", {"length_s": 6})["cuts"][-1]["end"] == 6.0  # shortening moves the last cut's end


def test_a_shot_is_taken_out_only_while_nothing_is_made_for_it(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_still(root, p, "S02", _png(tmp_path / "s.png", (1, 2, 3)), inputs=LK.still_inputs(p, "S02"))
    with pytest.raises(ValueError, match="Nothing made is removed"):
        PR.remove_shot(p, "S02")
    assert "S02" in p["shots"]
    assert PR.remove_shot(p, "S01") == {"shot": "S01", "scene_removed": None} and PR.film_order(p) == ["S02", "S03"]
    p["shots"]["S02"]["still"]["versions"] = []
    assert p["shots"]["S03"]["join"] == "motion"
    assert PR.remove_shot(p, "S02") == {"shot": "S02", "scene_removed": "1"}  # its scene is empty now, so the scene goes too
    assert [sc["id"] for sc in p["scenes"]] == ["2"] and PR.film_order(p) == ["S03"] and p["shots"]["S03"]["join"] == "cut"  # the clip after it starts on a cut
    assert LK.next_list(p) is not None and LK.summary(p)["clips"]["of"] == 1


# ---------------------------------------------------------------- a Preview clip enlarged 2x by a latent upscaler (a test quality)
def test_an_upscaled_preview_is_a_quality_the_runner_offers_with_its_own_note(tmp_path):
    import asyncio
    from ads import cut as CUT
    from ads import runs as RUNS
    from ads import shotruns as SR
    from test_ads_m4 import Runner

    class Upscaling(Runner):
        def clip_profiles(self):
            p = super().clip_profiles()
            p["preview_x2"] = dict(p["preview"], label="Preview, enlarged 2x (a test)", upscale={"model": "h3_up.safetensors", "width": 1088, "height": 1920, "about": "a community latent upscaler"})
            return p

    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_still(root, p, "S01", _png(tmp_path / "s1.png", (1, 2, 3)), inputs=LK.still_inputs(p, "S01"))
    PR.approve_still(p, "S01", 1)
    PR.save(root, p)
    r = Upscaling(str(tmp_path / "out"))
    with pytest.raises(ValueError, match="one of the qualities"):
        SR.clip_dry_run(root, "boat", r, "S01", quality="ultra")
    with pytest.raises(ValueError, match="one of the qualities"):
        SR.clip_dry_run(root, "boat", Runner(str(tmp_path / "out2")), "S01", quality="preview_x2")  # a runner without the upscaler does not offer it
    card = SR.clip_dry_run(root, "boat", r, "S01", quality="preview_x2")
    assert not card["blocked"] and card["engine"] == "h3_preview_x2" and card["profile"]["upscale"]["width"] == 1088
    assert any("sampled at 544 x 960" in n and "enlarged to 1088 x 1920 with h3_up.safetensors" in n and "no second sampling pass" in n for n in card["notes"])
    assert not any("enlarged" in n for n in SR.clip_dry_run(root, "boat", r, "S01", quality="preview")["notes"])
    asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01", "quality": "preview_x2", "confirm": "QUEUE"}))
    job = r.jobs["p1"]["job"]
    assert job["quality"] == "preview_x2" and job["profile"]["upscale"]["model"] == "h3_up.safetensors" and (job["width"], job["height"]) == (544, 960)
    # a clip that carries on from the one before cannot be enlarged this way yet
    r.finish("p1")
    RUNS.sync(root, "boat", r)
    def carry_on(q):
        PR.keep_take(q, "S01", 1)
        q["shots"]["S01"]["takes"][0].update(frames=243, width=544, height=960, audio=True)
        PR.set_join(q, "S02", "motion")
    RUNS.change(root, "boat", carry_on)
    assert CUT.carry_plan(PR.load(root, "boat"), "S02")["blocked"] == ""
    assert "cannot be upscaled this way yet" in SR.clip_dry_run(root, "boat", r, "S02", quality="preview_x2")["blocked"]


# ---------------------------------------------------------------- a Final-size clip made in two stages (a test quality)
def _first_frame_graph(prof):
    """The old app's first-frame graph itself (cs_server._h3_api, read from its source), as the runner asks for it with
    this profile. It used to be a hand copy here, without nodes 6, 7, 8, 17 and 18: see test_ads_w2_graph.py."""
    from test_ads_w2_graph import first_frame_graph
    return first_frame_graph(prof)


def test_the_two_stage_graph_samples_small_enlarges_then_finishes_at_full_size():
    from ads import clipgraph as CG
    prof = CG.two_stage_profile({"width": 768, "height": 1344, "steps": 20}, "h3_up.safetensors", about="a community latent upscaler")
    ts = prof["two_stage"]
    assert (prof["width"], prof["height"], prof["steps"], prof["lora_strength"], prof["sampler"]) == (768, 1344, 3, 1.0, "euler")
    assert (ts["width"], ts["height"], ts["first_steps"], ts["of_steps"]) == (384, 672, 4, 8)  # exactly half: the size the upscaler was trained at
    with pytest.raises(ValueError, match="16 pixel grid"):
        CG.two_stage_profile({"width": 752, "height": 1344}, "h3_up.safetensors")
    before = _first_frame_graph(prof)  # built at the full size, with the two-stage profile's own steps, sampler and LoRA strength
    assert (before["9"]["inputs"]["width"], before["9"]["inputs"]["height"], before["12"]["inputs"]["steps"], before["5"]["inputs"]["strength_model"]) == (768, 1344, 3, 1.0)
    g = CG.two_stage(copy.deepcopy(before), ts)
    # stage 1: the same picture, prompt, length and seed at half the size, for the first 4 of 8 steps
    assert g["31"]["inputs"] == dict(before["9"]["inputs"], width=384, height=672)
    assert g["12"]["inputs"] == {"model": ["5", 0], "scheduler": "simple", "steps": 8, "denoise": 1.0}
    assert g["33"] == {"class_type": "SplitSigmas", "inputs": {"sigmas": ["12", 0], "step": 4}}
    assert g["34"]["inputs"] == {"noise": ["10", 0], "guider": ["32", 0], "sampler": ["11", 0], "sigmas": ["33", 0], "latent_image": ["31", 1]}
    assert g["32"]["inputs"] == {"model": ["30", 0], "conditioning": ["31", 0]}
    # the sampler's clean estimate (its second output) is what gets enlarged, to the full size
    assert g["36"]["inputs"] == {"model": ["35", 0], "samples": ["34", 1], "width": 768, "height": 1344}
    assert g["35"]["inputs"] == {"model_name": "h3_up.safetensors"}
    # stage 2: the full-size conditioning is untouched; the last sampler starts from the enlarged latent on the three set steps
    assert g["9"] == before["9"] and g["13"]["inputs"] == {"model": ["30", 0], "conditioning": ["9", 0]}
    assert g["14"]["inputs"] == {"noise": ["10", 0], "guider": ["13", 0], "sampler": ["11", 0], "sigmas": ["37", 0], "latent_image": ["36", 0]}
    sig = [float(x) for x in g["37"]["inputs"]["sigmas"].split(",")]
    assert sig == sorted(sig, reverse=True) and sig[0] < 1 and sig[-1] == 0 and len(sig) - 1 == prof["steps"]
    assert g["30"]["inputs"] == {"model": ["5", 0], "attention": "comfy kitchen attention"}
    # picture and sound are still decoded from node 14, and nothing in the graph saves a latent or queues anything
    assert g["15"] == before["15"] and g["16"] == before["16"]
    assert not any(n["class_type"] in ("SaveLatent", "MiniMaxH3SigmaShift") for n in g.values())
    assert all(src in g for _, _, src, _ in CG.links(g)) and len(CG.links(g)) > 30  # every link points at a node that is there (6, 7 and 8 too: the hand copy had let them pass unseen)
    assert {k: v for k, v in g.items() if k not in ("12", "13", "14", "30", "31", "32", "33", "34", "35", "36", "37")} == {k: v for k, v in before.items() if k not in ("12", "13", "14")}  # the loaders, the decodes and the save are the old app's, untouched
    with pytest.raises(ValueError, match="not the first-frame clip graph"):
        CG.two_stage({"9": before["9"]}, ts)


def test_a_two_stage_clip_is_a_quality_with_its_own_note_and_cannot_carry_on(tmp_path):
    import asyncio
    from ads import clipgraph as CG
    from ads import runs as RUNS
    from ads import shotruns as SR
    from test_ads_m4 import Runner

    class TwoStage(Runner):
        def clip_profiles(self):
            p = super().clip_profiles()
            p["two_stage"] = CG.two_stage_profile(p["final"], "h3_up.safetensors", about="a community latent upscaler")
            return p

    root = str(tmp_path / "pr")
    p = _film(root, tmp_path)
    PR.add_still(root, p, "S01", _png(tmp_path / "s1.png", (1, 2, 3)), inputs=LK.still_inputs(p, "S01"))
    PR.approve_still(p, "S01", 1)
    PR.save(root, p)
    r = TwoStage(str(tmp_path / "out"))
    with pytest.raises(ValueError, match="one of the qualities"):
        SR.clip_dry_run(root, "boat", Runner(str(tmp_path / "out2")), "S01", quality="two_stage")
    card = SR.clip_dry_run(root, "boat", r, "S01", quality="two_stage")
    assert not card["blocked"] and card["engine"] == "h3_two_stage" and card["confirm"] == "QUEUE"
    note = next(n for n in card["notes"] if n.startswith("A test."))
    assert "first 4 steps are sampled at 384 x 672" in note and "enlarged to 768 x 1344 with h3_up.safetensors" in note and "last 3 steps" in note and "its own take" in note
    assert not any(n.startswith("A test.") for n in SR.clip_dry_run(root, "boat", r, "S01", quality="final")["notes"])
    with pytest.raises(PermissionError, match="not confirmed"):  # the confirm word is still needed
        asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01", "quality": "two_stage"}))
    assert not r.jobs
    asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01", "quality": "two_stage", "confirm": "QUEUE"}))
    job = r.jobs["p1"]["job"]
    assert job["quality"] == "two_stage" and (job["width"], job["height"]) == (768, 1344) and job["profile"]["two_stage"]["model"] == "h3_up.safetensors"
    r.finish("p1")
    RUNS.sync(root, "boat", r)
    def carry_on(q):
        PR.keep_take(q, "S01", 1)
        q["shots"]["S01"]["takes"][0].update(frames=243, width=768, height=1344, audio=True)
        PR.set_join(q, "S02", "motion")
    RUNS.change(root, "boat", carry_on)
    assert "cannot be made in two stages yet" in SR.clip_dry_run(root, "boat", r, "S02", quality="two_stage")["blocked"]
