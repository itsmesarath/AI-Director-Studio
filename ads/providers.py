"""The cloud AIs the Studio can write with: Claude (Anthropic), OpenAI and Gemini (Google).

Three things for each: is a key there, which models does the key reach (asked from the provider, newest first), and
one request that returns one JSON answer with the tokens it used. Cloud (below) joins them to the Studio's settings
and its spend log.

Rules this file keeps:
- Nothing here runs by itself. Every request is started by a button that shows the model and what it costs.
- A key lives in the environment only (this process, and the Windows user environment so it is still there after a
  restart). It is never written to a Studio file, never logged, never sent back to the page, never put in a URL.
- A key is kept only after the provider accepted it.
- Nothing retries.

Plain HTTPS with the standard library, on purpose: ComfyUI's own Python has none of the three SDKs, and nothing may
be installed into it. The Claude requests follow Anthropic's Messages API as documented for API version 2026-10-21.
"""
import http.client
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
import uuid

PROVIDERS = {
    "claude": {"name": "Claude", "maker": "Anthropic", "env": ("ANTHROPIC_API_KEY",), "keys_at": "platform.claude.com, under API keys"},
    "openai": {"name": "OpenAI", "maker": "OpenAI", "env": ("OPENAI_API_KEY",), "keys_at": "platform.openai.com, under API keys"},
    "gemini": {"name": "Gemini", "maker": "Google", "env": ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "keys_at": "aistudio.google.com, under Get API key"},
}
ORDER = ("claude", "openai", "gemini")

CLAUDE_VERSION = "2026-10-21"
CLAUDE_EFFORT = "high"  # set by name: Claude Opus 5.5 would otherwise run at medium
# Models on which Anthropic's safety checks can decline a request. With this on, Anthropic answers with another of its
# models inside the same call instead of stopping (billed at that model's rate).
CLAUDE_FALLBACK_BETA = "server-side-fallback-2026-07-01"
CLAUDE_FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")

# US dollars for a million tokens in and out, from Anthropic's price list as read on PRICES_AS_OF. Prices change:
# the page says where each figure comes from, and a price can be typed over in Settings.
# A third figure is the price of a million tokens read from the cache, for the models where it is not a tenth of the
# input price (checked against Anthropic's price list on 2026-11-17: every other model reads at a tenth).
PRICES_AS_OF = "2026-11-03"
CLAUDE_PRICES = {
    "claude-fable-5-2": (8.0, 40.0, 0.20), "claude-mythos-5-2": (8.0, 40.0, 0.20), "claude-fable-5-1": (10.0, 50.0, 0.25), "claude-mythos-5-1": (10.0, 50.0, 0.25),
    "claude-fable-5": (10.0, 50.0), "claude-mythos-5": (10.0, 50.0), "claude-opus-5-5": (4.0, 20.0, 0.20), "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0), "claude-opus-4-7": (5.0, 25.0), "claude-opus-4-6": (5.0, 25.0), "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-sonnet-5": (2.0, 10.0), "claude-sonnet-4-6": (3.0, 15.0), "claude-haiku-5-5": (0.10, 0.50), "claude-haiku-4-5": (1.0, 5.0),
}
CACHE_READ, CACHE_WRITE = 0.1, 1.25  # of the input price: reading from the cache when the list gives no figure, and writing to it
# A request whose prompt is longer than this many tokens (cache reads and writes counted) is billed at these prices throughout.
CLAUDE_LONG_PROMPT = {"claude-haiku-5-5": {"tokens": 100000, "in": 0.50, "out": 2.50}}

ANSWER_TOKENS = 16000  # room for one answer; a request that asks for less says so
TIMEOUT = 600
MODELS_KEEP = 600  # seconds a model list is remembered before it is asked for again


class ProviderError(RuntimeError):
    """Something the person can read and act on. Never holds a key.
    `usage` is set when the provider answered and charged for it, though the answer could not be used.
    `sent` is set when a paid request went out and no whole answer came back: it may have been charged all the same.
    `cost` is what the spend log has for it, once Cloud.ask has written the line."""

    def __init__(self, text, usage=None, model=None, sent=False):
        super().__init__(text)
        self.usage, self.model, self.sent, self.cost = usage, model, bool(sent), None


class Exhausted(ProviderError):
    """Explicit refusal for lack of credits. No partial answer or ambiguous charge."""


# ---------------------------------------------------------------- keys
def clean_key(value):
    v = str(value or "").strip()
    if not v:
        raise ValueError("Paste the key first.")
    if re.search(r"\s", v) or len(v) < 12 or len(v) > 512 or not v.isprintable():
        raise ValueError("That does not look like a key: it should be one unbroken run of letters, digits and dashes.")
    return v


class MemoryKeys:
    """Keys held in memory only: for tests and the dev server."""

    def __init__(self, start=None):
        self._k = dict(start or {})

    def get(self, provider):
        return self._k.get(provider, "")

    def source(self, provider):
        return "kept in memory while this server runs" if self.get(provider) else ""

    def set(self, provider, value):
        self._k[provider] = value
        return False  # not kept after a restart

    def clear(self, provider):
        self._k.pop(provider, None)


def _windows_env(name, value):
    """Write (or, with None, remove) one variable in the Windows user environment. True when it is done."""
    try:
        import winreg
    except ImportError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
            if value is None:
                try:
                    winreg.DeleteValue(k, name)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        try:  # tell running programs the environment changed, so one started later sees the key
            import ctypes
            res = ctypes.c_ulong()
            ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, ctypes.byref(res))
        except Exception:
            pass
        return True
    except OSError:
        return False


def _windows_env_read(name):
    """One variable from the Windows user environment, or "". Read straight from where Windows keeps it, because a
    program started by one that was already running does not see a variable set since (found 2026-11-15: ComfyUI
    restarted from an older session came up with Claude not connected, though the key was there)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return str(winreg.QueryValueEx(k, name)[0] or "").strip()
    except (ImportError, OSError):
        return ""


class EnvKeys:
    """Keys in the environment: this process, and the Windows user environment so they outlast a restart.
    `persist` and `stored` stand in for the two functions that touch the Windows account. Without them the real ones
    are used, looked up when they are called (not when this class is read), so a test can put stand-ins in their place
    for every EnvKeys there is."""

    def __init__(self, persist=None, stored=None):
        self._persist_fn, self._stored_fn = persist, stored

    def _persist(self, name, value):
        return (self._persist_fn or _windows_env)(name, value)

    def _stored(self, name):
        return (self._stored_fn or _windows_env_read)(name)

    def _found(self, provider):
        for name in PROVIDERS[provider]["env"]:
            v = os.environ.get(name, "").strip()
            if v:
                return name, v
        for name in PROVIDERS[provider]["env"]:  # not in this process: is it in the Windows account?
            v = self._stored(name)
            if v:
                os.environ[name] = v
                return name, v
        return "", ""

    def get(self, provider):
        return self._found(provider)[1]

    def source(self, provider):
        name = self._found(provider)[0]
        return f"{name} in the environment of your Windows account" if name else ""

    def set(self, provider, value):
        name = PROVIDERS[provider]["env"][0]
        os.environ[name] = value
        return bool(self._persist(name, value))

    def clear(self, provider):
        name = PROVIDERS[provider]["env"][0]  # only the one the Studio writes; a key you set yourself under another name stays
        os.environ.pop(name, None)
        self._persist(name, None)


# ---------------------------------------------------------------- the wire
def http_json(method, url, headers, body=None, timeout=TIMEOUT):
    """One HTTPS request. Returns (status, parsed JSON). Raises ProviderError when the provider cannot be reached."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hd = {"User-Agent": "AIDirectorStudio/1", "Accept": "application/json"}
    hd.update(headers)
    if data is not None:
        hd["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hd)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"error": {"message": raw[:300]}}
    except urllib.error.URLError as e:  # the connection was never made, or the request could not be sent
        raise ProviderError(f"The provider could not be reached ({type(getattr(e, 'reason', e)).__name__}). Is this computer online?")
    except ValueError:
        raise ProviderError("The answer that came back could not be read." + (" The provider may still have charged for it: look at its usage page. Nothing was changed." if data is not None else ""),
                            sent=data is not None)
    except (TimeoutError, http.client.HTTPException, OSError) as e:  # the request went out; the answer did not come back whole
        raise _lost(e, timeout, paid=data is not None)


def _lost(e, timeout, paid=True):
    """A request that went out and brought no whole answer back. A wait that ran out arrives as a bare TimeoutError;
    a connection that could not be made arrives inside URLError and is not this."""
    if isinstance(e, TimeoutError):
        t = int(timeout or 0)
        text = f"No answer within {t // 60} minutes." if t >= 120 else f"No answer within {t} seconds."
    else:
        text = f"The connection broke before the answer was complete ({type(e).__name__})."
    if not paid:
        return ProviderError(text + " Nothing was changed.")
    return ProviderError(text + " The provider may still have charged for it: look at its usage page. Nothing was changed, and nothing was tried again.", sent=True)


_KEYISH = re.compile(r"\b(sk-|AIza)[-_A-Za-z0-9*.]{8,}")


def _said(body, key=""):
    """The provider's own words about what went wrong, with anything key-like taken out."""
    e = body.get("error") if isinstance(body, dict) else None
    msg = e.get("message") if isinstance(e, dict) else e if isinstance(e, str) else ""
    msg = " ".join(str(msg or "").split())[:300]
    if key:
        msg = msg.replace(key, "(the key)")
    return _KEYISH.sub("(the key)", msg)


def _fail(provider, status, body, key=""):
    name, said = PROVIDERS[provider]["name"], _said(body, key)
    tail = f" {name} said: {said}" if said else ""
    err = body.get("error") if isinstance(body, dict) else None
    codes = {str(err.get(k, "")).lower() for k in ("code", "type")} if isinstance(err, dict) else set()
    # Some 429 responses use quota language for short per-minute throttling.
    transient = re.search(r"per[ _-]?(?:minute|second)|retry in \d|rate[ _-]?limit", said, re.I)
    if status in (400, 402, 403, 429) and (
            status == 402 or codes & {"insufficient_quota", "insufficient_credits", "billing_hard_limit_reached"}
            or ("exceeded your current quota" in said.lower() and not transient)
            or re.search(r"credit balance is too low|insufficient (?:funds|credits)|out of (?:api )?credits|"
                         r"monthly (?:spend|usage) limit|daily quota exceeded|"
                         r"requestsperday|requests per day.*exceeded", said, re.I)):
        return Exhausted(f"{name} says its quota is exhausted or the account has no credit left.{tail}")
    if status in (401, 403):
        return ProviderError(f"{name} did not accept the key.{tail}")
    if status == 404:
        return ProviderError(f"{name} does not know that model, or this key cannot use it.{tail}")
    if status == 429:
        return ProviderError(f"{name} says its limit is reached, or the account has no credit left.{tail}")
    if status >= 500:
        return ProviderError(f"{name} is having trouble at its end (answer {status}). Nothing was changed. Try again later.{tail}")
    return ProviderError(f"{name} would not take the request (answer {status}).{tail}")


# ---------------------------------------------------------------- models
def price_of(provider, model, typed=None):
    """{"in", "out", "from"} in US dollars for a million tokens, or None when the Studio does not know the price."""
    t = (typed or {}).get(f"{provider}:{model}")
    if t and t.get("in") is not None and t.get("out") is not None:
        out = {"in": float(t["in"]), "out": float(t["out"]), "from": "typed by you in Settings"}
        if t.get("read") is not None:  # a price typed for reading from the cache; without one it is a tenth of the input price
            out["read"] = float(t["read"])
        return out
    if provider == "claude":
        for k in sorted(CLAUDE_PRICES, key=len, reverse=True):
            if model == k or model.startswith(k + "-"):
                out = {"in": CLAUDE_PRICES[k][0], "out": CLAUDE_PRICES[k][1], "from": f"Anthropic's price list as read on {PRICES_AS_OF}"}
                if len(CLAUDE_PRICES[k]) > 2:  # this model's own price for reading from the cache
                    out["read"] = CLAUDE_PRICES[k][2]
                if k in CLAUDE_LONG_PROMPT:
                    out["over"] = dict(CLAUDE_LONG_PROMPT[k])
                return out
    return None


def _claude_models(key, http):
    rows, after = [], None
    for _ in range(10):
        url = "https://api.anthropic.com/v1/models?limit=1000" + (f"&after_id={after}" if after else "")
        status, out = http("GET", url, {"x-api-key": key, "anthropic-version": CLAUDE_VERSION}, None, 60)
        if status != 200:
            raise _fail("claude", status, out, key)
        for m in out.get("data") or []:
            caps = m.get("capabilities") or {}
            rows.append({"id": m.get("id", ""), "name": m.get("display_name") or m.get("id", ""), "created": str(m.get("created_at") or ""),
                         "context": m.get("max_input_tokens"), "max_out": m.get("max_tokens"),
                         "structured": bool((caps.get("structured_outputs") or {}).get("supported")), "effort": bool((caps.get("effort") or {}).get("supported"))})
        after = out.get("last_id")
        if not out.get("has_more") or not after:
            break
    rows = [r for r in rows if r["id"].startswith("claude-")]
    return sorted(rows, key=lambda r: r["created"], reverse=True)


_OPENAI_KEEP = re.compile(r"^(gpt-|o\d|chatgpt-)")
_OPENAI_DROP = re.compile(r"audio|realtime|tts|transcribe|whisper|image|embedding|moderation|search|instruct|dall|sora|codex|computer-use|deep-research|gpt-3\.5|-oss")


def _openai_models(key, http):
    status, out = http("GET", "https://api.openai.com/v1/models", {"Authorization": "Bearer " + key}, None, 60)
    if status != 200:
        raise _fail("openai", status, out, key)
    rows = [{"id": m.get("id", ""), "name": m.get("id", ""), "created": int(m.get("created") or 0), "context": None, "max_out": None, "structured": False, "effort": False}
            for m in out.get("data") or [] if _OPENAI_KEEP.search(m.get("id", "")) and not _OPENAI_DROP.search(m.get("id", ""))]
    return sorted(rows, key=lambda r: r["created"], reverse=True)


_GEMINI_DROP = re.compile(r"embedding|tts|image|live|audio|aqa|robotics|computer-use|learnlm|gemma")


def _gemini_rank(mid):
    v = re.search(r"gemini-(\d+)(?:\.(\d+))?", mid)
    ver = (int(v.group(1)), int(v.group(2) or 0)) if v else (0, 0)
    tier = 0 if "pro" in mid else 2 if "lite" in mid else 1
    return (-ver[0], -ver[1], tier, len(mid), mid)


def _gemini_models(key, http):
    rows, token = [], None
    for _ in range(10):
        url = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000" + (f"&pageToken={token}" if token else "")
        status, out = http("GET", url, {"x-goog-api-key": key}, None, 60)
        if status != 200:
            raise _fail("gemini", status, out, key)
        for m in out.get("models") or []:
            mid = str(m.get("name", "")).split("/")[-1]
            if mid.startswith("gemini-") and "generateContent" in (m.get("supportedGenerationMethods") or []) and not _GEMINI_DROP.search(mid):
                rows.append({"id": mid, "name": m.get("displayName") or mid, "created": "", "context": m.get("inputTokenLimit"), "max_out": m.get("outputTokenLimit"),
                             "structured": False, "effort": False})
        token = out.get("nextPageToken")
        if not token:
            break
    return sorted(rows, key=lambda r: _gemini_rank(r["id"]))


_LIST = {"claude": _claude_models, "openai": _openai_models, "gemini": _gemini_models}


def models(provider, key, http=None):
    """The models this key reaches, newest first. Asking is free; it is also how a key is checked."""
    if provider not in PROVIDERS:
        raise ValueError("The Studio knows Claude, OpenAI and Gemini.")
    rows = _LIST[provider](key, http or http_json)
    if not rows:
        raise ProviderError(f"{PROVIDERS[provider]['name']} accepted the key but listed no model it can write with.")
    return rows


# ---------------------------------------------------------------- one request, one answer
# A schema marked with this key is given to Claude in words, as it is to the other providers, and not as an enforced
# output format. The film plan's schema is marked: on 2026-11-19 Claude refused it as a format, before anything was
# charged ("The compiled grammar is too large": lists of objects four deep, with numbers and an enum). Small schemas
# (the Prompter's) stay enforced.
IN_WORDS = "x_in_words"


def strict_schema(schema):
    """The schema as Claude's JSON output takes it: no length or number limits, and every object closed."""
    drop = {"minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minItems", "maxItems", IN_WORDS}
    if isinstance(schema, list):
        return [strict_schema(x) for x in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: strict_schema(v) for k, v in schema.items() if k not in drop}
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


def _json_note(schema):
    schema = {k: v for k, v in schema.items() if k != IN_WORDS} if isinstance(schema, dict) else schema
    return ("\n\nAnswer with one JSON object and nothing else: no words before or after it, no code fence."
            + (" It must follow this JSON Schema:\n" + json.dumps(schema, ensure_ascii=False) if schema else ""))


def read_json(text, name="The AI"):
    t = str(text or "").strip()
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ProviderError(f"{name} did not answer in the form that was asked for. Nothing was changed.")
    try:
        out = json.loads(t[a:b + 1])
    except ValueError:
        raise ProviderError(f"{name} did not answer in the form that was asked for. Nothing was changed.")
    if not isinstance(out, dict):
        raise ProviderError(f"{name} did not answer in the form that was asked for. Nothing was changed.")
    return out


def _claude_usage(u):
    """Anthropic's token counts in the Studio's shape: `in` is everything sent, with what was read from and written to the cache."""
    u = u or {}
    read, write = int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0)
    return {"in": int(u.get("input_tokens") or 0) + read + write, "out": int(u.get("output_tokens") or 0), "cache_read": read, "cache_write": write}


def _billed(usage):
    """The usage when it holds tokens (the provider counted them, so it charged for them), else None."""
    return usage if usage and (usage.get("in") or usage.get("out")) else None


def read_sse(lines, timeout=TIMEOUT):
    """The lines of Anthropic's event stream -> the finished message, in the shape a plain answer has.
    A stream that breaks off was still charged for: the error carries the tokens counted up to there."""
    msg, text = {"usage": {}}, []

    def so_far():
        return _billed(_claude_usage(msg["usage"])), msg.get("model")

    try:
        for raw in lines:
            line = (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)).strip()
            if not line.startswith("data:"):
                continue
            try:
                ev = json.loads(line[5:].strip())
            except ValueError:
                continue
            kind = ev.get("type")
            if kind == "message_start":
                m = ev.get("message") or {}
                msg["model"] = m.get("model")
                msg["usage"].update(m.get("usage") or {})
            elif kind == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                text.append(ev["delta"].get("text", ""))
            elif kind == "message_delta":
                d = ev.get("delta") or {}
                for k in ("stop_reason", "stop_details"):
                    if d.get(k):
                        msg[k] = d[k]
                msg["usage"].update({k: v for k, v in (ev.get("usage") or {}).items() if v is not None})
            elif kind == "error":
                raise ProviderError(f"Claude stopped part of the way through. Claude said: {_said(ev)}", *so_far(), sent=True)
    except (TimeoutError, http.client.HTTPException, OSError) as e:  # the stream broke while it was being read
        raise ProviderError(str(_lost(e, timeout)), *so_far(), sent=True)
    if not msg.get("stop_reason"):
        raise ProviderError("The answer stopped before it was finished (the connection closed). Nothing was changed.", *so_far(), sent=True)
    msg["content"] = [{"type": "text", "text": "".join(text)}]
    return msg


def sse_message(url, headers, body, timeout=TIMEOUT):
    """One streamed request to Claude: the answer arrives as it is written, so a long one is not cut by a waiting limit.
    Returns (status, the finished message)."""
    hd = {"User-Agent": "AIDirectorStudio/1", "Accept": "text/event-stream", "Content-Type": "application/json"}
    hd.update(headers)
    req = urllib.request.Request(url, data=json.dumps(dict(body, stream=True)).encode("utf-8"), method="POST", headers=hd)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, read_sse(r, timeout)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"error": {"message": raw[:300]}}
    except urllib.error.URLError as e:  # the connection was never made, or the request could not be sent
        raise ProviderError(f"The provider could not be reached ({type(getattr(e, 'reason', e)).__name__}). Is this computer online?")
    except (TimeoutError, http.client.HTTPException, OSError) as e:  # the request went out; no answer began
        raise _lost(e, timeout)


STREAM_OVER = 16000  # a Claude answer that may be longer than this is asked for as a stream
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\-]{0,120}")
CUT_OFF = "The answer was cut off before it was finished. Nothing was changed."
CHANGED = "The AI chosen in Settings has changed since the price was shown. Look at the price again, then press again."


def _claude_chat(key, model, parts, user, schema, max_tokens, info, http, timeout, stream=None, images=None):
    body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": user}]}
    if images:
        body["messages"][0]["content"] = [{"type":"text","text":user}] + [
            {"type":"image","source":{"type":"base64","media_type":"image/jpeg","data":x}} for x in images]
    oc = {}
    parts = list(parts)
    if schema and info.get("structured") and not schema.get(IN_WORDS):
        oc["format"] = {"type": "json_schema", "schema": strict_schema(schema)}
    else:
        parts[-1] = parts[-1] + _json_note(schema)
    if info.get("effort"):
        oc["effort"] = CLAUDE_EFFORT
    if oc:
        body["output_config"] = oc
    # the long, unchanging part goes first and is marked, so a second request soon after reads it at a tenth of the price
    # (two parts: the director skill, the same for every shot, then the rules for this kind of request)
    body["system"] = [{"type": "text", "text": t, "cache_control": {"type": "ephemeral"}} for t in parts]
    headers = {"x-api-key": key, "anthropic-version": CLAUDE_VERSION}
    if model in CLAUDE_FALLBACK_MODELS:
        headers["anthropic-beta"] = CLAUDE_FALLBACK_BETA
        body["fallbacks"] = "default"
    if stream:
        status, out = stream("https://api.anthropic.com/v1/messages", headers, body, timeout)
    else:
        status, out = http("POST", "https://api.anthropic.com/v1/messages", headers, body, timeout)
    if status != 200:
        raise _fail("claude", status, out, key)
    usage = _claude_usage(out.get("usage"))
    billed = _billed(usage)
    served, stop = out.get("model") or model, out.get("stop_reason")
    if stop == "refusal":
        why = (out.get("stop_details") or {}).get("explanation") or "no reason was given"
        raise ProviderError(f"Claude declined to write this ({why}). Nothing was changed.", billed, served)
    if stop == "max_tokens":  # the model's own thinking counts towards the limit: a long think leaves no room for the answer
        raise ProviderError(f"{CUT_OFF} It reached the limit of {max_tokens:,} tokens, and the model's thinking counts towards that.", billed, served)
    text = "".join(b.get("text", "") for b in out.get("content") or [] if isinstance(b, dict) and b.get("type") == "text")
    try:
        return {"answer": read_json(text, "Claude"), "model": served, "usage": usage}
    except ProviderError as e:
        raise ProviderError(str(e), billed, served)


def _openai_chat(key, model, parts, user, schema, max_tokens, info, http, timeout, stream=None, images=None):
    system = "\n\n".join(parts)
    body = {"model": model, "instructions": system + _json_note(schema), "input": user, "max_output_tokens": max_tokens,
            "text": {"format": {"type": "json_object"}}, "store": False}  # store off: OpenAI does not keep the answer
    if images:
        content = [{"type":"input_text","text":user}] + [
            {"type":"input_image","image_url":"data:image/jpeg;base64,"+x} for x in images]
        body["input"] = [{"role":"user","content":content}]
    status, out = http("POST", "https://api.openai.com/v1/responses", {"Authorization": "Bearer " + key}, body, timeout)
    if status != 200:
        raise _fail("openai", status, out, key)
    # what it used is read first: an answer that cannot be used was charged for all the same
    u = out.get("usage") or {}
    usage = {"in": int(u.get("input_tokens") or 0), "out": int(u.get("output_tokens") or 0),
             "cache_read": int((u.get("input_tokens_details") or {}).get("cached_tokens") or 0), "cache_write": 0}
    billed, served = _billed(usage), out.get("model") or model
    if out.get("status") == "incomplete":
        raise ProviderError(CUT_OFF, billed, served)
    if out.get("error"):
        raise ProviderError(f"OpenAI could not finish the answer. OpenAI said: {_said(out, key)}", billed, served)
    text = ""
    for item in out.get("output") or []:
        for c in (item.get("content") or []) if isinstance(item, dict) and item.get("type") == "message" else []:
            if c.get("type") == "refusal":
                raise ProviderError(f"OpenAI declined to write this ({' '.join(str(c.get('refusal') or 'no reason was given').split())[:200]}). Nothing was changed.", billed, served)
            if c.get("type") == "output_text":
                text += c.get("text", "")
    try:
        return {"answer": read_json(text, "OpenAI"), "model": served, "usage": usage}
    except ProviderError as e:
        raise ProviderError(str(e), billed, served)


def _gemini_chat(key, model, parts, user, schema, max_tokens, info, http, timeout, stream=None, images=None):
    system = "\n\n".join(parts)
    body = {"systemInstruction": {"parts": [{"text": system + _json_note(schema)}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": max_tokens}}
    if images:
        body["contents"][0]["parts"].extend({"inlineData":{"mimeType":"image/jpeg","data":x}} for x in images)
    status, out = http("POST", f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": key}, body, timeout)
    if status != 200:
        raise _fail("gemini", status, out, key)
    # what it used is read first: an answer that cannot be used was charged for all the same
    u = out.get("usageMetadata") or {}
    usage = {"in": int(u.get("promptTokenCount") or 0), "out": int(u.get("candidatesTokenCount") or 0) + int(u.get("thoughtsTokenCount") or 0),
             "cache_read": int(u.get("cachedContentTokenCount") or 0), "cache_write": 0}
    billed, served = _billed(usage), out.get("modelVersion") or model
    blocked = (out.get("promptFeedback") or {}).get("blockReason")
    cand = (out.get("candidates") or [{}])[0]
    fin = cand.get("finishReason")
    if blocked or fin in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
        raise ProviderError(f"Gemini declined to write this ({str(blocked or fin).lower().replace('_', ' ')}). Nothing was changed.", billed, served)
    if fin == "MAX_TOKENS":
        raise ProviderError(CUT_OFF, billed, served)
    text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [] if isinstance(p, dict) and not p.get("thought"))
    try:
        return {"answer": read_json(text, "Gemini"), "model": served, "usage": usage}
    except ProviderError as e:
        raise ProviderError(str(e), billed, served)


_CHAT = {"claude": _claude_chat, "openai": _openai_chat, "gemini": _gemini_chat}


def chat(provider, key, model, system, user, schema=None, max_tokens=ANSWER_TOKENS, info=None, http=None, timeout=TIMEOUT, stream=None, images=None):
    """One request to a cloud model. Returns {"answer": dict, "usage": {...}, "model": the model that answered}.
    `system` is one text, or (the long unchanging part, the rest). It costs money: call it only from a button that
    showed the price. Nothing here tries a second time."""
    if provider not in PROVIDERS:
        raise ValueError("The Studio knows Claude, OpenAI and Gemini.")
    if not key:
        raise ProviderError(f"{PROVIDERS[provider]['name']} is not connected. Connect it in Settings.")
    if not _MODEL_ID.fullmatch(str(model or "")):
        raise ValueError("Choose a model in Settings first.")
    info = info or {}
    if info.get("max_out"):
        max_tokens = min(int(max_tokens), int(info["max_out"]))
    parts = [str(x) for x in system if str(x).strip()] if isinstance(system, (list, tuple)) else [str(system)]
    if int(max_tokens) > STREAM_OVER and provider == "claude" and stream is None and http is None:
        stream = sse_message
    return _CHAT[provider](key, model, parts or [""], str(user), schema, int(max_tokens), info, http or http_json, timeout, stream=stream if int(max_tokens) > STREAM_OVER else None, images=images)


# ---------------------------------------------------------------- what it costs
def tokens_about(text):
    """A rough count for the cost card, on the high side: the real count comes back with the answer."""
    return int(math.ceil(len(str(text or "")) / 3.2))


def cost(provider, price, usage):
    """US dollars for one answer, or None when the price is not known."""
    if not price:
        return None
    tin, out = int(usage.get("in") or 0), int(usage.get("out") or 0)
    read, write = int(usage.get("cache_read") or 0), int(usage.get("cache_write") or 0)
    p_in, p_out = price["in"], price["out"]
    if provider != "claude":
        return round((tin * p_in + out * p_out) / 1e6, 4)
    p_read, over = price.get("read"), price.get("over")
    if over and tin > over["tokens"]:  # a long prompt: the whole request is billed at the higher prices
        p_in, p_out, p_read = over["in"], over["out"], None
    if p_read is None:
        p_read = p_in * CACHE_READ
    # reading from the cache costs a tenth of the input price (or the model's own figure), writing to it a quarter more
    return round(((tin - read - write) * p_in + read * p_read + write * CACHE_WRITE * p_in + out * p_out) / 1e6, 4)


def card(provider, model, price, system, user, out_tokens):
    """The cost card shown before a request: model, the tokens it will take (about), and the price."""
    use = {"in": tokens_about("".join(system) if isinstance(system, (list, tuple)) else system) + tokens_about(user), "out": int(out_tokens)}
    return {"provider": provider, "provider_name": PROVIDERS[provider]["name"], "model": model, "tokens_in": use["in"], "tokens_out": use["out"],
            "price": price, "cost": cost(provider, price, use)}


# ---------------------------------------------------------------- the Studio's side
DEFAULT_AI = {"use": "local", "provider": "", "model": "", "info": {}}


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            out = json.load(f)
        return out if isinstance(out, type(default)) else default
    except (OSError, ValueError):
        return default


def _write(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


class Cloud:
    """The Studio's settings for the AI it writes with, the keys, the model lists and the spend log.
    settings_path holds which AI is chosen and any typed prices (no key); spend_path is one line per paid request."""

    def __init__(self, keys, settings_path, spend_path, http=None, clock=time.time, stream=None):
        self.keys, self.settings_path, self.spend_path, self.http, self.clock, self.stream = keys, settings_path, spend_path, http, clock, stream
        self._lists = {}  # provider -> (when, rows)
        self.last = None  # the newest paid request: {"provider", "model", "usage", "cost", ...}

    # ---- settings
    def settings(self):
        s = _read(self.settings_path, {})
        ai = dict(DEFAULT_AI, **(s.get("ai") if isinstance(s.get("ai"), dict) else {}))
        result = {"ai": ai, "prices": s.get("prices") if isinstance(s.get("prices"), dict) else {}}
        if isinstance(s.get("local_ai"), dict):
            result["local_ai"] = s["local_ai"]
        return result

    def choose_local(self, model, fallback, adaptive=False):
        settings = self.settings()
        settings["local_ai"] = {"model": model, "fallback": fallback, "adaptive": adaptive}
        _write(self.settings_path, settings)

    def active(self):
        """The cloud model in use, or None when the Studio writes with the local AI (or the chosen one is not connected)."""
        s = self.settings()
        ai = s["ai"]
        if ai["use"] != "cloud" or ai["provider"] not in PROVIDERS or not ai["model"] or not self.keys.get(ai["provider"]):
            return None
        return {"provider": ai["provider"], "provider_name": PROVIDERS[ai["provider"]]["name"], "maker": PROVIDERS[ai["provider"]]["maker"], "model": ai["model"], "name": (ai.get("info") or {}).get("name") or ai["model"],
                "info": ai.get("info") or {}, "price": price_of(ai["provider"], ai["model"], s["prices"])}

    def choose(self, use, provider="", model=""):
        s = self.settings()
        if use == "local":
            s["ai"] = dict(s["ai"], use="local")
        else:
            if provider not in PROVIDERS or not self.keys.get(provider):
                raise ValueError("Connect that provider first.")
            row = next((r for r in self.models(provider) if r["id"] == model), None)
            if not row:
                raise ValueError("That model is not in the list this key reaches.")
            s["ai"] = {"use": "cloud", "provider": provider, "model": model, "info": row}
        _write(self.settings_path, s)
        return s["ai"]

    def set_price(self, provider, model, p_in, p_out, p_read=None):
        """`p_read`: the price of a million tokens read from the cache, when you know it. Without it a tenth of the input price is used."""
        if provider not in PROVIDERS or not _MODEL_ID.fullmatch(str(model or "")):
            raise ValueError("Choose a model first.")
        s = self.settings()
        k = f"{provider}:{model}"
        if p_in in (None, "") and p_out in (None, ""):
            s["prices"].pop(k, None)
        else:
            a, b = float(p_in), float(p_out)
            c = float(p_read) if p_read not in (None, "") else None
            if not (0 <= a < 10000 and 0 <= b < 10000) or (c is not None and not 0 <= c < 10000):
                raise ValueError("A price is US dollars for a million tokens, such as 4 and 20.")
            s["prices"][k] = {"in": a, "out": b} if c is None else {"in": a, "out": b, "read": c}
        _write(self.settings_path, s)
        return price_of(provider, model, s["prices"])

    # ---- keys and models
    def models(self, provider, fresh=False):
        key = self.keys.get(provider) if provider in PROVIDERS else ""
        if not key:
            raise ProviderError(f"{PROVIDERS.get(provider, {}).get('name', 'That provider')} is not connected.")
        got = self._lists.get(provider)
        if fresh or not got or self.clock() - got[0] > MODELS_KEEP:
            got = (self.clock(), models(provider, key, self.http))
            self._lists[provider] = got
        return got[1]

    def connect(self, provider, key):
        """Check the key by asking for the model list; keep it only when the provider accepted it."""
        if provider not in PROVIDERS:
            raise ValueError("The Studio knows Claude, OpenAI and Gemini.")
        key = clean_key(key)
        rows = models(provider, key, self.http)
        kept = self.keys.set(provider, key)
        self._lists[provider] = (self.clock(), rows)
        return {"models": len(rows), "kept_after_restart": bool(kept)}

    def disconnect(self, provider):
        if provider not in PROVIDERS:
            raise ValueError("The Studio knows Claude, OpenAI and Gemini.")
        self.keys.clear(provider)
        self._lists.pop(provider, None)
        s = self.settings()
        if s["ai"]["provider"] == provider and not self.keys.get(provider):
            s["ai"] = dict(s["ai"], use="local")  # back to the local AI; the choice of model is remembered
            _write(self.settings_path, s)
        return {"still_connected": bool(self.keys.get(provider))}

    # ---- what the page shows
    def view(self, local=None):
        s = self.settings()
        provs = []
        for pid in ORDER:
            meta, on, rows, why = PROVIDERS[pid], bool(self.keys.get(pid)), [], ""
            if on:
                try:
                    rows = self.models(pid)
                except (ProviderError, ValueError) as e:
                    why = str(e)
            provs.append({"id": pid, "name": meta["name"], "maker": meta["maker"], "env": meta["env"][0], "keys_at": meta["keys_at"], "connected": on,
                          "source": self.keys.source(pid) if on else "", "why": why,
                          "models": [dict(r, price=price_of(pid, r["id"], s["prices"])) for r in rows]})
        act = self.active()
        return {"providers": provs, "ai": {k: s["ai"][k] for k in ("use", "provider", "model")}, "active": self.public(act), "local": local or {},
                "spend": self.spend(), "prices_as_of": PRICES_AS_OF}

    @staticmethod
    def public(act):
        return {k: act[k] for k in ("provider", "provider_name", "maker", "model", "name", "price")} if act else None

    # ---- paid requests
    def card(self, system, user, out_tokens, schema=None):
        """`schema`, when the request sends one: the note that asks for it in words is part of the system text sent
        (chat: Claude's when the schema is asked in words or the model has no structured output; always for OpenAI and
        Gemini), so it is counted here too."""
        act = self.active()
        if not act:
            return None
        if schema and (act["provider"] != "claude" or schema.get(IN_WORDS) or not (act.get("info") or {}).get("structured")):
            system = list(system) + [_json_note(schema)] if isinstance(system, (list, tuple)) else str(system) + _json_note(schema)
        return card(act["provider"], act["model"], act["price"], system, user, out_tokens)

    @staticmethod
    def shown(act):
        """The model a cost card or a line under a button showed the price of, as ask(expect=) takes it."""
        return (act["provider"], act["model"]) if act else None

    def ask(self, what, system, user, schema=None, max_tokens=ANSWER_TOKENS, expect=None, images=None):
        """One paid request to the chosen cloud model, written to the spend log. The caller's button showed the price.
        `expect` is (provider, model) as that button showed it (Cloud.shown): when Settings has moved to another model
        since, nothing is sent, because the price of the model now chosen was never shown."""
        act = self.active()
        if not act:
            raise ProviderError("No cloud AI is chosen. Choose one in Settings." if not expect else CHANGED + " Nothing was sent.")
        if expect and tuple(expect) != (act["provider"], act["model"]):
            raise ProviderError(CHANGED + " Nothing was sent.")
        t0 = self.clock()
        rid = uuid.uuid4().hex[:12]
        now = lambda: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock()))

        def write(row):
            os.makedirs(os.path.dirname(os.path.abspath(self.spend_path)), exist_ok=True)
            with open(self.spend_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

        def price_for(model):
            """The price of the model that answered. Claude can answer with another of its models (a fallback), billed at that model's own rate."""
            tail = str(model)[len(act["model"]) + 1:] if str(model).startswith(act["model"] + "-") else None
            if model == act["model"] or act["provider"] != "claude" or (tail and re.fullmatch(r"\d{3,}(-\d+)*", tail)):
                return act["price"]  # the chosen model, or the same one under its dated name: a price typed for it in Settings stands
            return price_of(act["provider"], str(model), self.settings()["prices"])

        def spent(model, usage, **more):
            # `usage` None: the request went out and nothing came back that says what it used. The line has no cost, so it counts as unknown.
            row = dict({"at": now(), "what": what, "provider": act["provider"], "model": model, "asked": act["model"],
                        "usage": usage, "cost": cost(act["provider"], price_for(model), usage) if usage else None, "seconds": round(self.clock() - t0, 1), "id": rid}, **more)
            self.last = dict(row, provider_name=act["provider_name"], name=act["name"])
            try:
                write(row)
            except OSError:
                pass  # the "sent" line below already stands for this request: it then counts as one of unknown cost
            return row

        # The log gets its line before anything goes out, so no paid request can be without one: not when the file
        # cannot be written afterwards, not when the answer is the wrong shape, not when the Studio is stopped meanwhile.
        try:
            write({"at": now(), "what": what, "provider": act["provider"], "asked": act["model"], "id": rid, "sent": True})
        except OSError:
            raise ProviderError("The spend log cannot be written, so nothing was sent. Close any program that has ai_spend.jsonl open, then press again.") from None
        try:
            out = chat(act["provider"], self.keys.get(act["provider"]), act["model"], system, user, schema, max_tokens, act["info"], self.http, stream=self.stream, **({"images":images} if images else {}))
        except ProviderError as e:
            if not e.usage:
                if e.sent:  # it went out and nothing says what it used: one line with no cost, so the month's count shows it as unknown
                    spent(act["model"], None, failed=str(e)[:200])
                else:  # refused before anything was charged (the key, a limit, no connection): the "sent" line is taken back
                    try:
                        write({"at": now(), "id": rid, "void": True})
                    except OSError:
                        pass  # then the "sent" line stays and counts as unknown, which errs on the safe side
                raise
            # the provider answered and charged for it, though the answer could not be used: it goes in the spend log, and the message says so
            row = spent(e.model or act["model"], e.usage, failed=str(e)[:200])
            err = ProviderError(f"{e} {self.charged_words(row)}", e.usage, e.model, e.sent)
            err.cost = row["cost"]
            raise err
        except Exception as e:  # anything else after the request went out (an answer of the wrong shape): it may have been charged
            spent(act["model"], None, failed=type(e).__name__)
            raise
        spent(out["model"], out["usage"])
        return out["answer"]

    @staticmethod
    def charged_words(row):
        """One sentence on what a paid request used and cost, for a message about an answer that could not be used.
        `row` is a line of the spend log (Cloud.last is the newest). "" when it holds no token count."""
        use = (row or {}).get("usage")
        if not use:
            return ""
        paid = "the price is not known" if row.get("cost") is None else ("under $0.01" if 0 < row["cost"] < 0.01 else f"about ${row['cost']:.2f}")
        return f"This request was still charged ({use['in']:,} tokens in, {use['out']:,} out: {paid})."

    def chat_fn(self, what, max_tokens=ANSWER_TOKENS, expect=None):
        """A chat(system, user, schema) for the Prompter and the planner, in place of the local AI's.
        max_tokens="most": as long an answer as the chosen model can give (its own limit; ANSWER_TOKENS when the Studio
        does not know it). """
        if max_tokens == "most":
            act = self.active() or {}
            max_tokens = int(((act.get("info") or {}).get("max_out")) or ANSWER_TOKENS)
        return lambda system, user, schema: self.ask(what, system, user, schema, max_tokens, expect=expect)

    def spend(self):
        """This month's paid requests: how many, what they cost, and how many had no known price.
        A request has a "sent" line, written before it goes out, and then a result line or a "void" line (refused, nothing
        charged) with the same id. A "sent" line with nothing after it is a request whose end was never written: it
        counts as one of unknown cost. Lines from before the ids were kept are counted as they always were."""
        month = time.strftime("%Y-%m", time.localtime(self.clock()))
        calls, total, unknown, rows = 0, 0.0, 0, []
        try:
            with open(self.spend_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, dict):
                        rows.append(r)
        except OSError:
            pass
        closed = {r["id"] for r in rows if r.get("id") and not r.get("sent")}  # over the whole file, so a request that crosses a month's end is counted once
        for r in rows:
            if r.get("void") or (r.get("sent") and r.get("id") in closed):
                continue
            if str(r.get("at", "")).startswith(month):
                calls += 1
                if r.get("cost") is None:
                    unknown += 1
                else:
                    total += float(r["cost"])
        return {"month": month, "calls": calls, "cost": round(total, 2), "unknown": unknown}
