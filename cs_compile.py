"""v2 milestone 2: reference slots and the deterministic prompt compiler for MiniMax H3 reference mode.

Same clip + same assets -> the same text, every time. The canonical text names images "Image N" (golden-tested against
the 28 compiled prompts of tests/fixtures/ep01_v3.episode.json); the LOCAL H3 node (MiniMaxH3ReferenceToVideo) names
them <Picture N>, so the local back end sends to_picture_tags(text). Ported from reference_prompt_compiler_sample.py.

A catalog is {asset_id: {"kind": location|character|prop|continuity|style, "name", ...}}; from_package() and
from_library() build it from a director package or from the Studio's library.
"""
import re

MAX_CHARS, BUDGET, MAX_IMAGES = 7000, 5, 9
MIN_S, MAX_S = 4, 15
KIND_OF_ROLE = {"location": "location", "character": "character", "prop": "prop", "continuity": "continuity", "style": "style"}
CLOSE_SIZES = {"ECU", "CU", "MCU", "INSERT"}
WIDE_SIZES = {"EWS", "WS", "MWS", "VWS", "ELS", "LS"}


def _cap(s):
    s = str(s or "").strip()
    return s[:1].upper() + s[1:]


# ---------------------------------------------------------------- catalogs
def from_package(pkg):
    A, cat = pkg["assets"], {}
    for k, p in (A.get("plates") or {}).items():
        cat[k] = {"kind": "location", "name": p["name"], "location": p.get("location"), "light": p.get("light"), "files": {"full": p.get("file")}}
    for k, c in (A.get("characters") or {}).items():
        cat[k] = {"kind": "character", "name": c["name"], "descriptions": dict(c.get("descriptions") or {}), "files": dict(c.get("files") or {})}
    for k, p in (A.get("props") or {}).items():
        cat[k] = {"kind": "prop", "name": p["name"], "description": p.get("description", ""), "files": {"full": p.get("file")}}
    return cat


def from_library(library):
    """Studio library -> catalog, using each asset's APPROVED version only (no approved version = not in the catalog)."""
    kind = {"plate": "location", "character": "character", "object": "prop", "continuity": "continuity", "style": "style"}
    cat = {}
    for k, a in (library.get("assets") or {}).items():
        if a.get("type") not in kind:
            continue
        v = next((x for x in a.get("versions") or [] if x.get("version") == a.get("approved_version") and x.get("status") == "approved"), None)
        e = {"kind": kind[a["type"]], "name": a.get("name") or k, "location": a.get("location"), "light": a.get("light"),
             "descriptions": dict(a.get("descriptions") or {}), "description": a.get("description", ""), "approved": bool(v),
             "version": v and v["version"], "files": {"full": v and v.get("file"), "face": v and v.get("face")}}
        cat[k] = e
    return cat


def context(style_line="", locations=None, lights=None, negative_rules=""):
    return {"style_line": style_line or "", "locations": dict(locations or {}), "lights": dict(lights or {}), "negative_rules": negative_rules or ""}


# ---------------------------------------------------------------- slots
def framing_of_size(size):
    s = str(size or "").upper()
    if s in CLOSE_SIZES:
        return "CLOSE"
    if s in WIDE_SIZES:
        return "WIDE"
    return "FULL"


def default_slots(plates, objects, characters, continuity=None, style=None, character_framings=None, catalog=None):
    """The v2 order: place(s) first, then objects, then characters, then the continuity frame, then style.
    A character seen only in close shots uses its face file when one exists (file 'face'), else the full sheet."""
    refs, seen = [], set()

    def add(aid, role, file="full"):
        if aid and aid not in seen:
            seen.add(aid)
            refs.append({"slot": len(refs) + 1, "asset": aid, "role": role, "file": file})
    for a in plates or []:
        add(a, "location")
    for a in objects or []:
        add(a, "prop")
    for a in characters or []:
        fs = set((character_framings or {}).get(a) or [])
        face = ((catalog or {}).get(a) or {}).get("files", {}).get("face")
        add(a, "character", "face" if fs and fs <= {"CLOSE"} and face else "full")
    add(continuity, "continuity")
    add(style, "style")
    return refs


def renumber(refs):
    """After a drag and drop: slots follow the list order, so the image numbers in the text always match."""
    return [dict(r, slot=i + 1) for i, r in enumerate(refs)]


# ---------------------------------------------------------------- compiler
def compile_prompt(ctx, catalog, clip):
    refs = sorted(clip["references"], key=lambda r: r["slot"])
    L = ["Task: reference generation. Vertical 9:16.", "", "REFERENCES"]
    for r in refs:
        n, a = r["slot"], catalog[r["asset"]]
        role = r["role"]
        if role == "location":
            L.append(f"Image {n} = LOCATION ({a['name']}). Reproduce its layout, materials, light and colour. It contains no people; "
                     f"add only the characters listed here. Layout: {ctx['locations'][a['location']]}.")
        elif role == "character":
            fs = (clip.get("character_framings") or {}).get(r["asset"]) or ["FULL"]
            d = {k: v for k, v in (a.get("descriptions") or {}).items() if v}
            pick = lambda f: d.get(f) or d.get("FULL") or ""  # a framing without its own sentence uses the FULL one
            desc = " ".join(f"{pick(f)}." if len(fs) == 1 else f"In {f.lower()} shots: {pick(f)}." for f in fs)
            L.append(f"Image {n} = {a['name'].upper()}. Keep the identity, face, {'fur' if 'fur' in desc else 'hair'} and costume exactly. "
                     f"Ignore the plain background and flat lighting of Image {n}; light the character from the location image. "
                     f"{_cap(a['name'])}: {desc}")
        elif role == "prop":
            L.append(f"Image {n} = PROP ({a['name']}). Keep its shape, material and size. {_cap(a.get('description'))}.")
        elif role == "continuity":
            L.append(f"Image {n} = CONTINUITY (last frame of the previous clip). Continue from this moment: same positions, light and "
                     f"costume state. Do not show it as a still frame.")
        elif role == "style":
            L.append(f"Image {n} = STYLE REFERENCE. Use only its look: palette, line and texture. Do not copy its content.")
        else:
            raise ValueError(f"unknown role {role}")
    light = ctx["lights"][clip["light"]] if clip.get("light") in ctx["lights"] else str(clip.get("light_text") or "")
    if clip.get("light_change"):
        light = (light + " " + _cap(clip["light_change"]).rstrip(".") + ".").strip()
    L += ["", "STYLE", ctx["style_line"], "", "LIGHT", light]
    if clip.get("ambience"):
        L += ["", "AMBIENCE", _cap(clip["ambience"]).rstrip(".") + "."]
    L += ["", "SHOTS"]
    plates = [r for r in refs if r["role"] == "location"]
    slot_of = {r["asset"]: r["slot"] for r in refs}
    shots = clip["shots"]
    for i, s in enumerate(shots):
        cam = "locked-off camera" if str(s["camera"]).startswith("static") else str(s["camera"]).strip().rstrip(".")
        where = f" In the location of Image {slot_of[s['plate']]}." if len(plates) > 1 else ""
        L.append(f"[Shot {i + 1}] {s['start']}–{s['end']} s. {s['framing']}, {cam}.{where} {_cap(s['action']).rstrip('.')}.")
        if i < len(shots) - 1:
            L.append("[Hard cut]")
    L += ["", "SOUND", _cap(clip.get("sfx") or "ambient sound of the place") + ". No speech, no music.", "", "RULES", ctx["negative_rules"]]
    return "\n".join(L)


def studio_clip(scene, shot, library, plate_id=None):
    """A Studio shot inside a v2 scene -> a compiler clip. Cuts come from shot['cuts'] when set, else one cut = the shot."""
    cuts = shot.get("cuts") or [{"start": 0, "end": int(round(float(shot.get("length_s", 5)))), "size": shot.get("size"),
                                 "framing": shot.get("framing") or shot.get("size") or "medium shot",
                                 "camera": shot.get("camera_move") or shot.get("move") or "static", "action": shot.get("action") or ""}]
    refs = list(shot.get("references") or scene.get("references") or [])  # a clip from a director package carries its own
    plates = [r["asset"] for r in refs if r["role"] == "location"]
    fr = {}
    if shot.get("character_framings"):
        fr = {k: list(v) for k, v in shot["character_framings"].items()}
    for c in ([] if fr else scene.get("characters") or []):
        aid = c.get("asset") if isinstance(c, dict) else c
        fs = []
        for cut in cuts:
            f = cut.get("character_framing") or framing_of_size(cut.get("size"))
            if f not in fs:
                fs.append(f)
        fr[aid] = fs
    pf = scene.get("prompt_fields") or {}
    shots = [dict(cut, plate=cut.get("plate") or plate_id or (plates[0] if plates else None)) for cut in cuts]
    return {"id": shot["id"], "mode": shot.get("mode") or "reference", "duration": int(round(float(shot.get("length_s", 5)))),
            "light": shot.get("light_key") or scene.get("light"), "light_change": pf.get("lighting_change", ""), "light_text": pf.get("lighting", ""),
            "ambience": pf.get("ambience", ""),
            "sfx": shot.get("sfx_text") or pf.get("sfx") or ", ".join(x.get("prompt", "") for x in shot.get("sfx") or [] if isinstance(x, dict) and x.get("prompt")),
            "references": refs, "character_framings": fr, "shots": shots}


def to_picture_tags(text):
    """Canonical 'Image N' -> the local H3 node's '<Picture N>'."""
    return re.sub(r"\bImage (\d+)\b", r"<Picture \1>", text)


def validate(text, clip, catalog, first_frame=None, last_frame=None):
    """[{level: block|warn, text}] for one compiled clip. A block stops the run."""
    out = []
    refs = clip.get("references") or []
    slots = [r["slot"] for r in refs]
    named_eq = [int(x) for x in re.findall(r"Image (\d+) =", text)]
    mentioned = {int(x) for x in re.findall(r"Image (\d+)\b", text)}
    if sorted(slots) != list(range(1, len(slots) + 1)):
        out.append({"level": "block", "text": f"slots must be 1..{len(slots)} with no gaps (are {sorted(slots)})"})
    for n in slots:
        if named_eq.count(n) != 1:
            out.append({"level": "block", "text": f"Image {n} is attached but has {named_eq.count(n)} 'Image {n} =' lines (needs exactly one)"})
    for n in sorted(mentioned - set(slots)):
        out.append({"level": "block", "text": f"the text names Image {n} but no image {n} is attached"})
    for r in refs:
        a = catalog.get(r["asset"])
        if not a:
            out.append({"level": "block", "text": f"{r['asset']} is not in the library"})
        elif a.get("approved") is False:
            out.append({"level": "block", "text": f"{r['asset']} has no approved image"})
    for cid in (clip.get("character_framings") or {}):
        if cid not in {r["asset"] for r in refs}:
            out.append({"level": "block", "text": f"{cid} appears in the shots but has no reference image"})
        elif not any((catalog.get(cid) or {}).get("descriptions", {}).values()):
            out.append({"level": "block", "text": f"{cid} has no description sentence: write at least the FULL one"})
        else:
            d = catalog[cid]["descriptions"]
            for f in clip["character_framings"][cid]:
                if not d.get(f):
                    out.append({"level": "warn", "text": f"{cid} has no {f} sentence; the FULL one is used"})
    if len(refs) > MAX_IMAGES:
        out.append({"level": "block", "text": f"{len(refs)} images: the limit is {MAX_IMAGES}"})
    elif len(refs) > BUDGET:
        out.append({"level": "warn", "text": f"{len(refs)} images: above the budget of {BUDGET} (costs more on the API route)"})
    if len(text) > MAX_CHARS:
        out.append({"level": "block", "text": f"prompt is {len(text)} characters: the limit is {MAX_CHARS}"})
    d = clip.get("duration")
    if d is not None and not (MIN_S <= float(d) <= MAX_S and float(d) == int(float(d))):
        out.append({"level": "block", "text": f"clip is {d} s: H3 needs whole seconds from {MIN_S} to {MAX_S}"})
    if refs and (first_frame or last_frame):
        out.append({"level": "block", "text": "a reference clip may not also send a first or last frame (one mode per request)"})
    return out
