"""AI Director Studio: Settings and the cloud AIs (Claude, OpenAI, Gemini). No request in this file leaves the computer:
every provider is a stand-in that records what it was sent. What is checked: a key is kept only when accepted, lives
in the environment only and is never sent back; the model lists; the shape of each provider's request; the cost card
and the spend log; and that the Prompter writes with the chosen cloud model."""
import asyncio
import json
import os

import pytest

from ads import compile as CP
from ads import prompter as PM
from ads import providers as PV
from ads import styles as STY
from test_ads_prompter import Chat, _folder, _talking_film

KEY = "test-key-not-real-0123456789"
CAPS = {"structured_outputs": {"supported": True}, "effort": {"supported": True}}


class Wire:
    """Stands in for the three providers. Remembers every request; answers model lists and one JSON answer."""
    def __init__(self, answer=None, accept=KEY):
        self.calls, self.answer, self.accept, self.reply = [], answer or {"ok": True}, accept, None

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        key = headers.get("x-api-key") or headers.get("x-goog-api-key") or headers.get("Authorization", "").replace("Bearer ", "")
        who = "claude" if "anthropic" in url else "openai" if "openai" in url else "gemini"
        if key != self.accept:
            return 401, {"error": {"message": f"Incorrect API key provided: {key}. Also sk-abcdef1234567890 is wrong."}}
        if self.reply:
            return self.reply
        if method == "GET" and who == "claude":
            if "after_id" not in url:
                return 200, {"has_more": True, "last_id": "claude-old-1", "data": [
                    {"id": "claude-sonnet-5-5", "display_name": "Claude Sonnet 5.5", "created_at": "2026-09-10T00:00:00Z", "max_input_tokens": 1000000, "max_tokens": 128000, "capabilities": CAPS},
                    {"id": "claude-old-1", "display_name": "Claude Old", "created_at": "2024-01-01T00:00:00Z", "max_input_tokens": 200000, "max_tokens": 8000, "capabilities": {}}]}
            return 200, {"has_more": False, "data": [
                {"id": "claude-opus-5-5", "display_name": "Claude Opus 5.5", "created_at": "2026-10-01T00:00:00Z", "max_input_tokens": 1000000, "max_tokens": 128000, "capabilities": CAPS},
                {"id": "not-a-claude", "display_name": "Other", "created_at": "2026-11-01T00:00:00Z"}]}
        if method == "GET" and who == "openai":
            return 200, {"data": [{"id": "gpt-9", "created": 300}, {"id": "gpt-9-mini", "created": 200}, {"id": "o7", "created": 400}, {"id": "text-embedding-9", "created": 500},
                                  {"id": "gpt-9-realtime", "created": 600}, {"id": "gpt-image-3", "created": 700}, {"id": "whisper-1", "created": 100}, {"id": "gpt-9-codex", "created": 800}]}
        if method == "GET":
            gen = ["generateContent", "countTokens"]
            return 200, {"models": [{"name": "models/gemini-3.0-flash", "displayName": "Gemini 3 Flash", "inputTokenLimit": 1000000, "outputTokenLimit": 64000, "supportedGenerationMethods": gen},
                                    {"name": "models/gemini-3.5-pro", "displayName": "Gemini 3.5 Pro", "inputTokenLimit": 2000000, "outputTokenLimit": 64000, "supportedGenerationMethods": gen},
                                    {"name": "models/gemini-3.5-flash-lite", "displayName": "Gemini 3.5 Flash-Lite", "supportedGenerationMethods": gen},
                                    {"name": "models/gemini-3.5-flash", "displayName": "Gemini 3.5 Flash", "supportedGenerationMethods": gen},
                                    {"name": "models/gemini-embedding-9", "displayName": "Embedding", "supportedGenerationMethods": ["embedContent"]},
                                    {"name": "models/gemini-3.5-flash-image", "displayName": "Image", "supportedGenerationMethods": gen},
                                    {"name": "models/imagen-9", "displayName": "Imagen", "supportedGenerationMethods": ["predict"]}]}
        text = json.dumps(self.answer(body) if callable(self.answer) else self.answer)
        if who == "claude":
            return 200, {"model": body["model"], "stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": text}],
                         "usage": {"input_tokens": 100, "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 1000, "output_tokens": 500}}
        if who == "openai":
            return 200, {"model": body["model"], "status": "completed", "output": [{"type": "reasoning", "summary": []}, {"type": "message", "content": [{"type": "output_text", "text": "```json\n" + text + "\n```"}]}],
                         "usage": {"input_tokens": 3000, "output_tokens": 400, "input_tokens_details": {"cached_tokens": 1000}}}
        return 200, {"modelVersion": "gemini-3.5-pro-001", "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "thinking aloud", "thought": True}, {"text": text}]}}],
                     "usageMetadata": {"promptTokenCount": 3000, "candidatesTokenCount": 300, "thoughtsTokenCount": 200}}


def _cloud(tmp_path, wire=None, keys=None, now=None):
    clock = (lambda: now) if now else __import__("time").time
    return PV.Cloud(keys or PV.MemoryKeys(), str(tmp_path / "ads" / "settings.json"), str(tmp_path / "ads" / "ai_spend.jsonl"), http=wire or Wire(), clock=clock)


# ---------------------------------------------------------------- keys
def test_a_key_lives_in_the_environment_and_nowhere_else(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    wrote = []
    account = {}  # stands in for the Windows account's environment: the real one is never read or written by a test
    keys = PV.EnvKeys(persist=lambda name, value: (account.pop(name, None) if value is None else account.update({name: value}), wrote.append((name, value)))[1] or True,
                      stored=lambda name: account.get(name, ""))
    assert keys.get("claude") == "" and keys.source("claude") == ""
    assert keys.set("claude", KEY) is True and os.environ["ANTHROPIC_API_KEY"] == KEY and wrote == [("ANTHROPIC_API_KEY", KEY)]
    assert keys.get("claude") == KEY and keys.source("claude") == "ANTHROPIC_API_KEY in the environment of your Windows account"
    keys.clear("claude")
    assert "ANTHROPIC_API_KEY" not in os.environ and wrote[-1] == ("ANTHROPIC_API_KEY", None) and keys.get("claude") == ""
    # a server started by a program that was running before the key was set does not have it in its own environment:
    # the key is found in the Windows account all the same (ComfyUI restarted from an older session, 2026-11-15)
    account["OPENAI_API_KEY"] = "openai-key-in-the-account-123"
    assert "OPENAI_API_KEY" not in os.environ and keys.get("openai") == "openai-key-in-the-account-123" and os.environ["OPENAI_API_KEY"] == "openai-key-in-the-account-123"
    assert keys.source("openai") == "OPENAI_API_KEY in the environment of your Windows account"
    keys.clear("openai")
    assert keys.get("openai") == "" and "OPENAI_API_KEY" not in account
    # a Gemini key you set yourself under Google's other name is found, and Disconnect leaves it alone
    monkeypatch.setenv("GOOGLE_API_KEY", "google-key-set-by-hand-123")
    assert keys.get("gemini") == "google-key-set-by-hand-123" and keys.source("gemini").startswith("GOOGLE_API_KEY")
    keys.clear("gemini")
    assert keys.get("gemini") == "google-key-set-by-hand-123" and wrote[-1] == ("GEMINI_API_KEY", None)
    # what is not a key is refused before anything is sent
    for bad in ("", "   ", "two words here now", "short", "x" * 600):
        with pytest.raises(ValueError):
            PV.clean_key(bad)
    assert PV.clean_key("  " + KEY + "\n") == KEY


def test_a_key_is_kept_only_when_the_provider_accepted_it_and_is_never_sent_back(tmp_path):
    wire, keys = Wire(), PV.MemoryKeys()
    c = _cloud(tmp_path, wire, keys)
    with pytest.raises(PV.ProviderError) as e:
        c.connect("claude", "wrong-key-0123456789abcdef")
    # the provider's own words are passed on, with anything key-like taken out of them
    assert "Claude did not accept the key." in str(e.value) and "wrong-key-0123456789abcdef" not in str(e.value) and "sk-abcdef" not in str(e.value) and "(the key)" in str(e.value)
    assert keys.get("claude") == "" and c.view()["providers"][0]["connected"] is False
    out = c.connect("claude", "  " + KEY + " ")
    assert out == {"models": 3, "kept_after_restart": False} and keys.get("claude") == KEY
    view = c.view({"model": "qwen3.5:9b", "reachable": True})
    assert KEY not in json.dumps(view) and view["providers"][0]["connected"] is True and view["local"]["model"] == "qwen3.5:9b"
    assert [p["id"] for p in view["providers"]] == ["claude", "openai", "gemini"] and view["providers"][1]["connected"] is False and view["providers"][1]["models"] == []
    # the key travels in a header, never in the address
    assert all(KEY not in x["url"] for x in wire.calls) and wire.calls[-1]["headers"]["x-api-key"] == KEY and wire.calls[-1]["headers"]["anthropic-version"] == "2026-10-21"
    c.choose("cloud", "claude", "claude-opus-5-5")
    assert KEY not in open(c.settings_path, encoding="utf-8").read()
    with pytest.raises(ValueError, match="knows Claude, OpenAI and Gemini"):
        c.connect("openrouter", KEY)


# ---------------------------------------------------------------- the model lists
def test_each_provider_lists_the_models_that_can_write_newest_first():
    wire = Wire()
    claude = PV.models("claude", KEY, wire)
    assert [m["id"] for m in claude] == ["claude-opus-5-5", "claude-sonnet-5-5", "claude-old-1"] and "after_id=claude-old-1" in wire.calls[1]["url"]
    assert claude[0] == {"id": "claude-opus-5-5", "name": "Claude Opus 5.5", "created": "2026-10-01T00:00:00Z", "context": 1000000, "max_out": 128000, "structured": True, "effort": True}
    assert claude[2]["structured"] is False and claude[2]["effort"] is False  # an old model is asked for JSON in words
    openai = PV.models("openai", KEY, wire)
    assert [m["id"] for m in openai] == ["o7", "gpt-9", "gpt-9-mini"] and wire.calls[-1]["headers"]["Authorization"] == "Bearer " + KEY
    gemini = PV.models("gemini", KEY, wire)
    assert [m["id"] for m in gemini] == ["gemini-3.5-pro", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.0-flash"]
    assert wire.calls[-1]["headers"]["x-goog-api-key"] == KEY and "key=" not in wire.calls[-1]["url"] and gemini[0]["name"] == "Gemini 3.5 Pro"
    wire.reply = (200, {"data": []})
    with pytest.raises(PV.ProviderError, match="listed no model"):
        PV.models("openai", KEY, wire)
    for status, words in ((429, "limit is reached, or the account has no credit left"), (503, "trouble at its end"), (400, "would not take the request")):
        wire.reply = (status, {"error": {"message": "why"}})
        with pytest.raises(PV.ProviderError, match=words):
            PV.models("claude", KEY, wire)


def test_what_the_studio_knows_about_prices():
    assert PV.price_of("claude", "claude-opus-5-5") == {"in": 4.0, "out": 20.0, "from": "Anthropic's price list as read on 2026-11-03", "read": 0.2}  # its own price for reading from the cache
    assert PV.price_of("claude", "claude-haiku-4-5-20251001")["in"] == 1.0 and PV.price_of("claude", "claude-opus-5")["in"] == 5.0
    assert PV.price_of("claude", "claude-new-9") is None and PV.price_of("openai", "gpt-9") is None and PV.price_of("gemini", "gemini-3.5-pro") is None
    typed = {"openai:gpt-9": {"in": 3, "out": 12}, "claude:claude-opus-5-5": {"in": 1, "out": 2}}
    assert PV.price_of("openai", "gpt-9", typed) == {"in": 3.0, "out": 12.0, "from": "typed by you in Settings"} and PV.price_of("claude", "claude-opus-5-5", typed)["in"] == 1.0
    # Claude reads from its cache at a tenth of the price and writes to it at a quarter more
    use = {"in": 3100, "out": 500, "cache_read": 1000, "cache_write": 2000}
    assert PV.cost("claude", {"in": 4.0, "out": 20.0}, use) == round((100 * 4 + 1000 * 0.4 + 2000 * 5 + 500 * 20) / 1e6, 4)
    assert PV.cost("openai", {"in": 3.0, "out": 12.0}, {"in": 3000, "out": 400, "cache_read": 1000}) == round((3000 * 3 + 400 * 12) / 1e6, 4) and PV.cost("openai", None, use) is None
    card = PV.card("claude", "claude-opus-5-5", PV.price_of("claude", "claude-opus-5-5"), "s" * 3200, "u" * 320, 1000)
    assert card["tokens_in"] == 1100 and card["tokens_out"] == 1000 and card["cost"] == round((1100 * 4 + 1000 * 20) / 1e6, 4) and card["provider_name"] == "Claude"


# ---------------------------------------------------------------- one request, one answer
SCHEMA = {"type": "object", "required": ["shots"], "properties": {"shots": {"type": "array", "minItems": 2, "maxItems": 2, "items": {
    "type": "object", "properties": {"n": {"type": "integer", "minimum": 1}, "description": {"type": "string", "maxLength": 800}}}}, "note": {"type": "string", "maxLength": 60}}}


def test_a_request_to_claude_follows_anthropics_messages_api():
    wire = Wire({"shots": [{"n": 1, "description": "a"}]})
    info = {"structured": True, "effort": True, "max_out": 128000}
    out = PV.chat("claude", KEY, "claude-opus-5-5", "THE RULES", "THE SHOT", SCHEMA, info=info, http=wire)
    call = wire.calls[0]
    assert call["method"] == "POST" and call["url"] == "https://api.anthropic.com/v1/messages"
    assert call["headers"] == {"x-api-key": KEY, "anthropic-version": "2026-10-21", "anthropic-beta": "server-side-fallback-2026-07-01"}
    b = call["body"]
    assert set(b) == {"model", "max_tokens", "messages", "system", "output_config", "fallbacks"}  # no temperature, no thinking budget: both are refused now
    assert b["model"] == "claude-opus-5-5" and b["max_tokens"] == 16000 and b["messages"] == [{"role": "user", "content": "THE SHOT"}] and b["fallbacks"] == "default"
    assert b["system"] == [{"type": "text", "text": "THE RULES", "cache_control": {"type": "ephemeral"}}] and b["output_config"]["effort"] == "high"
    fmt = b["output_config"]["format"]
    assert fmt["type"] == "json_schema" and fmt["schema"]["additionalProperties"] is False and fmt["schema"]["properties"]["shots"]["items"]["additionalProperties"] is False
    assert "maxLength" not in json.dumps(fmt) and "minItems" not in json.dumps(fmt) and "minimum" not in json.dumps(fmt) and SCHEMA["properties"]["note"]["maxLength"] == 60
    assert out == {"answer": {"shots": [{"n": 1, "description": "a"}]}, "model": "claude-opus-5-5", "usage": {"in": 3100, "out": 500, "cache_read": 1000, "cache_write": 2000}}
    # a model that is not one of those Anthropic's checks can stop gets no fallback; one without JSON output is asked in words; max_tokens follows the model
    PV.chat("claude", KEY, "claude-old-1", "THE RULES", "THE SHOT", SCHEMA, info={"structured": False, "effort": False, "max_out": 8000}, http=wire)
    b2 = wire.calls[1]
    assert "anthropic-beta" not in b2["headers"] and "fallbacks" not in b2["body"] and "output_config" not in b2["body"] and b2["body"]["max_tokens"] == 8000
    assert b2["body"]["system"][0]["text"].startswith("THE RULES\n\nAnswer with one JSON object and nothing else") and '"maxLength": 800' in b2["body"]["system"][0]["text"]
    # an answer that was declined, cut off, or is not JSON says so, and nothing tries again
    for reply, words in (((200, {"stop_reason": "refusal", "stop_details": {"explanation": "policy"}, "content": []}), r"Claude declined to write this \(policy\)"),
                         ((200, {"stop_reason": "max_tokens", "content": [{"type": "text", "text": "{"}]}), "cut off before it was finished"),
                         ((200, {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Here you go!"}]}), "did not answer in the form")):
        wire.reply, n = reply, len(wire.calls)
        with pytest.raises(PV.ProviderError, match=words):
            PV.chat("claude", KEY, "claude-opus-5-5", "s", "u", SCHEMA, info=info, http=wire)
        assert len(wire.calls) == n + 1
    with pytest.raises(PV.ProviderError, match="not connected"):
        PV.chat("claude", "", "claude-opus-5-5", "s", "u")
    with pytest.raises(ValueError, match="Choose a model"):
        PV.chat("gemini", KEY, "gemini-3.5-pro:generateContent?x=", "s", "u", http=wire)


def test_requests_to_openai_and_gemini():
    wire = Wire({"description": "a still"})
    out = PV.chat("openai", KEY, "gpt-9", "THE RULES", "THE SHOT", SCHEMA, http=wire)
    call = wire.calls[0]
    assert call["url"] == "https://api.openai.com/v1/responses" and call["headers"] == {"Authorization": "Bearer " + KEY}
    assert call["body"]["model"] == "gpt-9" and call["body"]["input"] == "THE SHOT" and call["body"]["store"] is False and call["body"]["text"] == {"format": {"type": "json_object"}}
    assert call["body"]["instructions"].startswith("THE RULES") and "JSON Schema:" in call["body"]["instructions"] and call["body"]["max_output_tokens"] == 16000
    assert out == {"answer": {"description": "a still"}, "model": "gpt-9", "usage": {"in": 3000, "out": 400, "cache_read": 1000, "cache_write": 0}}  # a code fence round the answer is read through
    out = PV.chat("gemini", KEY, "gemini-3.5-pro", "THE RULES", "THE SHOT", None, info={"max_out": 8000}, http=wire)
    call = wire.calls[1]
    assert call["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-pro:generateContent" and call["headers"] == {"x-goog-api-key": KEY}
    assert call["body"]["contents"] == [{"role": "user", "parts": [{"text": "THE SHOT"}]}] and call["body"]["generationConfig"] == {"responseMimeType": "application/json", "maxOutputTokens": 8000}
    assert call["body"]["systemInstruction"]["parts"][0]["text"].startswith("THE RULES") and "JSON Schema" not in call["body"]["systemInstruction"]["parts"][0]["text"]
    assert out == {"answer": {"description": "a still"}, "model": "gemini-3.5-pro-001", "usage": {"in": 3000, "out": 500, "cache_read": 0, "cache_write": 0}}  # its thinking is billed as tokens out
    for who, model, reply, words in (("openai", "gpt-9", (200, {"status": "incomplete", "output": []}), "cut off"),
                                     ("openai", "gpt-9", (200, {"status": "completed", "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]}), r"OpenAI declined to write this \(no\)"),
                                     ("gemini", "gemini-3.5-pro", (200, {"candidates": [{"finishReason": "SAFETY"}]}), r"Gemini declined to write this \(safety\)"),
                                     ("gemini", "gemini-3.5-pro", (200, {"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}}), "Gemini declined"),
                                     ("gemini", "gemini-3.5-pro", (200, {"candidates": [{"finishReason": "MAX_TOKENS"}]}), "cut off")):
        wire.reply = reply
        with pytest.raises(PV.ProviderError, match=words):
            PV.chat(who, KEY, model, "s", "u", SCHEMA, http=wire)


# ---------------------------------------------------------------- the Studio's side
def test_choosing_the_ai_asking_it_and_what_was_spent(tmp_path):
    wire = Wire({"ok": 1})
    c = _cloud(tmp_path, wire, now=1794000000.0)  # a fixed day, so "this month" is that month
    assert c.active() is None and c.settings()["ai"]["use"] == "local" and c.card("s", "u", 100) is None
    with pytest.raises(ValueError, match="Connect that provider first"):
        c.choose("cloud", "claude", "claude-opus-5-5")
    with pytest.raises(PV.ProviderError, match="No cloud AI is chosen"):
        c.ask("prompter", "s", "u")
    c.connect("claude", KEY)
    with pytest.raises(ValueError, match="not in the list this key reaches"):
        c.choose("cloud", "claude", "claude-made-up")
    c.choose("cloud", "claude", "claude-opus-5-5")
    act = c.active()
    assert act["name"] == "Claude Opus 5.5" and act["price"]["in"] == 4.0 and act["info"]["structured"] is True
    assert PV.Cloud.public(act) == {"provider": "claude", "provider_name": "Claude", "maker": "Anthropic", "model": "claude-opus-5-5", "name": "Claude Opus 5.5", "price": act["price"]} and PV.Cloud.public(None) is None
    card = c.card("s" * 320, "u" * 320, 500)
    assert card["model"] == "claude-opus-5-5" and card["tokens_in"] == 200 and card["cost"] == round((200 * 4 + 500 * 20) / 1e6, 4)
    lists = len([x for x in wire.calls if x["method"] == "GET"])
    assert c.ask("prompter", "THE RULES", "THE SHOT", SCHEMA) == {"ok": 1}
    assert len([x for x in wire.calls if x["method"] == "GET"]) == lists  # the model list is remembered: asking costs one request, not three
    assert c.last["what"] == "prompter" and c.last["usage"]["out"] == 500 and c.last["cost"] == 0.0206 and c.last["name"] == "Claude Opus 5.5"  # 1,000 tokens read from the cache at $0.20 a million
    rows = [r for r in (json.loads(x) for x in open(c.spend_path, encoding="utf-8")) if not r.get("sent")]  # the result line (a "sent" line is written before the request goes out)
    assert len(rows) == 1 and rows[0]["model"] == "claude-opus-5-5" and rows[0]["cost"] == 0.0206 and KEY not in json.dumps(rows)
    assert c.spend()["calls"] == 1 and c.spend()["cost"] == 0.02 and c.spend()["unknown"] == 0
    # a model whose price the Studio does not know: the cost is unknown until you type the price
    c.connect("openai", KEY)
    c.choose("cloud", "openai", "gpt-9")
    assert c.active()["price"] is None and c.card("s", "u", 100)["cost"] is None
    c.ask("prompter", "s", "u")
    assert c.last["cost"] is None and c.spend() == {"month": c.spend()["month"], "calls": 2, "cost": 0.02, "unknown": 1}
    assert c.set_price("openai", "gpt-9", "3", "12") == {"in": 3.0, "out": 12.0, "from": "typed by you in Settings"} and c.active()["price"]["out"] == 12.0
    with pytest.raises(ValueError):
        c.set_price("openai", "gpt-9", "-1", "2")
    assert c.set_price("openai", "gpt-9", "", "") is None
    # back to the local AI, and a provider that is disconnected stops being used
    c.choose("local")
    assert c.active() is None and c.settings()["ai"]["model"] == "gpt-9"
    c.choose("cloud", "claude", "claude-sonnet-5-5")
    assert c.disconnect("claude") == {"still_connected": False} and c.active() is None and c.settings()["ai"]["use"] == "local"
    with pytest.raises(PV.ProviderError, match="Claude is not connected"):
        c.models("claude")


def test_the_prompter_writes_with_the_chosen_cloud_model(tmp_path):
    root, p = _talking_film(tmp_path)
    lib = STY.load(None, _folder(tmp_path))
    built = CP.clip_prompt(p, "S01")["text"]
    local = Chat()
    want = PM.refine(local, p, "clip", "S01", built, lib, "", step="direct")
    # the stand-in provider gives the answer the local stand-in gives, through Claude's wire
    wire = Wire(lambda body: Chat()(body["system"][0]["text"], body["messages"][0]["content"], local.calls[0][2])[0])
    c = _cloud(tmp_path, wire)
    c.connect("claude", KEY)
    c.choose("cloud", "claude", "claude-opus-5-5")
    got = PM.refine(c.chat_fn("prompter"), p, "clip", "S01", built, lib, "", step="direct")
    assert got["refined"] == want["refined"] and PM.check(got["refined"], "i2v", original=built) == []
    sent = wire.calls[-1]["body"]
    assert sent["system"][0]["text"] == local.calls[0][0] and sent["messages"][0]["content"] == local.calls[0][1]  # the same brief and the same shot as the local AI gets
    assert "maxLength" not in json.dumps(sent["output_config"]["format"]) and c.last["what"] == "prompter" and c.spend()["calls"] == 1


def test_the_settings_routes_never_send_a_key_back(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from ads import web_routes as WR
    wire, keys = Wire(), PV.MemoryKeys()
    cloud = _cloud(tmp_path, wire, keys)

    async def go():
        routes = web.RouteTableDef()
        WR.attach(routes, {"root": str(tmp_path / "projects"), "old_dir": str(tmp_path / "old"), "resolve": lambda t: None, "cloud": cloud,
                           "ai_status": lambda: {"reachable": False, "installed": False, "model": "qwen3.5:9b", "why": "Ollama is not running."}})
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            first = await (await cl.get("/ads/api/settings")).json()
            assert first["ok"] and first["settings"]["ai"]["use"] == "local" and first["settings"]["active"] is None and first["settings"]["local"]["model"] == "qwen3.5:9b"
            bad = await cl.post("/ads/api/settings/connect", json={"provider": "claude", "key": "wrong-key-0123456789abcdef"})
            assert bad.status == 400 and "did not accept the key" in (await bad.json())["error"] and "wrong-key" not in await bad.text()
            r = await cl.post("/ads/api/settings/connect", json={"provider": "claude", "key": KEY})
            text = await r.text()
            j = json.loads(text)
            assert r.status == 200 and KEY not in text and j["models"] == 3 and j["settings"]["providers"][0]["connected"] is True
            assert [m["id"] for m in j["settings"]["providers"][0]["models"]][:2] == ["claude-opus-5-5", "claude-sonnet-5-5"] and j["settings"]["providers"][0]["models"][0]["price"]["in"] == 4.0
            j = await (await cl.post("/ads/api/settings/ai", json={"use": "cloud", "provider": "claude", "model": "claude-opus-5-5"})).json()
            assert j["settings"]["active"]["name"] == "Claude Opus 5.5" and j["settings"]["ai"] == {"use": "cloud", "provider": "claude", "model": "claude-opus-5-5"}
            styles = await (await cl.get("/ads/api/prompter/styles")).json()
            assert styles["cloud"]["model"] == "claude-opus-5-5" and KEY not in json.dumps(styles)
            j = await (await cl.post("/ads/api/settings/price", json={"provider": "claude", "model": "claude-opus-5-5", "in": 1, "out": 2})).json()
            assert j["settings"]["active"]["price"] == {"in": 1.0, "out": 2.0, "from": "typed by you in Settings"}
            j = await (await cl.post("/ads/api/settings/models", json={"provider": "claude"})).json()
            assert len(j["settings"]["providers"][0]["models"]) == 3
            j = await (await cl.post("/ads/api/settings/disconnect", json={"provider": "claude"})).json()
            assert j["still_connected"] is False and j["settings"]["active"] is None and j["settings"]["providers"][0]["connected"] is False
            # nothing in all of that wrote a word: only model lists were asked for
            assert all(x["method"] == "GET" for x in wire.calls)
    asyncio.run(go())
    assert keys.get("claude") == ""


def test_no_sdk_and_no_key_in_the_code():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, "ads", "providers.py"), encoding="utf-8").read()
    for word in ("import anthropic", "import openai", "google.genai", "temperature", "budget_tokens", "print("):
        assert word not in src
    assert "?key=" not in src and "&key=" not in src
