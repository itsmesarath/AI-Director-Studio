"""v2 milestone 6 routes: whole script -> scenes, scene count, split / merge / delete, director field proposals.

Every route PREVIEWS unless apply is true; apply makes a backup first and never touches takes or approved images.
/cs/api/scenes/from_script  POST {script, kind?, mode: append|replace, apply}
/cs/api/scenes/resize       POST {n, apply}                 merge the shortest neighbours / split the longest
/cs/api/scenes/split        POST {scene, at?, apply}
/cs/api/scenes/merge        POST {scene, apply}             the scene after it joins it; its shots move with it
/cs/api/scenes/delete       POST {scene, apply}             only a scene with no shots
/cs/api/scene/fill          POST {scene, use_ai}            proposals for the prompt fields (nothing is saved)
"""
import json

from . import cs_server as S
from . import cs_core as core
from . import cs_scenes as SC
from . import cs_scenes_plan as SP
from . import cs_director as D
from .cs_scenes_server import _proj, _lib, _write, _scene

routes = S.routes


def _cast_names(p):
    return [c.get("name") for c in p.get("cast") or [] if c.get("name")]


def _view(sc):
    return {k: sc.get(k) for k in ("id", "title", "location", "light", "time_of_day", "script_excerpt", "est_s", "target_s", "locked", "merge_notes")}


def _shots_of(p, sid):
    return [s for s in p.get("shots") or [] if str(s.get("scene")) == str(sid)]


def _placeholders(lib, assets):
    made = []
    for a in assets:
        if a.get("exists") or a["id"] in lib["assets"]:
            continue
        fields = {k: a[k] for k in ("location", "light") if a.get(k)} if a["type"] == "plate" else {}
        SC.new_asset(lib, a["id"], a["type"], a.get("name") or a["id"], **fields)
        made.append(a["id"])
    return made


@routes.post("/cs/api/scenes/from_script")
async def cs_scenes_from_script(request):
    b = await S._json(request)
    try:
        name = _proj(b)
        p = S._load(name)
        prop = SP.propose(b.get("script") or "", _lib(p), _cast_names(p), b.get("kind"))
        mode = b.get("mode") or "append"
        have = p.get("scenes") or []
        if mode == "replace" and any(t for s in p.get("shots") or [] for t in s.get("takes") or []):
            return S._err("this project already has takes: replacing the scenes is refused. Add the new scenes after the old ones (append).", 409)
        if not b.get("apply"):
            return S._ok({"preview": prop, "mode": mode, "existing": len(have)})

        def fn(p):
            lib = _lib(p)
            start = (max([int(s.get("id")) for s in p.get("scenes") or [] if str(s.get("id")).isdigit()] or [0]) if mode == "append" else 0)
            new = []
            for i, s in enumerate(prop["scenes"], 1):
                new.append({"id": start + i, "title": s["title"], "slug": s.get("slug"), "idea": s.get("idea", ""), "target_s": s["est_s"],
                            "script_excerpt": s["script_excerpt"], "location": s["location"], "light": s["light"], "time_of_day": s["time_of_day"],
                            "characters": [{"asset": c["asset"]} for c in s["characters"]], "objects": [o["asset"] for o in s["objects"]]})
            if mode == "replace":
                p["scenes"] = new
            else:
                p.setdefault("scenes", []).extend(new)
            SC.migrate(p)
            made = _placeholders(lib, prop["assets"])
            core.log_event(p, f"SCENES from script ({mode}): {len(new)} scenes, {len(made)} image placeholders - owner applied")
            return {"scenes": [n["id"] for n in new], "placeholders": made}
        p, r = await _write(name, fn)
        return S._ok({"applied": True, **r})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


def _with_lengths(p, scenes):
    """Scenes made before v2 have no length estimate: use their shots' total (else target_s), so merging picks the right pair."""
    for s in scenes:
        if not s.get("est_s"):
            tot = sum(float(x.get("length_s") or 0) for x in _shots_of(p, s.get("id")))
            s["est_s"] = round(tot or float(s.get("target_s") or 0) or 5.0, 1)
    return scenes


def _apply_scenes(p, new, moves, label):
    for s in p.get("shots") or []:
        if s.get("scene") in moves:
            s["scene"] = moves[s["scene"]]
    p["scenes"] = new
    SC.migrate(p)
    core.log_event(p, f"SCENES {label} - owner applied")


@routes.post("/cs/api/scenes/resize")
async def cs_scenes_resize(request):
    b = await S._json(request)
    try:
        name = _proj(b)
        p = S._load(name)
        SC.migrate(p)
        old = _with_lengths(p, p.get("scenes") or [])
        locked = [s["id"] for s in old if s.get("locked")]
        new, moves = SP.resize(old, int(b["n"]), locked)
        changes = SP.diff(old, new)
        moved = [f"{s['id']} -> scene {moves[s.get('scene')]}" for s in p.get("shots") or [] if s.get("scene") in moves and moves[s.get("scene")] != s.get("scene")]
        if not b.get("apply"):
            return S._ok({"changes": changes, "shots_moved": moved, "scenes": [_view(s) for s in new]})

        def fn(p):
            SC.migrate(p)
            n2, mv = SP.resize(_with_lengths(p, p.get("scenes") or []), int(b["n"]), [s["id"] for s in p.get("scenes") or [] if s.get("locked")])
            _apply_scenes(p, n2, mv, f"resized to {len(n2)}")
            return len(n2)
        await _write(name, fn)
        return S._ok({"applied": True, "changes": changes, "shots_moved": moved})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/scenes/split")
async def cs_scenes_split(request):
    b = await S._json(request)
    try:
        name = _proj(b)

        def build(p):
            SC.migrate(p)
            sc = _scene(p, b["scene"])
            if sc.get("locked"):
                raise ValueError("this scene is locked: unlock it to split it")
            nid = max(int(s["id"]) for s in p["scenes"]) + 1
            a, c = SP.split(sc, nid, b.get("at"))
            i = p["scenes"].index(sc)
            return p["scenes"][:i] + [a, c] + p["scenes"][i + 1:]
        p = S._load(name)
        new = build(p)
        changes = SP.diff(p["scenes"], new) + ["the scene's shots stay in the first half; move shots in Plan shots if needed"]
        if not b.get("apply"):
            return S._ok({"changes": changes, "scenes": [_view(s) for s in new]})
        await _write(name, lambda p: _apply_scenes(p, build(p), {}, f"split scene {b['scene']}"))
        return S._ok({"applied": True, "changes": changes})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/scenes/merge")
async def cs_scenes_merge(request):
    b = await S._json(request)
    try:
        name = _proj(b)

        def build(p):
            SC.migrate(p)
            sc = _scene(p, b["scene"])
            i = p["scenes"].index(sc)
            if i + 1 >= len(p["scenes"]):
                raise ValueError("this is the last scene: nothing after it to merge")
            nx = p["scenes"][i + 1]
            if sc.get("locked") or nx.get("locked"):
                raise ValueError("a locked scene is never merged: unlock it first")
            _with_lengths(p, [sc, nx])
            return p["scenes"][:i] + [SP.merge(sc, nx)] + p["scenes"][i + 2:], {nx["id"]: sc["id"]}
        p = S._load(name)
        new, mv = build(p)
        gone = list(mv)[0]
        changes = SP.diff(p["scenes"], new) + [f"{len(_shots_of(p, gone))} shots of scene {gone} move into scene {b['scene']} (their takes are kept)"]
        if not b.get("apply"):
            return S._ok({"changes": changes, "scenes": [_view(s) for s in new]})

        def fn(p):
            n2, mv2 = build(p)
            _apply_scenes(p, n2, mv2, f"merged scene {gone} into {b['scene']}")
        await _write(name, fn)
        return S._ok({"applied": True, "changes": changes})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


@routes.post("/cs/api/scenes/delete")
async def cs_scenes_delete(request):
    b = await S._json(request)
    try:
        name = _proj(b)
        p = S._load(name)
        sc = _scene(p, b["scene"])
        n = len(_shots_of(p, sc["id"]))
        if n:
            return S._err(f"scene {sc['id']} has {n} shots: merge it into the scene before or after instead (shots and takes are kept)", 409)
        if not b.get("apply"):
            return S._ok({"changes": [f"scene {sc['id']} ({sc.get('title')}) is removed; it has no shots"]})

        def fn(p):
            p["scenes"] = [s for s in p["scenes"] if str(s.get("id")) != str(b["scene"])]
            core.log_event(p, f"SCENES deleted empty scene {b['scene']} - owner confirmed")
        await _write(name, fn)
        return S._ok({"applied": True})
    except Exception as e:
        return S._err(e, 403 if isinstance(e, PermissionError) else 400)


FIELDS = ("lighting", "lighting_change", "ambience", "direction", "sfx")
FILL_SCHEMA = {"type": "object", "properties": {k: {"type": "string", "maxLength": 300} for k in FIELDS}, "required": list(FIELDS)}
FILL_SYSTEM = ("You are a film director preparing one scene of a vertical 9:16 animated film for a video model. From the scene's script lines, "
               "fill five short fields in plain words: lighting (only if no light sentence is given), lighting_change (how the light may change "
               "during the clip; keep it small), ambience (atmosphere and background motion), direction (what the scene is for, one sentence), "
               "sfx (ambient sounds only). No speech, no music, no camera words in these fields. Sacred figures are shown with respect. "
               "Leave a field empty when the script gives nothing for it.")


@routes.post("/cs/api/scene/fill")
async def cs_scene_fill(request):
    """Proposals for the scene's prompt fields: rule-based (free), plus the local AI on request (click only; never starts Ollama)."""
    b = await S._json(request)
    try:
        p = S._load(_proj(b))
        lib, sc = _lib(p), _scene(p, b["scene"])
        rule = SP.fill_fields(sc, lib)
        out = {"rule": rule, "ai": None, "note": ""}
        if b.get("use_ai"):
            if not D.reachable():
                out["note"] = "The local AI (Ollama) is not running; showing the rule-based proposals. Start Ollama yourself to use it."
            else:
                user = json.dumps({"script_lines": sc.get("script_excerpt", "")[:3000], "place": sc.get("location"), "light": sc.get("light"),
                                   "light_sentence": (lib.get("lights") or {}).get(sc.get("light") or "", ""), "current": sc.get("prompt_fields")}, ensure_ascii=False)
                try:
                    ai = S._director_ai(p)  # holds the GPU lane as 'director' and gives way to H3
                    r = await S._bg(lambda: ai(FILL_SYSTEM, user, FILL_SCHEMA, job=f"scene {sc['id']} fields"))
                    ans = r[0] if isinstance(r, tuple) else r
                    def clean(v):
                        t = D._strip_banned(str(v or ""))
                        return (t[0] if isinstance(t, tuple) else t)[:300]
                    out["ai"] = {k: clean((ans or {}).get(k)) for k in FIELDS}
                except Exception as e:
                    out["note"] = f"The local AI did not answer ({str(e)[:120]}); showing the rule-based proposals."
        return S._ok(out)
    except Exception as e:
        return S._err(e)
