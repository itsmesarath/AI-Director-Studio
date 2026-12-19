"""The director's handbook for the Prompter, read from a copy of ComfyUI-MiniMax-H3-Promptor (1038lab, GPL-3.0).

Only that pack's text templates are read, at run time, from the folder the copy is in (C:\\AI\\h3_promptor\\..., or
ADS_H3_PROMPTOR). None of its code is imported or run, none of its text is kept in this pack, and its providers
(which include paid APIs) are never used: the Prompter's one call goes to the local AI through this pack's own code.

What is taken from it: the parts of its base template that say how to stage and connect shots and which camera words
to use, and its short note for each mode. What is left out: the parts that tell the model to choose the number of
shots, write cut times, dialogue and the Audio: / Music: lines, because here the shot's plan fixes those and the app
writes them. the filmmaker's shared guidance (system_base_addon.txt, written to follow this base as its section 6) and the
style come after it. Pure: files only.
"""
import os
import re

DEFAULT_FOLDER = r"C:\AI\h3_promptor\ComfyUI-MiniMax-H3-Promptor"
USE_SECTIONS = ("1", "3")  # directing and staging; camera vocabulary
MODE_FILES = {"t2v": "t2v.txt", "i2v": "i2v.txt", "fl2va": "fl2va.txt", "ref2va": "ref2va.txt"}
_HEAD = re.compile(r"^=== (\d+)\. (.+?) ===\s*$", re.M)

RULE = ("THE DIRECTOR'S HANDBOOK below is from the MiniMax H3 Promptor. Use its staging, its ways of joining one shot to the next and its camera words. "
        "The shot's plan outranks it: the number of cuts, their times and the spoken lines are fixed. Where the handbook speaks of choosing shots, "
        "writing cut times, dialogue, Audio: and Music: lines, or section headers, the app does that; you write the descriptions asked for above.")


def folder():
    return os.environ.get("ADS_H3_PROMPTOR") or DEFAULT_FOLDER


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def _commit(root):
    """The commit of the copy, read from its .git folder as text (git itself is not run)."""
    try:
        head = _read(os.path.join(root, ".git", "HEAD"))
        if not head.startswith("ref:"):
            return head[:7]
        ref = head.split(":", 1)[1].strip()
        p = os.path.join(root, ".git", *ref.split("/"))
        if os.path.isfile(p):
            return _read(p)[:7]
        for line in _read(os.path.join(root, ".git", "packed-refs")).splitlines():
            if line.endswith(" " + ref):
                return line.split(" ")[0][:7]
    except OSError:
        pass
    return ""


def load(root=None):
    """-> {ok, why, folder, commit, sections {n: {title, text}}, modes {mode: text}}. A missing copy is not an error:
    the Prompter then works from its own rules, and `why` says so."""
    root = root or folder()
    out = {"ok": False, "why": "", "folder": root, "commit": "", "sections": {}, "modes": {}}
    try:
        base = _read(os.path.join(root, "templates", "system_base.txt"))
    except OSError:
        out["why"] = f"No copy of the MiniMax H3 Promptor was found in {root}. The Prompter works from its own rules."
        return out
    marks = list(_HEAD.finditer(base))
    for i, m in enumerate(marks):
        out["sections"][m.group(1)] = {"title": m.group(2).strip(), "text": base[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(base)].strip()}
    for mode, fn in MODE_FILES.items():
        try:
            out["modes"][mode] = _read(os.path.join(root, "templates", fn))
        except OSError:
            continue
    out["commit"] = _commit(root)
    out["ok"] = any(n in out["sections"] for n in USE_SECTIONS)
    if not out["ok"]:
        out["why"] = f"The Promptor's base template in {root} is not laid out as expected (its numbered sections were not found), so it is not used."
    return out


def handbook(pack, mode):
    """The text given to the local AI for a clip in this mode: the rule of precedence, the chosen sections, the mode's note. "" when there is no copy."""
    if not pack or not pack.get("ok"):
        return ""
    parts = [RULE]
    for n in USE_SECTIONS:
        s = pack["sections"].get(n)
        if s:
            parts.append(f"=== {n}. {s['title']} ===\n{s['text']}")
    note = pack["modes"].get(mode)
    if note:
        parts.append(f"=== NOTE FOR THIS MODE ({mode.upper()}) ===\n{note}")
    return "\n\n".join(parts)


def status(pack):
    """What the panel shows about it."""
    return {"ok": bool(pack and pack.get("ok")), "why": (pack or {}).get("why", ""), "folder": (pack or {}).get("folder", ""), "commit": (pack or {}).get("commit", ""),
            "uses": [f"{n}. {pack['sections'][n]['title'].title()}" for n in USE_SECTIONS if pack and n in pack.get("sections", {})], "modes": sorted((pack or {}).get("modes", {}))}
