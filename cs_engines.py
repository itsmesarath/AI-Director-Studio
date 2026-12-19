"""Video engines as plug-ins (v3). MiniMax H3 stays the built-in default; other engines (Wan, LTX, ...)
run from the owner's own ComfyUI workflow, exported in API format, with {{...}} placeholders.

Placeholders (a node field whose whole value is the placeholder gets the typed value; inside longer
text it is replaced as text): {{PROMPT}} {{START_IMAGE}} {{END_IMAGE}} {{FRAMES}} {{SEED}} {{WIDTH}}
{{HEIGHT}} {{FPS}} {{PREFIX}}. Building a graph never queues it; queueing stays behind the app's
confirm click (/cs/api/queue_shot with confirm == "QUEUE").
"""
import copy
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
BUILTIN = {"h3": "MiniMax H3 (built in)"}
PH = re.compile(r"\{\{([A-Z_]+)\}\}")
KNOWN = {"PROMPT", "START_IMAGE", "END_IMAGE", "FRAMES", "SEED", "WIDTH", "HEIGHT", "FPS", "PREFIX"}


def engine_of(model):
    e = (model or {}).get("engine")
    if e:
        return e
    return "h3" if (model or {}).get("backend") == "comfyui" else (model or {}).get("backend") or "h3"


def catalog():
    out = [{"id": "h3_local_fl2va", "engine": "h3", "label": "MiniMax H3 FL2VA (built in, default)", "builtin": True}]
    d = os.path.join(HERE, "engines")
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if fn.endswith(".json"):
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    m = json.load(f)
                m["builtin"] = False
                out.append(m)
            except Exception:
                continue
    return out


def workflow_files(user_engines_dir):
    if not os.path.isdir(user_engines_dir):
        return []
    return sorted(f for f in os.listdir(user_engines_dir) if f.endswith(".json"))


def load_workflow(user_engines_dir, name):
    fn = os.path.basename(str(name or ""))
    if not fn.endswith(".json"):
        raise ValueError("pick an API-format workflow .json for this engine in Edit settings → Video engines")
    path = os.path.join(user_engines_dir, fn)
    with open(path, encoding="utf-8") as f:
        g = json.load(f)
    if not isinstance(g, dict) or not all(isinstance(v, dict) and "class_type" in v for v in g.values()):
        raise ValueError(f"{fn} is not an API-format workflow (use Workflow → Export (API) in ComfyUI)")
    return g


def placeholders_in(graph):
    found = set()

    def walk(v):
        if isinstance(v, str):
            found.update(PH.findall(v))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(graph)
    return found


def fill(graph, values):
    g = copy.deepcopy(graph)

    def sub(v):
        if isinstance(v, str):
            m = PH.fullmatch(v.strip())
            if m and m.group(1) in values:
                return values[m.group(1)]
            return PH.sub(lambda mm: str(values.get(mm.group(1), mm.group(0))), v)
        if isinstance(v, dict):
            return {k: sub(x) for k, x in v.items()}
        if isinstance(v, list):
            if len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int):
                return v  # a link [node_id, slot]
            return [sub(x) for x in v]
        return v
    return sub(g)


def template_graph(user_engines_dir, model, prof, prompt, frames, seed, first, last, prefix):
    g = load_workflow(user_engines_dir, model.get("workflow_file"))
    have = placeholders_in(g)
    need = {"PROMPT", "PREFIX"} | ({"START_IMAGE"} if model.get("start_frame") else set())
    missing = sorted(need - have)
    if missing:
        raise ValueError("the workflow has no " + ", ".join("{{" + m + "}}" for m in missing) + " field; add it so the app can fill it")
    unknown = sorted(have - KNOWN)
    if unknown:
        raise ValueError("unknown placeholders: " + ", ".join("{{" + u + "}}" for u in unknown))
    vals = {"PROMPT": prompt, "START_IMAGE": first or "", "END_IMAGE": last or first or "", "FRAMES": int(frames), "SEED": int(seed),
            "WIDTH": int(prof.get("width", 544)), "HEIGHT": int(prof.get("height", 960)), "FPS": float(model.get("fps", 24)), "PREFIX": prefix}
    return fill(g, vals)
