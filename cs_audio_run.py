"""Sidecar runner client (v4). Each audio engine lives in its own Python venv outside ComfyUI
(default C:/AI/audio_env/<env>), so ComfyUI's own packages (transformers, torch) are never touched.

One job at a time: write job.json, run `<venv python> audio_runners/<engine>_run.py job.json`,
read result.json. The model loads, makes the clip, and the process exits (VRAM is freed).
HF_HUB_OFFLINE=1 is set so a runner can never download anything by surprise.
"""
import json
import os
import subprocess
import sys
import threading
import time
import uuid

try:
    from . import gpu_lane
except ImportError:
    import gpu_lane

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNERS = os.path.join(HERE, "audio_runners")
DEFAULT_ENV_ROOT = os.environ.get("CS_AUDIO_ENV_ROOT") or (r"C:\AI\audio_env" if os.name == "nt" else os.path.expanduser("~/audio_env"))
DEFAULT_MODEL_ROOT = os.environ.get("CS_AUDIO_MODEL_ROOT") or (r"C:\AI\audio_models" if os.name == "nt" else os.path.expanduser("~/audio_models"))
RUNNER_OF = {"voxcpm": "voxcpm_run.py", "indic_parler": "parler_run.py", "omnivoice": "omnivoice_run.py",
             "moss_sfx": "moss_run.py", "sa3_sfx": "sa3_run.py", "check": "check_run.py",
             "elevenlabs": "elevenlabs_run.py", "elevenlabs_sfx": "elevenlabs_run.py"}
ENV_OF = {"voxcpm": "voxcpm", "indic_parler": "parler", "omnivoice": "omni", "moss_sfx": "moss", "sa3_sfx": "sa3",
          "check": "omni", "elevenlabs": "voxcpm", "elevenlabs_sfx": "voxcpm"}
_LOCK = threading.Lock()
STATE = {"busy": False, "engine": "", "since": 0.0}


def roots(settings=None):
    a = ((settings or {}).get("audio_runtime") or {})
    return a.get("env_root") or DEFAULT_ENV_ROOT, a.get("model_root") or DEFAULT_MODEL_ROOT


def env_python(engine, settings=None):
    env_root, _ = roots(settings)
    env = ENV_OF[engine]
    d = os.path.join(env_root, env)
    for c in (os.path.join(d, "Scripts", "python.exe"), os.path.join(d, "bin", "python")):
        if os.path.isfile(c):
            return c
    return None


def manifest(settings=None):
    _, mroot = roots(settings)
    try:
        with open(os.path.join(mroot, "MANIFEST.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def status(engines, settings=None):
    """Which engines are ready: venv present + model folder present (+ manifest status)."""
    _, mroot = roots(settings)
    man = manifest(settings)
    items = man.get("items", man) if isinstance(man, dict) else {}
    out = {}
    for eid, e in engines.items():
        st = {"runtime": e["runtime"], "ready": False, "why": ""}
        if e["runtime"] == "sidecar":
            py = env_python(eid if eid in ENV_OF else "check", settings)
            mdir = os.path.join(mroot, e["model"]) if e.get("model") else ""
            entry = next((v for v in (items.values() if isinstance(items, dict) else []) if isinstance(v, dict) and
                          str(v.get("repo", "")).split("/")[-1].lower() == str(e.get("model", "")).lower()), None)
            if entry and entry.get("status") == "blocked_gated":
                st["why"] = "Gated on Hugging Face: sign in and accept the model's terms, then run the downloader again."
            elif not py:
                st["why"] = f"Python env '{ENV_OF.get(eid, 'omni')}' is not set up yet."
            elif mdir and not os.path.isdir(mdir):
                st["why"] = "Model is not downloaded yet."
            elif entry and entry.get("status") not in (None, "ok"):
                st["why"] = "Download did not finish: " + str(entry.get("note") or entry.get("status"))[:200]
            else:
                st["ready"] = True
        elif e["runtime"] == "cloud":
            st["ready"] = bool(os.environ.get("ELEVENLABS_API_KEY"))
            st["why"] = "" if st["ready"] else "No ELEVENLABS_API_KEY in ComfyUI's environment."
        else:
            st["ready"] = True
            st["why"] = "Runs inside ComfyUI."
        out[eid] = st
    return out


def busy():
    return STATE["busy"]


GPU_FREE = {"elevenlabs", "elevenlabs_sfx"}  # cloud: no local GPU


def run(engine, job, settings=None, work_dir=None, timeout=900, lane_dir=None, h3_busy=None):
    """Run one job in the engine's venv. Raises when another audio job is running.
    Local GPU jobs first take the shared GPU lane (gpu_lane.json in lane_dir); H3 always wins."""
    if engine not in RUNNER_OF:
        raise ValueError("unknown audio engine " + engine)
    py = env_python(engine, settings)
    if not py:
        raise RuntimeError(f"the '{ENV_OF[engine]}' Python env is not set up (run setup_envs.ps1)")
    if not _LOCK.acquire(blocking=False):
        raise RuntimeError("another audio job is running; wait for it to finish")
    STATE.update(busy=True, engine=engine, since=time.time())
    tok = None
    try:
        if engine not in GPU_FREE:
            if not lane_dir:
                raise RuntimeError("no GPU lane folder given")
            tok = gpu_lane.acquire(lane_dir, "audio", job=f"{engine} {job.get('task', '')}".strip(), timeout_s=0,
                                   ttl_s=timeout + 60, h3_busy=h3_busy)
        _, mroot = roots(settings)
        wd = work_dir or os.path.join(os.path.dirname(job["out"]), "_jobs")
        os.makedirs(wd, exist_ok=True)
        jid = uuid.uuid4().hex[:10]
        jf, rf = os.path.join(wd, f"job_{jid}.json"), os.path.join(wd, f"result_{jid}.json")
        job = dict(job, model_root=mroot, result=rf)
        with open(jf, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False, indent=1)
        env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TORCHDYNAMO_DISABLE="1",
                   PYTHONIOENCODING="utf-8", PYTHONUTF8="1", TOKENIZERS_PARALLELISM="false")
        if not engine.startswith("elevenlabs"):
            env.pop("ELEVENLABS_API_KEY", None)  # local runners never see the key
        p = subprocess.run([py, os.path.join(RUNNERS, RUNNER_OF[engine]), jf], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env, cwd=RUNNERS)
        res = {}
        if os.path.isfile(rf):
            with open(rf, encoding="utf-8") as f:
                res = json.load(f)
        if not res.get("ok"):
            tail = (p.stderr or p.stdout or "")[-1200:]
            raise RuntimeError(res.get("error") or ("runner failed: " + tail))
        for x in (jf, rf):
            try:
                os.remove(x)
            except OSError:
                pass
        return res
    finally:
        if tok:
            gpu_lane.release(lane_dir, tok)
        STATE.update(busy=False, engine="", since=0.0)
        _LOCK.release()
