"""AI Director Studio, wave 2: the clip's real ComfyUI graph (audit tests-3, shared-3).

The Studio makes a clip by taking the old app's first-frame graph (cs_server._h3_api) and changing it by node number:
the 2x enlarge, the two stages, the carried join. Neither cs_server.py nor ads/comfy_runner.py can be imported here
(they need ComfyUI), so until now those changes were tested against a hand copy of the graph, or not at all, and the
first real clip was lost after three minutes of sampling to a fault of exactly this kind.

Here the graph is the real one: the source of _h3_api is read out of cs_server.py and run with cs_core, and the
runner's own clip_profiles and _clip_graph are read out of ads/comfy_runner.py and run with a stand-in for ComfyUI's
folders. Six graphs are built (preview, final, preview_x2, two_stage, a carry of 22 frames, a carry of 39 with sound)
and read link by link. Where ComfyUI's source is on this computer, every class name, input name and output number
the graphs use is checked against its node definitions, read as text. Nothing here imports ComfyUI, validates through
it or queues anything."""
import ast
import copy
import glob
import os
import re
import shutil
import textwrap
import types

import pytest

import cs_core
from ads import clipgraph as CG
from ads import ltx_graph as LG, reference3d
from ads import runs as RUNS
from conftest import ROOT

UPSCALER = "minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors"
COMFY = os.environ.get("ADS_COMFYUI_SRC") or r"C:\AI\ComfyUI\ComfyUI"  # read only, as text; never imported, never written to


# ---------------------------------------------------------------- the real code, read out of files that cannot be imported
def _source(rel):
    with open(os.path.join(ROOT, rel.replace("/", os.sep)), encoding="utf-8") as f:
        return f.read()


def _functions(rel, names, inside=None):
    """{name: its source} for the named functions of a file, at the top of it or inside the class `inside`."""
    src = _source(rel)
    body = ast.parse(src).body
    if inside:
        body = next(n for n in body if isinstance(n, ast.ClassDef) and n.name == inside).body
    found = {n.name: textwrap.dedent(ast.get_source_segment(src, n, padded=True)) for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names}
    assert sorted(found) == sorted(names), f"{rel} no longer has {sorted(set(names) - set(found))}"
    return found


def _run(sources, space):
    for s in sources.values():
        exec(compile(s, "<read from the repo>", "exec"), space)
    return space


def h3_api():
    """cs_server._h3_api itself, run with cs_core as its `core` (the one thing it takes from its module)."""
    return _run(_functions("cs_server.py", ["_h3_api"]), {"core": cs_core})["_h3_api"]


def first_frame_graph(prof, prompt="a boat", frames=141, seed=7, first="still.png", prefix="ai_director_studio/boat/clips/S01"):
    """The old app's first-frame graph, as the Studio's runner asks for it (ComfyRunner._clip_graph's own call)."""
    return h3_api()({}, cs_core.DEFAULT_SETTINGS["models"][0], prof, prompt, frames, seed, first, None, prefix)


class _Folders:
    """A stand-in for ComfyUI's folder_paths: the three folders are in the test's own folder, and the upscaler's file is listed."""
    def __init__(self, base, upscaler=True):
        self.base, self.upscaler = str(base), upscaler

    def get_input_directory(self):
        return os.path.join(self.base, "input")

    def get_output_directory(self):
        return os.path.join(self.base, "output")

    def get_user_directory(self):
        return os.path.join(self.base, "user")

    def get_filename_list(self, kind):
        return [UPSCALER] if kind == "latent_upscale_models" and self.upscaler else []


def runner(base, upscaler=True, *, ltx=False):
    """The runner's clip code as it is written in ads/comfy_runner.py (clip_profiles, _clip_graph), with the old app's
    own _h3_api, _to_token and _safe_prefix, run against a stand-in for ComfyUI's folders."""
    fp = _Folders(base, upscaler)
    old = _run(_functions("cs_server.py", ["_h3_api", "_to_token", "_safe_prefix"]), {"core": cs_core, "os": os, "re": re, "folder_paths": fp})
    S = types.SimpleNamespace(_h3_api=old["_h3_api"], _to_token=old["_to_token"], _safe_prefix=old["_safe_prefix"])
    # Keep legacy H3-only cases independent of the installed LTX model pack.
    fp.get_full_path = lambda folder, name: None
    backend = LG if ltx else types.SimpleNamespace(DEFAULT=LG.DEFAULT, HD=LG.HD, profiles=lambda _: {})
    mine = _run(_functions("ads/comfy_runner.py", ["clip_profiles", "pih3_profiles", "_clip_graph","clip_status"], inside="ComfyRunner"),
                {"core": cs_core, "S": S, "CG": CG, "RUNS": RUNS, "LG":backend,"reference3d":reference3d,
                 "os": os, "shutil": shutil, "folder_paths": fp})
    S.VID_EXT = (".mp4",)
    cls = type("ReadRunner", (), {"UPSCALER": UPSCALER, "clip_profiles": mine["clip_profiles"], "_clip_graph": mine["_clip_graph"]})
    # The six baseline profiles run without the optional pi-H3 adapters.
    cls.pih3_profiles = mine["pih3_profiles"]
    cls.clip_status = mine["clip_status"]
    cls.pih3_missing = lambda self: ["test environment"]

    return cls(), fp


def test_pi_profiles_require_installed_adapters(tmp_path):
    r, fp = runner(tmp_path)
    assert r.pih3_profiles() == {}
    r.pih3_missing = lambda: []
    assert r.pih3_profiles() == {}
    fp.get_filename_list = lambda kind: [CG.PIH3["adapters"][2]] if kind == "loras" else []
    assert list(r.pih3_profiles()) == ["pih3_fast"]


KINDS = {"preview": ("preview", None), "final": ("final", None), "preview_x2": ("preview_x2", None), "two_stage": ("two_stage", None),
         "carry_22": ("preview", {"sound": False, "frames": 22}), "carry_39_sound": ("final", {"sound": True, "frames": 39})}


def graph(base, kind, name="The Paper Boat"):
    """One of the six graphs, built by the runner's own code. -> (graph, the stand-in folders, the job)."""
    r, fp = runner(base)
    quality, carry = KINDS[kind]
    job = {"target": {"kind": "clip", "id": "S02"}, "quality": quality, "seed": 7, "prompt": "Mira folds a paper boat.", "frames": 141, "profile": r.clip_profiles()[quality], "carry": carry}
    still = os.path.join(str(base), "project", "media", "stills", "S02_v1.png")
    if not carry:
        return r._clip_graph(name, job, still), fp, job
    tail = os.path.join(str(base), "project", "cache", f"tail_S01_t1_{carry['frames']}.mp4")
    os.makedirs(os.path.dirname(tail), exist_ok=True)
    with open(tail, "wb") as f:
        f.write(b"carried frames")
    return r._clip_graph(name, job, None, tail=tail), fp, job


@pytest.fixture(params=sorted(KINDS))
def built(request, tmp_path):
    g, fp, job = graph(tmp_path, request.param)
    return request.param, g, fp, job


def _reads(g, node, name):
    return g[node]["inputs"].get(name)


# ---------------------------------------------------------------- what the Studio borrows from the old app, pinned
def test_pi_hd_uses_decoded_frames_and_preserves_audio(tmp_path):
    r, fp = runner(tmp_path)
    r.pih3_missing = lambda: []
    have = {"loras": [CG.PIH3["adapters"][4]], "upscale_models": []}
    fp.get_filename_list = lambda kind: have.get(kind, [])
    assert "pih3_1080" not in r.clip_profiles()
    have["upscale_models"].append(CG.HD_MODEL)
    profile = r.clip_profiles()["pih3_1080"]
    g, _, _ = graph(tmp_path, "preview")
    CG.for_job(g, profile)
    assert g["15"]["class_type"] == "DWD Decode"
    assert g["28"]["inputs"] == dict(images=["15", 0], model_name=CG.HD_MODEL, width=1080, height=1920)
    assert g["17"]["inputs"]["images"] == ["28", 0]
    assert g["17"]["inputs"]["audio"] == ["16", 0]
    assert g["12"]["inputs"]["steps"] == 4


@pytest.mark.parametrize("attention,source",[("spark","26"),("dense","25")])
def test_installed_pi_attention_fallback(tmp_path,monkeypatch,attention,source):
    monkeypatch.setenv("ADS_H3_ATTENTION",attention)
    graph_data,_,_=graph(tmp_path,"preview")
    CG.for_job(graph_data,CG.pih3_profile(cs_core.DEFAULT_SETTINGS["quality_profiles"]["draft"],4))
    assert ("26" in graph_data)==(attention=="spark")
    for i in ("12","13"):
        assert graph_data[i]["inputs"]["model"]==[source,0]
    assert graph_data["25"]["inputs"]["model"]==["5",0]
    assert graph_data["15"]["class_type"]=="DWD Decode"


def test_the_old_apps_clip_settings_the_studio_borrows_are_pinned(tmp_path):
    """The Studio's Preview and Final are the old app's `draft` and `final`, and its video model the old app's first.
    A changed default there changes every clip here: this fails first."""
    q = cs_core.DEFAULT_SETTINGS["quality_profiles"]
    assert q["draft"] == {"width": 544, "height": 960, "steps": 4, "lora_strength": 1.0, "sampler": "res_multistep", "scheduler": "simple"}
    assert q["final"] == {"width": 768, "height": 1344, "steps": 20, "lora_strength": 0.0, "sampler": "euler", "scheduler": "beta"}
    m = cs_core.DEFAULT_SETTINGS["models"][0]
    assert (m["id"], m["backend"], m["fps"], m["frame_grid"]) == ("h3_local_fl2va", "comfyui", 24, [17, 5])
    assert m["comfy"] == {"unet": "minimax_h3_fl2va_pruned_int8_convrot.safetensors", "lora": "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
                          "clip": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "clip_type": "minimax", "video_vae": "minimax_h3_video_vae_fp16.safetensors",
                          "audio_vae": "minimax_h3_audio_vae_fp32.safetensors", "vae_tile": [512, 64, 16, 8]}
    r, _ = runner(tmp_path)
    p = r.clip_profiles()
    assert list(p) == ["preview", "final", "preview_x2", "two_stage"]
    strip = lambda d: {k: v for k, v in d.items() if k not in ("label", "upscale", "two_stage")}
    assert strip(p["preview"]) == q["draft"] and strip(p["final"]) == q["final"] and strip(p["preview_x2"]) == q["draft"]
    assert {k: p["preview_x2"]["upscale"][k] for k in ("model", "width", "height")} == {"model": UPSCALER, "width": 1088, "height": 1920}
    assert strip(p["two_stage"]) == {"width": 768, "height": 1344, "steps": 3, "lora_strength": 1.0, "sampler": "euler", "scheduler": "simple"}
    assert {k: p["two_stage"]["two_stage"][k] for k in ("model", "width", "height", "first_steps", "of_steps")} == {"model": UPSCALER, "width": 384, "height": 672, "first_steps": 4, "of_steps": 8}
    assert all(v["label"] for v in p.values())
    assert list(runner(tmp_path, upscaler=False)[0].clip_profiles()) == ["preview", "final"]  # the two tests are offered only while the upscaler's file is there


def test_the_first_frame_graph_is_the_old_apps_own_node_for_node():
    """The numbers every change in clipgraph.py is written against."""
    g = first_frame_graph(cs_core.DEFAULT_SETTINGS["quality_profiles"]["final"])
    assert {k: n["class_type"] for k, n in g.items()} == {
        "1": "CSLoadImagePath", "4": "UNETLoader", "5": "LoraLoaderModelOnly", "6": "CLIPLoader", "7": "VAELoader", "8": "VAELoader", "9": "MiniMaxH3ImageToVideo",
        "10": "RandomNoise", "11": "KSamplerSelect", "12": "BasicScheduler", "13": "BasicGuider", "14": "SamplerCustomAdvanced", "15": "VAEDecodeTiled",
        "16": "VAEDecodeAudio", "17": "CreateVideo", "18": "SaveVideo"}
    assert g["7"]["inputs"] == {"vae_name": "minimax_h3_video_vae_fp16.safetensors"} and g["8"]["inputs"] == {"vae_name": "minimax_h3_audio_vae_fp32.safetensors"}
    assert g["9"]["inputs"] == {"clip": ["6", 0], "vae": ["7", 0], "prompt": "a boat", "width": 768, "height": 1344, "length": 141, "first_frame": ["1", 0]}
    assert g["13"]["inputs"] == {"model": ["5", 0], "conditioning": ["9", 0]}
    assert g["14"]["inputs"] == {"noise": ["10", 0], "guider": ["13", 0], "sampler": ["11", 0], "sigmas": ["12", 0], "latent_image": ["9", 1]}
    assert g["15"]["inputs"] == {"samples": ["14", 0], "vae": ["7", 0], "tile_size": 512, "overlap": 64, "temporal_size": 16, "temporal_overlap": 8}
    assert g["16"]["inputs"] == {"samples": ["14", 0], "vae": ["8", 0]}
    assert g["17"]["inputs"] == {"images": ["15", 0], "audio": ["16", 0], "fps": 24.0}
    assert g["18"]["inputs"] == {"video": ["17", 0], "filename_prefix": "ai_director_studio/boat/clips/S01", "format": "mp4", "format.codec": "h264"}


# ---------------------------------------------------------------- the six graphs, link by link
def test_every_link_points_at_a_node_that_is_in_the_graph(built):
    kind, g, _, _ = built
    for reader, name, src, out in CG.links(g):
        assert src in g, f"{kind}: node {reader} ({g[reader]['class_type']}) reads `{name}` from node {src}, which is not in the graph"
        assert out >= 0
    assert CG.links(g), kind


def test_one_video_is_saved_and_no_latent(built):
    """ComfyUI's SaveLatent cannot store H3's paired latent: it failed the first real clip after the sampler had finished."""
    kind, g, _, job = built
    kinds = [n["class_type"] for n in g.values()]
    assert kinds.count("SaveVideo") == 1 and "SaveLatent" not in kinds and "MiniMaxH3SigmaShift" not in kinds, kind
    assert _reads(g, "18", "video") == ["17", 0] and _reads(g, "17", "images") == ["15", 0] and _reads(g, "17", "audio") == ["16", 0]
    slug = RUNS.out_slug("The Paper Boat")
    assert _reads(g, "18", "filename_prefix") == f"ai_director_studio/{slug}/clips/S02_{job['quality']}_s7"
    # the sampler is the old app's, with this clip's seed, length, size and wording
    assert _reads(g, "10", "noise_seed") == 7 and _reads(g, "9", "length") == 141 and _reads(g, "9", "prompt") == "Mira folds a paper boat."
    assert (_reads(g, "9", "width"), _reads(g, "9", "height")) == (job["profile"]["width"], job["profile"]["height"])


def test_the_picture_is_decoded_from_the_right_latent_and_the_sound_from_the_sampler(built):
    kind, g, _, _ = built
    if kind == "preview_x2":  # the enlarged latent, at twice Preview's size; the upscaler reads the sampler
        assert _reads(g, "15", "samples") == ["24", 0]
        assert g["24"] == {"class_type": "MiniMaxH3LatentUpscaleWithModel", "inputs": {"model": ["23", 0], "samples": ["14", 0], "width": 1088, "height": 1920}}
        assert g["23"] == {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": UPSCALER}}
    else:
        assert _reads(g, "15", "samples") == ["14", 0], kind
        assert ("23" in g, "24" in g) == (False, False)
    assert _reads(g, "16", "samples") == ["14", 0] and _reads(g, "16", "vae") == ["8", 0] and _reads(g, "15", "vae") == ["7", 0], kind  # sound: always the sampler's own latent
    assert g["14"]["class_type"] == "SamplerCustomAdvanced" and _reads(g, "14", "guider") == ["13", 0]
    if kind == "two_stage":  # the last sampler starts from the latent the first one's clean estimate was enlarged to
        assert _reads(g, "14", "latent_image") == ["36", 0] and _reads(g, "36", "samples") == ["34", 1] and _reads(g, "34", "latent_image") == ["31", 1]
        assert (_reads(g, "31", "width"), _reads(g, "31", "height"), _reads(g, "36", "width"), _reads(g, "36", "height")) == (384, 672, 768, 1344)
        assert _reads(g, "31", "first_frame") == ["1", 0] and _reads(g, "13", "model") == ["30", 0] and _reads(g, "32", "model") == ["30", 0]
    else:
        assert _reads(g, "14", "latent_image") == ["9", 1], kind
        assert not any(k in g for k in ("30", "31", "32", "33", "34", "35", "36", "37")), kind


def test_a_clip_from_a_still_starts_on_the_still(built, tmp_path):
    kind, g, _, _ = built
    if kind.startswith("carry"):
        return
    assert g["1"] == {"class_type": "CSLoadImagePath", "inputs": {"path": os.path.normpath(os.path.join(str(tmp_path), "project", "media", "stills", "S02_v1.png"))}}
    assert _reads(g, "9", "first_frame") == ["1", 0] and _reads(g, "13", "conditioning") == ["9", 0]
    assert not any(k in g for k in ("20", "21", "22")) and "last_frame" not in g["9"]["inputs"]


def test_a_carried_clip_has_no_first_frame_and_its_guider_reads_the_guide(built, tmp_path):
    kind, g, fp, job = built
    if not kind.startswith("carry"):
        return
    assert "1" not in g and "first_frame" not in g["9"]["inputs"] and "last_frame" not in g["9"]["inputs"]
    assert not [l for l in CG.links(g) if l[2] == "1"]  # nothing reads the picture loader that is gone
    assert not any(n["class_type"] == "CSLoadImagePath" for n in g.values())
    rel = f"ai_director_studio/{RUNS.out_slug('The Paper Boat')}/tails/tail_S01_t1_{job['carry']['frames']}.mp4"
    assert g["20"] == {"class_type": "LoadVideo", "inputs": {"file": rel}} and g["21"] == {"class_type": "GetVideoComponents", "inputs": {"video": ["20", 0]}}
    # the runner copied the carried frames to where Load Video reads them: inside the (stand-in) input folder, nowhere else
    copied = os.path.join(fp.get_input_directory(), rel.replace("/", os.sep))
    assert open(copied, "rb").read() == b"carried frames" and not os.path.exists(fp.get_output_directory())
    guide = g["22"]["inputs"]
    assert g["22"]["class_type"] == "MiniMaxH3AddGuide" and _reads(g, "13", "conditioning") == ["22", 0] and _reads(g, "13", "model") == ["5", 0]
    assert _reads(g, "14", "latent_image") == ["9", 1]  # Add Guide gives back the conditioning only: the sampler keeps node 9's latent
    want = {"positive": ["9", 0], "latent": ["9", 1], "frame_idx": 0, "vae": ["7", 0], "image": ["21", 0]}
    if job["carry"]["sound"]:  # the carried frames' own sound, and the sound VAE to read it with
        want.update(audio_vae=["8", 0], audio=["21", 1])
    assert guide == want, kind
    assert ("audio" in guide, "audio_vae" in guide) == (job["carry"]["sound"], job["carry"]["sound"])
    assert list(g)[-3:] == ["20", "21", "22"]


def test_the_changes_are_pure_functions_and_the_runner_makes_none_of_its_own():
    """enlarge and carry on the real graph, by hand; and the runner's _clip_graph only calls them."""
    q = cs_core.DEFAULT_SETTINGS["quality_profiles"]
    base = first_frame_graph(q["draft"])
    g = CG.enlarge(copy.deepcopy(base), {"model": "up.safetensors", "width": "1088", "height": 1920.0})
    assert g["24"]["inputs"] == {"model": ["23", 0], "samples": ["14", 0], "width": 1088, "height": 1920} and g["15"]["inputs"]["samples"] == ["24", 0]
    assert {k: v for k, v in g.items() if k not in ("15", "23", "24")} == {k: v for k, v in base.items() if k != "15"}  # nothing else moved
    assert dict(g["15"]["inputs"], samples=["14", 0]) == base["15"]["inputs"]
    c = CG.carry(copy.deepcopy(base), "ai_director_studio/boat/tails/t.mp4", sound=False)
    assert "audio" not in c["22"]["inputs"] and c["22"]["inputs"]["image"] == ["21", 0] and c["20"]["inputs"] == {"file": "ai_director_studio/boat/tails/t.mp4"}
    changed = {"1", "9", "13", "20", "21", "22"}
    assert {k: v for k, v in c.items() if k not in changed} == {k: v for k, v in base.items() if k not in changed}
    assert CG.for_job(copy.deepcopy(base), q["draft"]) == base and CG.for_job(copy.deepcopy(base), None) == base  # a plain clip: the old app's graph, untouched
    with pytest.raises(ValueError, match="not the first-frame clip graph"):
        CG.enlarge({"9": base["9"]}, {"model": "up", "width": 1, "height": 1})
    with pytest.raises(ValueError, match="not the first-frame clip graph"):
        CG.carry({"9": base["9"]}, "t.mp4")
    # in the runner: no node is written, re-pointed or taken out there; it builds the old app's graph, copies the file, and hands over
    src = _functions("ads/comfy_runner.py", ["_clip_graph"], inside="ComfyRunner")["_clip_graph"]
    fn = ast.parse(src).body[0]
    touched = [ast.unparse(n) for n in ast.walk(fn) if (isinstance(n, (ast.Assign, ast.AugAssign, ast.Delete)) and any(isinstance(t, ast.Subscript) for t in (n.targets if hasattr(n, "targets") else [n.target])))]
    assert touched == [], touched
    assert '"class_type"' not in src and "CG.for_job(" in src
    called = {ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call)}
    assert not {c for c in called if "_post" in c or "_validate" in c or "queue" in c.lower()}, called  # building a graph never queues it


def test_a_carried_clip_is_never_enlarged_or_made_in_two_stages(tmp_path):
    """Both are true: the run card refuses them (shotruns.clip_dry_run; tested with the stand-in runner in
    test_ads_fixes.py), and the graph code refuses them for whoever comes another way. A two-stage graph's first stage is
    a copy of node 9 with its first frame: carried, it would read a picture loader that is no longer there."""
    r, _ = runner(tmp_path)
    p = r.clip_profiles()
    for quality in ("preview_x2", "two_stage"):
        g = CG.for_job(first_frame_graph(p[quality]), p[quality])
        with pytest.raises(ValueError, match="cannot be enlarged or made in two stages"):
            CG.carry(copy.deepcopy(g), "ai_director_studio/boat/tails/t.mp4", sound=True)
        with pytest.raises(ValueError, match="cannot be enlarged or made in two stages"):
            CG.for_job(first_frame_graph(p[quality]), p[quality], video_rel="ai_director_studio/boat/tails/t.mp4")
        tail = tmp_path / "t.mp4"
        tail.write_bytes(b"x")
        job = {"target": {"kind": "clip", "id": "S02"}, "quality": quality, "seed": 1, "prompt": "x", "frames": 141, "profile": p[quality], "carry": {"sound": False}}
        with pytest.raises(ValueError, match="cannot be enlarged or made in two stages"):
            r._clip_graph("boat", job, None, tail=str(tail))
    from ads import shotruns as SR
    said = _source("ads/shotruns.py")
    assert "cannot be upscaled this way yet" in said and "cannot be made in two stages yet" in said and callable(SR.clip_dry_run)


# ---------------------------------------------------------------- against ComfyUI's own node definitions, read as text
def _dotted(node):
    try:
        return ast.unparse(node)
    except Exception:
        return ""


def _kind(dotted):
    """io.Latent.Input -> LATENT; ("LATENT",) -> LATENT. '' when it is not a plain socket type."""
    m = re.fullmatch(r"(?:io|IO)\.([A-Za-z0-9]+)\.(?:Input|Output)", dotted)
    return m.group(1).upper() if m else ""


def _helper_inputs(tree, name):
    """The inputs a module-level helper builds (SaveVideo's codec input is made by one)."""
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)
    ret = [n.value for n in ast.walk(fn) if isinstance(n, ast.Return) and isinstance(n.value, ast.Call)] if fn else []
    return [r.args[0].value for r in ret if r.args and isinstance(r.args[0], ast.Constant) and isinstance(r.args[0].value, str)]


def _new_style(tree, cls):
    """A node written with io.Schema: {id, inputs: {name: {optional, kind}}, outputs: [kind] or None, dynamic: {a.b names}}."""
    for call in [n for n in ast.walk(cls) if isinstance(n, ast.Call) and _dotted(n.func).endswith(".Schema")]:
        kw = {k.arg: k.value for k in call.keywords}
        if not (isinstance(kw.get("node_id"), ast.Constant) and isinstance(kw.get("inputs"), ast.List)):
            continue
        inputs, dynamic = {}, set()
        for e in kw["inputs"].elts:
            if not isinstance(e, ast.Call):
                return None  # built some other way: not read
            ek = {k.arg: k.value for k in e.keywords}
            optional = isinstance(ek.get("optional"), ast.Constant) and bool(ek["optional"].value)
            fn = _dotted(e.func)
            if e.args and isinstance(e.args[0], ast.Constant) and isinstance(e.args[0].value, str):
                name = e.args[0].value
                inputs[name] = {"optional": optional, "kind": _kind(fn)}
                if "DynamicCombo" in fn:  # the choice brings inputs of its own, named choice.name
                    for sub in ast.walk(e):
                        if isinstance(sub, ast.Call) and sub is not e:
                            if _dotted(sub.func).endswith(".Input") and sub.args and isinstance(sub.args[0], ast.Constant):
                                dynamic.add(f"{name}.{sub.args[0].value}")
                            elif isinstance(sub.func, ast.Name):
                                dynamic.update(f"{name}.{x}" for x in _helper_inputs(tree, sub.func.id))
            elif isinstance(e.func, ast.Name):
                for x in _helper_inputs(tree, e.func.id):
                    inputs[x] = {"optional": optional, "kind": ""}
            else:
                return None
        outs = [_kind(_dotted(o.func)) if isinstance(o, ast.Call) else "" for o in kw["outputs"].elts] if isinstance(kw.get("outputs"), ast.List) else None
        return {"id": kw["node_id"].value, "inputs": inputs, "outputs": outs, "dynamic": dynamic}
    return None


def _old_style(cls):
    """A node written with INPUT_TYPES and RETURN_TYPES."""
    fn = next((n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "INPUT_TYPES"), None)
    rt = next((n.value for n in cls.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "RETURN_TYPES" for t in n.targets)), None)
    if not fn or not isinstance(rt, ast.Tuple):
        return None
    inputs = {}
    for d in [n for n in ast.walk(fn) if isinstance(n, ast.Dict)]:
        for k, v in zip(d.keys, d.values):
            if isinstance(k, ast.Constant) and k.value in ("required", "optional") and isinstance(v, ast.Dict):
                for name, spec in zip(v.keys, v.values):
                    if not isinstance(name, ast.Constant):
                        return None
                    first = spec.elts[0] if isinstance(spec, ast.Tuple) and spec.elts else None
                    inputs[name.value] = {"optional": k.value == "optional", "kind": first.value.replace("_", "") if isinstance(first, ast.Constant) and isinstance(first.value, str) else ""}
    return {"inputs": inputs, "outputs": [e.value.replace("_", "") if isinstance(e, ast.Constant) and isinstance(e.value, str) else "" for e in rt.elts], "dynamic": set()}


def node_definitions(wanted):
    """{class_type: its definition} for the node classes named, from ComfyUI's nodes.py and comfy_extras, and this pack's
    own nodes.py. The files are read and parsed as text: nothing is imported."""
    found = {}
    files = [os.path.join(ROOT, "nodes.py"), os.path.join(COMFY, "nodes.py")] + sorted(glob.glob(os.path.join(COMFY, "comfy_extras", "*.py")))
    for path in files:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if not any(w in text for w in wanted):
            continue
        tree = ast.parse(text)
        names = {}  # class name -> the id it is registered under (the old way: NODE_CLASS_MAPPINGS)
        for n in tree.body:
            if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "NODE_CLASS_MAPPINGS" for t in n.targets) and isinstance(n.value, ast.Dict):
                names.update({v.id: k.value for k, v in zip(n.value.keys, n.value.values) if isinstance(k, ast.Constant) and isinstance(v, ast.Name)})
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
            d = _new_style(tree, cls)
            if d and d["id"] in wanted:
                found.setdefault(d.pop("id"), d)
            elif cls.name in names and names[cls.name] in wanted:
                d = _old_style(cls)
                if d:
                    found.setdefault(names[cls.name], d)
    return found


def test_the_graphs_use_node_classes_inputs_and_outputs_comfyui_has(tmp_path):
    """Read against the ComfyUI on this computer (its source, as text). A renamed node, a renamed or missing input, or
    an output number a node does not have is found here, not three minutes into a clip."""
    if not os.path.isfile(os.path.join(COMFY, "comfy_extras", "nodes_minimax_h3.py")):
        pytest.skip("ComfyUI's source is not on this computer")
    graphs = {kind: graph(tmp_path / kind, kind)[0] for kind in sorted(KINDS)}
    used = {n["class_type"] for g in graphs.values() for n in g.values()}
    assert used == {"CSLoadImagePath", "UNETLoader", "LoraLoaderModelOnly", "CLIPLoader", "VAELoader", "MiniMaxH3ImageToVideo", "RandomNoise", "KSamplerSelect", "BasicScheduler",
                    "BasicGuider", "SamplerCustomAdvanced", "VAEDecodeTiled", "VAEDecodeAudio", "CreateVideo", "SaveVideo", "LatentUpscaleModelLoader",
                    "MiniMaxH3LatentUpscaleWithModel", "ModelAttentionBackend", "SplitSigmas", "ManualSigmas", "LoadVideo", "GetVideoComponents", "MiniMaxH3AddGuide"}
    defs = node_definitions(used)
    assert sorted(set(used) - set(defs)) == [], "ComfyUI no longer has these node classes (or they are written in a way this test cannot read)"
    checked = 0
    for kind, g in graphs.items():
        for k, n in g.items():
            d = defs[n["class_type"]]
            where = f"{kind}: node {k} ({n['class_type']})"
            unknown = [i for i in n["inputs"] if i not in d["inputs"] and i not in d["dynamic"]]
            assert unknown == [], f"{where} is given inputs the node does not have: {unknown}"
            missing = [i for i, spec in d["inputs"].items() if not spec["optional"] and i not in n["inputs"]]
            assert missing == [], f"{where} is not given inputs the node needs: {missing}"
        for reader, name, src, out in CG.links(g):
            outs = defs[g[src]["class_type"]]["outputs"]
            assert outs is not None and out < len(outs), f"{kind}: node {reader} reads output {out} of node {src} ({g[src]['class_type']}), which has {len(outs or [])}"
            want, got = defs[g[reader]["class_type"]]["inputs"][name]["kind"], outs[out]
            if want and got:  # both plain socket types: a latent goes into a latent, a sound into a sound
                assert want == got, f"{kind}: node {reader} `{name}` takes {want} and is given {got} (output {out} of node {src})"
                checked += 1
    assert checked > 60
    # the facts the carried join and the two stages stand on, in ComfyUI's own words
    assert defs["MiniMaxH3AddGuide"]["outputs"] == ["CONDITIONING"]  # the guide gives back the conditioning only
    assert defs["MiniMaxH3ImageToVideo"]["outputs"] == ["CONDITIONING", "LATENT"] and defs["MiniMaxH3ImageToVideo"]["inputs"]["first_frame"]["optional"]
    assert defs["GetVideoComponents"]["outputs"][:2] == ["IMAGE", "AUDIO"] and defs["SamplerCustomAdvanced"]["outputs"] == ["LATENT", "LATENT"]
    assert all(defs["MiniMaxH3AddGuide"]["inputs"][i]["optional"] for i in ("vae", "audio_vae", "image", "audio"))
