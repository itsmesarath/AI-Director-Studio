"""Style profiles for the Prompter: one look per shot (Anime-Realistic, Realistic, Painting, ...).

Where they come from:
  - the Studio's own (ads/styles_builtin/*.json): Anime-Realistic, Quiet Hours anime and the library of other looks
    (docs/styles/STYLE_LIBRARY.md), each with its lighting variants;
  - the filmmaker's profile folder (C:\\AI\\h3_promptor_profile, or ADS_H3_PROFILES): profiles_index.json names the profiles;
    the general-purpose ones are loaded from profiles/<slug>/. The series-specific ones are left out, because a
    style here never brings characters or places with it. system_base_addon.txt is the guidance every style shares.
  - yours (a JSON file in the Studio's user folder): styles you add or duplicate, and your edits to the others.
    The built-in files are never written to.
Pure: files only, no ComfyUI.
"""
import datetime as _dt
import json
import os
import re

DEFAULT_FOLDER = r"C:\AI\h3_promptor_profile"
# the Studio's own first (2D anime, then Indian painting, then 3D and handmade, then drawn and printed), then the folder's
STUDIO = ("anime_realistic", "quiet_hours", "cozy", "cozy_realistic", "hand_painted_anime", "cel_anime_90s", "modern_tv_anime", "luminous_sky_anime",
          "indian_painted_epic", "indian_miniature", "stylised_3d", "sunlit_tidelands", "clay_stop_motion", "paper_cut_out", "watercolour_storybook",
          "ink_wash", "comic_book", "flat_vector_cartoon")
ORDER = STUDIO + ("realistic", "painting", "drawing", "pencil_drawing", "black_and_white_pencil_drawing")
TEXTS = ("style_addon", "scene_direction", "still_image_preamble")
LOOK_MAX = 900  # project.WORDS_MAX: the film's look words
TEXT_MAX = 8000
DRAWN = ("painting", "drawing", "pencil_drawing", "black_and_white_pencil_drawing")  # drawn or painted media: depth is said in the medium's terms, without lens numbers
PHOTO = ("anime_realistic", "realistic")
# The sentence a style opens the first shot with (the skill: "open Shot 1 with the medium line"). The app writes it, so the
# medium is always stated, and stated the same way in every clip. Keyed by slug for the styles read from the folder.
MEDIUM = {"realistic": "Live-action and photoreal, with natural colour, filmic highlight roll-off and subtle film grain.",
          "painting": "A living painting in oil, with visible brushwork, luminous mixed colour and canvas grain.",
          "drawing": "A clean ink-and-colour illustration on off-white paper, with confident contour lines and flat colour fills.",
          "pencil_drawing": "A coloured-pencil drawing on warm off-white paper, with visible hatching and paper tooth.",
          "black_and_white_pencil_drawing": "A graphite-only pencil drawing on off-white paper, in a full monochrome range of greys, with visible hatching."}
# The film's look words for a style whose file has none (film_look): the drawing alone, with no person and no hour in it.
LOOK = {"anime_realistic": "Flat 2D anime cel drawing with clean thin line art, flat colour fills and two-tone cel shading with a hard edge, "
                           "beside vibrant, near-photoreal painting with rich saturated colour and crisp natural detail."}
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "styles_builtin")


def folder():
    return os.environ.get("ADS_H3_PROFILES") or DEFAULT_FOLDER


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "_", str(name or "").lower().replace("&", " and ")).strip("_")
    return s[:48]


def _style(slug, name, description="", source="yours", **texts):
    st = {"slug": slug, "name": name, "description": description, "source": source, "edited": False, "variants": []}
    for k in TEXTS:
        st[k] = str(texts.get(k) or "").strip()
    st["medium_line"] = " ".join(str(texts.get("medium_line") or MEDIUM.get(slug, "")).split())
    st["look"] = " ".join(str(texts.get("look") or LOOK.get(slug, "")).split())  # the film's look words, written for every picture (film_look)
    if texts.get("drawn") is not None:
        st["drawn"] = bool(texts["drawn"])
    elif slug in DRAWN or slug in PHOTO:
        st["drawn"] = slug in DRAWN
    else:  # a style of your own: photographic when its look speaks of lenses or live action
        st["drawn"] = not re.search(r"\blens|photoreal|live-action|photograph", st["style_addon"], re.I)
    st["variants"] = [{"key": slugify(v.get("key") or v.get("name")), "name": str(v.get("name") or v.get("key")),
                       "style_addon": str(v.get("style_addon") or "").strip(), "still_image_preamble": str(v.get("still_image_preamble") or "").strip()}
                      for v in texts.get("variants") or []]
    return st


def shared(root=None):
    """The guidance every style shares, from the profile folder. -> {guidance, vision, ok, why}"""
    root = root or folder()
    out = {"guidance": "", "vision": {}, "ok": False, "why": ""}
    try:
        with open(os.path.join(root, "profiles_index.json"), encoding="utf-8") as f:
            g = json.load(f).get("global") or {}
        out["guidance"] = _read(os.path.join(root, g.get("system_base_addon") or "system_base_addon.txt"))
        try:
            with open(os.path.join(root, g.get("vision_prompts_additions") or "vision_prompts_additions.json"), encoding="utf-8") as f:
                out["vision"] = json.load(f)
        except (OSError, ValueError):
            pass
        out["ok"] = True
    except (OSError, ValueError) as e:
        out["why"] = f"The style folder {root} could not be read ({type(e).__name__}). The Studio's own styles and yours still work."
    return out


def builtin(root=None):
    """{slug: style}: the Studio's own, then the general-purpose profiles of the folder. Problems are returned, not raised."""
    root = root or folder()
    out, problems = {}, []
    for fn in sorted(os.listdir(HERE)) if os.path.isdir(HERE) else []:
        if fn.endswith(".json"):
            with open(os.path.join(HERE, fn), encoding="utf-8") as f:
                d = json.load(f)
            out[d["slug"]] = _style(d["slug"], d["name"], d.get("description", ""), "studio", **{k: d.get(k) for k in TEXTS + ("variants", "medium_line", "drawn", "look")})
    try:
        with open(os.path.join(root, "profiles_index.json"), encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError) as e:
        return out, [f"The style folder {root} could not be read ({type(e).__name__})."]
    for pr in index.get("profiles") or []:
        if not pr.get("general_purpose"):
            continue  # a series look carries its own places and characters: not a general style
        slug = slugify(pr.get("slug"))
        try:
            files = pr.get("files") or {}
            texts = {k: _read(os.path.join(root, files.get(k) or os.path.join("profiles", slug, k + ".txt"))) for k in TEXTS}
        except OSError as e:
            problems.append(f"{pr.get('name') or slug}: a file is missing ({os.path.basename(str(e.filename or ''))}).")
            continue
        out[slug] = _style(slug, pr.get("name") or slug, pr.get("description", ""), "folder", **texts)
        out[slug]["vision_keys"] = pr.get("vision_prompt_keys") or {}
    return out, problems


def _user(user_path):
    try:
        with open(user_path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def load(user_path=None, root=None):
    """-> {styles: [in dropdown order], shared, folder, problems}. Your saved styles sit on top of the built-in ones."""
    base, problems = builtin(root)
    mine = _user(user_path) if user_path else {}
    styles = dict(base)
    for slug, d in mine.items():
        st = _style(slug, d.get("name") or slug, d.get("description", ""), base[slug]["source"] if slug in base else "yours", **{k: d.get(k) for k in TEXTS + ("variants", "medium_line", "drawn")},
                    look=d.get("look") or (base[slug].get("look") if slug in base else ""))
        st["edited"] = slug in base
        st["based_on"] = d.get("based_on")
        st["saved"] = d.get("saved")
        styles[slug] = st
    order = [s for s in ORDER if s in styles] + sorted((s for s in styles if s not in ORDER), key=lambda s: styles[s]["name"].lower())
    for st in styles.values():
        st["film_look"] = film_look(st)
    return {"styles": [styles[s] for s in order], "shared": shared(root), "folder": root or folder(), "problems": problems}


def find(lib, slug):
    st = next((s for s in lib["styles"] if s["slug"] == slug), None)
    if not st:
        raise KeyError(f"there is no style called {slug}")
    return st


def variant_of(style, key):
    vs = style.get("variants") or []
    return next((v for v in vs if v["key"] == key), vs[0] if vs else None)


def prompt_text(style, variant, which):
    """Without an explicit lighting choice the scene controls weather and light."""
    return text(style, variant, which) if variant else style.get(which) or ""


def text(style, variant, which):
    """A style's wording for video (style_addon) or stills (still_image_preamble), with the chosen lighting variant."""
    v = variant_of(style, variant)
    parts = [style.get(which) or "", (v or {}).get(which) or ""]
    return "\n\n".join(x for x in parts if x)


# Sentences of a still's wording that are about one picture, not about the drawing: they stay out of the film's look.
# Also the folder's notes to the writer ("Phrase positively.", "Describe value, ...", "Eye-level unless ...") and its
# template headings ("SUBJECT / SETTING (edit this):"): they are not words for a picture.
_NOT_LOOK = re.compile(r"^(a still in|a place with nobody|a character alone|lighting:|phrase |describe |eye-level)|\(edit this\)|:$", re.I)
_RATIO = re.compile(r"\b\d+\s*:\s*\d+\b")  # a frame shape (16:9): the film's own aspect is the app's


def _not_for_look(sent):
    """Why a sentence cannot be part of the film's look words: it asks for people, it is a ban list (prompts carry
    none), it names a frame shape, or it names one scene's light, palette, lens or frame (a picture on plain grey keeps
    the whole look)."""
    from . import compile as CP
    from . import lint as LN
    return bool(LN.people_in_look(sent) or CP.BAN.search(sent) or _RATIO.search(sent) or LN.SCENE_WORDS.search(sent))


def film_look(style):
    """The film's look words for a style: one passage on the medium alone, said in every picture and clip. A built-in
    style has them written (`look`: the drawing, with no person and no hour in it, so a picture of an empty place gets no
    one and a picture on plain grey keeps all of it). Otherwise the medium line, then the still wording's sentences on the
    look, leaving out the ones about one kind of picture and any that speak of a person; held to LOOK_MAX by whole sentences."""
    if style.get("look"):
        return style["look"][:LOOK_MAX]
    medium = style.get("medium_line") or ""
    out = "" if _not_for_look(medium) else medium  # a medium line that names people (or bans, or a frame) is left out too
    for sent in re.split(r"(?<=[.!?])\s+", " ".join(str(style.get("still_image_preamble") or "").split())):
        if not sent or _NOT_LOOK.search(sent) or _not_for_look(sent) or sent in out:
            continue
        if len(out) + 1 + len(sent) > LOOK_MAX:
            break
        out = (out + " " + sent).strip()
    return out


CHANGED_LOOK = ("Pictures, stills and clips made before keep the look they were made in; they are not marked for redoing. "
                "Make again the ones you want in the new look.")


def choose_for_film(p, lib, slug, variant=""):
    """Story > Look and places > Choose a style. The film's look words become the style's (film_look), and the film keeps
    which style and lighting were chosen: settings.style, settings.style_variant, and settings.style_medium (its medium
    line, which Plan with AI is told). The Prompter opens on it (settings.prompter.style). Words only: nothing is made.
    An empty slug forgets the choice and leaves the look words as they are. -> {style, variant, look, note}"""
    st = p.setdefault("settings", {})
    if not slug:
        was = st.get("style")
        for k in ("style", "style_variant", "style_medium"):
            st.pop(k, None)
        pm = st.get("prompter") or {}
        if was and (pm.get("style") or {}).get("slug") == was:  # the Prompter followed this choice: it forgets it too
            pm.pop("style", None)
        return {"style": "", "variant": "", "look": (p.get("text") or {}).get("style") or "", "note": ""}
    style = find(lib, slug)
    v = variant_of(style, variant) if variant else None
    words = film_look(style)
    t = p.setdefault("text", {})
    before = " ".join(str(t.get("style") or "").split())
    t["style"] = words
    st["style"], st["style_variant"], st["style_medium"] = style["slug"], (v or {}).get("key", ""), style.get("medium_line") or ""
    st.setdefault("prompter", {})["style"] = {"slug": style["slug"], "variant": (v or {}).get("key", "")}
    return {"style": style["slug"], "variant": (v or {}).get("key", ""), "look": words, "note": CHANGED_LOOK if before and before != words else ""}


def look_note(before, after):
    """The note after Save when the film's look words changed (they are compared as saved, before and after the whole
    request: a choice of lighting alone, or the same words sent again, says nothing)."""
    b, a = " ".join(str(before or "").split()), " ".join(str(after or "").split())
    return CHANGED_LOOK if b and b != a else ""


def save_words(p, lib, b):
    """Story > Look and places > Save: the choice of style first (`look_style`, a slug or "" to forget it), then the
    words sent, so your edits win. The note is worked out last, from the look as it was and as it is saved."""
    from . import project as PR
    before = (p.get("text") or {}).get("style") or ""
    chose = choose_for_film(p, lib, b.get("look_style") or "", b.get("look_variant") or "") if "look_style" in b else None
    text = PR.set_words(p, b.get("style"), b.get("places"), b.get("lights"))
    if chose:
        chose["note"] = look_note(before, (p.get("text") or {}).get("style"))
    return {"text": text, **({"chose": chose} if chose else {})}


def save(user_path, fields, slug=None, based_on=None, root=None):
    """Add a style (no slug), duplicate one (based_on), or save an edit (slug). Written to your file only. -> the style"""
    lib = load(user_path, root)
    have = {s["slug"]: s for s in lib["styles"]}
    src = have.get(based_on or slug or "")
    name = " ".join(str((fields or {}).get("name") or (f"{src['name']} copy" if based_on and src else src["name"] if src else "")).split())
    if not name:
        raise ValueError("give the style a name")
    if len(name) > 60:
        raise ValueError("keep the name under 60 characters")
    if not slug:
        stem, slug, n = slugify(name) or "style", None, 1
        while slug is None or slug in have:
            slug, n = (stem if n == 1 else f"{stem}_{n}"), n + 1
    rec = {"name": name, "description": " ".join(str((fields or {}).get("description", (src or {}).get("description", ""))).split()),
           "based_on": based_on or (src or {}).get("based_on"), "saved": _dt.datetime.now().isoformat(timespec="seconds")}
    for k in TEXTS:
        rec[k] = str((fields or {}).get(k, (src or {}).get(k, ""))).strip()
        if len(rec[k]) > TEXT_MAX:
            raise ValueError(f"{k.replace('_', ' ')} is {len(rec[k])} characters; keep it under {TEXT_MAX}")
    if not rec["style_addon"]:
        raise ValueError("a style needs its look written down (the first box)")
    rec["variants"] = (fields or {}).get("variants", (src or {}).get("variants", []))
    rec["medium_line"] = " ".join(str((fields or {}).get("medium_line", (src or {}).get("medium_line", ""))).split())[:300]
    rec["look"] = " ".join(str((fields or {}).get("look", (src or {}).get("look", ""))).split())[:LOOK_MAX]  # a duplicate keeps its source's look words
    if (fields or {}).get("drawn") is not None or (src or {}).get("drawn") is not None:
        rec["drawn"] = bool((fields or {}).get("drawn", (src or {}).get("drawn")))
    mine = _user(user_path)
    mine[slug] = rec
    os.makedirs(os.path.dirname(user_path), exist_ok=True)
    tmp = user_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(mine, f, ensure_ascii=False, indent=1)
    os.replace(tmp, user_path)
    return find(load(user_path, root), slug)


def reset(user_path, slug, root=None):
    """Take your edit of a built-in style away, so the built-in wording is used again. Your own styles are not touched here."""
    base, _ = builtin(root)
    mine = _user(user_path)
    if slug not in base:
        raise ValueError("only a built-in style can go back to its built-in wording")
    if slug in mine:
        del mine[slug]
        with open(user_path, "w", encoding="utf-8") as f:
            json.dump(mine, f, ensure_ascii=False, indent=1)
    return find(load(user_path, root), slug)
