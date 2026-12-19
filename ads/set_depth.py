"""Local, per-project depth for Set Studio. Only the approved plate goes to the worker."""
import base64
import hashlib
import io
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading

from . import project as PR
from .model_center import PACKS

PACK = PACKS["depth"]["files"]
REVISION = PACK[0]["revision"]
FORMAT = "near-white-1"
_SLOT = threading.Lock()


def model_folder():
    base = os.environ.get("ADS_VISION_MODELS") or Path(__file__).resolve().parents[3]/"models"/"director_vision"
    return Path(base)/PACK[0]["repo"].split("/")[1]


def available():
    folder = model_folder()
    return all((folder/e["dest"]).is_file() and (folder/e["dest"]).stat().st_size == e["bytes"] for e in PACK)


def _path(root, name, sha):
    key = hashlib.sha256(f"{FORMAT}:{REVISION}:{sha}".encode()).hexdigest()
    return Path(PR.folder(root, name))/"cache"/"set_depth"/(key+".png")


def _read(path):
    from PIL import Image
    if not path.is_file() or path.stat().st_size > 2000000:
        return None
    data = path.read_bytes()
    try:
        with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
            if im.mode != "L" or max(im.size) > 1024 or min(im.size)<2:
                return None
            im.load()
    except (OSError, ValueError):
        return None
    return data


def _infer(source, target):
    folder = model_folder()
    if not available():
        raise ValueError("Install Depth Anything V2 Small in Model Center to build a depth map.")
    for entry in PACK:
        if PR.sha256_file(folder/entry["dest"]) != entry["sha256"]:
            raise ValueError("Depth model verification failed. Check the files in Model Center.")
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="-1", HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               HF_HUB_DISABLE_PROGRESS_BARS="1", PYTHONUTF8="1")
    python = os.environ.get("ADS_VISION_PYTHON") or sys.executable
    cmd = [python, "-B", str(Path(__file__).with_name("set_depth_worker.py")), str(source), str(folder), str(target)]
    try:
        result = subprocess.run(cmd, env=env, capture_output=True, timeout=150,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("The local depth worker was unavailable or timed out. Try again when the computer is idle.") from exc
    if result.returncode:
        logging.warning("Set depth worker: %s", result.stderr[-1000:])
        raise ValueError("Depth estimation failed. Check the local vision runtime and the approved picture.")


def _verified(root, b):
    from .api import media_path
    from .filmset import _source
    _, v = _source(PR.load(root, b["name"]), b)
    if (v.get("provenance") or {}).get("recipe") == "set_look":
        raise ValueError("Choose the original location to estimate depth.")
    src = media_path(root, b["name"], v["file"])
    if PR.sha256_file(src) != v["sha256"]:
        raise ValueError("The approved location file changed outside Studio. Review it in the Library.")
    return src


def resolve(root, b):
    src = _verified(root, b)
    path = _path(root, b["name"], b["sha"])
    data = _read(path)
    hit = data is not None
    if not hit:
        if b.get("generate") is not True:
            return dict(cached=False, installed=available())
        if not _SLOT.acquire(blocking=False):
            raise ValueError("Another set is being measured. Try again in a moment.")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                target = Path(tmp)/"depth.png"
                _infer(src, target)
                data = _read(target)
                if data is None:
                    raise ValueError("The depth image was incomplete. Try again.")
                _verified(root, b)
                os.replace(target, path)
        finally:
            _SLOT.release()
    return dict(cached=hit, digest=hashlib.sha256(data).hexdigest(),
                png=base64.b64encode(data).decode("ascii"))


def settings(raw):
    if not isinstance(raw, dict) or not re.fullmatch("[a-f0-9]{64}", str(raw.get("digest"))):
        raise ValueError("Select the depth map for this set.")
    amount = raw.get("amount")
    if type(amount) is not int or not 1 <= amount <= 100:
        raise ValueError("Choose a depth strength from 1 to 100.")
    dry = raw.get("dry", [])
    if not isinstance(dry, list) or len(dry) > 12:
        raise ValueError("Use up to twelve areas of shelter.")
    for polygon in dry:
        if not isinstance(polygon, list) or not 3 <= len(polygon) <= 64:
            raise ValueError("Draw each shelter with 3 to 64 points.")
        for point in polygon:
            if not isinstance(point, list) or len(point) != 2 or any(
                    type(v) not in (int, float) or not 0 <= v <= 1 for v in point):
                raise ValueError("Mark shelter inside the picture.")
    return dict(digest=raw["digest"], amount=amount, dry=dry)


def verify(root, name, sha, depth):
    data = _read(_path(root, name, sha))
    if not data or hashlib.sha256(data).hexdigest() != depth["digest"]:
        raise ValueError("The depth map changed. Reopen this location before saving.")
