"""v4 routes: voice locks, dialogue, effects, music, mix, lip-sync and audio checks.

Every route that makes sound or video needs the app's explicit confirm:
  GENERATE  - local voice / effect take (sidecar venv, one job at a time, only while ComfyUI is idle)
  QUEUE     - ACE-Step music or InfiniteTalk lip-sync graph on ComfyUI's queue
  RENDER    - ffmpeg mix and stems (CPU)
  SPEND     - ElevenLabs, only when switched on, with the exact credit estimate the owner saw
Local GPU jobs take the shared GPU lane (gpu_lane.json); H3 always wins. Nothing retries automatically.
"""
import datetime as _dt
import os
import re
import subprocess

from . import cs_server as S
from . import cs_core as core
from . import cs_audio as audio
from . import cs_audio_run as runner
from . import cs_audio_graphs as agraphs
from . import cs_animatic as animatic
from . import cs_export as exporter
from . import gpu_lane
from .nodes import PROJECT_DIR

routes = S.routes
_ok, _err, _json, _bg, _save, _safe, _to_token = S._ok, S._err, S._json, S._bg, S._save, S._safe, S._to_token
SAMPLE_TEXT = {"hi": "नमस्ते, मैं इस कहानी में आपके साथ हूँ।", "sa": "ॐ नमः शिवाय। सत्यं वद, धर्मं चर।",
               "en": "Hello. I am here with you in this story."}


def _settings(p):
    return p.get("settings") or {}


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def _audio_dir(p, *sub):
    return S._work_dir(p, "audio", *sub)


def _guard():
    """Local audio jobs only while ComfyUI is idle and nothing else holds the GPU lane."""
    q = S._queue_state()
    if not q["idle"]:
        return "ComfyUI is busy (a render is queued or running). Make audio when it has finished."
    if q.get("improving"):
        return "The planner's local AI is running. Try again when it has finished."
    if runner.busy():
        return "Another audio job is running."
    st = gpu_lane.state(PROJECT_DIR)
    if st.get("holder") or st.get("h3_waiting"):
        return f"The GPU is in use ({st.get('holder') or 'H3 waiting'}). Try again when it is free."
    return ""


def _run(p, engine, job, timeout=900):
    return runner.run(engine, job, settings=_settings(p), lane_dir=PROJECT_DIR, h3_busy=S._queue_busy, timeout=timeout)


def _new_take(takes, prefix="t"):
    n = len(takes) + 1
    ids = {t.get("id") for t in takes}
    while f"{prefix}{n:02d}" in ids:
        n += 1
    return f"{prefix}{n:02d}"


def _slug(x):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(x or ""))[:40] or "x"


def _line(p, shot_id, index):
    s = core.get_shot(p, shot_id)
    d = (s.get("dialogue") or [])[int(index)]
    return s, d


def _sfx(s, sfx_id):
    x = next((x for x in s.get("sfx", []) or [] if x.get("id") == sfx_id), None)
    if not x:
        raise ValueError("no such effect " + str(sfx_id))
    return x


def _cue(p, cue_id):
    c = next((c for c in p["audio"]["music_cues"] if c.get("id") == cue_id), None)
    if not c:
        raise ValueError("no such music cue " + str(cue_id))
    return c


def _eleven_status():
    return {"key_present": bool(os.environ.get("ELEVENLABS_API_KEY"))}  # never the key itself


# ------------------------------------------------------------------ catalog, timing, pronunciation (free)
@routes.get("/cs/api/audio/engines")
async def cs_audio_engines(request):
    try:
        name = request.query.get("name")
        p = S._load(name) if name else None
        st = runner.status(audio.ENGINES, _settings(p) if p else None)
        return _ok({"engines": audio.ENGINES, "status": st, "badges": audio.BADGE_TEXT, "elevenlabs": _eleven_status(),
                    "busy": runner.busy(), "lane": {k: v for k, v in gpu_lane.state(PROJECT_DIR).items() if k != "token"}})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/timing")
async def cs_audio_timing(request):
    b = await _json(request)
    try:
        return _ok(audio.project_timing(S._proj_from(b)))
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/pronounce")
async def cs_audio_pronounce(request):
    b = await _json(request)
    try:
        p = S._proj_from(b)
        t, applied = audio.apply_pronunciation(b.get("text", ""), p["audio"]["pronunciation"], b.get("lang", ""))
        return _ok({"text": t, "applied": applied})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/eleven/estimate")
async def cs_audio_eleven_estimate(request):
    """Free: credits from the settings rates. Never calls ElevenLabs."""
    b = await _json(request)
    try:
        p = S._proj_from(b)
        return _ok(dict(audio.eleven_estimate(p, b.get("kind", "tts"), b.get("text", ""), b.get("seconds", 0)), **_eleven_status()))
    except Exception as e:
        return _err(e)


# ------------------------------------------------------------------ voice locks
@routes.post("/cs/api/audio/voice/sample")
async def cs_audio_voice_sample(request):
    """Design a voice from its description (GENERATE). The result is a sample, not yet a lock."""
    b = await _json(request)
    if b.get("confirm") != audio.CONFIRM_GENERATE:
        return _err("refused: making a voice needs the explicit confirm from the app", 403)
    try:
        p = S._load(b["name"])
        card = next((c for c in p["cast"] if c.get("id") == b["cast"]), None)
        if not card:
            return _err("no such cast card")
        v = card["voice"]
        if v.get("locked"):
            return _err("this voice is locked; unlock it first to make a new sample", 409)
        if not v.get("synthetic"):
            return _err("Tick 'Designed voice, not a real person' first.", 409)
        probs = audio.description_problems(v.get("description"))
        if probs:
            return _err(" ".join(probs), 409)
        eng = v.get("engine") or "voxcpm"
        if eng not in ("voxcpm", "omnivoice", "indic_parler"):
            return _err("pick VoxCPM2, OmniVoice or Indic Parler to design a voice")
        why = _guard()
        if why:
            return _err(why, 409)
        lang = (v.get("language") or "hi")[:2]
        text = (v.get("sample_text") or "").strip() or SAMPLE_TEXT.get(lang, SAMPLE_TEXT["en"])
        text, _ = audio.apply_pronunciation(text, p["audio"]["pronunciation"], lang)
        out = os.path.join(_audio_dir(p, "voices"), f"{_slug(card['id'])}_{eng}_s{int(v.get('seed', 1))}_{_dt.datetime.now():%H%M%S}.wav")
        r = await _bg(lambda: _run(p, eng, {"task": "design", "text": text, "description": v["description"], "seed": int(v.get("seed", 1)),
                                            "instruct": audio.omni_instruct(v["description"], lang),
                                            "language": lang, "out": out}))
        out = r.get("out") or out
        tok = _to_token(out)
        audio.register(p, tok, out, "voice", eng, seed=int(v.get("seed", 1)), description=v["description"], text=text)
        v.update(sample=tok, sample_text=text, sample_sha=p["audio"]["registry"][tok]["sha256"])
        core.log_event(p, f"VOICE sample {card['id']} ({eng}, seed {v.get('seed')}) - owner clicked Make voice")
        _save(p)
        return _ok({"sample": tok, "seconds": r.get("seconds"), "voice": v})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/voice/lock")
async def cs_audio_voice_lock(request):
    b = await _json(request)
    try:
        p = S._load(b["name"])
        card = next((c for c in p["cast"] if c.get("id") == b["cast"]), None)
        if not card:
            return _err("no such cast card")
        v = card["voice"]
        if b.get("lock") is False:
            v.update(locked=False, locked_on="")
            core.log_event(p, f"VOICE unlocked {card['id']}")
        else:
            ap = _safe(core.resolve_path(v["sample"], p)) if v.get("sample") else None
            probs = audio.lock_problems(p, card, ap)
            if probs:
                return _err(" ".join(probs), 409)
            v.update(locked=True, locked_on=_now())
            core.log_event(p, f"VOICE locked {card['id']} ({v['engine']}, seed {v.get('seed')}) - designed voice, owner ticked not a real person")
        _save(p)
        return _ok({"voice": v})
    except Exception as e:
        return _err(e)


# ------------------------------------------------------------------ dialogue and effects takes
def _line_job(p, s, d, fit_s=None, engine=None):
    card = audio.card_of(p, d.get("speaker"))
    if not card:
        raise ValueError(f"speaker '{d.get('speaker')}' is not in Cast")
    v = card["voice"]
    if not v.get("locked"):
        raise ValueError(f"{card.get('name') or card['id']}: lock a voice in Cast first")
    eng = engine or ("omnivoice" if fit_s else v["engine"])
    lang = (d.get("lang") or v.get("language") or audio.guess_lang(d.get("line")))[:2]
    text, applied = audio.apply_pronunciation(d.get("line", ""), p["audio"]["pronunciation"], lang)
    job = {"task": "line", "text": text, "language": lang, "seed": int(v.get("seed", 1)), "emotion": d.get("emotion", ""),
           "description": v.get("description", "")}
    if eng in ("voxcpm", "omnivoice"):
        ap = _safe(core.resolve_path(v["sample"], p))
        if not audio.registered(p, v["sample"], ap, kind="voice"):
            raise ValueError("the locked voice sample was not made by this app or has changed")
        job.update(reference_wav=ap, reference_text=v.get("sample_text", ""))
    if fit_s:
        job["duration_s"] = float(fit_s)
    if eng == "elevenlabs":
        job.update(voice_id=v.get("eleven_voice_id"), model=p["audio"]["elevenlabs"].get("model"), approved=True)
    return card, eng, job, applied


@routes.post("/cs/api/audio/line")
async def cs_audio_line(request):
    """Make one take of one dialogue line in the speaker's locked voice (GENERATE, or SPEND for ElevenLabs)."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        s, d = _line(p, b["shot"], b["index"])
        card, eng, job, applied = _line_job(p, s, d, b.get("fit_s"), b.get("engine"))
        if eng == "elevenlabs":
            probs = audio.spend_problems(p, "tts", b, job["text"])
            if probs:
                return _err(" ".join(probs), 403)
        elif b.get("confirm") != audio.CONFIRM_GENERATE:
            return _err("refused: making a take needs the explicit confirm from the app", 403)
        why = _guard() if eng != "elevenlabs" else ("" if not runner.busy() else "Another audio job is running.")
        if why:
            return _err(why, 409)
        tid = _new_take(d["takes"])
        out = os.path.join(_audio_dir(p, "lines"), f"{_slug(s['id'])}_l{int(b['index']) + 1}_{tid}.wav")
        job["out"] = out
        r = await _bg(lambda: _run(p, eng, job))
        out = r.get("out") or out
        tok = _to_token(out)
        audio.register(p, tok, out, "line", eng, shot=s["id"], index=int(b["index"]), speaker=card["id"])
        t = {"id": tid, "path": tok, "engine": eng, "seconds": r.get("seconds"), "made": _now(), "fit_s": b.get("fit_s"),
             "pronounced": applied, "text_sent": job["text"]}
        d["takes"].append(t)
        if not d.get("take"):
            d["take"] = tid
        core.log_event(p, f"LINE {s['id']}#{int(b['index']) + 1} {tid} ({eng}) - owner clicked")
        _save(p)
        return _ok({"take": t, "timing": audio.shot_timing(p, s)})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/sfx")
async def cs_audio_sfx(request):
    b = await _json(request)
    try:
        p = S._load(b["name"])
        s = core.get_shot(p, b["shot"])
        x = _sfx(s, b["sfx"])
        eng = x.get("engine") or p["audio"]["engines"].get("sfx") or "moss_sfx"
        if not (x.get("prompt") or "").strip():
            return _err("describe the sound first")
        secs = max(1.0, min(30.0, float(x.get("seconds") or 3)))
        if eng == "elevenlabs_sfx":
            probs = audio.spend_problems(p, "sfx", b, seconds=secs)
            if probs:
                return _err(" ".join(probs), 403)
        elif b.get("confirm") != audio.CONFIRM_GENERATE:
            return _err("refused: making a sound needs the explicit confirm from the app", 403)
        why = _guard() if eng != "elevenlabs_sfx" else ""
        if why:
            return _err(why, 409)
        tid = _new_take(x["takes"])
        out = os.path.join(_audio_dir(p, "sfx"), f"{_slug(s['id'])}_{_slug(x['id'])}_{tid}.wav")
        job = {"task": "sfx", "prompt": x["prompt"], "seconds": secs, "seed": int(b.get("seed") or len(x["takes"]) + 1), "out": out,
               "approved": eng == "elevenlabs_sfx"}
        r = await _bg(lambda: _run(p, eng, job))
        out = r.get("out") or out
        tok = _to_token(out)
        audio.register(p, tok, out, "sfx", eng, shot=s["id"], sfx=x["id"])
        t = {"id": tid, "path": tok, "engine": eng, "seconds": r.get("seconds"), "made": _now()}
        x["takes"].append(t)
        if not x.get("take"):
            x["take"] = tid
        core.log_event(p, f"SFX {s['id']}/{x['id']} {tid} ({eng}) - owner clicked")
        _save(p)
        return _ok({"take": t})
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/choose")
async def cs_audio_choose(request):
    """Pick (or clear) the take used for a line, effect or music cue. Zero cost."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        k = b.get("target")
        if k == "line":
            _, o = _line(p, b["shot"], b["index"])
        elif k == "sfx":
            o = _sfx(core.get_shot(p, b["shot"]), b["sfx"])
        elif k == "cue":
            o = _cue(p, b["cue"])
        else:
            return _err("target must be line, sfx or cue")
        tid = b.get("take") or ""
        if tid and not any(t.get("id") == tid for t in o.get("takes", [])):
            return _err("no such take")
        o["take"] = tid
        _save(p)
        return _ok({"take": tid})
    except Exception as e:
        return _err(e)


# ------------------------------------------------------------------ music (ACE-Step on ComfyUI's queue)
def _music_graph(p, cue):
    sp = audio.cue_span(p, cue)
    if not sp:
        raise ValueError("set the cue's first shot")
    secs = audio.ace_seconds(sp["seconds"])
    pfx = S._safe_prefix(f"continuity_studio/{core._slug(p.get('title'))}/music/{_slug(cue['id'])}_take{len(cue['takes']) + 1:02d}")
    return agraphs.ace_graph(cue, secs, pfx), secs, pfx, sp


@routes.post("/cs/api/audio/music/graph")
async def cs_audio_music_graph(request):
    """Build and validate the ACE-Step graph. Never queues."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        g, secs, pfx, sp = _music_graph(p, _cue(p, b["cue"]))
        out = {"graph": g, "seconds": secs, "span": sp}
        if b.get("validate"):
            out["validation"] = await S._validate(g)
        return _ok(out)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/music/queue")
async def cs_audio_music_queue(request):
    b = await _json(request)
    if b.get("confirm") != "QUEUE":
        return _err("refused: queueing music needs the explicit confirm from the app", 403)
    try:
        p = S._load(b["name"])
        cue = _cue(p, b["cue"])
        if runner.busy():
            return _err("an audio job is running; queue music when it has finished", 409)
        g, secs, pfx, sp = _music_graph(p, cue)
        v = await S._validate(g)
        if not v["valid"]:
            return _err("graph did not validate: " + str(v)[:1200])
        pid = await S._post_gpu(g, b.get("client_id") or "continuity-studio", "audio", f"music {cue['id']}")
        tid = _new_take(cue["takes"])
        cue["takes"].append({"id": tid, "status": "queued", "prompt_id": pid, "engine": "ace_step", "seconds": secs, "made": _now(),
                             "filename_prefix": pfx})
        core.log_event(p, f"MUSIC queued {cue['id']} {tid} prompt {pid} - owner confirmed")
        _save(p)
        return _ok({"prompt_id": pid, "take": tid})
    except Exception as e:
        return _err(e)


def _history_audio(prompt_id):
    h = S.PromptServer.instance.prompt_queue.get_history(prompt_id=prompt_id)
    if prompt_id not in h:
        return None, None
    e = h[prompt_id]
    st = (e.get("status") or {}).get("status_str")
    for o in (e.get("outputs") or {}).values():
        for it in o.get("audio") or []:
            fn = it.get("filename", "")
            if os.path.splitext(fn)[1].lower() in S.AUD_EXT:
                return st, "{output}/" + "/".join(x for x in (it.get("subfolder"), fn) if x)
    return st, None


@routes.post("/cs/api/audio/refresh")
async def cs_audio_refresh(request):
    """Fill queued music takes from ComfyUI history and register them (zero cost)."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        changed = []
        for c in p["audio"]["music_cues"]:
            for t in c.get("takes", []):
                if t.get("status") == "queued" and t.get("prompt_id"):
                    st, path = _history_audio(t["prompt_id"])
                    if st:
                        t["status"] = "made" if st == "success" and path else f"failed ({st}) - no retry"
                        if path:
                            t["path"] = path
                            audio.register(p, path, core.resolve_path(path, p), "music", "ace_step", cue=c["id"])
                            if not c.get("take"):
                                c["take"] = t["id"]
                        changed.append(f"{c['id']}/{t['id']}: {t['status']}")
        if changed:
            _save(p)
        return _ok({"changed": changed})
    except Exception as e:
        return _err(e)


# ------------------------------------------------------------------ mix, animatic with mix, stems for Resolve
@routes.post("/cs/api/audio/mix")
async def cs_audio_mix(request):
    """ffmpeg (CPU): mix + dialogue/music/effects stems with one shared gain; optional animatic with the mix."""
    b = await _json(request)
    if b.get("confirm") != "RENDER":
        return _err("refused: the mix is made only from the app's button", 403)
    try:
        p = S._load(b["name"])
        ff = core.find_ffmpeg(p)
        base = _slug(b.get("output_name") or "mix")
        od = S._out_dir(p, "sound")
        r = await _bg(lambda: audio.render_mix(p, lambda x: _safe(core.resolve_path(x, p)), ff, od, base))
        r["tokens"] = {k: _to_token(v) for k, v in r["files"].items()}
        if b.get("animatic"):
            out = os.path.join(S._out_dir(p, "animatic"), base + "_animatic.mp4")
            a = await _bg(lambda: animatic.render(p, out, lambda x: _safe(core.resolve_path(x, p)), ff, audio=r["files"]["mix"],
                                                  height=int(b.get("height") or 720), fps=int(p.get("fps") or 24)))
            r["animatic_token"] = _to_token(a["path"])
        p["audio"]["last_mix"] = {"files": r["tokens"], "lufs": r["lufs"], "true_peak": r["true_peak"], "made": _now()}
        core.log_event(p, f"MIX {base}: {r['lufs']} LUFS - owner clicked")
        _save(p)
        return _ok(r)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/audio/export_stems")
async def cs_audio_export_stems(request):
    """Resolve export with the last mix's stems on A1 dialogue / A2 music / A3 effects. Writes files only."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        lm = p["audio"].get("last_mix") or {}
        stems = {k: core.resolve_path(v, p) for k, v in (lm.get("files") or {}).items() if k in ("dialogue", "music", "effects")}
        if not stems:
            return _err("make the mix first (Sound > Make mix)")
        base = _slug(b.get("output_name") or (core._slug(p.get("title")) + "_timeline"))
        r = await _bg(lambda: exporter.export(p, S._out_dir(p, "timeline"), base, lambda x: core.resolve_path(x, p), stems=stems))
        r["tokens"] = {k: _to_token(v) for k, v in r["files"].items()}
        return _ok(r)
    except Exception as e:
        return _err(e)


# ------------------------------------------------------------------ checks
@routes.post("/cs/api/audio/check")
async def cs_audio_check(request):
    """Word check, voice match and loudness for one take (click; local; only while idle)."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        why = _guard()
        if why:
            return _err(why, 409)
        s, d = _line(p, b["shot"], b["index"])
        t = next((t for t in d["takes"] if t.get("id") == (b.get("take") or d.get("take"))), None)
        if not t:
            return _err("no take to check")
        card = audio.card_of(p, d.get("speaker")) or {}
        ap = _safe(core.resolve_path(t["path"], p))
        ref = card.get("voice", {}).get("sample")
        job = {"task": "check", "checks": b.get("checks") or ["loudness", "words", "voice"], "audio": ap, "text": d.get("line", ""),
               "language": d.get("lang") or card.get("voice", {}).get("language", ""), "out": "",
               "reference": _safe(core.resolve_path(ref, p)) if ref else None}
        r = await _bg(lambda: _run(p, "check", dict(job, out=os.path.join(_audio_dir(p, "lines"), "_check.json"))))
        m = {"lufs": r.get("lufs"), "peak_db": r.get("peak_db"), "similarity": r.get("similarity"), "heard": r.get("heard")}
        if r.get("heard") is not None:
            m["wer"] = audio.wer(t.get("text_sent") or d.get("line", ""), r["heard"])
        m["grades"] = audio.grade_take(m)
        m["checked"] = _now()
        t["check"] = m
        _save(p)
        return _ok({"check": m})
    except Exception as e:
        return _err(e)


# ------------------------------------------------------------------ InfiniteTalk lip-sync (ComfyUI queue)
def _lipsync_graph(p, shot_id, prompt=None):
    s = core.get_shot(p, shot_id)
    if not s.get("start_frame"):
        raise ValueError("shot has no start frame")
    ff = core.find_ffmpeg(p)
    if not ff:
        raise RuntimeError("ffmpeg not found")
    wav = os.path.join(_audio_dir(p, "lipsync"), f"{_slug(s['id'])}_dialogue.wav")
    cmd, T = audio.shot_dialogue_cmd(ff, p, s, lambda x: _safe(core.resolve_path(x, p)), wav)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + (r.stderr or "")[-800:])
    pfx = S._safe_prefix(f"continuity_studio/{core._slug(p.get('title'))}/lipsync/{_slug(s['id'])}_take{len(s.get('takes', [])) + 1:02d}")
    text = prompt or (s.get("action") or s.get("title") or "A character speaks to camera.")
    g, info = agraphs.infinitetalk_graph(core.resolve_path(s["start_frame"], p), wav, text, p.get("aspect", "9:16"), T, s.get("seed", 1), pfx)
    info.update(audio_s=T, prefix=pfx)
    return s, g, info


@routes.post("/cs/api/lipsync/graph")
async def cs_lipsync_graph(request):
    """Build and validate the InfiniteTalk graph for a shot. Never queues."""
    b = await _json(request)
    try:
        p = S._load(b["name"])
        s, g, info = await _bg(lambda: _lipsync_graph(p, b["shot"], b.get("prompt")))
        out = {"graph": g, "info": info}
        if b.get("validate"):
            out["validation"] = await S._validate(g)
        return _ok(out)
    except Exception as e:
        return _err(e)


@routes.post("/cs/api/lipsync/queue")
async def cs_lipsync_queue(request):
    b = await _json(request)
    if b.get("confirm") != "QUEUE":
        return _err("refused: lip-sync needs the explicit confirm from the app", 403)
    try:
        p = S._load(b["name"])
        if runner.busy():
            return _err("an audio job is running; queue lip-sync when it has finished", 409)
        s, g, info = await _bg(lambda: _lipsync_graph(p, b["shot"], b.get("prompt")))
        v = await S._validate(g)
        if not v["valid"]:
            return _err("graph did not validate: " + str(v)[:1200])
        pid = await S._post_gpu(g, b.get("client_id") or "continuity-studio", "h3", f"lip-sync {s['id']}")
        tid = f"v{len(s.get('takes', [])) + 1:02d}"
        s.setdefault("takes", []).append({"id": tid, "status": "queued", "prompt_id": pid, "model": "infinitetalk", "quality": "lipsync",
                                          "filename_prefix": info["prefix"], "settings": info, "made": _now()})
        core.log_event(p, f"LIPSYNC queued {s['id']} {tid} prompt {pid} - owner confirmed")
        _save(p, force_backup=True)
        return _ok({"prompt_id": pid, "take": tid, "info": info})
    except Exception as e:
        return _err(e)
