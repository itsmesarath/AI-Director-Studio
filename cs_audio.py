"""Voice, dialogue, music and sound (v4). Pure logic: no ComfyUI import, no network, no model.

* Voice locks live on Cast cards (card["voice"]). A voice can be locked only when its sample was made
  by this app (listed in project["audio"]["registry"] with a matching sha256) AND the owner ticked
  "designed, not a real person". There is no upload path for voices.
* Timing: words-per-second estimates per language, measured lengths once a take exists, and plain
  hints when a line does not fit its shot.
* Mix: an ffmpeg plan (dialogue, music, effects lanes; music ducks under dialogue) written as stems
  that sum to the mix, so DaVinci Resolve gets dialogue / music / effects on separate tracks.
"""
import copy
import datetime as _dt
import hashlib
import math
import os
import re
import subprocess

try:
    from . import cs_animatic as AN
except ImportError:  # tests import the module flat
    import cs_animatic as AN

# ------------------------------------------------------------------ engines and licences
# badge: "ok" = free for commercial use; "check" = free with a condition the owner must read;
# "paid" = uses credits. NC / research-only models are not listed at all.
ENGINES = {
    "voxcpm": {"label": "VoxCPM2", "kind": "voice", "runtime": "sidecar", "env": "voxcpm", "model": "VoxCPM2",
               "licence": "Apache-2.0", "badge": "ok", "design": True, "fit_duration": False, "sr": 48000,
               "languages": ["hi", "en", "sa*"], "note": "Voice design from a description. Sanskrit is read through Hindi (sa*)."},
    "indic_parler": {"label": "Indic Parler-TTS", "kind": "voice", "runtime": "sidecar", "env": "parler", "model": "indic-parler-tts",
                     "licence": "Apache-2.0", "badge": "ok", "design": True, "fit_duration": False, "sr": 44100,
                     "languages": ["hi", "sa", "en"], "gated": True,
                     "note": "Native Sanskrit. The voice is the description plus seed (no reference audio). Gated on Hugging Face; terms accepted by you."},
    "omnivoice": {"label": "OmniVoice", "kind": "voice", "runtime": "sidecar", "env": "omni", "model": "OmniVoice",
                  "licence": "Apache-2.0", "badge": "ok", "design": True, "fit_duration": True, "sr": 24000,
                  "languages": ["hi", "sa", "en"], "note": "Fits a line to an exact length. Keeps a locked voice from its app-made sample."},
    "elevenlabs": {"label": "ElevenLabs (cloud)", "kind": "voice", "runtime": "cloud", "env": "", "model": "",
                   "licence": "ElevenLabs terms (paid plan for commercial use)", "badge": "paid", "design": False,
                   "fit_duration": False, "sr": 44100, "languages": ["hi", "en"],
                   "note": "Off by default. Every run shows a credit estimate and needs your click."},
    "ace_step": {"label": "ACE-Step 1.5", "kind": "music", "runtime": "comfy", "env": "", "model": "ace_step_1.5_turbo_aio.safetensors",
                 "licence": "MIT", "badge": "ok", "sr": 48000, "languages": ["hi", "sa", "en", "instrumental"],
                 "note": "Score and songs in ComfyUI's own graph. Includes the song planner (1.7B LM)."},
    "moss_sfx": {"label": "MOSS-SoundEffect v2", "kind": "sfx", "runtime": "sidecar", "env": "moss", "model": "MOSS-SoundEffect-v2.0",
                 "licence": "Apache-2.0", "badge": "ok", "sr": 48000, "note": "Effects and ambience beds from a text prompt."},
    "sa3_sfx": {"label": "Stable Audio 3 Small SFX", "kind": "sfx", "runtime": "sidecar", "env": "sa3", "model": "stable-audio-3-small-sfx",
                "licence": "Stability AI Community Licence (free under US$1M yearly revenue)", "badge": "check", "sr": 44100, "gated": True,
                "note": "Free while yearly revenue is under US$1M; commercial use needs a free registration at stability.ai/community-license, "
                        "above US$1M you need a Stability enterprise licence. Its text encoder follows the Gemma Terms of Use."},
    "elevenlabs_sfx": {"label": "ElevenLabs SFX (cloud)", "kind": "sfx", "runtime": "cloud", "env": "", "model": "",
                       "licence": "ElevenLabs terms", "badge": "paid", "sr": 44100, "note": "Off by default. Credit estimate and click every run."},
    "h3_voice": {"label": "H3 voice handoff", "kind": "lipsync", "runtime": "comfy", "env": "", "model": "minimax_h3_ref2va",
                 "licence": "MiniMax H3 licence", "badge": "check",
                 "note": "H3 speaks the line with the locked voice as <Audio> reference. Commercial use of H3 output needs MiniMax's licence."},
    "infinitetalk": {"label": "InfiniteTalk (Wan 2.1)", "kind": "lipsync", "runtime": "comfy", "env": "", "model": "wan2.1_infiniteTalk_single_fp16",
                     "licence": "Apache-2.0", "badge": "ok", "note": "Lip-sync from the start frame and the finished dialogue take (25 fps, 480p)."},
    "whisper": {"label": "Whisper large-v3 turbo", "kind": "check", "runtime": "sidecar", "env": "omni", "model": "whisper-large-v3-turbo",
                "licence": "MIT", "badge": "ok", "note": "Word check: did the take say the line?"},
    "ecapa": {"label": "SpeechBrain ECAPA", "kind": "check", "runtime": "sidecar", "env": "omni", "model": "spkrec-ecapa-voxceleb",
              "licence": "Apache-2.0", "badge": "ok", "note": "Voice match: does the take sound like the locked voice?"},
}
BADGE_TEXT = {"ok": "Free for commercial use", "check": "Read the licence condition", "paid": "Uses credits"}

# ------------------------------------------------------------------ defaults
VOICE_DEFAULT = {"engine": "voxcpm", "description": "", "language": "hi", "seed": 1, "sample": "", "sample_text": "",
                 "sample_sha": "", "synthetic": False, "locked": False, "locked_on": "", "pace": 1.0,
                 "eleven_voice_id": "", "notes": ""}
AUDIO_DEFAULT = {
    "pronunciation": [],
    "registry": {},
    "music_cues": [],
    "mix": {"dialogue_db": 0.0, "music_db": -6.0, "sfx_db": -3.0, "duck": True, "target_lufs": -14.0, "true_peak": -1.5},
    "engines": {"voice": "voxcpm", "sfx": "moss_sfx", "music": "ace_step"},
    "elevenlabs": {"enabled": False, "model": "eleven_multilingual_v2", "credits_per_char": 1.0, "sfx_credits_per_s": 40.0},
}
LINE_DEFAULT = {"lang": "", "emotion": "", "at_s": None, "takes": [], "take": ""}
SFX_DEFAULT = {"prompt": "", "at_s": 0.0, "seconds": 3.0, "bed": False, "engine": "", "takes": [], "take": "", "gain_db": 0.0}
CUE_DEFAULT = {"kind": "score", "from_shot": "", "to_shot": "", "tags": "", "lyrics": "", "language": "en", "bpm": 90,
               "keyscale": "D minor", "timesignature": "4", "seed": 1, "takes": [], "take": "", "gain_db": 0.0, "fade_s": 1.5}
AUDIO_MODES = ("ambience", "h3_voice", "infinitetalk")
CONFIRM_GENERATE = "GENERATE"
CONFIRM_SPEND = "SPEND"


def migrate(project):
    """Additive only: adds missing v4 keys, never changes an existing value."""
    a = project.setdefault("audio", {})
    for k, v in AUDIO_DEFAULT.items():
        if k not in a:
            a[k] = copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(a[k], dict):
            for kk, vv in v.items():
                a[k].setdefault(kk, copy.deepcopy(vv))
    for c in project.get("cast", []) or []:
        if isinstance(c, dict):
            vo = c.setdefault("voice", {})
            for k, v in VOICE_DEFAULT.items():
                vo.setdefault(k, copy.deepcopy(v))
    for s in project.get("shots", []) or []:
        if not isinstance(s, dict):
            continue
        s.setdefault("audio_mode", "ambience")
        s.setdefault("sfx", [])
        for d in s.get("dialogue", []) or []:
            if isinstance(d, dict):
                for k, v in LINE_DEFAULT.items():
                    d.setdefault(k, copy.deepcopy(v))
        for i, x in enumerate(s["sfx"]):
            if isinstance(x, dict):
                x.setdefault("id", f"fx{i + 1}")
                for k, v in SFX_DEFAULT.items():
                    x.setdefault(k, copy.deepcopy(v))
    for i, c in enumerate(project["audio"]["music_cues"]):
        if isinstance(c, dict):
            c.setdefault("id", f"m{i + 1}")
            for k, v in CUE_DEFAULT.items():
                c.setdefault(k, copy.deepcopy(v))
    return project


# ------------------------------------------------------------------ helpers
def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def card_of(project, speaker):
    """Cast card for a dialogue speaker (matches id or name, case-insensitive)."""
    k = str(speaker or "").strip().lower()
    for c in project.get("cast", []) or []:
        if k and k in (str(c.get("id", "")).lower(), str(c.get("name", "")).lower()):
            return c
    return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def register(project, token, abs_path, kind, engine, **meta):
    """Record an app-made audio file. Only registered files can become voice samples or takes."""
    sha = sha256_file(abs_path)
    project.setdefault("audio", copy.deepcopy(AUDIO_DEFAULT)).setdefault("registry", {})[token] = dict(
        meta, sha256=sha, kind=kind, engine=engine, made=_dt.datetime.now().isoformat(timespec="seconds"), app_made=True)
    return sha


def registered(project, token, abs_path=None, kind=None):
    e = ((project.get("audio") or {}).get("registry") or {}).get(token)
    if not e or not e.get("app_made"):
        return None
    if kind and e.get("kind") != kind:
        return None
    if abs_path is not None:
        if not os.path.isfile(abs_path) or sha256_file(abs_path) != e.get("sha256"):
            return None
    return e


def lock_problems(project, card, abs_sample):
    """Why a voice cannot be locked yet (empty list = it can)."""
    v = card.get("voice") or {}
    out = []
    if not v.get("synthetic"):
        out.append("Tick 'Designed voice, not a real person' first.")
    if not v.get("sample"):
        out.append("Make a voice sample with the app first.")
    elif not registered(project, v["sample"], abs_sample, kind="voice"):
        out.append("The sample was not made by this app (or the file changed). Only app-made voices can be locked.")
    if v.get("engine") not in ENGINES or ENGINES[v.get("engine")]["kind"] != "voice":
        out.append("Pick a voice engine.")
    if v.get("engine") != "elevenlabs" and not (v.get("description") or "").strip():
        out.append("Write a voice description (age, pitch, texture, pace).")
    if v.get("engine") == "elevenlabs" and not v.get("eleven_voice_id"):
        out.append("Pick one of your ElevenLabs designed voices.")
    return out


BANNED_VOICE_WORDS = re.compile(r"\b(sounds? like|voice of|imitat\w*|impersonat\w*|clone|celebrity|actor|actress|singer)\b", re.I)


# Indic Parler-TTS was trained on named recorded speakers; naming one would reuse a real person's voice.
PARLER_SPEAKERS = frozenset("Aakash,Aditi,Aman,Amit,Amrita,Anjali,Anju,Anu,Arjun,Arnav,Aryan,Bhanu,Bikram,Champa,Chetan,Chingkhei,Debjani,Dinesh,Divjot,Divya,Gauri,Gurpreet,Harish,Isha,Jatin,Jaya,Kabir,Kalpana,Karan,Kavitha,Kavya,Kiran,Laishram,Lalitha,Manas,Mary,Maya,Meera,Neha,Nikhil,Nisha,Poonam,Prakash,Priya,Radha,Raghav,Rakesh,Rani,Ranjit,Rashmi,Ravi,Riya,Rohit,Sanjay,Sita,Sneha,Sunita,Suresh,Swapna,Tapan,Tarun,Thoiba,Thoma,Tisha,Varun,Vidya,Vikas,Yash".split(","))
_NAME_RE = re.compile(r"\b([A-Z][a-z]+)\b")


def description_problems(desc):
    """A voice description must describe a voice, not name a real person."""
    d = (desc or "").strip()
    out = []
    if len(d) < 12:
        out.append("Describe the voice in a few words: age, pitch, texture, pace, mood.")
    if BANNED_VOICE_WORDS.search(d):
        out.append("Describe the voice itself. Do not refer to a real person, actor or singer.")
    hit = sorted({n for n in _NAME_RE.findall(d) if n in PARLER_SPEAKERS})
    if hit:
        out.append(f"Leave out names ({', '.join(hit)}): Indic Parler maps them to real recorded speakers. Describe the voice instead.")
    return out


# ------------------------------------------------------------------ pronunciation
def apply_pronunciation(text, entries, lang=""):
    """Replace whole words with their respelling. entries: [{term, say, iast?, lang?}]. Returns (text, applied)."""
    applied = []
    out = text or ""
    for e in sorted([e for e in entries or [] if isinstance(e, dict) and (e.get("term") or "").strip() and (e.get("say") or "").strip()],
                    key=lambda e: -len(e["term"])):
        if e.get("lang") and lang and e["lang"] != lang:
            continue
        pat = re.compile(r"(?<![\w\u0900-\u097F])" + re.escape(e["term"].strip()) + r"(?![\w\u0900-\u097F])", re.I)
        if pat.search(out):
            out = pat.sub(e["say"].strip(), out)
            applied.append(e["term"].strip())
    return out, applied


# ------------------------------------------------------------------ timing
WPS = {"en": 2.5, "hi": 2.75, "sa": 1.75}
LEAD_S, TAIL_S, GAP_S = 0.3, 0.5, 0.25
DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def guess_lang(text):
    return "hi" if DEVANAGARI.search(text or "") else "en"


def words(text):
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", text or "")
    return [w for w in re.split(r"\s+", t) if re.search(r"[\w\u0900-\u097F]", w)]


def estimate_line_s(text, lang="", pace=1.0):
    lang = (lang or guess_lang(text))[:2]
    n = len(words(text))
    if n == 0:
        return 0.0
    return round(n / (WPS.get(lang, 2.5) * max(0.5, min(2.0, _num(pace, 1.0)))), 2)


def line_take(d):
    return next((t for t in d.get("takes", []) or [] if t.get("id") == d.get("take")), None)


def line_seconds(project, d):
    """(seconds, source) for a dialogue line: the chosen take's measured length, else the estimate."""
    t = line_take(d)
    if t and _num(t.get("seconds")) > 0:
        return round(_num(t["seconds"]), 2), "take"
    card = card_of(project, d.get("speaker")) or {}
    v = card.get("voice") or {}
    return estimate_line_s(d.get("line", ""), d.get("lang") or v.get("language") or "", v.get("pace", 1.0)), "estimate"


def shot_timing(project, shot, min_s=5.0, max_s=15.0):
    lines = [d for d in shot.get("dialogue", []) or [] if isinstance(d, dict) and (d.get("line") or "").strip()]
    planned = _num(shot.get("length_s")) or _num(shot.get("target_s"))
    items, cursor = [], LEAD_S
    for i, d in enumerate(lines):
        sec, src = line_seconds(project, d)
        at = _num(d.get("at_s"), cursor) if d.get("at_s") not in (None, "") else cursor
        items.append({"index": shot["dialogue"].index(d), "speaker": d.get("speaker", ""), "seconds": sec, "source": src, "at_s": round(at, 2)})
        cursor = at + sec + GAP_S
    needed = round(cursor - GAP_S + TAIL_S, 2) if lines else 0.0
    hints = []
    if lines and planned and needed > planned + 0.05:
        over = round(needed - planned, 1)
        if needed <= max_s:
            hints.append(f"The lines need {needed:g} s but the shot is {planned:g} s. Lengthen the shot to {math.ceil(needed * 2) / 2:g} s, "
                         f"cut words, or fit the line to the shot with OmniVoice ({over:g} s faster).")
        else:
            hints.append(f"The lines need {needed:g} s, more than one {max_s:g} s shot. Split them across two shots.")
    if lines and planned and planned - needed > 4.0:
        hints.append(f"{planned - needed:.1f} s without speech after the last line. Add a reaction beat or shorten the shot.")
    if lines and needed and needed < min_s and (not planned or planned < min_s):
        hints.append(f"Video shots are at least {min_s:g} s; the line ends early, so plan a held look or reaction.")
    return {"shot": shot.get("id"), "planned_s": planned, "needed_s": needed, "lines": items, "hints": hints,
            "fits": not hints or all("without speech" in h or "held look" in h for h in hints)}


def project_timing(project):
    out = [shot_timing(project, s) for s in AN._ordered(project) if s.get("dialogue")]
    return {"shots": out, "problems": sum(1 for x in out if not x["fits"])}


# ------------------------------------------------------------------ ElevenLabs credit estimate (no network)
def eleven_estimate(project, kind, text="", seconds=0.0):
    el = (project.get("audio") or {}).get("elevenlabs") or AUDIO_DEFAULT["elevenlabs"]
    if kind == "tts":
        n = len((text or "").strip())
        return {"credits": int(math.ceil(n * _num(el.get("credits_per_char"), 1.0))), "basis": f"{n} characters x {el.get('credits_per_char')} credit"}
    s = max(0.5, _num(seconds, 1.0))
    return {"credits": int(math.ceil(s * _num(el.get("sfx_credits_per_s"), 40.0))), "basis": f"{s:g} s x {el.get('sfx_credits_per_s')} credits"}


def spend_problems(project, kind, b, text="", seconds=0.0):
    """ElevenLabs runs only when enabled AND the click carries SPEND with the exact estimate shown."""
    el = (project.get("audio") or {}).get("elevenlabs") or {}
    if not el.get("enabled"):
        return ["ElevenLabs is off. Turn it on in Sound settings first."]
    est = eleven_estimate(project, kind, text, seconds)["credits"]
    if b.get("confirm") != CONFIRM_SPEND:
        return ["Spending credits needs the SPEND confirm from the app dialog."]
    if int(_num(b.get("approved_credits"), -1)) != est:
        return [f"The estimate changed to {est} credits. Review it and click again."]
    return []


# ------------------------------------------------------------------ OmniVoice voice design
OMNI_ITEMS = ("american accent", "australian accent", "british accent", "canadian accent", "child", "chinese accent", "elderly",
              "female", "high pitch", "indian accent", "japanese accent", "korean accent", "low pitch", "male", "middle-aged",
              "moderate pitch", "portuguese accent", "russian accent", "teenager", "very high pitch", "very low pitch", "whisper",
              "young adult")


def omni_instruct(description, lang=""):
    """OmniVoice only accepts a fixed list of design items. Turn a plain description into them."""
    d = " " + re.sub(r"[^a-z\- ]", " ", (description or "").lower()) + " "
    has = lambda *ws: any(f" {w} " in d for w in ws)
    out = []
    if has("woman", "female", "girl", "mother", "lady", "queen", "goddess"):
        out.append("female")
    elif has("man", "male", "boy", "father", "king", "god", "monkey", "vanara"):
        out.append("male")
    if has("child", "kid", "boy", "girl", "little"):
        out.append("child")
    elif has("teen", "teenager", "teenage"):
        out.append("teenager")
    elif has("old", "elderly", "aged", "ancient", "grandmother", "grandfather", "sage"):
        out.append("elderly")
    elif has("middle-aged", "middle"):
        out.append("middle-aged")
    elif has("young", "youthful"):
        out.append("young adult")
    if has("whisper", "whispering", "whispered"):
        out.append("whisper")
    elif "very low" in d or "very deep" in d:
        out.append("very low pitch")
    elif "very high" in d:
        out.append("very high pitch")
    elif has("low", "deep", "bass"):
        out.append("low pitch")
    elif has("high", "shrill"):
        out.append("high pitch")
    elif has("mid", "medium", "moderate"):
        out.append("moderate pitch")
    acc = next((a for a in OMNI_ITEMS if a.endswith("accent") and a.split()[0] in d), None)
    if acc:
        out.append(acc)
    elif (lang or "")[:2] in ("hi", "sa"):
        out.append("indian accent")
    return ", ".join(out)


# ------------------------------------------------------------------ checks (grading only; measuring runs in the sidecar)
def _norm_words(t):
    """Lower-case, drop punctuation (incl. the danda), and fold Devanagari spelling variants that
    Whisper writes differently from the script: nukta, chandrabindu/anusvara, and a half nasal
    before a consonant (sundar = सुंदर = सुन्दर)."""
    import unicodedata
    t = unicodedata.normalize("NFC", (t or "").lower())
    t = re.sub(r"[\u0964\u0965]", " ", t)
    t = re.sub(r"[\u0919\u091E\u0923\u0928\u092E]\u094D(?=[\u0915-\u0939])", "\u0902", t)
    t = re.sub(r"[\u0900\u0901\u0902\u093C]", "", t)
    t = re.sub(r"[^\w\u0900-\u097F\s]", " ", t)
    return [w for w in t.split() if w]


def wer(expected, heard):
    a, b = _norm_words(expected), _norm_words(heard)
    if not a:
        return 0.0 if not b else 1.0
    d = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(b) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
            prev, d[j] = d[j], cur
    return round(d[len(b)] / len(a), 3)


def grade(value, ok, warn, higher_is_better=True):
    if value is None:
        return "n/a"
    if higher_is_better:
        return "pass" if value >= ok else ("warn" if value >= warn else "fail")
    return "pass" if value <= ok else ("warn" if value <= warn else "fail")


def grade_take(m, kind="line"):
    """m: {wer?, similarity?, lufs?, peak_db?}. Returns per-metric grades and an overall grade."""
    g = {}
    if m.get("wer") is not None:
        g["words"] = grade(m["wer"], 0.15, 0.35, higher_is_better=False)
    if m.get("similarity") is not None:
        g["voice"] = grade(m["similarity"], 0.70, 0.55)
    if m.get("lufs") is not None:
        target = -14.0 if kind == "mix" else -18.0
        tol = 1.0 if kind == "mix" else 4.0
        dev = abs(m["lufs"] - target)
        g["loudness"] = "pass" if dev <= tol else ("warn" if dev <= tol * 2.5 else "fail")
    if m.get("peak_db") is not None:
        g["peak"] = "pass" if m["peak_db"] <= -1.0 else ("warn" if m["peak_db"] <= -0.1 else "fail")
    order = {"fail": 0, "warn": 1, "pass": 2}
    g["overall"] = min(g.values(), key=lambda x: order.get(x, 2)) if g else "n/a"
    return g


# ------------------------------------------------------------------ music cue lengths
def cue_span(project, cue, items=None):
    items = items or AN.plan(project)["items"]
    ids = [it["shot"] for it in items]
    if cue.get("from_shot") not in ids:
        return None
    a = ids.index(cue["from_shot"])
    b = ids.index(cue["to_shot"]) if cue.get("to_shot") in ids else a
    b = max(a, b)
    start = items[a]["start"]
    end = items[b]["start"] + items[b]["duration"]
    return {"start_s": round(start, 3), "seconds": round(end - start, 3), "shots": ids[a:b + 1]}


def ace_seconds(span_s):
    """ACE-Step length: the cue plus a 1 s tail for the fade, whole seconds, 5..240."""
    return int(max(5, min(240, math.ceil(_num(span_s, 10) + 1))))


# ------------------------------------------------------------------ mix plan and ffmpeg
def mix_clips(project, resolve):
    """Every placed clip on the timeline: {lane, path, start_s, max_s, gain_db, loop, fade_s, ref}."""
    pl = AN.plan(project)
    items = pl["items"]
    starts = {it["shot"]: it for it in items}
    out = []
    mixs = (project.get("audio") or {}).get("mix") or AUDIO_DEFAULT["mix"]
    for s in AN._ordered(project):
        it = starts.get(s.get("id"))
        if not it:
            continue
        tm = shot_timing(project, s)
        for li in tm["lines"]:
            d = s["dialogue"][li["index"]]
            t = line_take(d)
            if t and t.get("path"):
                out.append({"lane": "dialogue", "path": resolve(t["path"]), "start_s": round(it["start"] + li["at_s"], 3),
                            "max_s": max(0.1, it["duration"] - li["at_s"] + 1.0), "gain_db": _num(mixs.get("dialogue_db")),
                            "loop": False, "fade_s": 0.0, "ref": f"{s['id']} line {li['index'] + 1}"})
        for x in s.get("sfx", []) or []:
            t = next((t for t in x.get("takes", []) or [] if t.get("id") == x.get("take")), None)
            if t and t.get("path"):
                at = max(0.0, _num(x.get("at_s")))
                dur = it["duration"] - at if x.get("bed") else min(_num(t.get("seconds"), x.get("seconds", 3)) or 3, it["duration"] - at + 2)
                out.append({"lane": "sfx", "path": resolve(t["path"]), "start_s": round(it["start"] + at, 3), "max_s": max(0.1, dur),
                            "gain_db": _num(mixs.get("sfx_db")) + _num(x.get("gain_db")), "loop": bool(x.get("bed")),
                            "fade_s": 0.3 if x.get("bed") else 0.0, "ref": f"{s['id']} {x.get('id')}"})
    for c in (project.get("audio") or {}).get("music_cues", []) or []:
        t = next((t for t in c.get("takes", []) or [] if t.get("id") == c.get("take")), None)
        sp = cue_span(project, c, items)
        if t and t.get("path") and sp:
            out.append({"lane": "music", "path": resolve(t["path"]), "start_s": sp["start_s"], "max_s": sp["seconds"],
                        "gain_db": _num(mixs.get("music_db")) + _num(c.get("gain_db")), "loop": False,
                        "fade_s": _num(c.get("fade_s"), 1.5), "ref": c.get("id")})
    return out, pl["total_s"]


def ffmpeg_mix_cmd(ffmpeg, clips, total_s, out_dir, duck=True):
    """Pass 1: raw stems + raw mix (no loudness change). Returns (cmd, outputs)."""
    T = max(0.5, float(total_s))
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    parts, lanes = [], {"dialogue": [], "music": [], "sfx": []}
    for i, c in enumerate(clips):
        if c.get("loop"):
            cmd += ["-stream_loop", "-1"]
        cmd += ["-i", c["path"]]
        ms = int(round(c["start_s"] * 1000))
        f = (f"[{i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:{c['max_s']:.3f},asetpts=N/SR/TB,"
             f"volume={c['gain_db']:.2f}dB")
        if c.get("fade_s"):
            f += f",afade=t=in:d={min(c['fade_s'], 0.5):.2f},afade=t=out:st={max(0.0, c['max_s'] - c['fade_s']):.3f}:d={c['fade_s']:.2f}"
        f += f",adelay={ms}|{ms}[c{i}]"
        parts.append(f)
        lanes[c["lane"]].append(f"[c{i}]")
    n_in = len(clips)
    for lane, labels in lanes.items():
        if labels:
            parts.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=longest,apad=whole_dur={T:.3f},atrim=0:{T:.3f}[{lane}_raw]")
        else:
            parts.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{T:.3f}[{lane}_raw]")
    parts.append("[dialogue_raw]asplit=3[dlg_out][dlg_sc][dlg_mix]")
    if duck and lanes["dialogue"] and lanes["music"]:
        parts.append("[music_raw][dlg_sc]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=500:makeup=1[music_duck]")
    else:
        parts.append("[dlg_sc]anullsink")
        parts.append("[music_raw]anull[music_duck]")
    parts.append("[music_duck]asplit=2[mus_out][mus_mix]")
    parts.append("[sfx_raw]asplit=2[sfx_out][sfx_mix]")
    parts.append("[dlg_mix][mus_mix][sfx_mix]amix=inputs=3:normalize=0:duration=longest[mix_out]")
    cmd += ["-filter_complex", ";".join(parts)]
    outs = {k: os.path.join(out_dir, f"raw_{k}.wav") for k in ("mix", "dialogue", "music", "effects")}
    for lab, k in (("mix_out", "mix"), ("dlg_out", "dialogue"), ("mus_out", "music"), ("sfx_out", "effects")):
        cmd += ["-map", f"[{lab}]", "-c:a", "pcm_s24le", "-ar", "48000", outs[k]]
    return cmd, outs, n_in


LOUD_RE = re.compile(r'"input_i"\s*:\s*"(-?[\d.]+|-inf)".*?"input_tp"\s*:\s*"(-?[\d.]+|-inf)"', re.S)


def measure_loudness(ffmpeg, path):
    r = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", path, "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    m = LOUD_RE.search(r.stderr or "")
    if not m:
        return None, None
    f = lambda x: None if x == "-inf" else float(x)
    return f(m.group(1)), f(m.group(2))


def render_mix(project, resolve, ffmpeg, out_dir, base="mix"):
    """Writes <base>.wav (mix at the target loudness) and <base>_dialogue/_music/_effects.wav stems with the SAME gain,
    so the stems still sum to the mix. Returns paths, loudness and the clip list."""
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found: set settings.ffmpeg_path in Edit settings")
    clips, total = mix_clips(project, resolve)
    if not clips:
        raise ValueError("nothing to mix yet: choose dialogue, music or effect takes first")
    mixs = (project.get("audio") or {}).get("mix") or AUDIO_DEFAULT["mix"]
    os.makedirs(out_dir, exist_ok=True)
    cmd, raw, _ = ffmpeg_mix_cmd(ffmpeg, clips, total, out_dir, duck=bool(mixs.get("duck", True)))
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg mix failed: " + (r.stderr or "")[-1500:])
    lufs, tp = measure_loudness(ffmpeg, raw["mix"])
    target, peak = _num(mixs.get("target_lufs"), -14.0), _num(mixs.get("true_peak"), -1.5)
    gain = 0.0 if lufs is None else target - lufs
    if tp is not None and tp + gain > peak:
        gain = peak - tp  # never push the peak over the ceiling; loudness may land a little under target
    final = {}
    for k, src in raw.items():
        dst = os.path.join(out_dir, f"{base}.wav" if k == "mix" else f"{base}_{k}.wav")
        rr = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", src, "-af", f"volume={gain:.3f}dB",
                             "-c:a", "pcm_s24le", "-ar", "48000", dst], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        if rr.returncode != 0:
            raise RuntimeError("ffmpeg gain failed: " + (rr.stderr or "")[-800:])
        final[k] = dst
        try:
            os.remove(src)
        except OSError:
            pass
    lufs2, tp2 = measure_loudness(ffmpeg, final["mix"])
    return {"files": final, "total_s": total, "gain_db": round(gain, 2), "lufs": lufs2, "true_peak": tp2,
            "grade": grade_take({"lufs": lufs2, "peak_db": tp2}, kind="mix"), "clips": [dict(c, path=os.path.basename(c["path"])) for c in clips]}


def shot_dialogue_cmd(ffmpeg, project, shot, resolve, out_path, pad_to=None):
    """One WAV with this shot's chosen line takes at their offsets (for InfiniteTalk and the H3 handoff)."""
    tm = shot_timing(project, shot)
    clips = []
    for li in tm["lines"]:
        t = line_take(shot["dialogue"][li["index"]])
        if t and t.get("path"):
            clips.append((resolve(t["path"]), li["at_s"]))
    if not clips:
        raise ValueError(f"{shot.get('id')} has no chosen dialogue takes yet")
    T = max(_num(pad_to), tm["needed_s"])
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    parts = []
    for i, (p, at) in enumerate(clips):
        cmd += ["-i", p]
        ms = int(round(at * 1000))
        parts.append(f"[{i}:a]aresample=16000,aformat=sample_fmts=fltp:channel_layouts=mono,adelay={ms}|{ms}[c{i}]")
    parts.append("".join(f"[c{i}]" for i in range(len(clips))) + f"amix=inputs={len(clips)}:normalize=0,apad=whole_dur={T:.3f},atrim=0:{T:.3f}[o]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[o]", "-c:a", "pcm_s16le", out_path]
    return cmd, T


# ------------------------------------------------------------------ prompts for the runners
def voice_text(card, text, engine=None, lang=""):
    """Text the voice engine reads. VoxCPM voice design puts the description in brackets before the text."""
    v = card.get("voice") or {}
    eng = engine or v.get("engine")
    if eng == "voxcpm" and not v.get("locked"):
        return f"({v.get('description', '').strip()}){text}"
    return text


def stems_for_export(files):
    return {k: files[k] for k in ("dialogue", "music", "effects") if files.get(k)}


def guard_save(new, old):
    """Server-side rule on every project save: the app's audio registry cannot be edited from the browser, a voice can
    only stay locked if it passes lock_problems, and takes must be app-made files. Returns notes of what was undone."""
    notes = []
    reg = copy.deepcopy(((old or {}).get("audio") or {}).get("registry") or {})
    a = new.setdefault("audio", copy.deepcopy(AUDIO_DEFAULT))
    if a.get("registry") != reg:
        if a.get("registry"):
            notes.append("audio registry is written by the app only; kept the saved one")
        a["registry"] = reg
    for c in new.get("cast", []) or []:
        v = (c or {}).get("voice") or {}
        if v.get("sample") and v["sample"] not in reg:
            notes.append(f"{c.get('id')}: voice sample is not app-made; removed")
            v.update(sample="", sample_sha="", locked=False, locked_on="")
        if v.get("locked"):
            e = reg.get(v.get("sample")) if v.get("sample") else None
            ok = bool(v.get("synthetic")) and ((e and e.get("kind") == "voice" and e.get("sha256") == v.get("sample_sha"))
                                                 or (v.get("engine") == "elevenlabs" and v.get("eleven_voice_id")))
            if not ok:
                notes.append(f"{c.get('id')}: voice lock needs an app-made sample and the designed-voice tick; unlocked")
                v.update(locked=False, locked_on="")
    def _clean(obj, kind, where):
        keep = []
        for t in obj.get("takes", []) or []:
            if t.get("status") == "queued" or (t.get("path") in reg and reg[t["path"]].get("kind") == kind):
                keep.append(t)
            else:
                notes.append(f"{where}: dropped take {t.get('id')} (not made by the app)")
        obj["takes"] = keep
        if obj.get("take") and not any(t.get("id") == obj["take"] for t in keep):
            obj["take"] = ""
    for s in new.get("shots", []) or []:
        for i, d in enumerate((s or {}).get("dialogue", []) or []):
            if isinstance(d, dict) and d.get("takes"):
                _clean(d, "line", f"{s.get('id')} line {i + 1}")
        for x in (s or {}).get("sfx", []) or []:
            if isinstance(x, dict) and x.get("takes"):
                _clean(x, "sfx", f"{s.get('id')} {x.get('id')}")
    for c in a.get("music_cues", []) or []:
        if isinstance(c, dict) and c.get("takes"):
            _clean(c, "music", f"cue {c.get('id')}")
    return notes
