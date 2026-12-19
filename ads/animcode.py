"""AnimCode stores inert scene source and encodes browser-rendered frames with local FFmpeg."""

import base64
import io
import secrets
import subprocess
import tempfile
import threading
from pathlib import Path

from PIL import Image
from . import project as P, runs, links, cut, api

SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
FPS = (24, 25, 30, 60)


def dimensions(doc):
    w, h = SIZES[doc["aspect"]]
    return (w, h) if doc["size"] == 1080 else (w * 2 // 3, h * 2 // 3)


def check(p, b):
    if p["created"] != b.get("created"):
        raise P.Conflict("Reopen the current AnimCode project.")


def scene(root, name, d):
    if not isinstance(d, dict):
        raise ValueError("Choose an AnimCode scene.")
    title, code = d.get("title"), d.get("code")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 96:
        raise ValueError("Name your scene in 96 characters or less.")
    if not isinstance(code, str) or not code.strip() or len(code) > 240000:
        raise ValueError("Enter up to 240,000 characters of scene code.")
    if (
        d.get("aspect") not in SIZES
        or type(d.get("fps")) is not int
        or d["fps"] not in FPS
        or d.get("size") not in (720, 1080)
    ):
        raise ValueError("Choose a supported frame size and rate.")
    if type(d.get("frames")) is not int or not 1 <= d["frames"] <= d["fps"] * 180:
        raise ValueError("Choose a duration from one frame through three minutes.")
    assets = d.get("images", [])
    if not isinstance(assets, list) or len(assets) > 12:
        raise ValueError("Each composition can use up to 12 images.")
    images = []
    for a in assets:
        path = api.media_path(root, name, a["file"])
        if Path(path).suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            raise ValueError("Choose a still image.")
        images.append(dict(file=a["file"], label=str(a["label"])[:100]))
    from . import animcode_cinematic
    options = dict(cinematic=animcode_cinematic.settings(d["cinematic"])) if d.get("cinematic") is not None else {}
    return dict(
        **options,
        title=title.strip(),
        code=code,
        aspect=d["aspect"],
        size=d["size"],
        fps=d["fps"],
        frames=d["frames"],
        images=images,
    )


def decode(data, expected=None):
    if not isinstance(data, str) or len(data) > 20000000:
        raise ValueError("Choose a smaller image.")
    raw = base64.b64decode(data, validate=True)
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as im:
        if expected and im.size != expected or max(im.size) > 4096 or im.width * im.height > 10000000:
            raise ValueError("Check the dimensions of the rendered frame.")
        im.load()
        # A fresh encoding keeps user-supplied metadata and unrelated file content out of the media folder.
        buf = io.BytesIO()
        im.convert("RGB" if expected else "RGBA").save(buf, "PNG", compress_level=1)
        return buf.getvalue()


def store_scene(p, b, d):
    check(p, b)
    docs = p.setdefault("animcode", {}).setdefault("scenes", {})
    sid = b.get("sceneId") or secrets.token_hex(8)
    if b.get("sceneId") and sid not in docs:
        raise ValueError("Select an existing scene or save a new one.")
    version = docs.get(sid, {}).get("version", 0)
    if version != b.get("version", 0):
        raise P.Conflict("This scene changed in another window. Save a copy or reopen it.")
    record = dict(d, id=sid, version=version + 1)
    docs[sid] = record
    return {"scene": record}


class Encoder:
    def __init__(self, root, p, doc):
        ff = cut.find_ffmpeg()
        if not ff:
            raise ValueError("Install FFmpeg with ffprobe to export MP4.")
        self.name, self.created, self.doc = p["name"], p["created"], doc
        self.ff, self.count = ff, 0
        self.folder = tempfile.TemporaryDirectory(prefix="animcode-")
        self.output = Path(self.folder.name) / "animation.mp4"
        self.first = Path(self.folder.name) / "first.png"
        self.proc = subprocess.Popen(
            [
                ff,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "image2pipe",
                "-framerate",
                str(doc["fps"]),
                "-vcodec",
                "png",
                "-i",
                "pipe:0",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-threads",
                "4",
                "-crf",
                "16",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(self.output),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.folder.cleanup()

    def send(self, b):
        frames = b.get("batch")
        if (
            not isinstance(frames, list)
            or not 1 <= len(frames) <= 8
            or self.count != b.get("start")
            or self.count + len(frames) > self.doc["frames"]
        ):
            raise ValueError("Frames arrived out of order. Restart the export.")
        for data in frames:
            png = decode(data, dimensions(self.doc))
            if self.count == 0:
                self.first.write_bytes(png)
            self.proc.stdin.write(png)
            self.count += 1
        return {"received": self.count}

    def finish(self, root):
        if self.count != self.doc["frames"]:
            raise ValueError("Incomplete render. No video saved.")
        self.proc.stdin.close()
        if self.proc.wait(timeout=120) != 0:
            raise ValueError("FFmpeg could not finish this clip.")
        facts = cut.probe(str(self.output), self.ff)
        if (
            not facts
            or facts["frames"] != self.count
            or (facts["width"], facts["height"]) != dimensions(self.doc)
        ):
            raise ValueError("Video verification failed.")

        def commit(p):
            check(p, {"created": self.created})
            file, n = P._store(root, p, str(self.output), "animcode", "film_", 1)
            poster, _ = P._store(root, p, str(self.first), "animcode", "poster_", n)
            record = dict(
                id=secrets.token_hex(8),
                file=file,
                poster=poster,
                sha256=P.sha256_file(str(self.output)),
                title=self.doc["title"],
                source=self.doc,
                **facts,
            )
            p.setdefault("animcode", {}).setdefault("exports", []).append(record)
            return {"video": record}

        return runs.change(root, self.name, commit)


def add_to_cut(root, p, b):
    check(p, b)
    name = p["name"]
    runs.not_while_making(root, name)
    if p["rev"] != b.get("rev"):
        raise P.Conflict("Your film changed. Refresh before adding this clip.")
    v = next((x for x in p.get("animcode", {}).get("exports", []) if x["id"] == b.get("videoId")), None)
    if not v or v["source"]["aspect"] != p["aspect"] or v["source"]["fps"] != p["fps"]:
        raise ValueError("Export at the project's aspect and frame rate to add to Cut.")
    path = api.media_path(root, name, v["file"])
    if P.sha256_file(path) != v["sha256"]:
        raise ValueError("The export changed. Render it again.")
    if not p["scenes"]:
        P.add_scene(p, 1, title="AnimCode")
    sid = P.next_shot_id(p)
    P.add_shot(p, sid, p["scenes"][-1]["id"], title=v["title"], length_s=v["frames"] / p["fps"])
    meta = dict(engine="AnimCode", export_id=v["id"])
    opening = P.add_still(
        root,
        p,
        sid,
        api.media_path(root, name, v["poster"]),
        links.still_inputs(p, sid),
        source="upload",
        provenance=meta,
    )
    P.approve_still(p, sid, opening["n"])
    take = P.add_take(root, p, sid, path, links.clip_inputs(p, sid), provenance=meta)
    take.update({k: v[k] for k in ("frames", "width", "height", "audio", "seconds")})
    P.keep_take(p, sid, take["n"])
    return {"shot": sid}


class Studio:
    def __init__(self, root):
        self.root = root
        self.lock = threading.Lock()
        self.job = self.token = self.timer = None

    def stop(self):
        if self.timer:
            self.timer.cancel()
        job, self.job = self.job, None
        if job:
            job.close()

    def expire(self, token, count):
        with self.lock:
            if self.job and token == self.token and count == self.job.count:
                self.stop()

    def arm(self):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(120, self.expire, args=(self.token, self.job.count))
        self.timer.daemon = True
        self.timer.start()

    def request(self, b):
        op, name = b.get("op"), b["name"]
        root = self.root
        if op in ("batch", "finish", "cancel"):
            with self.lock:
                if (
                    not self.job
                    or b.get("token") != self.token
                    or (name, b.get("created")) != (self.job.name, self.job.created)
                ):
                    raise ValueError("Export session expired. Start a new export.")
                if op == "batch":
                    try:
                        result = self.job.send(b)
                        self.arm()
                        return result
                    except Exception:
                        self.stop()
                        raise
                try:
                    return self.job.finish(root) if op == "finish" else {"cancelled": True}
                finally:
                    self.stop()
        p = P.load(root, name)
        check(p, b)
        if op == "image":
            data = decode(b.get("image"))
            with tempfile.TemporaryDirectory() as work:
                file = Path(work) / "image.png"
                file.write_bytes(data)
                with P.locked(root, name):
                    check(P.load(root, name), b)
                    rel, _ = P._store(root, p, str(file), "animcode/images", "img_", 1)
                return {"file": rel}
        if op == "append":
            return runs.change(root, name, lambda p: add_to_cut(root, p, b))
        if op == "save":
            doc = scene(root, name, b.get("doc"))
            return runs.change(root, name, lambda current: store_scene(current, b, doc))
        if op == "begin":
            d = p.get("animcode", {}).get("scenes", {}).get(b.get("sceneId"))
            if not d or d["version"] != b.get("version"):
                raise P.Conflict("Save this scene again before exporting.")
            scene(root, name, d)
            with self.lock:
                if self.job:
                    raise ValueError("Another AnimCode export is running. Finish or cancel it first.")
                self.job = Encoder(root, p, d)
                self.token = secrets.token_hex(24)
                self.arm()
                return {"token": self.token}
        raise ValueError("Choose an AnimCode action.")
