"""Links between library pictures, stills and clips: what state each is in, why, and what to do next.

Every still and every take records what it was made from (`inputs`). Comparing that record with the project as it is
now tells us, without guessing, whether something still stands or needs redoing, and gives the reason in plain words.
States: missing, draft, approved, needs_redoing. Pure: reads the project dict only.
"""
from . import cut as CUT
from . import project as PR

JOIN_WORDS = {"cut": "cut", "motion": "carry motion", "motion_sound": "carry motion and sound"}


def _approved_version(versions, n):
    for v in versions:
        if v["n"] == n and v.get("file"):
            return v
    return None


def approved_sha(p, item_id):
    it = p["library"].get(item_id)
    v = _approved_version(it["versions"], it.get("approved")) if it else None
    return v["sha256"] if v else None


def _name(p, item_id):
    """The item's name; when two items share a name (Kesari in the storm, Kesari at dawn), the part of the id that tells them apart is added."""
    it = p["library"].get(item_id)
    if not it:  # an item in the bin (trash.py) is still said by its name
        b = p.get("binned")
        nm = b.get("names") if isinstance(b, dict) else None
        return nm[item_id] if isinstance(nm, dict) and isinstance(nm.get(item_id), str) else item_id
    name = it["name"]
    if it.get("turnaround") and it.get("base") in p["library"]:  # its id keeps the first name ("turnaround sheet")
        return f"{_name(p, it['base'])} ({SHEET_WORDS})"
    if sum(1 for o in p["library"].values() if o["name"].lower() == name.lower() and o["kind"] == it["kind"]) < 2:  # a person and their voice card share a name on purpose
        return name
    words = [w for w in item_id.split("_")[1:] if w.lower() not in name.lower().split()]
    if not words and PR.followers(p, item_id):  # the base of a folder is the plain name; its followers carry the labels
        return name
    return f"{name} ({' '.join(words).lower()})" if words else f"{name} ({item_id})"


# ---------------------------------------------------------------- three-view sheets
# A person's or a thing's three views on one sheet (recipes "turnaround", the key it was first built under): drawn from its
# design's picture, for clips made from reference pictures. The film setting settings.sheets ("Make a three-view sheet for
# every person and thing") is on unless the owner turns it off: Make all lists each sheet after its design, and the Next
# list points to it. With it off, a sheet is made by its own press only.
SHEET_WORDS = "three-view sheet"


def sheets_on(p):
    """The film setting "Make a three-view sheet for every person and thing" (settings.sheets): on unless set to False."""
    return ((p or {}).get("settings") or {}).get("sheets") is not False


def sheet_item(p, base_id):
    """The three-view sheet in this person's or thing's folder, or None (recipes.sheet_of, read here without recipes)."""
    return next((it for it in p["library"].values() if it.get("base") == base_id and it.get("turnaround")), None)


def _drawn_from(v, base_id):
    """The sha256 of the base's picture a sheet's version was drawn from."""
    return ((v.get("inputs") or {}).get("items") or {}).get(base_id) if v else None


def sheet_stands(p, base_id):
    """The base's approved sheet, when it was drawn from the base's approved picture: what a clip from reference pictures
    uses in place of that picture (ref_items). None otherwise."""
    sh = sheet_item(p, base_id)
    if not sh or not approved_sha(p, base_id):
        return None
    v = _approved_version(sh["versions"], sh.get("approved"))
    return sh if v and _drawn_from(v, base_id) == approved_sha(p, base_id) else None


def _sheet_reason(p, sh, v, waiting=False):
    """Why a sheet drawn from another picture of its person or thing no longer stands. `waiting`: a draft drawn from the
    approved picture is in the folder, so the next thing is to choose it, not to make another."""
    b = sh["base"]
    n = (v.get("parent") or {}).get("n")
    drawn = f"version {n} of {_name(p, b)}'s picture" if n else f"another picture of {_name(p, b)}"
    then = "choose the draft drawn from it" if waiting else "make the sheet again from it"
    return f"this sheet was drawn from {drawn}, and {_name(p, b)}'s approved picture is another one now: {then}"


def _sheet_waiting(p, sh):
    """Whether the sheet's folder has a draft drawn from its person's or thing's approved picture."""
    sha = approved_sha(p, sh["base"])
    return bool(sha) and any(v.get("file") and _drawn_from(v, sh["base"]) == sha for v in sh["versions"])


def sheet_wanted(p, base_id):
    """Whether the film setting asks for this person's or thing's sheet: a person or thing of its own (not a version in a
    folder), not a group (recipes.sheet_group: a sheet of one figure would make one person of a swarm; its own press
    still works), whose approved picture stands (a picture that needs redoing comes first)."""
    b = p["library"][base_id]
    if b["kind"] not in ("person", "object") or b.get("base") or not approved_sha(p, base_id):
        return False
    from . import recipes as RC  # here, not at the top: recipes builds on this module
    if RC.sheet_group(p, b):
        return False
    return item_state(p, base_id)["state"] == "approved"


def sheet_entry(p, base_id):
    """What the Next list says of a person's or thing's three-view sheet, or None when nothing is to be done: the base has
    no approved picture (its design comes first), or its approved sheet was drawn from that picture. Points only."""
    sha = approved_sha(p, base_id)
    if not sheet_wanted(p, base_id):
        return None
    sh = sheet_item(p, base_id)
    made = [v for v in (sh or {}).get("versions") or [] if v.get("file")]
    nm = _name(p, base_id)
    if p["library"][base_id].get("kind") == "object":  # "Make the red paper kite's sheet", not "Make Red paper kite's"
        first = nm.split()[0] if nm.split() else ""
        people = {w for it in p["library"].values() if it.get("kind") == "person" for w in str(it.get("name") or "").split()}
        if first.lower() not in ("the", "a", "an") and first.rstrip("'s").rstrip("’s") not in people and not first.endswith(("'s", "’s")):
            nm = "the " + nm[:1].lower() + nm[1:]
    e = {"kind": "library", "id": base_id, "action": "sheet", "label": f"Make {nm}'s three-view sheet", "ready": True, "blocked_by": [], "reasons": [], "sheet": True}
    if not made:
        return e
    v = _approved_version(sh["versions"], sh.get("approved"))
    if v and _drawn_from(v, base_id) == sha:
        return None
    if any(_drawn_from(x, base_id) == sha for x in made):  # a draft drawn from the approved picture: it waits for a choice
        return dict(e, id=sh["id"], action="choose", label=f"Choose {nm}'s three-view sheet", reasons=[_sheet_reason(p, sh, v, waiting=True)] if v else [])
    if v:
        return dict(e, label=f"Make {nm}'s three-view sheet again", reasons=[_sheet_reason(p, sh, v)])
    return dict(e, label=f"Make {nm}'s three-view sheet again", reasons=[f"its drafts were drawn from another picture of {nm}"])


# ---------------------------------------------------------------- library
def item_state(p, item_id):
    it = p["library"][item_id]
    if it["kind"] == "voice":  # a voice card is words: it is done when the voice is described
        return {"state": "approved" if str(it.get("description") or "").strip() else "missing"}
    if approved_sha(p, item_id):
        # a follower's picture is made from its base's: when the base has a newer approved picture, this one is out of date
        b = it.get("base")
        v = _approved_version(it["versions"], it.get("approved"))
        was = ((v.get("inputs") or {}).get("items") or {}).get(b) if b else None
        if was and approved_sha(p, b) and was != approved_sha(p, b):
            if it.get("turnaround"):  # a three-view sheet, drawn perhaps from a draft Make all had just made
                return {"state": "needs_redoing", "reasons": [_sheet_reason(p, it, v, waiting=_sheet_waiting(p, it))]}
            return {"state": "needs_redoing", "reasons": [f"{_name(p, b)}'s picture changed since this one was made from it"]}
        # a picture made from references (the place, a person in it): out of date when any of them has a newer approved picture
        if (v.get("provenance") or {}).get("recipe") == "set_look":
            parent = v["provenance"].get("plate")
            original = ((v.get("inputs") or {}).get("items") or {}).get(parent)
            if not original or original != approved_sha(p, parent) or parent == item_id:
                return {"state": "needs_redoing", "reasons": ["The approved source of this set look changed or is missing"]}
            source = p["library"][parent]
            approved = _approved_version(source["versions"], source.get("approved"))
            if (approved.get("provenance") or {}).get("recipe") == "set_look" or item_state(p, parent)["state"] != "approved":
                return {"state": "needs_redoing", "reasons": ["Review the original view of this set before reusing its look"]}
        if (v.get("provenance") or {}).get("recipe") == "refs":
            made_from = (v.get("inputs") or {}).get("items") or {}
            reasons = [f"{_name(p, i)}'s picture changed since this one was made from it" for i, sha in made_from.items()
                       if i in p["library"] and approved_sha(p, i) and approved_sha(p, i) != sha]
            if reasons:
                return {"state": "needs_redoing", "reasons": reasons}
        return {"state": "approved"}
    if any(v.get("file") for v in it["versions"]):
        return {"state": "draft"}
    return {"state": "missing"}


# ---------------------------------------------------------------- stills
def still_inputs(p, shot_id):
    """What a still of this shot is made from, as it stands now: the approved picture of every item the shot uses
    (`items`) and the items themselves (`uses`). A still the Studio makes records in `items` only the pictures the
    engine was given, which can be fewer (see _still_reasons)."""
    uses = [u["item"] for u in p["shots"][shot_id]["uses"]]
    return {"items": {i: approved_sha(p, i) for i in uses}, "uses": sorted(set(uses))}


def _item_reasons(p, was, now, thing, only=None):
    """`only`: the items whose picture counts. A change to anyone else's picture is not a reason (see _still_given)."""
    out = []
    was, now = (was or {}), (now or {})
    for iid, sha in now.items():
        if iid not in was:
            out.append(f"{_name(p, iid)} was added to this shot after this {thing} was made")
        elif was[iid] != sha and (only is None or iid in only):
            out.append(f"{_name(p, iid)}'s picture changed since this {thing} was made")
    for iid in was:
        if iid not in now:
            out.append(f"{_name(p, iid)} was taken out of this shot after this {thing} was made")
    return out


def _still_reasons(p, shot_id, was):
    """Why an approved still no longer stands, from what it recorded when it was made (`was`).

    A still is not always given a picture of everything its shot uses: a close frame leaves the place to words, someone
    who comes in later is not in the first frame, the engine takes four pictures at most, a picture of a character in a
    place gives way to the character's own, and a blocked still takes only what has a box. So two things are compared,
    each with its own record: `uses` (the shot's items then) says what was added or taken out, and `items` (the
    pictures the engine was given) says whose picture changed. A record with no `uses` was made before both were kept:
    it can only say whose picture changed.
    Someone added to the shot who comes in after it starts is not in the first frame: the still's own plan is as it
    was, so the still stands (the clip, whose prompt names them, does not: clip_state)."""
    sh = p["shots"][shot_id]
    now = [u["item"] for u in sh["uses"]]
    then = was.get("uses")
    out, gone = [], []
    anchor = was.get("anchor")
    for ref in was.get("identity_views",[]):
        from . import character_identity
        view=character_identity.active(p["library"].get(ref["item"],{}),ref["identity_view"])
        if not view or view["sha256"]!=ref["sha256"] or view["n"]!=ref["n"]:
            out.append("the approved "+ref["identity_view"]+" reference changed for "+ref["item"])
    # Edits may use several approved shots in addition to the original composition.
    frames = list((was.get("matches") or {}).items())
    if anchor:
        frames.append((anchor["id"], anchor["sha256"]))
    for source_id, sha in frames:
        still = p["shots"].get(source_id, {}).get("still", {})
        current = _approved_version(still.get("versions", []), still.get("approved"))
        if not current or current.get("sha256") != sha:
            out.append(f"The approved continuity frame from {source_id} changed")
    if then is not None:
        view = PR._in_view(p, sh)
        there = lambda i: i not in p["library"] or p["library"][i]["kind"] not in PR.IN_A_SHOT or PR.base_of(p, i) in view
        out += [f"{_name(p, i)} was added to this shot after this still was made" for i in now if i not in then and there(i)]
        gone = [i for i in then if i not in now]
    for iid, sha in (was.get("items") or {}).items():
        if iid in gone:
            continue
        if iid not in p["library"]:  # deleted (in the bin): a record with no `uses` cannot say so otherwise
            gone.append(iid)
            continue
        if approved_sha(p, iid) != sha:
            out.append(f"{_name(p, iid)}'s picture changed since this still was made")
    out += [f"{_name(p, i)} was taken out of this shot after this still was made" for i in gone]
    # a still made from a blocking keeps the blocking it was made for; one painted from a layout, the layout too
    key = PR.blocking_key(p, shot_id)
    if was.get("blocking") and was["blocking"] != key:
        out.append("the blocking was changed after this still was made")
    lay = was.get("layout")
    if isinstance(lay, dict):
        lv = next((v for v in (sh.get("layout") or {}).get("versions") or [] if v.get("n") == lay.get("n")), None)
        if lv and (lv.get("inputs") or {}).get("blocking") != key:
            out.append("the layout this still was painted from was drawn for an older blocking")
        # a picture that went in through the layout only (the place, when the still had no room for its crop) is
        # compared with what the layout was drawn from
        if lv:
            for iid, sha in ((lv.get("inputs") or {}).get("items") or {}).items():
                if iid in (was.get("items") or {}) or iid in gone or iid not in p["library"]:
                    continue
                if approved_sha(p, iid) != sha:
                    out.append(f"{_name(p, iid)}'s picture changed since the layout this still was painted from was drawn")
            if lay.get("sha256") and lv.get("sha256") and lay["sha256"] != lv["sha256"]:
                out.append("the layout this still was painted from is not the one on record")
    return out


def _view_reasons(p, shot_id, made, then_items, thing):
    """A still or a take made before who is in view when the shot starts was changed (project.set_first writes each
    change, with who was in view before it, to the shot's `first_log`; upgrade.py goes through it too).
    `made`: when the thing was made. `then_items`: the shot's items as the thing recorded them. Only they are compared:
    someone added since is said by the other reasons, and so is someone taken out. Who was in view when the thing was
    made is read from the first change at or after that time, so a list changed and then put back as it was marks
    nothing. The sentence names who is in view from the start now and who comes in later."""
    sh, lib = p["shots"][shot_id], p["library"]
    was = next((set(e.get("was") or []) for e in sh.get("first_log") or [] if str(made or "") <= str(e.get("at") or "")), None)
    if was is None:  # nothing was changed since it was made
        return []
    in_shot = list(dict.fromkeys(PR.base_of(p, u["item"]) for u in sh["uses"] if u.get("role") in PR.IN_A_SHOT and u.get("item") in lib))
    knew = {PR.base_of(p, i) for i in then_items or [] if i in lib and lib[i]["kind"] in PR.IN_A_SHOT}
    scope = [b for b in in_shot if b in knew]
    now = PR._in_view(p, sh)
    if {b for b in scope if b in was} == {b for b in scope if b in now}:
        return []
    used = {PR.base_of(p, u["item"]): u["item"] for u in sh["uses"] if u.get("item") in lib}
    said = lambda bases: (lambda n: n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1])([_name(p, used[b]) for b in bases])
    here, later = [b for b in scope if b in now], [b for b in scope if b not in now]
    parts = ([f"{said(here)} {'is' if len(here) == 1 else 'are'} in view from the start"] if here else []) + ([f"{said(later)} {'comes' if len(later) == 1 else 'come'} in later"] if later else [])
    return [f"who is in view when the shot starts was changed after this {thing} was made: " + ", and ".join(parts)]


def _still_given(p, shot_id, sha):
    """The items whose pictures the still with this file was given, when that still kept them apart from the shot's
    items (see _still_reasons); None for a still made before both were kept, or one that is not there.
    A clip from a first frame is made from its still and from nothing else. So a new picture of the place does not
    touch a clip whose close-frame still was never given the place: the still stands, and so does the clip."""
    for v in p["shots"][shot_id]["still"]["versions"]:
        ins = v.get("inputs")
        if v.get("sha256") == sha and isinstance(ins, dict) and ins.get("uses") is not None:
            return set(ins.get("items") or {})
    return None


def carries(p, shot_id):
    """Does this shot carry on from the clip before (a carried join, and a shot before it)?"""
    return p["shots"][shot_id].get("join", "cut") != "cut" and previous_shot(p, shot_id) is not None


# A clip made from reference pictures (MiniMax H3's Ref2VA): no still, no first frame. The pictures go in in this order
# (the place, then each person, then each thing), at most REF_MAX of them. MiniMax's node takes nine; six keeps the
# memory of a Final clip in reach on this computer, and nobody has run more than that yet.
CLIP_FROM = ("still", "references", "still_refs", "prev_refs")
REF_MAX = 6
# "still_refs": references, opening on the shot's approved still (ComfyUI's template video_minimax_h3_multiframe_reference):
# the still is Picture 1 and is also pinned at frame 0 (clipgraph.open_on_still), so the clip starts where the still shows
# everyone, and each look comes from its own picture (The Red Kite S04, 2026-11-20: C1, K1 and D1 of RED_KITE_MISTAKES).
# "prev_refs": the same, opening on the last frame of the shot before: the last frame of that shot's kept take that
# plays in the Cut (prev_frame) is Picture 1, pinned at frame 0. The shot's own still is not used and not touched.
CLIP_FROM_WORDS = {"still": "from the still", "references": "from reference pictures", "still_refs": "from references, opening on the still",
                   "prev_refs": "from references, opening on the last frame of the shot before"}
FRAME_DIR = "media/frames"  # inside the project: the frames a shot opens on, cut out of the shot before's kept take
_REF_ORDER = {"place": 0, "person": 1, "object": 2}


def from_refs(p, shot_id):
    """Is this shot's clip made from reference pictures (shot `clip_from` "references")? A carried join wins: a shot that
    carries on from the clip before starts on that clip's last frames, as it always did."""
    return p["shots"][shot_id].get("clip_from") == "references" and not carries(p, shot_id)


def opens_on_still(p, shot_id):
    """Is this shot's clip made from references, opening on its approved still (shot `clip_from` "still_refs")? A carried
    join wins here too. Such a shot needs its still (still_needed), and from_refs stays False for it."""
    return p["shots"][shot_id].get("clip_from") == "still_refs" and not carries(p, shot_id)


def open_prev_default(p):
    """The film setting "Every shot opens on the last frame of the one before" (settings.open_prev; off by default)."""
    return bool(((p or {}).get("settings") or {}).get("open_prev"))


def clip_from(p, shot_id):
    """What the shot is set to start from: its own `clip_from`, else "prev_refs" when the film setting is on and the shot is
    not the film's first, else "still"."""
    v = p["shots"][shot_id].get("clip_from")
    first = previous_shot(p, shot_id) is None  # the film's first shot (moved there, say) has no shot before it to open on
    if v in CLIP_FROM:
        return "still" if v == "prev_refs" and first else v
    return "prev_refs" if open_prev_default(p) and not first else "still"


def opens_on_prev(p, shot_id):
    """Is this shot's clip made from references, opening on the last frame of the shot before (clip_from "prev_refs")?
    A carried join wins, as for the other reference modes, and the film's first shot has no shot before it."""
    return clip_from(p, shot_id) == "prev_refs" and not carries(p, shot_id)


def prev_frame(p, shot_id, *, continuation=False):
    """The frame a shot set to open on the shot before opens on -> {shot, take, sha256 (the take's), frame, file, width,
    height}, or None when the shot does not open on the shot before. With no kept take before it: {shot, take: None}.
    `frame` is the last frame of that take that plays in the Cut (cut.span's out_f less one: after any trim, with the
    carried head already skipped); `file` is where the frame is written in this project (shotruns.prev_frame_file)."""
    if not opens_on_prev(p, shot_id) and not (continuation and carries(p, shot_id)):
        return None
    prev = previous_shot(p, shot_id)
    kept = _kept(p, prev)
    if not kept:
        return {"shot": prev, "take": None}
    sp = CUT.span(p, prev, kept) or {}
    t = CUT.engine_take(p, prev, kept)  # a kept take with rain on it: the clip opens on the clean frame, never on the rain
    if not t:
        src = CUT.rain_source(kept)
        k = int(sp["out_f"]) - 1 if sp.get("out_f") else None
        return {"shot": prev, "take": src["n"], "sha256": src["sha256"], "frame": k, "width": None, "height": None, "file": None,
                "source_binned": f"{prev}'s kept take has {CUT.post_words(kept)} on it, and the clean take {src['n']} it was made from {CUT.source_gone(p, prev, src, 'open on it', CUT.post_words(kept))}".rstrip(".")}
    f = CUT._facts(t)
    if not int(sp.get("out_f") or 0):  # neither the take's length nor the shot's is known: its last frame is not known (never frame 0)
        return {"shot": prev, "take": t["n"], "sha256": t["sha256"], "frame": None, "width": f["width"] or None, "height": f["height"] or None, "file": None}
    k = int(sp["out_f"]) - 1
    return {"shot": prev, "take": t["n"], "sha256": t["sha256"], "frame": k, "width": f["width"] or None, "height": f["height"] or None,
            "file": f"{FRAME_DIR}/{shot_id}_from_{prev}_t{int(t['n']):03d}_f{k}_{str(t['sha256'])[:8]}.png"}


def _mode(p, shot_id):
    return ("references" if from_refs(p, shot_id) else "still_refs" if opens_on_still(p, shot_id)
            else "prev_refs" if opens_on_prev(p, shot_id) else "still")


def ref_items(p, shot_id):
    """The Library items a reference clip of this shot is given, in order (the place, then people, then things), all of
    them: the caller keeps the first REF_MAX. A picture of a person in a place gives way to the person's own picture when
    that is approved, as for a still (the place comes in once, from its own picture). A person or thing the shot uses
    as itself (no version chosen) is given as its approved three-view sheet when it has one drawn from its approved
    picture (sheet_stands): the clip has its back and sides to draw from. Stills never are (compile.still_plan)."""
    uses = sorted([u for u in p["shots"][shot_id]["uses"] if u.get("role") in _REF_ORDER and u.get("item") in p["library"]], key=lambda u: _REF_ORDER[u["role"]])
    out = []
    for u in uses:
        iid = p["library"][u["item"]]["base"] if _own_stands_in(p, u) else u["item"]
        if u["role"] in ("person", "object") and not p["library"][iid].get("base"):
            iid = (sheet_stands(p, iid) or {}).get("id") or iid
        if iid not in out:
            out.append(iid)
    return out


def ref_frame(p, shot_id):
    """The share of the place's picture the shot's blocking frames ([x, y, w, h]), when it has one; else None."""
    bl = p["shots"][shot_id].get("blocking") or {}
    fr = bl.get("frame")
    return [float(x) for x in fr] if isinstance(fr, (list, tuple)) and len(fr) == 4 else None


def still_needed(p, shot_id):
    """A shot that carries on from the clip before starts on that clip's last frames, and a shot made from reference
    pictures has no first frame: neither needs a still of its own."""
    return not carries(p, shot_id) and not from_refs(p, shot_id) and not opens_on_prev(p, shot_id)


def _own_stands_in(p, u):
    it = p["library"].get(u.get("item")) or {}
    return u.get("role") == "person" and bool(it.get("refs_plan")) and bool(it.get("base")) and bool(approved_sha(p, it["base"]))


def still_state(p, shot_id):
    sh = p["shots"][shot_id]
    if not still_needed(p, shot_id) and not _approved_version(sh["still"]["versions"], sh["still"].get("approved")):
        out = {"state": "approved", "ready": True, "blocked_by": [], "reasons": [], "not_needed": True}
        if opens_on_prev(p, shot_id):  # prev: the clip opens on the last frame of the shot before
            return dict(out, prev=previous_shot(p, shot_id))
        return dict(out, refs=True) if from_refs(p, shot_id) else out  # refs: the clip is made from reference pictures
    # a picture of a person in the place, still a draft, does not hold the still back when the person's own picture is
    # approved: the still is made from that (compile.still_plan; The Red Kite S01 and S04, 2026-11-19)
    blocked = [f"{_name(p, u['item'])} has no approved picture" for u in sh["uses"] if not approved_sha(p, u["item"]) and not _own_stands_in(p, u)]
    out = {"state": "missing", "ready": not blocked, "blocked_by": blocked, "reasons": []}
    st = sh["still"]
    if not st["versions"]:
        return out
    v = _approved_version(st["versions"], st.get("approved"))
    if not v:
        return dict(out, state="draft")
    if v.get("inputs") is None:  # brought in from outside: nothing to compare against
        return dict(out, state="approved")
    ins = v["inputs"]
    reasons = _still_reasons(p, shot_id, ins) + _view_reasons(p, shot_id, v.get("made"), ins.get("uses") if ins.get("uses") is not None else list(ins.get("items") or {}), "still")
    return dict(out, state="needs_redoing" if reasons else "approved", reasons=reasons)


def _still_sha(p, shot_id):
    st = p["shots"][shot_id]["still"]
    v = _approved_version(st["versions"], st.get("approved"))
    return v["sha256"] if v else None


# ---------------------------------------------------------------- clips
def previous_shot(p, shot_id):
    order = PR.film_order(p)
    i = order.index(shot_id)
    return order[i - 1] if i > 0 else None


def _kept(p, shot_id):
    sh = p["shots"][shot_id]
    for t in sh["takes"]:
        if t["n"] == sh.get("kept"):
            return t
    return None


def clip_inputs(p, shot_id):
    """What a clip of this shot is made from, as it stands now. A clip from reference pictures records `from`
    "references", the approved picture of each item it is given (`refs`) and the blocking's frame on the place."""
    sh = p["shots"][shot_id]
    carried = carries(p, shot_id)
    refs = from_refs(p, shot_id)
    prev = previous_shot(p, shot_id) if carried else None
    pk = _kept(p, prev) if prev else None
    out = {"still": None if carried or refs else _still_sha(p, shot_id), "items": still_inputs(p, shot_id)["items"], "join": sh["join"],
           "prev": CUT.engine_sha(pk) if pk else None}
    from .motion_guide import active
    guide = active(sh)
    if guide:
        out["motion"] = {"sha256": guide["sha256"], "cue":guide["cue"]}
    opening = opens_on_still(p, shot_id)
    on_prev = opens_on_prev(p, shot_id)
    if on_prev:  # the shot's own still is not what it is made from
        out["still"] = None
    if refs or opening or on_prev:  # opening on a frame: the frame is Picture 1, so one picture fewer is left for the Library's
        given = ref_items(p, shot_id)[:REF_MAX - (0 if refs else 1)]
        out.update({"from": "still_refs" if opening else "prev_refs" if on_prev else "references", "refs": {i: approved_sha(p, i) for i in given},
                    "frame": ref_frame(p, shot_id) if any(p["library"][i]["kind"] == "place" for i in given) else None})
    if on_prev:  # which frame of which take it opens on (the frame's own file and sha256 are added when the run cuts it out)
        pf = prev_frame(p, shot_id)
        out["open_prev"] = {"shot": pf["shot"], "take": pf.get("take"), "take_sha256": pf.get("sha256"), "frame": pf.get("frame")}
    if pk:
        out["prev_out"] = CUT.span(p, prev, pk)["out_f"]  # a carried clip starts on the frames just before this point
    return out


def clip_state(p, shot_id):
    sh = p["shots"][shot_id]
    blocked = []
    carried = carries(p, shot_id)
    refs = from_refs(p, shot_id)
    if refs:  # a clip from reference pictures needs an approved picture of each item it is given, and no still
        given = ref_items(p, shot_id)
        blocked += [f"{_name(p, i)}'s picture is not approved" for i in given[:REF_MAX] if not approved_sha(p, i)]
        if not given:
            blocked.append("this shot has no Library pictures to give as references")
    on_prev = opens_on_prev(p, shot_id)
    if opens_on_still(p, shot_id) or on_prev:  # and its still (or the frame of the shot before), as a clip from a still needs it
        blocked += [f"{_name(p, i)}'s picture is not approved" for i in ref_items(p, shot_id)[:REF_MAX - 1] if not approved_sha(p, i)]
    prev_blocked = []  # what stops the frame of the shot before from being cut out (shotruns reads this, not the wording)
    if on_prev:
        pf = prev_frame(p, shot_id)
        pt = _kept(p, pf["shot"])
        if not pt:
            prev_blocked.append(f"{pf['shot']} has no kept clip to open on")
        elif pf.get("source_binned"):
            prev_blocked.append(pf["source_binned"])
        elif not str(pt.get("file") or "").lower().endswith(CUT.VIDEO_EXT):
            prev_blocked.append(f"{pf['shot']}'s kept clip is not a video file, so it has no last frame to open on")
        elif pf.get("frame") is None:
            prev_blocked.append(f"the length of {pf['shot']}'s kept clip is not known, so its last frame is not known: set {pf['shot']}'s length (Edit the shot)")
        blocked += prev_blocked
    if not refs and not carried and not on_prev:
        ss = still_state(p, shot_id)
        if ss["state"] != "approved":
            blocked.append(f"the still for {shot_id} is not approved" if ss["state"] != "needs_redoing" else f"the still for {shot_id} needs redoing")
    prev = previous_shot(p, shot_id) if carried else None
    if prev and not _kept(p, prev):
        blocked.append(f"{prev} has no kept clip to continue from")
    out = {"state": "missing", "ready": not blocked, "blocked_by": blocked, "reasons": []}
    if on_prev:
        out["prev_blocked"] = prev_blocked
    if not sh["takes"]:
        return out
    t = _kept(p, shot_id)
    if not t:
        if all(x.get("status") == "rejected" for x in sh["takes"]):  # nothing is left to review: the clip is to be made again
            return dict(out, rejected=len(sh["takes"]))
        return dict(out, state="draft")
    if t.get("inputs") is None:
        return dict(out, state="approved")
    was, now = t["inputs"], clip_inputs(p, shot_id)
    advice = []  # said on the clip, and no reason to make it again
    if was.get("motion") != now.get("motion"):
        advice.append("The motion guide changed. The kept take still plays as recorded.")
    # whose picture counts: for a clip from a first frame, those its still was given; for any other clip, everyone's (as before)
    was_refs = was.get("from") == "references"
    was_mode, now_mode = was.get("from") or "still", _mode(p, shot_id)
    if was_refs or was_mode in ("still_refs", "prev_refs"):  # made from reference pictures: the pictures it was given count (compared below), and the place's frame
        given = set()  # `items` still says who was added or taken out; whose picture changed comes from `refs`
    else:
        given = _still_given(p, shot_id, was.get("still")) if (was.get("join") or "cut") == "cut" and was.get("still") else None
    reasons = _item_reasons(p, was.get("items"), now["items"], "clip", only=given)
    if was_mode == now_mode and was_mode in ("references", "still_refs", "prev_refs"):  # `refs` is keyed by the picture given, which can be a person's own picture standing in for a follower
        wr, nr = was.get("refs") or {}, now.get("refs") or {}
        reasons += [f"{_name(p, i)}'s picture changed since this clip was made" for i in nr if i in wr and wr[i] != nr[i]]
        swapped = _sheet_swaps(p, wr, nr)  # a three-view sheet that now stands in for its picture, or gave way to it again
        reasons += swapped["reasons"]
        advice += swapped["advice"]
        if set(wr) - swapped["was"] != set(nr) - swapped["now"]:
            reasons.append("the reference pictures this clip is given changed since it was made")
    reasons += _view_reasons(p, shot_id, t.get("source_made") or t.get("made"), list(was.get("items") or {}), "clip")  # its prompt said who is in the frame and who comes into view
    cut = not carried and (was.get("join") or "cut") == "cut"
    if cut and was_mode != now_mode and ({"still_refs", "prev_refs"} & {was_mode, now_mode}):  # to or from opening on a frame
        reasons.append(f"this clip was made {CLIP_FROM_WORDS.get(was_mode, was_mode)}, and the shot is set to start {CLIP_FROM_WORDS[now_mode]}")
    elif refs and was_refs:
        if was.get("frame") != now.get("frame"):
            reasons.append("the blocking's frame on the place changed since this clip was made from it")
    elif refs and not carried and (was.get("join") or "cut") == "cut":  # a carried take was not made from a still: the join line says it
        reasons.append("this clip was made from the still, and the shot is set to start from reference pictures")
    elif was_refs and not carried:
        reasons.append("this clip was made from reference pictures, and the shot is set to start from its still")
    elif not carried and was.get("still") != now["still"] and (was.get("join") or "cut") == "cut" and was.get("ltx", {}).get("opening", True):
        reasons.append("the still this clip was made from is no longer approved" if now["still"] is None and was.get("still")
                       else "the still changed since this clip was made")
    if cut and was_mode == now_mode and was_mode in ("still_refs", "prev_refs") and was.get("frame") != now.get("frame"):
        reasons.append("the blocking's frame on the place changed since this clip was made from it")
    if cut and was_mode == now_mode == "prev_refs":
        reasons += _prev_reasons(was.get("open_prev") or {}, now.get("open_prev") or {})
    if was.get("join") != now["join"]:
        reasons.append(f"the join changed from {JOIN_WORDS.get(was.get('join'), was.get('join'))} to {JOIN_WORDS[now['join']]}")
    elif carried and not t.get("carry") and not was.get("ltx"):
        reasons.append(f"this clip starts from a still, and the shot is set to carry on from {prev}")
    elif was.get("prev") != now["prev"]:
        came_from = (t.get("carry") or {}).get("from")
        if came_from and came_from != prev:  # another shot stands before this one now (project.insert_shot)
            reasons.insert(0, f"{prev} now comes before this shot{'' if now['prev'] else ' and has no kept clip'}, and this clip continues from {came_from}'s clip")
        else:
            reasons.insert(0, f"{prev}'s kept clip changed, and this clip continues from it")
    elif carried and was.get("prev_out") != now.get("prev_out"):
        reasons.insert(0, f"{prev} now ends on a different frame, and this clip continues from its end")
    if CUT.short_by(p, shot_id, t):  # the shot was made longer after this clip was kept: the film would be shorter here
        reasons.append("the shot is now longer than this clip")
    return dict(out, state="needs_redoing" if reasons else "approved", reasons=reasons, **({"advice": advice} if advice else {}))


def _sheet_swaps(p, wr, nr):
    """A reference clip's pictures then (`wr`) and now (`nr`) where a person's or thing's three-view sheet took the place
    of its picture, or its picture took the sheet's place back: said plainly, and kept out of the general reason.
    A sheet approved after the clip was made, drawn from the very picture the clip was given, is advice: the clip still
    matches the approved picture, and a new take would have the sheet (the filmmaker's to say otherwise). When the picture
    changed too, that is said as its own reason."""
    out = {"reasons": [], "advice": [], "was": set(), "now": set()}
    lib = p["library"]
    for i in nr:
        it = lib.get(i) or {}
        if it.get("turnaround") and it.get("base") in wr and i not in wr:
            line = (f"{_name(p, it['base'])}'s three-view sheet was approved after this clip was made, and a clip from reference pictures "
                    f"now uses it in place of {_name(p, it['base'])}'s picture")
            if wr[it["base"]] == approved_sha(p, it["base"]):
                out["advice"].append(line + ". This clip still matches the approved picture: a new take would be made from the sheet")
            else:
                out["reasons"].append(line)
                out["reasons"].append(f"{_name(p, it['base'])}'s picture changed since this clip was made")
            out["was"].add(it["base"])
            out["now"].add(i)
    for i in wr:
        it = lib.get(i) or {}
        if it.get("turnaround") and it.get("base") in nr and i not in nr:
            out["reasons"].append(f"this clip was made from {_name(p, it['base'])}'s three-view sheet, which no longer matches {_name(p, it['base'])}'s "
                                  "approved picture, so a clip from reference pictures uses that picture again")
            out["was"].add(i)
            out["now"].add(it["base"])
    return out


def _prev_reasons(was, now):
    """Why a take that opened on the last frame of the shot before no longer stands: another shot comes before it now, that
    shot's kept take changed (or none is kept), or it now ends on another frame (a trim, or a new length)."""
    if was.get("shot") != now.get("shot"):
        return [f"{now.get('shot')} now comes before this shot, and this clip opens on {was.get('shot')}'s last frame"]
    if not now.get("take"):
        return [f"{now.get('shot')} has no kept clip now, and this clip opens on the last frame of its take {was.get('take')}"]
    if was.get("take") != now.get("take") or was.get("take_sha256") != now.get("take_sha256"):
        return [f"{now.get('shot')}'s kept clip changed, and this clip opens on the last frame of its take {was.get('take')}"]
    if was.get("frame") != now.get("frame"):
        return [f"{now.get('shot')} now ends on another frame (frame {now.get('frame')}, was {was.get('frame')}), and this clip opens on the frame it ended on"]
    return []


# ---------------------------------------------------------------- what is next
def _library_order(p):
    """Items in order of first use in the film; items no shot uses yet come last, in the order they were added."""
    seen = []
    for sid in PR.film_order(p):
        # a composed picture a shot opens like (`from_picture`) comes with that shot's items, after them
        for iid in [u["item"] for u in p["shots"][sid]["uses"]] + [p["shots"][sid].get("from_picture")]:
            if iid in p["library"] and iid not in seen:
                seen.append(iid)
    out = []
    for iid in seen + [iid for iid in p["library"] if iid not in seen]:  # a base comes before the items that follow it
        b = PR.base_of(p, iid)
        if b not in out:
            out.append(b)
        if iid not in out:
            out.append(iid)
    return out


def needed(p):
    """The Library items the film needs, as a set of ids: what a shot uses, the base of each of those, the pictures a
    needed picture was made from (or, while it is not made, the pictures its plan names), and every voice card (a card
    is found by the speaker's name, never through a shot's uses). The rest are extra: a side view no shot is set in,
    an angle that was tried. A film with no shots yet needs its whole Library."""
    lib = p["library"]
    order = PR.film_order(p)
    if not order:
        return set(lib)
    todo = [u["item"] for sid in order for u in p["shots"][sid]["uses"]] + [i for i, it in lib.items() if it["kind"] == "voice"]
    todo += [p["shots"][sid]["from_picture"] for sid in order if p["shots"][sid].get("from_picture")]  # the composed picture a shot opens like
    out = set()
    while todo:
        iid = todo.pop()
        if iid in out or iid not in lib:
            continue
        out.add(iid)
        it = lib[iid]
        if it.get("base"):
            todo.append(it["base"])
        v = _approved_version(it["versions"], it.get("approved"))
        if v:
            todo += list((v.get("inputs") or {}).get("items") or {})
        else:
            todo += list((it.get("refs_plan") or {}).get("refs") or [])
    return out


def in_the_bin(p, iid):
    """The items in the bin (trash.py) that this Library item's plan puts in its picture (refs_plan)."""
    rp = p["library"][iid].get("refs_plan")
    if not isinstance(rp, dict):
        return []
    b = PR.binned(p, "items")
    return [i for i in dict.fromkeys(list(rp.get("refs") or []) + list(rp.get("waits") or [])) if i in b and i not in p["library"]]


def bin_wait(p, ids):
    names = [_name(p, i) for i in ids]
    said = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"{said} {'is' if len(ids) == 1 else 'are'} in the bin: restore {'it' if len(ids) == 1 else 'them'}, or open this picture and choose who goes in (Location and characters)"


def next_list(p):
    """Everything not finished, in the order to do it: library pictures, then stills, then clips, each in film order,
    and last the Library pictures the film does not need (see needed), marked optional.

    Each entry: kind (library | still | clip), id, action (make | choose | redo | review), label, ready, blocked_by, reasons;
    a Library entry the film does not need also has optional: True. With the film setting for three-view sheets on
    (sheets_on), a person or thing with an approved picture and no sheet drawn from it has an entry in its place:
    action "sheet" (it points to the person or thing, where the sheet is made by its own press) or "choose"."""
    out, extra = [], []
    need = needed(p)
    sheets = sheets_on(p)
    for iid in _library_order(p):
        it = p["library"][iid]
        if sheets and it.get("turnaround") and it.get("base") in p["library"]:
            continue  # said by its base's sheet entry, right after the base (sheet_entry)
        se = sheet_entry(p, iid) if sheets else None  # the base is approved: its sheet's entry comes right after it
        if se:
            (out if iid in need else extra).append(se if iid in need else dict(se, optional=True))
        state = item_state(p, iid)
        st = state["state"]
        if st == "approved":
            continue
        action = {"missing": "make", "draft": "choose", "needs_redoing": "redo"}[st]
        label = f"Describe the voice of {_name(p, iid)}" if it["kind"] == "voice" else f"{action.capitalize()} {'the' if st == 'needs_redoing' else 'a'} picture of {_name(p, iid)}"
        e = {"kind": "library", "id": iid, "action": action, "label": label, "ready": True, "blocked_by": [], "reasons": state.get("reasons") or []}
        binned = in_the_bin(p, iid)
        if binned and st != "draft":  # a composed picture planned with someone who is in the bin waits for them
            e.update(ready=False, blocked_by=binned, reasons=e["reasons"] + [bin_wait(p, binned)])
        if iid in need:
            out.append(e)
        else:
            extra.append(dict(e, optional=True))
    order = PR.film_order(p)
    for sid in order:
        s = still_state(p, sid)
        if s["state"] == "approved":
            continue
        action = {"missing": "make", "draft": "choose", "needs_redoing": "redo"}[s["state"]]
        out.append({"kind": "still", "id": sid, "scene": p["shots"][sid]["scene"], "action": action,
                    "label": f"{action.capitalize()} the still for {sid}", "ready": s["ready"], "blocked_by": s["blocked_by"], "reasons": s["reasons"]})
    for sid in order:
        c = clip_state(p, sid)
        if c["state"] == "approved":
            continue
        action = {"missing": "make", "draft": "review", "needs_redoing": "redo"}[c["state"]]
        label = (f"Review the takes for {sid}" if action == "review" else f"Make another clip for {sid}" if c.get("rejected")  # every take so far was rejected
                 else f"{action.capitalize()} the clip for {sid}")
        out.append({"kind": "clip", "id": sid, "scene": p["shots"][sid]["scene"], "action": action, "label": label,
                    "ready": c["ready"] or action == "review", "blocked_by": c["blocked_by"], "reasons": c["reasons"]})
    return out + extra


def first_ready(entries):
    """The first thing that can be done now. A Library picture the film does not need is offered only when nothing else is ready."""
    return next((e for e in entries if e["ready"] and not e.get("optional")), None) or next((e for e in entries if e["ready"]), None)


def summary(p):
    """The counts. `library` and `left` count the Library items the film needs (see needed); the others are in `extra`."""
    order = PR.film_order(p)
    need = needed(p)
    done = {i for i in p["library"] if item_state(p, i)["state"] == "approved"}
    lib = len(done & need)
    frames = [s for s in order if not still_state(p, s).get("not_needed")]  # a carried shot has no still to make
    stills = sum(still_state(p, s)["state"] == "approved" for s in frames)
    clips = sum(clip_state(p, s)["state"] == "approved" for s in order)
    # the three-view sheets the film setting asks for (sheet_entry), of the people and things the film needs: each is left
    # until one drawn from the approved picture is approved, as the Next list says
    sheets = sum(1 for i in need if i in p["library"] and sheet_entry(p, i)) if sheets_on(p) else 0
    return {"library": {"done": lib, "of": len(need)}, "stills": {"done": stills, "of": len(frames)},
            "clips": {"done": clips, "of": len(order)}, "left": len(need) - lib + len(frames) + len(order) - stills - clips + sheets,
            **({"sheets": {"left": sheets}} if sheets else {}),
            "extra": {"done": len(done - need), "of": len(p["library"]) - len(need)}}
