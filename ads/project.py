"""A project is a folder: project.json (the manifest), media/ (pictures, stills, takes), runs.jsonl (the run log).

Rules kept here: nothing is ever overwritten (versions and takes add up), approving and keeping are explicit calls,
a locked item cannot change its approved picture, and a save from an out-of-date copy is refused (Conflict).
Functions that take `root` touch the disk; the rest only change the project dict.
"""
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time

from . import VERSION

SCHEMA = "ai_director_studio/1"
KINDS = ("place", "person", "object", "voice")
JOINS = ("cut", "motion", "motion_sound")  # to the previous clip: a new shot / carry motion / carry motion and sound
ROLES = ("place", "person", "object", "voice", "style")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\- ]{0,63}$")
BACKUP_EVERY_S = 600


class Conflict(Exception):
    """The project on disk is newer than the copy being saved."""


def _now():
    return _dt.datetime.now().isoformat(timespec="seconds")


def check_name(name):
    if not isinstance(name, str) or not _NAME.match(name) or name.strip() != name:
        raise ValueError("a project name is letters, numbers, spaces, - and _ (up to 64), starting with a letter or number")
    return name


def new(name, title="", aspect="9:16", fps=24):
    check_name(name)
    return {"schema": SCHEMA, "name": name, "title": title or name, "aspect": aspect, "fps": int(fps), "rev": 0,
            # Editors and background jobs use this timestamp to distinguish same-name films.
            "created": _dt.datetime.now().isoformat(timespec="microseconds"), "updated": _now(),
            "text": {"style": "", "places": {}, "lights": {}},
            "library": {}, "scenes": [], "shots": {}, "cut": {}, "settings": {}}


# ---------------------------------------------------------------- disk
def folder(root, name):
    return os.path.join(root, check_name(name))


def _manifest(root, name):
    return os.path.join(folder(root, name), "project.json")


def exists(root, name):
    return os.path.isfile(_manifest(root, name))


# One lock per project folder. Whoever loads a project, changes it and saves it holds this for those three steps, so a
# picture that arrives while a button is pressed waits for the press (or the press for the picture) and neither change
# is lost. It is re-entrant: save() takes it too, and may be called by someone who already holds it.
_locks, _locks_guard = {}, threading.Lock()


def locked(root, name):
    """The lock for one project: `with PR.locked(root, name): load, change, save`. Hold it for the quick steps only;
    do slow work (finishing a picture, reading a clip) before taking it."""
    key = os.path.normcase(os.path.realpath(folder(root, name)))
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


TRIES, TRY_S = 5, 0.1  # Windows refuses to open or rename a file for the moment another handle has it


def _read(path):
    """The file's text, with the file closed again before anything is parsed."""
    for i in range(TRIES):
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except PermissionError:
            if i == TRIES - 1:
                raise
            time.sleep(TRY_S)


def _replace(tmp, path):
    """Put the written file in place. A rename tried again when the file is held for a moment; nothing is generated."""
    for i in range(TRIES):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if i == TRIES - 1:
                raise
            time.sleep(TRY_S)


def _backups(d):
    """The dated copies in a project's backups folder -> [(revision, file name)], newest revision first."""
    bdir = os.path.join(d, "backups")
    out = []
    for x in os.listdir(bdir) if os.path.isdir(bdir) else []:
        m = re.match(r"^project_rev(\d+)_.*\.json$", x)
        if m:
            out.append((int(m.group(1)), x))
    return sorted(out, reverse=True)


def _unreadable(d, name):
    n = len(_backups(d))
    return (f"{name}'s project.json cannot be read: it is empty, cut off or not a project file. "
            + (f"Its backups folder has {n} earlier cop{'y' if n == 1 else 'ies'} to go back to." if n else "It has no backup to go back to."))


def load(root, name):
    """The project in the folder `name`. The file is read with the project's lock held (a save renames a new file into
    place, and Windows refuses that while a reader has the old one open) and parsed after the lock is let go.
    The folder says which project this is: a folder copied or renamed by hand carries the old name inside, and is
    read under its folder's name, so its saves and its media go to itself and not to the folder it was copied from."""
    path = _manifest(root, name)
    try:
        with locked(root, name):
            text = _read(path)
        p = json.loads(text)
        schema = p.get("schema")
    except FileNotFoundError:  # said by name: the system's own message is the full path on this disk
        raise FileNotFoundError(f"There is no project called {name}.") from None
    except (ValueError, AttributeError):  # not JSON, or JSON that is not a project
        raise ValueError(_unreadable(os.path.dirname(path), name)) from None
    if schema != SCHEMA:
        raise ValueError(f"{name} is not an AI Director Studio project ({schema})")
    if p.get("name") != name:
        p["name"] = name  # in memory; the file takes it at its next save
    return p


def save(root, p):
    """Write the manifest. Refuses when the copy on disk has moved on; keeps a dated backup at most every ten minutes.
    The file is written whole under a temporary name of its own and then renamed into place, so a save that is cut
    short leaves the project as it was."""
    d = folder(root, p["name"])
    path = os.path.join(d, "project.json")
    with locked(root, p["name"]):  # the check and the rename are one step: two savers cannot both pass the check
        if os.path.isfile(path):
            try:
                current = json.loads(_read(path))
                on_disk = current.get("rev", 0)
            except (ValueError, AttributeError):
                raise ValueError(_unreadable(d, p["name"]) + " Nothing was saved over it.") from None
            if current.get("schema") != SCHEMA or current.get("created") != p.get("created"):
                raise Conflict(f"{p['name']} has been replaced. Reopen the project before saving.")
            if on_disk != p.get("rev", 0):
                raise Conflict(f"{p['name']} was saved elsewhere (revision {on_disk}); this copy is revision {p.get('rev', 0)}. Reload before saving.")
            bdir = os.path.join(d, "backups")
            os.makedirs(bdir, exist_ok=True)
            last = max((os.path.getmtime(os.path.join(bdir, x)) for x in os.listdir(bdir)), default=0)
            if _dt.datetime.now().timestamp() - last > BACKUP_EVERY_S:
                _backup_manifest(path, bdir, on_disk)
        elif p.get("rev", 0):
            raise Conflict(f"{p['name']} is no longer here. Reopen the project before saving.")
        os.makedirs(os.path.join(d, "media"), exist_ok=True)
        # made_with: the Studio that wrote this file, so a later Studio can tell which of its changes a film has not had (upgrade.py)
        out = dict(p, rev=int(p.get("rev", 0)) + 1, updated=_now(), made_with=VERSION)  # p itself moves on only once the file is in place
        _sweep(d)
        fd, tmp = tempfile.mkstemp(dir=d, prefix="project_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            _replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        p["rev"], p["updated"], p["made_with"] = out["rev"], out["updated"], out["made_with"]
    return p


def backup(root, name):
    """A dated copy of the project's file as it is on disk now, whatever the ten-minute rule of save() says: for a
    change that rewrites many shots on one press (Bring this film up to date). -> the copy's path inside the project's
    folder ("backups/project_rev00012_20261119_101500.json"), or None when there is no file yet. Nothing is removed."""
    d = folder(root, name)
    path = os.path.join(d, "project.json")
    with locked(root, name):
        if not os.path.isfile(path):
            return None
        try:
            rev = int(json.loads(_read(path)).get("rev", 0))
        except (ValueError, AttributeError, TypeError):
            raise ValueError(_unreadable(d, name) + " Nothing was changed.") from None
        bdir = os.path.join(d, "backups")
        os.makedirs(bdir, exist_ok=True)
        return _backup_manifest(path, bdir, rev)


def _backup_manifest(path, bdir, rev):
    # Use the time of the copy, even when the previous edit was months ago.
    prefix = f"project_rev{rev:05d}_{_dt.datetime.now():%Y%m%d_%H%M%S}"
    suffix = 0
    while True:
        fname = prefix + (f"_{suffix:05d}" if suffix else "") + ".json"
        if _copy_new(path, os.path.join(bdir, fname)):
            return "backups/" + fname
        suffix += 1


def _copy_new(src, dst):
    """Reserve a new name before copying. Only the writer that created it can clean it up."""
    try:
        target = open(dst, "xb")
    except FileExistsError:
        return False
    try:
        with target, open(src, "rb") as source:
            shutil.copyfileobj(source, target, 1024 * 1024)
    except BaseException:
        os.remove(dst)
        raise
    return True


def _sweep(d, older_s=3600):
    """Take away the temporary manifest files a stopped save left behind (project_*.tmp, an hour old or more)."""
    now = time.time()
    for x in os.listdir(d):
        if (x.startswith("project_") and x.endswith(".tmp")) or x == "project.json.tmp":
            try:
                if now - os.path.getmtime(os.path.join(d, x)) > older_s:
                    os.remove(os.path.join(d, x))
            except OSError:
                pass


def list_projects(root):
    """Every project in the folder. One whose project.json cannot be read is listed too, with `error`, how many backups
    it has and the newest one's revision and time, so a film does not simply vanish from the list (see restore)."""
    out = []

    def broken(n, d, b):
        newest = None
        if b:
            at = _dt.datetime.fromtimestamp(os.path.getmtime(os.path.join(d, "backups", b[0][1]))).isoformat(timespec="seconds")
            newest = {"rev": b[0][0], "file": b[0][1], "at": at}
        out.append({"name": n, "title": n, "updated": None, "rev": None, "error": "project.json cannot be read", "backups": len(b), "newest": newest})

    for n in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        d = os.path.join(root, n)
        m = os.path.join(d, "project.json")
        if not _NAME.match(n) or n.strip() != n or not os.path.isdir(d):
            continue
        if os.path.isfile(m):
            try:
                with locked(root, n):
                    text = _read(m)
                p = json.loads(text)
                if p.get("schema") == SCHEMA:
                    out.append({"name": n, "title": p.get("title", n), "updated": p.get("updated"), "rev": p.get("rev", 0)})
            except (OSError, ValueError, AttributeError):
                broken(n, d, _backups(d))
        elif not os.path.isfile(os.path.join(d, "project.importing.json")):  # importer.MARK: a folder being imported into is not a project yet
            b = _backups(d)
            if b:  # a restore that stopped between its two moves: the film is still listed, and Restore can be pressed again
                broken(n, d, b)
    return out


def restore(root, name):
    """Go back to the newest backup that can be read, when project.json itself cannot be. Nothing is deleted: the file
    that cannot be read is moved into the backups folder. -> {name, rev, updated, backup, kept, note}"""
    d = folder(root, name)
    path = os.path.join(d, "project.json")
    with locked(root, name):
        if os.path.isfile(path):
            try:
                cur = json.loads(_read(path))
                schema = cur.get("schema")
            except (ValueError, AttributeError):
                pass
            else:
                if schema == SCHEMA:
                    raise ValueError(f"{name} can be read as it is (revision {cur.get('rev', 0)}): there is nothing to restore.")
                raise ValueError(f"{name} is not an AI Director Studio project ({schema}). Nothing was changed.")
        good = None
        for _rev, x in _backups(d):  # by the revision in the name: a copy keeps the time of the file it was copied from
            try:
                b = json.loads(_read(os.path.join(d, "backups", x)))
                if b.get("schema") == SCHEMA:  # the folder a backup is in says whose it is: a copied folder's backups carry the original's name
                    good = (x, b)
                    break
            except (OSError, ValueError, AttributeError):
                continue
        if not good:
            raise ValueError(f"No backup of {name} can be read. Nothing was changed.")
        kept = None
        fd, tmp = tempfile.mkstemp(dir=d, prefix="project_", suffix=".tmp")
        os.close(fd)
        try:
            # the copy first: when it fails, the file that cannot be read is still where it was, the film stays in the
            # list with its error, and Restore can be pressed again
            shutil.copyfile(os.path.join(d, "backups", good[0]), tmp)
            if os.path.isfile(path):
                stamp = f"{_dt.datetime.now():%Y%m%d_%H%M%S}"
                kept, k = f"project_unreadable_{stamp}.json", 2
                while os.path.exists(os.path.join(d, "backups", kept)):
                    kept, k = f"project_unreadable_{stamp}_{k}.json", k + 1
                _replace(path, os.path.join(d, "backups", kept))
            _replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        b = good[1]
        return {"name": name, "rev": b.get("rev", 0), "updated": b.get("updated"), "backup": good[0], "kept": f"backups/{kept}" if kept else None,
                "note": (f"{name} is back at revision {b.get('rev', 0)}, saved {b.get('updated') or 'at an unknown time'}. Pictures, stills and clips made after that "
                         "are still in its media folder, but the project no longer lists them."
                         + (f" The file that could not be read is kept as backups/{kept}." if kept else ""))}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _image_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None, None


def _store(root, p, src, rel_dir, stem, n):
    """Copy src into the project under media/<rel_dir>/<stem>_<n>.<ext>; never writes over a file. -> (relative path, n)."""
    ext = os.path.splitext(src)[1].lower() or ".bin"
    media = os.path.join(folder(root, p["name"]), "media")
    d = os.path.join(media, rel_dir)
    real = lambda x: os.path.normcase(os.path.realpath(x))
    odd = any(c == ":" or ord(c) < 32 for c in rel_dir + stem)
    with locked(root, p["name"]):
        # On Windows the resolved path can change as a concurrent import creates the directory.
        if odd or not real(d).startswith(real(media) + os.sep) or os.path.dirname(real(os.path.join(d, stem + "0"))) != real(d):
            raise ValueError(f"{rel_dir}/{stem} is not a place inside this project's media folder. Nothing was copied.")
        os.makedirs(d, exist_ok=True)
    while True:
        rel = f"media/{rel_dir}/{stem}{n:03d}{ext}"
        dst = os.path.join(folder(root, p["name"]), rel)
        if _copy_new(src, dst):
            return rel, n
        n += 1


# ---------------------------------------------------------------- shape
def add_item(p, item_id, kind, name, **fields):
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind}: a library item is one of {', '.join(KINDS)}")
    if item_id in p["library"]:
        raise ValueError(f"{item_id} is already in the library")
    it = {"id": item_id, "kind": kind, "name": name or item_id, "description": "", "descriptions": {}, "versions": [],
          "approved": None, "locked": False, "notes": []}
    it.update(fields)
    p["library"][item_id] = it
    return it


def get_scene(p, scene_id):
    for sc in p["scenes"]:
        if sc["id"] == str(scene_id):
            return sc
    raise KeyError(f"no scene {scene_id}")


def add_scene(p, scene_id, **fields):
    sid = str(scene_id)
    if any(sc["id"] == sid for sc in p["scenes"]):
        raise ValueError(f"scene {sid} already exists")
    sc = {"id": sid, "title": "", "place": "", "light": "", "lines": "", "notes": "", "locked": False, "shots": []}
    sc.update(fields)
    p["scenes"].append(sc)
    return sc


# The why of a scene and a shot (plan section 25, step 7b; decision 9): the owner's own reasons, one line each. Additive and
# optional: a project made before has none and stays as it is, and an empty box takes the word away. They are shown in
# Story, on the Board and in Edit the shot, and given to Direct and to Plan with AI as the reasons to direct by. They are
# never compiled into a prompt (compile reads none of them): what a scene is for is not a picture.
WHY_CHARS = 200
SCENE_WHY = ("intent", "turn", "colour_note")
WHY_WORD = {"intent": "What this scene is for", "turn": "The turn", "colour_note": "Colour note", "purpose": "Why this shot"}


def _why(key, value):
    """One why, on one line: said, never cut short in silence (as Sound, step 1)."""
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{WHY_WORD[key]} is one line of words")
    s = " ".join(str(value or "").split())
    if len(s) > WHY_CHARS:
        raise ValueError(f"{WHY_WORD[key]} is {len(s)} characters; it holds {WHY_CHARS}. Shorten it.")
    return s


def set_scene_why(p, scene_id, fields):
    """What a scene is for, the beat where it turns, and the colour it should hold (shown beside the colour match in the
    Cut). Only the words sent change; everything is checked before anything is written. -> the scene's three, "" for none."""
    sc = get_scene(p, scene_id)
    if not isinstance(fields, dict):
        raise ValueError("what to change in the scene could not be read")
    new = {k: _why(k, fields[k]) for k in SCENE_WHY if k in fields}
    for k, v in new.items():
        if v:
            sc[k] = v
        else:
            sc.pop(k, None)
    return {k: sc.get(k, "") for k in SCENE_WHY}


def why_count(p):
    """How many whys the owner has written: each scene's intent, turn and colour note, and each shot's purpose. A new
    plan replaces them with the scenes and shots, and its dialog says how many."""
    return (sum(1 for sc in p.get("scenes") or [] for k in SCENE_WHY if str(sc.get(k) or "").strip())
            + sum(1 for sh in (p.get("shots") or {}).values() if str(sh.get("purpose") or "").strip()))


def add_shot(p, shot_id, scene_id, **fields):
    """A shot is one generated clip. `cuts` are the timed camera set-ups inside it; `uses` the library items with their job."""
    if shot_id in p["shots"]:
        raise ValueError(f"shot {shot_id} already exists")
    join = fields.get("join", "cut")
    if join not in JOINS:
        raise ValueError(f"unknown join {join}: use one of {', '.join(JOINS)}")
    for u in fields.get("uses") or []:
        if u.get("item") not in p["library"]:
            raise KeyError(f"{shot_id} uses {u.get('item')}, which is not in the library")
    sc = get_scene(p, scene_id)
    sh = {"id": shot_id, "scene": sc["id"], "title": "", "action": "", "length_s": 5.0, "mode": "first_frame", "cuts": [],
          "uses": [], "lines": [], "narration": [], "sound": "", "music": "", "join": "cut", "seed": None,
          "still": {"versions": [], "approved": None}, "takes": [], "kept": None}
    sh.update(fields)
    p["shots"][shot_id] = sh
    sc["shots"].append(shot_id)
    return sh


def binned(p, kind):
    """The ids in the project's bin (trash.py): "items", "scenes", "shots", and "versions", "takes", "stills" as
    "<owner>:<n>". A new id or number never takes one of them, so a restore never finds its name taken."""
    b = p.get("binned")
    v = b.get(kind) if isinstance(b, dict) else None
    return {x for x in v if isinstance(x, str)} if isinstance(v, list) else set()


def binned_numbers(p, kind, owner):
    """The numbers of `owner`'s versions, takes or stills that are in the bin."""
    out = []
    for x in binned(p, kind):
        o, _, n = x.rpartition(":")
        if o == owner and n.isdigit():
            out.append(int(n))
    return out


def film_order(p):
    return [sid for sc in p["scenes"] for sid in sc["shots"] if sid in p["shots"]]


SHOT_SIZES = ("EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU")
SHOT_S = (3.0, 15.0)
SHOT_CUTS = 3
DIRECTION_KEYS = ("landmark", "exit", "check")
DIRECTION_CHARS = 240
MOMENTS_PER_CUT = 8  # timed beats inside one camera cut: H3 keeps one continuous shot and does each at its time
SOUND_CHARS = 400  # a shot's Sound and Music each hold this many characters; more is refused, never cut (Phase 2, step 1)
# A cut's Camera holds one move with its speed, where it starts and where it stops (plan section 25, step 5a: it held 120,
# cut short in silence; Direct the shot writes the move here). More is refused, never cut.
CAMERA_CHARS = 200
# How it looks (plan section 25, step 5a): an optional box per cut, `cuts[i].look`, for what is seen standing still (depth,
# light, air, texture). Compiled after the detail sentences and before the place, only when it holds words.
CUT_LOOK_CHARS = 400
CLIP_FRAMES, CLIP_FPS = 362, 24  # the most one clip holds (MiniMax H3), and its frame rate
CARRIED_FRAMES = {"motion": 22, "motion_sound": 39}  # the frames a carried clip takes over from the clip before (cut.CARRY_FRAMES)
_EYE_LEVEL = re.compile(r"^(?:at )?eye[- ]level\b[\s,;:.-]*", re.I)


def cut_angle(cut):
    """The camera angle a plan gives a cut, when it is not eye level: the cut's own `angle`, or what follows the size in
    its `framing` ("MS, low angle" -> "low angle"; "CU, eye level, from inside the mouth" -> "from inside the mouth").
    "" for eye level, which is how a frame is drawn when nothing is said. (compile.angle_of is this.)"""
    a = cut.get("angle")
    if a is None:
        m = re.match(r"\s*([A-Za-z]+)\s*[,;:\u2013\u2014-]\s*(.+)$", str(cut.get("framing") or ""))
        a = m.group(2) if m and m.group(1).upper() in SHOT_SIZES else ""
    a = " ".join(str(a or "").split()).strip(" .,;:")
    return _EYE_LEVEL.sub("", a).strip(" .,;:")


def planned_angle(cut):
    """The angle a plan gives a cut, for advice only (the sacred-figure note): cut_angle, and also the old app's middle
    dot between the size and the angle ("MS · low" -> "low"; a film imported from the old app keeps its framings so).
    The prompt is not built from this: compile.angle_of stays cut_angle, so no built text moves (the one_source_guard
    pin builds the imported ep01 fixture). The local trial of step 5 (2026-11-27) found the low angles on Kesari unread."""
    a = cut_angle(cut)
    if a or str(cut.get("angle") or "").strip():  # an empty angle hides nothing; "eye level" set on the cut does (safety review N7)
        return a
    f = str(cut.get("framing") or "")
    m = re.match(r"\s*([A-Za-z]+)\s*·\s*(.+)$", f)
    if m and m.group(1).upper() in SHOT_SIZES:
        return cut_angle({"angle": m.group(2)})
    # an angle said before the size: "high wide, looking down through the canopy" (ep01 C04; page review 8)
    m = re.match(r"\s*(low|high)(?:[- ]angle)?\s+([A-Za-z]+)", f, re.I)
    if m and (m.group(2).lower() in ("wide", "medium", "close", "long", "full", "extreme") or m.group(2).upper() in SHOT_SIZES):
        return m.group(1).lower()
    return ""


def longest_shot_s(p, shot_id):
    """How long this shot can be and still fit one clip, in half seconds: 15 s, less the frames a carried clip takes
    over from the clip before (they play first, and are cut off again in the Cut)."""
    sh = p["shots"][shot_id]
    order = film_order(p)
    carried = CARRIED_FRAMES.get(sh.get("join"), 0) if shot_id in order and order.index(shot_id) > 0 else 0
    return min(SHOT_S[1], int((CLIP_FRAMES - carried) / float(CLIP_FPS) * 2) / 2.0)


def edit_shot(p, shot_id, fields):
    """Change a shot by hand: its length, its cuts (when each starts, the framing, the camera angle, the camera, what
    happens), how the shot opens, the spoken lines, the narration, the sound, and why it is in the film (`purpose`, never
    compiled). Everything is checked first; nothing is
    saved when one part is wrong. Pictures and clips already made are not touched: the new wording is used from the next
    run on. What a plan gave and the request does not speak of is kept: a cut's angle (a cut sent without `angle` keeps
    the one it had), a line's off-screen mark (sent as `off_screen` on the line)."""
    sh = p["shots"][shot_id]
    clean = lambda s, n=400: " ".join(str(s or "").split())[:n]
    # the shape of what came is checked before anything is read from it: a request can carry anything
    if not isinstance(fields, dict):
        raise ValueError("what to change in the shot could not be read")
    if "narration" in fields and (not isinstance(fields["narration"] or [], (list, tuple)) or any(not isinstance(n, str) for n in fields["narration"] or [])):
        raise ValueError("narration is a list of sentences")
    if "lines" in fields and (not isinstance(fields["lines"] or [], (list, tuple)) or any(not isinstance(l, dict) for l in fields["lines"] or [])):
        raise ValueError("spoken lines are a list, each with who says it and the words")
    if fields.get("cuts") is not None and (not isinstance(fields["cuts"], (list, tuple)) or any(not isinstance(c, dict) for c in fields["cuts"])):
        raise ValueError(f"a shot has one to {SHOT_CUTS} cuts, each with its framing and what happens")
    new = {}
    length = float(sh.get("length_s") or 5)
    if "length_s" in fields:
        try:
            length = round(float(fields["length_s"]) * 2) / 2
        except (TypeError, ValueError, OverflowError):
            raise ValueError("the shot's length is a number of seconds") from None
        longest = longest_shot_s(p, shot_id)
        if not SHOT_S[0] <= length <= longest:
            if longest < SHOT_S[1] and length <= SHOT_S[1]:
                raise ValueError(f"this shot carries on from the clip before, whose last frames play first in its clip, so it can be {longest:g} seconds at most. "
                                 "Shorten it, or set its join to Cut.")
            raise ValueError(f"a shot is between {SHOT_S[0]:g} and {SHOT_S[1]:g} seconds (one clip)")
        new["length_s"] = length
    if "opens" in fields:  # one sentence: what is seen at the shot's first moment, before anything moves. The still is made from it.
        new["opens"] = clean(fields["opens"], 300)
    if "purpose" in fields:  # why the shot is in the film (step 7b): the owner's, never compiled; an older page sends none and it stays
        new["purpose"] = _why("purpose", fields["purpose"])
    if "direction" in fields:
        direction = fields["direction"]
        if not isinstance(direction, dict) or set(direction).difference(DIRECTION_KEYS):
            raise ValueError("Direction notes can describe the landmark, exit and visual check.")
        clean_notes = dict(sh.get("direction") or {})
        for key, value in direction.items():
            if not isinstance(value, str) or len(value) > DIRECTION_CHARS:
                raise ValueError(f"The {key} note must be text of at most {DIRECTION_CHARS} characters.")
            words = " ".join(value.split())
            if words:
                clean_notes[key] = words
            else:
                clean_notes.pop(key, None)
        new["direction"] = clean_notes
    for k in ("title", "sound", "music"):
        if k in fields:
            n = len(" ".join(str(fields[k] or "").split()))
            if k != "title" and n > SOUND_CHARS:  # said, never cut short in silence (Temple pond S01's Sound, cut at 400 on 23 Nov)
                raise ValueError(f"{k.title()} is {n} characters; it holds {SOUND_CHARS}. Shorten it.")
            new[k] = clean(fields[k])
    if "narration" in fields:
        new["narration"] = [clean(n, 300) for n in fields["narration"] or [] if clean(n)]
    if "lines" in fields:
        lines = []
        for l in fields["lines"] or []:
            who, said = clean(l.get("speaker"), 60), clean(l.get("text"), 300)
            if not who or not said:
                raise ValueError("a spoken line needs who says it and the words")
            # a voice from off screen (a script's V.O. or O.S.) stays one: the clip words it as a voiceover
            lines.append(dict({"speaker": who, "text": said, "delivery": clean(l.get("delivery"), 80)}, **({"off_screen": True} if l.get("off_screen") else {})))
        if len({l["speaker"].lower() for l in lines}) > 1:
            raise ValueError("one speaker per shot: put the other speaker's line in the next shot")
        new["lines"] = lines
    cuts = fields.get("cuts", None)
    if cuts is not None:
        if not 1 <= len(cuts) <= SHOT_CUTS:
            raise ValueError(f"a shot has one to {SHOT_CUTS} cuts")
        out, last, was = [], -1.0, sh.get("cuts") or []
        for i, c in enumerate(cuts):
            try:
                start = round(float(c.get("start") or 0), 1)
            except (TypeError, ValueError):
                raise ValueError(f"cut {i + 1}: when it starts is a number of seconds") from None
            size = str(c.get("size") or "").upper()
            if size not in SHOT_SIZES:
                raise ValueError(f"cut {i + 1}: choose the framing from {', '.join(SHOT_SIZES)}")
            if (i == 0 and start != 0) or start <= last or start >= length:
                raise ValueError(f"cut {i + 1} starts at {start:g} s: the first cut starts at 0, each later one after the one before, and all inside the shot's {length:g} s")
            if len(" ".join(str(c.get("action") or "").split())) > ACTION_CHARS:  # said, never cut short in silence
                raise ValueError(f"the words of cut {i + 1} are {ACTION_CHARS} characters at most")
            if not clean(c.get("action")):
                raise ValueError(f"cut {i + 1} needs what happens in it")
            for key, word, most in (("camera", "camera", CAMERA_CHARS), ("look", "How it looks", CUT_LOOK_CHARS)):
                n = len(" ".join(str(c.get(key) or "").split()))
                if n > most:  # said, never cut short in silence
                    raise ValueError(f"Cut {i + 1}'s {word} is {n} characters; it holds {most}. Shorten it.")
            # How it looks: the words sent; a cut sent without the key (an older page) keeps what it had. Empty is none.
            look = clean(c.get("look"), CUT_LOOK_CHARS) if "look" in c else (clean(was[i].get("look"), CUT_LOOK_CHARS) if i < len(was) else "")
            # the camera angle: the one sent; a cut sent without one keeps the angle it had (the plan's). Eye level is no angle.
            angle = cut_angle({"angle": clean(c.get("angle"), 80)}) if "angle" in c else (cut_angle(was[i]) if i < len(was) else "")
            out.append(dict({"start": start, "size": size, "framing": f"{size}, {angle}" if angle else size, "camera": clean(c.get("camera"), CAMERA_CHARS) or "static",
                             "subject": clean(c.get("subject"), 60), "action": clean(c.get("action"), ACTION_CHARS)}, **({"angle": angle} if angle else {}),
                            **({"look": look} if look else {})))
            last = start
        for i, c in enumerate(out):
            c["end"] = out[i + 1]["start"] if i + 1 < len(out) else length
        for i, (c, sent) in enumerate(zip(out, cuts)):
            # moments: timed beats inside one camera cut ("At about 3 seconds, she closes her eyes"), never a cut of their own
            ms = sent.get("moments") or []
            if not isinstance(ms, (list, tuple)) or any(not isinstance(m, dict) for m in ms):
                raise ValueError(f"cut {i + 1}: its moments are a list, each with a time and what happens")
            if len(ms) > MOMENTS_PER_CUT:
                raise ValueError(f"cut {i + 1} has {len(ms)} moments: {MOMENTS_PER_CUT} at most in one camera cut")
            got, prev = [], c["start"]
            for k, m in enumerate(ms):
                try:
                    at = round(float(m.get("at")), 1)
                except (TypeError, ValueError, OverflowError):
                    raise ValueError(f"cut {i + 1}, moment {k + 1}: when it happens is a number of seconds") from None
                if at != at or at in (float("inf"), float("-inf")):
                    raise ValueError(f"cut {i + 1}, moment {k + 1}: when it happens is a number of seconds")
                if not prev < at < c["end"]:
                    raise ValueError(f"cut {i + 1}, moment {k + 1} is at {at:g} s: a moment happens inside its camera cut "
                                     f"({c['start']:g} to {c['end']:g} s), each after the one before")
                if len(" ".join(str(m.get("action") or "").split())) > ACTION_CHARS:
                    raise ValueError(f"the words of cut {i + 1}, moment {k + 1} are {ACTION_CHARS} characters at most")
                if not clean(m.get("action")):
                    raise ValueError(f"cut {i + 1}, moment {k + 1} needs what happens in it")
                got.append({"at": at, "action": clean(m.get("action"), ACTION_CHARS)})
                prev = at
            if got:
                c["moments"] = got
        new["cuts"] = out
        new["action"] = out[0]["action"]
    elif "length_s" in new and sh.get("cuts"):
        if any(float(c.get("start") or 0) >= length for c in sh["cuts"]):
            raise ValueError(f"a cut starts after {length:g} s: move or remove it before shortening the shot")
        if any(float(m.get("at") or 0) >= length for m in sh["cuts"][-1].get("moments") or []):
            raise ValueError(f"a moment happens after {length:g} s: move or remove it before shortening the shot")
        sh["cuts"][-1]["end"] = length
    cont = _continuity_fields(p, sh, fields)  # checked before anything is written, like the rest
    sh.update(new)
    if "direction" in new and not new["direction"]:
        sh.pop("direction", None)
    if "opens" in new and not new["opens"]:
        sh.pop("opens", None)  # emptied: the still is described by the first cut's action again
    if "purpose" in new and not new["purpose"]:
        sh.pop("purpose", None)  # emptied: nothing empty is kept in the file
    _put_continuity(sh, cont)
    return sh


def set_quiet(p, shot_id, rules, quiet=True):
    """Not for this shot: the craft notes (continuity.CRAFT) the owner has judged for this shot, kept as a list of codes
    on the shot (`quiet`). Additive: nothing else reads it, no prompt changes, and edit_shot leaves it as it is, so an
    older Save keeps it. `quiet` False says them again. -> the shot's list."""
    from . import continuity as CT  # here: continuity reads this module
    sh = _shot(p, shot_id)
    if not isinstance(rules, (list, tuple)) or any(r not in CT.CRAFT for r in rules):
        raise ValueError(f"only a craft note can be quieted for a shot: {', '.join(CT.CRAFT)}")
    have = [r for r in CT.quiet_of(p, shot_id) if not (not quiet and r in rules)]
    have += [r for r in rules if quiet and r not in have]
    if have:
        sh["quiet"] = [r for r in CT.CRAFT if r in have]
    else:
        sh.pop("quiet", None)
    return list(sh.get("quiet") or [])


LOOK_CHARS, STATE_CHARS, PATH_CHARS = 80, 300, 200
# a cut's action: a reference clip is directed in words (2026-11-20), and the approved S02 of The Red Kite is about 480
ACTION_CHARS = 1000
# Which way a person faces and how the camera sees them (Edit the shot; a reference clip has no still to fix it). One
# value, or several in order joined by "then": "away from the camera then frame left".
FACINGS = ("frame left", "frame right", "toward the camera", "away from the camera")
VIEWS = ("front", "three-quarter", "side", "back", "three-quarter back")


def facing_parts(words, allowed, what):
    """"away from the camera then frame left" -> ["away from the camera", "frame left"]; ValueError on a word not offered."""
    parts = [" ".join(x.split()).lower() for x in re.split(r"\s*(?:,\s*)?\bthen\b\s*", " ".join(str(words or "").split())) if x.strip()]
    bad = [x for x in parts if x not in allowed]
    if bad:
        raise ValueError(f"{what} is one of {', '.join(allowed)}, or several of them joined by \"then\" (not \"{bad[0]}\")")
    return parts


def _continuity_fields(p, sh, fields):
    """The continuity part of Edit the shot, checked: `sides` {item: left | right | ""}, `looks` {item: words},
    `crosses_line` (true or false), `states` {thing: its state as the shot opens}, `ends` [items whose earlier state ends
    here], `facing` and `views` {person: FACINGS / VIEWS words, "then" between them}, `paths` {person or thing: free words
    on how it moves}, `hands` {person: {"right": thing, "left": thing}}. Each item must be one of the shot's people or things (any version of them). -> what to write, by base id."""
    lib = p["library"]
    clean = lambda s, n: " ".join(str(s or "").split())[:n].rstrip(".")
    in_shot = {base_of(p, u["item"]): u for u in sh.get("uses") or [] if u.get("role") in IN_A_SHOT and u.get("item") in lib}

    def mine(i, what):
        if not isinstance(i, str) or i not in lib or base_of(p, i) not in in_shot:
            raise ValueError(f"{what}: {lib[i]['name'] if isinstance(i, str) and i in lib else i} is not in this shot. Add them first (Who is in it).")
        return base_of(p, i)
    out = {}
    for k in ("sides", "looks", "states", "facing", "views", "paths", "hands"):
        if k in fields and fields[k] is not None and not isinstance(fields[k], dict):
            raise ValueError(f"{k} is a list of who and what, each with its words")
    for k, allowed, what in (("facing", FACINGS, "Facing"), ("views", VIEWS, "How the camera sees them")):
        if fields.get(k) is not None:
            got = {}
            for i, v in fields[k].items():
                b = mine(i, what)
                if lib[b]["kind"] != "person":
                    raise ValueError(f"{what}: {lib[b]['name']} is a thing; a thing's movement goes in its path")
                parts = facing_parts(v, allowed, f"{what} for {lib[b]['name']}")
                if parts:
                    got[b] = " then ".join(parts)
            out[k] = got
    if fields.get("paths") is not None:
        out["paths"] = {mine(i, "Path"): clean(v, PATH_CHARS) for i, v in fields["paths"].items() if clean(v, PATH_CHARS)}
    if fields.get("hands") is not None:  # what each hand holds as the shot opens: {person: {"right": thing, "left": thing}} (The Red Kite, H1)
        hands = {}
        for i, v in fields["hands"].items():
            b = mine(i, "In the hands")
            if lib[b]["kind"] != "person":
                raise ValueError(f"In the hands: {lib[b]['name']} is a thing; only a person holds something in a hand")
            if not isinstance(v, dict):
                raise ValueError(f"In the hands of {lib[b]['name']}: one thing for the right hand and one for the left")
            got = {}
            for side in ("right", "left"):
                t = v.get(side)
                if not t:
                    continue
                tb = mine(t, f"In {lib[b]['name']}'s {side} hand")
                if lib[tb]["kind"] != "object":
                    raise ValueError(f"In {lib[b]['name']}'s {side} hand: {lib[tb]['name']} is not a thing")
                got[side] = tb
            if got.get("right") and got.get("right") == got.get("left"):
                raise ValueError(f"{lib[b]['name']} holds {lib[got['right']]['name']} in one hand: choose it for the right hand or the left")
            if got:
                hands[b] = got
        out["hands"] = hands
    if fields.get("sides") is not None:
        sides = {}
        for i, side in fields["sides"].items():
            b, side = mine(i, "Side of the frame"), str(side or "").strip().lower()
            if side not in ("", "left", "right"):
                raise ValueError(f"the side of the frame for {lib[b]['name']} is left, right, or not said")
            if side:
                sides[b] = side
        out["sides"] = sides
    if fields.get("looks") is not None:
        out["looks"] = {mine(i, "Looks"): clean(v, LOOK_CHARS) for i, v in fields["looks"].items() if clean(v, LOOK_CHARS)}
    if fields.get("states") is not None:
        states = {}
        for i, v in fields["states"].items():
            b = mine(i, "State as the shot opens")
            if lib[b]["kind"] != "object":
                raise ValueError(f"{lib[b]['name']} is a person: a person's state is a version of their picture (Which version)")
            states[b] = clean(v, STATE_CHARS)
        out["states"] = states
    if "crosses_line" in fields:
        out["crosses_line"] = bool(fields["crosses_line"])
    if fields.get("ends") is not None:
        if not isinstance(fields["ends"], (list, tuple)):
            raise ValueError("whose earlier state ends here is a list")
        out["ends"] = {mine(i, "The earlier state ends here") for i in fields["ends"]}
    out["_uses"] = in_shot
    return out


def _put_continuity(sh, cont):
    uses = cont.pop("_uses")
    for k in ("sides", "looks", "facing", "views", "paths", "hands"):
        if k in cont:
            if cont[k]:
                sh[k] = cont[k]
            else:
                sh.pop(k, None)
    if "crosses_line" in cont:
        if cont["crosses_line"]:
            sh["crosses_line"] = True
        else:
            sh.pop("crosses_line", None)
    for b, words in (cont.get("states") or {}).items():
        old = uses[b].get("job")
        if " ".join(str(old or "").split())[:STATE_CHARS].rstrip(".") == words:
            continue  # unchanged: the owner's words stay as they were written (and no empty job is added)
        uses[b]["job"] = words
    if "ends" in cont:
        for b, u in uses.items():
            if b in cont["ends"]:
                u["exit"] = True
            else:
                u.pop("exit", None)


def remove_shot(p, shot_id):
    """Take a shot out of the film. Only a shot with nothing made is removed: a shot that has a still, a layout or a clip is
    refused, so nothing made is ever lost this way (a drawn layout counts too). The clip after it starts on a cut."""
    sh = p["shots"][shot_id]
    if sh["still"]["versions"] or sh["takes"] or (sh.get("layout") or {}).get("versions"):
        raise ValueError(f"{shot_id} has a still, a layout or a clip. Nothing made is removed this way: a shot can only be taken out before anything is made for it.")
    order = film_order(p)
    i = order.index(shot_id)
    if i + 1 < len(order) and p["shots"][order[i + 1]].get("join", "cut") != "cut":
        p["shots"][order[i + 1]]["join"] = "cut"
    sc = get_scene(p, sh["scene"])
    sc["shots"].remove(shot_id)
    gone_scene = None
    if not sc["shots"]:
        p["scenes"].remove(sc)
        gone_scene = sc["id"]
    del p["shots"][shot_id]
    return {"shot": shot_id, "scene_removed": gone_scene}


# ---------------------------------------------------------------- changing a film after something is made for it
# A new plan is refused once a shot has a still or a clip (story.apply_plan): it would leave them without a shot. These
# three change the film in place instead. They change words only: no picture, still or clip is touched, removed or
# made, and links.py then says what no longer stands. (Not here: splitting a shot, moving a shot, another place or light.)
_SHOT_ID = re.compile(r"^(.*?)(\d+)$")
IN_A_SHOT = ("person", "object")  # the roles chosen for a shot by hand; its place comes with its scene


def next_shot_id(p, like=None):
    """The next free shot id in the film's own numbering: S08 in a film the Studio planned (S01 to S07), C29 in one that
    was brought in (C01 to C28). `like`: a shot whose numbering is followed. One past the highest number in use.
    The ids of removed shots that still have drafts of words (`word_drafts`, kept at project level by shot id) are in use
    too, so a new shot never shows another shot's paid words as its own (the joint review of section 25)."""
    taken = set(p["shots"]) | binned(p, "shots") | set(p.get("word_drafts") or {})  # a shot in the bin keeps its id
    found = [m for m in (_SHOT_ID.match(str(i)) for i in taken) if m]
    m = _SHOT_ID.match(str(like or ""))
    if not m and found:  # the shot it follows has no number: the numbering most of the film uses
        prefixes = [x.group(1) for x in found]
        m = next(x for x in found if x.group(1) == max(set(prefixes), key=prefixes.count))
    prefix, width = (m.group(1), len(m.group(2))) if m else ("S", 2)
    n = max([int(x.group(2)) for x in found if x.group(1) == prefix] or [0]) + 1
    while f"{prefix}{n:0{width}d}" in taken:
        n += 1
    return f"{prefix}{n:0{width}d}"


def insert_shot(p, after_id, fields=None):
    """A new shot after `after_id`, in its scene, with the next free id. It takes the place of the shot it follows and
    has one cut; nobody is in it yet (set_uses), its join is a cut, and nothing is made for it.
    `fields`: action (what happens: needed), and optionally size, angle, camera, length_s, title, opens, sound, music,
    lines, narration, checked as edit_shot checks them. When one part is wrong nothing is added.
    -> {"shot": the new id, "after", "scene", "carried": the shot after it when that one was set to carry on from
    `after_id` (it now follows the new shot), "note": that, in a sentence, or ""}."""
    if fields is not None and not isinstance(fields, dict):
        raise ValueError("What the new shot holds could not be read: say what happens in it, and if you like its framing, length and camera.")
    fields = dict(fields or {})
    for k in ("action", "size", "angle", "camera", "subject", "title", "opens", "sound", "music"):
        if fields.get(k) is not None and not isinstance(fields[k], str):
            raise ValueError(f"The new shot's {k} has to be words.")
    after = _shot(p, after_id)
    sc = get_scene(p, after["scene"])
    action = " ".join(str(fields.get("action") or "").split())
    if not action:
        raise ValueError("Say what happens in the new shot: one sentence is enough.")
    order = film_order(p)
    nxt = order[order.index(after_id) + 1] if after_id in order and order.index(after_id) + 1 < len(order) else None
    carried = nxt if nxt and p["shots"][nxt].get("join", "cut") != "cut" else None
    new_id = next_shot_id(p, after_id)
    # who is in view when it starts is a list from the start (nobody yet), so whoever is added is in view until said otherwise
    add_shot(p, new_id, sc["id"], uses=[dict(u) for u in after.get("uses") or [] if u.get("role") == "place"][:1], join="cut", first=[])
    sc["shots"].remove(new_id)
    sc["shots"].insert(sc["shots"].index(after_id) + 1, new_id)
    cut = {"start": 0, "size": str(fields.get("size") or "MS"), "camera": fields.get("camera"), "subject": fields.get("subject"), "action": action}
    if "angle" in fields:
        cut["angle"] = fields["angle"]
    try:
        edit_shot(p, new_id, dict({k: fields[k] for k in ("opens", "sound", "music", "lines", "narration") if k in fields},
                                  length_s=fields.get("length_s") or 5, cuts=[cut], title=fields.get("title") or ((action[:57] + "...") if len(action) > 60 else action)))
    except Exception:  # one part was wrong: the film is as it was
        sc["shots"].remove(new_id)
        del p["shots"][new_id]
        raise
    note = (f"{carried} was set to carry on from {after_id}'s clip. It now follows {new_id}, so it carries on from {new_id}'s clip: "
            f"make {new_id}'s clip first, or set {carried}'s join to Cut.") if carried else ""
    return {"shot": new_id, "after": after_id, "scene": sc["id"], "carried": carried, "note": note}


def _alone(p, item_id):
    """The item whose own picture shows this one alone: a picture of a character in a place gives way to the character's own,
    and so does a three-view sheet, whose several views are for clips made from reference pictures (as blocking.frame_items)."""
    it = p["library"].get(item_id) or {}
    return it["base"] if (it.get("refs_plan") or it.get("turnaround")) and it.get("base") in p["library"] else item_id


def _shot(p, shot_id):
    """The shot with this id. An id that is not a word (a request can carry anything) is said in a sentence."""
    if not isinstance(shot_id, str) or not shot_id:
        raise ValueError("A shot is named by its id, such as S01.")
    return p["shots"][shot_id]


def _trim_blocking(p, shot_id, drop_empty=False):
    """A shot's blocking keeps boxes (`boxes`) only for who is in its first frame now. A box is kept by character (the
    base of the folder), as compile._blocked_still reads it: one kept under another version of someone who is in view stays.
    The box of someone who is still in the shot and now comes in later is not thrown away: its numbers were placed by
    hand. It is set aside in the blocking's `later` (the still's plan, the preview and the Blocking page read `boxes`
    only, so it is in no picture), and it comes back, as it was, when they are put back in view. The box of someone
    taken out of the shot goes. A blocking written before `later` existed has none and reads as it always did.
    `drop_empty` (set_uses, when people are taken out of the shot): a blocking with nothing at all left in it goes, and
    the still is described in words again. Saying who comes in later never takes a blocking away."""
    sh = p["shots"][shot_id]
    bl = sh.get("blocking")
    if not isinstance(bl, dict):
        return
    lib = p["library"]
    there = _in_view(p, sh)
    in_shot = {base_of(p, u["item"]) for u in sh.get("uses") or [] if u.get("role") in IN_A_SHOT and u.get("item") in lib}
    keep = lambda i: i in lib and base_of(p, i) in there
    waits = lambda i: i in lib and base_of(p, i) in in_shot and base_of(p, i) not in there
    was = bl.get("boxes") or {}
    aside = bl.get("later") if isinstance(bl.get("later"), dict) else {}
    boxes = {i: b for i, b in was.items() if keep(i)}
    for i, b in aside.items():  # back in view: the box they had, unless one was made for them since
        if keep(i) and not any(base_of(p, k) == base_of(p, i) for k in boxes):
            boxes[i] = b
    later = {i: b for i, b in aside.items() if waits(i)}
    later.update({i: b for i, b in was.items() if waits(i)})
    bl["boxes"] = boxes
    if later:
        bl["later"] = later
    else:
        bl.pop("later", None)
    if isinstance(bl.get("out"), list):
        bl["out"] = [i for i in bl["out"] if keep(i)]
        if not bl["out"]:
            del bl["out"]
    if drop_empty and not bl["boxes"] and not bl.get("frame") and not bl.get("out") and not later:
        del sh["blocking"]


def _names(p, ids):
    names = [p["library"][i]["name"] if i in p["library"] else i for i in ids]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def set_uses(p, shot_id, items, force=False, **also):
    """Who and what is in a shot: its people and things, as Library ids. The shot's place stays as it is.
    Whoever stays keeps their place in the shot's order; whoever is new comes after them, and is in view when the shot
    starts (when the shot keeps such a list: set_first says otherwise). Whoever is taken out also leaves the first-frame
    list and the blocking. Another version of someone who is in the shot takes that one's place: in the order, in the
    list and in the blocking, as swap_use does it (and like Which version, it is not refused).
    `first=` (a list, or None for everyone) is who is in view, as set_first takes it: the dialog sends both, and they are
    written as one change, so someone added as coming in later is never called in view in between.
    A change of who is in view that this makes (someone put back into the shot and into view) is written to the shot's
    `first_log` as set_first writes it, so a still or a clip made without them in view says so (links._view_reasons).
    Taking out someone the kept take was made with is refused unless `force`: the take is kept
    either way, and then reads Needs redoing. Nothing is made or removed: links.py marks what no longer stands.
    -> {"shot", "added": [ids], "removed": [ids], "swapped": [[old id, new id]], "notes": [sentences]}."""
    sh, lib = _shot(p, shot_id), p["library"]
    if not isinstance(items, (list, tuple)) or any(not isinstance(i, str) for i in items):
        raise ValueError("Who is in a shot is a list of Library items.")
    want, by_base = list(dict.fromkeys(items)), {}
    for i in want:
        if i not in lib:
            raise KeyError(f"{i} is not in the Library")
        it = lib[i]
        if it["kind"] == "place":
            raise ValueError(f"{it['name']} is a place. A shot keeps the place it has: only people and things are chosen here.")
        if it["kind"] not in IN_A_SHOT:
            raise ValueError(f"{it['name']} is a voice card. A voice is found by its speaker's name: it is not chosen for a shot.")
        if base_of(p, i) in by_base:
            raise ValueError(f"{it['name']} is chosen twice, as two versions from one folder. A shot uses one version of each character and thing.")
        by_base[base_of(p, i)] = i
    was = [u["item"] for u in sh["uses"] if u.get("role") in IN_A_SHOT]
    view_was = _in_view(p, sh)
    # another version of someone who is in the shot is not one taken out and one added: it takes the other's place (as swap_use)
    was_base = {base_of(p, i): i for i in was if i in lib}
    swaps = {was_base[b]: i for b, i in by_base.items() if b in was_base and was_base[b] != i}
    gone, added = [i for i in was if i not in want and i not in swaps], [i for i in want if i not in was and i not in swaps.values()]
    kept = next((t for t in sh["takes"] if t["n"] == sh.get("kept")), None)
    held = [i for i in gone if i in (((kept or {}).get("inputs") or {}).get("items") or {})]
    if held and not force:
        one = len(held) == 1
        raise ValueError(f"{shot_id}'s kept take was made with {_names(p, held)} in the shot. Nothing was changed. To take {'this one' if one else 'them'} out all the same, "
                         f"tick the box that says so: the take is kept, and then reads Needs redoing.")
    for u in sh["uses"]:
        if u.get("role") in IN_A_SHOT and u["item"] in swaps:
            u["item"] = swaps[u["item"]]  # in the same place in the shot's order
    sh["uses"] = [u for u in sh["uses"] if u.get("role") not in IN_A_SHOT or u["item"] in want] + [{"item": i, "role": lib[i]["kind"], "job": ""} for i in added]
    if isinstance(sh.get("first"), list):  # by character: the list names the version in use now
        still = [by_base[b] for b in dict.fromkeys(base_of(p, i) for i in sh["first"] if i in lib) if b in by_base]
        sh["first"] = still + [i for i in added if i not in still]
    if view_was != _in_view(p, sh):  # as set_first writes it: who was in view before this change
        sh["first_log"] = ((sh.get("first_log") or []) + [{"at": _now(), "was": sorted(view_was)}])[-VIEW_LOG:]
    notes = []
    if isinstance(sh.get("blocking"), dict):
        bl = sh["blocking"]
        for old, new in swaps.items():  # the version chosen now stands where the other one stood, at its size
            a, b = _alone(p, old), _alone(p, new)
            boxes = bl.get("boxes") or {}
            if a != b and a in boxes and b not in boxes:
                boxes[b] = boxes.pop(a)
            if a != b and isinstance(bl.get("out"), list):
                bl["out"] = [b if i == a else i for i in bl["out"]]
            later = bl.get("later") if isinstance(bl.get("later"), dict) else {}
            if a != b and a in later and b not in later:
                later[b] = later.pop(a)
        _trim_blocking(p, shot_id, drop_empty=True)
    if "first" in also:
        set_first(p, shot_id, also["first"])
    if isinstance(sh.get("blocking"), dict):
        # only whoever is in the first frame needs a box: someone added as coming in later is in no still
        view, boxes = _in_view(p, sh), sh["blocking"].get("boxes") or {}
        bare = [i for i in added if base_of(p, i) in view and _alone(p, i) not in boxes]
        if bare:
            notes.append(f"{shot_id} has a blocking, and {_names(p, bare)} {'has' if len(bare) == 1 else 'have'} no box in it yet. Open Blocking and propose it again.")
    return {"shot": shot_id, "added": added, "removed": gone, "swapped": [[old, new] for old, new in swaps.items()], "notes": notes}


VIEW_LOG = 30  # the changes of who is in view that a shot remembers


def set_first(p, shot_id, items):
    """Who and what is in view when a shot starts: some of the shot's people and things, as Library ids. Whoever is not
    on the list comes in later: they are left out of the still, their box in the blocking is set aside until they are in
    view again (_trim_blocking), and the clip says when they come into view. None puts back "everyone" (the shot keeps no list). Words only: nothing is made or removed.
    A change of who is in view (narrower, wider, back to everyone) is written to the shot's `first_log` with the time
    and who was in view before it, so a still or a take made before it can say so (links._view_reasons). A call that
    leaves the same people in view writes nothing there."""
    sh, lib = _shot(p, shot_id), p["library"]
    was = _in_view(p, sh)
    if items is None:
        sh.pop("first", None)
    else:
        if not isinstance(items, (list, tuple)) or any(not isinstance(i, str) for i in items):
            raise ValueError("Who is in view when the shot starts is a list of Library items, or nothing at all for everyone.")
        in_shot = [u["item"] for u in sh["uses"] if u.get("role") in IN_A_SHOT and u.get("item") in lib]
        by_base, there = {base_of(p, i): i for i in in_shot}, set()
        for i in dict.fromkeys(items):
            if i not in lib:
                raise KeyError(f"{i} is not in the Library")
            if base_of(p, i) not in by_base:
                raise ValueError(f"{lib[i]['name']} is not in {shot_id}. Add {lib[i]['name']} to the shot first (Who is in it).")
            there.add(by_base[base_of(p, i)])
        sh["first"] = [i for i in in_shot if i in there]  # in the shot's own order
    if was != _in_view(p, sh):
        sh["first_log"] = ((sh.get("first_log") or []) + [{"at": _now(), "was": sorted(was)}])[-VIEW_LOG:]
    _trim_blocking(p, shot_id)
    return sh


def _in_view(p, sh):
    """The characters and things in view when a shot starts, by character (the base of each one's folder): the shot's list, or everyone."""
    people = {base_of(p, u["item"]) for u in sh.get("uses") or [] if u.get("role") in IN_A_SHOT and u.get("item") in p["library"]}
    if isinstance(sh.get("first"), list):
        people &= {base_of(p, i) for i in sh["first"] if i in p["library"]}
    return people


WORDS_MAX = 900  # the film's look, and the words for one light
# A description that a plan writes, by kind. At the lengths the planner is asked for a person is about 1,600 characters:
# under the old 900 the end of it (the mark they are known by) was cut and nobody was told.
DESC_MAX = {"person": 2000, "place": 1600, "object": 900}


def set_words(p, style=None, places=None, lights=None):
    """The film's look (one sentence, the same in every prompt), and the words for each place and each light.
    They go into pictures and clips made from now on; what is already made is not touched."""
    t = p.setdefault("text", {})
    t.setdefault("style", "")

    def clean(label, s):
        s = " ".join(str(s or "").split())
        if len(s) > WORDS_MAX:
            raise ValueError(f"{label} is {len(s)} characters; keep it under {WORDS_MAX}")
        return s

    if style is not None:
        t["style"] = clean("the look", style)
    for field, given, word in (("places", places, "place"), ("lights", lights, "light")):
        have = t.setdefault(field, {})
        known = {sc.get(word) for sc in p["scenes"] if sc.get(word)} | set(have)
        for k, v in (given or {}).items():
            if k not in known:
                raise KeyError(f"this film has no {word} called {k}")
            have[k] = clean(f"the {word} {k}", v)
    return t


CLIP_FROM = ("still", "references", "still_refs", "prev_refs")


def set_clip_from(p, shot_id, value):
    """What a shot's clip is made from: "still" (its approved still is the first frame; the default), "references"
    (MiniMax H3's Ref2VA from the approved pictures of its place, people and things; no still), "still_refs" (the same
    pictures, opening on the shot's approved still: the still is Picture 1 and is pinned at the clip's first frame) or
    "prev_refs" (the same, opening on the last frame of the shot before's kept take; not for the film's first shot). A
    setting only: nothing made is touched, and a take made another way says it needs redoing (links.clip_state).
    While the film setting open_prev is on, "still" is kept on the shot, so the shot does not follow the film's default."""
    if value not in CLIP_FROM:
        raise ValueError("a shot's clip is made from its still, from reference pictures, from references opening on its still, "
                         "or from references opening on the last frame of the shot before")
    sh = p["shots"][shot_id]
    order = film_order(p)
    if value == "prev_refs" and (shot_id not in order or order.index(shot_id) == 0):
        raise ValueError(f"{shot_id} is the film's first shot: there is no shot before it to open on")
    if value == "still" and not (p.get("settings") or {}).get("open_prev"):
        sh.pop("clip_from", None)
    else:
        sh["clip_from"] = value
    return sh


def set_open_prev(p, on):
    """The film setting "Every shot opens on the last frame of the one before" (settings.open_prev, off by default): every
    shot after the first that has not chosen otherwise starts from references, opening on the last frame of the shot
    before (links.clip_from). Shots that chose are left as they are; nothing made is touched."""
    st = p.setdefault("settings", {})
    if on:
        st["open_prev"] = True
    else:
        st.pop("open_prev", None)
        for sh in p["shots"].values():  # "still" kept only to stand apart from the setting: the default again
            if sh.get("clip_from") == "still":
                sh.pop("clip_from", None)
    return bool(on)


def set_sheets(p, on):
    """The film setting "Make a three-view sheet for every person and thing" (settings.sheets, on unless turned off: an
    absent key is on). On, Make all lists each person's and thing's sheet right after its design, and the Next list points
    to it (links.sheets_on). A setting only: nothing made is touched, and the sheet's own press works either way."""
    st = p.setdefault("settings", {})
    if on:
        st.pop("sheets", None)
    else:
        st["sheets"] = False
    return bool(on)


def set_ref_rate(p, words):
    """The film's frame-rate words for clips from reference pictures (settings.ref_rate), said in their summary: "animated
    on twos, about 12 drawings a second", or your own. Empty takes them away. The clip is made at 24 frames a second."""
    w = " ".join(str(words or "").split())
    if len(w) > 120:
        raise ValueError("the frame-rate words are 120 characters at most")
    st = p.setdefault("settings", {})
    if w:
        st["ref_rate"] = w
    else:
        st.pop("ref_rate", None)
    return w


REF_FORMS = ("plain", "sections")


def ref_form(p):
    """How the film's clips from reference pictures are worded (settings.ref_form): "plain" (the default since 2026-11-20:
    plain paragraphs in the order a reference-to-video prompt is directed) or "sections" (MiniMax's six named fields)."""
    return "sections" if ((p or {}).get("settings") or {}).get("ref_form") == "sections" else "plain"


def set_ref_form(p, form):
    """Set how reference clips are worded: "plain" (the default, nothing stored) or "sections"."""
    if form not in REF_FORMS:
        raise ValueError("a reference prompt is written as plain paragraphs or in MiniMax's sections")
    st = p.setdefault("settings", {})
    if form == "plain":
        st.pop("ref_form", None)
    else:
        st["ref_form"] = form
    return form


def storyboard_edit(p, shot_id, step=None, length=None):
    """Retiming uses the normal cut validation. Moves swap independent neighbours within one scene."""
    from . import links as LK

    shot = _shot(p, shot_id)
    if length is not None and step is None:
        edit_shot(p, shot_id, {"length_s": length})
        return {"length_s": shot["length_s"]}
    if type(step) is not int or step not in (-1, 1) or length is not None:
        raise ValueError("Choose one change at a time, timing or position.")
    scene = next(sc for sc in p["scenes"] if shot_id in sc["shots"])
    ids = scene["shots"]
    i = ids.index(shot_id)
    j = i + step
    if not 0 <= j < len(ids):
        raise ValueError("A shot can only move within its scene.")
    # Swapping A and B changes the predecessor of C too, even across a scene boundary.
    order = film_order(p)
    start = order.index(ids[min(i, j)])
    for sid in order[start:start + 3]:
        s = p["shots"][sid]
        if (s.get("join", "cut") != "cut" or s.get("clip_from") == "prev_refs"
                or LK.opens_on_prev(p, sid) or (not s.get("clip_from") and LK.open_prev_default(p))):
            raise ValueError(f"{sid} depends on the previous shot. Change its opening or join before moving these shots.")
    ids[i], ids[j] = ids[j], ids[i]
    return {"order": film_order(p)}


def set_join(p, shot_id, join):
    if join not in JOINS:
        raise ValueError(f"unknown join {join}: use one of {', '.join(JOINS)}")
    p["shots"][shot_id]["join"] = join
    return p["shots"][shot_id]


# ---------------------------------------------------------------- library versions
def _find(versions, n):
    for v in versions:
        if v["n"] == int(n):
            return v
    raise KeyError(f"no version {n}")


def add_version(root, p, item_id, src, source, provenance=None, checks=None, n=None, status="draft", notes=None):
    it = p["library"][item_id]
    sha = sha256_file(src)
    for v in it["versions"]:
        if v.get("sha256") == sha and v.get("file"):
            raise ValueError(f"{item_id} already has this exact picture as version {v['n']}")
    n = int(n) if n else max([v["n"] for v in it["versions"]] + binned_numbers(p, "versions", item_id) or [0]) + 1
    rel, n = _store(root, p, src, f"library/{item_id}", f"{item_id}_v", n)  # the number the file really got: a version and its file agree
    w, h = _image_size(src)
    v = {"n": n, "file": rel, "sha256": sha, "width": w, "height": h, "source": source, "status": status, "made": _now(),
         "provenance": dict(provenance or {}), "checks": list(checks or []), "notes": list(notes or [])}
    it["versions"].append(v)
    it["versions"].sort(key=lambda x: x["n"])
    return v


def approve(p, item_id, n):
    it = p["library"][item_id]
    v = _find(it["versions"], n)
    if it.get("locked") and it.get("approved") != v["n"]:
        raise PermissionError(f"{it['name']} is locked on version {it.get('approved')}; unlock it before choosing another picture")
    if not v.get("file"):
        raise ValueError(f"version {n} of {item_id} has no file")
    for o in it["versions"]:
        if o["status"] == "approved":
            o["status"] = "draft"
    v["status"] = "approved"
    it["approved"] = v["n"]
    return v


def lock(p, item_id, locked):
    it = p["library"][item_id]
    if locked and it.get("approved") is None:
        raise ValueError(f"{it['name']} has no approved picture to lock")
    it["locked"] = bool(locked)
    return it


# ---------------------------------------------------------------- stills and takes
def add_still(root, p, shot_id, src, inputs, source="studio", provenance=None):
    """A candidate picture of the shot as it should look. `inputs` is links.still_inputs() at the time it was made."""
    sh = p["shots"][shot_id]
    vs = sh["still"]["versions"]
    n = max([v["n"] for v in vs] + binned_numbers(p, "stills", shot_id) or [0]) + 1
    rel, n = _store(root, p, src, f"stills/{shot_id}", f"{shot_id}_still", n)
    w, h = _image_size(src)
    v = {"n": n, "file": rel, "sha256": sha256_file(src), "width": w, "height": h, "source": source, "status": "draft",
         "made": _now(), "inputs": inputs, "provenance": dict(provenance or {})}
    vs.append(v)
    return v


def blocking_key(p, shot_id):
    """A short fingerprint of a shot's blocking as it stands: its size, its frame and every box. A layout, and a still painted
    from a blocking, keep the one they were made for; when it differs from the one now, they were made for another
    blocking. The place's picture is not in it: a re-approved place is said by its own reason. None without a blocking."""
    bl = (p["shots"].get(shot_id) or {}).get("blocking")
    if not bl:
        return None
    boxes = [{"id": i, "x": b.get("x"), "y": b.get("y"), "h": b.get("h")} for i, b in sorted((bl.get("boxes") or {}).items())]
    text = json.dumps({"size": bl.get("size") or "", "frame": bl.get("frame"), "boxes": boxes}, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def add_layout(root, p, shot_id, src, control_src, inputs, provenance=None):
    """A layout drawn for a shot (Draw the layout): a rough picture that puts each person in the place, from the blocking's
    boxes. It is a draft for ever: never approved, never a first frame, never seen by Next, clips, the cut or the export.
    Its control picture (the place's lines as the engine was held to them) is kept beside it."""
    sh = p["shots"][shot_id]
    vs = sh.setdefault("layout", {"versions": []}).setdefault("versions", [])
    n = max([v["n"] for v in vs] or [0]) + 1
    rel, n = _store(root, p, src, f"layouts/{shot_id}", f"{shot_id}_layout", n)
    control = None
    if control_src and os.path.isfile(control_src):
        control, _ = _store(root, p, control_src, f"layouts/{shot_id}", f"{shot_id}_layout_control", n)
    w, h = _image_size(src)
    v = {"n": n, "file": rel, "control_file": control, "sha256": sha256_file(src), "width": w, "height": h, "source": "studio", "status": "draft",
         "made": _now(), "inputs": dict(inputs or {}), "provenance": dict(provenance or {})}
    vs.append(v)
    return v


def render_only(entry):
    """Legacy renders remain playable. Do not select one as new artwork or a finished clip."""
    meta = (entry or {}).get("provenance") or {}
    engine = meta.get("engine") or ""
    return (engine == "Blender Stage" or engine.startswith("Sunlit Tidelands") and "3D" in engine
            or engine == "Cinematic Render" and (meta.get("settings") or {}).get("transfer") == "exact")


def approve_still(p, shot_id, n):
    st = p["shots"][shot_id]["still"]
    v = _find(st["versions"], n)
    if render_only(v):
        raise ValueError("3D frames are motion guides. Approve an Ideogram still or uploaded artwork.")
    for o in st["versions"]:
        if o["status"] == "approved":
            o["status"] = "draft"
    v["status"] = "approved"
    st["approved"] = v["n"]
    return v


def add_take(root, p, shot_id, src, inputs, seed=None, latent_src=None, provenance=None, carry=None, tail=None):
    """A generated clip. The audio-video latent is stored beside it when given: upscaling needs it.
    `carry` records the frames of the clip before that this take starts on (a carried join); the cut starts after them.
    `tail`: (the first frame's number, [PNG files in frame order]), the lossless frames its graph saved (clipgraph.save_tail).
    They are copied beside the take, one file per frame named by its number, and recorded as `tail` {start_f, files}."""
    sh = p["shots"][shot_id]
    n = max([t["n"] for t in sh["takes"]] + binned_numbers(p, "takes", shot_id) or [0]) + 1
    rel, n = _store(root, p, src, f"takes/{shot_id}", f"{shot_id}_t", n)
    t = {"n": n, "file": rel, "sha256": sha256_file(src), "latent": None, "seed": seed, "status": "draft", "made": _now(),
         "inputs": inputs, "provenance": dict(provenance or {})}
    if latent_src:
        t["latent"], _ = _store(root, p, latent_src, f"takes/{shot_id}", f"{shot_id}_t{n:03d}_latent", 1)
    if carry:
        t["carry"] = dict(carry)
    if tail and tail[1]:
        start, files = int(tail[0]), []
        for k, f in enumerate(tail[1]):
            rel, got = _store(root, p, f, f"takes/{shot_id}/{shot_id}_t{n:03d}_tail", f"{shot_id}_t{n:03d}_f", start + k)
            files.append(rel)
            if got != start + k:  # a file of that name was there already: the names no longer say the frames, so the tail is not used
                for x in files:  # the copies this call just made, listed nowhere: taken out again (the engine's own files stay)
                    try:
                        os.remove(os.path.join(folder(root, p["name"]), x))
                    except OSError:
                        pass
                files = None
                break
        if files:
            t["tail"] = {"start_f": start, "files": files}
    sh["takes"].append(t)
    return t


def keep_take(p, shot_id, n):
    sh = p["shots"][shot_id]
    t = _find(sh["takes"], n)
    if render_only(t):
        raise ValueError("3D renders are motion guides. Generate and review an H3 clip to keep.")
    for o in sh["takes"]:
        if o["status"] == "kept":
            o["status"] = "draft"
    t["status"] = "kept"
    sh["kept"] = t["n"]
    return t


def reject_take(p, shot_id, n):
    sh = p["shots"][shot_id]
    t = _find(sh["takes"], n)
    t["status"] = "rejected"
    if sh.get("kept") == t["n"]:
        sh["kept"] = None
    return t


# ---------------------------------------------------------------- folders: an item can follow a base
# A folder is a base and the items that follow it (Mira, and Mira in her festival dress). A follower takes its
# description from the base plus its own line, `differs`; its pictures are made from the base's approved picture
# (recipes.py) and are marked for redoing when that picture changes (links.py). One level only. Nothing is deleted.
def base_of(p, item_id):
    """The base of the folder this item is in: the item itself when it follows nobody."""
    b = p["library"][item_id].get("base")
    return b if b and b in p["library"] else item_id


def followers(p, base_id):
    return [i for i, it in p["library"].items() if it.get("base") == base_id]


def _own_text(it):
    return str((it.get("descriptions") or {}).get("FULL") or it.get("description") or "").strip()


def full_text(p, item):
    """The description in force: an item's own; for a follower without one, the base's plus what is different."""
    it = p["library"][item] if isinstance(item, str) else item
    own = _own_text(it)
    b = p["library"].get(it.get("base") or "")
    if own or not b:
        return own
    base = _own_text(b).rstrip(". ")
    d = " ".join(str(it.get("differs") or "").split()).rstrip(".")
    if base and d:
        return f"{base}. In this version: {d}."
    return f"{base}." if base else (f"{d}." if d else "")


PLACE_OWN = ("view", "light_here")  # a place's camera line and its light: used in either order, so they never mark the words by themselves
OWN_MARK = "own_words"  # on a place: its own words are the planner's (second brief) or the owner's, so they come before the film's shared words


def own_words_first(it, p=None):
    """Whether a place's own words come before the film's shared words. In a film the Studio made (no `imported_from`):
    always, so two places of one layout in different lights each keep their own words (hanuman's dawn places were briefed
    in the shared night words). In an imported film: only once the planner wrote them under the second brief, or the
    owner's Save changed the description (the mark `own_words`, runs.set_text). An imported item's leftover words
    (ep01_v3's place had the old app's whole prompt, with a ban list, 16:9, a lens and a named studio) never come back."""
    if not it or it.get("kind") != "place":
        return False
    if p is not None and not p.get("imported_from"):
        return True
    return it.get(OWN_MARK) is True and bool(_own_text(it))  # an emptied version of an imported place goes back to the shared words


def place_text(p, item, place=None):
    """A place's words in force. For a place whose own words come first (own_words_first): the Library item's own (the box
    the Library's Edit shows), else the film's shared words for that place (Story, Look and places). For any other place,
    the order it always had: the shared words, else the item's own. `place` is the shared key to read (a scene's), when it
    is not the item's own."""
    it = p["library"][item] if isinstance(item, str) else item
    own = full_text(p, it)
    shared = str(((p.get("text") or {}).get("places") or {}).get(place or it.get("place")) or "").strip()
    return (own or shared) if own_words_first(it, p) else (shared or own)


def set_base(p, item_id, base_id):
    """Put item_id into base_id's folder. Dropping onto a follower puts it under that follower's base."""
    lib = p["library"]
    if item_id not in lib or base_id not in lib:
        raise KeyError("no such Library item")
    it, target = lib[item_id], base_of(p, base_id)
    b = lib[target]
    if target == item_id:
        raise ValueError(f"{it['name']} is the base of that folder already")
    if it["kind"] == "voice" or b["kind"] == "voice":
        raise ValueError("voice cards do not go in folders: a voice belongs to its speaker's name")
    if it["kind"] != b["kind"]:
        raise ValueError(f"a folder holds one kind of thing: {it['name']} is a {it['kind']} and {b['name']} is a {b['kind']}")
    if it.get("locked"):
        raise PermissionError(f"{it['name']} is locked; unlock it before moving it into a folder")
    for f in followers(p, item_id):  # its own followers come along, under the new base
        lib[f]["base"] = target
        if lib[f]["kind"] != "place":
            lib[f]["name"] = b["name"]
    it["base"] = target
    it.setdefault("differs", "")
    if it["kind"] == "place":
        if not it.get("place") and b.get("place"):
            it["place"] = b["place"]
    elif it["name"] != b["name"]:
        # the same person or thing: one name, so the script's lines, the voice card and the speaker id all find it
        it.setdefault("own_name", it["name"])
        it["name"] = b["name"]
    return it


def clear_base(p, item_id):
    """Take an item out of its folder. It keeps the description that was in force, as its own."""
    it = p["library"][item_id]
    if not it.get("base"):
        raise ValueError(f"{it['name']} is not in a folder")
    text = full_text(p, it)
    if not _own_text(it) and text:
        it["description"] = text
    if it.get("own_name"):
        it["name"] = it.pop("own_name")
    it.pop("base", None)
    it.pop("differs", None)
    return it


def add_follower(p, base_id, label, differs=""):
    """A new item in base_id's folder: `label` tells it apart (festival dress), `differs` says what is different."""
    base = base_of(p, base_id)
    b = p["library"][base]
    if b["kind"] == "voice":
        raise ValueError("voice cards do not go in folders")
    label = " ".join(str(label or "").split())
    key = "_".join("".join(c for c in w if c.isalnum()).upper() for w in label.split() if any(c.isalnum() for c in w))[:32]
    if not key:
        raise ValueError("give this version a short label, such as festival dress")
    iid, n = f"{base}_{key}", 2
    while iid in p["library"] or iid in binned(p, "items"):
        iid, n = f"{base}_{key}_{n}", n + 1
    fields = {"base": base, "differs": " ".join(str(differs or "").split())}
    if b["kind"] == "place":
        fields["place"] = b.get("place") or ""
        name = f"{b['name'].split(',')[0].strip()}, {label}"
    else:
        name = b["name"]
    return add_item(p, iid, b["kind"], name, **fields)


def swap_use(p, shot_id, old, new, scene=False, onward=False):
    """Use another member of the same folder in a shot (or in every shot of its scene). -> the shots that changed.
    `onward`: in this shot and the later shots of its scene that show `old`, up to a shot that says the earlier state
    ends there (its use's `exit`, Edit the shot): a version chosen "from this shot on" (Dadu kneeling, the torn kite)."""
    if old not in p["library"] or new not in p["library"] or base_of(p, old) != base_of(p, new):
        raise ValueError("choose a version from the same folder")
    if scene and onward:
        raise ValueError("Choose one: For the whole scene, or From this shot on.")
    sh = p["shots"][shot_id]
    shots = get_scene(p, sh["scene"])["shots"] if scene else [shot_id]
    if onward and not scene:
        order = [s for s in get_scene(p, sh["scene"])["shots"] if s in p["shots"]]
        shots = []
        for s in order[order.index(shot_id):]:
            if s != shot_id and any(u.get("exit") and base_of(p, u["item"]) == base_of(p, old) for u in p["shots"][s].get("uses") or [] if u.get("item") in p["library"]):
                break
            shots.append(s)
    # a blocking keeps its boxes by the item whose own picture shows it alone (a picture of a character in a place gives way to the character's own)
    alone = lambda i: _alone(p, i)
    changed = []
    for sid in shots:
        uses = p["shots"][sid]["uses"]
        if not any(u["item"] == old for u in uses) or any(u["item"] == new for u in uses):
            continue
        for u in uses:
            if u["item"] == old:
                u["item"] = new
        first = p["shots"][sid].get("first")
        if isinstance(first, list):  # who is in the first frame goes by the folder, and the list names the version in use
            p["shots"][sid]["first"] = [new if i == old else i for i in first]
        bl = p["shots"][sid].get("blocking")
        a, b = alone(old), alone(new)
        if isinstance(bl, dict) and a != b:  # the version chosen now stands where the other one stood, at its size
            boxes = bl.get("boxes") or {}
            if a in boxes and b not in boxes:
                boxes[b] = boxes.pop(a)
            if isinstance(bl.get("out"), list):
                bl["out"] = [b if i == a else i for i in bl["out"]]
        changed.append(sid)
    if onward and changed:  # chosen "from this shot on": the later shots of the scene that go back to the Library picture are said (continuity.in_force)
        for u in p["shots"][shot_id]["uses"]:
            if u["item"] == new:
                u["onward"] = True
    return changed
