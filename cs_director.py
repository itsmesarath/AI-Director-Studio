"""AI director (v7): proposes scene cards, shot lists, dialogue and sound cue placement, and fills
"Not set" shot fields. It only PROPOSES: the app shows every suggestion as a Keep / Edit / Other idea card.

* Knowledge: director/rules.json (short rules, our own words, ids shared with the code checks below) and
  director/cards/*.md (small technique cards) picked by plain BM25 keyword retrieval.
* Model: local Ollama (default qwen3.5:9b), think off, JSON-schema output, keep_alive 0, through the shared
  GPU lane (owner "director"). H3 always wins: the call yields as soon as H3 waits or ComfyUI renders.
* Never trusted on rules: every plan runs through self_check() (code). One repair pass by the model for the
  failing shots, then deterministic fixes; the card says "Fixed by self-check: ...".
* Fallback: the rule planner (cs_planner) on Ollama off, busy GPU, timeout or an answer that does not fit.
* Never overwrites a field that is already set; never queues, renders or calls a paid service.
  ask() is the chat (phase 4): an answer plus previewed changes. PROVIDERS["openrouter"] stays the phase 5 hook.

Shot grammar partly adapted from Visual Skills by Serge Shima (github.com/smixs/visual-skills), CC BY 4.0.
"""
import copy
import glob
import http.client
import json
import math
import os
import re
import socket
import threading
import time
import urllib.parse
import urllib.request

try:
    from . import cs_grammar as G
    from . import cs_planner as PL
    from . import cs_lint as LINT
    from . import cs_prompting as PR
    from . import cs_schema as SC
    from . import cs_outline as O
    from . import gpu_lane
except ImportError:  # tests import the files directly
    import cs_grammar as G
    import cs_planner as PL
    import cs_lint as LINT
    import cs_prompting as PR
    import cs_schema as SC
    import cs_outline as O
    import gpu_lane

HERE = os.path.dirname(os.path.abspath(__file__))
DDIR = os.path.join(HERE, "director")
OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"
TIMEOUT_S = 240
LANE_WAIT_S = 30
NUM_CTX = 8192
PROVIDERS = {"ollama": "local, free", "openrouter": None}  # phase 5 hook: stays None until a cost card exists
BANNED = ("cinematic", "epic", "stunning", "masterpiece", "breathtaking", "8k", "hyperrealistic", "beautiful")
SPEEDS = ("slow", "steady", "quick")
OUTCOMES = ("yes", "no", "yes-but", "no-and")
MOVE_KEYS = [m for m in G.MOVES if m != "custom"]
WIDE = {"EWS", "WS"}
TIGHT = {"ECU", "INSERT"}
PUSHES = {"push_in", "push_through", "dolly_zoom"}
WPS = 2.5
TEXT_MAX = 400
ADAPT_NOTE = ("Which telling does this scene follow? Note the source and version, and what is simplified for animation. "
              "The director does not decide canon; you do.")


class DirectorError(Exception):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


# ------------------------------------------------------------------ knowledge
def load_rules():
    with open(os.path.join(DDIR, "rules.json"), encoding="utf-8") as f:
        return json.load(f)["rules"]


def load_cards():
    out = []
    for fp in sorted(glob.glob(os.path.join(DDIR, "cards", "*.md"))):
        txt = open(fp, encoding="utf-8").read()
        m = re.match(r"---\n(.*?)\n---\n(.*)", txt, re.S)
        if not m:
            continue
        meta = dict(re.findall(r"^(\w+):\s*(.*)$", m.group(1), re.M))
        out.append({"id": meta.get("id"), "title": meta.get("title", ""), "tags": meta.get("tags", "").split(),
                    "source": meta.get("source", ""), "text": m.group(2).strip()})
    return out


RULES = load_rules()
RULE = {r["id"]: r for r in RULES}
CARDS = load_cards()


def _toks(t):
    return re.findall(r"[a-z0-9_]+", str(t or "").lower())


def retrieve(query, k=8, cards=None):
    """BM25 over card tags (weighted x3), title and text. Pure Python, deterministic."""
    cards = CARDS if cards is None else cards
    docs = [_toks(" ".join(c["tags"]) * 1 + " " + " ".join(c["tags"]) + " " + " ".join(c["tags"]) + " " + c["title"] + " " + c["text"]) for c in cards]
    q = set(_toks(query))
    if not q or not docs:
        return []
    N = len(docs)
    avg = sum(len(d) for d in docs) / N
    df = {t: sum(1 for d in docs if t in d) for t in q}
    k1, b = 1.4, 0.75
    scored = []
    for i, d in enumerate(docs):
        s = 0.0
        for t in q:
            f = d.count(t)
            if not f:
                continue
            idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * len(d) / avg))
        if s > 0:
            scored.append((s, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [cards[i] for _, i in scored[:k]]


# ------------------------------------------------------------------ JSON schema (sent to Ollama) and validation
def _str(maxlen=TEXT_MAX):
    return {"type": "string", "maxLength": maxlen}


def shot_schema(ids, n_lines=0, sizes=None):
    props = {
        "id": {"type": "string", "enum": list(ids)},
        "size": {"type": "string", "enum": list(sizes or G.SIZES)},
        "angle": {"type": "string", "enum": list(G.ANGLES)},
        "move": {"type": "string", "enum": MOVE_KEYS},
        "move_reason": _str(), "move_start": _str(160), "move_end": _str(160),
        "move_speed": {"type": "string", "enum": list(SPEEDS)}, "holds": _str(160),
        "function": {"type": "string", "enum": list(G.FUNCTIONS)},
        "job": {"type": "string", "enum": list(G.JOBS)},
        "title": _str(80), "action": _str(), "beat": _str(200), "emotion": _str(60), "eye_trace": _str(160),
        "screen_direction": {"type": "string", "enum": [d for d in G.SCREEN_DIRECTIONS if d]},
        "length_s": {"type": "number"},
        "sfx": {"type": "array", "items": _str(80), "maxItems": 2},
        "why": _str(200),
    }
    req = [k for k in props if k not in ("sfx",)]
    if n_lines:
        props["lines"] = {"type": "array", "items": {"type": "object", "properties": {
            "index": {"type": "integer", "minimum": 0, "maximum": n_lines - 1}, "action": _str(160)}, "required": ["index", "action"]}}
    return {"type": "object", "properties": props, "required": req}


def plan_schema(ids, n_lines=0, with_scene=True):
    sch = {"type": "object", "properties": {
        "shots": {"type": "array", "items": shot_schema(ids, n_lines), "minItems": len(ids), "maxItems": len(ids)}},
        "required": ["shots"]}
    if with_scene:
        sch["properties"]["scene"] = {"type": "object", "properties": {
            "goal": _str(200), "turn": _str(200), "outcome": {"type": "string", "enum": list(OUTCOMES)},
            "still_shot": {"type": "string", "enum": list(ids)}},
            "required": ["goal", "turn", "outcome", "still_shot"]}
        sch["required"].append("scene")
    return sch


def _clip(v, n=TEXT_MAX):
    return re.sub(r"\s+", " ", str(v)).strip()[:n]


def validate_plan(answer, ids, n_lines=0, with_scene=True):
    """Whole-answer check. Returns {"scene": {...}, "shots": {id: {...}}}; raises DirectorError('invalid')."""
    bad = DirectorError("invalid", "The local AI answer did not fit the plan; nothing from it was used.")
    if not isinstance(answer, dict) or not isinstance(answer.get("shots"), list):
        raise bad
    shots = {}
    for a in answer["shots"]:
        if not isinstance(a, dict) or a.get("id") not in ids or a["id"] in shots:
            raise bad
        o = {"id": a["id"]}
        for k, allowed in (("size", G.SIZES), ("angle", G.ANGLES), ("move", MOVE_KEYS), ("function", G.FUNCTIONS),
                           ("job", G.JOBS), ("move_speed", SPEEDS), ("screen_direction", G.SCREEN_DIRECTIONS)):
            v = a.get(k)
            if v in (None, ""):
                continue
            if v not in allowed:
                raise bad
            o[k] = v
        for k in ("move_reason", "move_start", "move_end", "holds", "title", "action", "beat", "emotion", "eye_trace", "why"):
            v = a.get(k)
            if v is None:
                continue
            if not isinstance(v, str):
                raise bad
            if v.strip():
                o[k] = _clip(v)
        if "length_s" in a:
            try:
                L = float(a["length_s"])
            except Exception:
                raise bad
            if not (0 < L <= 120):
                raise bad
            o["length_s"] = round(L, 1)
        sfx = a.get("sfx") or []
        if not isinstance(sfx, list) or not all(isinstance(x, str) for x in sfx):
            raise bad
        o["sfx"] = [_clip(x, 80) for x in sfx if x.strip()][:2]
        lines = a.get("lines") or []
        if not isinstance(lines, list):
            raise bad
        o["lines"] = []
        for ln in lines:
            if not isinstance(ln, dict) or not isinstance(ln.get("index"), int) or not (0 <= ln["index"] < n_lines):
                raise bad
            o["lines"].append({"index": ln["index"], "action": _clip(ln.get("action") or "", 160)})
        shots[a["id"]] = o
    if set(shots) != set(ids):
        raise bad
    used = [ln["index"] for o in shots.values() for ln in o["lines"]]
    if len(used) != len(set(used)):
        raise bad
    scene = {}
    if with_scene:
        sc = answer.get("scene")
        if not isinstance(sc, dict):
            raise bad
        if sc.get("outcome") not in OUTCOMES or sc.get("still_shot") not in ids:
            raise bad
        scene = {"goal": _clip(sc.get("goal") or "", 200), "turn": _clip(sc.get("turn") or "", 200), "outcome": sc["outcome"],
                 "still_shot": sc["still_shot"], "adaptation_note": ""}
    return {"scene": scene, "shots": shots}


# ------------------------------------------------------------------ local model client
def reachable(base=OLLAMA_URL, timeout=2):
    try:
        with urllib.request.urlopen(base + "/api/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def installed(base=OLLAMA_URL, model=DEFAULT_MODEL, timeout=3):
    try:
        with urllib.request.urlopen(base + "/api/tags", timeout=timeout) as r:
            names = [m.get("name") for m in json.loads(r.read().decode("utf-8")).get("models", [])]
        return model in names or (model + ":latest") in names
    except Exception:
        return False


def _ps(base):
    try:
        with urllib.request.urlopen(base + "/api/ps", timeout=2) as r:
            ms = json.loads(r.read().decode("utf-8")).get("models", [])
        return max(((m.get("size_vram") or 0, m.get("size") or 0) for m in ms), default=(0, 0))
    except Exception:
        return (0, 0)


def unload(base, model):
    try:
        req = urllib.request.Request(base + "/api/generate", data=json.dumps({"model": model, "keep_alive": 0}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass


def ollama_chat(system, user, schema, model=DEFAULT_MODEL, base=OLLAMA_URL, timeout=TIMEOUT_S, should_stop=None, temperature=0.4, num_predict=None, images=None, num_ctx=NUM_CTX, num_gpu=None):
    """One JSON-schema-constrained chat call. Yields (closes the connection) when should_stop() turns True.
    Returns (answer, stats). Raises DirectorError(offline|timeout|yield|invalid).
    `num_predict` caps the answer's length: without it a model that runs on past its answer writes until its window is
    full (seen 2026-11-15: 50 s, then an answer that was no longer JSON)."""
    body = {"model": model, "stream": False, "think": False, "format": schema, "keep_alive": 0,
            "options": {"temperature": temperature, "num_ctx": num_ctx},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if num_gpu is not None:
        body["options"]["num_gpu"] = int(num_gpu)
    if images:
        body["messages"][1]["images"] = images
    if num_predict:
        body["options"]["num_predict"] = int(num_predict)
    u = urllib.parse.urlparse(base)
    conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout + 10)  # the loop below owns the deadline
    res = {}

    def work():
        try:
            conn.request("POST", "/api/chat", json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
            r = conn.getresponse()
            res["status"], res["data"] = r.status, r.read()
        except Exception as e:  # closed by us, refused, timed out
            res["err"] = e

    t0 = time.time()
    th = threading.Thread(target=work, daemon=True)
    th.start()
    vram = (0, 0)
    stop = None
    while th.is_alive():
        th.join(2.0)
        if not th.is_alive():
            break
        v = _ps(base)
        if v[0] > vram[0]:
            vram = v
        if not th.is_alive():  # it answered (or was refused) while we looked at VRAM: not a timeout
            break
        if should_stop and should_stop():
            stop = "yield"
        elif time.time() - t0 > timeout:
            stop = "timeout"
        if stop:
            try:
                conn.sock and conn.sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            conn.close()
            th.join(3.0)
            break
    wall = round(time.time() - t0, 1)
    unload(base, model)
    if stop == "yield":
        raise DirectorError("yield", "Stopped so the video run can use the GPU (H3 goes first).")
    if stop == "timeout":
        raise DirectorError("timeout", f"No answer from the local AI in {timeout} s.")
    if isinstance(res.get("err"), (socket.timeout, TimeoutError)):
        raise DirectorError("timeout", f"No answer from the local AI in {timeout} s.")
    if "err" in res:
        raise DirectorError("offline", "Local AI is not running. Open Ollama to use the director's AI.")
    if res.get("status") != 200:
        raise DirectorError("offline", f"Local AI answered with an error ({res.get('status')}). Is '{model}' installed?")
    try:
        r = json.loads(res["data"].decode("utf-8"))
        answer = json.loads((r.get("message") or {}).get("content") or "{}")
    except Exception:
        raise DirectorError("invalid", "The local AI answer was not JSON; nothing from it was used.")
    if r.get("done_reason") == "length":
        raise DirectorError("invalid", "The local AI ran out of space. Use a shorter script or a single scene.")
    ev, ed = r.get("eval_count") or 0, (r.get("eval_duration") or 0) / 1e9
    stats = {"model": model, "wall_s": wall, "prompt_tokens": r.get("prompt_eval_count") or 0, "output_tokens": ev,
             "tokens_per_s": round(ev / ed, 1) if ed else None, "load_s": round((r.get("load_duration") or 0) / 1e9, 1),
             "vram_gb": round(vram[0] / 1e9, 2), "model_gb": round(vram[1] / 1e9, 2),
             "spilled": bool(vram[1] and vram[0] < vram[1] * 0.95)}
    return answer, stats


class LocalAI:
    """Takes the GPU lane for each call and yields to H3. `chat` is injectable for offline tests."""

    def __init__(self, lane_dir=None, h3_busy=None, base=OLLAMA_URL, model=DEFAULT_MODEL, timeout=TIMEOUT_S, chat=None,
                 lane_wait_s=LANE_WAIT_S):
        self.lane_dir, self.h3_busy, self.base, self.model, self.timeout = lane_dir, h3_busy, base, model or DEFAULT_MODEL, timeout
        self.chat, self.lane_wait_s = chat, lane_wait_s
        self.calls = []

    def available(self):
        return bool(self.chat) or reachable(self.base)

    def _stop(self):
        if self.h3_busy and self.h3_busy():
            return True
        return bool(self.lane_dir and gpu_lane.state(self.lane_dir).get("h3_waiting"))

    def __call__(self, system, user, schema, job="director"):
        tok = None
        if self.lane_dir:
            try:
                tok = gpu_lane.acquire(self.lane_dir, "director", job=job, timeout_s=self.lane_wait_s, ttl_s=self.timeout + 60, h3_busy=self.h3_busy)
            except gpu_lane.LaneBusy as e:
                raise DirectorError("busy", str(e) + ". The director used the rules this time.")
        try:
            if self.chat:
                ans, st = self.chat(system, user, schema)
            else:
                ans, st = ollama_chat(system, user, schema, self.model, self.base, self.timeout, should_stop=self._stop)
            self.calls.append(st)
            return ans, st
        finally:
            if tok:
                gpu_lane.release(self.lane_dir, tok)


# ------------------------------------------------------------------ helpers
def _cap(t):
    t = str(t or "").strip().rstrip(".")
    return t[:1].upper() + t[1:]


def _cast_index(project):
    return {c.get("id"): c for c in (project or {}).get("cast", []) or [] if isinstance(c, dict)}


def _is_set(v):
    return v not in (None, "", [], {}) and not (isinstance(v, str) and not v.strip())


def _seal_defaults(shot):
    mv, size = shot.get("move") or "static", shot.get("size") or "MS"
    order = ["EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU"]
    i = order.index(size) if size in order else 3
    lab = lambda k: ("an " if G.SIZES[k][0][:1].lower() in "aeiou" else "a ") + G.SIZES[k][0].lower()
    if mv in ("push_in", "push_through"):
        return f"on {lab(size)}", f"on {lab(order[min(i + 1, 6)])}", "slow", "the subject keeps their mark"
    if mv in ("pull_back", "reverse_track"):
        return f"on {lab(size)}", f"on {lab(order[max(i - 1, 0)])}", "slow", "the subject keeps their mark"
    if mv in ("crane_up", "tilt_up"):
        return "at the subject", "above them, showing the sky or the height", "slow", "the horizon stays level"
    if mv in ("crane_down", "tilt_down"):
        return "above the scene", "at the subject's level", "slow", "the horizon stays level"
    if mv in ("track_follow", "track_lateral", "aerial_glide"):
        return "beside the subject", "the same distance further along", "steady", "the distance to the subject"
    if mv == "pan":
        return "on the subject", "on what they look at", "slow", "the camera position"
    if mv == "orbit":
        return "in front of the subject", "a quarter turn round to their profile", "slow", "the subject stays still and centred"
    return "", "", "slow", ""


def sealed_phrase(shot):
    mv = shot.get("move") or "static"
    base = G.MOVES.get(mv, (mv, "", mv))[2]
    if mv == "static":
        return base
    bits = [base]
    if shot.get("move_speed"):
        bits.append(shot["move_speed"])
    if shot.get("move_start") and shot.get("move_end"):
        bits.append(f"from {shot['move_start']} to {shot['move_end']}")
    s = ", ".join(bits)
    if shot.get("holds"):
        s += f"; {shot['holds']}"
    return s


def _framing(shot):
    size, angle = shot.get("size") or "MS", shot.get("angle") or "eye"
    return G.SIZES[size][2] + (", " + G.ANGLES[angle][2] if angle != "eye" else ", eye level")


def _strip_banned(t, banned=BANNED):
    if not t:
        return t, []
    found = [b for b in banned if re.search(r"\b" + re.escape(b) + r"\b", t, re.I)]
    if found:
        t = re.sub(r"\b(" + "|".join(re.escape(b) for b in banned) + r")\b", "", t, flags=re.I)
        t = re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s{2,}", " ", t)).strip()
        t = re.sub(r"\b([Aa])n (?=[^aeiouhAEIOUH\W])", r"\1 ", t)  # "an epic figure" -> "a figure"
    return t, found


RESPECT_BAD = ("mocking", "mocked", "sexy", "sensual", "seductive", "erotic", "cleavage", "grotesque", "goofy", "silly",
               "clownish", "cartoonish", "underfoot", "kicks the", "kicking the", "steps on the", "shoe sole", "soles toward")
APPEARANCE = r"(?:a|an|with|wearing|dressed in|whose)\b"


ANGLE_RUN = 4  # this many eye-level shots in a row reads flat


def _norm_title(t):
    return re.sub(r"[^a-z0-9 ]", "", str(t or "").lower()).strip()


def _short(t, words=7):
    """First clause of a sentence as a title: at most `words` words, no end punctuation."""
    t = re.split(r"[.;:!?\n]", str(t or "").strip(), maxsplit=1)[0].strip()
    w = t.split()
    return _cap(" ".join(w[:words]).rstrip(",")) if w else ""


def _other_angle(project, shot, ctx=None):
    """A camera height other than eye level that suits the shot's job. Sacred figures are never looked down on."""
    fn = shot.get("function") or ""
    if fn == "detail" or shot.get("size") == "INSERT":
        return ""
    if fn in ("establish", "reveal", "exit") and not PR.sacred_in_shot(project, shot):
        return "high"
    if fn in ("reaction", "shift", "aftermath") and not ctx:  # a side view needs a free camera; with a World map keep the spot
        return "profile"
    return "low"


# ------------------------------------------------------------------ self-check (code; rule ids from rules.json)
CODE_RULES = ("one_move", "sealed_move", "start_supports_move", "screen_direction", "line_180", "identity_locked",
              "world_positions", "respect_sacred", "look_consistent", "banned_words", "lengths_fit", "establish_first",
              "scale_in_wide", "speaker_shown", "valid_fields", "distinct_titles", "varied_angles")


REPAIRABLE = ("one_move", "sealed_move", "start_supports_move", "identity_locked", "respect_sacred", "banned_words", "valid_fields",
              "screen_direction", "distinct_titles", "varied_angles")


def find_issues(project, shots, ctx=None, pinned=None, target_s=None, model=None):
    """-> list of {rule, shot, message}. Pure: does not change the shots."""
    pinned = pinned or {}
    ctx = ctx or {}
    out = []
    add = lambda r, s, m: out.append({"rule": r, "shot": s, "message": m})
    cast_ix = _cast_index(project)
    loc = ctx.get("location") or {}
    scene_cast = {c.get("ref") for c in ctx.get("cast") or []}
    stands = set((loc.get("standpoints") or {}).keys()) if loc else set()
    prev = None
    for i, s in enumerate(shots):
        sid = s.get("id")
        for k, allowed in (("size", G.SIZES), ("angle", G.ANGLES), ("move", G.MOVES), ("function", G.FUNCTIONS), ("job", G.JOBS)):
            if s.get(k) and s[k] not in allowed:
                add("valid_fields", sid, f"{k} '{s[k]}' is not in the app's list")
        words = [w for w in SC.moves_in_text(s.get("camera_move")) if w != "static"]
        major = [w for w in words if w not in G.SECONDARY_MOVES]
        if (len(major) >= 2 or len(words) >= 3) and not re.search(r"\b(as|when|once|until)\b", s.get("camera_move") or ""):
            add("one_move", sid, f"asks for {len(words)} camera moves")
        mv = s.get("move") or "static"
        if mv not in ("static", "custom", "rack_focus", "handheld") and not (s.get("move_start") and s.get("move_end")):
            add("sealed_move", sid, "the move has no start and end")
        if mv in PUSHES and s.get("size") in TIGHT:
            add("start_supports_move", sid, f"a push-in cannot start from {'an' if s['size'] == 'ECU' else 'a'} {G.SIZES[s['size']][0].lower()}")
        if mv in ("pull_back", "reverse_track") and s.get("size") == "EWS":
            add("start_supports_move", sid, "a pull-back cannot start from an extreme wide")
        if prev and prev.get("screen_direction") in ("l_to_r", "r_to_l") and s.get("screen_direction") in ("l_to_r", "r_to_l") \
                and prev["screen_direction"] != s["screen_direction"] and not s.get("crosses_line_ok"):
            same = {c.get("id") for c in prev.get("cast") or []} & {c.get("id") for c in s.get("cast") or []}
            if same or not (prev.get("cast") or s.get("cast")):
                add("screen_direction", sid, "movement flips direction from the shot before")
        text = " ".join(str(s.get(k) or "") for k in ("title", "action", "beat", "eye_trace", "move_reason"))
        for c in s.get("cast") or []:
            card = cast_ix.get(c.get("id"))
            if card and (card.get("identity_locked") or card.get("identity_line")):
                nm = re.escape(card.get("name") or card.get("id"))
                if re.search(r"\b" + nm + r"\b,?\s+" + APPEARANCE, s.get("action") or "", re.I):
                    add("identity_locked", sid, f"describes how {card.get('name')} looks; the Cast card's words are used instead")
        if ctx.get("location_ref") and s.get("location") and s["location"] != ctx["location_ref"]:
            add("world_positions", sid, "uses a place that is not this scene's place")
        if stands and s.get("standpoint") and s["standpoint"] not in stands:
            add("world_positions", sid, f"camera spot '{s['standpoint']}' is not on the World map")
        if scene_cast:
            extra = [c.get("id") for c in s.get("cast") or [] if c.get("id") not in scene_cast]
            if extra:
                add("world_positions", sid, f"has people who are not in the scene ({', '.join(map(str, extra))})")
        sacred = PR.sacred_in_shot(project, s)
        if sacred:
            low = text.lower()
            hit = [w for w in RESPECT_BAD if w in low]
            if hit:
                add("respect_sacred", sid, f"framing words not right for {', '.join(sacred)}: {', '.join(hit)}")
            if s.get("angle") == "dutch" and "angle" not in pinned.get(sid, ()):
                add("respect_sacred", sid, f"tilted frame on {', '.join(sacred)}")
        ap = s.get("aperture")
        if ap and ap not in ("auto", "off") and "aperture" not in pinned.get(sid, ()):
            fst = float(ap.split("/")[1])
            if (s.get("size") in WIDE and fst < 4) or (s.get("size") in ("CU", "ECU", "MCU") and fst > 5.6):
                add("look_consistent", sid, f"depth of field {ap} does not suit a {G.SIZES.get(s.get('size'), ('',))[0].lower()}")
        for k, v in (pinned.get("_look") or {}).items():
            if s.get(k) != v:
                add("look_consistent", sid, f"the look you chose ({k}) is missing")
        if sacred and s.get("size") in ("CU", "ECU", "MCU") and s.get("atmosphere") in ("smoke", "rain"):
            add("look_consistent", sid, "thick air over a sacred face")
        if any(_strip_banned(str(s.get(k) or ""))[1] for k in ("title", "action", "beat", "eye_trace", "move_reason", "camera_move")):
            add("banned_words", sid, "uses empty praise words")
        if s.get("size") in WIDE and (s.get("cast") or ctx.get("cast")) and not re.search(
                r"\b(figure|person|man|woman|boy|girl|child|baby|door|doorway|tree|hut|temple|rock|" + "|".join(
                    re.escape((cast_ix.get(c.get("id")) or {}).get("name") or str(c.get("id"))) for c in (s.get("cast") or [{"id": "x"}])) + r")\b",
                text, re.I):
            add("scale_in_wide", sid, "a wide shot without something of known size")
        for d in s.get("dialogue") or []:
            spk = d.get("speaker") or ""
            ids = {c.get("id") for c in s.get("cast") or []}
            if spk and spk not in ids and s.get("angle") not in ("ots",):
                add("speaker_shown", sid, f"{O.ph_name(spk) if spk.startswith('?') else (cast_ix.get(spk) or {}).get('name', spk)} speaks but is not in the shot")
        need = sum(len(str(d.get("line") or "").split()) for d in s.get("dialogue") or []) / WPS + (0.6 if s.get("dialogue") else 0)
        if need and float(s.get("length_s") or 0) < need:
            add("speaker_shown", sid, f"is {s.get('length_s')} s but its lines need about {need:.1f} s")
        prev = s
    seen = {}
    for s in shots:
        t = _norm_title(s.get("title"))
        if t and t in seen and "title" not in pinned.get(s.get("id"), ()):
            add("distinct_titles", s.get("id"), f"has the same title as {seen[t]}")
        seen.setdefault(t, s.get("id"))
    run = []
    for s in shots + [None]:
        if s is not None and s.get("angle") == "eye":  # shots without the field (older projects) do not count
            run.append(s)
            continue
        if len(run) >= ANGLE_RUN:
            free = [x for x in run[2::3] if "angle" not in pinned.get(x.get("id"), ()) and _other_angle(project, x, ctx)]
            for x in free:
                add("varied_angles", x.get("id"), f"is the third or later of {len(run)} eye-level shots in a row")
        run = []
    if shots and not any(s.get("size") in WIDE or s.get("function") == "establish" for s in shots[:2]):
        add("establish_first", shots[0].get("id"), "the scene starts without showing the place")
    m = model or {}
    mn, mx = float(m.get("min_shot_s") or 1), float(m.get("max_shot_s") or 60)
    for s in shots:
        L = float(s.get("length_s") or 0)
        if L < mn - 1e-6 or L > mx + 1e-6:
            add("lengths_fit", s.get("id"), f"{L:g} s is outside {mn:g}-{mx:g} s")
    if target_s and shots and "_length" not in pinned:
        tot = sum(float(s.get("length_s") or 0) for s in shots)
        if abs(tot - target_s) > max(1.0, 0.15 * target_s):
            add("lengths_fit", shots[-1].get("id"), f"the scene is {tot:.1f} s, target {target_s:g} s")
    return out


def _fix_one(project, shots, issue, ctx, pinned, target_s, model):
    """Deterministic repair for one issue. Returns a plain-words note, or '' when it can only warn."""
    s = next((x for x in shots if x.get("id") == issue["shot"]), None)
    if s is None:
        return ""
    r, sid = issue["rule"], s.get("id")
    pin = set(pinned.get(sid, ()))
    if r == "valid_fields":
        for k, allowed, d in (("size", G.SIZES, "MS"), ("angle", G.ANGLES, "eye"), ("move", G.MOVES, "static"), ("function", G.FUNCTIONS, ""), ("job", G.JOBS, "")):
            if s.get(k) and s[k] not in allowed:
                s[k] = d
        return "unknown values replaced with app defaults"
    if r == "one_move":
        s["camera_move"] = sealed_phrase(s)
        return f"kept one camera move ({G.MOVES.get(s.get('move'), ('',))[0].lower()})"
    if r == "sealed_move":
        a, b, sp, holds = _seal_defaults(s)
        s.setdefault("move_speed", sp)
        if not s.get("move_start"):
            s["move_start"] = a
        if not s.get("move_end"):
            s["move_end"] = b
        if not s.get("holds"):
            s["holds"] = holds
        s["camera_move"] = sealed_phrase(s)
        return "the move now has a start, an end and a speed"
    if r == "start_supports_move":
        if "size" not in pin and s.get("size") in TIGHT:
            s["size"] = "CU"
            s["framing"] = _framing(s)
            s["camera_move"] = sealed_phrase(s)
            return "starts on a close-up so the push-in has room"
        if "move" not in pin:
            s["move"] = "static"
            s["camera_move"] = sealed_phrase(s)
            return "camera kept still: the start frame has no room for that move"
        return ""
    if r == "screen_direction":
        i = shots.index(s)
        s["screen_direction"] = shots[i - 1].get("screen_direction")
        return "keeps the same screen direction as the shot before"
    if r == "identity_locked":
        for c in s.get("cast") or []:
            card = _cast_index(project).get(c.get("id"))
            if card:
                nm = re.escape(card.get("name") or card.get("id"))
                s["action"] = re.sub(r"(\b" + nm + r"\b),?\s+" + APPEARANCE + r"[^,.;]*[,]?", r"\1", s.get("action") or "", flags=re.I).strip()
        return "removed look words; the locked Cast lines are used as written"
    if r == "world_positions":
        if ctx.get("location_ref"):
            s["location"] = ctx["location_ref"]
        loc = ctx.get("location") or {}
        if s.get("standpoint") and s["standpoint"] not in (loc.get("standpoints") or {}):
            s["standpoint"] = ""
            s["needs_set_frame"] = True
        sc = {c.get("ref") for c in ctx.get("cast") or []}
        if sc:
            s["cast"] = [c for c in s.get("cast") or [] if c.get("id") in sc]
        return "uses only this scene's place, cameras and people"
    if r == "respect_sacred":
        for k in ("title", "action", "beat", "eye_trace", "move_reason"):
            v = s.get(k) or ""
            for w in RESPECT_BAD:
                v = re.sub(re.escape(w), "", v, flags=re.I)
            s[k] = re.sub(r"\s{2,}", " ", v).strip()
        if s.get("angle") == "dutch" and "angle" not in pin:
            s["angle"] = "eye"
            s["framing"] = _framing(s)
        return "framed with respect: level camera, no mocking or sexualised words"
    if r == "look_consistent":
        look = pinned.get("_look") or {}
        for k, v in look.items():
            s[k] = v
        if s.get("aperture") not in ("auto", "off", None) and "aperture" not in pin and s.get("aperture") not in look.values():
            s["aperture"] = "auto"
        if s.get("atmosphere") in ("smoke", "rain") and PR.sacred_in_shot(project, s) and "atmosphere" not in look:
            s["atmosphere"] = "thin_haze"
        return "depth of field follows the shot size and your look reaches this shot"
    if r == "banned_words":
        for k in ("title", "action", "beat", "eye_trace", "move_reason", "camera_move"):
            if s.get(k):
                s[k] = _strip_banned(s[k])[0]
        return "removed empty praise words"
    if r == "speaker_shown":
        for d in s.get("dialogue") or []:
            spk = d.get("speaker")
            if spk and spk not in {c.get("id") for c in s.get("cast") or []}:
                s.setdefault("cast", []).append({"id": spk, "position": ""})
        need = sum(len(str(d.get("line") or "").split()) for d in s.get("dialogue") or []) / WPS + (0.6 if s.get("dialogue") else 0)
        mx = float((model or {}).get("max_shot_s") or 60)
        if need and float(s.get("length_s") or 0) < need:
            s["length_s"] = round(min(mx, math.ceil(need * 10) / 10), 1)
            s.setdefault("_len_pinned", True)
        return "shows the speaker and is long enough for the line"
    if r == "lengths_fit":
        mn, mx = float((model or {}).get("min_shot_s") or 1), float((model or {}).get("max_shot_s") or 60)
        if target_s and "_length" not in pinned:
            fixed = [x for x in shots if x.get("_len_pinned")]
            rest = [x for x in shots if not x.get("_len_pinned")]
            left = max(mn * len(rest), target_s - sum(float(x["length_s"]) for x in fixed))
            if rest:
                for x, L in zip(rest, PL.fit_lengths([max(0.5, float(x.get("length_s") or 1)) for x in rest], left, None, mx)):
                    x["length_s"] = L
        for x in shots:
            x["length_s"] = round(min(mx, max(mn, float(x.get("length_s") or mn))), 1)
        return "lengths refitted to the target and the model's limits"
    if r == "distinct_titles":
        others = {_norm_title(x.get("title")) for x in shots if x is not s}
        for cand in (_short(s.get("beat")), _short(s.get("action")),
                     f"{s.get('title')} ({G.SIZES.get(s.get('size'), ('shot',))[0].lower()})", f"{s.get('title')} ({sid})"):
            if cand and _norm_title(cand) not in others:
                s["title"] = cand
                return "given its own title"
        return ""
    if r == "varied_angles":
        a = _other_angle(project, s, ctx)
        if not a or "angle" in pin:
            return ""
        s["angle"] = a
        s["framing"] = _framing(s)
        return f"camera height varied ({G.ANGLES[a][0].lower()}) after a run of eye-level shots"
    return ""  # establish_first, scale_in_wide, line_180: shown as warnings with the rule text


def self_check(project, shots, ctx=None, pinned=None, target_s=None, model=None):
    """Fix what code can fix, in place. Returns {shot_id: {"fixed": [...], "warnings": [...]}} (plain words)."""
    pinned = pinned or {}
    rep = {s.get("id"): {"fixed": [], "warnings": []} for s in shots}
    for _ in range(3):
        issues = find_issues(project, shots, ctx, pinned, target_s, model)
        if not issues:
            break
        progress = False
        for it in issues:
            note = _fix_one(project, shots, it, ctx or {}, pinned, target_s, model)
            ent = rep.setdefault(it["shot"], {"fixed": [], "warnings": []})
            if note:
                progress = True
                if note not in ent["fixed"]:
                    ent["fixed"].append(note)
        if not progress:
            break
    for it in find_issues(project, shots, ctx, pinned, target_s, model):
        msg = f"{it['message']}. {RULE[it['rule']]['rule']}"
        ent = rep.setdefault(it["shot"], {"fixed": [], "warnings": []})
        if msg not in ent["warnings"]:
            ent["warnings"].append(msg)
    for s in shots:
        s.pop("_len_pinned", None)
    q = {"shots": shots, "scenes": [], "world": (project or {}).get("world", []), "cast": (project or {}).get("cast", []),
         "settings": (project or {}).get("settings", {}), "default_model": (project or {}).get("default_model")}
    try:
        for it in LINT.lint(q):
            if it.get("severity") == "warn" and it.get("rule") in ("line_180", "screen_direction", "eyeline", "jump_cut"):
                for sid in it.get("shots") or []:
                    if sid in rep and it["message"] not in rep[sid]["warnings"]:
                        rep[sid]["warnings"].append(it["message"] + (" " + it["fix"] if it.get("fix") else ""))
    except Exception:
        pass
    return rep


# ------------------------------------------------------------------ prompts
def _system(lines_n=0, sacred=False, n=0):
    rules = "\n".join(f"- [{r['id']}] {r['rule']}" for r in RULES if r["source"] != "mythology-faithful-adaptation" or sacred)
    return ("You are the film director's assistant inside a storyboard app. You plan one scene as a shot list for short AI video "
            "clips. You get the scene, the people, the place, a draft from simple rules and a few technique cards. "
            f"Return exactly {n} shots with the draft's ids in order. You may change size, camera height, move, story job, change, "
            "length, title and action to tell the scene better. Plain words, present tense, describe only what is seen and heard. "
            "Never describe how a cast member looks (face, hair, clothes, colours): the app copies their locked lines itself. "
            "One camera move per shot, sealed with move_start, move_end, move_speed and holds (what stays still). "
            "Give every shot its own title that says what is new in it; never repeat the draft's title on two shots. "
            "Vary the camera height with the story (low for strength, high for smallness, profile for a held look); "
            "not every shot at eye level. "
            "'why' is one short sentence for the user explaining the choice. "
            + ("Place each spoken line on one shot by its index, with one small functional action; never rewrite the line. " if lines_n else "")
            + "Rules:\n" + rules)


def _slim(s):
    return {k: s.get(k) for k in ("id", "size", "angle", "move", "function", "job", "length_s", "title", "action") if s.get(k) not in (None, "")}


def _user_payload(project, base, ctx, idea, beats, lines, cards, target_s, sacred):
    cast_ix = _cast_index(project)
    people = []
    for c in (ctx or {}).get("cast") or []:
        people.append({"id": c.get("ref"), "name": c.get("name"), "sacred": bool(PR.is_sacred(project, cast_ix.get(c.get("ref")) or {"name": c.get("name")}))})
    loc = (ctx or {}).get("location") or {}
    return json.dumps({
        "scene": idea, "beats": beats[:12], "target_seconds": target_s, "people": people,
        "place": (ctx or {}).get("location_name") or "", "cameras_on_map": sorted((loc.get("standpoints") or {}).keys()),
        "sacred_story": sacred, "lines": [{"index": i, "speaker": O.ph_name(d.get("speaker") or "") if str(d.get("speaker") or "").startswith("?") else d.get("speaker"), "line": d.get("line")} for i, d in enumerate(lines)],
        "draft": [_slim(s) for s in base], "cards": [{"title": c["title"], "text": c["text"]} for c in cards],
    }, ensure_ascii=False)


# ------------------------------------------------------------------ merge (never overwrite pinned fields)
LLM_FIELDS = ("size", "angle", "move", "move_reason", "move_start", "move_end", "move_speed", "holds", "function", "job",
              "title", "action", "beat", "emotion", "eye_trace", "screen_direction", "length_s")


def merge(shots, got, pinned=None):
    """Write the model's values into planned shots, skipping pinned fields. Returns {id: [changed fields]}."""
    pinned = pinned or {}
    changed = {}
    for s in shots:
        a = got.get(s["id"]) or {}
        pin = set(pinned.get(s["id"], ()))
        ch = []
        for k in LLM_FIELDS:
            if k in a and k not in pin and a[k] != s.get(k):
                s[k] = a[k]
                ch.append(k)
        if a.get("why"):
            s.setdefault("planner", {})["why"] = a["why"]
        s["framing"] = _framing(s)
        s["camera_move"] = sealed_phrase(s)
        s["purpose"] = f"{s.get('job') or 'action'}: {s.get('move_reason') or ''}".strip()
        changed[s["id"]] = ch
    return changed


def place_lines(shots, lines, got=None):
    """Put script lines on shots: the model's choice when given, else in order on shots that show people."""
    for s in shots:
        s["dialogue"] = []
    if not lines:
        return
    placed = set()
    if got:
        for s in shots:
            for ln in (got.get(s["id"]) or {}).get("lines") or []:
                d = dict(lines[ln["index"]])
                if ln.get("action"):
                    d["action"] = ln["action"]
                s["dialogue"].append(d)
                placed.add(ln["index"])
    rest = [i for i in range(len(lines)) if i not in placed]
    if not rest:
        return
    talk = [s for s in shots if s.get("size") not in WIDE and s.get("function") not in ("establish", "detail")] or shots
    for k, i in enumerate(rest):
        spk = lines[i].get("speaker")
        pick = next((s for s in talk if spk in {c.get("id") for c in s.get("cast") or []} and not s["dialogue"]), None)
        (pick or talk[min(len(talk) - 1, k * len(talk) // len(rest))])["dialogue"].append(dict(lines[i]))


SFX_WORDS = ("thunder", "bell", "bells", "knock", "cry", "cries", "wind", "roar", "roars", "crash", "footsteps", "splash", "conch",
             "drum", "drums", "birds", "thunderclap", "gong", "chant", "rumble", "howl")


def place_sfx(shots, beats, got=None):
    """Sound cues only where the story turns on a sound; each cue once per scene (the model's choice first)."""
    used = set()
    for s in shots:
        for c in (got or {}).get(s["id"], {}).get("sfx") or []:
            used.update(w for w in SFX_WORDS if re.search(r"\b" + w + r"\b", c.lower()))
    for i, s in enumerate(shots):
        s.setdefault("sfx", [])
        cues = list((got or {}).get(s["id"], {}).get("sfx") or [])
        if not cues:
            src = " ".join([s.get("action") or ""] + ([beats[i]] if i < len(beats) else [])).lower()
            cues = [w for w in SFX_WORDS if w not in used and re.search(r"\b" + w + r"\b", src)][:1]
            used.update(cues)
        for c in cues:
            if not any((x.get("prompt") or "") == c for x in s["sfx"] if isinstance(x, dict)):
                s["sfx"].append({"prompt": c, "at_s": 0.0, "seconds": 2.0, "bed": False, "suggested_by": "director"})


# ------------------------------------------------------------------ plan a scene
def _scene_card_rules(shots, idea, sacred):
    still = next((s["id"] for s in shots if s.get("move") == "static" and s.get("function") in ("shift", "reaction", "power")),
                 shots[len(shots) // 2]["id"] if shots else "")
    turn = next((s.get("beat") or s.get("title") for s in shots if s.get("function") in ("shift", "reveal", "impact")), "")
    return {"goal": idea[:200], "turn": turn or "", "outcome": "yes-but", "still_shot": still,
            "adaptation_note": ADAPT_NOTE if sacred else "",
            "source": "rules"}


def plan(project, idea="", target_s=0, ai=None, scene_ctx=None, look=None, look_pinned=None, lines=None, beats=None,
         count=None, arc=None, hero=None, object=None, place=None, scene_id=None, model_id=None, use_ai=True):
    """Director plan for one scene. Returns the rule-planner shape plus cards, scene_card, source, stats."""
    lines = [d for d in (lines or []) if isinstance(d, dict) and str(d.get("line") or "").strip()]
    beats = [str(b) for b in (beats or []) if str(b).strip()]
    if count is None and (beats or lines):
        count = max(3, min(9, len(beats) + math.ceil(len(lines) / 2) + 1))
    kw = dict(project=project, hero=hero, object=object, place=place, arc=arc, count=count, scene_id=scene_id, model=model_id,
              scene_ctx=scene_ctx, look=look, extend=True)
    try:
        base = PL.plan_scene(idea, target_s, **kw)
    except ValueError as e:  # the director is forgiving: a sentence without a place still gets a plan
        if "where it happens" not in str(e):
            raise
        names = [c.get("name") for c in (project or {}).get("cast", []) or [] if c.get("name") and re.search(r"\b" + re.escape(c["name"]) + r"\b", idea or "")]
        kw.update(place=kw.get("place") or "the place", arc=kw.get("arc") or ("two_hander" if len(names) == 2 else None))
        base = PL.plan_scene(idea, target_s, **kw)
    shots, slots = base["shots"], base.pop("slots", [])
    clones = [s for s in shots if "_x" in str((s.get("planner") or {}).get("slot") or "")]
    if beats and clones:  # repeated middle beats take the script's own beats instead of a copied line
        for s in clones:
            b = beats[min(len(beats) - 1, (clones.index(s) + 1) * len(beats) // (len(clones) + 1))]
            s["beat"], s["action"], s["title"] = _clip(b, 200), _clip(b), _short(b) or s["title"]
    target = float(base.get("total_s") or target_s or 30)
    model = PL._model(project, model_id)
    pinned = {"_look": {k: v for k, v in (look or {}).items() if k in (look_pinned or ())}}
    sacred = any(PR.sacred_in_shot(project, s) for s in shots) or any(
        PR.is_sacred(project, {"name": c.get("name"), "id": c.get("ref")}) for c in (scene_ctx or {}).get("cast") or []) or bool(
        re.search(r"\b(" + "|".join(PR.DATA["sacred_names"]) + r")\b", idea.lower()))
    q = " ".join([idea, base.get("arc") or "", " ".join(beats), "dialogue line speaker" if lines else "",
                  "sacred respect deity" if sacred else "", " ".join(s.get("move") or "" for s in shots)])
    cards = retrieve(q, k=8)
    src, stats, fallback, got, scene_card, repaired = "rules", [], "", None, None, {}
    if use_ai and ai is not None:
        if not ai.available():
            fallback = "Local AI is off (open Ollama to use it). Planned with the rules and checked by the director."
        else:
            ids = [s["id"] for s in shots]
            try:
                ans, st = ai(_system(len(lines), sacred, len(ids)), _user_payload(project, shots, scene_ctx, idea, beats, lines, cards, target, sacred),
                             plan_schema(ids, len(lines)), job=f"director plan: {idea[:60]}")
                stats.append(st)
                v = validate_plan(ans, ids, len(lines))
                got, scene_card = v["shots"], dict(v["scene"], source="ollama")
                src = "ollama"
            except DirectorError as e:
                fallback = str(e) + ("" if e.reason == "busy" else " Planned with the rules instead.")
    if got:
        merge(shots, got)
        if scene_ctx and slots:
            mod = [dict(sl, size=s["size"], angle=s["angle"], move=s["move"], function=s["function"]) for sl, s in zip(slots, shots)]
            PL.apply_world(shots, mod, scene_ctx, project or {})
        for s in shots:
            s["planner"] = dict(s.get("planner") or {}, source="director-ollama")
    else:
        for s in shots:
            s["planner"] = dict(s.get("planner") or {}, source="director-rules")
    place_lines(shots, lines, got)
    place_sfx(shots, beats, got)
    if not got:  # the rule planner's moves get their start/end quietly; self-check notes are for real fixes
        for s in shots:
            if (s.get("move") or "static") not in ("static", "custom", "rack_focus", "handheld") and not s.get("move_start"):
                s["move_start"], s["move_end"], s["move_speed"], s["holds"] = _seal_defaults(s)
                s["camera_move"] = sealed_phrase(s)
    # repair pass: one model call for shots that break code rules
    pre = find_issues(project, shots, scene_ctx, pinned, target, model)
    pre = [i for i in pre if i["rule"] in REPAIRABLE]  # the model can fix wording and camera; code fixes cast, lengths and places
    bad_ids = sorted({i["shot"] for i in pre}, key=lambda x: [s["id"] for s in shots].index(x))
    if got and bad_ids and ai is not None:
        fails = [{"shot": i["shot"], "rule": RULE[i["rule"]]["rule"], "problem": i["message"]} for i in pre if i["shot"] in bad_ids]
        try:
            ans, st = ai(_system(len(lines), sacred, len(bad_ids)) + "\nRepair only the listed shots so they pass the failed rules.",
                         json.dumps({"failed": fails, "shots": [_slim(s) for s in shots if s["id"] in bad_ids]}, ensure_ascii=False),
                         plan_schema(bad_ids, len(lines), with_scene=False), job="director repair")
            stats.append(st)
            fix = validate_plan(ans, bad_ids, len(lines), with_scene=False)["shots"]
            sub = [s for s in shots if s["id"] in bad_ids]
            before = {s["id"]: {i["rule"] for i in pre if i["shot"] == s["id"]} for s in sub}
            for f in fix.values():
                f.pop("lines", None)
            merge(sub, fix)
            after = {i["shot"]: set() for i in find_issues(project, shots, scene_ctx, pinned, target, model)}
            for i in find_issues(project, shots, scene_ctx, pinned, target, model):
                after[i["shot"]].add(i["rule"])
            for sid, rs in before.items():
                done = [RULE[r]["rule"].split(":")[0].split(".")[0].lower() for r in rs if r not in after.get(sid, set())]
                if done:
                    repaired[sid] = done
        except DirectorError as e:
            fallback = fallback or ("Repair pass skipped: " + str(e))
    rep = self_check(project, shots, scene_ctx, pinned, target, model)
    mn = float(model.get("min_shot_s") or 1)
    now = {s["id"]: float(s.get("length_s") or 0) for s in shots}
    base["notes"] = [n for n in base.get("notes", []) if not (re.match(r"^(\w+) is [\d.]+ s, under the model minimum", n)
                                                            and now.get(n.split(" ")[0], 0) >= mn - 1e-6)]  # stale after the refit
    if not scene_card:
        scene_card = _scene_card_rules(shots, idea, sacred)
    if sacred and not scene_card.get("adaptation_note"):
        scene_card["adaptation_note"] = ADAPT_NOTE
    cards_out = []
    for s in shots:
        fq = G.FUNCTIONS.get(s.get("function"), ("", ""))[1]
        why = (s.get("planner") or {}).get("why") or ((_cap(s.get("move_reason")) + ".") if s.get("move_reason") else "") or (f"Answers: {fq}" if fq else "")
        r = rep.get(s["id"], {"fixed": [], "warnings": []})
        fixed = (["(local AI repair) " + x for x in repaired.get(s["id"], [])]) + r["fixed"]
        cards_out.append({"shot": s["id"], "why": _clip(why, 200), "fixed": fixed, "warnings": r["warnings"], "source": src})
        s["look_summary"] = PR.summary(s)
    base.update({"shots": shots, "cards": cards_out, "scene_card": scene_card, "source": src, "stats": stats,
                 "fallback": fallback, "knowledge": [c["id"] for c in cards], "total_s": round(sum(float(s["length_s"]) for s in shots), 1),
                 "director": True})
    if sacred:
        base["notes"] = base.get("notes", []) + ["Sacred figures in this scene: framing follows the respect rules; you review every shot."]
    return base


def plan_from_script(project, script_text, scene_index=0, **kw):
    """Phase 2: a pasted script (Fountain, FDX or plain paragraphs). Returns plan() for one scene plus the scene list."""
    try:
        from . import cs_screenplay as SP
    except ImportError:
        import cs_screenplay as SP
    out = SP.script_to_outline(script_text)
    scenes = out.get("scenes") or []
    if not scenes:
        raise ValueError("No scenes found in the script.")
    i = max(0, min(int(scene_index or 0), len(scenes) - 1))
    sc = scenes[i]
    beats = [b["text"] for b in out.get("beats", []) if b.get("scene") == sc["id"] and b.get("kind") == "action"]
    lines = []
    for d in sc.get("dialogue") or []:
        ref = d.get("speaker") or ""
        cid = O.resolve_cast(project, ref) if ref else None
        lines.append({"speaker": cid or ref, "line": d.get("line", "")})
    names = [O.ph_name(r) if str(r).startswith("?") else r for r in sc["needs"]["cast"]]
    hero = kw.pop("hero", None) or (O.display_name(project, sc["needs"]["cast"][0]) if sc["needs"]["cast"] else None)
    idea = " ".join(beats[:2])[:240] or sc.get("idea") or sc.get("title")
    place = kw.pop("place", None) or (sc.get("title") or None)
    if not hero:
        m = re.match(r"\s*([A-Z][a-z]+)", idea or "")
        hero = m.group(1) if m else "the lead"
    target = kw.pop("target_s", 0) or sc.get("target_s") or 30
    r = plan(project, idea=idea, target_s=target, lines=lines, beats=beats, hero=hero, place=place, **kw)
    r["script_scenes"] = [{"index": k, "slug": x.get("slug"), "title": x.get("title"), "lines": len(x.get("dialogue") or []),
                           "people": [O.ph_name(c) if str(c).startswith("?") else c for c in x["needs"]["cast"]]} for k, x in enumerate(scenes)]
    r["script_scene"] = i
    r["script_people"] = names
    return r


# ------------------------------------------------------------------ other idea (one card)
ALT_MOVES = {"static": "push_in", "push_in": "static", "pull_back": "static", "track_follow": "track_lateral", "track_lateral": "static",
             "pan": "static", "crane_up": "tilt_up", "crane_down": "static", "aerial_glide": "crane_down", "orbit": "push_in",
             "handheld": "static", "tilt_up": "static", "tilt_down": "static", "rack_focus": "static"}
ORDER = ["EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU"]


def other_idea(project, shot, ai=None, use_ai=True, idea="", ctx=None, target_s=None):
    """A different option for one planned shot (preview only). Rules alternate size and move; the AI is asked when on."""
    s = copy.deepcopy(shot)
    src, why, stats = "rules", "", []
    if use_ai and ai is not None and ai.available():
        try:
            sch = plan_schema([s["id"]], 0, with_scene=False)
            ans, st = ai(_system(0, bool(PR.sacred_in_shot(project, s)), 1) + "\nGive a clearly different option for this one shot.",
                         json.dumps({"scene": idea, "current": _slim(s)}, ensure_ascii=False), sch, job="director other idea")
            stats.append(st)
            got = validate_plan(ans, [s["id"]], 0, with_scene=False)["shots"]
            got[s["id"]].pop("length_s", None)
            merge([s], got)
            src, why = "ollama", got[s["id"]].get("why", "")
        except DirectorError:
            src = "rules"
    if src == "rules":
        sz = s.get("size") or "MS"
        i = ORDER.index(sz) if sz in ORDER else 3
        s["size"] = ORDER[i + 1] if i < 5 else ORDER[i - 1]
        s["move"] = ALT_MOVES.get(s.get("move") or "static", "static")
        for k in ("move_start", "move_end", "holds", "move_speed"):
            s.pop(k, None)
        s["framing"] = _framing(s)
        s["camera_move"] = sealed_phrase(s)
        why = f"Tried a {G.SIZES[s['size']][0].lower()} with {G.MOVES[s['move']][0].lower()} instead."
    rep = self_check(project, [s], ctx, {}, None, PL._model(project))
    s["look_summary"] = PR.summary(s)
    return {"shot": s, "card": {"shot": s["id"], "why": why, "fixed": rep[s["id"]]["fixed"], "warnings": rep[s["id"]]["warnings"], "source": src}, "stats": stats}


# ------------------------------------------------------------------ fill "Not set" fields on an existing shot
FILL_FIELDS = ("function", "job", "size", "angle", "move", "move_reason", "beat", "emotion", "eye_trace", "aperture")
FN_JOB = {"establish": "action", "reveal": "action", "power": "emotion", "pressure": "pressure", "detail": "action", "reaction": "emotion",
          "shift": "emotion", "impact": "action", "aftermath": "emotion", "exit": "action"}


def blank_fields(shot):
    out = [k for k in FILL_FIELDS if k != "aperture" and not _is_set(shot.get(k))]
    if "aperture" not in shot:  # older shots: missing means Off (v6); Auto is only proposed
        out.append("aperture")
    if "move_reason" in out and (shot.get("move") or "static") == "static" and "move" not in out:
        out.remove("move_reason")
    return out


def _rule_fill(project, shot, field, shots):
    i = next((k for k, x in enumerate(shots) if x.get("id") == shot.get("id")), 0)
    if field == "function":
        sz = shot.get("size")
        v = "establish" if i == 0 or sz in WIDE else "detail" if sz == "INSERT" else "reaction" if sz in ("CU", "ECU", "MCU") else "exit" if i == len(shots) - 1 else "pressure"
        return v, f"Its place in the scene answers: {G.FUNCTIONS[v][1]}"
    if field == "job":
        v = FN_JOB.get(shot.get("function") or "", "action")
        return v, "Every shot changes the emotion, moves the action or raises the pressure."
    if field == "size":
        return ("WS" if i == 0 else "MS"), "Show the place first, then come closer."
    if field == "angle":
        return "eye", "A level camera is neutral and keeps sacred figures dignified."
    if field == "move":
        return "static", RULE["static_when_unsure"]["rule"]
    if field == "move_reason":
        mv = shot.get("move") or "static"
        return f"{G.MOVES.get(mv, ('', ''))[1]} The camera follows what the shot is about.".strip(), RULE["purpose"]["rule"]
    if field == "beat":
        a = (shot.get("title") or (shot.get("action") or "").split(".")[0]).strip().rstrip(".")
        return (_cap(a) + ".") if a else "", "The beat is the one thing that happens here."
    if field == "eye_trace":
        return ("the face of the person in the shot" if shot.get("cast") else "the main object"), "Say where the eye should land first."
    if field == "aperture":
        return "auto", RULE["look_consistent"]["rule"].split(",")[0] + "."
    return "", ""


def fill_blanks(project, shot_id, ai=None, use_ai=True):
    """Suggestions for 'Not set' fields only. Never returns a field that already has a value."""
    shots = sorted([s for s in (project or {}).get("shots", []) if isinstance(s, dict)], key=lambda s: (str(s.get("scene")), s.get("order", 0)))
    shot = next((s for s in shots if s.get("id") == shot_id), None)
    if shot is None:
        raise ValueError(f"no shot {shot_id}")
    blanks = blank_fields(shot)
    scene_shots = [s for s in shots if str(s.get("scene")) == str(shot.get("scene"))]
    sug, src, stats = {}, "rules", []
    if blanks and use_ai and ai is not None and ai.available():
        props = {k: v for k, v in shot_schema([shot_id])["properties"].items() if k in blanks}
        if props:
            props["why"] = _str(200)
            sch = {"type": "object", "properties": props, "required": list(props)}
            try:
                ans, st = ai(_system(0, bool(PR.sacred_in_shot(project, shot)), 1) + "\nFill only the listed empty fields of this one shot. "
                             "'why' is one short sentence covering your choices.",
                             json.dumps({"shot": _slim(shot), "empty_fields": blanks, "scene": [_slim(x) for x in scene_shots][:12]}, ensure_ascii=False),
                             sch, job="director fill")
                stats.append(st)
                for k in blanks:
                    v = ans.get(k) if isinstance(ans, dict) else None
                    allowed = {"size": G.SIZES, "angle": G.ANGLES, "move": MOVE_KEYS, "function": G.FUNCTIONS, "job": G.JOBS}.get(k)
                    if isinstance(v, str) and v.strip() and (allowed is None or v in allowed):
                        sug[k] = (_clip(v), _clip((ans or {}).get("why") or "", 200))
                src = "ollama" if sug else "rules"
            except DirectorError:
                src = "rules"
    out = []
    for k in blanks:
        if k == "aperture":
            v, why = _rule_fill(project, shot, k, scene_shots)
        elif k in sug:
            v, why = sug[k]
        else:
            v, why = _rule_fill(project, shot, k, scene_shots)
        if k == "angle" and v == "dutch" and PR.sacred_in_shot(project, shot):
            v, why = "eye", RULE["respect_sacred"]["rule"]
        if v in (None, ""):
            continue
        if _is_set(shot.get(k)) or (k == "aperture" and "aperture" in shot):
            continue  # never overwrite
        out.append({"field": k, "value": v, "why": why or "Fills an empty field.", "source": src if k in sug else "rules"})
    return {"shot": shot_id, "suggestions": out, "stats": stats}


# ------------------------------------------------------------------ the same checks for hand-made shots (lint + Fix)
LINT_WARN = ("start_supports_move", "respect_sacred", "banned_words", "identity_locked", "speaker_shown", "valid_fields")
LINT_INFO = ("sealed_move", "establish_first", "scale_in_wide", "distinct_titles", "varied_angles", "look_consistent")
FIXABLE = ("start_supports_move", "respect_sacred", "banned_words", "identity_locked", "speaker_shown", "valid_fields",
           "sealed_move", "distinct_titles", "varied_angles", "look_consistent")


def _scenes(project):
    by = {}
    for s in sorted([x for x in (project or {}).get("shots", []) or [] if isinstance(x, dict)],
                    key=lambda x: (str(x.get("scene")), float(x.get("order", 0) or 0))):
        by.setdefault(str(s.get("scene")), []).append(s)
    return by


def project_issues(project):
    """Director checks on the shots already in a project, in the lint item shape. Advice only; never blocks.
    Shots made before the planner (no size / story job) are left alone: there is nothing to check them against."""
    out = []
    model = PL._model(project)
    for shots in _scenes(project).values():
        planned = [s for s in shots if s.get("size") or s.get("function")]
        if not planned:
            continue
        for it in find_issues(project, planned, None, {}, None, model):
            r = it["rule"]
            if r not in LINT_WARN and r not in LINT_INFO:
                continue
            out.append({"severity": "warn" if r in LINT_WARN else "info", "rule": r, "message": f"{it['shot']} {it['message']}.",
                        "shots": [it["shot"]], "fix": RULE[r]["rule"], "director": True, "fixable": r in FIXABLE})
    return out


def _diff(before, after):
    keys = [k for k in after if not k.startswith("_") and after.get(k) != before.get(k)]
    return [{"shot": after.get("id"), "field": k, "from": before.get(k), "to": after[k]} for k in keys]


def _fix_ids(project, shots, ids, ctx=None, rules=FIXABLE):
    """Run the deterministic fixes for the given shots only. -> (notes, warnings); changes the shots in place."""
    model, notes, warns = PL._model(project), [], []
    for _ in range(3):
        todo = [i for i in find_issues(project, shots, ctx, {}, None, model) if i["shot"] in ids and i["rule"] in rules]
        done = False
        for it in todo:
            n = _fix_one(project, shots, it, ctx or {}, {}, None, model)
            if n:
                done = True
                if n not in notes:
                    notes.append(n)
        if not done:
            break
    for it in find_issues(project, shots, ctx, {}, None, model):
        if it["shot"] in ids and it["rule"] != "lengths_fit":
            m = f"{it['shot']} {it['message']}. {RULE[it['rule']]['rule']}"
            if m not in warns:
                warns.append(m)
    for s in shots:
        s.pop("_len_pinned", None)
    return notes, warns


def fix_shot(project, shot_id, rule=None):
    """Preview of the self-check fix for one shot (the Fix button). Returns the changes; the app applies them as one Undo step."""
    scene = next((ss for ss in _scenes(project).values() if any(s.get("id") == shot_id for s in ss)), None)
    if scene is None:
        raise ValueError(f"no shot {shot_id}")
    work = copy.deepcopy(scene)
    before = next(s for s in scene if s.get("id") == shot_id)
    notes, warns = _fix_ids(project, work, {shot_id}, None, (rule,) if rule in FIXABLE else FIXABLE)
    after = next(s for s in work if s.get("id") == shot_id)
    return {"shot": shot_id, "changes": _diff(before, after), "fixed": notes, "warnings": warns}


# ------------------------------------------------------------------ phase 4: ask the director (chat; preview only)
CHAT_FIELDS = ("size", "angle", "move", "move_reason", "title", "action", "beat", "emotion", "eye_trace", "length_s", "function", "job")
CHAT_ENUMS = {"size": G.SIZES, "angle": G.ANGLES, "move": MOVE_KEYS, "function": G.FUNCTIONS, "job": G.JOBS}
ASK_MAX = 600


def ask_schema(ids):
    return {"type": "object", "properties": {
        "answer": _str(ASK_MAX),
        "changes": {"type": "array", "maxItems": 8, "items": {"type": "object", "properties": {
            "shot": {"type": "string", "enum": list(ids)}, "field": {"type": "string", "enum": list(CHAT_FIELDS)}, "value": _str()},
            "required": ["shot", "field", "value"]}}},
        "required": ["answer", "changes"]}


def validate_ask(answer, ids, model=None):
    """Whole-answer check for a chat reply. -> (text, [(shot, field, value)]); raises DirectorError('invalid')."""
    bad = DirectorError("invalid", "The local AI answer did not fit; nothing from it was used.")
    if not isinstance(answer, dict) or not isinstance(answer.get("answer"), str) or not isinstance(answer.get("changes", []), list):
        raise bad
    mn, mx = float((model or {}).get("min_shot_s") or 1), float((model or {}).get("max_shot_s") or 60)
    out = []
    for c in answer.get("changes") or []:
        if not isinstance(c, dict) or c.get("shot") not in ids or c.get("field") not in CHAT_FIELDS \
                or isinstance(c.get("value"), bool) or not isinstance(c.get("value"), (str, int, float)):
            raise bad
        f, v = c["field"], c["value"]
        if f == "length_s":
            try:
                v = round(min(mx, max(mn, float(v))), 1)
            except Exception:
                raise bad
        else:
            v = _clip(v)
            if (f in CHAT_ENUMS and v not in CHAT_ENUMS[f]) or not v:
                raise bad
        out.append((c["shot"], f, v))
    return _clip(answer["answer"], ASK_MAX), out


def _apply_chat(project, scene, changes):
    """Changes onto a copy of the scene, then the code checks. -> (diff list, notes, warnings)."""
    work = copy.deepcopy(scene)
    ix = {s.get("id"): s for s in work}
    touched = set()
    for sid, f, v in changes:
        s = ix[sid]
        if s.get(f) == v:
            continue
        s[f] = v
        touched.add(sid)
        if f == "move":
            for k in ("move_start", "move_end", "holds", "move_speed"):
                s.pop(k, None)
            if v not in ("static", "custom", "rack_focus", "handheld"):
                s["move_start"], s["move_end"], s["move_speed"], s["holds"] = _seal_defaults(s)
    for sid in touched:
        s = ix[sid]
        if s.get("size") in G.SIZES:
            s["framing"] = _framing(s)
        if s.get("move") in G.MOVES and s.get("move") != "custom":
            s["camera_move"] = sealed_phrase(s)
    notes, warns = _fix_ids(project, work, touched)
    diff = []
    for s0 in scene:
        if s0.get("id") in touched:
            diff += _diff(s0, ix[s0.get("id")])
    return diff, notes, warns


def _describe(shot):
    lab = lambda d, k: (d.get(k) or ("",))[0].lower() if k else ""
    bits = [f"{shot.get('id')} is a {lab(G.SIZES, shot.get('size')) or 'shot'}"]
    if shot.get("angle") and shot.get("angle") != "eye":
        bits.append(f"from a {lab(G.ANGLES, shot['angle'])}")
    mv = shot.get("move") or "static"
    bits.append("with the camera still" if mv == "static" else f"with a {lab(G.MOVES, mv) or mv}")
    t = " ".join(bits) + "."
    if shot.get("move_reason"):
        t += f" The camera does this because: {str(shot['move_reason']).rstrip('.')}."
    fq = G.FUNCTIONS.get(shot.get("function"), ("", ""))[1]
    if fq:
        t += f" Its job in the scene is to answer: {fq}"
    return t


def _rule_ask(project, message, shot, scene):
    """Without the local AI: explain a shot, or one of a few plain edits. -> (answer, [(shot, field, value)])."""
    m = message.lower()
    if shot is None:
        hit = next((s for s in scene if re.search(r"\b" + re.escape(str(s.get("id")).lower()) + r"\b", m)), None)
        n = re.search(r"\bshot (\d+)\b", m)
        shot = hit or (scene[int(n.group(1)) - 1] if n and 0 < int(n.group(1)) <= len(scene) else None)
    if shot is None:
        return "Open a shot or name it (for example SH03), then ask again.", []
    sid = shot.get("id")
    if re.search(r"\bwhy\b|\bexplain\b|\bwhat is\b", m):
        card = retrieve(" ".join([shot.get("move") or "", shot.get("size") or "", shot.get("function") or "", m]), k=1)
        return _describe(shot) + (f" Card '{card[0]['title']}': {card[0]['text']}" if card else ""), []
    model = PL._model(project)
    mn, mx = float(model.get("min_shot_s") or 1), float(model.get("max_shot_s") or 60)
    L = float(shot.get("length_s") or mn)
    i = ORDER.index(shot["size"]) if shot.get("size") in ORDER else 3
    if re.search(r"\b(tenser|tense|closer|tighter|intimate)\b", m):
        return f"A closer size raises the pressure on {sid}.", [(sid, "size", ORDER[min(6, i + 1)])]
    if re.search(r"\b(wider|calmer|calm|more room|show the place)\b", m):
        return f"A wider size gives {sid} room and calms it.", [(sid, "size", ORDER[max(0, i - 1)])]
    if re.search(r"\b(still|static|lock the camera|no move)\b", m):
        return f"The camera stays still in {sid}.", [(sid, "move", "static")]
    if re.search(r"\blonger\b", m):
        return f"{sid} gets more time.", [(sid, "length_s", round(min(mx, L * 1.25), 1))]
    if re.search(r"\b(shorter|faster|quicker)\b", m):
        return f"{sid} gets less time.", [(sid, "length_s", round(max(mn, L * 0.75), 1))]
    for word, a in (("low angle", "low"), ("high angle", "high"), ("eye level", "eye"), ("profile", "profile")):
        if word in m:
            return f"{sid} moves to {G.ANGLES[a][0].lower()}.", [(sid, "angle", a)]
    return ("The local AI is off, so I can explain a shot (ask 'why') or make it closer, wider, longer, shorter, still, "
            "or change the camera height. Open Ollama to ask anything else."), []


def ask(project, message, shot_id=None, ai=None, use_ai=True):
    """'Ask the director': answers a question about a scene and may propose changes. Preview only: the app shows
    every change (Show change) and applies only what you keep. Never writes the project, never queues."""
    message = _clip(message, 500)
    if not message:
        raise ValueError("Type a question for the director.")
    scenes = _scenes(project)
    scene = next((ss for ss in scenes.values() if any(s.get("id") == shot_id for s in ss)), None) if shot_id else None
    if scene is None:
        named = [ss for ss in scenes.values() if any(re.search(r"\b" + re.escape(str(s.get("id"))) + r"\b", message, re.I) for s in ss)]
        scene = named[0] if named else next(iter(scenes.values()), [])
    shot = next((s for s in scene if s.get("id") == shot_id), None)
    ids = [s.get("id") for s in scene]
    src, stats, text, changes, note = "rules", [], "", [], ""
    if use_ai and ai is not None and ids:
        if not ai.available():
            note = "Local AI is off (open Ollama to use it). Answered with the rules."
        else:
            sacred = any(PR.sacred_in_shot(project, s) for s in scene)
            cards = retrieve(message + " " + " ".join(str(s.get("move") or "") for s in scene[:6]), k=5)
            system = ("You are the film director's assistant inside a storyboard app. Answer the user's question about this scene in "
                      "plain words, two to four sentences. When they ask for a change, list it in 'changes' (shot id, field, new value "
                      "from the app's lists); otherwise leave 'changes' empty. One camera move per shot. Never describe how a cast "
                      "member looks (face, hair, clothes, colours): the app copies their locked lines itself. Rules:\n"
                      + "\n".join(f"- [{r['id']}] {r['rule']}" for r in RULES if r["source"] != "mythology-faithful-adaptation" or sacred))
            try:
                ans, st = ai(system, json.dumps({"question": message, "open_shot": shot_id or "", "shots": [_slim(s) for s in scene][:12],
                                                 "cards": [{"title": c["title"], "text": c["text"]} for c in cards]}, ensure_ascii=False),
                             ask_schema(ids), job="director chat")
                stats.append(st)
                text, changes = validate_ask(ans, ids, PL._model(project))
                src = "ollama"
            except DirectorError as e:
                note = str(e) + ("" if e.reason == "busy" else " Answered with the rules instead.")
    if src == "rules":
        text, changes = _rule_ask(project, message, shot, scene)
    diff, fixed, warns = _apply_chat(project, scene, changes) if changes else ([], [], [])
    return {"answer": text, "changes": diff, "fixed": fixed, "warnings": warns, "source": src, "fallback": note, "stats": stats}


# ------------------------------------------------------------------ phase 4: plain notes on a checked take
TAKE_READ = (("first frame matches start frame", "first_ssim", True, "the clip does not open on your start picture"),
             ("background held at mid", "bg_ssim", True, "the background moved or changed by the middle of the clip"),
             ("background held at end", "bg_ssim", True, "the background has drifted by the end"),
             ("colour drift at end", "colour_shift", False, "the colours shift away from the start picture by the end"),
             ("detail kept", "sharpness_ratio", True, "the picture goes soft as the clip plays"),
             ("last frame matches end frame", "end_ssim", True, "the clip does not land on your end picture"))


def take_note(project, shot_id, take_id=None):
    """A plain reading of a take's check numbers and one suggested edit note. Reads only; never retries anything."""
    shot = next((s for s in (project or {}).get("shots", []) or [] if isinstance(s, dict) and s.get("id") == shot_id), None)
    if shot is None:
        raise ValueError(f"no shot {shot_id}")
    takes = [t for t in shot.get("takes") or [] if isinstance(t, dict)]
    take = next((t for t in takes if t.get("id") == take_id), None) if take_id else next((t for t in reversed(takes) if t.get("check")), None)
    chk = (take or {}).get("check") or {}
    if not chk:
        return {"shot": shot_id, "take": (take or {}).get("id"), "reading": [], "verdict": "",
                "note": "This take has not been checked yet. Run Check on it first.", "suggest": ""}
    th = ((project or {}).get("settings") or {}).get("check_thresholds") or {}
    key, reading = chk.get("key") or {}, []
    for label, tk, higher, words in TAKE_READ:
        v = next((val for name, val in key.items() if name.startswith(label)), None)
        t = th.get(tk)
        if v is None or not t:
            continue
        ok = v >= t["pass"] if higher else v <= t["pass"]
        bad = v < t["warn"] if higher else v > t["warn"]
        if not ok:
            reading.append({"item": label, "value": v, "level": "fail" if bad else "warn", "text": _cap(words) + "."})
    if not reading:
        note = ("The numbers hold: the clip starts on your picture and the background, colour and detail stay put. "
                "Look at the face, hands and motion yourself.")
    else:
        note = " ".join(r["text"] for r in reading[:3])
    fixes = [str(f).split(": ", 1)[-1] for f in chk.get("fixes") or []]
    suggest = (_cap(fixes[0]) + ".") if fixes else ""
    if not suggest and reading:
        suggest = "Edit the clip (trim or grade) before asking for a new take."
    return {"shot": shot_id, "take": take.get("id"), "verdict": chk.get("verdict") or "", "reading": reading, "note": note, "suggest": suggest}
