"""Task selection for local inference only. Explicit model choices always win."""
import re
import time
from . import local_ai as LA

SMALL,LARGE=LA.MODELS[:2]
BACKOFF=600
_retry_after=0


def agent_choice(model,status,memory):
    """A deliberate single-message trial, independent of automatic scheduling."""
    if model!=LARGE or model not in status.get("available",[]):
        raise ValueError("Install Qwen 4 35B locally in Model Center to try this option.")
    if (not memory or memory.get("commit_free",100)<30 or memory["ram_free"]<12
            or memory["vram_free"]<10 or memory["ram_free"]+memory["vram_free"]<25):
        raise ValueError("Not enough verified free memory for Qwen 4. Finish renders or use the usual model.")
    return model


def task(request):
    if "inspect" in request:
        return "vision"
    if "issue" in request:
        return "correction"
    text=str(request.get("message",""))
    if len(text)>260 or re.search(
        r"\b(script|screenplay|story|brief|rewrite|plan|treatment|character arc|motivation|dialogue|"
        r"beats?|themes?|emotion\w*|relationship\w*|develop|analyse|analyze|reason|explain|"
        r"why|compare|across|continuity|handoff|transfers?)\b",text,re.I):
        return "reasoning"
    return "quick"


def route(status,work,memory=None):
    if status["model"] in LA.AD.PROFILES:
        return LA.AD.select(status["model"],work=="vision",memory,status.get("available",[]))
    if not status.get("adaptive"):
        return status["model"],"Fixed model"
    if work not in ("planning","reasoning","direction"):
        return SMALL,"Fast local checks" if work=="vision" else "Quick local task"
    if LARGE not in status.get("available",[]):
        return SMALL,"Qwen 4 unavailable"
    if _retry_after>time.monotonic():
        return SMALL,"Qwen 4 cooling down after a failed request"
    if not memory:
        return SMALL,"Memory readings unavailable"
    # Leave room for Windows, the application and the active context. This is
    # a conservative scheduling policy, not a guarantee of how Ollama splits weights.
    if "commit_free" in memory and memory["commit_free"]<12:
        return SMALL,"Limited Windows commit headroom"
    if memory["vram_free"]<10 or memory["ram_free"]<12 or memory["ram_free"]+memory["vram_free"]<36:
        return SMALL,"Limited free memory"
    return LARGE,"Film planning" if work=="planning" else "Detailed film direction"


def run(status,work,call,refresh,error_type,memory=None):
    """A failed model may retry only the same local inference, never the Studio operation."""
    global _retry_after
    model,why=route(status,work,memory)
    try:
        answer,stats=call(model)
    except error_type as exc:
        if not (status.get("adaptive") and model==LARGE and
                getattr(exc,"reason","") in ("timeout","offline","invalid")):
            raise
        fresh=refresh()
        if not fresh.get("adaptive") or fresh.get("model")!=status["model"] or SMALL not in fresh.get("available",[]):
            raise
        _retry_after=time.monotonic()+BACKOFF
        model,why=SMALL,"Qwen 4 could not finish · "+exc.reason
        answer,stats=call(model)
    if status.get("adaptive"):
        stats=dict(stats,model=model,route=dict(task=work,model=model,reason=why))
    return answer,stats
