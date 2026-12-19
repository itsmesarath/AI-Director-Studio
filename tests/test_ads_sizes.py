"""AI Director Studio: sizes. How big each character and thing really is, and how they compare, so a lantern is not
drawn as tall as the child who carries it or a fallen leaf as big as a boat (The Smallest Light, 2026-11-16)."""
import pytest

from ads import aiplan as AP
from ads import api as API
from ads import compile as CP
from ads import project as PR
from ads import recipes as RC
from ads import runs as RUNS
from ads import sizes as SZ
from test_ads_fixes import _png


def _film(tmp_path=None, sized=True):
    p = PR.new("light")
    p["text"].update(style="Stylised 3D animation.", places={"HOLLOW": "An old forest floor under a banyan tree"}, lights={"NIGHT": "Blue-grey moonlight"})
    PR.add_item(p, "PL_HOLLOW_NIGHT", "place", "Hollow, night", place="HOLLOW", light="NIGHT", measure_what="the banyan's trunk", measure_cm=300)
    PR.add_item(p, "CH_MILI", "person", "Mili", descriptions={"FULL": "A small six-year-old girl in a marigold-yellow frock. She has a butterfly clip in her hair."})
    PR.add_item(p, "CH_AMMA", "person", "Amma", descriptions={"FULL": "A woman in her thirties in a green sari."})
    PR.add_item(p, "CH_TARA", "person", "Tara", sheet="One firefly, its whole body filling the frame", descriptions={"FULL": "A character built from soft rounded shapes with an amber tail."})
    PR.add_item(p, "OB_LANTERN", "object", "The paper lantern", description="A round lantern of cream paper on a bamboo frame.")
    PR.add_item(p, "OB_LEAF", "object", "The peepal leaf", description="One dry heart-shaped leaf, thin as paper.")
    PR.add_item(p, "OB_ODD", "object", "The zib", description="A thing nobody has a word for.")
    if sized:
        for i, cm in (("CH_MILI", 115), ("CH_AMMA", 160), ("CH_TARA", 1.5), ("OB_LANTERN", 20), ("OB_LEAF", 14)):
            p["library"][i]["size_cm"] = cm
    PR.add_scene(p, "1", place="HOLLOW", light="NIGHT")
    cut = lambda size, action, subject="": {"start": 0, "end": 4, "size": size, "framing": size, "camera": "static", "subject": subject, "action": action}
    person, thing = (lambda i: {"item": i, "role": "person"}), (lambda i: {"item": i, "role": "object"})
    PR.add_shot(p, "S01", "1", length_s=4, uses=[{"item": "PL_HOLLOW_NIGHT", "role": "place"}, person("CH_MILI"), person("CH_TARA"), thing("OB_LANTERN")],
                cuts=[cut("WS", "Mili stands on the left holding the paper lantern and Tara hovers on the right", "Mili")])
    PR.add_shot(p, "S02", "1", length_s=4, uses=[{"item": "PL_HOLLOW_NIGHT", "role": "place"}, thing("OB_LEAF")], cuts=[cut("ECU", "In the centre, the peepal leaf lies on the copper leaves")])
    if tmp_path is not None:
        root = str(tmp_path / "films")
        for n, i in enumerate(k for k, it in p["library"].items() if it["kind"] != "voice"):
            PR.add_version(root, p, i, _png(tmp_path / f"{i}.png", (20 * n + 20, 80, 120)), source="upload")
            PR.approve(p, i, 1)
        return root, p
    return p


def test_a_size_is_read_from_a_number_with_or_without_its_unit():
    assert [SZ.parse(v) for v in (115, "115", " 115 cm ", "1.15 m", "1,15 m", "8 mm", 1.5, "0.5cm")] == [115.0, 115.0, 115.0, 115.0, 115.0, 0.8, 1.5, 0.5]
    assert SZ.parse("") is None and SZ.parse(None) is None
    for bad in ("tall", "115 feet", "-3", 0, 0.01, 90000, "12 34"):
        with pytest.raises(ValueError):
            SZ.parse(bad)
    assert [SZ.cm_word(c) for c in (0.8, 1.5, 9.94, 14, 115.4)] == ["8 mm", "1.5 cm", "9.9 cm", "14 cm", "115 cm"]


def test_without_a_size_the_studio_guesses_from_what_the_thing_is_and_says_it_is_a_guess():
    p = _film(sized=False)
    # what it IS comes first: its name, the line for its reference picture, the first sentence. A girl with a butterfly clip is a girl.
    assert SZ.of(p, "CH_MILI") == (115.0, "guessed") and SZ.of(p, "CH_AMMA") == (160.0, "guessed") and SZ.of(p, "CH_TARA") == (1.5, "guessed")
    assert SZ.of(p, "OB_LANTERN") == (22.0, "guessed") and SZ.of(p, "OB_LEAF") == (14.0, "guessed") and SZ.of(p, "OB_ODD") == (None, "") and SZ.of(p, "PL_HOLLOW_NIGHT") == (None, "")
    assert SZ.of(p, "nothing") == (None, "")
    # whole words, and a character is matched against what lives: a cartoon firefly is not the size of a cart (found on the live Studio, where Tara was guessed at 170 cm)
    guess = lambda kind, name, **f: SZ.guess(dict({"kind": kind, "name": name}, **f))
    assert guess("person", "Tara", sheet="One small cartoon firefly character, its whole body filling the frame", descriptions={"FULL": "A firefly character built from soft rounded shapes."}) == 1.5
    assert guess("person", "Asha", descriptions={"FULL": "A woman who carries a lantern and a sword."}) == 160.0 and guess("person", "Raju", descriptions={"FULL": "A carpenter with a staff."}) == 167.0
    assert guess("object", "The cart", description="A wooden cart.") == 170.0 and guess("object", "The cartoon poster", description="A printed sheet.") is None
    assert guess("object", "The bird toy", description="A carved wooden bird.") == 22.0 and guess("object", "The leaves", description="A heap of dry leaves.") == 14.0
    # a guess is never written into a prompt: only a size that was set is
    assert SZ.sentence(p, ["CH_MILI", "OB_LANTERN", "CH_TARA"]) == ""
    p["library"]["CH_MILI"]["size_cm"] = 118
    assert SZ.of(p, "CH_MILI") == (118.0, "set") and SZ.sentence(p, ["CH_MILI", "OB_LANTERN"]) == "True size: Mili is about 118 cm tall, about as big as a small child."
    # a version in a folder is as big as its base
    f = PR.add_follower(p, "CH_MILI", "sitting lost", "sitting on the leaves")
    assert SZ.of(p, f["id"]) == (118.0, "set")
    # accepting the guesses sets them, and leaves alone what is set, what is locked and what has no guess
    p["library"]["CH_AMMA"]["locked"] = True
    assert SZ.accept_guesses(p) == ["CH_TARA", "OB_LANTERN", "OB_LEAF"] and p["library"]["OB_LANTERN"]["size_cm"] == 22.0 and "size_cm" not in p["library"]["CH_AMMA"]
    assert "size_cm" not in p["library"][f["id"]] and SZ.accept_guesses(p) == []


def test_how_big_each_is_beside_the_others_is_written_by_rule():
    p = _film()
    assert SZ.beside(20, 115, "Mili") == "about the size of Mili's head" and SZ.beside(14, 115, "Mili") == "about as long as Mili's hand"
    assert SZ.beside(1.5, 115, "Mili") == "about the size of Mili's fingertip" and SZ.beside(0.8, 115, "Mili") == "smaller than Mili's fingernail"
    assert SZ.beside(115, 160, "Amma") == "chest-high to Amma" and SZ.beside(160, 160, "Amma") == "as tall as Amma" and SZ.beside(85, 160, "Amma") == "hip-high to Amma" and SZ.beside(100, 160, "Amma") == "waist-high to Amma"
    assert SZ.beside(300, 160, "Amma") == "about twice as tall as Amma" and SZ.beside(800, 160, "Amma") == "about 5 times as tall as Amma"
    assert SZ.everyday(14) == "about as big as an adult's hand" and SZ.everyday(1.5) == "about as big as a fingernail" and SZ.everyday(700).startswith("about 4.1 times as tall as an adult")
    # in one frame: the tallest person is the measure
    assert SZ.sentence(p, ["CH_MILI", "CH_TARA", "OB_LANTERN"]) == ("True sizes, kept beside each other: Mili is about 115 cm tall. Tara is about 1.5 cm long: about the size of Mili's fingertip. "
                                                                    "The paper lantern is about 20 cm across: about the size of Mili's head.")
    assert SZ.sentence(p, ["CH_MILI", "CH_AMMA"]) == "True sizes, kept beside each other: Amma is about 160 cm tall. Mili is about 115 cm tall: chest-high to Amma."
    # things alone are measured against everyday things, so a leaf is not a boat
    assert SZ.sentence(p, ["OB_LEAF"]) == "True sizes: The peepal leaf is about 14 cm across, about as big as an adult's hand."
    # a firefly is no yardstick: with nobody who stands in the frame, each is measured against everyday things, and the smaller against the bigger
    assert SZ.sentence(p, ["CH_TARA", "OB_LEAF"]) == ("True sizes: Tara is about 1.5 cm long, about as big as a fingernail. The peepal leaf is about 14 cm across, about as big as an adult's hand. "
                                                      "Tara is about a tenth the size of the peepal leaf.")
    assert SZ.sentence(p, ["CH_TARA"]) == "True sizes: Tara is about 1.5 cm long, about as big as a fingernail."
    assert [SZ.part(r) for r in (0.5, 0.3, 0.25, 0.17, 0.1, 0.02)] == ["about half the size of", "about a third the size of", "about a quarter the size of", "about a fifth the size of",
                                                                      "about a tenth the size of", "a tiny speck beside"]
    assert SZ.sentence(p, ["CH_AMMA"]) == "" and SZ.sentence(p, ["PL_HOLLOW_NIGHT", "OB_ODD"]) == "" and SZ.sentence(p, []) == ""


def test_stills_and_composed_pictures_say_the_sizes(tmp_path):
    root, p = _film(tmp_path)
    wide, close = CP.still_plan(p, "S01"), CP.still_plan(p, "S02")
    said = "True sizes, kept beside each other: Mili is about 115 cm tall. Tara is about 1.5 cm long: about the size of Mili's fingertip. The paper lantern is about 20 cm across: about the size of Mili's head."
    # a wide shot also measures who stands in it against one thing in the place
    there = "In this place the banyan's trunk is about 300 cm across: it is about 3 times as wide as Mili is tall."
    # (nobody here is a sacred figure, so nothing stands between the pictures and the sizes: the still is worded as it was on the real engine)
    # (since The Red Kite's C6, only when the opening names the measured thing: a measure of something out of view brings it in)
    assert said + " The frame is a wide shot of Mili." in wide["prompt"] and "In this place" not in wide["prompt"] and "Picture 4 is the paper lantern: take its shape, colours and material from it; where it is and how it lies come from the words. True sizes" in wide["prompt"]
    p["shots"]["S01"]["cuts"][0]["action"] = "Mili stands on the left by the banyan's trunk holding the paper lantern and Tara hovers on the right"
    assert said + " " + there + " The frame is a wide shot of Mili." in CP.still_plan(p, "S01")["prompt"]
    p["shots"]["S01"]["cuts"][0]["action"] = "Mili stands on the left holding the paper lantern and Tara hovers on the right"
    assert "In this place" not in close["prompt"]
    # in a close frame one subject alone has nothing to be measured against: its size would only pull the camera back
    assert "True size" not in close["prompt"] and CP.MACRO in close["prompt"] and SZ.sentence(p, ["OB_LEAF"], alone=False) == ""
    assert SZ.sentence(p, ["CH_TARA", "OB_LEAF"], alone=False).startswith("True sizes: Tara is about 1.5 cm long")
    # words of your own about a character's scale are for one that has no size
    p["library"]["CH_TARA"]["scale"] = "tiny"
    assert "In this film Tara is tiny" not in CP.still_plan(p, "S01")["prompt"]
    del p["library"]["CH_TARA"]["size_cm"]
    again = CP.still_plan(p, "S01")["prompt"]
    assert "In this film Tara is tiny." in again and "Tara is about" not in again and "The paper lantern is about 20 cm across: about the size of Mili's head." in again
    # a composed picture says them too, and the Prompter keeps the sentence as one of the app's own
    f = PR.add_follower(p, "CH_MILI", "with the lantern", "standing on the left holding the paper lantern")
    made = RC.plan(p, f["id"], "refs", refs=["PL_HOLLOW_NIGHT", "CH_MILI", "OB_LANTERN"], actions={"CH_MILI": f["differs"]})["prompt"]
    assert "True sizes, kept beside each other: Mili is about 115 cm tall. The paper lantern is about 20 cm across: about the size of Mili's head. " in made and made.index("True sizes") < made.index("The frame is this:")
    from ads import prompter as PM
    assert any(s.startswith("True sizes, kept beside each other:") for s in PM.parse_image(made)["front"])


def test_the_line_up_and_what_to_look_at(tmp_path):
    p = _film(sized=False)
    c = SZ.chart(p)
    assert [(r["id"], r["cm"], r["source"]) for r in c["rows"]] == [("CH_AMMA", 160.0, "guessed"), ("CH_MILI", 115.0, "guessed"), ("OB_LANTERN", 22.0, "guessed"), ("OB_LEAF", 14.0, "guessed"),
                                                                 ("CH_TARA", 1.5, "guessed"), ("OB_ODD", None, "")]
    assert c["reference"] == "CH_AMMA" and c["rows"][1]["beside"] == "chest-high to Amma" and c["rows"][0]["beside"] == "about as big as an adult" and c["rows"][5]["beside"] == ""
    # what shares a frame and has no size is the thing to look at; the leaf is alone in its shot, and Amma is in none
    assert [x["item"] for x in c["checks"]] == ["CH_MILI", "CH_TARA", "OB_LANTERN"] and "The Studio's guess from its description is 115 cm" in c["checks"][0]["text"]
    for i, cm in (("CH_MILI", 115), ("CH_TARA", 1.5), ("OB_LANTERN", 95)):
        RUNS.set_text(p, i, {"size_cm": cm})
    # a lantern as tall as the child's chest is asked about before a picture is made
    assert SZ.checks(p) == [{"item": "OB_LANTERN", "text": "The paper lantern at 95 cm would be shoulder-high to Mili (115 cm). Is that meant?"}]
    RUNS.set_text(p, "OB_LANTERN", {"size_cm": "20 cm"})
    assert SZ.checks(p) == [] and p["library"]["OB_LANTERN"]["size_cm"] == 20.0
    RUNS.set_text(p, "OB_LANTERN", {"size_cm": ""})
    assert "size_cm" not in p["library"]["OB_LANTERN"]
    # a thing that is in no shot yet is measured against the people of the film
    RUNS.set_text(p, "OB_LEAF", {"size_cm": 140})
    assert SZ.checks(p) == [{"item": "OB_LEAF", "text": "The peepal leaf at 140 cm would be about one and a half times as tall as Mili (115 cm). Is that meant?"}] or         SZ.checks(p)[-1]["text"].startswith("The peepal leaf at 140 cm would be")
    RUNS.set_text(p, "OB_LEAF", {"size_cm": 14})
    with pytest.raises(ValueError, match="A size is a number of centimetres"):
        RUNS.set_text(p, "OB_LANTERN", {"size_cm": "big"})
    # a thing with no size and no guess, in a frame with others, is said so
    p["shots"]["S02"]["uses"].append({"item": "OB_ODD", "role": "object"})
    p["shots"]["S02"]["uses"].append({"item": "CH_MILI", "role": "person"})
    assert {"item": "OB_ODD", "text": "The zib has no size, and is in a frame with others: the engine will guess how big it is beside them. Give its size."} in SZ.checks(p)
    root = str(tmp_path / "films")
    PR.save(root, p)
    assert API.view(root, "light")["sizes"]["reference"] == "CH_AMMA"  # the tallest person, guessed or set


def test_a_place_has_one_thing_to_measure_people_against():
    """Mili on a stepping stone came back a twelfth of the frame high, smaller than the stone (2026-11-16). With the stone's
    width given she stood at about twice its width. Saying only how much of the frame she fills made her vanish."""
    p = _film()
    hollow = p["library"]["PL_HOLLOW_NIGHT"]
    assert SZ.measure_of(p, "PL_HOLLOW_NIGHT") == ("the banyan's trunk", 300.0)
    RUNS.set_text(p, "PL_HOLLOW_NIGHT", {"measure_what": " each stepping stone. ", "measure_cm": "60 cm"})
    assert (hollow["measure_what"], hollow["measure_cm"]) == ("each stepping stone", 60.0)
    assert SZ.place_sentence(p, "PL_HOLLOW_NIGHT", ["CH_MILI", "CH_TARA", "OB_LANTERN"]) == "In this place each stepping stone is about 60 cm across: Mili is about twice as tall as it is wide."
    assert SZ.place_sentence(p, "PL_HOLLOW_NIGHT", ["CH_AMMA", "CH_MILI"]) == ("In this place each stepping stone is about 60 cm across: Amma is about 3 times as tall as it is wide, "
                                                                            "and Mili is about twice as tall as it is wide.")
    # only people who stand are measured, and only with a size that was set
    assert SZ.place_sentence(p, "PL_HOLLOW_NIGHT", ["CH_TARA", "OB_LANTERN"]) == "" and SZ.place_sentence(_film(sized=False), "PL_HOLLOW_NIGHT", ["CH_MILI"]) == ""
    assert [SZ._tall_as(r) for r in (0.3, 0.5, 1.0, 1.5, 2.0, 4.2)] == [None, "about half as tall as", "about as tall as", "about one and a half times as tall as", "about twice as tall as", "about 4 times as tall as"]
    # a version of the place in its folder is measured as its base is; a part can be cleared; a character has a size, not a measure
    f = PR.add_follower(p, "PL_HOLLOW_NIGHT", "morning", "early light from the left")
    assert SZ.measure_of(p, f["id"]) == ("each stepping stone", 60.0)
    assert [(x["id"], x["what"], x["cm"]) for x in SZ.chart(p)["places"]] == [("PL_HOLLOW_NIGHT", "each stepping stone", 60.0)]
    RUNS.set_text(p, "PL_HOLLOW_NIGHT", {"measure_cm": ""})
    assert SZ.measure_of(p, "PL_HOLLOW_NIGHT") is None and SZ.place_sentence(p, "PL_HOLLOW_NIGHT", ["CH_MILI"]) == ""
    assert {"item": "PL_HOLLOW_NIGHT", "text": "Hollow, night has nothing to measure people against. Name one thing in it and how wide it is (each stepping stone, 60 cm), "
                                               "or a person in a wide shot can come back far too small."} in SZ.checks(p)
    import pytest as _pt
    with _pt.raises(ValueError, match="only a place has a measure"):
        SZ.set_measure(p["library"]["CH_MILI"], "her hand", 10)


def test_the_planner_gives_every_character_and_thing_a_size():
    for said in ("size_cm (a number: real standing height", "a firefly 1.5", "size_cm (a number: its longest side"):
        assert said in AP.RULES, said
    props = AP.SCHEMA["properties"]
    assert props["people"]["items"]["properties"]["size_cm"] == {"type": "number"} and props["things"]["items"]["properties"]["size_cm"] == {"type": "number"}
    shot = {"title": "t", "people": ["Mili", "Tara"], "things": ["The paper lantern"], "first_frame": [], "picture": "", "speaker": "", "lines": [], "delivery": "", "narration": [], "sound": "", "music": "",
            "cuts": [{"seconds": 4, "size": "WS", "angle": "eye level", "camera": "static", "subject": "Mili", "action": "Mili stands on the left holding the paper lantern and Tara hovers on the right"}]}
    ans = {"title": "x", "look": "Stylised 3D animation.", "lights": [{"light": "night", "words": "Blue-grey moonlight."}], "places": [{"name": "Hollow", "light": "night", "measure_what": "the banyan's trunk", "measure_cm": 300, "description": "An old forest floor."}],
           "people": [{"name": "Mili", "sheet": "", "size_cm": 115, "description": "A six-year-old girl.", "voice": ""}, {"name": "Tara", "sheet": "One firefly", "size_cm": 1.5, "description": "A firefly.", "voice": ""}],
           "things": [{"name": "The paper lantern", "size_cm": 0, "description": "A round paper lantern."}], "pictures": [], "scenes": [{"title": "Hollow", "place": "Hollow", "light": "night", "shots": [shot]}]}
    plan = AP.to_plan(PR.new("light"), ans, "script")
    ids = {i["id"]: i for i in plan["items_new"]}
    assert ids["CH_MILI"]["size_cm"] == 115.0 and ids["CH_TARA"]["size_cm"] == 1.5 and "size_cm" not in ids["OB_THE_PAPER_LANTERN"]
    assert (ids["PL_HOLLOW_NIGHT"]["measure_what"], ids["PL_HOLLOW_NIGHT"]["measure_cm"]) == ("the banyan's trunk", 300.0) and "measure_what and measure_cm" in AP.RULES
    assert any("The plan gives no size for The paper lantern" in n for n in plan["notes"]) and not any("no size for Mili" in n for n in plan["notes"])
    p = PR.new("light")
    AP.apply(p, plan, "script")
    assert p["library"]["CH_TARA"]["size_cm"] == 1.5 and SZ.of(p, "OB_THE_PAPER_LANTERN") == (22.0, "guessed") and SZ.measure_of(p, "PL_HOLLOW_NIGHT") == ("the banyan's trunk", 300.0)
    assert [x["item"] for x in SZ.checks(p)] == ["OB_THE_PAPER_LANTERN"]
