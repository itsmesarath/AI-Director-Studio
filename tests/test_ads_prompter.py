"""AI Director Studio: the Prompter. One shot's prompt is refined in a chosen style by the local AI; the local AI
writes the visual wording only, and the app puts back the field names, the cut times and every spoken line.
Refining never queues; accepting writes the prompt to the shot, with a history that can be stepped back."""
import asyncio
import copy
import json
import os

import pytest

from ads import compile as CP
from ads import links as LK
from ads import pace as PC
from ads import project as PR
from ads import prompter as PM
from ads import runs as RUNS
from ads import shotruns as SR
from ads import styles as STY
from test_ads_fixes import _film, _png
from test_ads_m4 import Runner

REAL = STY.DEFAULT_FOLDER


def _folder(tmp_path):
    """A profile folder in the shape of C:\\AI\\h3_promptor_profile: two general styles, one series look, shared guidance."""
    root = tmp_path / "profiles_root"
    profiles = [("Series Jungle", "series_jungle", False), ("Realistic", "realistic", True), ("Black & White Pencil Drawing", "black_and_white_pencil_drawing", True)]
    for name, slug, _ in profiles:
        d = root / "profiles" / slug
        d.mkdir(parents=True)
        (d / "style_addon.txt").write_text(f"=== STYLE PROFILE: {name} ===\nLOOK of {slug}.", encoding="utf-8")
        (d / "scene_direction.txt").write_text(f"STYLE PROFILE: {name}.", encoding="utf-8")
        (d / "still_image_preamble.txt").write_text(f"A still in the {name} look.", encoding="utf-8")
    (root / "system_base_addon.txt").write_text("SHARED H3 RULES: phrase positively.", encoding="utf-8")
    (root / "vision_prompts_additions.json").write_text(json.dumps({"image_prompts": {"Realistic": "x"}}), encoding="utf-8")
    (root / "profiles_index.json").write_text(json.dumps({"global": {"system_base_addon": "system_base_addon.txt", "vision_prompts_additions": "vision_prompts_additions.json"},
        "profiles": [{"name": n, "slug": s, "general_purpose": g, "description": f"about {s}",
                      "files": {k: f"profiles/{s}/{k}.txt" for k in STY.TEXTS}} for n, s, g in profiles]}), encoding="utf-8")
    return str(root)


class Chat:
    """A stand-in for the local AI: answers in the shape asked for and remembers what it was sent."""
    def __init__(self, answer=None):
        self.calls, self.answer = [], answer

    def __call__(self, system, user, schema):
        self.calls.append((system, user, schema))
        if self.answer is not None:
            return self.answer(schema) if callable(self.answer) else self.answer
        if "shots" not in schema["properties"]:
            return {"description": "A girl in a yellow dress stands in soft graphite hatching on off-white paper."}
        n = schema["properties"]["shots"]["minItems"]
        out = {"shots": [{"n": i + 1, "description": ("Graphite on off-white paper. A wide shot of the lane in the rain." if i == 0 else "a medium wide shot of Mira on the doorstep, who folds a sheet of paper")} for i in range(n)],
               "overall_soundscape": "Steady rain on packed earth", "non_diegetic_music": ""}
        for k in ("subject_definitions", "summary", "retention_analysis"):
            if k in schema["properties"]:
                out[k] = f"{k} words"
        return out, {"seconds": 1}


def _talking_film(tmp_path):
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    p = PR.load(root, "boat")
    PR.edit_shot(p, "S01", {"lines": [{"speaker": "Mira", "delivery": "softly", "text": "Go on. See the world for me."}]})
    PR.save(root, p)
    return root, PR.load(root, "boat")


# ---------------------------------------------------------------- styles
def test_all_styles_load_in_the_dropdown_order_and_series_looks_are_left_out(tmp_path):
    lib = STY.load(None, _folder(tmp_path))
    assert [s["slug"] for s in lib["styles"]] == list(STY.STUDIO) + ["realistic", "black_and_white_pencil_drawing"]  # the series look is not a general style
    anime = STY.find(lib, "anime_realistic")
    assert anime["source"] == "studio" and [v["key"] for v in anime["variants"]] == ["day", "stormy_night"]
    assert "flat 2D anime cel" in anime["style_addon"] and "near-photorealistic" in anime["style_addon"]
    assert "LIGHTING: STORMY NIGHT" in STY.text(anime, "stormy_night", "style_addon") and "LIGHTING: DAY" in STY.text(anime, "", "style_addon")  # the first variant when none is named
    assert "stormy night" in STY.text(anime, "stormy_night", "still_image_preamble") and "Anime-Realistic look" in STY.text(anime, "day", "still_image_preamble")
    for word in ("jungle", "Hanuman", "Anjana", "Kesari", "Vayu"):  # a style brings no place and no character with it
        assert word.lower() not in json.dumps(anime).lower()
    real = STY.find(lib, "realistic")
    assert real["source"] == "folder" and real["style_addon"].endswith("LOOK of realistic.") and real["still_image_preamble"] == "A still in the Realistic look."
    assert lib["shared"]["ok"] and lib["shared"]["guidance"] == "SHARED H3 RULES: phrase positively." and lib["shared"]["vision"]["image_prompts"]
    # a folder that is not there: the Studio's own style still loads, and the reason is given in plain words
    gone = STY.load(None, str(tmp_path / "nowhere"))
    assert [s["slug"] for s in gone["styles"]] == list(STY.STUDIO) and gone["problems"] and not gone["shared"]["ok"] and "could not be read" in gone["shared"]["why"]
    with pytest.raises(KeyError, match="no style called"):
        STY.find(lib, "series_jungle")




def test_styles_can_be_added_duplicated_and_edited_and_your_edits_are_kept_apart(tmp_path):
    folder, mine = _folder(tmp_path), str(tmp_path / "user" / "prompter_styles.json")
    before = open(os.path.join(folder, "profiles", "realistic", "style_addon.txt"), encoding="utf-8").read()
    new = STY.save(mine, {"name": "Woodcut", "style_addon": "Bold black woodcut lines on cream paper."}, root=folder)
    assert new["slug"] == "woodcut" and new["source"] == "yours" and not new["edited"]
    dup = STY.save(mine, {}, based_on="realistic", root=folder)
    assert dup["slug"] == "realistic_copy" and dup["name"] == "Realistic copy" and dup["style_addon"] == before.strip() and dup["based_on"] == "realistic"
    ed = STY.save(mine, {"style_addon": "Realistic, but on 16mm film."}, slug="realistic", root=folder)
    assert ed["edited"] and ed["source"] == "folder" and ed["style_addon"] == "Realistic, but on 16mm film." and ed["name"] == "Realistic"
    assert open(os.path.join(folder, "profiles", "realistic", "style_addon.txt"), encoding="utf-8").read() == before  # the built-in file is never written to
    assert [s["slug"] for s in STY.load(mine, folder)["styles"]] == list(STY.STUDIO) + ["realistic", "black_and_white_pencil_drawing", "realistic_copy", "woodcut"]
    assert STY.reset(mine, "realistic", root=folder)["style_addon"] == before.strip()
    with pytest.raises(ValueError, match="only a built-in style"):
        STY.reset(mine, "woodcut", root=folder)
    with pytest.raises(ValueError, match="needs its look"):
        STY.save(mine, {"name": "Empty"}, root=folder)
    with pytest.raises(ValueError, match="give the style a name"):
        STY.save(mine, {"style_addon": "x"}, root=folder)


# ---------------------------------------------------------------- the refiner
def test_a_refined_clip_keeps_h3s_fields_its_cut_times_and_every_spoken_word(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")
    assert "[Shot 2] At 00:04.000, the camera cuts to" in built["text"] and "<d>[English] Go on. See the world for me.</d>" in built["text"]
    chat = Chat()
    r = PM.refine(chat, p, "clip", "S01", built["text"], lib, "black_and_white_pencil_drawing", want="quieter, more rain")
    out = r["refined"]
    assert r["mode"] == r["runs_as"] == "i2v" and r["fits"] and r["style"] == "black_and_white_pencil_drawing" and r["original"] == built["text"]
    # the official structure for a clip from a first frame: the alignment line, then the three fields in order
    # the first cut opens with the style's own line, then the sentence that ties it to the first frame, then the local AI's wording
    assert out.startswith(CP.ALIGN_FIRST + "\n\nintegrated_multimodal_description: [Shot 1] A graphite-only pencil drawing on off-white paper, in a full monochrome range of greys, "
                          "with visible hatching. " + PC.PACE + " " + PM.ANCHOR + " In the frame: Mira, a girl in a yellow dress. Graphite on off-white paper. A wide shot of the lane in the rain.")
    assert [l.split(":")[0] for l in out.split("\n\n", 1)[1].split("\n")] == ["integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"]
    assert out.endswith("overall_soundscape: Steady rain on packed earth.\nnon_diegetic_music: N/A")
    # the cut: one point in time, the same as before, written the way H3 reads it
    assert "[Shot 2] At 00:04.000, the camera cuts to a medium wide shot of Mira on the doorstep, who folds a sheet of paper." in out
    assert PM.check(out, "i2v", seconds=built["seconds"], original=built["text"]) == []
    # the spoken line, its speaker id and the dignity line are the original's, word for word
    was = PM.parse(built["text"])
    for s in was["shots"]:
        for sentence in s["said"] + s["keep"]:
            assert sentence in out
    assert "(S1) says, softly: <d>[English] Go on. See the world for me.</d>" in out and "shown with dignity" in out
    # what the local AI was sent: the rules, the shared guidance, the one style, the plan, what is wanted. Nothing was saved or queued.
    system, user, schema = chat.calls[0]
    assert "You change wording only" in system and "SHARED H3 RULES" in system and "LOOK of black_and_white_pencil_drawing" in system and "LOOK of realistic" not in system
    # the locked look is the app's to write, word for word; the local AI gets the name, and where she is when the shot starts
    assert "CUT 2 (at 4 s): a medium wide shot of Mira; camera: static" in user and "a girl in a yellow dress" not in user
    assert "CHARACTER Mira (the app writes the locked look: use the name only). When the shot starts: Mira sits on a doorstep and folds a sheet of paper." in user
    assert "Call characters by their names; do not describe their face, hair or clothes" in system and "@@WHO@@" not in system
    assert out.count("In the frame: Mira, a girl in a yellow dress.") == 1
    assert "SPOKEN (kept by the app, do not write it): Mira: Go on. See the world for me." in user and "WHAT THE DIRECTOR WANTS: quieter, more rain" in user
    assert "REFERENCE PICTURES: Lane (place); Mira (person)" in user and "<d>" not in user.split("PRESENT PROMPT")[1]
    assert schema["properties"]["shots"]["minItems"] == 2 and "summary" not in schema["properties"]
    assert PR.load(root, "boat") == p and "prompter" not in p["shots"]["S01"]


def test_the_mode_is_read_from_the_shot_and_can_be_overridden(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    assert PM.detect(p, "clip", "S01") == "i2v" and PM.detect(p, "still", "S01") == "image" and PM.detect(p, "picture", "CH_MIRA") == "image"
    # S03 carries on from S02's kept clip: no first frame, so the no-picture form (three fields, no alignment line)
    PR.add_take(root, p, "S02", _png(tmp_path / "t.png", (1, 1, 1)), inputs=LK.clip_inputs(p, "S02"))
    PR.keep_take(p, "S02", 1)
    p["shots"]["S02"]["takes"][0].update(frames=141, width=544, height=960, audio=True)
    from ads import cut as CUT
    carry = CUT.carry_plan(p, "S03")
    assert carry and PM.detect(p, "clip", "S03") == "t2v"
    out = PM.refine(Chat(), p, "clip", "S03", CP.clip_prompt(p, "S03", carry=carry)["text"], lib, "realistic")["refined"]
    assert out.startswith("integrated_multimodal_description: [Shot 1] ") and CP.ALIGN_FIRST not in out
    # Ref2VA by hand: the six official fields, the shots in detailed_description. It does not fit this shot, and says so.
    built = CP.clip_prompt(p, "S01")["text"]
    r = PM.refine(Chat(), p, "clip", "S01", built, lib, "realistic", mode="ref2va")
    names = [l.split(":")[0] for l in r["refined"].split("\n")]  # reference mode has no alignment line
    assert names == ["subject_definitions", "summary", "retention_analysis", "detailed_description", "overall_soundscape", "non_diegetic_music"]
    assert "detailed_description: [Shot 1] " in r["refined"] and "[Shot 2] At 00:04.000, the camera cuts to" in r["refined"]
    assert PM.check(r["refined"], "ref2va", original=built) == [] and PM.check(r["refined"], "i2v") != []
    assert not r["fits"] and r["runs_as"] == "i2v" and any("can be copied, but not accepted" in w for w in r["warnings"])
    with pytest.raises(ValueError, match="cannot be this shot's prompt"):
        PM.accept(p, "clip", "S01", r["refined"], built=built, meta={"mode": "ref2va"})
    # first and last frame: both pictures tied to their times, the last one to the last shot at the clip's end, to two decimals
    fl = PM.refine(Chat(), p, "clip", "S01", built, lib, "realistic", mode="fl2va")["refined"]
    assert fl.startswith("How the reference pictures align with the target video \u2014 Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; "
                         "Picture 2 (from Shot 2) aligns with the 10.12-second mark of the target video.\n\nintegrated_multimodal_description: [Shot 1] ") and CP.ALIGN_FIRST not in fl
    # asked for I2V on a clip that carries on: MiniMax's own first-frame line is put in front
    assert PM.refine(Chat(), p, "clip", "S03", CP.clip_prompt(p, "S03", carry=carry)["text"], lib, "realistic", mode="i2v")["refined"].startswith(CP.ALIGN_FIRST + "\n\n")
    with pytest.raises(ValueError, match="choose T2V"):
        PM.refine(Chat(), p, "clip", "S01", built, lib, "realistic", mode="v2v")


def test_an_answer_that_breaks_the_rules_is_refused_and_nothing_changes(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    good = lambda: [{"n": 1, "description": "A wide shot of the lane."}, {"n": 2, "description": "a medium wide shot of Mira"}]
    cases = [({"shots": good()[:1], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}, "this shot has 2"),
             ({"shots": [good()[0], {"n": 2, "description": "From 3s to 6s Mira folds the paper"}], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}, "cut mark or a time"),
             ({"shots": [good()[0], {"n": 2, "description": "At 00:05.500 she looks up"}], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}, "cut mark or a time"),
             ({"shots": [good()[0], {"n": 2, "description": "Mira says: <d>[English] Hello.</d>"}], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}, "spoken line"),
             ({"shots": [good()[0], {"n": 2, "description": ""}], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}, "empty"),
             ({"shots": good(), "overall_soundscape": "[Shot 3] thunder", "non_diegetic_music": "N/A"}, "cut or a spoken line"),
             ("not json at all", "JSON"), ([1, 2], "shape asked for")]
    for answer, why in cases:
        with pytest.raises(PM.Invalid, match=why):
            PM.refine(Chat(answer), p, "clip", "S01", built, lib, "realistic")
    # the model wrote the cut mark and the time itself: they are taken off, and the app's own are used
    tidy = PM.refine(Chat({"shots": [{"n": 1, "description": "[Shot 1] A wide shot of the lane"}, {"n": 2, "description": "At 00:09.000, the camera cuts to a close-up of Mira"}],
                           "overall_soundscape": "Rain", "non_diegetic_music": "A slow sitar"}), p, "clip", "S01", built, lib, "realistic")["refined"]
    assert tidy.split("integrated_multimodal_description:", 1)[1].count("[Shot 1]") == 1 and "At 00:04.000, the camera cuts to a close-up of Mira." in tidy and "00:09.000" not in tidy and tidy.endswith("non_diegetic_music: A slow sitar.")
    # a description that does not begin with its framing still gets a sound sentence
    odd = PM.refine(Chat({"shots": [{"n": 1, "description": "A wide shot"}, {"n": 2, "description": "Mira folds the paper"}], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}),
                    p, "clip", "S01", built, lib, "realistic")["refined"]
    assert "At 00:04.000, the camera cuts to the next shot. Mira folds the paper." in odd
    # wording that says what is absent is flagged, the way the built prompt's is
    w = PM.refine(Chat({"shots": [{"n": 1, "description": "A lane with no people"}, {"n": 2, "description": "a close-up of Mira"}], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}),
                  p, "clip", "S01", built, lib, "realistic")["warnings"]
    assert any("what should be absent (no)" in x for x in w)
    # wording with no fields, for a clip written in the fields only: the refine starts from the app's own build, and says so
    r = PM.refine(Chat({"shots": [{"n": 1, "description": "A lane in the rain"}, {"n": 2, "description": "a close-up of Mira"}], "overall_soundscape": "Rain", "non_diegetic_music": "N/A"}),
                  p, "clip", "S01", "a girl folds a boat", lib, "realistic")
    assert r["original"] == built.strip() and r["started_from"] == "built" and r["form"] == "fields"
    assert r["start_note"] == "Refine started from the Studio's built prompt in MiniMax H3's fields: the wording in the box was in plain paragraphs."
    with pytest.raises(ValueError, match="not in H3's field form"):  # the fields reader itself still says so
        PM.parse("a girl folds a boat")
    assert PR.load(root, "boat") == p


def test_check_names_what_is_wrong_with_a_hand_written_prompt():
    ok = "integrated_multimodal_description: [Shot 1] A lane. [Shot 2] At 00:04.000, the camera cuts to a close-up.\noverall_soundscape: Rain.\nnon_diegetic_music: N/A"
    assert PM.check(ok, "i2v", seconds=10) == []
    assert any("after the clip ends" in b for b in PM.check(ok, "i2v", seconds=3))
    assert any("timed as a range" in b for b in PM.check(ok.replace("At 00:04.000, the camera cuts to a close-up.", "At 00:04.000, the camera cuts to a close-up [5s-8s]."), "i2v"))
    assert any("no cut time" in b for b in PM.check(ok.replace("At 00:04.000, the camera cuts to ", ""), "i2v"))
    assert any("not later than the cut before" in b for b in PM.check(ok + "", "i2v") + PM.check(ok.replace("a close-up.", "a close-up. [Shot 3] At 00:02.000, the camera cuts to a wide shot."), "i2v"))
    assert any("overall_soundscape is missing" in b for b in PM.check(ok.replace("overall_soundscape: Rain.\n", ""), "i2v"))
    assert any("not a field of this mode" in b for b in PM.check(ok + "\nsummary: x", "i2v"))
    assert any("out of H3's order" in b for b in PM.check("overall_soundscape: Rain.\nintegrated_multimodal_description: [Shot 1] A lane.\nnon_diegetic_music: N/A", "i2v"))
    assert any("spoken line was lost" in b for b in PM.check(ok, "i2v", original=ok.replace("a close-up.", "a close-up. Mira (S1) says: <d>[English] Hello.</d>")))


def test_a_still_keeps_the_sentences_about_its_pictures_and_takes_the_styles_still_wording(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    still = CP.still_plan(p, "S02")["prompt"]
    pr = PM.parse_image(still)
    # the sentences about the pictures are kept as they are. Mira is not a sacred figure, so her still is worded as it always was (compile.respect_line)
    assert pr["front"][0] == "One film frame, vertical 9:16." and pr["front"][-1] == "Take only the character, in the pose of this shot, lit by the place." and len(pr["front"]) == 4
    assert pr["tail"] == ["Mira is clearly in the frame."] and pr["free"][0].startswith("The frame is a medium wide shot of Mira") and pr["free"][-1].startswith("Hand-painted 2D animation")
    chat = Chat()
    r = PM.refine(chat, p, "still", "S02", still, lib, "black_and_white_pencil_drawing")
    out = r["refined"]
    assert r["mode"] == "image" and out.startswith(" ".join(pr["front"])) and out.endswith("Mira is clearly in the frame.")
    assert "soft graphite hatching on off-white paper." in out and p["text"]["style"] not in out  # the style takes the place of the film's look sentence
    system, user, schema = chat.calls[0]
    assert "A still in the Black & White Pencil Drawing look." in system and "still-picture model" in system and "LOOK of" not in system
    assert "SENTENCES THE APP KEEPS" in user and "WORDING YOU MAY CHANGE:\nThe frame is a medium wide shot of Mira" in user and list(schema["properties"]) == ["description"]
    # a Library design: all of it may change; an edit of a picture has nothing for a style to rewrite
    design = "One figure, full body, neutral standing pose, facing the viewer: A girl in a yellow dress. Plain mid-grey background, flat even light."
    assert PM.refine(Chat(), p, "picture", "CH_MIRA", design, lib, "realistic")["refined"] == (
        "Live-action and photoreal, with natural colour, filmic highlight roll-off and subtle film grain. A girl in a yellow dress stands in soft graphite hatching on off-white paper.")
    with pytest.raises(ValueError, match="nothing for a style to rewrite"):
        PM.refine(Chat(), p, "picture", "CH_MIRA", "The same picture as <Picture 1> with one change: a red ribbon. Everything else stays exactly as it is in Picture 1.", lib, "realistic")
    with pytest.raises(PM.Invalid, match="named a picture by number"):
        PM.refine(Chat({"description": "Picture 2 in pencil"}), p, "still", "S02", still, lib, "realistic")


# ---------------------------------------------------------------- one style per shot; accept, history, undo
def test_the_film_has_a_default_style_and_a_shot_can_have_its_own(tmp_path):
    root, p = _talking_film(tmp_path)
    assert PM.style_for(p, "clip", "S01") == {"style": "", "variant": "", "from": ""}
    PM.set_style(p, "anime_realistic", "stormy_night")
    assert PM.style_for(p, "clip", "S01") == {"style": "anime_realistic", "variant": "stormy_night", "from": "film"} == dict(PM.style_for(p), **{"from": "film"})
    assert PM.set_style(p, "painting", "", "clip", "S02") == {"style": "painting", "variant": "", "from": "own"}
    assert PM.style_for(p, "still", "S02")["style"] == "painting"  # the shot's choice covers its still and its clip
    assert PM.style_for(p, "clip", "S01")["from"] == "film" and PM.style_for(p, "picture", "CH_MIRA")["style"] == "anime_realistic"
    PM.set_style(p, "realistic")  # the film's default changes: the shot with its own choice keeps it
    assert PM.style_for(p, "clip", "S02")["style"] == "painting" and PM.style_for(p, "clip", "S01")["style"] == "realistic"
    assert PM.set_style(p, "", "", "clip", "S02") == {"style": "realistic", "variant": "", "from": "film"}  # follow the film again
    PR.save(root, p)
    q = PR.load(root, "boat")
    assert q["settings"]["prompter"]["style"] == {"slug": "realistic", "variant": ""} and PM.info(q, "clip", "S01")["style"]["style"] == "realistic"


def test_accept_writes_the_prompt_to_the_shot_with_a_history_that_steps_back(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    assert PM.accepted(p, "clip", "S01") is None
    r1 = PM.refine(Chat(), p, "clip", "S01", built, lib, "realistic", want="first")
    a1 = PM.accept(p, "clip", "S01", r1["refined"], built=built, meta={"style": r1["style"], "want": "first", "mode": r1["mode"], "source": "refined"})
    assert a1["accepted"]["text"] == r1["refined"] and a1["history"] == [] and a1["warnings"] == [] and a1["accepted"]["style"] == "realistic"
    edited = r1["refined"].replace("Steady rain on packed earth.", "Steady rain and one far dog.")
    a2 = PM.accept(p, "clip", "S01", edited, built=built, meta={"source": "edited"})
    assert a2["accepted"]["text"] == edited and [h["text"] for h in a2["history"]] == [r1["refined"]]
    info = PM.info(p, "clip", "S01", built=built)
    assert info["accepted"]["text"] == edited and not info["accepted"]["stale"] and info["runs_as"] == "i2v" and info["plan"]["cuts"][1]["at_s"] == 4.0
    # a hand edit that drops the spoken line is still the director's to accept, and is told
    lost = PM.accept(p, "clip", "S01", edited.replace("<d>[English] Go on. See the world for me.</d>", "<d>[English] Go.</d>"), built=built)
    assert any("spoken line was lost or changed" in w for w in lost["warnings"])
    assert PM.undo(p, "clip", "S01")["accepted"]["text"] == edited
    assert PM.undo(p, "clip", "S01")["accepted"]["text"] == r1["refined"]
    back = PM.undo(p, "clip", "S01")  # back to the built prompt
    # every prompt Undo took out is kept, marked undone (the joint review of section 25), and is no step to go back to
    assert back["accepted"] is None and [h["text"] for h in back["history"]] == [lost["accepted"]["text"], edited, r1["refined"]]
    assert all(h.get("undone") for h in back["history"])
    with pytest.raises(ValueError, match="nothing to undo"):
        PM.undo(p, "clip", "S01")
    for i in range(PM.HISTORY_MAX + 5):
        PM.accept(p, "clip", "S01", built + f"\n# {i}", built=built)
    assert len(PM.slot(p, "clip", "S01")["history"]) == PM.HISTORY_MAX + 4 + 3  # every earlier prompt is kept (Phase 2, step 2: it was cut at 20), the three undone too
    # the still, the clip and each Library recipe keep their own
    PM.accept(p, "still", "S01", "One film frame. A pencil lane.", built="x")
    PM.accept(p, "picture", "CH_MIRA", "A pencil girl.", recipe="design", built="y")
    assert PM.accepted(p, "still", "S01")["text"].endswith("pencil lane.") and PM.accepted(p, "picture", "CH_MIRA", recipe="design") and PM.accepted(p, "picture", "CH_MIRA", recipe="variant") is None


def test_the_run_uses_the_accepted_prompt_and_refining_or_accepting_never_starts_one(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    PR.add_still(root, p, "S01", _png(tmp_path / "s1.png", (1, 2, 3)), inputs=LK.still_inputs(p, "S01"))
    PR.approve_still(p, "S01", 1)
    PR.save(root, p)
    r = Runner(str(tmp_path / "out"))
    built = SR.clip_dry_run(root, "boat", r, "S01")["prompt"]["text"]
    refined = PM.refine(Chat(), PR.load(root, "boat"), "clip", "S01", built, lib, "realistic")["refined"]
    RUNS.change(root, "boat", lambda q: PM.accept(q, "clip", "S01", refined, built=built, meta={"style": "realistic", "source": "refined"}))
    assert not r.jobs  # refining and accepting started nothing
    card = SR.clip_dry_run(root, "boat", r, "S01")
    assert card["accepted"]["text"] == refined and not card["accepted"]["stale"] and card["prompt"]["text"] == built
    with pytest.raises(PermissionError, match="not confirmed"):
        asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01"}))
    asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01", "confirm": "QUEUE"}))
    job = r.jobs["p1"]["job"]
    assert job["prompt"] == refined and job["prompt_source"] == "prompter" and job["prompt_edited"] is True
    # new wording typed for a shot is refused since step 5b (the run card only shows the words): nothing starts
    r.finish("p1")
    RUNS.sync(root, "boat", r)
    with pytest.raises(ValueError, match="The run card only shows the words H3 reads"):
        asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01", "confirm": "QUEUE", "prompt": refined + "\n# typed"}))
    asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01", "confirm": "QUEUE", "prompt": refined}))  # the words in force sent back: the accepted prompt
    assert r.jobs["p2"]["job"]["prompt"] == refined and r.jobs["p2"]["job"]["prompt_source"] == "prompter"
    r.finish("p2")
    RUNS.sync(root, "boat", r)
    # the shot's plan changes: the accepted prompt is out of date, the card says so, and the built prompt is used
    RUNS.change(root, "boat", lambda q: PR.edit_shot(q, "S01", {"sound": "Thunder far off"}))
    card = SR.clip_dry_run(root, "boat", r, "S01")
    # said once, by the line under the box (in_force's `why`; Phase 1 review): the card's own note said it a second time
    assert card["accepted"]["stale"] and card["in_force"]["source"] == "built" and not any("accepted prompt was written from" in n for n in card["notes"])
    assert "was written for an earlier version of this shot, so it is not used. Change the words in Edit the shot." in card["in_force"]["why"]
    asyncio.run(SR.start_clip(root, "boat", r, {"id": "S01", "confirm": "QUEUE"}))
    assert r.jobs["p3"]["job"]["prompt"] == card["prompt"]["text"] and r.jobs["p3"]["job"]["prompt_source"] == "built" and r.jobs["p3"]["job"]["prompt_edited"] is False
    assert RUNS.prompt_for({}, "built", None) == ("built", False, "built") and RUNS.prompt_for({}, "built", {"text": "acc", "stale": False}) == ("acc", True, "prompter")


# ---------------------------------------------------------------- the director's handbook, read from a copy of the MiniMax H3 Promptor
def _promptor(tmp_path):
    """A folder in the shape of the Promptor pack, with made-up text (the real pack is GPL-3.0: none of its text is in this repo)."""
    root = tmp_path / "promptor_copy"
    (root / "templates").mkdir(parents=True)
    (root / "templates" / "system_base.txt").write_text(
        "You are a film director.\n\n=== 1. STAGING ===\nStage people in depth: front, middle, back.\n\n=== 2. DIALOGUE SYNTAX ===\nWrite dialogue as <d>..</d>.\n\n"
        "=== 3. CAMERA WORDS ===\nPush In, Pull Out, Static Shot.\n\n=== 4. AUDIO ===\nEnd with Audio: and Music: lines.\n\n=== 5. OUTPUT ===\nOutput only the timed shots.\n", encoding="utf-8")
    for m in ("t2v", "i2v", "fl2va", "ref2va"):
        (root / "templates" / f"{m}.txt").write_text(f"## Task Type: {m.upper()}\nNOTE for {m}.", encoding="utf-8")
    (root / ".git" / "refs" / "heads").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (root / ".git" / "refs" / "heads" / "main").write_text("abc1234def5678\n", encoding="utf-8")
    return str(root)


def test_the_promptors_handbook_is_read_from_its_copy_and_only_the_parts_that_fit(tmp_path):
    from ads import promptor as PT
    pack = PT.load(_promptor(tmp_path))
    assert pack["ok"] and pack["commit"] == "abc1234" and sorted(pack["modes"]) == ["fl2va", "i2v", "ref2va", "t2v"] and sorted(pack["sections"]) == ["1", "2", "3", "4", "5"]
    assert PT.status(pack)["uses"] == ["1. Staging", "3. Camera Words"]
    book = PT.handbook(pack, "i2v")
    assert book.startswith(PT.RULE) and "The shot's plan outranks it" in book
    assert "Stage people in depth" in book and "Push In, Pull Out, Static Shot." in book and "NOTE for i2v." in book and "NOTE for t2v." not in book
    for left_out in ("You are a film director", "Write dialogue as", "End with Audio:", "Output only the timed shots"):  # the parts that would have the model set cuts, times and lines
        assert left_out not in book
    # no copy on this machine: not an error, and the reason is in plain words
    none = PT.load(str(tmp_path / "nowhere"))
    assert not none["ok"] and "works from its own rules" in none["why"] and PT.handbook(none, "i2v") == "" and PT.handbook(None, "i2v") == ""
    # a copy whose base template has no numbered sections is not used
    odd = tmp_path / "odd" / "templates"
    odd.mkdir(parents=True)
    (odd / "system_base.txt").write_text("Just some rules without headings.", encoding="utf-8")
    assert not PT.load(str(tmp_path / "odd"))["ok"] and "not laid out as expected" in PT.load(str(tmp_path / "odd"))["why"]


def test_a_refine_carries_the_handbook_between_the_rules_and_the_style_and_can_leave_it_out(tmp_path):
    from ads import promptor as PT
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    pack = PT.load(_promptor(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    chat = Chat()
    r = PM.refine(chat, p, "clip", "S01", built, lib, "realistic", pack=pack)
    system = chat.calls[0][0]
    # the reference first (handbook, shared rules, style), the task last: a small model follows what it read last
    order = [system.index(x) for x in ("=== REFERENCE ===", "THE DIRECTOR'S HANDBOOK", "Stage people in depth", "NOTE for i2v.", "SHARED H3 RULES", "LOOK of realistic", "=== YOUR TASK ===", "You change wording only")]
    assert order == sorted(order) and r["handbook"] is True
    # the answer is put together the same way with or without it: the cut time and the spoken line are the app's
    assert "[Shot 2] At 00:04.000, the camera cuts to" in r["refined"] and "<d>[English] Go on. See the world for me.</d>" in r["refined"]
    assert "NOTE for ref2va." in (PM.refine(chat, p, "clip", "S01", built, lib, "realistic", mode="ref2va", pack=pack), chat.calls[-1][0])[1]
    off = Chat()
    assert PM.refine(off, p, "clip", "S01", built, lib, "realistic")["handbook"] is False and "HANDBOOK" not in off.calls[0][0]
    # a still is not a film shot: it does not take the handbook
    still = Chat()
    assert PM.refine(still, p, "still", "S02", CP.still_plan(p, "S02")["prompt"], lib, "realistic", pack=pack)["handbook"] is False and "HANDBOOK" not in still.calls[0][0]


# ---- the Promptor is GPL-3.0: none of its wording may be in this pack. Its text is read from the copy when the test runs;
# it is never written into this file.
TEXT_FILES = (".py", ".js", ".mjs", ".json", ".css", ".md", ".txt", ".html")
PROSE_MIN = 40  # a line shorter than this is a heading, a label or a common phrase


def _collapsed(text):
    return " ".join(str(text).split())


def _promptor_prose(folder, pack=None):
    """Every line of prose (40 characters or more, spaces collapsed) in the copy's templates/*.txt, and in each section
    and mode note that promptor.load reads from it."""
    texts = []
    tdir = os.path.join(folder, "templates")
    for fn in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
        if fn.endswith(".txt"):
            with open(os.path.join(tdir, fn), encoding="utf-8", errors="replace") as f:
                texts.append(f.read())
    for sec in ((pack or {}).get("sections") or {}).values():
        texts.append(sec.get("text") or "")
    texts.extend(((pack or {}).get("modes") or {}).values())
    return {line for t in texts for line in (_collapsed(x) for x in t.splitlines()) if len(line) >= PROSE_MIN}


def _text_files(here):
    """This pack's text files: what git tracks, or every file under the folder when git cannot be asked."""
    import subprocess
    try:
        names = subprocess.run(["git", "ls-files"], cwd=here, capture_output=True, text=True, check=True).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        names = []
    if not names:
        for dirpath, dirs, files in os.walk(here):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
            names.extend(os.path.relpath(os.path.join(dirpath, fn), here).replace(os.sep, "/") for fn in files)
    return sorted(n for n in names if n.endswith(TEXT_FILES) and os.path.isfile(os.path.join(here, n)))


def _copied_lines(prose, here, files, allowed=lambda line: False):
    """[(file, the start of the line)] for every line of `prose` that stands in one of `files`, however it is wrapped there."""
    hits = []
    for rel in files:
        with open(os.path.join(here, rel), encoding="utf-8", errors="replace") as f:
            text = _collapsed(f.read())
        hits.extend((rel, line[:48]) for line in sorted(prose) if line in text and not allowed(line))
    return hits


def _minimax_format(line):
    """The two sentences this pack shares with the Promptor's templates, and why each is allowed: both are MiniMax H3's
    own prompt format, which any prompt for the model has to carry word for word.
    1. compile.ALIGN_FIRST: the first-frame alignment line (read from MiniMax's base guide on 2026-11-14).
    2. The alignment line for a first and a last frame, which begins as prompter.ALIGN_PICTURES does. It is in the
       director skill's notes on H3's structure. Its origin is MiniMax's format as far as is known; the filmmaker is asked to
       confirm it (if it is not MiniMax's wording, the skill's sentence is to be reworded, not this list lengthened)."""
    return line == _collapsed(CP.ALIGN_FIRST) or line.startswith(PM.ALIGN_PICTURES)


def test_the_check_for_copied_text_finds_a_line_wherever_it_is_pasted(tmp_path):
    from ads import promptor as PT
    copy = _promptor(tmp_path)  # made-up text in the shape of the pack
    with open(os.path.join(copy, "templates", "a2v.txt"), "w", encoding="utf-8") as f:  # a template the loader does not read is scanned too
        f.write("## Task Type: A2V\nKeep every voice in step with the lips that speak it, frame by frame.\nShort line.\n")
    prose = _promptor_prose(copy, PT.load(copy))
    assert "Stage people in depth: front, middle, back." in prose and "Keep every voice in step with the lips that speak it, frame by frame." in prose
    assert "Short line." not in prose and not any(len(x) < PROSE_MIN for x in prose)
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "ads" / "director_skill").mkdir(parents=True)
    (repo / "docs" / "note.md").write_text("# Notes\n\nA rule worth having: Stage people in depth:\n   front, middle, back. And more.\n", encoding="utf-8")  # pasted into a paragraph and wrapped
    (repo / "ads" / "director_skill" / "SKILL.md").write_text("Keep every voice in step with the lips that speak it, frame by frame.\n", encoding="utf-8")
    (repo / "ads" / "clean.py").write_text("X = 'our own words about staging people'\n", encoding="utf-8")
    (repo / "picture.png").write_bytes(b"\x89PNG")
    files = _text_files(str(repo))
    assert files == ["ads/clean.py", "ads/director_skill/SKILL.md", "docs/note.md"]  # no git here: the folder is walked; only text files
    hits = _copied_lines(prose, str(repo), files)
    assert sorted(h[0] for h in hits) == ["ads/director_skill/SKILL.md", "docs/note.md"] and hits[-1][1].startswith("Stage people in depth")
    assert _copied_lines(prose, str(repo), files, allowed=lambda line: line.startswith("Stage people")) == [("ads/director_skill/SKILL.md", "Keep every voice in step with the lips that speak it, frame by frame."[:48])]
    # the two allowed sentences are named, and nothing else passes as MiniMax's format
    assert _minimax_format(CP.ALIGN_FIRST) and _minimax_format(PM.ALIGN_PICTURES + " and so on") and not _minimax_format("Stage people in depth: front, middle, back.")




# ---------------------------------------------------------------- the director's craft (the filmmaker's cinematic-h3-director skill)
def test_each_cut_gets_the_lens_its_framing_usually_takes_and_the_brief_fits_the_mode_and_the_frame(tmp_path):
    from ads import craft as CR
    assert CR.lens_for("MWS") == ("35 mm", "f/4", "the subject sharp, the background gently soft") and CR.lens_for("ecu")[1] == "f/1.4" and CR.lens_for("EWS")[1] == "f/16" and CR.lens_for("") is None
    root, p = _talking_film(tmp_path)
    plan = PM.shot_plan(p, "S01")
    assert [(c["size_key"], c["lens"].split(" (")[0]) for c in plan["cuts"]] == [("WS", "35 mm at f/8"), ("MWS", "35 mm at f/4")] and plan["aspect"] == "9:16"
    p["shots"]["S01"]["cuts"][1]["lens"] = "50 mm at f/2"  # a lens set in the plan is the plan's to keep
    assert PM.shot_plan(p, "S01")["cuts"][1]["lens"] == "50 mm at f/2"
    lib = STY.load(None, _folder(tmp_path))
    assert CR.photographic(STY.find(lib, "anime_realistic")) and not CR.photographic(STY.find(lib, "black_and_white_pencil_drawing")) and not CR.photographic(None)
    i2v = CR.brief("i2v", aspect="9:16", photo=True)
    assert "begins from <Picture 1>" in i2v and "The film is vertical (9:16)" in i2v and "name the focal length and aperture" in i2v and "Static Shot, Push In, Pull Out" in i2v
    assert "its source, its direction, whether it is hard or soft, and its colour" in i2v and "light it from behind" in i2v and "non_diegetic_music: one to three sentences" in i2v
    wide = CR.brief("t2v", aspect="16:9", photo=False, carried=True)
    assert "<Picture 1>" not in wide and "vertical" not in wide and "leave lens numbers out" in wide and "focal length" not in wide and "one unbroken take" in wide
    assert "first picture to a last one" in CR.brief("fl2va") and "HOW TO WRITE THE SOUND" not in CR.brief("image")
    assert max(len(CR.brief(m, aspect="9:16", photo=True, carried=True)) for m in ("t2v", "i2v", "fl2va", "ref2va")) < 3600  # the local model's window is small


def test_the_directors_check_says_what_a_prompt_names_and_what_it_leaves_to_chance(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    before = {c["key"]: c for c in PM.check_craft(p, "clip", "S01", built)}
    assert list(before) == ["lens", "move", "light", "air", "sound", "music", "lines"]
    assert not before["lens"]["ok"] and "Cuts 1 and 2 name no lens and aperture" in before["lens"]["text"] and "usually takes 35 mm at f/8" in before["lens"]["text"]
    assert before["move"]["ok"] and before["lines"]["ok"] and before["music"]["ok"] and before["music"]["text"].startswith("No score")
    good = (CP.ALIGN_FIRST + "\n\nintegrated_multimodal_description: [Shot 1] Hand-painted look. A wide shot on a 35 mm lens at f/8 of a narrow lane, sharp from front to mid-distance. "
            "Soft overcast daylight from the left, cool, with thin rain backlit by a doorway lamp. The camera holds a static shot. [Shot 2] At 00:04.000, the camera cuts to a medium wide shot "
            "of Mira on a 35 mm lens at f/4. The camera pushes in with small amplitude at slow speed toward her hands. Mira with a soft voice (S1) says, softly: <d>[English] Go on. See the world for me.</d>\n"
            "overall_soundscape: Rain on clay roof tiles, close. A dog barks far off.\nnon_diegetic_music: A slow bansuri phrase over a low tanpura drone, fading.")
    after = PM.check_craft(p, "clip", "S01", good)
    assert all(c["ok"] for c in after), [c for c in after if not c["ok"]]

    def keys(text, **kw):
        return {c["key"] for c in PM.check_craft(p, "clip", "S01", text, **kw) if not c["ok"]}
    # each thing it can catch
    assert keys(good.replace("at slow speed ", "").replace("with small amplitude ", "")) == {"move"}
    assert keys(good.replace("The camera holds a static shot. ", "")) == {"move"}
    assert keys(good.replace("Soft overcast daylight from the left, cool, with thin rain backlit by a doorway lamp. ", "")) == {"light", "air"}
    assert keys(good.replace("A wide shot", "A beautiful, epic wide shot")) == {"words"}
    assert keys(good.replace("A wide shot", "A wide 16:9 shot")) == {"frame"}
    assert keys(good.replace("A slow bansuri phrase over a low tanpura drone, fading.", "Sad and emotional.")) == {"music"}
    assert keys(good.replace("Rain on clay roof tiles, close. A dog barks far off.", "N/A")) == {"sound"}
    assert keys(good.replace("<d>[English] Go on. See the world for me.</d>", '<d>[English] "Go on."</d>')) == {"lines"}
    assert keys(good.replace("<d>[English] Go on. See the world for me.</d>", "<d>Go on.</d>")) == {"lines"}
    no_lens = good.replace(" on a 35 mm lens at f/8", "").replace(" on a 35 mm lens at f/4", "")
    assert keys(no_lens) == {"lens"}
    assert "lens" not in keys(no_lens.replace("of Mira.", "of Mira, drawn crisply."), photo=False)  # a drawing says its depth in its own terms
    assert PM.check_craft(p, "clip", "S01", "not an H3 prompt") == []
    # a still: lens, light and air, without the sound
    still = {c["key"]: c["ok"] for c in PM.check_craft(p, "still", "S02", CP.still_plan(p, "S02")["prompt"])}
    assert list(still) == ["lens", "light", "air"] and not still["lens"]
    # Refine returns the check before and after, and the panel gets it for the prompt in use
    r = PM.refine(Chat(), p, "clip", "S01", built, lib, "anime_realistic")
    assert [c["key"] for c in r["craft"]] == [c["key"] for c in r["craft_before"]] and r["craft_before"] == PM.check_craft(p, "clip", "S01", built)
    assert PM.info(p, "clip", "S01", built=built, lib=lib)["craft"] == PM.check_craft(p, "clip", "S01", built) and PM.info(p, "clip", "S01")["craft"] == []


# ---------------------------------------------------------------- what the first real refines showed (qwen3.5:9b, 2026-11-15)
def test_an_answer_that_runs_on_or_quotes_the_rules_is_trimmed_to_what_is_seen(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    # as the real model wrote when it failed: the rules quoted back, and a last sentence cut off at the length limit
    chat = Chat({"shots": [{"n": 1, "description": "A wide shot of a narrow lane in steady rain. The light remains the same in every cut of the shot unless something in the story changes it. "
                                                    "The overall soundscape includes rain on roof tiles. Thin haze hangs over the wet earth. The air contains dust in a sunbeam if visible, though here the gre"},
                           {"n": 2, "description": "a medium wide shot of Mira on the doorstep. The plan says the camera is static"}],
                 "overall_soundscape": "Rain on clay roof tiles, close. A dog barks far off. Water runs in the gutt", "non_diegetic_music": "N/A"})
    out = PM.refine(chat, p, "clip", "S01", built, lib, "realistic")["refined"]
    s1 = out.split("[Shot 2]")[0]
    assert "A wide shot of a narrow lane in steady rain. Thin haze hangs over the wet earth." in s1
    for gone in ("in every cut", "soundscape includes", "if visible", "though here the gre", "The plan says"):
        assert gone not in out
    assert out.split("overall_soundscape: ")[1].splitlines()[0] == "Rain on clay roof tiles, close. A dog barks far off."
    long = "A wide shot of a narrow lane between whitewashed houses in steady rain."
    assert PM._whole(long + " The second sentence is cut o") == long and PM._whole("Whole sentence.") == "Whole sentence." and PM._whole("no stop at all") == "no stop at all"
    assert PM._whole("Short. Cut o") == "Short. Cut o"  # too little would be left: it is kept as it came
    # a sentence said twice is said once, and a description that runs to seven sentences is cut to five
    long_one = " ".join(f"Sentence number {i} about the lane." for i in range(1, 8))
    twice = Chat({"shots": [{"n": 1, "description": "A wide shot of the lane. Thin haze glows in the air. Rain falls. Thin haze glows in the air."}, {"n": 2, "description": "a medium wide shot of Mira. " + long_one}],
                  "overall_soundscape": "Rain", "non_diegetic_music": "N/A"})
    two = PM.refine(twice, p, "clip", "S01", built, lib, "realistic")["refined"]
    assert two.count("Thin haze glows in the air.") == 1 and "Sentence number 4 about the lane." in two and "Sentence number 5 about the lane." not in two
    assert "Add nothing to the story" in twice.calls[0][0]


def test_the_local_ai_call_can_cap_the_length_of_its_answer():
    import inspect
    import cs_director as D
    assert "num_predict" in inspect.signature(D.ollama_chat).parameters and inspect.signature(D.ollama_chat).parameters["num_predict"].default is None
    assert 1000 <= PM.ANSWER_TOKENS <= 2000


# ---------------------------------------------------------------- two passes: Refine in the style, and Direct the shot
def test_the_style_pass_carries_the_reference_and_the_direction_pass_the_craft(tmp_path):
    from ads import promptor as PT
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    pack = PT.load(_promptor(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    # Refine in the style: the handbook, the shared rules, the one style. None of the craft, and no lens in the plan.
    a = Chat()
    r1 = PM.refine(a, p, "clip", "S01", built, lib, "anime_realistic", "day", pack=pack, step="style")
    system, user, schema = a.calls[0]
    order = [system.index(x) for x in ("=== REFERENCE ===", "THE DIRECTOR'S HANDBOOK", "SHARED H3 RULES", "STYLE PROFILE: Anime-Realistic", "=== YOUR TASK ===", "You change wording only")]
    assert order == sorted(order) and "HOW TO DIRECT A CUT" not in system and "lens:" not in user
    assert "Rewrite the visual wording so the shot reads clearly and fully in the one style of the reference." in system and "@@" not in system
    assert r1["step"] == "style" and r1["handbook"] is True and " mm lens" not in r1["refined"]  # the lens is direction: not added in this pass
    assert user.rstrip().endswith("Do not quote or explain the rules.") and "at most 90 words" in user and "WHAT THE DIRECTOR WANTS: the same shot, in this style" in user
    assert schema["properties"]["shots"]["items"]["properties"]["description"]["maxLength"] == PM.DESC_MAX and schema["properties"]["overall_soundscape"]["maxLength"] == PM.SOUND_MAX
    # Direct the shot: the craft in depth with its worked answer, the look already set. No handbook, no shared rules, no style text.
    # The look it keeps is the film's, the one every built prompt states (plan section 25, step 3: one look per film until
    # Phase 3): here a film whose look is Anime-Realistic's, so the wording refined in that style keeps it.
    medium = STY.find(lib, "anime_realistic")["medium_line"]
    q = copy.deepcopy(p)
    q["text"]["style"] = medium
    b = Chat()
    r2 = PM.refine(b, q, "clip", "S01", r1["refined"], lib, "anime_realistic", "day", pack=pack, step="direct")
    system, user, _ = b.calls[0]
    order = [system.index(x) for x in ("=== REFERENCE ===", "=== HOW TO DIRECT A CUT ===", "=== HOW TO WRITE THE SOUND ===", "=== MORE OF THE CRAFT ===", "AN ANSWER THAT IS WELL DIRECTED",
                                       "THE LOOK, already set", "=== YOUR TASK ===", "Direct the shot as a film director would")]
    assert order == sorted(order) and medium in system
    for absent in ("HANDBOOK", "SHARED H3 RULES", "STYLE PROFILE", "Rewrite the visual wording"):
        assert absent not in system
    assert "The film is vertical (9:16)" in system and "begins from <Picture 1>" in system and "Give nobody a pose or a place in the frame that the plan does not give" in system
    assert "Change nothing about the medium or the style." in system and "each from a source the plan or the place has" in system
    assert "CUT 2 (at 4 s): a medium wide shot of Mira; camera: static; lens: 35 mm at f/4 (the subject sharp, the background gently soft)" in user
    assert "WHAT THE DIRECTOR WANTS: the same shot, directed with care" in user and r2["step"] == "direct" and r2["handbook"] is False
    # what the app wrote in the first pass is not shown to the model again, and stands once in the result
    shown = user.split("PRESENT PROMPT, cut by cut:")[1]
    assert medium not in shown and PM.ANCHOR not in shown and "In the frame: Mira" not in shown
    out = r2["refined"]
    assert out.count(medium) == 1 and out.count(PM.ANCHOR) == 1 and out.count("In the frame: Mira, a girl in a yellow dress.") == 1 and out.count("shown with dignity") == 1
    assert out.split("[Shot 1] ")[1].startswith(medium + " " + PC.PACE + " " + PM.ANCHOR + " In the frame: Mira, a girl in a yellow dress. ")
    # the direction pass adds each cut's lens when the answer names none, and the plan's camera
    assert "Shot on a 35 mm lens at f/8, sharp from front to mid-distance." in out.split("[Shot 2]")[0] and "Shot on a 35 mm lens at f/4," in out.split("[Shot 2]")[1]
    assert out.count("The camera holds a static shot.") == 2 and {c["key"]: c["ok"] for c in r2["craft"]}["lens"]
    assert PM.check(out, "i2v", original=built) == [] and "<d>[English] Go on. See the world for me.</d>" in out
    # the direction pass needs no style: on the built prompt it keeps the film's own look, word for word, and reads it as a drawn medium
    c = Chat()
    r3 = PM.refine(c, p, "clip", "S01", built, lib, "", step="direct")
    look = p["text"]["style"] + "."
    assert r3["style"] == "" and r3["refined"].split("[Shot 1] ")[1].startswith(look + " " + PC.PACE + " " + PM.ANCHOR) and r3["refined"].count(look) == 1
    assert "THE LOOK, already set (the app writes it; keep to it): " + look in c.calls[0][0] and "leave lens numbers out" in c.calls[0][0] and "AN ANSWER THAT IS WELL DIRECTED" not in c.calls[0][0]
    assert "lens:" not in c.calls[0][1] and "The whole frame is drawn crisply, from the foreground to the distance." in r3["refined"] and " mm lens" not in r3["refined"]
    assert not any("starts on its still" in w for w in r3["warnings"])  # the look was not changed, so nothing fights the picture
    with pytest.raises(ValueError, match="choose a style first"):
        PM.refine(Chat(), p, "clip", "S01", built, lib, "", step="style")
    with pytest.raises(ValueError, match="Refine in the style, or Direct the shot"):
        PM.refine(Chat(), p, "clip", "S01", built, lib, "realistic", step="polish")


def test_the_app_writes_the_parts_a_small_model_leaves_out_or_gets_wrong(tmp_path):
    from ads import craft as CR
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    assert p["text"]["style"] and p["text"]["style"] in built
    # the answers as the real model gave them: a lower-case start, no look, the sound named inside a description, a stray N/A
    chat = Chat({"shots": [{"n": 1, "description": "a wide shot of a narrow lane in steady rain. The overall_soundscape features rain on roof tiles. non_diegetic_music is N/A."},
                           {"n": 2, "description": "a medium wide shot of Mira, who folds a sheet of paper on the doorstep. N/A"}],
                 "overall_soundscape": "steady rain on clay roof tiles, close", "non_diegetic_music": "N/A"})
    r = PM.refine(chat, p, "clip", "S01", built, lib, "anime_realistic", "day")
    out = r["refined"]
    s1, s2 = out.split("[Shot 2]")[0], out.split("[Shot 2]")[1].split("\noverall_soundscape")[0]
    medium = STY.find(lib, "anime_realistic")["medium_line"]
    assert medium.startswith("Flat 2D anime-cel characters")
    assert s1.split("[Shot 1] ")[1].startswith(medium + " " + PC.PACE + " " + PM.ANCHOR + " In the frame: Mira, a girl in a yellow dress. A wide shot of a narrow lane in steady rain.")
    assert "overall_soundscape" not in s1 and "non_diegetic_music" not in s1 and "N/A" not in s2  # the model's talk about the form is taken out
    assert s1.rstrip().endswith("The camera holds a static shot.")  # the plan's camera, when the answer names none
    assert "At 00:04.000, the camera cuts to a medium wide shot of Mira, who folds a sheet of paper on the doorstep. The camera holds a static shot." in s2
    assert out.endswith("overall_soundscape: Steady rain on clay roof tiles, close.\nnon_diegetic_music: N/A")
    # the film's own look sentence is not shown to the local AI, and it is told the app writes the opening line
    system, user, _ = chat.calls[0]
    assert p["text"]["style"] not in user and "do not write a sentence that only states the look" in system
    assert "Where the style's example light or place differs from the plan's, the plan's stands." in system
    # the direction pass: a description that already names its lens and its move is left as it is; a drawn medium gets its depth in its own terms
    has = Chat({"shots": [{"n": 1, "description": "A wide shot on a 24 mm lens at f/11. The camera tilts up at slow speed."}, {"n": 2, "description": "a medium wide shot of Mira"}],
                "overall_soundscape": "Rain", "non_diegetic_music": "N/A"})
    kept = PM.refine(has, p, "clip", "S01", out, lib, "anime_realistic", step="direct")["refined"].split("[Shot 2]")[0]
    assert "35 mm" not in kept and "static shot" not in kept and "24 mm lens at f/11" in kept
    pencil = PM.refine(Chat(), p, "clip", "S01", built, lib, "black_and_white_pencil_drawing")["refined"]
    drawn = PM.refine(Chat(), p, "clip", "S01", pencil, lib, "black_and_white_pencil_drawing", step="direct")["refined"]
    assert "The whole frame is drawn crisply, from the foreground to the distance." in drawn and " mm " not in drawn.split("integrated")[1]
    assert CR.lens_sentence("CU", False) == "The background is drawn loosely and softly behind the subject." and CR.lens_sentence("CU", False, "a soft background") == "" and CR.lens_sentence("", True) == ""
    # a style of your own without an opening line: the local AI is asked to state the look, as before
    mine = str(tmp_path / "user" / "styles.json")
    STY.save(mine, {"name": "Woodcut", "style_addon": "Bold black woodcut lines on cream paper."}, root=_folder(tmp_path / "f2"))
    lib2 = STY.load(mine, _folder(tmp_path / "f3"))
    own = Chat()
    wood = PM.refine(own, p, "clip", "S01", built, lib2, "woodcut")["refined"]
    assert "opens with one sentence that states the look" in own.calls[0][0] and wood.split("[Shot 1] ")[1].startswith(PM.ANCHOR + " In the frame: Mira, a girl in a yellow dress. Graphite on off-white paper.")
    assert STY.save(mine, {"medium_line": "A bold black woodcut on cream paper."}, slug="woodcut", root=_folder(tmp_path / "f4"))["medium_line"] == "A bold black woodcut on cream paper."
    # a still: the opening line too, and no talk of fields
    still = PM.refine(Chat({"description": "the frame is a wide shot of the lane. overall_soundscape is rain."}), p, "still", "S02", CP.still_plan(p, "S02")["prompt"], lib, "realistic")["refined"]
    assert "The frame is a wide shot of the lane." in still and "overall_soundscape" not in still


def test_what_reading_the_real_refines_showed_about_the_direction(tmp_path):
    from ads import craft as CR
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    # a drawn or painted style says so itself: the pencil style is not photographic, whatever its text says about photographs
    assert STY.find(lib, "black_and_white_pencil_drawing")["drawn"] is True and STY.find(lib, "realistic")["drawn"] is False and STY.find(lib, "anime_realistic")["drawn"] is False
    assert not CR.photographic({"drawn": True, "style_addon": "not a silver-gelatin photograph, no camera lens"}) and CR.photographic({"drawn": False, "style_addon": ""})
    assert CR.drawn_text("Hand-painted 2D animation: a soft watercolour painting with clean dark line art.") and not CR.drawn_text("Live-action and photoreal, with natural colour.")
    mine = str(tmp_path / "user" / "styles.json")
    assert STY.save(mine, {"name": "Woodcut", "style_addon": "Bold black woodcut lines on cream paper."}, root=_folder(tmp_path / "f2"))["drawn"] is True
    assert STY.save(mine, {"name": "Film noir", "style_addon": "Live-action, a 50 mm lens, hard light."}, root=_folder(tmp_path / "f3"))["drawn"] is False
    # "the camera remains static" is a camera sentence: the app does not add a second one
    chat = Chat({"shots": [{"n": 1, "description": "A wide shot of the lane as the camera remains static with a 35 mm lens at f/8"}, {"n": 2, "description": "a medium wide shot of Mira; the camera stays static"}],
                 "overall_soundscape": "Rain", "non_diegetic_music": "N/A"})
    r = PM.refine(chat, p, "clip", "S01", built, lib, "anime_realistic")
    assert "The camera holds a static shot." not in r["refined"] and r["refined"].count("static") == 2
    # a clip follows its first frame: in the style pass, a style other than the still's is flagged
    assert any("made in the film's own look" in w and "refine and remake the still in this style first" in w for w in r["warnings"])
    PM.accept(p, "still", "S01", "One film frame. A pencil lane.", built="x", meta={"style": "black_and_white_pencil_drawing"})
    w2 = PM.refine(chat, p, "clip", "S01", built, lib, "anime_realistic")["warnings"]
    assert any("refined in another style (Black & White Pencil Drawing)" in w for w in w2) and not any("film's own look" in w for w in w2)
    same = PM.refine(Chat(), p, "clip", "S01", built, lib, "black_and_white_pencil_drawing")["warnings"]
    assert not any("starts on its still" in w for w in same)
    # the direction pass of a shot's still names its lens (a drawn medium: its depth), shows the first cut only, and the check then finds it
    one = Chat({"description": "The frame is a medium wide shot of Mira watching the boat"})
    st = PM.refine(one, p, "still", "S01", CP.still_plan(p, "S01")["prompt"], lib, "anime_realistic", step="direct")
    assert "HOW TO DIRECT A CUT" in one.calls[0][0] and "HOW TO WRITE THE SOUND" not in one.calls[0][0] and "A still has no camera move" in one.calls[0][0]
    assert "CUT 1 (at 0 s)" in one.calls[0][1] and "CUT 2" not in one.calls[0][1] and "SPOKEN" not in one.calls[0][1]
    assert st["refined"].count(p["text"]["style"]) == 1 and "drawn crisply" in st["refined"] and {c["key"]: c["ok"] for c in st["craft"]}["lens"]  # the film's look is kept: a drawn medium
    styled = PM.refine(Chat({"description": "The frame is a medium wide shot of Mira watching the boat"}), p, "still", "S02", CP.still_plan(p, "S02")["prompt"], lib, "anime_realistic")["refined"]
    # (a direct pass keeps the film's look, plan section 25 step 3: here a film whose look is Anime-Realistic's, a photographic medium)
    q = copy.deepcopy(p)
    q["text"]["style"] = STY.find(lib, "anime_realistic")["medium_line"]
    photo = PM.refine(Chat({"description": "The frame is a medium wide shot of Mira watching the boat"}), q, "still", "S02", styled, lib, "anime_realistic", step="direct")
    assert "Shot on a 35 mm lens at f/4, the subject sharp, the background gently soft. Mira is clearly in the frame." in photo["refined"] and {c["key"]: c["ok"] for c in photo["craft"]}["lens"]
    assert photo["refined"].count(STY.find(lib, "anime_realistic")["medium_line"]) == 1
    assert CR.lens_for("MS")[2] == "the subject sharp, the surroundings still readable"
