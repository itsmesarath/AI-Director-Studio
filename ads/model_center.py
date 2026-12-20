"""Local model setup. A one-use review ticket binds consent to a specific package."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import threading
import time

from . import local_ai as LA

PACKS=json.loads(Path(__file__).with_name("model_packs.json").read_text(encoding="utf-8"))
OLLAMA="http://127.0.0.1:11434/api/"
VISION=("grounding","owl","sam","dino","depth","da3")
ESTIMATES=dict(zip(LA.MODELS,(6_600_000_000,37_000_000_000,19_000_000_000)))


def _session():
    import requests
    s=requests.Session()
    s.trust_env=False  # Never send local requests through an external proxy or use .netrc.
    return s


def _download_session():
    import ssl
    import requests
    class SystemTrust(requests.adapters.HTTPAdapter):
        def init_poolmanager(self,*args,**kw):
            kw["ssl_context"]=ssl.create_default_context()
            return super().init_poolmanager(*args,**kw)
    s=_session()
    s.mount("https://",SystemTrust())
    return s


def _local(endpoint,model=None):
    try:
        with _session() as s:
            r=s.request("POST" if model else "GET",OLLAMA+endpoint,
                        json={"model":model} if model else None,timeout=(2,6),allow_redirects=False)
            if r.status_code==200:
                return r.json()
    except (OSError,ValueError):
        pass
    return {}


def installed():
    reply=_local("tags")
    rows=reply.get("models") if isinstance(reply,dict) else None
    if not isinstance(rows,list):
        return None
    return {m["name"]:m for m in rows if isinstance(m,dict) and isinstance(m.get("name"),str) and m["name"].strip()}


def compatible(tag):
    data=_local("show",tag)
    caps=data.get("capabilities") if isinstance(data,dict) else None
    return (isinstance(caps,list) and not data.get("remote_host") and not data.get("remote_model")
            and all(isinstance(cap,str) for cap in caps) and "vision" in caps and "completion" in caps)


def source(key,repo):
    if key in ("upscale","kokoro"):
        return "https://github.com/"+repo
    return "https://huggingface.co/"+repo


def check_path(root,entry):
    target=root/entry["dest"]
    if not target.resolve().is_relative_to(root.resolve()) or target.is_symlink():
        raise ValueError("Check the model folder location.")
    if target.exists() and (not target.is_file() or target.stat().st_size!=entry["bytes"]):
        raise ValueError("A different file already exists. Review "+entry["dest"]+" before installing.")
    return target


class Center:
    def __init__(self,cloud,models,ideogram):
        self.cloud=cloud
        self.models=Path(models)
        self.ideogram=Path(ideogram)
        self.lock=threading.Lock()
        self.tickets={}
        self.job={}
        self.stop=threading.Event()

    def pack(self,key):
        row=PACKS[key]
        root=self.models
        if key in VISION:
            root=Path(os.environ.get("ADS_VISION_MODELS") or root/"director_vision")/row["files"][0]["repo"].split("/")[1]
        elif key=="ideogram":
            root=self.ideogram
        elif key=="kokoro":
            if os.environ.get("ADS_MANAGED")!="1":
                raise ValueError("This package needs the Windows installer speech runtime.")
            root=Path(os.environ["CS_AUDIO_MODEL_ROOT"])/"kokoro"
        missing=[x for x in row["files"] if not check_path(root,x).exists()]
        if not root.is_dir() and key=="ideogram":
            raise ValueError("Set up the separate Ideogram ComfyUI service first.")
        return root,missing

    def catalog(self):
        rows=[]
        for key,row in PACKS.items():
            if key=="kokoro" and os.environ.get("ADS_MANAGED")!="1":
                continue
            try:
                root,files=self.pack(key)
                rows.append(dict(key=key,title=row["title"],size=sum(x["bytes"] for x in files),present=not files))
            except (OSError,ValueError) as e:
                rows.append(dict(key=key,title=row["title"],blocked=str(e)))
        return rows

    def review(self,b):
        key=b.get("key")
        if not isinstance(key,str):
            raise ValueError("Choose a package.")
        if key=="ollama":
            tag=b.get("model")
            if not LA.valid_tag(tag):
                raise ValueError("Use a local Ollama library tag such as qwen3.5:9b. Cloud tags, paths and URLs are unavailable.")
            tags=installed()
            if tags is None:
                raise ValueError("Start Ollama, then try again.")
            present=tag in tags
            if present and tag in LA.models(self.cloud):
                raise ValueError("This model is already installed. Refresh Settings.")
            card=dict(key=key,title=tag,model=tag,register=present,size=0 if present else ESTIMATES.get(tag),
                      sources=["https://ollama.com/library/"+tag],destination="Local Ollama model store")
        elif key in PACKS:
            root,missing=self.pack(key)
            if not missing:
                raise ValueError("These files are already present.")
            size=sum(x["bytes"] for x in missing)
            parent=next(x for x in (root,*root.parents) if x.is_dir())
            free=shutil.disk_usage(parent).free
            if free<size+512*1024**2:
                raise ValueError("Free more disk space before downloading this package.")
            card=dict(key=key,title=PACKS[key]["title"],size=size,free=free,destination=str(root),
                      files=[x["dest"] for x in missing],gated=key in ("ideogram","ltx25"),
                      sources=sorted({source(key,x["repo"]) for x in missing}))
        else:
            raise ValueError("Unknown package.")
        token=secrets.token_urlsafe(24)
        with self.lock:
            self.tickets[token]=(time.monotonic()+300,card)
            if len(self.tickets)>20:
                self.tickets.pop(next(iter(self.tickets)))
        return dict(card,token=token)

    def start(self,b):
        with self.lock:
            if self.job.get("state")=="running":
                raise ValueError("Wait for the current download or stop it first.")
            expires,card=self.tickets.pop(str(b.get("token")),(0,{}))
            if expires<time.monotonic() or b.get("consent") is not True or card["title"]!=b.get("title"):
                raise ValueError("Review this model again and confirm the download.")
            token=b.get("access","") if card.get("gated") else ""
            if not isinstance(token,str) or (token and not re.fullmatch(r"hf_[A-Za-z0-9]{10,180}",token)):
                raise ValueError("Use a Hugging Face read token.")
            self.stop.clear()
            self.job=dict(id=secrets.token_hex(8),title=card["title"],state="running",detail="Starting",
                          done=0,total=card.get("size"))
            threading.Thread(target=self.worker,args=(card,token),daemon=True).start()
            return dict(self.job)

    def status(self):
        with self.lock:
            return dict(self.job)

    def cancel(self,b):
        with self.lock:
            if self.job.get("state")=="running" and self.job["id"]==b.get("id"):
                self.stop.set()
                self.job["detail"]="Stopping after the current read"
            return dict(self.job)

    def progress(self,**kw):
        with self.lock:
            if self.stop.is_set():
                raise InterruptedError()
            self.job.update(kw)

    def worker(self,card,access):
        try:
            if card["key"]=="ollama":
                self.ollama(card)
                message="Available in Local model. Your selection is unchanged."
            else:
                self.download(card,access)
                message="Files installed. Check engine readiness before rendering."
            self.progress(state="complete",detail=message)
            return
        except InterruptedError:
            state,message="stopped","Stopped. Completed files and Ollama cache may remain."
        except ValueError as exc:
            state,message="failed",str(exc)[:240]
        except Exception:
            state,message="failed","Download interrupted. Check network, service and disk space, then review again."
        with self.lock:
            self.job.update(state=state,detail=message)

    def ollama(self,card):
        tag=card["model"]
        if not card["register"]:
            self.progress(detail="Contacting Ollama")
            if tag in (installed() or {}):
                raise ValueError("This tag was installed elsewhere. Refresh Settings.")
            with _session() as s, s.post(OLLAMA+"pull",json=dict(model=tag,stream=True),
                    stream=True,timeout=(5,90),allow_redirects=False) as r:
                if r.status_code!=200:
                    raise ValueError("Ollama declined the pull. Check the tag and Ollama version.")
                layers={}
                for line in r.iter_lines(chunk_size=128):
                    if not line:
                        continue
                    data=json.loads(line)
                    if data.get("error"):
                        raise ValueError("Ollama could not install this tag. Check the model, connection and disk space.")
                    if data.get("digest"):
                        layers[data["digest"]]=int(data.get("completed",0))
                    self.progress(detail=str(data.get("status","Pulling"))[:70],done=sum(layers.values()))
                    if data.get("status")=="success":
                        break
                else:
                    raise ValueError("Ollama stopped before confirming installation.")
        self.progress(detail="Checking local capabilities")
        if tag not in (installed() or {}) or not compatible(tag):
            raise ValueError("No compatible local chat and vision model found. Any downloaded files remain in Ollama.")
        if tag not in LA.MODELS:
            self.progress(detail="Adding to the model selector")
            LA.register(self.cloud,tag)

    def download(self,card,access):
        key=card["key"]
        root,missing=self.pack(key)
        if str(root)!=card["destination"] or [x["dest"] for x in missing]!=card["files"]:
            raise ValueError("The installed files changed. Review this package again.")
        done=0
        with _download_session() as s:
            for x in missing:
                dest=check_path(root,x)
                self.progress(detail=dest.name)
                dest.parent.mkdir(parents=True,exist_ok=True)
                url=source(key,x["repo"])+("/releases/download/" if key in ("upscale","kokoro") else "/resolve/")+x["revision"]+"/"+x["path"]
                headers={}
                if key in ("ideogram","ltx25"):
                    token=access or os.environ.get("HF_TOKEN")
                    if not token:
                        raise ValueError("Accept the model terms on Hugging Face and enter your read token.")
                    headers["Authorization"]="Bearer "+token
                digest=hashlib.sha256()
                count=0
                temp=None
                try:
                    with s.get(url,headers=headers,stream=True,timeout=(10,60)) as r:
                        if r.status_code!=200 or not r.url.startswith("https://"):
                            raise ValueError("File unavailable. Check access to the source and review the model terms.")
                        with tempfile.NamedTemporaryFile(dir=dest.parent,suffix=".part",delete=False) as f:
                            temp=Path(f.name)
                            for block in r.iter_content(1024**2):
                                count+=len(block)
                                if count>x["bytes"]:
                                    raise ValueError("File size exceeds the verified manifest.")
                                self.progress(done=done+count)
                                digest.update(block)
                                f.write(block)
                    if count!=x["bytes"] or digest.hexdigest()!=x["sha256"]:
                        raise ValueError("File verification failed. Review the model and retry.")
                    self.progress(detail="Verified "+dest.name)
                    # Atomic creation without replacing a user's existing model.
                    if os.name=="nt":
                        os.rename(temp,dest)
                    else:
                        os.link(temp,dest)
                    done+=count
                finally:
                    if temp:
                        temp.unlink(missing_ok=True)
