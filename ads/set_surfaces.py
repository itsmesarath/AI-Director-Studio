"""Source-bound surface atlas shared by all looks of an approved location."""
import base64
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from . import project as PR, set_depth as D
from .model_center import PACKS
from .set_surfaces_worker import FLOORS

MODELS = ("grounding","sam")
VERSIONS = {k:PACKS[k]["files"][0]["revision"] for k in MODELS}
FORMAT = "surface-3"
COVERS = ("roof","awning","umbrella")


def _path(root,name,sha):
    key = hashlib.sha256(f"{FORMAT}:{VERSIONS}:{sha}".encode()).hexdigest()
    return Path(PR.folder(root,name))/"cache"/"set_surfaces"/(key+".json")


def _read(path):
    from PIL import Image
    if not path.is_file() or path.stat().st_size>2000000:
        return None
    data = path.read_bytes()
    try:
        record = json.loads(data)
        items = record["items"]
        if not isinstance(items,list) or len(items)>16:
            return None
        for item in items:
            if item["kind"] not in FLOORS or any(type(item[k]) not in (int,float) or
                    not 0<=item[k]<=1 for k in ("score","x","y")):
                return None
        with Image.open(io.BytesIO(base64.b64decode(record["png"],validate=True)), formats=["PNG"]) as im:
            if im.mode!="L" or max(im.size)>960 or im.getextrema()[1]>len(items):
                return None
    except (ValueError,TypeError,KeyError,OSError):
        return None
    return dict(items=items,png=record["png"],digest=hashlib.sha256(data).hexdigest())


def model_paths(keys):
    folders=[]
    for key in keys:
        files=PACKS[key]["files"]
        folder=D.model_folder().parent/files[0]["repo"].split("/")[1]
        for f in files:
            path=folder/f["dest"]
            if not path.is_file() or PR.sha256_file(path)!=f["sha256"]:
                raise ValueError("Check "+PACKS[key]["title"]+" in Model Center under Visual continuity.")
        folders.append(str(folder))
    return folders


def _infer(source,target):
    folders=model_paths(MODELS)
    env=dict(os.environ,CUDA_VISIBLE_DEVICES="-1",HF_HUB_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",
             HF_HUB_DISABLE_PROGRESS_BARS="1",PYTHONUTF8="1")
    cmd=[os.environ.get("ADS_VISION_PYTHON") or sys.executable,"-B",
         str(Path(__file__).with_name("set_surfaces_worker.py")),str(source),*folders,str(target)]
    try:
        r=subprocess.run(cmd,env=env,capture_output=True,timeout=240,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError("The local surface scan timed out or could not start. Try again when the computer is idle.") from exc
    if r.returncode:
        logging.warning("Set surfaces worker: %s",r.stderr[-1000:])
        raise ValueError("The local surface scan failed. Check the vision runtime and approved picture.")


def resolve(root,b):
    src=D._verified(root,b)
    path=_path(root,b["name"],b["sha"])
    record=_read(path)
    if record:
        return dict(record,cached=True)
    if b.get("generate") is not True:
        return dict(cached=False)
    if not D._SLOT.acquire(blocking=False):
        raise ValueError("Another set is being measured. Try again in a moment.")
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            target=Path(tmp)/"atlas.json"
            _infer(src,target)
            record=_read(target)
            if not record:
                raise ValueError("Incomplete surface scan. Try again.")
            D._verified(root,b)
            os.replace(target,path)
            return dict(record,cached=False)
    finally:
        D._SLOT.release()


def settings(root,name,sha,raw):
    record=_read(_path(root,name,sha))
    if not record or not isinstance(raw,dict) or raw.get("digest")!=record["digest"]:
        raise ValueError("The surface map changed. Review the surfaces again.")
    items=record["items"]
    out=dict(digest=record["digest"])
    for key in ("enabled","shelter"):
        ids=raw.get(key)
        if (not isinstance(ids,list) or len(ids)>len(items) or
                any(type(i) is not int or not 1<=i<=len(items) for i in ids) or len(ids)!=len(set(ids))):
            raise ValueError("Choose only surfaces in this picture.")
        out[key]=ids
    if any(i not in out["enabled"] or items[i-1]["kind"] not in COVERS for i in out["shelter"]):
        raise ValueError("Only a selected roof, awning or umbrella can shelter the area below it.")
    return out
