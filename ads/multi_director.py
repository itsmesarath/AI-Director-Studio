"""Local multi-model agent. Explicit actions stay with Studio's validated proposals."""
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
import urllib.request

from . import local_ai as LA, rainrun

ROOT=Path(os.environ.get("ADS_DIRECTOR_MODELS","C:/AI/DirectorModels"))
NEM="NVIDIA-Nemotron-3.5-Decision-8B-NVFP4"
SABI="sabi-noema-1.5-GGUF"
SERVER=ROOT/"loopres"/"llama-server.exe"
WEIGHTS=ROOT/SABI/"sabi-noema-1.5-Q4_K_M.gguf"
VISION=ROOT/SABI/"mmproj-sabi-noema-1.5-F16.gguf"
HIDDEN=getattr(subprocess,"CREATE_NO_WINDOW",0)
TOOLS={
    "garment_fit":"Inspect physical proportions, clothing shape, fold height, limb placement and accessory contact.",
    "sequence_match":"Compare the color of a shirt or footwear with other approved shots of the same costume.",
    "character_regions":"Check separate regions such as exposed skin, the wet patch and adjacent wardrobe details.",
    "scene_memory":"Inspect the physical environment, viewpoint, background landmarks and location geometry.",
    "film_memory":"Look up planned story events, character facts or continuity decisions from the script.",
    "answer":"Creative advice or other requests, including generation, multi-step work or actions outside these checks.",
}
QUESTION="Which single Studio tool best serves the filmmaker's request? Choose answer when none fits."
FRAMING=("Treat the image edges as fixed. "
         "In the observation, name only what is visible in the supplied crop. "
         "Explicitly identify any important scripted detail outside the crop as off-screen. "
         "A still cannot prove a change over time. "
         "In all direction and preservation advice, restrict movement and continuity anchors to visible subjects inside the existing composition. "
         "Keep later beats and off-screen subjects out of the frame.")

def decision_request(p,sid,message):
    sh=p["shots"][sid]
    state=dict(shot=sid,title=sh.get("title",""),opening=sh.get("opens","")[:340],request=message)
    return dict(state=state,question=QUESTION,options=TOOLS)


@contextlib.contextmanager
def lane(runner,title):
    try:
        from .. import gpu_lane
    except ImportError:
        import gpu_lane
    try:
        with gpu_lane.lane(runner.lane_dir(),"director",job=title,timeout_s=0,ttl_s=480,
                           h3_busy=lambda:rainrun._rendering(runner)):
            yield
    except gpu_lane.LaneBusy as exc:
        raise ValueError("The GPU is busy. Finish the current render before using the Director.") from exc


def decisions(runner,requests):
    if not (ROOT/NEM/"model.safetensors").is_file():
        raise ValueError("Nemotron Decision is unavailable.")
    with lane(runner,"Nemotron · tool selection"):
        result=subprocess.run([os.environ.get("ADS_VISION_PYTHON") or sys.executable,
                               str(Path(__file__).with_name("decision_worker.py")),str(ROOT/NEM)],
                              input=json.dumps(requests),capture_output=True,encoding="utf-8",errors="replace",
                              timeout=150,creationflags=HIDDEN)
        if result.returncode:
            raise RuntimeError("Nemotron could not start. Check the model files and free at least 9 GiB of VRAM.")
        return json.loads(result.stdout)


class _LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kw):
        raise ValueError("Unexpected redirect from the local model.")


@contextlib.contextmanager
def sabi_server(runner,vision=False,logfile=None):
    """Own a short-lived, authenticated loopback process for one GPU lease."""
    import tempfile
    if not SERVER.is_file() or not WEIGHTS.is_file() or (vision and not VISION.is_file()):
        raise ValueError("Install Sabi-Noema, its LoopRes runtime and vision projector first.")
    with lane(runner,"Sabi-Noema 1.5"), tempfile.TemporaryDirectory() as work:
        mem=LA.memory_snapshot()
        if not mem or mem["vram_free"]<12.5 or mem["ram_free"]<9 or mem.get("commit_free",100)<19:
            raise ValueError("Sabi needs 12.5 GiB free GPU memory, 9 GiB free RAM and 19 GiB commit headroom.")
        # Leave room for the projector and the recurrent model's compute buffers.
        layers=38 if mem["vram_free"]>=14 else 32
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=str(sock.getsockname()[1])
        key=secrets.token_urlsafe(32)
        env={k:v for k,v in os.environ.items() if not k.upper().startswith("LLAMA_")}
        env["LLAMA_API_KEY"]=key
        addr="http://127.0.0.1:"+port
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_LocalOnly())
        def send(path,data=None,timeout=2):
            req=urllib.request.Request(addr+path,None if data is None else json.dumps(data).encode(),
                headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
            with opener.open(req,timeout=timeout) as response:
                return json.load(response)
        def chat(system,user,schema,images=None,max_tokens=512):
            if images and not vision:
                raise ValueError("Vision is disabled for this request.")
            content=([dict(type="image_url",image_url=dict(url="data:image/jpeg;base64,"+im))
                     for im in images]+[dict(type="text",text=user)]) if images else user
            body=dict(model="sabi-noema",messages=[dict(role="system",content=system),
                      dict(role="user",content=content)],temperature=0,seed=431,stream=False,
                      max_tokens=max_tokens,response_format=dict(type="json_schema",
                      json_schema=dict(name="director",strict=True,schema=schema)))
            r=send("/v1/chat/completions",body,timeout=220)
            choice=r["choices"][0]
            if choice.get("finish_reason")!="stop":
                raise ValueError("Sabi ran out of room. Ask for a shorter answer.")
            return json.loads(choice["message"]["content"])
        args=[str(SERVER),"--host","127.0.0.1","--port",port,"--offline","--no-webui","--no-slots",
              "--no-warmup","--jinja","--reasoning","off","-np","1","-ngl",str(layers),"-c","12288","--cache-ram","0",
              "-b","512","-ub","128","-lv","4","-t","6","--fit","off","-m",str(WEIGHTS),
              "--alias","sabi-noema"]+(["--mmproj",str(VISION)] if vision else ["--no-mmproj"])
        log=Path(logfile or Path(work)/"server.log")
        with log.open("wb") as stream:
            proc=subprocess.Popen(args,cwd=SERVER.parent,env=env,stdout=stream,stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL,creationflags=HIDDEN)
            try:
                deadline=time.monotonic()+120
                while proc.poll() is None and time.monotonic()<deadline:
                    try:
                        if send("/health").get("status")=="ok":
                            break
                    except OSError:
                        pass
                    time.sleep(.4)
                else:
                    raise RuntimeError("Sabi could not start. Check the CUDA runtime and available memory.")
                if not re.search(r"loopres\s*=\s*R=2\b",log.read_text(errors="replace")):
                    raise ValueError("Sabi's LoopRes layers were not detected. Check the patched runtime.")
                yield chat
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=12)


def opening_brief(message,p):
    """A locked opening is one composition. Later choreography can contradict it."""
    ids=set(re.findall(r"\bS\d+\b",message.upper()))
    if len(ids)!=1 or not ids.issubset(p["shots"]):
        return
    if (not re.search(r"\b(opening|first frame|still)\b",message,re.I)
            or not re.search(r"\b(keep|lock|preserve|hold|maintain)\b.{0,30}\b(crop|framing|composition|camera fixed)\b",message,re.I)
            or not re.search(r"\b(suggest|advice|how (can|could|would)|idea[s]?)\b",message,re.I)):
        return
    sid=ids.pop()
    opening=p["shots"][sid].get("opens","")
    if opening:
        return dict(shot=sid,opening=opening[:600])


def inventory():
    return dict(nemotron=all((ROOT/NEM/f).is_file() for f in ("model.safetensors","config.json","tokenizer.json")),
                sabi=all(f.is_file() for f in (SERVER,WEIGHTS,VISION)))


def validate(result,schema):
    """Studio chat and inspection use a closed, flat JSON object."""
    props=schema["properties"]
    if (not isinstance(result,dict) or not set(schema.get("required",[]))<=result.keys()
            or (not schema.get("additionalProperties",True) and result.keys()-props.keys())):
        raise ValueError("Sabi returned incomplete fields.")
    for key,spec in props.items():
        if key not in result:
            continue
        if (type(result[key]) is not {"string":str,"boolean":bool,"integer":int}.get(spec.get("type"))
                or ("enum" in spec and result[key] not in spec["enum"])):
            raise ValueError("Sabi returned an invalid choice.")
    return result


class Director:
    """Per-message dispatch. Only a proposed check can come from the classifier."""
    def __init__(self,mode,runner,routes):
        if mode not in ("studio","team","sabi"):
            raise ValueError("Choose a local Director mode.")
        self.mode,self.runner,self.routes=mode,runner,routes

    def choose(self,root,p,message):
        if self.mode!="team":
            return
        ids=set(re.findall(r"\bS\d+\b",message.upper()))
        if len(ids)!=1 or not ids.issubset(p["shots"]):
            return
        sid=ids.pop()
        label="Nemotron Decision"
        try:
            row=decisions(self.runner,[decision_request(p,sid,message)])["results"][0]
            key=row["choice"]
            confident=key in TOOLS and .70<=row["scores"][key]<=1
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,KeyError,IndexError,TypeError):
            self.routes.append(dict(model=label,reason="Unavailable, continuing with local chat"))
            return
        if not confident or key=="answer":
            self.routes.append(dict(model=label,reason="Passed to local chat"))
            return
        from . import scene_memory
        if key in ("sequence_match","character_regions","garment_fit") and not scene_memory.latest(root,p,sid):
            self.routes.append(dict(model=label,reason="No current 3D match, using chat"))
            return
        if key=="scene_memory" and not scene_memory.place(p,sid):
            self.routes.append(dict(model=label,reason="No approved location, using chat"))
            return
        self.routes.append(dict(model=label,reason="Suggested a review for "+sid))
        return dict(model=label,action="agent",tool=key,shot=sid,created=p["created"],rev=p["rev"],
                    reply=sid+" · "+TOOLS[key],scope="shot",draft="",build=False)

    def infer(self,local,task,system,user,schema,**kw):
        if kw.get("images") and "observation" in schema.get("properties",{}):
            system+="\n"+FRAMING
        use_sabi=self.mode=="sabi" or (self.mode=="team" and task=="reasoning" and not kw.get("images"))
        if use_sabi:
            images=kw.get("images")
            try:
                with sabi_server(self.runner,bool(images)) as chat:
                    result=validate(chat(system,user,schema,images),schema)
                return result,dict(route=dict(model="Sabi-Noema 1.5",reason="Image review" if images else "Direction"))
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,KeyError,IndexError,TypeError) as exc:
                if self.mode=="sabi":
                    if isinstance(exc,ValueError) and not isinstance(exc,json.JSONDecodeError):
                        raise
                    raise ValueError("Sabi could not complete this request. Try a shorter prompt or Studio mode.") from exc
                self.routes.append(dict(model="Sabi-Noema 1.5",reason="Request failed, using local fallback"))
        result=local(system,user,schema,**kw)
        if self.mode=="team" and not (isinstance(result,tuple) and len(result)>1 and
                                     isinstance(result[1],dict) and result[1].get("route")):
            self.routes.append(dict(model=kw.get("expected_model") or "Local",reason=task.capitalize()))
        return result
