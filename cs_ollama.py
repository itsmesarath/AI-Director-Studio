"""Optional 'Improve wording (local AI)' step. Runs only on the user's click, only when
ComfyUI's queue is idle, and only against an Ollama server the user started. It never
starts Ollama and never changes shot sizes, angles, moves or lengths."""
import json
import re
import urllib.error
import urllib.request

OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"
TEXT_FIELDS = ("title", "action", "beat", "emotion", "eye_trace", "move_reason")
TIMEOUT_S = 90

SYSTEM = (
    "You are a film director's assistant. You get a planned shot list as JSON. Rewrite only the text fields "
    "title, action, beat, emotion, eye_trace and move_reason so each shot reads as concrete, filmable direction: "
    "what physically moves, one small body action, one sound or visual detail. Keep the same shot ids and order. "
    "Never change size, angle, move, length or function. Describe only what is seen and heard. "
    "Plain words, present tense, no adjectives like cinematic, epic, stunning, beautiful, masterpiece. "
    "Return JSON: {\"shots\": [{\"id\": ..., \"title\": ..., \"action\": ..., \"beat\": ..., \"emotion\": ..., "
    "\"eye_trace\": ..., \"move_reason\": ...}]}"
)


class ImproveError(Exception):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def _post(url, body, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def reachable(base=OLLAMA_URL, timeout=2):
    try:
        with urllib.request.urlopen(base + "/api/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def validate(planned, answer, banned=()):
    """Merge the model's text into the planned shots. Raises ImproveError('invalid') on a bad answer."""
    if not isinstance(answer, dict) or not isinstance(answer.get("shots"), list):
        raise ImproveError("invalid", "The answer did not fit the plan; nothing changed.")
    by_id = {a.get("id"): a for a in answer["shots"] if isinstance(a, dict)}
    if set(by_id) != {s["id"] for s in planned}:
        raise ImproveError("invalid", "The answer did not fit the plan; nothing changed.")
    out, changed = [], []
    pat = re.compile(r"\b(" + "|".join(re.escape(b) for b in banned) + r")\b", re.I) if banned else None
    for s in planned:
        a = by_id[s["id"]]
        n = dict(s)
        diff = {}
        for k in TEXT_FIELDS:
            v = a.get(k)
            if not isinstance(v, str) or not v.strip():
                continue
            v = re.sub(r"\s+", " ", v).strip()[:900]
            if pat:
                v = re.sub(r"\s{2,}", " ", pat.sub("", v)).strip()
            if v != s.get(k, ""):
                diff[k] = {"before": s.get(k, ""), "after": v}
                n[k] = v
        if diff:
            n["planner"] = dict(s.get("planner") or {}, source="ollama")
            changed.append({"id": s["id"], "fields": diff})
        out.append(n)
    return out, changed


def improve(shots, idea="", model=None, banned=(), base=OLLAMA_URL, timeout=TIMEOUT_S):
    if not reachable(base):
        raise ImproveError("offline", "Local AI is not running. Start Ollama yourself, or keep this plan.")
    slim = [{k: s.get(k, "") for k in ("id", "size", "angle", "move", "function", "length_s") + TEXT_FIELDS} for s in shots]
    body = {"model": model or DEFAULT_MODEL, "stream": False, "format": "json", "keep_alive": 0,
            "options": {"temperature": 0.4},
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": json.dumps({"idea": idea, "shots": slim}, ensure_ascii=False)}]}
    try:
        r = _post(base + "/api/chat", body, timeout)
    except urllib.error.HTTPError as e:
        raise ImproveError("offline", f"Local AI answered with an error ({e.code}). Is the model '{body['model']}' installed?")
    except Exception as e:  # timeout, connection reset
        if "timed out" in str(e).lower():
            raise ImproveError("timeout", f"No answer in {timeout} s. Nothing changed.")
        raise ImproveError("offline", "Local AI is not running. Start Ollama yourself, or keep this plan.")
    try:
        answer = json.loads((r.get("message") or {}).get("content") or "{}")
    except Exception:
        raise ImproveError("invalid", "The answer did not fit the plan; nothing changed.")
    return validate(shots, answer, banned)
