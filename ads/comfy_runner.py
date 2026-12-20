"""The runner that makes pictures with the local image engines through ComfyUI (see runs.py for the interface).

It reuses the old app's proven parts unchanged: the engine registry with its licence badges (non-commercial and
territory-excluded engines stay off), the graph builders, ComfyUI's own validation, and the shared GPU lane
(MiniMax H3 always goes first). start() is only ever called by runs.start() after the typed confirm.
"""
import os
import shutil
import time

import folder_paths

from .. import cs_core as core
from .. import cs_image as IM
from .. import cs_image_server as IMS
from .. import cs_server as S
from . import authorize as AU
from . import clipgraph as CG
from . import ltx_graph as LG
from . import reference3d
from . import ideogram as ID
from . import recipes as RC
from . import runs as RUNS


def _inside(path):
    """A work file as a ComfyUI path token ({user}/..., {input}/..., {output}/...). A file outside ComfyUI's folders is refused:
    the graph's loaders would not read it."""
    tok = S._to_token(os.path.abspath(path))
    if not tok.startswith("{"):
        raise PermissionError("A picture this run needs is outside ComfyUI's folders, so the engine cannot read it. Nothing was started.")
    return tok


class ComfyRunner:
    confirm = IM.CONFIRM

    ENGINES_S = 3.0  # the engine list is read from disk (every engine file, every model path); a run card asks for it often

    def __init__(self, authorizations_path):
        self.auth_path = authorizations_path  # the owner's own statements for engines that are off by licence
        self._engines = None  # (when it was read, the authorizations file's time then, the list)

    def engines(self):
        try:
            auth_at = os.path.getmtime(self.auth_path)
        except (OSError, TypeError):
            auth_at = None
        now = time.monotonic()
        if self._engines and now - self._engines[0] < self.ENGINES_S and self._engines[1] == auth_at:
            return [dict(e) for e in self._engines[2]]  # a new authorization is seen at once; a new model file within three seconds
        out = []
        auth = dict(AU.as_project(self.auth_path), _studio=True)
        up = None  # the Ideogram ComfyUI is asked once per list, and only when an engine of that kind is in it
        for e in IM.registry():
            ok, why = IM.usable(e, auth, folder_paths.models_dir)
            if ok and e.get("remote"):
                up = up or ID.Remote().up()
                ok, why = up
            out.append({"id": e["id"], "label": e["label"], "steps": e.get("steps", []), "family": e.get("family"), "max_refs": e.get("max_refs", 1),
                        "usable": ok, "why": why, "licence": (e.get("licence") or {}).get("licence_id"), "badge": IM.badge(e),
                        "est_s": e.get("est_s"), "vram_gb": e.get("vram_gb"), "gpu_note": e.get("gpu_note", ""),
                        "defaults": {k: v for k, v in (e.get("defaults") or {}).items() if k in ("strength", "start", "end")}})
        self._engines = (now, auth_at, out)
        return [dict(e) for e in out]

    def _remote_graph(self, e, name, job, images, upload):
        """Ideogram: the pictures go to the other ComfyUI's input folder (`upload(bytes) -> name`), then its graph is built.
        A job with no picture gets a blank canvas of the job's size as image 1. Returns (graph, prefix)."""
        prefix = S._safe_prefix(f"ai_director_studio/{RUNS.out_slug(name)}/library/{RUNS.out_slug(job['target']['id'])}_{job['recipe']}_s{job['seed']}")
        if len(images) > int(e.get("max_refs", 3)):
            raise ValueError(f"{e['label']} takes {e.get('max_refs', 3)} pictures at most; this job has {len(images)}")
        names = [upload(ID.reference_bytes(path, secondary=idx > 0 and (job.get("compose_frame") or job.get("revision"))))
                 for idx, path in enumerate(images)]
        steps = int((e.get("defaults") or {}).get("steps") or ID.STEPS)
        revision=job.get("revision")
        if isinstance(revision,dict) and revision.get("portrait_crop") is not None:
            from . import precision_direction
            return precision_direction.graph(names[0],prefix,job["width"],job["height"],revision["portrait_crop"]),prefix
        compose = bool(names and job.get("compose_frame"))
        text, magic = ID.job_text(job, len(names))
        return ID.graph(text, names, job["seed"], prefix, steps=steps, width=job["width"], height=job["height"], magic=magic,
                        snapback=not compose and job.get("snapback") is not False), prefix

    def _graph(self, name, job, images):
        e = IM.get(job["engine"])
        ok, why = IM.usable(e, dict(AU.as_project(self.auth_path), _studio=True), folder_paths.models_dir)
        if not ok:
            raise PermissionError(f"{e['label']}: {why}")
        op = {"prompt": job["prompt"], "images": [S._to_token(os.path.abspath(i)) for i in images], "mask": None, "seed": int(job["seed"]),
              "width": int(job["width"]), "height": int(job["height"]),
              "prefix": S._safe_prefix(f"ai_director_studio/{RUNS.out_slug(name)}/library/{RUNS.out_slug(job['target']['id'])}_{job['recipe']}_s{job['seed']}")}
        if job.get("control"):  # Draw the layout: the place's lines, blanked where each person stands (shotruns._layout_job)
            c, d = job["control"], e.get("defaults") or {}
            op["control"] = {"kind": c.get("kind") or "canny", "image": _inside(c.get("image")), "blank": _inside(c["blank"]) if c.get("blank") else None,
                             **{k: float(c[k] if c.get(k) is not None else d[k]) for k in ("strength", "start", "end") if c.get(k) is not None or k in d}}
        if job.get("set"):  # a turn of the camera: the set's views as meshes, the turned camera, then the engine, in one graph
            from . import placeset as ST
            d = e.get("defaults") or {}
            return ST.graph(IM.G, e["comfy"], dict(op, views=op["images"], yaws=job["set"]["yaws"], yaw=job["set"]["yaw"], steps=d.get("steps"), cfg=d.get("cfg")))
        return IM.build(e, op)

    async def check(self, name, job, images):
        """Ask ComfyUI whether it accepts this run's graph. Builds and validates only: nothing is queued, no model loads."""
        e = IM.get(job["engine"])
        if e.get("remote"):  # Ideogram: its ComfyUI answers and has every node; nothing is uploaded, nothing is queued
            ok, why = ID.Remote().up()
            if not ok:
                return {"valid": False, "error": why}
            graph, _ = self._remote_graph(e, name, job, images, lambda data: "check.png")
            issues = ID.Remote().missing_nodes(graph)
            return {"valid": not issues, "error": " · ".join(issues)}
        v = await S._validate(self._graph(name, job, images))
        return {"valid": bool(v["valid"]), "error": "" if v["valid"] else str(v.get("error") or v.get("node_errors"))[:600]}

    IDEOGRAM_ID = "ideogram:"  # a run made by the Ideogram ComfyUI has this in front of its prompt id

    async def _start_remote(self, e, name, job, images):
        msg = IMS._guard(True)
        if msg:
            raise RuntimeError(msg)
        r = ID.Remote()
        ok, why = r.up()
        if not ok:
            raise RuntimeError(why)
        if r.busy():
            raise RuntimeError("The Ideogram ComfyUI is busy with another run. Try again when it has finished.")
        g, _ = self._remote_graph(e, name, job, images, r.upload)
        issues = r.missing_nodes(g)
        if issues:
            raise RuntimeError(" · ".join(issues))
        return self.IDEOGRAM_ID + r.queue(g)  # one request; the lane is not held: the guard above refused a held GPU and start_clip refuses while this runs

    async def start(self, name, job, images):
        e = IM.get(job["engine"])
        if e.get("remote"):
            ok, why = IM.usable(e, dict(AU.as_project(self.auth_path), _studio=True), folder_paths.models_dir)
            if not ok:
                raise PermissionError(f"{e['label']}: {why}")
            return await self._start_remote(e, name, job, images)
        g = self._graph(name, job, images)
        msg = IMS._guard(True)
        if msg:
            raise RuntimeError(msg)
        v = await S._validate(g)
        if not v["valid"]:
            raise RuntimeError("ComfyUI did not accept the graph: " + str(v)[:800])
        return await S._post_gpu(g, "ai-director-studio", "image", f"AI Director Studio: {job['target']['id']} ({job['recipe']})")

    # ---- what ComfyUI says about a run (the reading is in runs.py: host_state, host_error, host_seconds)
    def _where(self, prompt_id):
        """("pending", None) while it waits or runs, ("history", entry) once it has ended, ("lost", None) when ComfyUI does
        not know it. Its queue and history live in memory: a restart, or a prompt taken out of the queue, leaves neither."""
        if str(prompt_id).startswith(self.IDEOGRAM_ID):
            return ID.Remote().where(str(prompt_id)[len(self.IDEOGRAM_ID):])
        return RUNS.host_state(S.PromptServer.instance.prompt_queue, prompt_id)

    def status(self, prompt_id):
        where, item = self._where(prompt_id)
        if where != "history":
            return where, [], None
        if str(prompt_id).startswith(self.IDEOGRAM_ID):  # the finished pictures are downloaded once, here, into this ComfyUI's output folder
            if ((item.get("status") or {}).get("status_str")) == "error":
                return "error", [], None
            try:
                files = ID.Remote().fetch(item, os.path.join(folder_paths.get_output_directory(), "ai_director_studio", "_ideogram", str(prompt_id)[len(self.IDEOGRAM_ID):]))
            except ID.IdeogramError:
                return "pending", [], None  # the Ideogram ComfyUI is not answering for now; the next look tries again
            return ("done" if files else "error"), files, None
        st, files = IMS._history_images(prompt_id)  # the old app's own reading of a finished prompt, unchanged
        # an ended run is in the history for good: one that brought no picture will not bring one later
        return ("error" if st == "pending" else st), files, None

    def error(self, prompt_id):
        """Why a run failed, as ComfyUI wrote it down: {type, node, message}, {interrupted: True}, or None."""
        where, item = self._where(prompt_id)
        return RUNS.host_error(item) if where == "history" else None

    def run_seconds(self, prompt_id):
        """How long the run itself took, by ComfyUI's own times; None when it does not say."""
        where, item = self._where(prompt_id)
        return RUNS.host_seconds(item) if where == "history" else None

    def memory(self):
        """What a run could have right now, in bytes: {"vram_free", "vram_total", "ram_free"}, or None when it cannot be
        told. It reads numbers and nothing else: no model is loaded, moved or freed, and nothing is queued.
        Free means free for a run: what no program holds, plus what ComfyUI holds itself (a model it has loaded is
        given up when a run needs the room). Counted the plain way, the card would read as full after every clip,
        with the clip's own model still on it. What is left out is what the other programs hold (ads/budget.py)."""
        try:
            import comfy.model_management as mm
            import psutil
            import torch
            dev = mm.get_torch_device()
            if getattr(dev, "type", "") == "cuda":
                free, total = torch.cuda.mem_get_info(dev)
                free += torch.cuda.memory_reserved(dev)
            else:
                free, total = mm.get_free_memory(dev), mm.get_total_memory(dev)
            ram = psutil.virtual_memory().available + psutil.Process().memory_info().rss
            return {"vram_free": int(min(free, total)), "vram_total": int(total), "ram_free": int(ram)}
        except Exception:
            return None

    def _production_busy(self):
        gate=self.rain_gate()
        return bool(gate["rendering"] or gate["lane"] or gate["h3_waiting"] or ID.Remote().resource_busy())

    def resource_snapshot(self,root):
        import comfy.model_management as mm
        import psutil
        import torch
        dev=mm.get_torch_device()
        if getattr(dev,"type","")!="cuda":
            raise ValueError("GPU memory unavailable")
        free,total=torch.cuda.mem_get_info(dev)
        battery=psutil.sensors_battery()
        return dict(vram=int(free),total=int(total),ram=int(psutil.virtual_memory().available),
                    disk=shutil.disk_usage(root).free,battery=bool(battery and not battery.power_plugged),
                    busy=self._production_busy())

    def release_idle_models(self):
        # ComfyUI's queue worker performs the unload between graphs on its own
        # thread. Never interrupt, cancel, or remove a queued prompt.
        from .. import gpu_lane as GL
        try:
            with GL.lane(S.PROJECT_DIR,"image",job="Studio cache cleanup",ttl_s=20):
                if self.rain_gate()["rendering"] or ID.Remote().resource_busy():
                    return False
                S.PromptServer.instance.prompt_queue.set_flag("free_memory",True)
                ID.Remote().release_idle_models()
                return True
        except GL.LaneBusy:
            return False

    def rain_gate(self):
        """What the Add rain button has to know, read and nothing else: is ComfyUI working or queued, and does anyone hold or
        wait for the GPU lane? An error here counts as busy (rainrun.host_busy)."""
        from .. import gpu_lane as GL
        running, pending = S.PromptServer.instance.prompt_queue.get_current_queue()[:2]
        st = GL.state(S.PROJECT_DIR)
        return {"rendering": bool(len(running) or len(pending)), "lane": st.get("holder") or ("h3" if st.get("h3_waiting") else ""),
                "token": st.get("token") or "", "h3_waiting": bool(st.get("h3_waiting"))}

    def lane_dir(self):
        """Where the shared GPU lane file lives: the rain vision step takes the lane there as owner "vision"."""
        return S.PROJECT_DIR

    # ---- clips: MiniMax H3, first frame = the shot's approved still; or Ref2VA from reference pictures (ref_profiles)
    clip_confirm = "QUEUE"

    # A community latent upscaler for H3 (LBH-123-AI, Apache-2.0 by its card; MiniMax has released none). Offered only when
    # its file is in models/latent_upscale_models. It runs inside the clip's graph, between the sampler and the decode.
    UPSCALER = "minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors"

    def standard_clip_missing(self):
        model = core.DEFAULT_SETTINGS["models"][0]["comfy"]
        return [model[key] for key, folder in (("video_vae", "vae"), ("lora", "loras"))
                if model[key] not in folder_paths.get_filename_list(folder)]

    def clip_profiles(self):
        q = core.DEFAULT_SETTINGS["quality_profiles"]
        out = LG.profiles(folder_paths)
        out.update(preview=dict(q["draft"], label="H3 · Preview"), final=dict(q["final"], label="H3 · Final"))
        if self.UPSCALER in folder_paths.get_filename_list("latent_upscale_models"):
            d = q["draft"]
            out["preview_x2"] = dict(d, label="Preview, enlarged 2x (a test): sampled as Preview, decoded at twice the size",
                                     upscale={"model": self.UPSCALER, "width": int(d["width"]) * 2, "height": int(d["height"]) * 2,
                                              "about": "a community latent upscaler for H3, Apache-2.0 by its card; not MiniMax's"})
            # The same upscaler used as its author uses it: in the middle of one sampling run (see clipgraph.py).
            out["two_stage"] = CG.two_stage_profile(q["final"], self.UPSCALER, about="a community latent upscaler for H3, Apache-2.0 by its card; not MiniMax's")
        out.update(self.pih3_profiles())
        return out

    def pih3_missing(self):
        """What pi-H3 still needs here, as words; [] when it can run. Reads ComfyUI's node list and model folders only."""
        miss = []
        try:
            import nodes as comfy_nodes
            miss += [f"the node {c}" for c in CG.PIH3["nodes"] if c not in comfy_nodes.NODE_CLASS_MAPPINGS
                     and (c!="MiniMaxH3SparkAttentionSM120" or CG.use_spark())]
        except Exception:
            miss.append("ComfyUI's node list")
        for folder, name in (("diffusion_models", CG.PIH3["unet"]), ("vae", CG.PIH3["video_vae"])):
            if name not in folder_paths.get_filename_list(folder):
                miss.append(f"{folder}/{name}")
        return miss

    def pih3_profiles(self):
        """pi-H3 qualities (clipgraph.PIH3): pih3_fast (2 steps) and pih3 (4 steps), each only when its adapter file and the nodes are here."""
        if self.pih3_missing():
            return {}
        d = core.DEFAULT_SETTINGS["quality_profiles"]["draft"]
        have = folder_paths.get_filename_list("loras")
        profiles = {k: CG.pih3_profile(d, n) for k, n in (("pih3_fast", 2), ("pih3", 4)) if CG.PIH3["adapters"][n] in have}
        if "pih3" in profiles and CG.HD_MODEL in folder_paths.get_filename_list("upscale_models"):
            profiles["pih3_1080"] = dict(profiles["pih3"], label="pi-H3 · 4 steps + automatic 1080p",
                                         hd={"model": CG.HD_MODEL, "width": 1080, "height": 1920})
        return profiles

    def ref_profiles(self):
        """The qualities of a clip from reference pictures (clipgraph.ref_profiles), offered when the Ref2VA model is on disk."""
        if CG.REF_MODEL["unet"] not in folder_paths.get_filename_list("diffusion_models"):
            return {}
        q = core.DEFAULT_SETTINGS["quality_profiles"]
        out = CG.ref_profiles(q["draft"], q["final"])
        if CG.REF_MODEL["lora"] not in folder_paths.get_filename_list("loras"):
            out.pop("preview")  # Preview is the turbo LoRA's
        return out

    def _clip_graph(self, name, job, first_frame, tail=None, reference_path=None):
        model = core.DEFAULT_SETTINGS["models"][0]
        prefix = S._safe_prefix(f"ai_director_studio/{RUNS.out_slug(name)}/clips/{RUNS.out_slug(job['target']['id'])}_{job['quality']}_s{job['seed']}")
        if job["quality"] in (LG.DEFAULT, LG.HD):
            ref = job.get("reference_3d")
            source = reference3d.stage_input(folder_paths.get_input_directory(), ref, reference_path) if ref else None
            return LG.graph(job, S._to_token(os.path.abspath(first_frame)) if first_frame else None, prefix,
                            reference=source)
        if job.get("refs"):  # a clip from reference pictures (clipgraph.ref_graph): no first frame, no carried frames
            g = CG.ref_graph(model["comfy"], job["profile"], job["prompt"], job["frames"], job["seed"], [S._to_token(os.path.abspath(f)) for f in job["refs"]], prefix,
                             fps=model.get("fps", 24))
            if job.get("opening"):  # references, opening on the still: the still (Picture 1) is also pinned at frame 0
                CG.open_on_still(g)
            return CG.for_job(g, job.get("profile"), tail=job.get("tail_save"), tail_prefix=prefix + "_tail")
        end = S._to_token(os.path.abspath(job["end_path"])) if job.get("end_guide") else None
        g = S._h3_api({}, model, job["profile"], job["prompt"], job["frames"], job["seed"], S._to_token(os.path.abspath(tail or first_frame)), end, prefix)
        # No SaveLatent here. H3's latent is a pair (picture and sound), and ComfyUI's SaveLatent cannot store a pair: it
        # failed the first real clip on 2026-11-14 after the sampler had finished, so the clip was lost. Joins use the
        # clip's own frames, so nothing built needs the latent; an upscale from the latent would need its own saver.
        # Every change to that graph is in clipgraph.py, which needs no ComfyUI and so is tested against the old app's real
        # graph (tests/test_ads_w2_graph.py): the 2x enlarge, the two stages, and the carried join. Only the file copy is here.
        rel = None
        if tail:
            # A carried join: the frames of the clip before are copied into ComfyUI's input folder, where Load Video reads them.
            rel = f"ai_director_studio/{RUNS.out_slug(name)}/tails/{os.path.basename(tail)}"
            dst = os.path.join(folder_paths.get_input_directory(), rel.replace("/", os.sep))
            if not os.path.isfile(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(tail, dst)
        # the lossless tail (clipgraph.save_tail): the last frames that play, as PNG, for a clip carried on from this one later
        g=CG.for_job(g, job.get("profile"), video_rel=rel, sound=bool((job.get("carry") or {}).get("sound")), tail=job.get("tail_save"), tail_prefix=prefix + "_tail")
        if job.get("blender_guide") or job.get("blender_paths"):
            raise ValueError("H3 accepts motion cues only from 3D. Reopen this clip on its approved artwork.")
        return CG.time_ending(g,job["end_guide"]["frame"]) if end else g

    async def check_clip(self, name, job, first_frame, tail=None, reference_path=None):
        v = await S._validate(self._clip_graph(name, job, first_frame, tail, reference_path))
        valid = v["valid"] and not (job.get("segments") and v.get("node_errors"))
        return {"valid": bool(valid), "error": "" if valid else str(v.get("error") or v.get("node_errors"))[:600]}

    async def start_clip(self, name, job, first_frame, tail=None, reference_path=None):
        if ID.Remote().busy():  # the two ComfyUIs share one card: a clip waits for an Ideogram picture to end
            raise RuntimeError("The Ideogram ComfyUI is making a picture. Start the clip when it has finished: the two share the graphics card.")
        g = self._clip_graph(name, job, first_frame, tail, reference_path)
        v = await S._validate(g)
        if not v["valid"] or (job.get("segments") and v.get("node_errors")):
            raise RuntimeError("ComfyUI did not accept the graph: " + str(v)[:800])
        return await S._post_gpu(g, "ai-director-studio", "h3", f"AI Director Studio: clip {job['target']['id']} ({job['quality']})")

    # ---- one still picture from reference pictures: a six-panel character sheet (refsheet.py, clipgraph.still_graph)
    def _still_graph(self, name, job):
        model = core.DEFAULT_SETTINGS["models"][0]
        prefix = S._safe_prefix(f"ai_director_studio/{RUNS.out_slug(name)}/library/{RUNS.out_slug(job['target']['id'])}_{job['recipe']}_s{job['seed']}")
        return CG.still_graph(model["comfy"], job["profile"], job["prompt"], job["seed"], [S._to_token(os.path.abspath(f)) for f in job["refs"]], prefix)

    async def start_still(self, name, job):
        """Queue one still from reference pictures. Called only by refsheet.start, after the confirm word. It is the H3
        reference model, so it goes through the GPU lane as H3 does (owner "h3": it waits for a picture or a sound to end).
        Its PNG comes back through status(), as a Library picture's does."""
        g = self._still_graph(name, job)
        v = await S._validate(g)
        if not v["valid"]:
            raise RuntimeError("ComfyUI did not accept the graph: " + str(v)[:800])
        return await S._post_gpu(g, "ai-director-studio", "h3", f"AI Director Studio: character sheet {job['target']['id']} ({job['quality']})")

    def clip_status(self, prompt_id):
        where, item = self._where(prompt_id)
        if where != "history":
            return where, [], None, None  # pending, or lost
        st = item.get("status") or {}
        if st.get("status_str") == "error":
            return "error", [], None, None
        out_dir = folder_paths.get_output_directory()
        videos, tail, latent = [], [], None
        for out in (item.get("outputs") or {}).values():
            for it in (out.get("images") or []) + (out.get("videos") or []) + (out.get("gifs") or []):
                ext = os.path.splitext(it.get("filename", ""))[1].lower()
                # LoadVideo also publishes an input preview in prompt history.
                if ext in S.VID_EXT and it.get("type", "output") == "output":
                    videos.append(os.path.join(out_dir, it.get("subfolder", ""), it["filename"]))
                elif ext == ".png" and it.get("type", "output") == "output":  # the lossless tail (save_tail), in frame order
                    tail.append(os.path.join(out_dir, it.get("subfolder", ""), it["filename"]))
            for it in out.get("latents") or []:
                latent = os.path.join(out_dir, it.get("subfolder", ""), it["filename"])
        # the video comes first: the frames after it are the tail, which collect_clip keeps beside the take
        # LTX saves numbered parts from one timeline. History can return them out of order.
        parts = sorted(videos) if any("_part01_" in os.path.basename(f) for f in videos) else videos[:1]
        return ("done" if videos else "error"), (parts + sorted(tail) if videos else []), latent, None
