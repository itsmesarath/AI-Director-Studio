import base64
import json

import pytest

from ads import blender_stage as B, character_motion as CM, conversation, project as P


def motion():
    def tree(name):
        prefix = "ROOT" if name == "Hips" else "JOINT"
        channels = "6 Xposition Yposition Zposition" if name == "Hips" else "3"
        yield from [
            f"{prefix} mixamorig:{name}",
            "{",
            "OFFSET 0 1 0",
            f"CHANNELS {channels} Zrotation Xrotation Yrotation",
        ]
        for child, parent in CM.BODY.items():
            if parent == name:
                yield from tree(child)
        yield "}"

    return "\n".join(
        ["HIERARCHY", *tree("Hips"), "MOTION", "Frames: 1", "Frame Time: 0.04", "0 " * 69]
    ).encode()


@pytest.fixture
def film(tmp_path):
    p = P.new("Demo", aspect="16:9")
    P.add_scene(p, 1)
    P.add_shot(p, "S01", 1, length_s=4, title="A familiar face")
    P.add_shot(p, "S02", 1, length_s=3)
    P.save(tmp_path, p)
    b = dict(name=p["name"], created=p["created"], rev=p["rev"], id="S01")
    return tmp_path, p, b


@pytest.mark.parametrize(
    "old,new",
    [
        (b"RightHand", b"LeftHand"),
        (b"0 0 0 ", b"NaN 0 0 "),
        (b"Frames: 1", b"Frames: 7201"),
        (b"Xrotation", b"Yrotation"),
        (b"LeftFoot", b"LeftShoe"),
        (b"0.04", b"0.0"),
    ],
)
def test_bad_bvh(old, new):
    with pytest.raises(ValueError):
        CM.parse(motion().replace(old, new, 1))


def test_import_and_stage(film):
    root, p, b = film
    b.update(data=base64.b64encode(motion()).decode(), label="../hello")
    with pytest.raises(ValueError):
        CM.upload(root, p, b)
    b["confirm"] = "IMPORT_MOTION"
    ref = CM.upload(root, p, b)
    assert ref["fps"] == 25 and ref["frames"] == 1
    key = ref["motion"]
    assert CM.library(root, p) == [key] and "/" not in key
    parsed = CM.stage(root, p, key)
    assert len(parsed["joints"]) == 22 and parsed["joints"]["LeftArm"][1] == "ZXY"
    (CM.directory(root, p) / (key + ".bvh")).write_bytes(motion() + b"\n")
    with pytest.raises(ValueError, match="changed"):
        CM.stage(root, p, key)


def test_select_clip_and_direct(film):
    root, p, b = film
    key = CM.upload(
        root, p, dict(b, data=base64.b64encode(motion()).decode(), label="Hello", confirm="IMPORT_MOTION")
    )["motion"]
    r = conversation.suggest(root, dict(b, message="Open 3D Character Studio for S01"), [], None, "test")
    assert r["characterMode"] and r["scene"]["set"] == "forest"
    assert r["scene"]["actors"][0]["character"][0]["framing"] == "body"

    def infer(guide, brief, schema, **kw):
        req = json.loads(brief)
        assert req["motion_library"] == [key]
        return req["scene"]

    scene = B.plan(
        root,
        p,
        "S01",
        "Hello BVH clip, jacket #058a9d, start surprised then smile. Look left. Portrait framing. Distance 5.2, height 1.74, speed 0.8, no blink.",
        infer=infer,
        base=r["scene"],
    )["scene"]
    a = scene["actors"][0]
    h = a["character"][0]
    assert (a["motion"], h["clip"], h["speed"]) == ("capture", key, 0.8)
    assert (scene["distance"], a["height"], a["color"]) == (5.2, 1.74, "#058a9d")
    assert (h["expression"], h["finish"], h["framing"], h["blink"], h["gaze"]) == (
        "surprise",
        "smile",
        "portrait",
        False,
        "left",
    )
    p["shots"]["S01"].update(kept=1, takes=[dict(n=1, provenance=dict(engine=B.ENGINE, scene=scene))])
    s = B.plan(root, p, "S02", "Open 3D Character Studio for S02 with Mira nod")
    actor = s["scene"]["actors"][0]
    assert actor["color"] == s["cast"]["Mira"]["color"] == "#058a9d"
    assert actor["motion"] == "nod" and actor["character"][0]["expression"] == "smile"
    assert actor["character"][0]["clip"] == "none" and h["clip"] == key


def test_legacy_and_constraints(film):
    root, p, _ = film
    scene = B.plan(root, p, "S01", "Blender robot")["scene"]
    a = scene["actors"][0]
    del a["character"]
    B.validate(scene, root, p)
    assert a["character"] == []
    a.update(kind="character", motion="capture", character=[B.look()])
    with pytest.raises(ValueError, match="motion clip"):
        B.validate(scene, root, p)
    a["character"][0]["clip"] = "../escape"
    with pytest.raises(ValueError, match="clip"):
        B.validate(scene, root, p)


def test_cleanup_retries_on_windows_lock(monkeypatch, tmp_path):
    from ads import tide_render as T

    class Busy:
        name = str(tmp_path)
        calls = 0

        def cleanup(self):
            self.calls += 1
            if self.calls < 3:
                raise PermissionError("locked")

    d = Busy()
    monkeypatch.setattr(T.tempfile, "TemporaryDirectory", lambda **kw: d)
    monkeypatch.setattr(T.time, "sleep", lambda delay: None)
    with T.render_workspace() as folder:
        assert folder == d.name
    assert d.calls == 3
