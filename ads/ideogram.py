"""AI Director Studio: Ideogram 4.6 Dev as a picture engine, run by a second ComfyUI over HTTP (added 2026-12-11).

Why a second ComfyUI: Ideogram 4.6 needs ComfyUI 0.48 or newer (its nodes: Ideogram46MagicPrompt, Ideogram4Scheduler,
ReferenceMultiLatent), and the Studio's own ComfyUI (0.45, with the pi-H3 and H3 nodes) is not to be upgraded. The Ideogram
ComfyUI lives in its own folder (C:\\AI\\ComfyUI-Ideogram, port 8189, its own models). The Studio talks to it with plain HTTP,
the same calls ComfyUI's own web page makes: upload the pictures, post the graph, read the history, download the result.

This module needs no ComfyUI and imports none: the graph is written here from node names and inputs (not copied from
ComfyUI's workflow templates), the client is `urllib`, and a test runs both against a small stand-in server.
Rules that carry over from the Studio: building a graph queues nothing; the Studio never starts the Ideogram ComfyUI; a
run is one request after the typed confirm, never retried; a result is downloaded once, under a new name, never over a file.
Ideogram 4.6 Dev: commercial use is allowed under US$1M of yearly revenue (the licensor's affiliates and clients counted in);
the engine file says so (engines_image/ideogram_46_dev.json).
"""
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_URL = "http://127.0.0.1:18189" if os.environ.get("ADS_MANAGED")=="1" else "http://127.0.0.1:8189"
URL_ENV = "CS_IDEOGRAM_URL"  # a place, not a secret: the Ideogram ComfyUI's address
FILES = {"unet": "ideogram_4.6_int8_convrot.safetensors", "clip": "qwen3vl_8b_int8_convrot.safetensors",
         "vae": "flux2-vae.safetensors", "lora": "qwen3vl_8b_ideogram_4.6_magic_prompt_lora_bf16.safetensors"}
NODES = ("UNETLoader", "CLIPLoader", "VAELoader", "LoraLoader", "PrimitiveStringMultiline", "Ideogram46MagicPrompt", "GetImageSize", "CLIPTextEncode",
         "PreviewAny", "KSamplerSelect", "RandomNoise", "BasicGuider", "Ideogram4Scheduler", "SamplerCustomAdvanced", "VAEDecode", "SaveImage",
         "LoadImage", "ResizeImageMaskNode", "ReferenceMultiLatent", "EmptyFlux2LatentImage", "Ideogram46Snapback")
STEPS = 12
GRID = 32  # the sizes Ideogram is run at: a multiple of 32 on both sides

class IdeogramError(RuntimeError):
    pass


def base_url():
    return (os.environ.get(URL_ENV) or DEFAULT_URL).rstrip("/")


def snap(n):
    """A side length on the 32 pixel grid (at least 256)."""
    return max(256, int(round(float(n) / GRID)) * GRID)


ROLE = ("Image {n} is a reference photo, given ONLY for who or what it shows (the face, age, hair, clothes, the look of the object): keep exactly that. "
        "Do NOT copy image {n}'s pose, framing, size, light or background.")
# What the magic prompt LoRA was trained on for an edit (read from ComfyUI's nodes_ideogram4.py, 2026-12-11): the change, what stays the same in the
# content, what changes in the style, what stays the same in the style. The wording below follows that shape: one change, an exact spec, a keep-list.
KEEP = ("Keep everything else in image 1 exactly as it is: the camera and framing, the place and pose of every person and object, the light and the colours. "
        "Add nothing new.")


def reference_bytes(path, secondary=False):
    """Keep the output canvas intact. Bound extra identity references without cropping."""
    with open(path, "rb") as file:
        if secondary:
            from io import BytesIO
            from PIL import Image, ImageOps
            with Image.open(file) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail((896, 896), Image.Resampling.LANCZOS)
                out = BytesIO()
                im.save(out, format="PNG")
                return out.getvalue()
        return file.read()


def graph_issues(g, have):
    """Check the graph against the nodes and models advertised by the actual worker."""
    errors = []
    for key, node in g.items():
        kind = node["class_type"]
        if kind not in have:
            errors.append(f"Missing node {kind}")
            continue
        spec = have[kind].get("input", {})
        ports = {**spec.get("required", {}), **spec.get("optional", {})}
        for port, value in node["inputs"].items():
            if isinstance(value, list):
                if value[0] not in g:
                    errors.append(f"Disconnected input {key}.{port}")
            elif key in FILES and port.endswith("_name"):
                field = ports.get(port, [])
                options = field[0] if field and isinstance(field[0], list) else (field[1].get("options") if len(field) > 1 else None)
                if options is not None and value not in options:
                    errors.append(f"Missing model {value}")
        if "images" in ports:
            template = ports["images"][1].get("template", {})
            limit = template.get("max") or len(template.get("names", []))
            count = sum(k.startswith("images.") for k in node["inputs"])
            if limit and count > limit:
                errors.append(f"{kind} accepts {limit} images, received {count}")
    return list(dict.fromkeys(errors))


def frame_instruction(prompt, scale=""):
    """A film still can reframe the location and reposition the cast, unlike a retouch."""
    return " ".join(x for x in (
        "Compose a new film frame using the numbered images in the exact roles below. "
        "Follow the shot's camera, framing and poses. Match each subject's identity, clothing and materials. "
        "Keep the exact positions and scale in composition guides. Ignore backgrounds on isolated identity sheets.",
        str(prompt).strip(), scale) if x)


def instruction(prompt, n_images):
    """The words for an EDIT of picture 1 (n_images >= 1). Image 1 is what is edited; images 2.. only say who or what. Ideogram reads the change,
    then what must stay (its magic prompt writes both lists), so the wording says both and adds nothing else. Text to render goes in quotes and
    colours as hex codes in the words the caller gives (the Studio's recipes do that); this adds no ban list."""
    text = str(prompt).strip()
    if n_images <= 0:
        raise ValueError("an Ideogram edit needs at least one picture")
    out = text + (" " if text.endswith((".", "!", "?")) else ". ") + KEEP
    for n in range(2, n_images + 1):
        out += " " + ROLE.format(n=n)
    return out


def job_text(job, count):
    """Direct captions already match the encoder schema. Avoid expanding them a second time."""
    magic = job.get("magic") is not False
    if job.get("revision"):
        return job["prompt"], magic
    if count and job.get("compose_frame"):
        if job.get("ideogram_caption") and job.get("prompt_source") == "built" and not job.get("prompt_edited"):
            return job["ideogram_caption"], False
        return frame_instruction(job["prompt"], job.get("standing_scale")), magic
    return (instruction(job["prompt"], count) if count else str(job["prompt"]).strip()), magic


def graph(text, names, seed, prefix, steps=STEPS, width=None, height=None, magic=True, snapback=True):
    """The ComfyUI API graph for one Ideogram run. Queues nothing.
    With `names` (file names inside the Ideogram ComfyUI's input folder): an EDIT. names[0] is image 1 (the result has its size on the 32 grid),
    names[1:] are references; with `snapback` the pixels the edit did not change come back from image 1 (ComfyUI's own edit template does this).
    With no names: TEXT TO IMAGE at `width` x `height` (snapped to the 32 grid), the way ComfyUI's text-to-image template builds it.
    `magic=False` sends `text` to the sampler as it is (exact copy, hex codes, a JSON caption); True lets the magic prompt LoRA write the caption."""
    seed = int(seed)
    edit = bool(names)
    if not edit:
        if not (width and height):
            raise ValueError("a text-to-image Ideogram graph needs a width and a height")
        width, height = snap(width), snap(height)
    g = {
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": FILES["unet"], "weight_dtype": "default"}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": FILES["clip"], "type": "ideogram4", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": FILES["vae"]}},
        # the caption LoRA writes the long caption; it is applied to the text encoder only (model strength 0), never to the picture model
        "lora": {"class_type": "LoraLoader", "inputs": {"lora_name": FILES["lora"], "strength_model": 0, "strength_clip": 1, "model": ["unet", 0], "clip": ["clip", 0]}},
        "text": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": str(text)}},
        "ks": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "noise": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "dec": {"class_type": "VAEDecode", "inputs": {"samples": ["samp", 0], "vae": ["vae", 0]}},
    }
    size = ["size", 0], ["size", 1]
    if edit:
        g["size"] = {"class_type": "GetImageSize", "inputs": {"image": ["rs0", 0]}}
    else:
        size = width, height
    if magic:
        mp = {"prompt": ["text", 0], "seed": seed, "max_length": 8192, "temperature": 0.7, "top_k": 20, "top_p": 0.8, "clip": ["lora", 1], "width": size[0], "height": size[1]}
        g["magic"] = {"class_type": "Ideogram46MagicPrompt", "inputs": mp}
        g["show"] = {"class_type": "PreviewAny", "inputs": {"source": ["magic", 0]}}
        caption = ["show", 0]
    else:
        del g["lora"]
        caption = ["text", 0]
    g["pos"] = {"class_type": "CLIPTextEncode", "inputs": {"text": caption, "clip": ["clip", 0]}}
    g["sched"] = {"class_type": "Ideogram4Scheduler", "inputs": {"steps": int(steps), "width": size[0], "height": size[1], "mu": 1.25, "std": 2.25, "alpha": 0.25}}
    if edit:
        ref = {"resolution": "keep resolution", "positive": ["pos", 0], "vae": ["vae", 0]}
        for i, name in enumerate(names):
            g[f"img{i}"] = {"class_type": "LoadImage", "inputs": {"image": str(name)}}
            g[f"rs{i}"] = {"class_type": "ResizeImageMaskNode", "inputs": {"resize_type": "stretch to multiple", "resize_type.multiple": GRID, "scale_method": "lanczos", "input": [f"img{i}", 0]}}
            ref[f"images.image{i}"] = [f"rs{i}", 0]
            if magic:
                g["magic"]["inputs"][f"images.image{i + 1}"] = [f"img{i}", 0]
        g["ref"] = {"class_type": "ReferenceMultiLatent", "inputs": ref}
        g["guider"] = {"class_type": "BasicGuider", "inputs": {"model": ["unet", 0], "conditioning": ["ref", 0]}}
        latent = ["ref", 2]
    else:
        g["empty"] = {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}}
        g["guider"] = {"class_type": "BasicGuider", "inputs": {"model": ["unet", 0], "conditioning": ["pos", 0]}}
        latent = ["empty", 0]
    g["samp"] = {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["noise", 0], "guider": ["guider", 0], "sampler": ["ks", 0], "sigmas": ["sched", 0], "latent_image": latent}}
    out = ["dec", 0]
    if edit and snapback:  # ComfyUI's edit template saves the Snapback result: the pixels the edit did not change come back from image 1
        g["snap"] = {"class_type": "Ideogram46Snapback", "inputs": {"image": ["dec", 0], "reference": ["img0", 0], "change_threshold": 15.0, "blur": 8.0, "feather": 60.0, "shade_match": True}}
        out = ["snap", 0]
    g["save"] = {"class_type": "SaveImage", "inputs": {"filename_prefix": str(prefix), "images": out}}
    return g


def _multipart(fields, file_field, filename, data):
    b = "----cs" + uuid.uuid4().hex
    out = b""
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    out += f'--{b}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\nContent-Type: image/png\r\n\r\n'.encode() + data + f"\r\n--{b}--\r\n".encode()
    return out, f"multipart/form-data; boundary={b}"


class Remote:
    """The Ideogram ComfyUI, over HTTP. It only talks: it never starts that ComfyUI, and a failed call says what to do."""

    def __init__(self, url=None, timeout=60):
        self.url = (url or base_url()).rstrip("/")
        self.timeout = timeout

    def _get(self, path, timeout=None):
        return json.load(urllib.request.urlopen(self.url + path, timeout=timeout or self.timeout))

    def up(self, timeout=2.0):
        """(True, "") when the Ideogram ComfyUI answers; else (False, why in plain words)."""
        try:
            urllib.request.urlopen(self.url + "/system_stats", timeout=timeout).read()
            return True, ""
        except (urllib.error.URLError, OSError, ValueError) as e:
            return False, f"Ideogram is not answering at {self.url}. Check the image service logs and restart Studio. ({str(e)[:120]})"

    def missing_nodes(self, graph=None):
        """The node classes Ideogram needs that this ComfyUI does not have (an old ComfyUI lacks the Ideogram ones)."""
        try:
            # The full registry can exceed the server's response buffer on large installations.
            kinds = {v["class_type"] for v in graph.values()} if graph else NODES
            have = {}
            for kind in sorted(kinds):
                have.update(self._get("/object_info/" + urllib.parse.quote(kind, safe=""), timeout=8))
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise IdeogramError(f"could not read the node list from {self.url}: {e}") from e
        return graph_issues(graph, have) if graph else [n for n in NODES if n not in have]

    def busy(self):
        """True when the Ideogram ComfyUI is running or has queued a graph. An unreachable one is not busy."""
        try:
            q = self._get("/queue", timeout=2)
        except (urllib.error.URLError, OSError, ValueError):
            return False
        return bool(q.get("queue_running") or q.get("queue_pending"))

    def resource_busy(self):
        """A stopped optional host is idle. Ambiguous queue errors must block cleanup."""
        try:
            data=self._get("/queue",timeout=2)
        except urllib.error.URLError as exc:
            if isinstance(exc.reason,ConnectionRefusedError):
                return False
            raise
        return bool(data["queue_running"] or data["queue_pending"])

    def release_idle_models(self):
        """Only release the Studio's local worker, never a custom remote server."""
        if self.url!=DEFAULT_URL:
            return False
        import http.client
        conn=http.client.HTTPConnection("127.0.0.1",urllib.parse.urlsplit(DEFAULT_URL).port,timeout=3)
        try:
            conn.request("GET","/queue")
            res=conn.getresponse()
            if res.status!=200:
                return False
            q=json.loads(res.read())
            if q["queue_running"] or q["queue_pending"]:
                return False
            conn.request("POST","/free",json.dumps({"free_memory":True,"unload_models":True}),
                         {"Content-Type":"application/json"})
            return conn.getresponse().status==200
        except (OSError,http.client.HTTPException,ValueError,KeyError,TypeError):
            return False
        finally:
            conn.close()

    def upload(self, data, stem="ads"):
        """Put one picture's bytes in the Ideogram ComfyUI's input folder under a name made from its content. -> the name."""
        name = f"{stem}_{hashlib.sha256(data).hexdigest()[:16]}.png"
        body, ctype = _multipart({"type": "input", "overwrite": "true"}, "image", name, data)
        req = urllib.request.Request(self.url + "/upload/image", body, {"Content-Type": ctype})
        try:
            got = json.load(urllib.request.urlopen(req, timeout=self.timeout))
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise IdeogramError(f"could not send a picture to {self.url}: {e}") from e
        return got.get("name") or name

    def queue(self, g, client_id="ai-director-studio"):
        """Post one graph. One call, never repeated. -> the prompt id."""
        req = urllib.request.Request(self.url + "/prompt", json.dumps({"prompt": g, "client_id": client_id}).encode(), {"Content-Type": "application/json"})
        try:
            res = json.load(urllib.request.urlopen(req, timeout=self.timeout))
        except urllib.error.HTTPError as e:
            raise IdeogramError("the Ideogram ComfyUI did not accept the graph: " + e.read().decode(errors="replace")[:700]) from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise IdeogramError(f"could not reach {self.url}: {e}") from e
        if res.get("node_errors"):
            raise IdeogramError("the Ideogram ComfyUI did not accept the graph: " + json.dumps(res["node_errors"])[:700])
        return res["prompt_id"]

    def where(self, pid):
        """("pending", None) while it waits or runs, ("history", item) once it has ended, ("lost", None) when it is unknown (a restart forgets)."""
        try:
            # A render can finish between these requests. Always look forward
            # from the active queue into history, as in runs.host_state.
            q = self._get("/queue", timeout=10)
            for row in (q.get("queue_running") or []) + (q.get("queue_pending") or []):
                if len(row) > 1 and row[1] == pid:
                    return "pending", None
            h = self._get(f"/history/{urllib.parse.quote(pid)}", timeout=10)
            if pid in h:
                return "history", h[pid]
        except (urllib.error.URLError, OSError, ValueError):
            return "pending", None  # unreachable for now: not the same as lost
        return "lost", None

    def images(self, item):
        """The output pictures a finished history item names: [{filename, subfolder, type}]."""
        out = []
        for o in (item.get("outputs") or {}).values():
            out += [i for i in (o.get("images") or []) if i.get("type", "output") == "output"]
        return out

    def fetch(self, item, dest_dir):
        """Download the finished item's pictures into `dest_dir`, once each, under their own names. A file that is there is kept as it is. -> paths."""
        os.makedirs(dest_dir, exist_ok=True)
        got = []
        for im in self.images(item):
            dst = os.path.join(dest_dir, os.path.basename(im["filename"]))
            if not os.path.isfile(dst):
                q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""), "type": "output"})
                try:
                    data = urllib.request.urlopen(f"{self.url}/view?{q}", timeout=self.timeout).read()
                except (urllib.error.URLError, OSError) as e:
                    raise IdeogramError(f"could not download {im['filename']}: {e}") from e
                tmp = dst + ".part"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, dst)
            got.append(dst)
        return got
