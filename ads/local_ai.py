"""One Studio operation, including all shots of a Direct every shot batch."""
import re
from pathlib import Path
from . import providers as PV, prompter as PM
from . import adaptive_director as AD

INKLING = "inkling-2-mini:26b-a5b-iq4_NL"
MODELS = (PM.MODEL, "qwen4:35b-a3b", INKLING)
FREE = {"in": 0, "out": 0}


def valid_tag(tag):
    return tag==INKLING or (isinstance(tag,str) and "cloud" not in tag and "remote" not in tag and
            bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}(?:\.[a-z0-9_-]+)*:[a-z0-9][a-z0-9_.-]{0,62}",tag))
            and len(tag)<=128 and ".." not in tag)


def models(cloud):
    if not getattr(cloud,"settings_path",None):
        return MODELS
    data=PV._read(Path(cloud.settings_path).with_name("local-models.json"),[])
    extras=[tag for tag in data if valid_tag(tag) and tag not in MODELS] if isinstance(data,list) else []
    return (*MODELS,*dict.fromkeys(extras))


def register(cloud,tag):
    if not valid_tag(tag):
        raise ValueError("Invalid local model tag.")
    if tag not in models(cloud):
        PV._write(str(Path(cloud.settings_path).with_name("local-models.json")),[*models(cloud)[len(MODELS):],tag])


def memory_snapshot():
    """Free physical memory now. Keep model selection independent of this estimate."""
    try:
        import psutil
        import torch
        if not torch.cuda.is_available():
            return None
        free,total=torch.cuda.mem_get_info()
        ram=psutil.virtual_memory()
        gib=1024**3
        snapshot=dict(vram_free=round(free/gib,1),vram=round(total/gib,1),
                      ram_free=round(ram.available/gib,1),ram=round(ram.total/gib,1))
        import sys
        if sys.platform=="win32":
            import ctypes
            # MEMORYSTATUSEX. Available physical RAM can mask a tight commit limit.
            status=(ctypes.c_ulonglong*8)()
            status[0]=ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            snapshot["commit_free"]=round(status[4]/gib,1)
        return snapshot
    except (ImportError,RuntimeError,AttributeError,OSError):
        return None


def inkling_options(memory):
    """Keep the looped 26B model out of shared GPU memory on 16 GB laptops."""
    if not memory:
        return {}
    if memory.get("commit_free",100)<24:
        raise RuntimeError("Inkling needs more free Windows memory. Close other models or select Qwen 3.5.")
    if 14<=memory["vram"]<=18:
        if memory["vram_free"]<10 or memory["ram_free"]<9:
            raise RuntimeError("Free the rendering GPU and system memory before starting Inkling.")
        return dict(num_gpu=12)
    return {}


def inkling_prompt(system,schema):
    # Ollama constrains decoding but the model also needs to see each field's purpose.
    import json
    fields=json.dumps(schema,ensure_ascii=False,separators=(",",":"))
    return system+"\nReturn a JSON object. Write concrete observations in evidence fields. If uncertain, say why. "+(
        "Required response schema "+fields if len(fields)<=2400 else "")


def check_inkling_evidence(answer):
    """Reject the blank or punctuation-only evidence seen in local vision trials."""
    if isinstance(answer,dict):
        for key,value in answer.items():
            if key=="evidence" and isinstance(value,str) and not any(c.isalnum() for c in value):
                raise RuntimeError("Inkling returned no visual evidence. Review the shot manually or select Qwen 3.5.")
            check_inkling_evidence(value)
    elif isinstance(answer,list):
        for item in answer:
            check_inkling_evidence(item)


def preferences(cloud):
    saved = cloud.settings().get("local_ai", {})
    adaptive=saved.get("adaptive") is True
    if saved.get("model") in AD.PROFILES:
        return dict(model=saved["model"],adaptive=saved["model"]==AD.AUTO,fallback=saved.get("fallback",True) is True)
    return {"model": saved.get("model") if not adaptive and saved.get("model") in models(cloud) else PM.MODEL,
            "adaptive":adaptive,
            "fallback": saved.get("fallback", True) is True}


def configure(cloud, body, status):
    model, fallback = body.get("model"), body.get("fallback")
    adaptive=body.get("adaptive",False)
    if model in AD.PROFILES:
        if type(fallback) is not bool or model not in status().get("available",[]):
            raise ValueError("Check the installed local director and fallback setting.")
        return cloud.choose_local(model,fallback,model==AD.AUTO)
    if (model not in models(cloud) or type(fallback) is not bool or type(adaptive) is not bool
            or adaptive and model!=PM.MODEL):
        raise ValueError("Choose a supported local model and fallback setting.")
    if (adaptive or model != preferences(cloud)["model"]) and model not in status().get("available", []):
        raise ValueError("Install this model in Ollama before selecting it.")
    cloud.choose_local(model, fallback, adaptive)


class Writer:
    """Bind the cloud price confirmation and keep fallback local for the rest of this operation."""
    def __init__(self, cloud, infer):
        self.cloud, self.infer = cloud, infer
        self.pref = preferences(cloud)
        self.last = None
        self.fallback = False

    def active(self):
        act = self.cloud.active()
        if act:
            return act
        pref=preferences(self.cloud)
        if pref["model"] in AD.PROFILES:
            return dict(provider="local",provider_name="Studio",maker="Studio",model=pref["model"],name=pref["model"],price=FREE)
        model = "Adaptive Qwen" if pref["adaptive"] else pref["model"]
        return dict(provider="local", provider_name="Ollama", maker="Ollama",
                    model=model, name=model, price=FREE)

    def card(self, system, user, out_tokens, schema=None):
        act = self.active()
        if act["provider"] != "local":
            return self.cloud.card(system, user, out_tokens, schema)
        return dict(act, tokens_in=PV.tokens_about(system) + PV.tokens_about(user),
                    tokens_out=out_tokens, cost=0)

    def ask(self, what, system, user, schema, max_tokens=PV.ANSWER_TOKENS, expect=None, images=None):
        act = self.active()
        if expect and tuple(expect) != PV.Cloud.shown(act):
            raise PV.ProviderError(PV.CHANGED + " Nothing was sent.")
        if act["provider"] != "local" and not self.fallback:
            before = self.cloud.last
            try:
                return self.cloud.ask(what, system, user, schema, max_tokens, expect=expect, images=images)
            except PV.Exhausted as exc:
                if exc.sent or exc.usage or not self.pref["fallback"]:
                    raise
                self.fallback = True
            finally:
                if self.cloud.last is not before:
                    self.last = self.cloud.last
        if preferences(self.cloud) != self.pref:
            raise PV.ProviderError("Local AI settings changed. Review the request again.")
        # Paid prompts carry a long handbook as a separate prefix. Keep the task
        # rules and the complete user text, including the visual continuity brief.
        if isinstance(system, (tuple, list)):
            system = system[-1]
        model = self.pref["model"]
        try:
            extra={}
            if self.pref["adaptive"]:
                extra["adaptive_task"]=("vision" if images else "planning" if what=="plan the film" else "direction")
            result = self.infer(system, user, schema, images=images, planning=what == "plan the film",
                                creative=True, expected_model=model,**extra)
        except Exception as exc:
            why = "Cloud credits or quota exhausted. " if self.fallback else ""
            raise PV.ProviderError(f"{why}Local {model} could not finish. {exc}") from exc
        stats=result[1] if isinstance(result,tuple) and len(result)>1 and isinstance(result[1],dict) else {}
        if stats.get("model") in (*MODELS,*AD.PROFILES):
            model=stats["model"]
        self.last = dict(provider="local", provider_name="Studio" if model in AD.PROFILES else "Ollama", name=model,
                         model=model, cost=0, fallback=self.fallback)
        if stats.get("route"):
            self.last["route"]=stats["route"]
        return result[0] if isinstance(result, tuple) else result

    def chat_fn(self, what, max_tokens, expect):
        if max_tokens == "most":
            max_tokens = int((self.active().get("info") or {}).get("max_out") or PV.ANSWER_TOKENS)
        return lambda system, user, schema: self.ask(what, system, user, schema, max_tokens, expect)
