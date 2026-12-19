import pytest
from PIL import Image
from ads import blender_stage as B, character_reconstruction as C, conversation, project as P


@pytest.fixture
def film(tmp_path):
    p = P.new("Test film", aspect="16:9")
    P.add_scene(p, 1)
    P.add_shot(p, "S01", 1, length_s=4)
    P.add_shot(p, "S02", 1, length_s=4)
    for k, name, height in (("CH_RAE", "Rae", 112), ("CH_JO", "Jo", 172), ("CH_OTHER", "Other", 160)):
        P.add_item(p, k, "person", name, size_cm=height)
        src = tmp_path / (k + ".png")
        Image.new("RGB", (180, 320), "#ad6943").save(src)
        v = P.add_version(tmp_path, p, k, src, "upload")
        if k != "CH_OTHER":
            P.approve(p, k, v["n"])
            p["shots"]["S01"]["uses"].append(dict(item=k, role="person", job=""))
    P.save(tmp_path, p)
    return tmp_path, p


def measurement(**kwargs):
    r = dict(
        view="full",
        headBox=[370, 60, 630, 225],
        soleY=940,
        eyeSpacing="wide",
        braidedPigtails=True,
        glasses=False,
        scarf=False,
        **{k: v[0] for k, v in C.CHOICES.items()},
        **{k: "#eeeeee" for k in C.COLORS},
    )
    return dict(r, **kwargs)


def vision(*args, **kw):
    assert args[2] == C.schema()
    return measurement()


def test_director_from_script(film):
    root, p = film
    b = dict(
        name=p["name"],
        created=p["created"],
        rev=p["rev"],
        message="Reconstruct both characters for S01. Rae waves and Jo nods.",
    )
    r = conversation.suggest(root, b, [], vision, "local")
    assert [a["height"] for a in r["scene"]["actors"]] == [1.12, 1.72]
    assert [a["motion"] for a in r["scene"]["actors"]] == ["wave", "nod"]
    assert len(r["references"]) == len(r["reconstruction"]) == 2 and r["characterMode"]
    h = r["scene"]["actors"][0]["character"][0]
    assert h["style"] == "braids" and h["skin"] == "#ad6943" and 0.55 < h["headScale"] < 1
    assert P.load(root, p["name"]) == p
    p["shots"]["S01"].update(kept=1, takes=[dict(n=1, provenance=dict(engine=B.ENGINE, scene=r["scene"]))])
    assert B.cast(p)["Rae"]["look"]["source"] == h["source"]
    h["glasses"] = True
    repeated = B.plan(root, p, "S02", "Reconstruct Rae", visual=None)
    assert (
        repeated["reconstruction"][0]["reused"]
        and repeated["scene"]["actors"][0]["character"][0]["glasses"]
    )
    assert not B.plan(root, p, "S02", "Reconstruct Rae again", visual=vision)["scene"]["actors"][0][
        "character"
    ][0]["glasses"]
    assert B.starting(p, "S02")["actors"][0]["character"][0]["faceWidth"] == h["faceWidth"]


def test_selection_preserves_performance(film):
    root, p = film
    base = B.plan(root, p, "S01", "3D character with a bow")["scene"]
    h = base["actors"][0]["character"][0]
    h.update(gaze="left", expression="sad", finish="angry")
    ref = C.references(p, "S01")[0]
    data = dict(ref=ref["id"], sha=ref["sha"], actor=0)

    def run(**kwargs):
        return B.plan(root, p, "S01", "", visual=vision, base=base, selection=dict(data, **kwargs))

    a = run()["scene"]["actors"][0]
    assert a["motion"] == "bow" and a["character"][0]["name"] == "Rae"
    assert (
        h["name"] == "Mira"
        and a["character"][0]["gaze"] == "left"
        and a["character"][0]["finish"] == "angry"
    )
    for kw in [dict(sha="0" * 64), dict(actor=-1), dict(actor=True), dict(ref="CH_OTHER")]:
        with pytest.raises(ValueError):
            run(**kw)
    (root / p["name"] / ref["file"]).write_bytes(b"tamper")
    with pytest.raises(ValueError, match="changed"):
        run()


@pytest.mark.parametrize(
    "bad",
    [
        dict(view="multiple"),
        dict(soleY=1200),
        dict(headBox=[]),
        dict(glasses=1),
        dict(trim="#bad"),
        dict(style="other"),
    ],
)
def test_bad_result(film, bad):
    root, p = film
    with pytest.raises(ValueError):
        B.plan(root, p, "S01", "Reconstruct Rae", visual=lambda *args: measurement(**bad))


def test_partial_and_manual_changes(film):
    root, p = film
    p["library"]["CH_RAE"].pop("size_cm")
    r = B.plan(
        root,
        p,
        "S01",
        "Reconstruct Rae with glasses, head scale 0.75, boots #fac410",
        visual=lambda *args: measurement(view="partial"),
    )
    a = r["scene"]["actors"][0]
    h = a["character"][0]
    assert len(r["reconstruction"][0]["warnings"]) == 2
    assert h["headScale"] == 0.75 and h["glasses"] and h["shoeColor"] == "#fac410"
    assert a["height"] == 1.7
    h["faceWidth"] = 90
    with pytest.raises(ValueError):
        B.validate(r["scene"], root, p)


def test_legacy(film):
    root, p = film
    with pytest.raises(ValueError, match="Approve"):
        B.plan(root, p, "S01", "Reconstruct Other", visual=vision)
    scene = B.plan(root, p, "S01", "Open 3D Character Studio")["scene"]
    h = scene["actors"][0]["character"][0]
    for k in C.EXTRA:
        del h[k]
    B.validate(scene, root, p)
    assert h["source"] == "none" and h["footwear"] == "classic"
    with pytest.raises(ValueError, match="vision model"):
        B.plan(root, p, "S01", "Reconstruct Rae")
    with pytest.raises(ValueError, match="Name the person"):
        B.plan(root, p, "S01", "Reconstruct a character", visual=vision)
