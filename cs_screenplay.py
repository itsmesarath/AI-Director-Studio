"""Script import (v3): Fountain (.fountain/.txt) and Final Draft (.fdx) into the Outline.

Parsing uses screenplay-tools by Ian Thomas (github.com/wildwinter/screenplay-tools, MIT), vendored
unchanged in vendor/screenplay_tools. Scene headings become scenes and places, character cues become
?Name cast placeholders, dialogue becomes beat lines. Preview only: the app applies it on click.
"""
import os
import re
import sys

try:
    from .vendor.screenplay_tools.fountain.parser import Parser as FountainParser
    from .vendor.screenplay_tools.fdx.parser import Parser as FdxParser
    from .vendor.screenplay_tools.screenplay import ElementType
    from . import cs_outline as O
except ImportError:  # plain import in tests
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
    from screenplay_tools.fountain.parser import Parser as FountainParser
    from screenplay_tools.fdx.parser import Parser as FdxParser
    from screenplay_tools.screenplay import ElementType
    import cs_outline as O

MAX_BYTES = 2 * 1024 * 1024
WPS = 2.5  # spoken words per second, for timing estimates
_SLUG = re.compile(r"^(INT\.?/EXT\.?|EXT\.?/INT\.?|I/E\.?|INT\.?|EXT\.?|EST\.?)\s*(.*?)\s*(?:[-–—]\s*([A-Z0-9 '.]+))?\s*$", re.I)


def _title(s):
    return " ".join(w[:1].upper() + w[1:].lower() for w in str(s or "").split())


def parse_script(text, kind=None):
    if text is None:
        raise ValueError("empty script")
    if len(text.encode("utf-8", "ignore")) > MAX_BYTES:
        raise ValueError("script is larger than 2 MB")
    kind = (kind or "").lower().lstrip(".")
    if not kind:
        kind = "fdx" if text.lstrip().startswith("<") and "<FinalDraft" in text[:2000] else "fountain"
    if kind == "fdx":
        if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
            raise ValueError("FDX files with DOCTYPE or ENTITY declarations are not accepted")
        p = FdxParser()
        return p.parse(text), "fdx"
    p = FountainParser()
    p.add_text(text)
    return p.script, "fountain"


def split_heading(h):
    m = _SLUG.match(h.strip())
    if not m:
        return "", _title(h), ""
    return m.group(1).upper().rstrip(".") + ".", _title(m.group(2)), (m.group(3) or "").strip().upper()


def script_to_outline(text, kind=None, start_id=1):
    script, kind = parse_script(text, kind)
    title = ""
    for t in getattr(script, "titleEntries", []) or []:
        if getattr(t, "key", "").lower() == "title":
            title = t.text
    scenes, beats, cur, speaker = [], [], None, None
    sid = int(start_id or 1)

    def new_scene(heading):
        nonlocal sid
        ie, place, tod = split_heading(heading)
        sc = {"id": sid, "slug": heading.strip().upper(), "title": place or heading.strip(), "idea": "", "target_s": None,
              "needs": {"cast": [], "location": O.make_placeholder(place) if place else ""}, "blocking": {}, "look_at": "",
              "_words": 0, "_action": [], "_dialogue": [], "time_of_day": tod, "int_ext": ie}
        sid += 1
        scenes.append(sc)
        return sc

    for el in script.elements:
        t = el.type
        if t == ElementType.HEADING:
            cur = new_scene(el.text)
            speaker = None
        elif t == ElementType.ACTION:
            if cur is None:
                cur = new_scene("SCENE")
            txt = re.sub(r"\s+", " ", el.text).strip()
            if txt:
                cur["_action"].append(txt)
                cur["_words"] += len(txt.split()) * 0.5  # action reads faster than dialogue plays
        elif t == ElementType.CHARACTER:
            if cur is None:
                cur = new_scene("SCENE")
            speaker = _title(getattr(el, "name", "") or el.text)
            ref = O.make_placeholder(speaker)
            if ref and ref not in cur["needs"]["cast"]:
                cur["needs"]["cast"].append(ref)
        elif t == ElementType.DIALOGUE and cur is not None:
            line = re.sub(r"\s+", " ", el.text).strip()
            if line:
                cur["_dialogue"].append({"speaker": O.make_placeholder(speaker) if speaker else "", "line": line})
                cur["_words"] += len(line.split())
    for sc in scenes:
        sc["idea"] = (sc["_action"][0] if sc["_action"] else (sc["title"] or sc["slug"]))[:240]
        sc["target_s"] = max(5.0, round(sc["_words"] / WPS, 1))
        for i, a in enumerate(sc["_action"][:6]):
            beats.append({"id": f"b{len(beats) + 1}", "text": a[:240], "scene": sc["id"], "kind": "action"})
        for d in sc["_dialogue"]:
            beats.append({"id": f"b{len(beats) + 1}", "text": d["line"][:240], "scene": sc["id"], "kind": "dialogue",
                          "speaker": d["speaker"], "line": d["line"]})
        sc["dialogue"] = sc["_dialogue"]
        for k in ("_words", "_action", "_dialogue"):
            sc.pop(k, None)
    cast = []
    for sc in scenes:
        for r in sc["needs"]["cast"]:
            if r not in cast:
                cast.append(r)
    locs = []
    for sc in scenes:
        r = sc["needs"]["location"]
        if r and r not in locs:
            locs.append(r)
    return {"title": title, "kind": kind, "scenes": scenes, "beats": beats, "cast_needed": cast, "locations_needed": locs,
            "total_s": round(sum(sc["target_s"] for sc in scenes), 1)}
