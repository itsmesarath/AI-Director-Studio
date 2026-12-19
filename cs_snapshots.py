"""Named snapshots (v3): full copies of a project file kept next to it, made only on the owner's click.
Restoring returns the stored project to the app (the app marks it unsaved, so Undo still works).
Nothing here deletes a file.
"""
import datetime as _dt
import json
import os
import re

MAX_LABEL = 60


def _stem(name):
    base = os.path.basename(str(name or ""))
    if base.lower().endswith(".json"):
        base = base[:-5]
    if not re.fullmatch(r"[A-Za-z0-9_\-. ]{1,80}", base or ""):
        raise ValueError("bad project name")
    return base


def snap_dir(project_dir, name):
    return os.path.join(project_dir, "snapshots", _stem(name))


def _label_slug(label):
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", str(label or "").strip())[:MAX_LABEL].strip("_")
    return s or "snapshot"


def save(project_dir, name, project, label):
    d = snap_dir(project_dir, name)
    os.makedirs(d, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    fn = f"{stamp}__{_label_slug(label)}.json"
    n = 1
    while os.path.exists(os.path.join(d, fn)):
        n += 1
        fn = f"{stamp}_{n}__{_label_slug(label)}.json"
    clean = {k: v for k, v in (project or {}).items() if not str(k).startswith("_")}
    body = {"snapshot": {"label": str(label or "")[:MAX_LABEL] or "snapshot", "made": _dt.datetime.now().isoformat(timespec="seconds"),
                         "project": os.path.basename(str(name))}, "project": clean}
    with open(os.path.join(d, fn), "w", encoding="utf-8") as f:
        json.dump(body, f, indent=1, ensure_ascii=False)
    return {"file": fn, "label": body["snapshot"]["label"], "made": body["snapshot"]["made"]}


def list_snapshots(project_dir, name):
    d = snap_dir(project_dir, name)
    out = []
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d), reverse=True):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                j = json.load(f)
            meta = j.get("snapshot") or {}
            pj = j.get("project") or {}
            out.append({"file": fn, "label": meta.get("label", fn), "made": meta.get("made", ""),
                        "shots": len(pj.get("shots", []) or []), "scenes": len(pj.get("scenes", []) or [])})
        except Exception:
            continue
    return out


def load(project_dir, name, file):
    d = os.path.abspath(snap_dir(project_dir, name))
    fn = os.path.basename(str(file or ""))
    path = os.path.abspath(os.path.join(d, fn))
    if os.path.dirname(path) != d or not fn.endswith(".json"):
        raise PermissionError("snapshot outside the project's snapshot folder")
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    if not isinstance(j.get("project"), dict):
        raise ValueError("not a snapshot file")
    return j["project"], j.get("snapshot") or {}
