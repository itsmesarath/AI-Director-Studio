"""Bounded local review retries and opt-in continuity priorities shared across films."""
import re
import threading
import time
from pathlib import Path
from . import project as P


def diagnose(message):
    for pattern,category,advice in (
        ("out of memory|cuda error|vram|allocation failed","GPU memory","Release other GPU workloads and check production resource settings."),
        ("disk full|no space|not enough space","Storage","Free space on the project drive before resuming."),
        ("changed|stale|conflict","Changed inputs","Refresh the project and confirm the current version."),
        ("missing.*(node|model)|engine|checkpoint|ideogram|no model","Engine setup","Check engine availability, required nodes and model files in Settings."),
        ("queue|already running|busy|lost run","Render queue","Check Runs for an active or completed job before starting another."),
        ("timeout|timed out|connection (reset|refused)|temporarily unavailable","Connection","Check the local service and Runs. A timed-out job may still be running."),
        ("ollama|local (ai|vision|review)|reviewer","Local reviewer","Check the selected Ollama model and retry the check."),
        ("reference|design|missing file|file not found","Source material","Check the linked Library approvals and source files.")):
        if re.search(pattern,str(message),re.I):
            return category+" · "+advice
    return ""


def read_only(fn,*args,**kwargs):
    """Only call with idempotent local inference. Never submit or collect renders here."""
    try:
        return fn(*args,**kwargs)
    except Exception as exc:
        cause=exc
        for _ in range(5):
            if (getattr(cause,"reason",None)=="timeout" or isinstance(cause,(TimeoutError,ConnectionResetError,ConnectionAbortedError))
                    or getattr(cause,"code",None) in (502,503,504)):
                break
            cause=cause.__cause__ or (None if cause.__suppress_context__ else cause.__context__)
            if cause is None:
                raise
        else:
            raise
    time.sleep(.65)
    return fn(*args,**kwargs)


CHECKS={
    "hands":("Hands and grip","Check finger anatomy, wrist continuity and which hand grips each object.","hand|wrist|grip|finger|thumb|hold|held"),
    "wardrobe":("Wardrobe","Match clothing, sleeves and footwear to the correct character and age.","shirt|dress|sleeve|coat|boot|shoe|cuff|uniform|wardrobe|costume|clothing"),
    "props":("Prop orientation","Check the directed state, orientation, attachment and contact points of props.","umbrella|prop|handle|lamp|inverted|upside down|orientation"),
    "scale":("Character scale","Compare age and relative heights at equal depth. Allow for perspective.","tall|shorter|height|scale|size|proportion|younger|older"),
    "camera":("Camera and framing","Check framing, angle and screen direction against the requested view.","camera|framing|angle|close.up|zoom|screen direction"),
}
_LOCK=threading.Lock()


def memory(root):
    from .automatic_review import _read
    data=_read(Path(root)/".director-checks.json")
    return [k for k in CHECKS if data.get(k) is True]


def choices(root,text=""):
    enabled=memory(root)
    return [dict(id=k,label=v[0],enabled=k in enabled,suggested=bool(re.search(v[2],text,re.I))) for k,v in CHECKS.items()]


def update(root,p,b):
    from .automatic_review import _write
    key=b.get("check")
    if type(b.get("enabled")) is not bool or not isinstance(key,str) or key not in CHECKS:
        raise ValueError("Choose a continuity check.")
    if p["rev"]!=b.get("rev"):
        raise P.Conflict("Refresh the film first.")
    with _LOCK:
        active=dict.fromkeys(memory(root),True)
        if b["enabled"]:
            active[key]=True
        else:
            active.pop(key,None)
        _write(Path(root)/".director-checks.json",active)
        return dict(checks=choices(root))


def attention(root,brief):
    active=memory(root)
    if active:
        brief["filmmaker_priorities"]=[CHECKS[k][1] for k in active]


def latest(root,p,sid,*,motion=False):
    from .runlog import read
    if sid not in p["shots"]:
        raise ValueError("Choose a shot from this film.")
    for r in reversed(read(root,p["name"])):
        target=r.get("target")
        if not isinstance(target,dict) or target.get("id")!=sid or target.get("kind") not in ("still","clip"):
            continue
        if motion and (target["kind"]!="clip" or (r.get("visual_repair") or {}).get("reason")!="director note"):
            continue
        return r


def shot_status(root,p,sid):
    run=latest(root,p,sid)
    if not run:
        return f"{sid} · No recorded still or clip render."
    state=run.get("status")
    label=f"{sid} · Latest {run['target']['kind']} render · {state}"
    if state=="failed":
        return label+"\n"+(diagnose(run.get("error")) or "Open Runs for the recorded error and review the inputs before retrying.")
    if state in ("queued","running"):
        return label+"\nCheck Runs before starting another render."
    return label
