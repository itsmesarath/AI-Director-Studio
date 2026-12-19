"""AI Director Studio, milestone 4: the clip prompt in H3's own fields, the shot's still, and still -> clip -> kept take.
Pure, no ComfyUI, no GPU: a hand-drawn runner stands in for the engines."""
import asyncio
import os
import re

import pytest
from PIL import Image

from ads import compile as CP
from ads import links as LK
from ads import project as PR
from ads import runlog as RL
from ads import runs as RUNS
from ads import shotruns as SR
from ads import story as ST

SCRIPT = """Title: The Lamp

EXT. FOREST PATH - NIGHT

Rain falls through the canopy. KESARI pushes through the wet leaves, one arm raised against the wind.

He stops and listens. Far ahead, a small light flickers.

KESARI
(quietly)
Someone is still awake.

INT. CAVE - CONTINUOUS

A clay lamp burns on a rock ledge. ANJANA sits beside it, holding a newborn wrapped in cloth.

ANJANA
You came through the storm.

KESARI
I would cross it twice.

She smiles and lifts the child toward him.

NARRATOR
And so the night ended.
"""


def _png(path, colour, size=(72, 128)):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    Image.new("RGB", size, colour).save(str(path), format="PNG")
    return str(path)


def _film(root, tmp_path, approve=True):
    p = PR.new("lamp")
    ST.apply(p, SCRIPT)
    p["text"]["style"] = "Flat 2D anime look with clean line art"
    p["text"]["places"]["CAVE"] = "a rock cave with a wide mouth and a ledge on the left wall"
    p["library"]["CH_KESARI"]["descriptions"] = {"FULL": "an adult vanara chief with golden fur soaked dark by rain"}
    p["library"]["CH_KESARI"]["voice"] = "a low, steady voice"
    PR.save(root, p)
    if approve:
        for i, iid in enumerate(p["library"]):
            PR.add_version(root, p, iid, _png(tmp_path / f"{iid}.png", (40 * i, 80, 120)), source="upload")
            PR.approve(p, iid, 1)
        PR.save(root, p)
    return p


# ------------------------------------------------------------------ the clip prompt
def test_the_clip_prompt_is_in_h3s_own_fields(tmp_path):
    p = _film(str(tmp_path), tmp_path)
    c = CP.clip_prompt(p, "S02")
    first, blank, *fields = c["text"].split("\n")
    assert first == "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced." and blank == ""
    assert [f.split(":")[0] for f in fields] == ["integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"]
    d = c["fields"]["integrated_multimodal_description"]
    assert d.startswith("[Shot 1] Flat 2D anime look with clean line art.") and "[Shot 1] At" not in d  # the first shot has no cut time
    assert re.findall(r"\[Shot (\d)\] At (\d\d:\d\d\.\d\d\d), the camera cuts to", d) == [("2", "00:03.000"), ("3", "00:06.500")]  # one time, never a range
    assert "a medium close-up of Kesari" in d
    assert "Kesari with a low, steady voice (S1) says, quietly: <d>[English] Someone is still awake.</d>" in d
    assert "In the frame: Kesari, an adult vanara chief with golden fur soaked dark by rain." in d
    assert c["fields"]["overall_soundscape"] == "Rain, wind." and c["fields"]["non_diegetic_music"] == "N/A"  # both sound fields are always filled
    assert c["frames"] == 226 and c["warnings"] == [] and c["mode"] == "first_frame"
    assert CP.clip_prompt(p, "S02") == c  # the same shot always compiles to the same text


def test_speakers_keep_one_id_across_the_film_and_narration_is_a_voiceover(tmp_path):
    p = _film(str(tmp_path), tmp_path)
    assert CP.speakers(p) == {"Kesari": "S1", "Anjana": "S2", "Narrator": "S3"}
    s4, s5 = CP.clip_prompt(p, "S04"), CP.clip_prompt(p, "S05")
    assert "Anjana (S2) says: <d>[English] You came through the storm.</d>" in s4["text"] and s4["speakers"] == {"Anjana": "S2"}
    assert "Kesari with a low, steady voice (S1) says: <d>[English] I would cross it twice.</d>" in s5["text"]  # still S1, two scenes later
    assert ("(S3) says in an off-screen voiceover: <d>[English] And so the night ended.</d> while everyone on screen keeps their lips completely closed."
            in s5["text"])
    assert "The place: A rock cave with a wide mouth and a ledge on the left wall." in s5["text"]
    assert "Kesari and Anjana are shown with dignity" in s5["text"]
    for sid in PR.film_order(p):  # no list of things to avoid anywhere outside what is spoken
        c = CP.clip_prompt(p, sid)
        assert not CP.BAN.search(re.sub(r"<d>.*?</d>", "", "\n".join(c["fields"].values()))), sid
        assert c["warnings"] == []


def test_words_that_say_what_to_avoid_are_flagged_and_ellipses_are_made_speakable(tmp_path):
    p = _film(str(tmp_path), tmp_path)
    p["shots"]["S01"]["cuts"][0]["action"] = "The path with no people on it"
    p["shots"]["S02"]["lines"][0]["text"] = "Someone... is still awake..."
    assert "says what should be absent (no)" in CP.clip_prompt(p, "S01")["warnings"][0]
    assert "<d>[English] Someone, is still awake.</d>" in CP.clip_prompt(p, "S02")["text"]
    p["shots"]["S02"]["cuts"][2]["start"] = 40
    assert "after the clip ends" in CP.clip_prompt(p, "S02")["warnings"][0]


def test_clip_lengths_sit_on_h3s_frame_grid():
    assert [CP.frames_for(s) for s in (3, 5, 7.5, 9.5, 12, 20)] == [124, 124, 192, 243, 294, 362]
    assert all((CP.frames_for(s) - 5) % 17 == 0 for s in (3, 4.5, 6, 8, 10, 11.5, 13, 15))


# ------------------------------------------------------------------ the shot's still
def test_a_still_is_made_from_the_approved_pictures_the_place_first(tmp_path):
    root = str(tmp_path)
    p = _film(root, tmp_path, approve=False)
    with pytest.raises(ValueError, match="Before this still can be made: Forest Path, night has no approved picture"):
        CP.still_plan(p, "S02")
    p = _film(str(tmp_path / "b"), tmp_path)
    pl = CP.still_plan(p, "S05")
    # a medium close-up is made from who is in it; the place and its light go in as words, because the place's picture
    # would put its own wide view into the frame (The Smallest Light, 2026-11-16)
    words = (p.get("text") or {}).get("places", {}).get(PR.get_scene(p, p["shots"]["S05"]["scene"])["place"]) or p["library"]["PL_CAVE_NIGHT"].get("description")
    assert bool(words) == ([i["item"] for i in pl["inputs"]] == ["CH_KESARI", "CH_ANJANA"]) and (pl["width"], pl["height"]) == (1536, 2688)
    if words:
        assert pl["prompt"].startswith("One film frame, vertical 9:16. Picture 1 is Kesari, fully preserved: keep the face, proportions and costume exactly.") and CP.PLACE_IN_WORDS in pl["prompt"]
    else:  # a place with no words has only its picture to go by: it stays, and is told the camera is closer
        assert pl["prompt"].startswith("One film frame, vertical 9:16. Picture 1 is the place, partially preserved: keep its materials, colours and light; the camera is much closer than in Picture 1:")
    assert "keep its layout" not in pl["prompt"] and CP.place_job("WS") == CP.place_job("") == "fully preserved: keep its layout, materials and light exactly." and "much closer" in CP.place_job("ECU")
    assert "is Kesari, fully preserved: keep the face, proportions and costume exactly." in pl["prompt"] and "The frame is a medium close-up of Kesari." in pl["prompt"]
    assert pl["finisher"] == "as_made" and pl["step"] == "frames" and not CP.BAN.search(pl["prompt"])


# ------------------------------------------------------------------ still -> clip -> kept take, with a runner that draws by hand
class Runner:
    confirm, clip_confirm = "GENERATE", "QUEUE"

    def __init__(self, out_dir):
        self.out, self.jobs, self.started = out_dir, {}, 0

    def engines(self):
        return [{"id": "minimax_h3_image", "label": "H3 Image", "steps": ["cast", "world", "frames", "fix"], "family": "minimax_h3_image", "max_refs": 4, "usable": True, "why": "", "licence": "x"}]

    def clip_profiles(self):
        return {"preview": {"width": 544, "height": 960, "steps": 4, "label": "Preview"}, "final": {"width": 768, "height": 1344, "steps": 20, "label": "Final"}}

    async def start(self, name, job, images):
        self.started += 1
        self.jobs[f"p{self.started}"] = {"job": job, "images": images}
        return f"p{self.started}"

    async def start_clip(self, name, job, first_frame):
        self.started += 1
        self.jobs[f"p{self.started}"] = {"job": job, "first": first_frame}
        return f"p{self.started}"

    def status(self, pid):
        j = self.jobs[pid]
        return ("done", [j["file"]], 100) if j.get("file") else ("pending", [], 30)

    def clip_status(self, pid):
        j = self.jobs[pid]
        return ("done", [j["file"]], j["latent"], 100) if j.get("file") else ("pending", [], None, 55)

    def finish(self, pid, colour=(200, 100, 50)):
        j = self.jobs[pid]
        if "first" in j:
            j["file"] = _png(os.path.join(self.out, pid + ".mp4"), colour)
            j["latent"] = os.path.join(self.out, pid + ".latent")
            open(j["latent"], "wb").write(b"latent " + pid.encode())
        else:
            j["file"] = _png(os.path.join(self.out, pid + ".png"), colour, (j["job"]["width"], j["job"]["height"]))


def test_one_shot_goes_from_still_to_clip_to_kept_take(tmp_path):
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    r = Runner(str(tmp_path / "out"))
    # the still: a dry run, then one typed GENERATE
    card = SR.still_dry_run(root, "lamp", r, "S02")
    assert card["engine"]["id"] == "minimax_h3_image" and not card["blocked"]
    assert card["plan"]["automatic"] and card["plan"]["collage"] and not card["plan"]["unreferenced"]
    assert "<Picture 1> is the composition reference" in card["plan"]["prompt"]
    plain = SR.still_dry_run(root, "lamp", r, "S02", collage=False)
    assert "<Picture 1> is the place" in plain["plan"]["prompt"] and not plain["blocked"]
    assert card["names"] == {"PL_FOREST_PATH_NIGHT": "Forest Path, night", "CH_KESARI": "Kesari"}
    with pytest.raises(PermissionError):
        asyncio.run(SR.start_still(root, "lamp", r, {"id": "S02", "confirm": "QUEUE"}))  # the clip's word does not start a picture
    asyncio.run(SR.start_still(root, "lamp", r, {"id": "S02", "confirm": "GENERATE", "seed": 3}))
    assert RUNS.sync(root, "lamp", r)["live"] and r.started == 1
    r.finish("p1")
    s = RUNS.sync(root, "lamp", r)
    assert s["arrived"] == [{"kind": "still", "shot": "S02", "n": 1}]
    p = PR.load(root, "lamp")
    v = p["shots"]["S02"]["still"]["versions"][0]
    assert v["status"] == "draft" and (v["width"], v["height"]) == (1536, 2688) and v["provenance"]["seed"] == 3
    assert LK.still_state(p, "S02")["state"] == "draft"
    # the clip waits for an approved still
    blocked = SR.clip_dry_run(root, "lamp", r, "S02")
    assert "the still for S02 is not approved" in blocked["blocked"]
    with pytest.raises(ValueError):
        asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "confirm": "QUEUE"}))
    RUNS.change(root, "lamp", lambda q: PR.approve_still(q, "S02", 1))
    card = SR.clip_dry_run(root, "lamp", r, "S02", quality="final")
    assert not card["blocked"] and card["confirm"] == "QUEUE" and card["still"]["n"] == 1 and card["minutes"] is None
    assert card["prompt"]["frames"] == 226 and card["profile"]["steps"] == 20 and "9.42 s" in " ".join(card["notes"])
    for bad in ({}, {"confirm": "GENERATE"}, {"confirm": "queue"}):
        with pytest.raises(PermissionError):
            asyncio.run(SR.start_clip(root, "lamp", r, dict({"id": "S02"}, **bad)))
    assert r.started == 1  # nothing started without the exact word
    run = asyncio.run(SR.start_clip(root, "lamp", r, {"id": "S02", "quality": "final", "seed": 9, "confirm": "QUEUE"}))
    assert run["kind"] == "clip" and run["frames"] == 226 and run["prompt"].startswith("For the target video") and r.jobs["p2"]["first"].endswith(".png")
    assert RUNS.sync(root, "lamp", r)["live"] == {run["id"]: 55}
    r.finish("p2")
    s = RUNS.sync(root, "lamp", r)
    assert s["arrived"] == [{"kind": "clip", "shot": "S02", "n": 1}] and RUNS.sync(root, "lamp", r)["arrived"] == []  # collected once
    p = PR.load(root, "lamp")
    t = p["shots"]["S02"]["takes"][0]
    folder = PR.folder(root, "lamp")
    assert t["status"] == "draft" and t["seed"] == 9 and os.path.isfile(os.path.join(folder, t["file"]))
    assert t["latent"] and open(os.path.join(folder, t["latent"]), "rb").read() == b"latent p2"  # the latent is kept beside the clip
    assert t["provenance"]["frames"] == 226 and t["provenance"]["quality"] == "final"
    assert LK.clip_state(p, "S02")["state"] == "draft"
    RUNS.change(root, "lamp", lambda q: SR.take_action(q, "S02", 1, "keep"))
    p = PR.load(root, "lamp")
    assert LK.clip_state(p, "S02")["state"] == "approved" and LK.summary(p)["clips"]["done"] == 1
    assert SR.clip_dry_run(root, "lamp", r, "S02", quality="final")["minutes"] is not None  # a past run of this kind now gives the minutes
    # a new approved picture of Kesari marks the still, and so the kept clip, as needing a redo
    PR.add_version(root, p, "CH_KESARI", _png(tmp_path / "k2.png", (1, 2, 3)), source="upload")
    PR.approve(p, "CH_KESARI", 2)
    assert LK.still_state(p, "S02")["state"] == "needs_redoing" and LK.clip_state(p, "S02")["state"] == "needs_redoing"
    RUNS.change(root, "lamp", lambda q: SR.take_action(q, "S02", 1, "reject"))
    assert PR.load(root, "lamp")["shots"]["S02"]["kept"] is None


def test_a_project_name_with_spaces_gives_an_output_folder_comfyui_accepts():
    assert RUNS.out_slug("graph check") == "graph_check" and RUNS.out_slug("ep01_v3") == "ep01_v3" and RUNS.out_slug("Hanuman Ep 02 - dawn") == "Hanuman_Ep_02_-_dawn"
    assert RUNS.out_slug("  ") == "project" and all(c.isalnum() or c in "-_" for c in RUNS.out_slug("a/b\\c d.é"))


def test_your_own_picture_can_be_the_still(tmp_path):
    import base64
    import io
    root = str(tmp_path / "projects")
    _film(root, tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (72, 128), (5, 6, 7)).save(buf, "PNG")
    v = SR.upload_still(root, "lamp", "S01", "frame.png", base64.b64encode(buf.getvalue()).decode())
    assert v["n"] == 1 and v["source"] == "upload" and v["inputs"] == LK.still_inputs(PR.load(root, "lamp"), "S01")
    with pytest.raises(ValueError):
        SR.upload_still(root, "lamp", "S01", "frame.gif", "x")
    assert RL.read(root, "lamp") == []  # an upload is not a run
