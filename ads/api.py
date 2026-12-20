"""What the AI Director Studio pages ask the server for. Plain functions: a folder in, a dict out.

The ComfyUI routes (server.py) and the stand-alone dev server (tools/ads_dev/serve.py) both call these, so the
interface can be built and tested without ComfyUI. Nothing here queues or generates; the only writes are creating
a project, importing a copy of an old one, copying a project under a new name (the original is only read), and small
picture previews under a project's cache folder.
"""
import hashlib
import json
import os
import shutil
import tempfile
import threading

from . import budget as BG
from . import visual_refs as VR
from . import picsize as PS
from . import colour as COL
from . import compile as CP
from . import cut as CUT
from . import importer as IMP
from . import links as LK
from . import lint as LN
from . import project as PR
from . import runlog as RL
from . import sizes as SZ
from . import story as ST
from . import upgrade as UP
from . import voices as VO
from . import worddrafts as WD

THUMB_WIDTHS = (96, 240, 480, 960)
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")


def states(p):
    order = PR.film_order(p)
    return {"library": {i: LK.item_state(p, i) for i in p["library"]},
            "stills": {s: LK.still_state(p, s) for s in order},
            "clips": {s: LK.clip_state(p, s) for s in order},
            "starts": {s: LK.clip_from(p, s) for s in order}}  # what each shot's clip is set to start from, the film's setting counted


def view(root, name):
    """Everything a page needs to draw a project: the manifest, each item's state, the Next list and the counts."""
    p = PR.load(root, name)
    nxt = LK.next_list(p)
    return {"project": p, "connections": VR.connections(p), "spans": {sid: CUT.span(p, sid) for sid, sh in p["shots"].items() if sh.get("kept")},
            "states": states(p), "next": nxt, "first": LK.first_ready(nxt), "summary": LK.summary(p),
            "names": {i: LK._name(p, i) for i in p["library"]}, "warnings": LN.lint(p), "script": p.get("script", ""),
            "story_blocked": ST.made_work(p), "voices": VO.cards(p), "sizes": SZ.chart(p), "picture": PS.view(p),
            # folders: each base with the items that follow it, and every item's description in force
            "folders": {b: PR.followers(p, b) for b in p["library"] if PR.followers(p, b)}, "texts": {i: PR.full_text(p, i) for i in p["library"]},
            # the people the Studio reads as sacred figures (marked, or by name): their new pictures and stills say they are shown with dignity
            "sacred": sorted(i for i, it in p["library"].items() if CP.sacred(p, it)),
            # what to look at in each description before a picture is made from it (lint.words_notes): advice, never a block
            "word_notes": LN.library_notes(p),
            # the places whose own words come before the film's shared words (project.own_words_first): the Edit dialog says which words the pictures use
            "own_words": sorted(i for i, it in p["library"].items() if PR.own_words_first(it, p)),
            # a film an earlier Studio planned: how much there is to bring up to date, and whether to say so on opening (ads/upgrade.py)
            "upgrade": UP.brief(p),
            # what is left to make and the minutes it adds up to, from the finished runs of every film on this computer (ads/budget.py)
            # (advice: when it cannot be worked out the film still opens, with no budget)
            "budget": BG.safe(lambda: BG.budget(p, BG.runs(root), nxt)),
            # each shot's layouts (Draw the layout), newest first, and whether each still fits the shot (shotruns.layout_stale)
            "layouts": layouts(root, p),
            # the shots whose words from Direct every shot wait in Edit the shot, written for the shot as it is now: the
            # Board stamps them "Words waiting" (plan section 25, step 6)
            # (advice: a damaged drafts entry never stops the film from opening, as the budget beside it: safety review N2)
            "words_waiting": BG.safe(lambda: WD.waiting(p), [])}


def layouts(root, p):
    """{shot id: [{n, file, made, seed, stale}]}, newest first, for the shots that have a layout. `stale` is the sentence
    saying why a layout no longer fits its shot, or None."""
    from . import shotruns as SR  # here, not at the top: shotruns builds on the run modules
    out = {}
    for sid, sh in (p.get("shots") or {}).items():
        vs = (sh.get("layout") or {}).get("versions") or []
        if vs:
            out[sid] = [{"n": v["n"], "file": v["file"], "control_file": v.get("control_file"), "made": v.get("made"), "seed": (v.get("provenance") or {}).get("seed"),
                         "width": v.get("width"), "height": v.get("height"), "stale": SR.layout_stale(root, p, sid, v)} for v in sorted(vs, key=lambda x: -x["n"])]
    return out


def cut_view(root, name, exporter=None):
    """What the Cut page draws: the edit list, the sound lanes, past exports and how far a running export is.
    `with_stills` is the pass through the stills (the same list with every shot that has no kept clip held on its still),
    or None when no shot would be shown that way; `sizes` the film sizes the export offers besides "as made"."""
    p = PR.load(root, name)
    cut = p.get("cut") or {}
    el = CUT.edit_list(p)
    ws = CUT.edit_list(p, stills=True)
    return {"rev": p["rev"], "with_stills": ws if ws["stills"] else None, "sizes": CUT.film_sizes(p), "edit": el, "colour": COL.plan(p, el, COL.measured(root, name, p, el)), "lanes": CUT.lanes(p), "exports": list(reversed(cut.get("exports") or [])), "ffmpeg": bool(CUT.find_ffmpeg()),
            "loudness": CUT.LOUD, "fps": CUT.FPS, "carry_frames": CUT.CARRY_FRAMES, "export": exporter.status(name) if exporter else {"state": "idle"},
            "planned": {sid: {"length_s": p["shots"][sid].get("length_s"), "title": p["shots"][sid].get("title") or p["shots"][sid].get("action") or ""} for sid in PR.film_order(p)}}


def projects(root):
    out = []
    for x in PR.list_projects(root):
        try:
            p = PR.load(root, x["name"])
            s = LK.summary(p)
            poster = next((f"{v['file']}" for it in p["library"].values() for v in it["versions"]
                           if v["n"] == it.get("approved") and v.get("file")), None)
            out.append(dict(x, summary=s, shots=len(p["shots"]), seconds=round(sum(float(s2.get("length_s") or 0) for s2 in p["shots"].values())),
                            aspect=p.get("aspect"), poster=poster))
        except Exception as e:  # one broken folder must not hide the others
            # in plain words: a file error from the system carries the full path on this disk, which the page is never sent
            own = not isinstance(e, OSError) or (e.errno is None and not getattr(e, "winerror", None))
            out.append(dict(x, error=x.get("error") or (str(e) if own and isinstance(e, (ValueError, KeyError, OSError)) else "This project's files could not be read just now.")))
    return out


def create(root, name, title="", aspect="9:16"):
    with PR.locked(root, name):
        if PR.exists(root, name):
            raise FileExistsError(f"a project called {name} already exists")
        stopped = _stopped_copy(root, name)
        if stopped:
            raise FileExistsError(f"A copy of {stopped} called {name} was started and did not finish: its folder is still there. "
                                  f"Make that copy again under the same name to finish it, or choose another name for the new project.")
        folder = PR.folder(root, name)
        if os.path.isdir(folder) and os.listdir(folder):
            raise FileExistsError(f"{name} already contains files. Restore the project or choose another name.")
        return PR.save(root, PR.new(name, title=title, aspect=aspect))


# ---------------------------------------------------------------- a copy of a film
COPY_MARK = "project.copying.json"  # in a folder a copy is being written into: it is a project only once its project.json is there
COPY_SKIP = ("cache", "backups", "bin")  # previews are made again when asked for; the dated backups and the bin are the original's own
COPY_SPARE = 64 * 1024 * 1024       # room left on the disk after the copy
COPY_LANES = "media/sound/"         # the Cut's sound lanes: the one kind of media file that can be written over (cut.add_lane)
COPY_LANES_MAX = 256 * 1024 * 1024  # as much of them as is read into memory under the lock


def _size_word(n):
    return f"{n / 1024 ** 3:.1f} GB" if n >= 1024 ** 3 else f"{max(1, round(n / 1024 ** 2))} MB"


_copying, _copying_guard = set(), threading.Lock()  # the copies being written by this server right now, by their folder
_copy_sources = {}  # the films being copied from right now -> how many copies: such a film is not deleted (trash.delete_project)


def copying_from(name):
    with _copying_guard:
        return bool(_copy_sources.get(name))


def _stopped_copy(root, name):
    """The film a stopped copy in this folder was being made from, or None when the folder holds no such note."""
    try:
        with open(os.path.join(PR.folder(root, name), COPY_MARK), encoding="utf-8") as f:
            return str(json.load(f).get("from") or "") or None
    except (OSError, ValueError, AttributeError):
        return None


def copy_project(root, name, new_name, title=None):
    """A copy of a film under a new name, for trying a change without touching the film. The original is only read.

    Everything in the folder is copied but its previews (`cache`), its dated backups and temporary files. The copy's
    project.json is the original's with the new name and a title that tells the two apart: the same revision, the same
    pictures, stills, takes and run log, so every state reads the same.

    The manifest, the run log, the sound lanes and the list of files are read with the project's lock held, so they
    belong together; the lock is let go before the rest of the media is copied (it can be gigabytes, and every read
    of the film waits for the lock). That is safe for pictures, stills and takes: a version's file is never written
    over, so what was listed is whole and stays as it is. A sound lane is the one file that can be (cut.add_lane uses
    a taken-out lane's file name again), so the lanes are read under the lock (up to COPY_LANES_MAX of them in all;
    past that they are copied with the rest) and are always copied again, never taken as done for being the same size.
    Refused while a run is out for the film: the copied log would carry it, and both films would bring its result
    in. Refused when the disk has no room, and while another copy is being written under the same name. The new
    folder is a project only when all of it is there (project.json is written last, and never over one that is
    there), and a copy that stopped is gone on with when the same name is asked for again.
    Slow: call it off the server's event loop."""
    PR.check_name(new_name)
    if title is not None and not isinstance(title, str):
        raise ValueError("The copy's title has to be words.")
    src, dst = PR.folder(root, name), PR.folder(root, new_name)
    key = os.path.normcase(os.path.realpath(dst))
    with _copying_guard:  # a second press, or a second tab: the folder of a copy that is being written is not a copy that stopped
        if key in _copying:
            raise ValueError(f"{new_name} is being copied right now. Wait until that copy has finished.")
        _copying.add(key)
        _copy_sources[name] = _copy_sources.get(name, 0) + 1
    try:
        return _copy(root, name, new_name, title, src, dst)
    finally:
        with _copying_guard:
            _copying.discard(key)
            _copy_sources[name] -= 1
            if not _copy_sources[name]:
                del _copy_sources[name]


def _copy(root, name, new_name, title, src, dst):
    mark, manifest = os.path.join(dst, COPY_MARK), os.path.join(dst, "project.json")
    if os.path.exists(dst) and (_stopped_copy(root, new_name) != name or os.path.isfile(manifest)):
        raise FileExistsError(f"a project called {new_name} already exists; choose another name")
    files, small = [], {}
    with PR.locked(root, name):
        p = PR.load(root, name)
        out = [r for r in RL.read(root, name) if r.get("status") in ("queued", "running")]
        if out:
            t = out[0].get("target") or {}
            what = (f"the still for {t.get('id')}" if t.get("kind") == "still" else f"the clip for {t.get('id')}" if t.get("kind") == "clip"
                    else f"a layout of {t.get('id')}" if t.get("kind") == "layout"
                    else f"a clip of {LK._name(p, t.get('id'))} for its views" if t.get("kind") == "views" else f"a picture of {LK._name(p, t.get('id'))}")
            raise ValueError(f"{what[0].upper() + what[1:]} is being made for {name}{' (and more)' if len(out) > 1 else ''}. A copy made now would carry that run as its own, "
                             "and both films would bring its result in. Wait until it has arrived, then make the copy.")
        for x in sorted(os.listdir(src)):
            path = os.path.join(src, x)
            if x in COPY_SKIP or x in ("project.json", COPY_MARK, IMP.MARK) or x.endswith(".tmp") or os.path.islink(path):
                continue
            if os.path.isfile(path):  # the run log, a paid plan that waits: small, and read now so they are as the manifest saw them
                with open(path, "rb") as f:
                    small[x] = f.read()
                continue
            for d, _dirs, names in os.walk(path):
                for n in sorted(names):
                    full = os.path.join(d, n)
                    if n.endswith(".tmp") or os.path.islink(full):
                        continue
                    rel, size = os.path.relpath(full, src), os.path.getsize(full)
                    if rel.replace("\\", "/").startswith(COPY_LANES) and sum(len(b) for b in small.values()) + size <= COPY_LANES_MAX:
                        with open(full, "rb") as f:  # a sound lane can be written over: read now, as the manifest saw it
                            small[rel] = f.read()
                    else:
                        files.append((rel, size))
    p = {k: v for k, v in p.items() if k != "binned"}  # the bin stays with the original (COPY_SKIP): its ids are free in the copy
    q = dict(p, name=new_name, title=" ".join(str(title or "").split()) or (new_name if p.get("title") in ("", None, name) else f"{p['title']} (copy)"))

    def done(rel, size):
        """Is this file of a copy that stopped whole already? The same size and the time this copy gave it when it had
        finished writing it (the original's). Never a sound lane: its file can have been written over since."""
        to = os.path.join(dst, rel)
        return (not rel.replace("\\", "/").startswith(COPY_LANES) and os.path.isfile(to) and os.path.getsize(to) == size
                and os.stat(to).st_mtime_ns == os.stat(os.path.join(src, rel)).st_mtime_ns)

    todo = [(rel, size) for rel, size in files if not done(rel, size)]
    need = sum(size for _rel, size in todo) + sum(len(b) for b in small.values())
    os.makedirs(root, exist_ok=True)
    free = shutil.disk_usage(root).free
    if free < need + COPY_SPARE:
        raise ValueError(f"The copy needs {_size_word(need)} and this disk has {_size_word(free)} free. Nothing was copied.")
    try:
        os.makedirs(os.path.join(dst, "media"), exist_ok=True)
        with open(mark, "w", encoding="utf-8") as f:
            json.dump({"from": name, "copying": new_name}, f)
        for rel, _size in todo:
            to = os.path.join(dst, rel)
            os.makedirs(os.path.dirname(to), exist_ok=True)
            with open(os.path.join(src, rel), "rb") as fin, open(to, "wb") as fout:
                shutil.copyfileobj(fin, fout, 1 << 20)
            st = os.stat(os.path.join(src, rel))
            os.utime(to, ns=(st.st_atime_ns, st.st_mtime_ns))
        for x, data in small.items():
            os.makedirs(os.path.dirname(os.path.join(dst, x)), exist_ok=True)
            with open(os.path.join(dst, x), "wb") as f:
                f.write(data)
        fd, tmp = tempfile.mkstemp(dir=dst, prefix="project_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(q, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(manifest):  # the folder became a project while this copy was being written: it is never written over
                raise FileExistsError(f"a project called {new_name} already exists; choose another name")
            os.rename(tmp, manifest)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    except FileExistsError:
        raise
    except OSError as e:
        raise RuntimeError(f"The copy stopped ({e.strerror or type(e).__name__}). {new_name} was not made. What was copied so far is kept in its folder: "
                           "make the copy again under the same name to go on from there.") from e
    try:
        os.remove(mark)  # the note this copy wrote a moment ago: project.json is there now
    except OSError:
        pass  # gone already, or held for a moment: the folder is a project either way
    return {"name": new_name, "title": q["title"], "files": len(files), "bytes": sum(size for _rel, size in files), "left_out": ["previews", "dated backups"]}


def old_projects(old_dir):
    """Old Continuity Studio project files that can be copied in. Lock files and other JSON are left out."""
    out = []
    for f in sorted(os.listdir(old_dir)) if os.path.isdir(old_dir) else []:
        if not f.lower().endswith(".json"):
            continue
        try:
            with open(os.path.join(old_dir, f), encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not str(d.get("schema", "")).startswith("continuity_studio") or not isinstance(d.get("shots"), list):
            continue
        out.append({"file": f, "title": d.get("title") or f, "shots": len(d["shots"]), "scenes": len(d.get("scenes") or []),
                    "library": len(((d.get("library") or {}).get("assets")) or {})})
    return out


def import_old(root, old_dir, file, name, resolve):
    if os.path.basename(file) != file or not file.lower().endswith(".json"):
        raise ValueError("choose a project file from the list")
    return IMP.import_old(os.path.join(old_dir, file), root, name, resolve)


def media_path(root, name, rel):
    """The absolute path of a file inside the project's media folder; anything else is refused."""
    base = os.path.realpath(os.path.join(PR.folder(root, name), "media"))
    ap = os.path.realpath(os.path.join(PR.folder(root, name), str(rel).replace("\\", "/")))
    if os.path.commonpath([ap, base]) != base or not os.path.isfile(ap):
        raise FileNotFoundError("no such file in this project")
    return ap


def thumb_path(root, name, rel, width):
    """A small JPEG preview, made once and kept under the project's cache folder. Other files are returned as they are.

    The preview is named from the file's place in the project, its size and the time it was written, so asking for one
    that exists reads nothing of the picture (a version's file is never written over). Making one is slow (decode,
    resize, save): call this off the server's event loop. Two requests may make the same preview at once, so each
    writes to a temporary file of its own."""
    src = media_path(root, name, rel)
    if not src.lower().endswith(IMG_EXT):
        return src
    try:
        want = int(width)
    except (TypeError, ValueError):
        raise ValueError("The preview's width has to be a whole number.") from None
    w = min(THUMB_WIDTHS, key=lambda x: (x < want, abs(x - want)))
    d = os.path.join(PR.folder(root, name), "cache", "thumbs")
    st = os.stat(src)
    where = os.path.relpath(src, os.path.realpath(PR.folder(root, name))).replace("\\", "/")
    key = hashlib.sha1(f"{where}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
    dst = os.path.join(d, f"{key}_{w}.jpg")
    if not os.path.isfile(dst):
        from PIL import Image
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=d)
        os.close(fd)
        try:
            with Image.open(src) as im:
                im = im.convert("RGB")
                im.thumbnail((w, w * 4), Image.LANCZOS)
                im.save(tmp, "JPEG", quality=88)
            try:
                os.replace(tmp, dst)
            except OSError:
                if not os.path.isfile(dst):  # when it is there, another request made the same preview first: theirs is used
                    raise
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return dst


def runs(root, name):
    rs = RL.read(root, name)
    return {"runs": rs, "running": [r for r in rs if r.get("status") in ("queued", "running")]}


# ---------------------------------------------------------------- GET /ads/api/engines (2026-12-11)
def engines_overview(runner):
    """What the Studio can make with, in one read: the picture engines (each with whether it can run now and why not), the clip qualities
    (with pi-H3 named), and the two engines that run outside the Studio's own ComfyUI: pi-H3's missing pieces and whether the Ideogram
    ComfyUI is answering. Reads and asks nothing that costs: no model loads, nothing is queued, no ComfyUI is started.
    Pick a picture engine by sending its `id` as `engine` to a picture run card; pick a clip quality by sending its key as `quality`
    to shot/clip_plan, shot/clip_check and shot/clip_run."""
    pics = list(runner.engines()) if hasattr(runner, "engines") else []
    clips = runner.clip_profiles() if hasattr(runner, "clip_profiles") else {}
    pi_missing = runner.pih3_missing() if hasattr(runner, "pih3_missing") else None
    out = {"pictures": [{k: e.get(k) for k in ("id", "label", "family", "steps", "max_refs", "usable", "why", "badge", "licence", "est_s", "vram_gb", "gpu_note")} for e in pics],
           "default_clip": "ltx25" if "ltx25" in clips else "preview",
           "clips": {k: {"label": v.get("label") or k, "width": v.get("width"), "height": v.get("height"), "steps": v.get("steps"), "engine": k if k.startswith("ltx25") else f"h3_{k}",
                         "missing": v.get("missing",[]), "multi_shot": k.startswith("ltx25"),
                         "first_frame_only": bool(v.get("pih3")), "can_carry": not (k.startswith("ltx25") or v.get("pih3") or v.get("upscale") or v.get("two_stage"))} for k, v in clips.items()},
           "pih3": {"ready": pi_missing == [], "missing": pi_missing, "qualities": [k for k, v in clips.items() if v.get("pih3")],
                    "note": "pi-H3 makes a clip in 2 or 4 steps from the shot's first frame only, in the Studio's own ComfyUI."},
           "ideogram": None}
    ide = next((e for e in pics if e.get("family") == "ideogram46"), None)
    if ide is not None:
        out["ideogram"] = {"id": ide["id"], "ready": bool(ide.get("usable")), "why": ide.get("why") or "",
                           "note": "Ideogram 4.6 Dev runs in a second ComfyUI over HTTP (CS_IDEOGRAM_URL, default http://127.0.0.1:8189). The Studio never starts it."}
    return out
