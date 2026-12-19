"""Project-local retake decisions, independent of the manifest and render queue."""
import datetime
import json
import os
import uuid

from . import project as PR


def _path(root, name):
    return os.path.join(PR.folder(root, name), "retakes.json")


def _read(root, name):
    try:
        return json.loads(PR._read(_path(root, name)))
    except FileNotFoundError:
        return []


def _stamp(t):
    return {"n":t["n"], "sha":t.get("sha256"), "file":t.get("file")}


def _take(p, sid, n):
    t = next((t for t in p["shots"].get(sid, {}).get("takes", []) if t["n"] == n), None)
    if not t or not t.get("file"):
        raise ValueError("This take is no longer available. Refresh the project.")
    return t


def _text(b, key, limit):
    value = b.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError(f"Use up to {limit} characters for {key}.")
    return value.strip()


def status(root, name):
    with PR.locked(root,name):
        p = PR.load(root,name)
        return {"rev":p["rev"], "plans":_read(root,name)}


def change(root, b):
    name = b["name"]
    with PR.locked(root,name):
        p = PR.load(root,name)
        if b.get("rev") != p["rev"] or b.get("created") != p.get("created"):
            raise PR.Conflict("The project changed. Refresh before updating the retake plan.")
        rows = _read(root,name)
        action = b.get("action")
        if action == "create":
            sid = b["shot"]
            original = _take(p,sid,b.get("take"))
            if p["shots"][sid].get("kept") != original["n"]:
                raise PR.Conflict("The kept take changed. Review it again.")
            pv = original.get("provenance") or {}
            row = dict(id=uuid.uuid4().hex, version=0, shot=sid, original=_stamp(original),
                       seed=original.get("seed") if original.get("seed") is not None else pv.get("seed"),
                       quality=pv.get("quality"), state="open", candidate=None, outcome="", source=_text(b,"source",100))
            rows.insert(0,row)
        else:
            row = next((r for r in rows if r["id"] == b.get("id")),None)
            if not row or row["version"] != b.get("version"):
                raise PR.Conflict("Another edit changed this plan. Reopen Retakes.")
        if action in ("create","edit"):
            issue = _text(b,"issue",1600)
            if not issue:
                raise ValueError("Describe what needs to change.")
            if row["state"] == "resolved":
                raise ValueError("Reopen the issue before editing it.")
            if any(r is not row and r["state"] == "open" and r["shot"] == row["shot"] and
                   r["original"] == row["original"] and r["issue"] == issue for r in rows):
                raise ValueError("This issue is already open in Retakes.")
            row.update(issue=issue, brief=_text(b,"brief",400))
        elif action == "resolve":
            if row["state"] != "open":
                raise ValueError("This issue is already resolved.")
            candidate = _take(p,row["shot"],b.get("take"))
            if candidate["n"] == row["original"]["n"] and _stamp(candidate) != row["original"]:
                raise PR.Conflict("The original take was replaced.")
            outcome = _text(b,"outcome",600)
            if not outcome:
                raise ValueError("Describe what you verified before marking this resolved.")
            row.update(state="resolved",candidate=_stamp(candidate),outcome=outcome)
        elif action == "reopen":
            if row["state"] != "resolved":
                raise ValueError("This issue is already open.")
            row.update(state="open")
        else:
            raise ValueError("Unknown retake action.")
        row["version"] += 1
        row["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
        path = _path(root,name)
        tmp = path + "." + uuid.uuid4().hex + ".tmp"
        try:
            with open(tmp,"x",encoding="utf-8") as f:
                json.dump(rows,f,ensure_ascii=False)
            PR._replace(tmp,path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return {"plan":row}
