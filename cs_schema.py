"""Additive schema for Continuity Studio v2/v3 (schema string stays continuity_studio/1).

v3 adds: outline {logline, beats}, scene slug / target_s / needs {cast, location} / blocking / look_at.

migrate() runs in memory when a project loads. It never removes or renames a key and
never changes an existing value; it only adds missing keys. It is idempotent. The file
on disk changes only when the user saves.
"""
import re

try:
    from . import cs_grammar as G
except ImportError:  # plain import in tests
    import cs_grammar as G

SCHEMA_MINOR = 4

SHOT_DEFAULTS = {
    "size": "", "angle": "", "move": "", "move_reason": "", "function": "", "job": "",
    "beat": "", "emotion": "", "eye_trace": "", "composition": "", "final_image": "",
    "gaze": "", "screen_direction": "", "crosses_line_ok": False,
}
SCENE_DEFAULTS = {
    "title": "", "idea": "", "arc": "", "pattern": "", "rhythm": "", "geography": "", "axis": None,
    "anchors": {"emotion": "", "motif": "", "object": "", "break": "", "final_image": ""},
    # v3 outline
    "slug": "", "target_s": None, "needs": {"cast": [], "location": ""}, "blocking": {}, "look_at": "",
}
OUTLINE_DEFAULTS = {"logline": "", "beats": []}
_NEG = re.compile(r"\b(no|not|without|never)\b[^.;]*", re.I)


def size_from_text(text):
    t = (text or "").lower()
    for w, v in G.SIZE_WORDS:
        if w in t:
            return v
    return ""


def moves_in_text(text):
    """Distinct camera moves named in free text, ignoring negated parts ("no zoom, pan or orbit")."""
    t = (text or "").lower()
    if not t.strip():
        return []
    t = _NEG.sub(" ", t)
    found, used = [], t
    for w, v in G.MOVE_WORDS:
        if w in used:
            used = used.replace(w, " ")
            if v not in found:
                found.append(v)
    return found


def move_from_text(text):
    m = moves_in_text(text)
    if not m:
        return ""
    if len(m) == 1:
        return m[0]
    if m[0] == "static":
        return "static"
    return "custom"


def _fresh(v):
    import copy
    return copy.deepcopy(v)


def _scene_key(v):
    try:
        return int(v)
    except Exception:
        return v


def migrate(project):
    """Add v2 keys in place; return a list of what was inferred (for the log/banner)."""
    notes = []
    if not isinstance(project, dict):
        raise ValueError("project is not an object")
    project.setdefault("schema_minor", SCHEMA_MINOR)
    shots = project.setdefault("shots", [])
    for s in shots:
        if not isinstance(s, dict):
            continue
        for k, v in SHOT_DEFAULTS.items():
            if k not in s:
                if k == "size":
                    v = size_from_text(s.get("framing"))
                    if v:
                        notes.append(f"{s.get('id')}: size {v} read from framing")
                elif k == "move":
                    v = move_from_text(s.get("camera_move"))
                    if v:
                        notes.append(f"{s.get('id')}: move {v} read from camera move")
                s[k] = v
    scenes = project.setdefault("scenes", [])
    have = {_scene_key(sc.get("id")) for sc in scenes if isinstance(sc, dict)}
    for s in shots:
        if not isinstance(s, dict):
            continue
        sid = _scene_key(s.get("scene", 1))
        if sid not in have:
            scenes.append({"id": sid, **{k: _fresh(v) for k, v in SCENE_DEFAULTS.items()}})
            have.add(sid)
    for sc in scenes:
        if isinstance(sc, dict):
            for k, v in SCENE_DEFAULTS.items():
                sc.setdefault(k, _fresh(v))
    scenes.sort(key=lambda sc: (str(type(sc.get("id"))), sc.get("id")))
    project.setdefault("archived_shots", [])
    ol = project.setdefault("outline", {})
    if isinstance(ol, dict):
        for k, v in OUTLINE_DEFAULTS.items():
            ol.setdefault(k, list(v) if isinstance(v, list) else v)
    for sc in scenes:
        if isinstance(sc, dict) and isinstance(sc.get("needs"), dict):
            sc["needs"].setdefault("cast", [])
            sc["needs"].setdefault("location", "")
    try:  # v4: voice locks, dialogue takes, effects and music cues (additive)
        from . import cs_audio as _audio
    except ImportError:
        import cs_audio as _audio
    _audio.migrate(project)
    try:  # v2 scenes: per-episode image library + scene reference fields (additive)
        from . import cs_scenes as _scenes
    except ImportError:
        import cs_scenes as _scenes
    _scenes.migrate(project)
    return notes
