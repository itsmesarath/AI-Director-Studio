"""Stand-alone dev server for the AI Director Studio pages: the real /ads/api/* routes, no ComfyUI, no GPU.

  python tools/ads_dev/serve.py --root <projects folder> [--old <old projects folder>] [--input <ComfyUI input>] [--port 8195]

Open http://127.0.0.1:8195/ . Projects are read from and written to --root only (use a scratch folder).
"""
import argparse
import json
import os
import sys

from aiohttp import web

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

from ads import clipgraph as CG  # noqa: E402
from ads import providers as PV  # noqa: E402
from ads import vision_worker as VW  # noqa: E402
from ads import web_routes  # noqa: E402


def standin_chat(system, user, schema):
    """A stand-in for the local AI, for building the page: it writes nothing clever. It puts the style's name in front of the
    wording it was given, in the shape that was asked for, so the whole Refine, compare and Accept flow can be seen working."""
    import re
    if "strategy" in schema["properties"]:
        return {"strategy":"Test direction. Hold the reaction before changing the angle.",
                "shots":[dict(id=sid, purpose="Reveal the decision.", composition="Keep the subject clear of the doorway.",
                              camera="Hold a medium shot at eye level.", continuity="Match the preceding eyeline.",
                              appearance="Test comparison of wardrobe across samples.", correction="Check the trim before a retake.",
                              brief="Hold the frame as the subject pauses.", opening="The subject pauses in the doorway.")
                         for sid in json.loads(user)["target_ids"]]}
    if "scenes" in schema["properties"]:
        return standin_plan(user)
    m = re.search(r"STYLE PROFILE: ([^=\n.]+)", system)
    name = m.group(1).strip() if m else "chosen"
    if "PRESENT WORDS, part by part:\n" in user:  # Edit the shot's Direct the words (shotwords.request): each part given back, marked
        block = user.split("PRESENT WORDS, part by part:\n", 1)[1].split("\n\n", 1)[0].split("\n")
        parts = dict(l.split(": ", 1) for l in block if ": " in l and not l.startswith("  "))
        cut = lambda i: next(v for k, v in parts.items() if k.startswith(f"CUT {i + 1}"))
        item = schema["properties"]["shots"]["items"]["properties"]  # Claude's enforced format leaves the counts out: read from the request
        # Direct the shot asks for a camera: the stand-in moves the camera in the first cut only (one move for the clip)
        out = {"shots": [dict({"n": i + 1, "description": f"{cut(i).rstrip('.')}, said again by the dev server's stand-in.",
                               "look": "Soft light from one side; thin haze in the air (the dev server's stand-in)."},
                              **({"camera": "push in with small amplitude at slow speed, stopping on the subject" if i == 0 else "static"} if "camera" in item else {}))
                         for i in range(schema["properties"]["shots"].get("minItems") or int(re.search(r"The shot has (\d+) camera cut", user).group(1)))],
               "overall_soundscape": parts.get("SOUND") or "The quiet of the place.", "non_diegetic_music": parts.get("MUSIC") or "N/A"}
        if "opening" in schema["properties"]:
            out["opening"] = parts.get("HOW THE SHOT OPENS", "")
        return out
    if "PRESENT WORDING, part by part:\n" in user:  # a reference clip in plain paragraphs (prompter.request_plain): each free part, given back
        parts = dict(l.split(": ", 1) for l in user.split("PRESENT WORDING, part by part:\n", 1)[1].split("\n\n", 1)[0].split("\n") if ": " in l)
        out = {k: parts[label] for k, label in (("place", "PLACE"), ("light", "LIGHT"), ("opening", "HOW THE SHOT OPENS")) if k in schema["properties"]}
        out["shots"] = [{"n": i + 1, "description": (f"In the {name} look (stand-in wording from the dev server). " if i == 0 else "") + parts[f"CUT {i + 1}"]}
                        for i in range(schema["properties"]["shots"]["minItems"])]
        out.update(overall_soundscape=parts.get("SOUND") or "The quiet of the place.", non_diegetic_music=parts.get("MUSIC") or "N/A")
        return out
    if "shots" not in schema["properties"]:
        free = user.split("WORDING YOU MAY CHANGE:\n", 1)[1].split("\n\nWHAT THE DIRECTOR", 1)[0]
        return {"description": f"In the {name} look (stand-in wording from the dev server). {free}"}
    cuts = re.findall(r"^\d+\. (.*)$", user.split("PRESENT PROMPT, cut by cut:\n", 1)[1].split("\n\nPRESENT SOUND", 1)[0], re.M)
    out = {"shots": [{"n": i + 1, "description": (f"In the {name} look (stand-in wording from the dev server). " if i == 0 else "") + c} for i, c in enumerate(cuts)],
           "overall_soundscape": (re.search(r"PRESENT SOUND: (.*)", user) or [None, "The quiet of the place."])[1],
           "non_diegetic_music": (re.search(r"PRESENT MUSIC: (.*)", user) or [None, "N/A"])[1]}
    for k in ("subject_definitions", "summary", "retention_analysis"):
        if k in schema["properties"]:
            out[k] = f"Stand-in wording for {k.replace('_', ' ')}."
    return out


def standin_plan(user):
    """A stand-in for the AI's plan of a film: the rule planner's plan, put into the shape the AI answers in, with stand-in
    descriptions and one composed picture, so Plan with AI, Use this plan and Make all can be seen working."""
    from ads import project as PR
    from ads import story as ST
    text = user.split("THE SCRIPT:\n", 1)[1].rsplit("\n\nNow answer", 1)[0]
    plan = ST.propose(PR.new("standin"), text)
    # the answer's second shape (aiplan.SCHEMA): a place once, with each light it is seen in; a person and a thing in parts
    places, layouts, people, scenes = {}, {}, [], []
    for it in plan["items_new"]:
        if it["kind"] == "place":
            name, light = it["name"].split(",")[0], it["light"].lower()
            lay = layouts.setdefault(name, {
                "name": name, "measure_what": "the path", "measure_cm": 120,
                "what": f"Stand-in words for {name}: a wide, quiet place of grey stone and green grass.",
                "view": "Wide view at standing height, the whole place in frame",
                "near": "Short green grass over grey stone; on the left a flat grey rock, on the right a low brown bush.",
                "middle": "A pale earth path crosses the middle from left to right, with a knee-high grey stone wall behind it.",
                "far": "Far off, low blue hills under a wide open sky.",
                "lights": [], "chosen": ["the path across the middle (stand-in)"]})
            if light not in [x["light"] for x in lay["lights"]]:
                lay["lights"].append({"light": light, "here": f"Stand-in: the {light} light comes from the left and lies on the path; the wall's foot is in shade."})
            places[it["id"]] = {"name": name, "light": light}
        elif it["kind"] == "person":
            people.append({"name": it["name"], "sheet": "One figure, full body, standing, arms a little away from the body, facing the viewer", "size_cm": 165,
                           "body": f"Stand-in words for {it['name']}: an adult of middle height and slim build, with light brown skin.",
                           "face": "An oval face with dark brown eyes, a straight nose and a small mouth.", "hair": "Short black hair, combed back.",
                           "wears": ["a plain blue cotton tunic to the knee, with long sleeves", "grey cotton trousers to the ankle", "flat brown leather sandals"],
                           "mark": "A small round silver stud in the left ear.", "short": f"A slim figure with short black hair, in a plain blue cotton tunic (stand-in for {it['name']}).",
                           "chosen": ["blue tunic (stand-in)"], "voice": "a low, unhurried voice"})
    names = {i["id"]: i["name"] for i in plan["items_new"]}
    for sc in plan["scenes"]:
        pid = next(u["item"] for sh in sc["shots"] for u in sh["uses"] if u["role"] == "place") if sc["shots"] else None
        pl = places.get(pid) or {"name": sc["title"], "light": sc["light"].lower()}
        scenes.append({"title": sc["title"], "place": pl["name"], "light": pl["light"], "shots": [{
            "title": sh["title"], "people": [names[u["item"]] for u in sh["uses"] if u["role"] == "person"], "things": [], "first_frame": [], "picture": "",
            "cuts": [{"seconds": c["end"] - c["start"], "size": c["size"], "angle": "eye level", "camera": c["camera"], "subject": c["subject"], "action": c["action"]} for c in sh["cuts"]],
            "speaker": sh["lines"][0]["speaker"] if sh["lines"] else "", "lines": [l["text"] for l in sh["lines"]], "delivery": "", "narration": sh["narration"],
            "sound": sh["sound"] or "The quiet of the place.", "music": ""} for sh in sc["shots"]]})
    pictures = []
    # a composed picture is planned only for an opening two or more shots share (aiplan.RULES): the first two shots that show the first person open on it
    sharing = [sh for sc in scenes for sh in sc["shots"] if people and people[0]["name"] in sh["people"]][:2]
    if people and places and len(sharing) == 2:
        for sh in sharing:
            sh["picture"] = "in the opening place"
        first = next(iter(places.values()))
        pictures.append({"label": "in the opening place", "place": first["name"], "light": first["light"], "size": "WS", "angle": "eye level",
                         "camera": "at standing height, looking along the path", "light_here": "Stand-in: the light comes from the left onto the path.",
                         "people": [{"name": people[0]["name"], "where": "in the middle distance, on the path", "facing": "facing the camera",
                                     "pose": "They stand still, arms at their sides, looking ahead."}], "things": []})
    return {"title": plan["title"] or "Stand-in plan", "look": "A stand-in look: flat colour and clean line (from the dev server).", "lights": [{"light": l, "words": f"Stand-in {l} light, soft and even."} for l in sorted({pl["light"] for pl in places.values()})],
            "places": list(layouts.values()), "people": people, "things": [],
            "pictures": pictures, "scenes": scenes}


def standin_http(method, url, headers, body, timeout):
    """A stand-in for Claude, OpenAI and Gemini, for building the Settings page: no request leaves this computer.
    Any key that starts with dev- is accepted. The model lists are made up; an answer is standin_chat's."""
    import json
    key = headers.get("x-api-key") or headers.get("x-goog-api-key") or headers.get("Authorization", "").replace("Bearer ", "")
    who = "claude" if "anthropic" in url else "openai" if "openai" in url else "gemini"
    if not key.startswith("dev-"):
        return 401, {"error": {"message": "invalid key (the dev server takes any key that starts with dev-)"}}
    if method == "GET":
        if who == "claude":
            caps = {"structured_outputs": {"supported": True}, "effort": {"supported": True}}
            return 200, {"has_more": False, "data": [{"id": i, "display_name": n + " (stand-in)", "created_at": d, "max_input_tokens": 1000000, "max_tokens": 128000, "capabilities": caps} for i, n, d in (
                ("claude-opus-5-5", "Claude Opus 5.5", "2026-10-01"), ("claude-fable-5-2", "Claude Fable 5.2", "2026-10-20"), ("claude-sonnet-5-5", "Claude Sonnet 5.5", "2026-09-10"),
                ("claude-haiku-5-5", "Claude Haiku 5.5", "2026-08-01"))]}
        if who == "openai":
            return 200, {"data": [{"id": "gpt-standin-large", "created": 1790000000}, {"id": "gpt-standin-mini", "created": 1780000000}, {"id": "text-embedding-standin", "created": 1795000000}]}
        return 200, {"models": [{"name": "models/gemini-9.0-pro-standin", "displayName": "Gemini Pro (stand-in)", "inputTokenLimit": 1000000, "outputTokenLimit": 64000,
                                 "supportedGenerationMethods": ["generateContent"]},
                                {"name": "models/gemini-9.0-flash-standin", "displayName": "Gemini Flash (stand-in)", "inputTokenLimit": 1000000, "outputTokenLimit": 64000,
                                 "supportedGenerationMethods": ["generateContent"]}]}
    if who == "claude":
        system, user, schema = "\n\n".join(b["text"] for b in body["system"]), body["messages"][0]["content"], (body.get("output_config") or {}).get("format", {}).get("schema")
    elif who == "openai":
        system, user, schema = body["instructions"], body["input"], None
    else:
        system, user, schema = body["systemInstruction"]["parts"][0]["text"], body["contents"][0]["parts"][0]["text"], None
    if isinstance(user, list):
        user = user[0]["text"] if who == "claude" else user[0]["content"][0]["text"]
    if schema is None:
        schema = json.loads(system.split("JSON Schema:\n", 1)[1])
    text = json.dumps(standin_chat(system, user, schema))
    tin, tout = PV.tokens_about(system + user), PV.tokens_about(text)
    if who == "claude":
        return 200, {"model": body["model"], "stop_reason": "end_turn", "content": [{"type": "text", "text": text}], "usage": {"input_tokens": tin, "output_tokens": tout}}
    if who == "openai":
        return 200, {"model": body["model"], "status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}], "usage": {"input_tokens": tin, "output_tokens": tout}}
    return 200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}], "usageMetadata": {"promptTokenCount": tin, "candidatesTokenCount": tout}}


class StandIn:
    """A stand-in engine for building the interface: no GPU, no model. A few seconds after a run starts it writes a
    picture derived from the parent, at the engine's size and slightly zoomed, the way a real edit model drifts,
    so the finishers and the whole run flow can be seen working. Every engine it lists says it is a stand-in."""
    confirm = "GENERATE"
    SECONDS = 6.0

    def __init__(self, out_dir, memory=None):
        self.out, self.jobs = out_dir, {}
        self._memory = memory  # a made-up reading (--memory), so the run cards' memory lines can be seen; None: nothing is said
        os.makedirs(out_dir, exist_ok=True)

    def memory(self):
        """What is free now, as the real runner tells it. The stand-in has no card: None, unless a reading was made up."""
        return dict(self._memory) if self._memory else None

    def engines(self):
        # the list mirrors the laptop: MiniMax H3-Image is the picture engine
        mk = lambda i, label, steps, fam, refs: {"id": i, "label": label + " (stand-in, no GPU)", "steps": steps, "family": fam, "max_refs": refs,
                                                 "usable": True, "why": "", "licence": "stand-in", "badge": "green", "est_s": self.SECONDS}
        return [mk("minimax_h3_image", "MiniMax H3-Image", ["cast", "world", "frames", "fix"], "minimax_h3_image", 4),
                mk("flux2_klein_4b", "FLUX.2 klein 4B", ["cast", "world", "frames"], "flux2_klein", 4),
                mk("qwen_edit_2511", "Qwen-Image-Edit-2511", ["cast", "world", "frames", "fix"], "qwen_edit", 3),
                dict(mk("qwen_edit_2511_angles", "Qwen-Image-Edit 2511 + Multiple angles (Move the camera)", ["move"], "qwen_edit", 1), licence="Apache-2.0", est_s=self.SECONDS,
                     gpu_note="A stand-in: no model is loaded. The real one ran in 28 to 36 s with Unreal Editor closed."),
                dict(mk("qwen_image_2_1", "Qwen Image 2.1 + Fun ControlNet (layout)", ["layout"], "qwen21_control", 4), licence="Qwen Research Licence", badge="red",
                     defaults={"strength": 0.7, "start": 0.0, "end": 0.5},
                     gpu_note="A stand-in: no model is loaded. The real one ran in about 95 s with Unreal Editor closed.")]

    async def start(self, name, job, images):
        import time
        import uuid
        pid = uuid.uuid4().hex
        self.jobs[pid] = {"t": time.time(), "job": job, "images": images, "file": None}
        return pid

    def status(self, pid):
        import time
        j = self.jobs.get(pid)
        if not j:  # this server was restarted since the run started: the real engine's host answers the same way
            return "lost", [], None
        el = time.time() - j["t"]
        if el < self.SECONDS:
            return "pending", [], int(el / self.SECONDS * 100)
        if not j["file"]:
            j["file"] = self._make(pid, j)
            if (j["job"].get("target") or {}).get("kind") == "layout":  # a layout brings its control picture back beside it, as the real graph does
                from PIL import Image, ImageFilter
                with Image.open(j["file"]) as im:
                    j["control"] = os.path.join(self.out, pid + "_control_00001_.png")
                    im.convert("L").filter(ImageFilter.FIND_EDGES).save(j["control"])
        return "done", [j["file"]] + ([j["control"]] if j.get("control") else []), 100

    clip_confirm = "QUEUE"

    def rain_gate(self):
        """The stand-in has no queue: nothing is rendering unless a stand-in clip is out. Its GPU lane is a file in its own folder."""
        import time
        import gpu_lane as GL
        st = GL.state(self.lane_dir())
        return {"rendering": any(time.time() - j["t"] < self.SECONDS for j in self.jobs.values()), "lane": st.get("holder") or ("h3" if st.get("h3_waiting") else ""),
                "token": st.get("token") or "", "h3_waiting": bool(st.get("h3_waiting"))}

    def lane_dir(self):
        """The stand-in's own GPU lane file, never the live one: the rain vision step takes it as owner "vision"."""
        return self.out

    def clip_profiles(self):
        return {"preview": {"width": 544, "height": 960, "steps": 4, "label": "Preview: fast, for timing and movement; faces are rough (stand-in)"},
                "final": {"width": 768, "height": 1344, "steps": 20, "label": "Final: full quality (stand-in)"},
                "preview_x2": {"width": 544, "height": 960, "steps": 4, "label": "Preview, enlarged 2x (a test, stand-in)",
                               "upscale": {"model": "stand-in upscaler", "width": 1088, "height": 1920, "about": "a stand-in"}},
                "two_stage": dict(CG.two_stage_profile({"width": 768, "height": 1344}, "stand-in upscaler", about="a stand-in"),
                                  label="Final size in two stages (a test, stand-in)")}

    def ref_profiles(self):
        return {k: dict(v, label=v["label"] + " (stand-in)") for k, v in CG.ref_profiles({"width": 544, "height": 960}, {"width": 768, "height": 1344}).items()}

    async def start_still(self, name, job):
        """A six-panel character sheet (ads/refsheet.py): the real one is a still of the H3 reference model. Here it is a
        stand-in PNG drawn from Picture 1, brought back through status() as a Library picture is."""
        import time
        import uuid
        pid = uuid.uuid4().hex
        self.jobs[pid] = {"t": time.time(), "job": job, "images": list(job.get("refs") or []), "file": None}
        return pid

    async def start_clip(self, name, job, first_frame, tail=None):
        import time
        import uuid
        pid = uuid.uuid4().hex
        # a clip from reference pictures has no first frame: the stand-in drifts over its first picture (the place)
        self.jobs[pid] = {"t": time.time(), "job": job, "first": first_frame or (job.get("refs") or [None])[0], "tail": tail, "file": None}
        return pid

    def _clip_mp4(self, pid, j):
        """A real MP4 with sound, made by ffmpeg from the still (a slow drift) at the run's size and length. Each shot hums at
        its own pitch so a join can be heard. A carried clip opens with the frames it was given, as a real one should."""
        import subprocess
        from ads import cut as CUT
        ff = CUT.find_ffmpeg()
        if not ff:
            return None
        job = j["job"]
        up = (job.get("profile") or {}).get("upscale") or {}
        W, H, N = int(up.get("width") or job["width"]), int(up.get("height") or job["height"]), int(job["frames"])
        tone = 180 + (sum(map(ord, job["target"]["id"])) % 7) * 45
        drift = (f"scale={int(W * 1.12) // 2 * 2}:{int(H * 1.12) // 2 * 2},crop={W}:{H}:x='(in_w-out_w)/2*(1+sin(n/27))':y='(in_h-out_h)/2*(1+cos(n/33))',"
                 f"setsar=1,fps=24,format=yuv420p")
        out = os.path.join(self.out, pid + ".mp4")
        enc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", out]
        run = lambda args: subprocess.run([ff, "-v", "error", "-y"] + args, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if j.get("tail"):
            c = int(job["carry"]["frames"])
            last = os.path.join(self.out, pid + "_last.png")
            run(["-sseof", "-0.2", "-i", j["tail"], "-update", "1", last])  # the last frame the clip before ended on
            a_head = "[0:a]aresample=48000,aformat=channel_layouts=stereo[ah]" if job["carry"]["sound"] else f"sine=f={tone}:r=48000:d={c / 24:.4f},aformat=channel_layouts=stereo[ah]"
            fc = (f"[0:v]scale={W}:{H},setsar=1,fps=24,format=yuv420p[v0];[1:v]{drift}[v1];[v0][v1]concat=n=2:v=1:a=0[v];"
                  f"{a_head};sine=f={tone}:r=48000:d={(N - c) / 24:.4f},aformat=channel_layouts=stereo[at];[ah][at]concat=n=2:v=0:a=1[a]")
            run(["-i", j["tail"], "-loop", "1", "-framerate", "24", "-t", f"{(N - c) / 24:.4f}", "-i", last, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-frames:v", str(N)] + enc)
        else:
            run(["-loop", "1", "-framerate", "24", "-t", f"{N / 24:.4f}", "-i", j["first"], "-f", "lavfi", "-t", f"{N / 24:.4f}", "-i", f"sine=f={tone}:r=48000",
                 "-vf", drift, "-frames:v", str(N)] + enc)
        return out

    def clip_status(self, pid):
        import time
        j = self.jobs.get(pid)
        if not j:
            return "lost", [], None, None
        el = time.time() - j["t"]
        if el < self.SECONDS:
            return "pending", [], None, int(el / self.SECONDS * 100)
        if not j["file"]:
            try:
                j["file"] = self._clip_mp4(pid, j)
            except Exception as e:
                print("stand-in clip failed:", e, flush=True)
                return "error", [], None, None
            if not j["file"]:  # no ffmpeg on this computer: a moving picture without sound
                from PIL import Image
                with Image.open(j["first"]) as src:
                    im = src.convert("RGB").resize((272, 480))
                frames = [im.crop((k, k, 272 - k, 480 - k)).resize((272, 480)) for k in range(0, 24, 2)]  # a slow push in
                j["file"] = os.path.join(self.out, pid + ".webp")
                frames[0].save(j["file"], save_all=True, append_images=frames[1:], duration=120, loop=0)
            j["latent"] = os.path.join(self.out, pid + ".latent")
            with open(j["latent"], "wb") as f:
                f.write(b"stand-in latent " + pid.encode())
        return "done", [j["file"]], j["latent"], 100

    def _make(self, pid, j):
        from PIL import Image, ImageDraw, ImageEnhance, ImageOps
        job, (W, H) = j["job"], (int(j["job"]["width"]), int(j["job"]["height"]))
        if j["images"]:
            with Image.open(j["images"][0]) as src:
                im = src.convert("RGB")
            zw, zh = int(im.width * 0.994), int(im.height * 0.994)  # a slight zoom, as a real edit drifts
            im = im.crop(((im.width - zw) // 2, (im.height - zh) // 2, (im.width + zw) // 2, (im.height + zh) // 2)).resize((W, H), Image.LANCZOS)
            r = job["recipe"]
            if r == "relight":
                im = ImageEnhance.Brightness(im).enhance(0.6)
                im = Image.merge("RGB", [c.point(lambda v, k=k: min(255, int(v * k))) for c, k in zip(im.split(), (0.85, 0.95, 1.25))])
            elif r == "angle":
                im = ImageOps.mirror(im)
            elif r == "face":
                im = im.crop((W // 4, H // 8, 3 * W // 4, H // 8 + W // 2)).resize((W, H), Image.LANCZOS)
            elif r == "charsheet":
                # a six-panel sheet: three whole figures on top (front, mirrored as the side, darker as the back) and three
                # heads below, on a plain light ground with thin dark lines between the panels
                fig = im.crop((W // 3, 0, 2 * W // 3, H))
                sheet = Image.new("RGB", (W, H), (240, 238, 232))
                cw, ch = W // 3, H // 2
                whole = fig.resize((max(1, ch * fig.width // max(1, fig.height)), ch), Image.LANCZOS)
                head = fig.crop((0, 0, fig.width, fig.width)).resize((min(cw, ch), min(cw, ch)), Image.LANCZOS)
                tops = [whole, ImageOps.mirror(whole), ImageEnhance.Brightness(ImageOps.mirror(whole)).enhance(0.7)]
                heads = [head, ImageOps.mirror(head), ImageEnhance.Brightness(head).enhance(1.1)]
                for k in range(3):
                    sheet.paste(tops[k], (k * cw + (cw - tops[k].width) // 2, 0))
                    sheet.paste(heads[k], (k * cw + (cw - heads[k].width) // 2, ch + (ch - heads[k].height) // 2))
                d = ImageDraw.Draw(sheet)
                for k in (1, 2):
                    d.line((k * cw, 0, k * cw, H), fill=(40, 40, 40), width=2)
                d.line((0, ch, W, ch), fill=(40, 40, 40), width=2)
                im = sheet
            elif r == "turnaround":
                # a three-view sheet: the figure (the middle of the picture it was given) close on the left, whole in the
                # middle, and turned (mirrored, darker) on the right, on warm off-white
                fig = im.crop((W // 3, 0, 2 * W // 3, H))
                sheet = Image.new("RGB", (W, H), (244, 238, 226))
                pw = W // 3
                close = fig.crop((0, 0, fig.width, fig.width)).resize((pw, pw), Image.LANCZOS)
                sheet.paste(close, (0, (H - pw) // 2))
                whole = fig.resize((max(1, pw * 3 // 4), H), Image.LANCZOS)
                sheet.paste(whole, (pw + pw // 8, 0))
                sheet.paste(ImageEnhance.Brightness(ImageOps.mirror(whole)).enhance(0.7), (2 * pw + pw // 8, 0))
                im = sheet
            else:
                d = ImageDraw.Draw(im, "RGBA")
                d.ellipse((W * 0.52, H * 0.60, W * 0.74, H * 0.72), fill=(255, 176, 64, 235))
                d.ellipse((W * 0.58, H * 0.63, W * 0.68, H * 0.69), fill=(255, 240, 200, 255))
        else:
            im = Image.new("RGB", (W, H), (38, 46, 62))
            d = ImageDraw.Draw(im)
            for y in range(0, H, 4):
                d.line((0, y, W, y), fill=(38 + y * 40 // H, 46 + y * 50 // H, 62 + y * 70 // H))
            d.rectangle((W * 0.2, H * 0.55, W * 0.8, H * 0.9), fill=(70, 60, 52))
            d.text((W * 0.08, H * 0.06), "stand-in picture: " + job["prompt"][:60], fill=(230, 235, 245))
        out = os.path.join(self.out, pid + ".png")
        im.save(out)
        return out


def made_up_memory(text):
    """--memory 8,16,12 -> the reading the stand-in engine gives: 8 of 16 GB free on the card, 12 GB of RAM. "" -> None."""
    if not str(text or "").strip():
        return None
    try:
        free, total, ram = (float(x) for x in str(text).split(","))
    except ValueError:
        raise SystemExit("--memory takes three numbers in GB: card free,card total,RAM free (for example 8,16,12)") from None
    gb = 1024 ** 3
    return {"vram_free": int(free * gb), "vram_total": int(total * gb), "ram_free": int(ram * gb)}


NO_VISION = os.path.join(HERE, "_no_vision_models_here")   # a folder that does not exist


def vision_env(standin, case=""):
    """The rain vision step on the dev server: its stand-in (no model, no torch) with --vision-standin, else off. Never the real models:
    the dev server's GPU lane is a file in its own folder, which live H3 never sees, so nothing would stop SAM 2 and Video Depth
    Anything on the card when ComfyUI starts a render. `case` is the stand-in's alone: in any other mode it is always cleared."""
    if standin:
        return {"CS_VISION_PYTHON": sys.executable, "CS_VISION_STANDIN": "1", "CS_VISION_STANDIN_CASE": case}
    return {"CS_VISION_PYTHON": os.path.join(NO_VISION, "python.exe"), "CS_VISION_HOME": NO_VISION, "CS_VISION_STANDIN": "", "CS_VISION_STANDIN_CASE": ""}


def arguments(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--old", default=os.path.join(REPO, "tests", "fixtures"))
    ap.add_argument("--input", default="")
    ap.add_argument("--port", type=int, default=8195)
    ap.add_argument("--memory", default="", help="a made-up memory reading for the stand-in engine, in GB: card free,card total,RAM free (8,16,12)")
    ap.add_argument("--vision-standin", action="store_true", help="the rain vision step with its stand-in (no model, no torch), so its stages and words can be seen")
    ap.add_argument("--vision-case", choices=VW.FINE_CASES, help="how that stand-in's cutting out of people ends (only with --vision-standin)")
    a = ap.parse_args(argv)
    if a.vision_case and not a.vision_standin:
        ap.error("--vision-case is for the stand-in: it needs --vision-standin too")
    return a


def main():
    a = arguments()
    os.environ.update(vision_env(a.vision_standin, a.vision_case or ""))
    os.makedirs(a.root, exist_ok=True)

    def resolve(token):
        if token and token.startswith("{input}") and a.input:
            return os.path.join(a.input, token[len("{input}"):].lstrip("/").replace("/", os.sep))
        return None

    routes = web.RouteTableDef()
    web_routes.attach(routes, {"root": a.root, "old_dir": a.old, "resolve": resolve, "runner": StandIn(os.path.join(a.root, "_standin_out"), memory=made_up_memory(a.memory)), "chat": standin_chat, "visual_chat": lambda s,u,schema,images: standin_chat(s,u,schema),
                               "cloud": PV.Cloud(PV.MemoryKeys(), os.path.join(a.root, "_settings.json"), os.path.join(a.root, "_ai_spend.jsonl"), http=standin_http),
                               "ai_status": lambda: {"reachable": True, "installed": True, "model": "the dev server's stand-in", "why": ""},
                               "styles_user": os.path.join(a.root, "_prompter_styles.json")})
    webdir = os.path.join(REPO, "web", "ads")

    @routes.get("/")
    async def index(request):
        return web.FileResponse(os.path.join(webdir, "index.html"), headers={"Cache-Control": "no-store"})

    @web.middleware
    async def no_cache(request, handler):
        r = await handler(request)
        if request.path.startswith("/ads/") and not request.path.startswith("/ads/api/"):
            r.headers["Cache-Control"] = "no-store"
        return r

    app = web.Application(middlewares=[no_cache], client_max_size=160 * 1024 * 1024)
    app.add_routes(routes)
    app.router.add_static("/ads/", webdir)
    print(f"AI Director Studio dev server: http://127.0.0.1:{a.port}/  (projects: {a.root})", flush=True)
    web.run_app(app, host="127.0.0.1", port=a.port, print=None)


if __name__ == "__main__":
    main()
