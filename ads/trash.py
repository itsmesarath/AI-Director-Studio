"""The bin: deleting a Library item, one picture, a scene, a shot, one take or still, or a whole project, and putting
them back.

Every delete is the owner's own press on a dialog that says what goes (the page sends the word BIN; a project and
emptying the bin take a typed word). Nothing is removed for good here: what is deleted is moved into a bin folder, with
a record of the exact JSON taken out of the project and of every reference taken out of what stays, so Restore puts it
back as it was. Only Empty the bin (its own press, the typed word EMPTY, and the list it showed) removes files.
Nothing is deleted by a timer, by a size limit or as a side effect of anything else.

  <project>/bin/<entry>/entry.json      the record (schema ads_bin/1)
  <project>/bin/<entry>/files/<rel>     the moved files, at their place in the project (media/library/CH_MIRA/...)
  <projects folder>/../bin/<entry>/     a whole project: project/ (the folder, moved by one rename) and entry.json
  <projects folder>/../studio_bin.jsonl the Studio bin's log; a project's own bin is logged in its runs.jsonl

The order of a delete: the checks, a dated backup, the change built on a copy in memory, the record written as
"partial", the files moved, the project saved, the record marked "in_bin". When anything fails before the save, the
files are moved back and the partial record is removed: the project is as it was (its file is written last).
A delete is refused while a run is out for what it would take away, and while the film is busy (routes).
The old app's projects are never reached from here: only PR.folder(root, name) and the bin folders are touched.
"""
import copy
import datetime as _dt
import json
import os
import re
import secrets
import shutil
import threading
import uuid

from . import cut as CUT
from . import links as LK
from . import project as PR
from . import runlog as RL
from . import runs as RUNS

SCHEMA = "ads_bin/1"
BIN = "bin"
WORD, PROJECT_WORD, EMPTY_WORD = "BIN", "DELETE", "EMPTY"
STUDIO_LOG = "studio_bin.jsonl"
_ENTRY = re.compile(r"^[0-9]{8}_[0-9]{6}_[a-z]+_[A-Za-z0-9_\-]{1,80}_[0-9a-f]{4}$")
SHOT_FIELDS = ("sides", "looks", "facing", "views", "paths")  # a shot's notes kept by Library id (story.apply_plan)
OPEN_FILE = "A file of this film is open (a preview, the Cut or another program). Close it and try again. Nothing was moved."
KINDS = ("item", "version", "scene", "shot", "take", "still", "project")
# The Studio's bin is one folder for every film: a film moved in, put back and emptied, one at a time (two presses from
# two tabs never run together while one of them moves the folder out).
_studio_lock = threading.Lock()


def _dict_insert(d, key, value, pos=None):
    """Put `key` back into `d` at the place it had (`pos`), keeping the dict itself (others hold it). A record written
    before places were kept has none: the key goes at the end, as before."""
    if pos is None:
        d[key] = value
        return
    rows = [(k, v) for k, v in d.items() if k != key]
    rows.insert(max(0, min(int(pos), len(rows))), (key, value))
    d.clear()
    d.update(rows)


def _pos(d, key):
    return list(d).index(key) if key in d else None


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def check_confirm(given, word):
    """The confirm word the dialog sends: BIN from its Move to the bin button, DELETE and EMPTY typed by the owner."""
    if given != word:
        if word == WORD:
            raise ValueError("Press Move to the bin in the dialog to confirm. Nothing was moved.")
        raise ValueError(f"Type {word} in the dialog to confirm. Nothing was {'removed' if word == EMPTY_WORD else 'moved'}.")


# ---------------------------------------------------------------- folders
def project_bin(root, name):
    return os.path.join(PR.folder(root, name), BIN)


def studio_bin(root):
    return os.path.join(os.path.dirname(os.path.normpath(os.path.abspath(root))), BIN)


def _studio_log(root):
    return os.path.join(os.path.dirname(os.path.normpath(os.path.abspath(root))), STUDIO_LOG)


_real = lambda x: os.path.normcase(os.path.realpath(x))


def _inside(path, base):
    """Is `path` inside `base` (after every link is followed)?"""
    a, b = _real(path), _real(base)
    return a != b and a.startswith(b.rstrip(os.sep) + os.sep)


def _entry_dir(bindir, entry):
    """The folder of one bin entry, found by its name only: a name of another shape, or one that leads out of the bin, is refused."""
    if not isinstance(entry, str) or not _ENTRY.match(entry):
        raise ValueError("That is not an entry of the bin.")
    d = os.path.join(bindir, entry)
    if not _inside(d, bindir) or os.path.islink(d) or not os.path.isdir(d):
        raise FileNotFoundError("That entry is not in the bin (it was restored or emptied).")
    return d


def _new_entry(kind, target):
    slug = re.sub(r"[^A-Za-z0-9_\-]", "_", str(target))[:80] or "x"
    return f"{_dt.datetime.now():%Y%m%d_%H%M%S}_{kind}_{slug}_{secrets.token_hex(2)}"


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read_entry(d):
    try:
        with open(os.path.join(d, "entry.json"), encoding="utf-8") as f:
            e = json.load(f)
    except (OSError, ValueError):
        return None
    return e if isinstance(e, dict) and e.get("schema") == SCHEMA else None


def _rmtree(d, base):
    """Remove one folder of the bin: only a real folder inside `base`, never through a link."""
    if not _inside(d, base) or os.path.islink(d) or not os.path.isdir(d):
        raise ValueError("A folder outside the bin was not removed.")
    shutil.rmtree(d)


def _rel_ok(rel):
    rel = str(rel or "").replace("\\", "/")
    return bool(rel) and ":" not in rel and not rel.startswith("/") and ".." not in rel.split("/") and rel.startswith(("media/", "cache/"))


def _abs(root, name, rel):
    """A file of the project by its relative path, refused when it leads outside the project's media or cache folder."""
    d = PR.folder(root, name)
    path = os.path.join(d, str(rel).replace("/", os.sep))
    if not _rel_ok(rel) or not (_inside(path, os.path.join(d, "media")) or _inside(path, os.path.join(d, "cache"))):
        raise ValueError(f"{rel} is not a file inside this project's media folder. Nothing was moved.")
    return path


def _size(n):
    return f"{n / 1024 ** 3:.1f} GB" if n >= 1024 ** 3 else f"{n / 1024 ** 2:.1f} MB" if n >= 1024 ** 2 else f"{max(1, round(n / 1024))} KB" if n else "0 KB"


# ---------------------------------------------------------------- what the project points to
def _pointed(p):
    """Every media path the project names anywhere: listed versions, stills and takes, sound lanes, exports, frames on
    record. A file named here stays where it is."""
    out = set(RUNS._listed(p))

    def walk(x):
        if isinstance(x, str):
            if x.startswith("media/"):
                out.add(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(p)
    return out


def _walk_rel(root, name, rel_dir):
    """The files under one folder of the project, as relative paths (links left out)."""
    d = os.path.join(PR.folder(root, name), rel_dir.replace("/", os.sep))
    out = []
    if not os.path.isdir(d) or os.path.islink(d):
        return out
    base = PR.folder(root, name)
    for top, dirs, names in os.walk(d):
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(top, x))]
        for n in names:
            full = os.path.join(top, n)
            if not os.path.islink(full) and not n.endswith(".tmp"):
                out.append(os.path.relpath(full, base).replace(os.sep, "/"))
    return out


def _frames(root, name, shot_id, take_n=None):
    """The frames a shot opens on (links.prev_frame: media/frames/<shot>_from_*) and, with the shot's takes, the frames
    later shots opened on that were cut out of them (*_from_<shot>_t<n>_*)."""
    out = []
    for rel in _walk_rel(root, name, LK.FRAME_DIR):
        n = rel.rsplit("/", 1)[-1]
        if take_n is None and n.startswith(f"{shot_id}_from_"):
            out.append(rel)
        elif f"_from_{shot_id}_t{'' if take_n is None else f'{int(take_n):03d}_'}" in n:
            out.append(rel)
    return out


# ---------------------------------------------------------------- building each change (on a copy in memory)
def _shot_of(p, shot_id):
    if not isinstance(shot_id, str) or shot_id not in p["shots"]:
        raise KeyError(f"There is no shot {shot_id} in this film.")
    return p["shots"][shot_id]


def _row(rows, n, what):
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise ValueError(f"Say which {what} by its number.") from None
    for r in rows:
        if r.get("n") == n:
            return r
    raise KeyError(f"There is no {what} {n}.")


def _add_binned(p, kind, ids, names=None):
    b = p.setdefault("binned", {})
    if not isinstance(b, dict):
        b = p["binned"] = {}
    b[kind] = sorted(set(b.get(kind) or []) | set(ids))
    if names:  # a Library item in the bin is still said by its name (links._name), not by its id
        nm = b["names"] if isinstance(b.get("names"), dict) else {}
        nm.update(names)
        b["names"] = nm


def _drop_binned(p, kind, ids):
    b = p.get("binned")
    if isinstance(b, dict) and isinstance(b.get(kind), list):
        b[kind] = [x for x in b[kind] if x not in set(ids)]
        if not b[kind]:
            del b[kind]
    if kind == "items" and isinstance(b, dict) and isinstance(b.get("names"), dict):
        for x in ids:
            b["names"].pop(x, None)
        if not b["names"]:
            del b["names"]


def _following(p, gone):
    """The shots that now meet another clip because `gone` shots were taken out: the first shot after them in film
    order, when it carries on from the clip before or opens on its last frame -> [sentence]."""
    order = PR.film_order(p)
    out = []
    for i, sid in enumerate(order):
        if sid in gone and i + 1 < len(order) and order[i + 1] not in gone:
            nxt = order[i + 1]
            sh = p["shots"][nxt]
            if sh.get("join", "cut") != "cut":
                out.append(f"{nxt} carries on from {sid}'s clip: it will need redoing")
            elif LK.opens_on_prev(p, nxt):
                out.append(f"{nxt} opens on {sid}'s last frame: it will need redoing")
    return out


def _composed_of(p, ids):
    """The Library items (not among `ids`) whose plan puts one of `ids` in the picture (refs_plan: refs, waits, actions)."""
    out = []
    for j, o in p["library"].items():
        rp = o.get("refs_plan")
        if j not in ids and isinstance(rp, dict) and set(ids) & set(list(rp.get("refs") or []) + list(rp.get("waits") or []) + list(rp.get("actions") or {})):
            out.append(j)
    return out


def _and(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _build_item(p, item_id, rec):
    lib = p["library"]
    if not isinstance(item_id, str) or item_id not in lib:
        raise KeyError(f"{item_id} is not in the Library.")
    group = [item_id] + [f for f in PR.followers(p, item_id) if f != item_id]
    names = [LK._name(p, i) for i in group]
    rec["removed"]["items"] = {i: lib[i] for i in group}
    rec["removed"]["item_pos"] = {i: _pos(lib, i) for i in group}  # the Library's order comes back as it was
    edits, shots = rec["edits"], []
    gone = set(group)
    blocking_was, hands_was = {}, {}
    for sid, sh in p["shots"].items():
        touched = False
        if isinstance(sh.get("blocking"), dict):
            blocking_was[sid] = copy.deepcopy(sh["blocking"])
        hands = sh.get("hands")
        if isinstance(hands, dict) and any(k in gone or (isinstance(v, dict) and any(x in gone for x in v.values())) for k, v in hands.items()):
            hands_was[sid] = copy.deepcopy(hands)
            for k in list(hands):  # what each hand holds: the person, or the thing held, that goes
                if k in gone:
                    del hands[k]
                elif isinstance(hands[k], dict):
                    hands[k] = {s: x for s, x in hands[k].items() if x not in gone}
                    if not hands[k]:
                        del hands[k]
            edits.append({"shot": sid, "field": "hands.whole", "before": hands_was[sid], "after": copy.deepcopy(hands)})
            touched = True
        for idx, u in enumerate(list(sh.get("uses") or [])):
            if u.get("item") in gone:
                edits.append({"shot": sid, "field": "uses", "index": idx, "value": u})
                touched = True
        if touched:
            sh["uses"] = [u for u in sh["uses"] if u.get("item") not in gone]
        if isinstance(sh.get("first"), list):
            for idx, i in enumerate(sh["first"]):
                if i in gone:
                    edits.append({"shot": sid, "field": "first", "index": idx, "value": i})
                    touched = True
            sh["first"] = [i for i in sh["first"] if i not in gone]
        bl = sh.get("blocking")
        if isinstance(bl, dict):
            for part in ("boxes", "later"):
                if isinstance(bl.get(part), dict):
                    for k in [k for k in bl[part] if k in gone]:
                        pos = _pos(bl[part], k)
                        edits.append({"shot": sid, "field": f"blocking.{part}", "key": k, "pos": pos, "value": bl[part].pop(k)})
                        touched = True
            if isinstance(bl.get("out"), list):
                for idx, i in enumerate(bl["out"]):
                    if i in gone:
                        edits.append({"shot": sid, "field": "blocking.out", "index": idx, "value": i})
                        touched = True
                bl["out"] = [i for i in bl["out"] if i not in gone]
        for f in SHOT_FIELDS:
            if isinstance(sh.get(f), dict):
                for k in [k for k in sh[f] if k in gone]:
                    pos = _pos(sh[f], k)
                    edits.append({"shot": sid, "field": f, "key": k, "pos": pos, "value": sh[f].pop(k)})
                    touched = True
        if sh.get("from_picture") in gone:
            edits.append({"shot": sid, "field": "from_picture", "value": sh.pop("from_picture")})
            touched = True
        if touched:
            shots.append(sid)
    # a place's shared words (Story, Look and places) go with the last place item that uses them
    places = (p.get("text") or {}).get("places") or {}
    also = []
    for i in group:
        key = lib[i].get("place")
        if lib[i]["kind"] == "place" and key and key in places and not any(o.get("place") == key and o["kind"] == "place" for j, o in lib.items() if j not in gone):
            pos = _pos(places, key)
            edits.append({"field": "text.places", "key": key, "pos": pos, "value": places.pop(key)})
            also.append(f"The words for {key} in Look and places go too. They come back with Restore.")
    for i in group:
        if lib[i].get("locked") and lib[i].get("approved"):
            also.append(f"{LK._name(p, i)} is locked on picture {lib[i]['approved']}. It goes to the bin with the rest.")
    # a composed picture of someone else that is made from one of these waits for it until it is restored, or until
    # the owner chooses who goes in: the dialog names it
    composed = _composed_of(p, gone)
    if composed:
        also.append(f"{_and([LK._name(p, j) for j in composed])} {'is' if len(composed) == 1 else 'are'} planned with {names[0]} in the picture. "
                    f"{'It waits' if len(composed) == 1 else 'They wait'} until {names[0]} is restored, or until you choose who goes in.")
    for i in group:
        del lib[i]
    for sid in list(shots):  # the boxes kept for who is in the first frame, as Edit the shot keeps them (shots it was taken out of only)
        sh, was = p["shots"][sid], blocking_was.get(sid)
        if was is None or not isinstance(sh.get("blocking"), dict):
            continue
        PR._trim_blocking(p, sid)
        if sh["blocking"] != was:
            edits.append({"shot": sid, "field": "blocking.whole", "before": was, "after": copy.deepcopy(sh["blocking"])})
    _add_binned(p, "items", group, names=dict(zip(group, names)))
    order = PR.film_order(p)
    shots.sort(key=lambda s: order.index(s) if s in order else 1e9)
    rec["affected"] = {"shots": shots, "items": group, "composed": composed}
    rec["busy_shots"], rec["busy_items"] = shots, sorted(set(group) | set(composed))
    rec["label"] = names[0] + (f" and {len(names) - 1} more" if len(names) > 1 else "")
    rec["extra"] = [("dir", f"media/library/{i}") for i in group]
    rec["notes"] = [f"Taken out of {', '.join(shots)}: {'its still and clip' if len(shots) == 1 else 'their stills and clips'} will need redoing."] if shots else []
    rec["also"] = also


def _build_version(p, item_id, n, accept_none, rec):
    lib = p["library"]
    if not isinstance(item_id, str) or item_id not in lib:
        raise KeyError(f"{item_id} is not in the Library.")
    it = lib[item_id]
    v = _row(it.get("versions") or [], n, "picture")
    name = LK._name(p, item_id)
    approved = it.get("approved") == v["n"]
    if approved and it.get("locked"):
        raise ValueError(f"{name} is locked on version {v['n']}. Unlock it before deleting this picture. Nothing was moved.")
    if approved and not accept_none:
        raise ValueError(f"Version {v['n']} is {name}'s approved picture. {name} will have no approved picture: confirm that in the dialog. Nothing was moved.")
    rec["removed"]["versions"] = [{"item": item_id, "v": v, "was_approved": approved, "was_locked": bool(it.get("locked")) and approved}]
    it["versions"] = [x for x in it["versions"] if x is not v]
    if approved:
        it["approved"], it["locked"] = None, False
    _add_binned(p, "versions", [f"{item_id}:{v['n']}"])
    users = [sid for sid in PR.film_order(p) if any(u.get("item") == item_id for u in p["shots"][sid].get("uses") or [])]
    rec["affected"] = {"shots": users if approved else [], "items": [item_id]}
    # what a run that is out may read this picture for: a still, clip or layout of a shot that uses the item or one of
    # its folder, and a Library picture made from it (its folder, or a composed picture that has it in)
    group = {item_id} | set(PR.followers(p, item_id))
    rec["busy_shots"] = [sid for sid in PR.film_order(p) if any(u.get("item") in group for u in p["shots"][sid].get("uses") or [])]
    rec["busy_items"] = sorted(group | set(_composed_of(p, {item_id})))
    rec["label"] = f"{name}, picture {v['n']}"
    rec["notes"] = [f"{name} has no approved picture now. Shots that use it wait until another is approved."] if approved else []
    rec["flags"] = {"approved": approved}


def _take_out_shots(p, sids, rec):
    """Take shots out of their scenes (the scene stays) -> the removed rows."""
    out = []
    for sid in sids:
        sh = p["shots"][sid]
        sc = PR.get_scene(p, sh["scene"])
        out.append({"shot": sh, "scene": sc["id"], "index": sc["shots"].index(sid) if sid in sc["shots"] else len(sc["shots"]), "order": _pos(p["shots"], sid)})
    for sid in sids:
        sc = PR.get_scene(p, p["shots"][sid]["scene"])
        if sid in sc["shots"]:
            sc["shots"].remove(sid)
        del p["shots"][sid]
    return out


def _shot_extra(sids):
    return [("dir", f"media/{k}/{sid}") for sid in sids for k in ("stills", "takes", "layouts")] + [("frames", sid) for sid in sids]


def _build_scene(p, scene_id, rec):
    try:
        sc = PR.get_scene(p, str(scene_id))
    except KeyError:
        raise KeyError(f"There is no scene {scene_id} in this film.") from None
    if sc.get("locked"):
        raise ValueError(f"Scene {sc['id']} is locked. Unlock it before deleting it. Nothing was moved.")
    sids = [s for s in sc["shots"] if s in p["shots"]]
    rec["notes"] = _following(p, set(sids))
    index = p["scenes"].index(sc)
    rec["removed"]["scenes"] = [{"scene": copy.deepcopy(sc), "index": index}]
    rec["removed"]["shots"] = _take_out_shots(p, sids, rec)
    p["scenes"].remove(sc)
    colour = (p.get("cut") or {}).get("colour")
    if isinstance(colour, dict) and sc["id"] in colour:
        rec["removed"]["colour_pos"] = {sc["id"]: _pos(colour, sc["id"])}
        rec["removed"]["colour"] = {sc["id"]: colour.pop(sc["id"])}
    _add_binned(p, "scenes", [sc["id"]])
    _add_binned(p, "shots", sids)
    rec["affected"] = {"shots": sids, "scenes": [sc["id"]]}
    rec["label"] = f"Scene {sc['id']}" + (f" and its {len(sids)} shot{'' if len(sids) == 1 else 's'}" if sids else "")
    rec["extra"] = _shot_extra(sids)


def _build_shot(p, shot_id, rec):
    _shot_of(p, shot_id)
    rec["notes"] = _following(p, {shot_id})
    rec["removed"]["shots"] = _take_out_shots(p, [shot_id], rec)
    _add_binned(p, "shots", [shot_id])
    rec["affected"] = {"shots": [shot_id]}
    rec["label"] = f"Shot {shot_id}"
    rec["extra"] = _shot_extra([shot_id])


def _build_take(p, shot_id, n, unkeep, rec):
    sh = _shot_of(p, shot_id)
    t = _row(sh.get("takes") or [], n, "take")
    kept = sh.get("kept") == t["n"]
    if kept and not unkeep:
        raise ValueError(f"Take {t['n']} is {shot_id}'s kept take. The Cut would have no clip for {shot_id}: confirm that in the dialog. Nothing was moved.")
    trim = sh.get("trim") if isinstance(sh.get("trim"), dict) and sh["trim"].get("take") == t["n"] else None
    row = {"shot": shot_id, "t": t, "was_kept": kept, "trim": copy.deepcopy(trim)}
    rec["removed"]["takes"] = [row]
    clean = CUT.engine_take(p, shot_id, t) if CUT.rain_source(t) else None
    sh["takes"] = [x for x in sh["takes"] if x is not t]
    if kept:
        sh["kept"] = None
    if trim and clean and CUT._facts(clean)["frames"] == CUT._facts(t)["frames"]:
        trim["take"] = clean["n"]  # the same frames: the cut does not lose its trim because the rain was taken away
        row["trim_to"] = clean["n"]
    elif trim:
        sh.pop("trim", None)
    leaning = next((x for x in sh["takes"] if x["n"] == sh.get("kept") and (CUT.rain_source(x) or {}).get("sha256") == t.get("sha256")), None)
    if leaning:
        rec["also"] = [f"take {leaning['n']}, the kept take, has {CUT.post_words(leaning)} made from this take. While this take is in the Bin the next shot cannot carry on from it or open on it, and no frame can be pinned from it. If the Bin is emptied, that stays so"]
    _add_binned(p, "takes", [f"{shot_id}:{t['n']}"])
    rec["notes"] = _following(p, {shot_id}) if kept else []
    rec["flags"] = {"kept": kept}
    rec["affected"] = {"shots": [shot_id]}
    rec["label"] = f"{shot_id} take {t['n']}"
    rec["extra"] = [("frames_take", (shot_id, t["n"]))]


def _build_still(p, shot_id, n, unapprove, rec):
    sh = _shot_of(p, shot_id)
    st = sh.setdefault("still", {"versions": [], "approved": None})
    v = _row(st.get("versions") or [], n, "still")
    approved = st.get("approved") == v["n"]
    if approved and not unapprove:
        raise ValueError(f"Still {v['n']} is {shot_id}'s approved still. {shot_id} will have no approved still: confirm that in the dialog. Nothing was moved.")
    rec["removed"]["stills"] = [{"shot": shot_id, "v": v, "was_approved": approved}]
    st["versions"] = [x for x in st["versions"] if x is not v]
    if approved:
        st["approved"] = None
    _add_binned(p, "stills", [f"{shot_id}:{v['n']}"])
    rec["affected"] = {"shots": [shot_id]}
    rec["label"] = f"{shot_id} still {v['n']}"
    rec["notes"] = [f"{shot_id} has no approved still now."] if approved else []
    kt = next((t for t in sh.get("takes") or [] if t.get("n") == sh.get("kept")), None)
    if approved and kt and (kt.get("inputs") or {}).get("still") == v.get("sha256"):
        rec["also"] = [f"{shot_id}'s kept clip was made from this still: it will need redoing."]
    rec["flags"] = {"approved": approved}


def _build(p, kind, a, rec):
    if kind == "item":
        _build_item(p, a["id"], rec)
    elif kind == "version":
        _build_version(p, a["id"], a["n"], a.get("accept_none"), rec)
    elif kind == "scene":
        _build_scene(p, a["scene"], rec)
    elif kind == "shot":
        _build_shot(p, a["id"], rec)
    elif kind == "take":
        _build_take(p, a["id"], a["n"], a.get("unkeep"), rec)
    elif kind == "still":
        _build_still(p, a["id"], a["n"], a.get("unapprove"), rec)
    else:
        raise ValueError("Nothing of that kind can be deleted.")


def _busy_check(root, name, p, kind, a, rec):
    """Refuse while a run is out for what the delete would take away (by what the runs are for; _reading checks the
    files themselves). `p` is the project as it is."""
    m = RUNS.making(root, name)
    if kind in ("scene", "shot", "take", "still"):
        sids = list(rec["affected"].get("shots") or [])
        if kind in ("scene", "shot", "take"):  # the shot after them may open on their last frame, or carry on from their clip
            order = PR.film_order(p)
            sids += [order[order.index(s) + 1] for s in list(sids) if s in order and order.index(s) + 1 < len(order)]
        for sid in dict.fromkeys(sids):
            RUNS.not_while_making(root, name, sid, then="Wait until it has arrived, then delete it.")
    if kind in ("item", "version"):
        items = set(rec.get("busy_items") or rec["affected"].get("items") or [])
        out = sorted(items & set(m.get("library") or ()))
        if out:
            raise ValueError(f"A picture of {LK._name(p, out[0])} is being made, and it is made from {rec['label']}. Wait until it has arrived, then delete it. Nothing was moved."
                             if out[0] not in (rec["affected"].get("items") or []) else
                             f"A picture of {LK._name(p, out[0])} is being made. Wait until it has arrived, then delete it. Nothing was moved.")
        views = sorted(items & set(m.get("views") or ()))  # Views of this place: a clip of the place is out (placeviews.py)
        if views:
            raise ValueError(f"Views of {LK._name(p, views[0])} are being made. Wait until they have arrived, then delete it. Nothing was moved.")
        shots = set(rec.get("busy_shots") or [])
        busy = sorted(shots & (set(m.get("still") or ()) | set(m.get("clip") or ()) | set(m.get("layout") or ())))
        if busy:
            raise ValueError(f"{busy[0]}'s still or clip is being made, and it uses {rec['label']}. Wait until it has arrived, then delete it. Nothing was moved.")


def _reading(root, name, move):
    """Refuse when a run that is queued or running names one of the files that would move: ComfyUI reads its pictures
    when the run executes, not when it starts, so a file moved before then would make it fail. A run record holds its
    whole job, with paths relative to the project or whole (a {user}/ token or a full path)."""
    if not move:
        return
    rels = {r.replace("\\", "/") for r in move}

    def hit(x):
        if isinstance(x, str):
            t = x.replace("\\", "/")
            return t if t in rels else next((r for r in rels if t.endswith("/" + r)), None)
        if isinstance(x, dict):
            return next((h for h in map(hit, x.values()) if h), None)
        if isinstance(x, list):
            return next((h for h in map(hit, x) if h), None)
        return None
    for r in RL.read(root, name):
        if r.get("status") in ("queued", "running"):
            got = hit({k: v for k, v in r.items() if k not in ("ev", "id", "at", "status")})
            if got:
                t = r.get("target") or {}
                what = f"{t.get('id')}'s {t.get('kind') if t.get('kind') in ('still', 'clip', 'layout') else 'picture'}" if t.get("id") else "A run"
                raise ValueError(f"{what} is being made, and it reads {got}. Wait until it has arrived, then delete it. Nothing was moved.")


def _files(root, name, before, after, rec):
    """-> (the files that move, the files kept because something left still names them)."""
    pointed = _pointed(after)
    cand = set(RUNS._listed(before))
    for kind, x in rec.pop("extra", []):
        if kind == "dir":
            cand.update(_walk_rel(root, name, x))
        elif kind == "frames":
            cand.update(_frames(root, name, x))
        elif kind == "frames_take":
            cand.update(_frames(root, name, x[0], x[1]))
    kept = sorted(_removed_listed(rec["removed"]) & pointed)
    move = []
    for rel in sorted(cand - pointed):
        path = _abs(root, name, rel)
        if os.path.isfile(path) and not os.path.islink(path):
            move.append(rel)
    return move, kept


def _removed_listed(rm):
    """The media files the removed rows list (RUNS._listed of them alone)."""
    shots = {r["shot"]["id"]: r["shot"] for r in rm.get("shots") or []}
    shots[""] = {"takes": [r["t"] for r in rm.get("takes") or []], "still": {"versions": [r["v"] for r in rm.get("stills") or []]}}
    lib = dict(rm.get("items") or {})
    lib[""] = {"versions": [r["v"] for r in rm.get("versions") or []]}
    return set(RUNS._listed({"library": lib, "shots": shots}))


def _file_rows(root, name, rels):
    rows = []
    for rel in rels:
        path = _abs(root, name, rel)
        rows.append({"rel": rel, "bytes": os.path.getsize(path), "sha256": PR.sha256_file(path)})
    return rows


def _move(pairs):
    """Move files (src, dst) one by one. When one cannot be moved, the ones already moved go back and the error is raised."""
    done = []
    try:
        for src, dst in pairs:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
            done.append((src, dst))
    except OSError as e:
        _unmove(done)
        if isinstance(e, PermissionError):
            raise ValueError(OPEN_FILE) from None
        raise
    return done


def _unmove(done):
    """Move files back -> the pairs that could not go back (they stay where they are: never removed)."""
    left = []
    for src, dst in reversed(done):
        try:
            os.makedirs(os.path.dirname(src), exist_ok=True)
            os.replace(dst, src)
        except OSError:
            left.append((src, dst))
    return left


def _drop_entry(d, bindir):
    """Remove an entry's folder only when no file is left under its files/: a file that could not be moved back is
    never removed with it (the entry stays, "partial", and the bin page offers Put back) -> whether it was removed."""
    if _walk_files(os.path.join(d, "files")):
        return False
    _rmtree(d, bindir)
    return True


def _prune(root, name, rels):
    """Take away the folders the moved files leave empty (an empty folder only; never one with anything in it)."""
    media = os.path.join(PR.folder(root, name), "media")
    dirs = sorted({os.path.dirname(_abs(root, name, r)) for r in rels}, key=len, reverse=True)
    for d in dirs:
        while _inside(d, media):
            try:
                os.rmdir(d)
            except OSError:
                break
            d = os.path.dirname(d)


def _log(root, name, rec):
    RL._append(root, name, dict(rec, ev="bin", id=uuid.uuid4().hex[:12], at=_now()))


def _studio_log_line(root, rec):
    os.makedirs(os.path.dirname(_studio_log(root)), exist_ok=True)
    with open(_studio_log(root), "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(rec, at=_now()), ensure_ascii=False) + "\n")


def _plan(root, name, kind, a):
    """Load the project and build the change -> (p as it is, p after, the record, files to move, files kept)."""
    p = PR.load(root, name)
    after = copy.deepcopy(p)
    rec = {"removed": {}, "edits": [], "affected": {}, "notes": [], "also": [], "extra": [], "flags": {}}
    _build(after, kind, a, rec)
    _busy_check(root, name, p, kind, a, rec)
    rec["removed"] = copy.deepcopy(rec["removed"])
    move, kept = _files(root, name, p, after, rec)
    _reading(root, name, move)
    return p, after, rec, move, kept


def shapes(root, name, kind, **a):
    """The film as it is and as a delete would leave it -> (p, after), worked out on a copy before anything moves: which
    shots it takes out, and whose `uses` it empties. Reads only (no file is looked at); a delete that would be refused is
    refused here in the same sentence. Phase 2, step 2: the route asks before a delete stops words being used."""
    p = PR.load(root, name)
    after = copy.deepcopy(p)
    _build(after, kind, a, {"removed": {}, "edits": [], "affected": {}, "notes": [], "also": [], "extra": [], "flags": {}})
    return p, after


def restore_shapes(root, name, entry):
    """The film as it is and as putting this entry of the bin back would leave it -> (p, after), or None when it would be
    refused (restore says why). Reads only."""
    d = _entry_dir(project_bin(root, name), entry)
    e = _read_entry(d)
    if not e or e.get("state") != "in_bin":
        return None
    p = PR.load(root, name)
    if _why_not(root, name, p, e, d):
        return None
    after = copy.deepcopy(p)
    _put_back(after, copy.deepcopy(e))
    _unbin_ids(after, e)
    return p, after


def preview(root, name, kind, **a):
    """What a delete would take, without taking it: for the dialog. Reads only. An approved picture or still, or the kept
    take, is shown as such (`flags`) so the dialog can say what goes with it; anything else that would be refused is
    refused here in the same sentence.
    -> {kind, label, files, bytes, size, affected, kept_shared, notes, flags}"""
    a = dict(a, accept_none=True, unkeep=True, unapprove=True)
    with PR.locked(root, name):
        _p, _after, rec, move, kept = _plan(root, name, kind, a)
        total = sum(os.path.getsize(_abs(root, name, r)) for r in move)
    return {"kind": kind, "label": rec["label"], "files": len(move), "bytes": total, "size": _size(total), "affected": rec["affected"],
            "kept_shared": kept, "notes": rec["notes"], "also": rec.get("also") or [], "flags": rec.get("flags") or {}}


def _delete(root, name, kind, confirm, **a):
    check_confirm(confirm, WORD)
    with PR.locked(root, name):
        p, after, rec, move, kept = _plan(root, name, kind, a)
        backup = PR.backup(root, name)
        rows = _file_rows(root, name, move)
        bindir = project_bin(root, name)
        target = a.get("id") if kind != "scene" else a.get("scene")
        entry = _new_entry(kind, f"{target}" + (f"_{a['n']}" if a.get("n") is not None else ""))
        d = os.path.join(bindir, entry)
        os.makedirs(os.path.join(d, "files"))
        record = {"schema": SCHEMA, "entry": entry, "state": "partial", "at": _now(), "project": name, "kind": kind, "target": target,
                  "n": a.get("n"), "label": rec["label"], "rev_before": p.get("rev", 0), "rev_after": None, "backup": backup,
                  "removed": rec["removed"], "edits": rec["edits"], "files": rows, "kept_shared": kept, "affected": rec["affected"], "notes": rec["notes"]}
        _write_json(os.path.join(d, "entry.json"), record)
        pairs = [(_abs(root, name, r["rel"]), os.path.join(d, "files", r["rel"].replace("/", os.sep))) for r in rows]
        done = []
        try:
            done = _move(pairs)
            PR.save(root, after)
        except BaseException:
            _unmove(done)
            try:
                _drop_entry(d, bindir)  # kept, as "partial", when a file could not go back
            except (OSError, ValueError):
                pass
            raise
        record.update(state="in_bin", rev_after=after["rev"])
        _write_json(os.path.join(d, "entry.json"), record)
        _prune(root, name, [r["rel"] for r in rows])
        total = sum(r["bytes"] for r in rows)
        try:
            _log(root, name, {"action": "delete", "kind": kind, "target": target, "entry": entry, "files": len(rows), "bytes": total})
        except OSError:
            pass  # the delete is done and saved; only its log line is missing
    return {"entry": entry, "label": rec["label"], "note": " ".join(rec["notes"]), "files": len(rows), "bytes": total, "size": _size(total)}


def delete_item(root, name, item_id, confirm):
    """A Library item, with every version in its folder (followers, its three-view sheet), to the bin. It is taken out
    of every shot that used it; their stills and clips then read Needs redoing (links)."""
    return _delete(root, name, "item", confirm, id=item_id)


def delete_version(root, name, item_id, n, confirm, accept_none=False):
    return _delete(root, name, "version", confirm, id=item_id, n=n, accept_none=accept_none)


def delete_scene(root, name, scene_id, confirm):
    return _delete(root, name, "scene", confirm, scene=scene_id)


def delete_shot(root, name, shot_id, confirm):
    return _delete(root, name, "shot", confirm, id=shot_id)


def delete_take(root, name, shot_id, n, confirm, unkeep=False):
    return _delete(root, name, "take", confirm, id=shot_id, n=n, unkeep=unkeep)


def delete_still(root, name, shot_id, n, confirm, unapprove=False):
    return _delete(root, name, "still", confirm, id=shot_id, n=n, unapprove=unapprove)


# ---------------------------------------------------------------- putting back
def _scene_ids(p):
    return {sc["id"] for sc in p["scenes"]}


def _why_not(root, name, p, e, d):
    """Why this entry cannot be put back now, in a sentence, or None."""
    rm = e.get("removed") or {}
    when = str(e.get("at") or "")[:10]
    for iid in rm.get("items") or {}:
        if iid in p["library"]:
            return f"The Library has an item called {iid} again. Nothing was changed."
    scenes_back = {r["scene"]["id"] for r in rm.get("scenes") or []}
    for r in rm.get("scenes") or []:
        if r["scene"]["id"] in _scene_ids(p):
            return f"The film has a scene {r['scene']['id']} again. Nothing was changed."
    for r in rm.get("shots") or []:
        sid = r["shot"]["id"]
        if sid in p["shots"]:
            return f"The film has a shot called {sid} again. Nothing was changed."
        if r["scene"] not in _scene_ids(p) and r["scene"] not in scenes_back:
            return f"{sid}'s scene {r['scene']} is not in the film. Restore scene {r['scene']} first; it is in the bin{' from ' + when if when else ''}."
    for r in rm.get("versions") or []:
        it = p["library"].get(r["item"])
        if not it:
            return f"{r['item']} is not in the Library any more. Restore it first."
        if any(v.get("n") == r["v"]["n"] for v in it.get("versions") or []):
            return f"{r['item']} has a version {r['v']['n']} again. Nothing was changed."
    for key, rows in (("takes", rm.get("takes") or []), ("stills", rm.get("stills") or [])):
        for r in rows:
            sh = p["shots"].get(r["shot"])
            if not sh:
                return f"{r['shot']} is not in the film any more. Restore it first."
            have = sh.get("takes") if key == "takes" else (sh.get("still") or {}).get("versions")
            if any(x.get("n") == (r["t"] if key == "takes" else r["v"])["n"] for x in have or []):
                return f"{r['shot']} has a {key[:-1]} {(r['t'] if key == 'takes' else r['v'])['n']} again. Nothing was changed."
    for f in e.get("files") or []:
        try:
            path = _abs(root, name, f["rel"])
        except ValueError as x:
            return str(x)
        if os.path.exists(path):
            return f"A file is in the way: {f['rel']} is there again. Nothing was changed."
        if not os.path.isfile(os.path.join(d, "files", f["rel"].replace("/", os.sep))):
            return f"{f['rel']} is missing from the bin. Nothing was changed."
    return None


def _insert(lst, index, value):
    lst.insert(max(0, min(int(index), len(lst))), value)


def _put_back(p, e):
    """Put the removed JSON and the edits back into p -> [notes about what could not be put back as it was]."""
    rm, notes = e.get("removed") or {}, []
    lib = p["library"]
    pos = rm.get("item_pos") or {}
    for iid, it in sorted((rm.get("items") or {}).items(), key=lambda kv: (pos.get(kv[0]) is None, pos.get(kv[0]) or 0)):
        _dict_insert(lib, iid, it, pos.get(iid))  # at its place in the Library, as it was
    scenes_back = set()
    for r in sorted(rm.get("scenes") or [], key=lambda r: r["index"]):
        if r["index"] > len(p["scenes"]):
            notes.append(f"Scene {r['scene']['id']} is put back at the end: the film has fewer scenes now.")
        _insert(p["scenes"], r["index"], r["scene"])
        scenes_back.add(r["scene"]["id"])
    for r in sorted(rm.get("shots") or [], key=lambda r: (r.get("order") is None, r.get("order") or 0)):
        _dict_insert(p["shots"], r["shot"]["id"], r["shot"], r.get("order"))
    for r in sorted(rm.get("shots") or [], key=lambda r: r["index"]):
        sh = r["shot"]
        if r["scene"] in scenes_back:
            continue  # the scene came back with its own list of shots
        sc = PR.get_scene(p, r["scene"])
        if sh["id"] not in sc["shots"]:
            if r["index"] > len(sc["shots"]):
                notes.append(f"{sh['id']} is put back at the end of scene {r['scene']}: the scene has fewer shots now.")
            _insert(sc["shots"], r["index"], sh["id"])
    for sid, v in (rm.get("colour") or {}).items():
        colour = p.setdefault("cut", {}).setdefault("colour", {})
        if sid not in colour:
            _dict_insert(colour, sid, v, (rm.get("colour_pos") or {}).get(sid))
    for r in rm.get("versions") or []:
        it, v = lib[r["item"]], r["v"]
        if r.get("was_approved") and it.get("approved") is None:
            v["status"] = "approved"
            it["approved"] = v["n"]
            if r.get("was_locked"):
                it["locked"] = True
        else:
            if v.get("status") == "approved":
                v["status"] = "draft"
                notes.append(f"{LK._name(p, r['item'])} has another approved picture now: version {v['n']} comes back as a draft.")
        it["versions"].append(v)
        it["versions"].sort(key=lambda x: x["n"])
    for r in rm.get("takes") or []:
        sh, t = p["shots"][r["shot"]], r["t"]
        if r.get("was_kept") and sh.get("kept") is None:
            t["status"] = "kept"
            sh["kept"] = t["n"]
            if r.get("trim_to") is not None and isinstance(sh.get("trim"), dict) and sh["trim"].get("take") == r["trim_to"]:
                sh["trim"]["take"] = t["n"]  # handed to the clean take when this one went to the Bin: it comes back, as it stands now
            elif r.get("trim") and not sh.get("trim"):
                sh["trim"] = r["trim"]
        elif r.get("was_kept"):
            t["status"] = "draft"
            notes.append(f"{r['shot']} has another kept take now: take {t['n']} comes back as a draft.")
        sh["takes"].append(t)
        sh["takes"].sort(key=lambda x: x["n"])
    for r in rm.get("stills") or []:
        st, v = p["shots"][r["shot"]].setdefault("still", {"versions": [], "approved": None}), r["v"]
        if r.get("was_approved") and st.get("approved") is None:
            v["status"] = "approved"
            st["approved"] = v["n"]
        elif r.get("was_approved"):
            v["status"] = "draft"
            notes.append(f"{r['shot']} has another approved still now: still {v['n']} comes back as a draft.")
        st["versions"].append(v)
        st["versions"].sort(key=lambda x: x["n"])
    skipped, whole = [], set()
    edits = e.get("edits") or []
    for ed in edits:  # a blocking or the hands as a whole, when nothing changed them since: exactly as they were
        if ed.get("field") in ("blocking.whole", "hands.whole"):
            if _reapply(p, ed):
                whole.add((ed.get("shot"), ed["field"].split(".")[0]))
            elif ed["field"] == "hands.whole":
                skipped.append(ed)
    for ed in edits:
        f = str(ed.get("field") or "")
        if f in ("blocking.whole", "hands.whole") or (f.startswith("blocking.") and (ed.get("shot"), "blocking") in whole):
            continue
        if not _reapply(p, ed):
            skipped.append(ed)
    if skipped:
        where = sorted({ed.get("shot") or "the film's words" for ed in skipped})
        notes.append(f"{len(skipped)} reference{' was' if len(skipped) == 1 else 's were'} not put back, because {', '.join(where)} changed since: check {'it' if len(where) == 1 else 'them'}.")
    return notes, skipped


def _reapply(p, ed):
    """Put one reference back, when its target is still there and the value is not there already -> whether it was."""
    f, val = ed.get("field"), ed.get("value")
    if f == "text.places":
        places = p.setdefault("text", {}).setdefault("places", {})
        if ed["key"] in places:
            return False
        _dict_insert(places, ed["key"], val, ed.get("pos"))
        return True
    sh = p["shots"].get(ed.get("shot"))
    if not sh:
        return False
    if f in ("blocking.whole", "hands.whole"):
        key = f.split(".")[0]
        if sh.get(key) != ed.get("after"):
            return False
        sh[key] = copy.deepcopy(ed.get("before"))
        return True
    item = val.get("item") if f == "uses" and isinstance(val, dict) else ed.get("key") if f in SHOT_FIELDS or f in ("blocking.boxes", "blocking.later") else val
    if item not in p["library"]:
        return False
    if f == "uses":
        if any(u.get("item") == item for u in sh.get("uses") or []):
            return False
        _insert(sh.setdefault("uses", []), ed["index"], val)
        return True
    if f == "first":
        if not isinstance(sh.get("first"), list) or val in sh["first"]:
            return False
        _insert(sh["first"], ed["index"], val)
        return True
    if f in ("blocking.boxes", "blocking.later"):
        bl = sh.get("blocking")
        if not isinstance(bl, dict):
            return False
        part = bl.setdefault(f.split(".")[1], {})
        if ed["key"] in part:
            return False
        _dict_insert(part, ed["key"], val, ed.get("pos"))
        return True
    if f == "blocking.out":
        bl = sh.get("blocking")
        if not isinstance(bl, dict) or val in (bl.get("out") or []):
            return False
        _insert(bl.setdefault("out", []), ed["index"], val)
        return True
    if f in SHOT_FIELDS:
        part = sh.setdefault(f, {})
        if not isinstance(part, dict) or ed["key"] in part:
            return False
        _dict_insert(part, ed["key"], val, ed.get("pos"))
        return True
    if f == "from_picture":
        if sh.get("from_picture"):
            return False
        sh["from_picture"] = val
        return True
    return False


def _unbin_ids(p, e):
    rm = e.get("removed") or {}
    _drop_binned(p, "items", list(rm.get("items") or {}))
    _drop_binned(p, "scenes", [r["scene"]["id"] for r in rm.get("scenes") or []])
    _drop_binned(p, "shots", [r["shot"]["id"] for r in rm.get("shots") or []])
    _drop_binned(p, "versions", [f"{r['item']}:{r['v']['n']}" for r in rm.get("versions") or []])
    _drop_binned(p, "takes", [f"{r['shot']}:{r['t']['n']}" for r in rm.get("takes") or []])
    _drop_binned(p, "stills", [f"{r['shot']}:{r['v']['n']}" for r in rm.get("stills") or []])
    if isinstance(p.get("binned"), dict) and not p["binned"]:
        del p["binned"]


def restore(root, name, entry):
    """Put one entry of the project's bin back as it was. Refused, in a sentence and with nothing changed, when the film
    has something under one of its names again, when a file is in the way, or when what it belongs to is gone.
    A version, take or still that was approved or kept comes back approved or kept only when nothing else is now.
    -> {restored: label, note, skipped: [the references that could not be put back]}"""
    bindir = project_bin(root, name)
    with PR.locked(root, name):
        d = _entry_dir(bindir, entry)
        e = _read_entry(d)
        if not e:
            raise ValueError("That entry of the bin cannot be read. Nothing was changed.")
        if e.get("state") != "in_bin":
            raise ValueError("That delete stopped part way. Press Put back to return its files to the film.")
        p = PR.load(root, name)
        why = _why_not(root, name, p, e, d)
        if why:
            raise ValueError(why)
        notes, skipped = _put_back(p, copy.deepcopy(e))
        _unbin_ids(p, e)
        pairs = [(os.path.join(d, "files", f["rel"].replace("/", os.sep)), _abs(root, name, f["rel"])) for f in e.get("files") or []]
        done = _move(pairs)
        try:
            PR.save(root, p)
        except BaseException:
            _unmove(done)  # a file that cannot go back into the bin stays in the film: nothing is removed
            raise
        _drop_entry(d, bindir)
        try:
            _log(root, name, {"action": "restore", "kind": e.get("kind"), "target": e.get("target"), "entry": entry, "files": len(pairs),
                              "bytes": sum(int(f.get("bytes") or 0) for f in e.get("files") or [])})
        except OSError:
            pass
    return {"restored": e.get("label"), "note": " ".join(notes), "skipped": skipped}


def _present(p, e):
    """Is any of what the entry took out still in the project (a delete that stopped before its save)?"""
    rm = e.get("removed") or {}
    if any(i in p["library"] for i in rm.get("items") or {}):
        return True
    if any(r["shot"]["id"] in p["shots"] for r in rm.get("shots") or []) or any(r["scene"]["id"] in _scene_ids(p) for r in rm.get("scenes") or []):
        return True
    for r in rm.get("versions") or []:
        if any(v.get("n") == r["v"]["n"] for v in (p["library"].get(r["item"]) or {}).get("versions") or []):
            return True
    for r in rm.get("takes") or []:
        if any(t.get("n") == r["t"]["n"] for t in (p["shots"].get(r["shot"]) or {}).get("takes") or []):
            return True
    for r in rm.get("stills") or []:
        if any(v.get("n") == r["v"]["n"] for v in ((p["shots"].get(r["shot"]) or {}).get("still") or {}).get("versions") or []):
            return True
    return False


def put_back(root, name, entry):
    """A delete that stopped part way (its record still says "partial"). When the project still lists what it was
    taking, the save never happened: its files go back to the project and the entry goes. When the project no longer
    lists them, the save did happen: the entry is finished as a normal one, and can be restored from the bin."""
    bindir = project_bin(root, name)
    with PR.locked(root, name):
        d = _entry_dir(bindir, entry)
        e = _read_entry(d)
        if not e or e.get("state") != "partial":
            raise ValueError("Only a delete that stopped part way is put back this way. Use Restore.")
        p = PR.load(root, name)
        if not _present(p, e):
            e["state"], e["rev_after"] = "in_bin", p.get("rev")
            _write_json(os.path.join(d, "entry.json"), e)
            return {"finished": e.get("label"), "note": f"{e.get('label')} had been taken out of the film already. It is in the bin, and can be restored from there."}
        pairs = []
        for f in e.get("files") or []:
            src = os.path.join(d, "files", f["rel"].replace("/", os.sep))
            if os.path.isfile(src) and not os.path.exists(_abs(root, name, f["rel"])):
                pairs.append((src, _abs(root, name, f["rel"])))
        _move(pairs)
        left = [x for x in _walk_files(os.path.join(d, "files"))]
        if left:
            return {"put_back": len(pairs), "note": f"{len(left)} file{'' if len(left) == 1 else 's'} could not go back, because a file of the same name is in the film. The entry stays in the bin."}
        _rmtree(d, bindir)
        try:
            _log(root, name, {"action": "put_back", "kind": e.get("kind"), "entry": entry, "files": len(pairs)})
        except OSError:
            pass
    return {"put_back": len(pairs), "note": f"The files of {e.get('label')} are back in the film."}


def _walk_files(d):
    out = []
    for top, _dirs, names in os.walk(d) if os.path.isdir(d) else []:
        out += [os.path.join(top, n) for n in names]
    return out


def _dir_bytes(d):
    total = 0
    for f in _walk_files(d):
        try:
            total += os.path.getsize(f)
        except OSError:
            pass
    return total


# ---------------------------------------------------------------- the list, and emptying it
def _entries(bindir):
    """The bin's entries, newest first (by the time each record was last written: two in one second keep their order)."""
    out = []
    for x in os.listdir(bindir) if os.path.isdir(bindir) else []:
        d = os.path.join(bindir, x)
        if _ENTRY.match(x) and os.path.isdir(d) and not os.path.islink(d):
            try:
                t = os.stat(os.path.join(d, "entry.json")).st_mtime_ns
            except OSError:
                t = 0
            out.append((t, x, d, _read_entry(d)))
    return [(x, d, e) for _t, x, d, e in sorted(out, key=lambda r: (r[0], r[1]), reverse=True)]


def list_bin(root, name):
    """The project's bin, newest first -> {"entries": [{entry, label, kind, at, bytes, state, restorable, why_not}], "bytes"}."""
    PR.check_name(name)
    p = PR.load(root, name)
    out = []
    for x, d, e in _entries(project_bin(root, name)):
        if not e:
            out.append({"entry": x, "label": "An entry that cannot be read", "kind": "", "at": None, "bytes": _dir_bytes(d), "state": "unreadable",
                        "restorable": False, "why_not": "Its record cannot be read. It is left as it is."})
            continue
        partial = e.get("state") != "in_bin"
        why = "This delete stopped part way. Put back returns its files to the film." if partial else _why_not(root, name, p, e, d)
        out.append({"entry": x, "label": e.get("label") or x, "kind": e.get("kind"), "at": e.get("at"), "bytes": sum(int(f.get("bytes") or 0) for f in e.get("files") or []),
                    "files": len(e.get("files") or []), "state": e.get("state"), "restorable": not partial and not why, "why_not": why, "notes": e.get("notes") or [],
                    "affected": e.get("affected") or {}})
    return {"entries": out, "bytes": sum(r["bytes"] for r in out)}


def _check_list(given, now):
    if not isinstance(given, list) or any(not isinstance(x, str) for x in given):
        raise ValueError("Say which entries to empty: the list the dialog showed. Nothing was removed.")
    if set(given) != set(now):
        raise ValueError("The bin changed since you opened it. Open it again and look at what it holds. Nothing was removed.")


def empty(root, name, entries, confirm):
    """Remove the entries of the project's bin for good: only with the typed word EMPTY and the list the dialog showed
    (refused when the bin holds anything else now). An entry whose delete stopped part way is never emptied. The ids
    of what is removed can be used again. -> {emptied: n, bytes}"""
    check_confirm(confirm, EMPTY_WORD)
    bindir = project_bin(root, name)
    with PR.locked(root, name):
        rows = [(x, d, e) for x, d, e in _entries(bindir) if e and e.get("state") == "in_bin"]
        _check_list(entries, [x for x, _d, _e in rows])
        if not rows:
            return {"emptied": 0, "bytes": 0}
        p = PR.load(root, name)
        total, gone = 0, []
        try:  # each entry is removed first; only the ids of those removed are freed, and the log says what went
            for x, d, e in rows:
                size = _dir_bytes(d)
                _rmtree(d, bindir)
                total += size
                gone.append((x, e))
        finally:
            if gone:
                for _x, e in gone:
                    _unbin_ids(p, e)
                try:
                    PR.save(root, p)
                finally:
                    try:
                        _log(root, name, {"action": "empty", "entries": [x for x, _e in gone], "bytes": total})
                    except OSError:
                        pass
    return {"emptied": len(gone), "bytes": total, "size": _size(total)}


# ---------------------------------------------------------------- a whole project
def _counts(p):
    return {"shots": len(p.get("shots") or {}), "pictures": sum(len(it.get("versions") or []) for it in (p.get("library") or {}).values()),
            "clips": sum(len(sh.get("takes") or []) for sh in (p.get("shots") or {}).values())}


def project_preview(root, name):
    """What deleting a whole film would move, for its dialog. Reads only. -> {name, label, counts, bytes, size}"""
    p = PR.load(root, name)
    size = _dir_bytes(PR.folder(root, name))
    return {"name": name, "label": p.get("title") or name, "counts": _counts(p), "bytes": size, "size": _size(size)}


def delete_project(root, name, confirm):
    """A whole film to the Studio's bin: its folder is moved, in one rename, into <projects>/../bin/<entry>/project.
    Refused while a run is out for it (the routes refuse while Make all, Direct every shot, a plan, an export or a copy
    is working on it). Only a folder of the projects folder that holds a Studio project is ever moved."""
    check_confirm(confirm, PROJECT_WORD)
    PR.check_name(name)
    src = PR.folder(root, name)
    with _studio_lock, PR.locked(root, name):
        if not os.path.isdir(src) or os.path.islink(src) or not _inside(src, root):
            raise FileNotFoundError(f"There is no project called {name}.")
        p = PR.load(root, name)  # refuses a folder that is not a Studio project
        out = [r for r in RL.read(root, name) if r.get("status") in ("queued", "running")]
        if out:
            raise ValueError(f"A run is out for {name}. Wait until it has arrived, then delete the film. Nothing was moved.")
        sb = studio_bin(root)
        entry = _new_entry("project", name)
        d = os.path.join(sb, entry)
        os.makedirs(d)
        size = _dir_bytes(src)
        record = {"schema": SCHEMA, "entry": entry, "state": "partial", "at": _now(), "project": name, "kind": "project", "target": name,
                  "label": p.get("title") or name, "rev_before": p.get("rev", 0), "bytes": size,
                  "counts": _counts(p)}
        _write_json(os.path.join(d, "entry.json"), record)
        try:
            os.replace(src, os.path.join(d, "project"))
        except OSError as e:
            try:
                _rmtree(d, sb)
            except (OSError, ValueError):
                pass
            if isinstance(e, PermissionError):
                raise ValueError(OPEN_FILE) from None
            raise
        record["state"] = "in_bin"
        _write_json(os.path.join(d, "entry.json"), record)
        try:
            _studio_log_line(root, {"action": "delete", "kind": "project", "target": name, "entry": entry, "bytes": size})
        except OSError:
            pass
    return {"entry": entry, "label": record["label"], "bytes": size, "size": _size(size), "note": ""}


def list_studio_bin(root):
    out = []
    for x, d, e in _entries(studio_bin(root)):
        if not e:
            out.append({"entry": x, "label": "An entry that cannot be read", "kind": "", "at": None, "bytes": _dir_bytes(d), "state": "unreadable",
                        "restorable": False, "why_not": "Its record cannot be read. It is left as it is."})
            continue
        name, why = e.get("project"), None
        if e.get("state") != "in_bin":
            why = "This delete stopped part way. The film's folder is " + ("in the bin: Restore is offered once it is finished." if os.path.isdir(os.path.join(d, "project")) else "still in the projects folder.")
        elif not os.path.isdir(os.path.join(d, "project")):
            why = "The film's folder is not in this entry."
        elif os.path.exists(os.path.join(root, str(name))):
            why = f"There is a project called {name} again. Rename that one first."
        out.append({"entry": x, "label": e.get("label") or name, "project": name, "kind": "project", "at": e.get("at"), "bytes": int(e.get("bytes") or 0),
                    "counts": e.get("counts") or {}, "state": e.get("state"), "restorable": why is None, "why_not": why})
    return {"entries": out, "bytes": sum(r["bytes"] for r in out)}


def restore_project(root, entry):
    """Put a whole film back into the projects folder, under its own name. Refused when a project of that name is there."""
    sb = studio_bin(root)
    d = _entry_dir(sb, entry)
    e = _read_entry(d)
    if not e or e.get("kind") != "project":
        raise ValueError("That entry of the bin cannot be read. Nothing was changed.")
    name = PR.check_name(e.get("project"))
    src, dst = os.path.join(d, "project"), PR.folder(root, name)
    with _studio_lock, PR.locked(root, name):
        if not os.path.isdir(d):
            raise FileNotFoundError("That entry is not in the bin (it was restored or emptied).")
        if e.get("state") != "in_bin" and not os.path.isdir(src):
            raise ValueError("That delete stopped before the film was moved: the film is still in the projects folder.")
        if not os.path.isdir(src):
            raise ValueError("The film's folder is not in this entry. Nothing was changed.")
        if os.path.exists(dst):
            raise FileExistsError(f"There is a project called {name} already. Rename that one first. Nothing was changed.")
        os.makedirs(root, exist_ok=True)
        try:
            os.replace(src, dst)
        except PermissionError:
            raise ValueError(OPEN_FILE.replace("moved", "changed")) from None
        _rmtree(d, sb)
        try:
            _studio_log_line(root, {"action": "restore", "kind": "project", "target": name, "entry": entry})
        except OSError:
            pass
    return {"restored": e.get("label") or name, "name": name, "note": ""}


def empty_studio(root, entries, confirm):
    """Remove whole films from the Studio's bin for good: only with EMPTY and the list the dialog showed."""
    check_confirm(confirm, EMPTY_WORD)
    sb = studio_bin(root)
    with _studio_lock:
        rows = [(x, d, e) for x, d, e in _entries(sb) if e and e.get("state") == "in_bin"]
        _check_list(entries, [x for x, _d, _e in rows])
        total, gone = 0, []
        try:
            for x, d, _e in rows:
                size = _dir_bytes(d)
                _rmtree(d, sb)
                total += size
                gone.append(x)
        finally:
            if gone:
                try:
                    _studio_log_line(root, {"action": "empty", "entries": gone, "bytes": total})
                except OSError:
                    pass
    return {"emptied": len(gone), "bytes": total, "size": _size(total)}
