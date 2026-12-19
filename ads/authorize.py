"""The owner's licence authorizations for engines that are off by default.

Some engines are switched off by their licence (non-commercial, or excluding the owner's territory) until the owner
holds a written permission. Only the owner can say he does. This file keeps what he said, when, and where the
document is, in <studio folder>/authorizations.json, and hands it to the engine registry in the shape it expects.
Nothing here decides anything: with no entry, the engine stays off.
"""
import datetime as _dt
import json
import os


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def record(path, engine_id, by, statement, document=""):
    """Write down the owner's own statement for one engine. Earlier entries are kept in `history`."""
    if not str(by).strip() or not str(statement).strip():
        raise ValueError("an authorization needs who gave it and what was said")
    d = load(path)
    old = d.get(engine_id)
    entry = {"by": str(by).strip(), "on": _dt.date.today().isoformat(), "statement": str(statement).strip(), "document": str(document or "").strip()}
    if old:
        entry["history"] = (old.get("history") or []) + [{k: old.get(k) for k in ("by", "on", "statement", "document")}]
    d[engine_id] = entry
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return entry


def as_project(path):
    """The stand-in 'project' the old engine registry reads its authorizations from."""
    return {"settings": {"licence_authorizations": {k: (v.get("document") or v.get("statement")) for k, v in load(path).items() if v.get("statement")}}}
