"""Editor export (v3): the cut as a timeline for DaVinci Resolve and other editors.

Writes CMX 3600 EDL, FCPXML 1.9 and OpenTimelineIO JSON by hand (no extra package needed).
If the optional `opentimelineio` package is installed, the .otio file is read back with it as a check.
Clips are the approved takes; shots without one use their best still (start frame, set frame or
master plate) held for the planned length, so the editor gets the whole cut.
"""
import json
import os
import pathlib
from xml.sax.saxutils import escape, quoteattr

try:
    from . import cs_animatic as AN
except ImportError:
    import cs_animatic as AN


def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def clips(project, resolve, include_stills=True):
    """Ordered list of timeline items: {shot, name, path, kind ('video'|'still'|'gap'), src_in, dur, rec_in}."""
    out, t = [], 0.0
    for s in AN._ordered(project):
        L = max(0.1, _num(s.get("length_s"), 0) or 1.0)
        take = next((x for x in s.get("takes", []) or [] if x.get("id") == s.get("approved_take") and x.get("path")), None)
        item = {"shot": s.get("id"), "title": s.get("title") or "", "rec_in": round(t, 4), "dur": round(L, 4), "src_in": 0.0}
        if take:
            item.update(kind="video", path=os.path.abspath(resolve(take["path"])), src_in=round(_num(s.get("trim_in_s")), 4))
        else:
            p, src = AN.still_for(project, s)
            if p and include_stills:
                item.update(kind="still", path=os.path.abspath(resolve(p)), source=src)
            else:
                item.update(kind="gap", path="")
        item["name"] = os.path.basename(item["path"]) if item.get("path") else f"{s.get('id')} (no clip yet)"
        out.append(item)
        t += L
    return out


def frames(sec, fps):
    return int(round(sec * fps))


def tc(sec, fps, start_hour=1):
    """Non-drop-frame timecode at an integer fps (24 by default)."""
    fps = int(round(fps))
    n = frames(sec, fps) + start_hour * 3600 * fps
    f = n % fps
    s = n // fps
    return f"{s // 3600:02d}:{(s // 60) % 60:02d}:{s % 60:02d}:{f:02d}"


def edl(items, title, fps=24):
    lines = [f"TITLE: {title[:70]}", "FCM: NON-DROP FRAME", ""]
    n = 0
    for it in items:
        if it["kind"] == "gap":
            continue
        n += 1
        reel = "AX"
        sin = it["src_in"] if it["kind"] == "video" else 0.0
        lines.append(f"{n:03d}  {reel:<8} V     C        {tc(sin, fps, 0)} {tc(sin + it['dur'], fps, 0)} {tc(it['rec_in'], fps)} {tc(it['rec_in'] + it['dur'], fps)}")
        lines.append(f"* FROM CLIP NAME: {it['name']}")
        lines.append(f"* COMMENT: {it['shot']} {it['title']}".rstrip())
        if it["kind"] == "still":
            lines.append("* STILL: held for the planned length")
        lines.append("")
    return "\n".join(lines) + "\n"


def _rt(sec, fps):
    """FCPXML rational time string in frames of 1/fps (e.g. 120/24s)."""
    return f"{frames(sec, fps) * 100}/{int(round(fps)) * 100}s"


def _url(path):
    return pathlib.Path(path).absolute().as_uri()


STEM_ORDER = ("dialogue", "music", "effects")


def fcpxml(items, title, fps=24, width=1080, height=1920, stems=None):
    fps_i = int(round(fps))
    fmt = f"r1"
    res = [f'<format id="{fmt}" name="FFVideoFormatCustom" frameDuration="100/{fps_i * 100}s" width="{width}" height="{height}"/>']
    assets, spine, ids = {}, [], 0
    for it in items:
        if it["kind"] == "gap":
            spine.append(f'<gap name="{escape(it["shot"])}" offset="{_rt(it["rec_in"], fps)}" duration="{_rt(it["dur"], fps)}" start="0s"/>')
            continue
        if it["path"] not in assets:
            ids += 1
            aid = f"a{ids}"
            assets[it["path"]] = aid
            dur = "0s" if it["kind"] == "still" else _rt(max(it["src_in"] + it["dur"], it["dur"]) + 60, fps)
            extra = ' hasAudio="1" audioSources="1" audioChannels="2"' if it["kind"] == "video" else ""
            res.append(f'<asset id="{aid}" name={quoteattr(it["name"])} start="0s" duration="{dur}" hasVideo="1" format="{fmt}"{extra}>'
                       f'<media-rep kind="original-media" src={quoteattr(_url(it["path"]))}/></asset>')
        aid = assets[it["path"]]
        if it["kind"] == "still":
            spine.append(f'<video ref="{aid}" name={quoteattr(it["shot"] + " " + it["title"])} offset="{_rt(it["rec_in"], fps)}" duration="{_rt(it["dur"], fps)}" start="0s"/>')
        else:
            spine.append(f'<asset-clip ref="{aid}" name={quoteattr(it["shot"] + " " + it["title"])} offset="{_rt(it["rec_in"], fps)}" duration="{_rt(it["dur"], fps)}" start="{_rt(it["src_in"], fps)}" format="{fmt}" tcFormat="NDF"/>')
    total = sum(it["dur"] for it in items)
    if stems and spine:
        # v4: stems as connected audio clips under the first spine item (lanes -1 dialogue, -2 music, -3 effects)
        first = items[0]
        p_start = _rt(first["src_in"] if first["kind"] == "video" else 0, fps)
        conn = []
        for lane, k in enumerate([k for k in STEM_ORDER if stems.get(k)], start=1):
            ids += 1
            aid = f"a{ids}"
            res.append(f'<asset id="{aid}" name={quoteattr(k + ".wav")} start="0s" duration="{_rt(total, fps)}" hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000">'
                       f'<media-rep kind="original-media" src={quoteattr(_url(stems[k]))}/></asset>')
            conn.append(f'<asset-clip ref="{aid}" lane="-{lane}" name={quoteattr(k.title())} offset="{p_start}" duration="{_rt(total, fps)}" start="0s" audioRole="{k}"/>')
        el = spine[0]
        tag = el.split(" ", 1)[0][1:]
        spine[0] = el[:-2] + ">" + "".join(conn) + f"</{tag}>"
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.9">\n<resources>\n' + "\n".join(res) +
            f'\n</resources>\n<library><event name={quoteattr(title)}><project name={quoteattr(title)}>'
            f'<sequence format="{fmt}" duration="{_rt(total, fps)}" tcStart="0s" tcFormat="NDF"><spine>\n' + "\n".join(spine) +
            "\n</spine></sequence></project></event></library>\n</fcpxml>\n")


def _rtime(sec, fps):
    return {"OTIO_SCHEMA": "RationalTime.1", "rate": float(fps), "value": float(frames(sec, fps))}


def _range(start, dur, fps):
    return {"OTIO_SCHEMA": "TimeRange.1", "start_time": _rtime(start, fps), "duration": _rtime(dur, fps)}


def otio(items, title, fps=24, stems=None):
    children = []
    for it in items:
        md = {"continuity_studio": {"shot": it["shot"], "kind": it["kind"], "title": it["title"]}}
        if it["kind"] == "gap":
            children.append({"OTIO_SCHEMA": "Gap.1", "name": it["shot"], "metadata": md, "source_range": _range(0, it["dur"], fps),
                             "effects": [], "markers": [], "enabled": True})
            continue
        avail = None if it["kind"] == "still" else _range(0, it["src_in"] + it["dur"], fps)
        ref = {"OTIO_SCHEMA": "ExternalReference.1", "name": it["name"], "target_url": _url(it["path"]), "available_range": avail,
               "metadata": {}, "available_image_bounds": None}
        children.append({"OTIO_SCHEMA": "Clip.2", "name": f"{it['shot']} {it['title']}".strip(), "metadata": md,
                         "source_range": _range(it["src_in"] if it["kind"] == "video" else 0, it["dur"], fps),
                         "effects": [], "markers": [], "enabled": True,
                         "media_references": {"DEFAULT_MEDIA": ref}, "active_media_reference_key": "DEFAULT_MEDIA"})
    track = {"OTIO_SCHEMA": "Track.1", "name": "V1", "kind": "Video", "children": children, "metadata": {}, "source_range": None,
             "effects": [], "markers": [], "enabled": True}
    tracks = [track]
    total = sum(it["dur"] for it in items)
    for k in STEM_ORDER:
        if (stems or {}).get(k):
            ref = {"OTIO_SCHEMA": "ExternalReference.1", "name": k + ".wav", "target_url": _url(stems[k]), "available_range": _range(0, total, fps),
                   "metadata": {}, "available_image_bounds": None}
            clip = {"OTIO_SCHEMA": "Clip.2", "name": k.title(), "metadata": {"continuity_studio": {"stem": k}}, "source_range": _range(0, total, fps),
                    "effects": [], "markers": [], "enabled": True, "media_references": {"DEFAULT_MEDIA": ref}, "active_media_reference_key": "DEFAULT_MEDIA"}
            tracks.append({"OTIO_SCHEMA": "Track.1", "name": {"dialogue": "A1 Dialogue", "music": "A2 Music", "effects": "A3 Effects"}[k],
                           "kind": "Audio", "children": [clip], "metadata": {}, "source_range": None, "effects": [], "markers": [], "enabled": True})
    stack = {"OTIO_SCHEMA": "Stack.1", "name": "tracks", "children": tracks, "metadata": {}, "source_range": None,
             "effects": [], "markers": [], "enabled": True}
    return {"OTIO_SCHEMA": "Timeline.1", "name": title, "metadata": {"continuity_studio": {"fps": fps}},
            "global_start_time": _rtime(3600, fps), "tracks": stack}


def otio_check(path):
    """Read the file back with the optional opentimelineio package. Returns a short status string."""
    try:
        import opentimelineio as otio_lib  # optional
    except Exception:
        return "not checked (the optional opentimelineio package is not installed)"
    try:
        tl = otio_lib.adapters.read_from_file(path)
        n = len(list(tl.find_clips()))
        return f"checked with opentimelineio {getattr(otio_lib, '__version__', '')}: {n} clips"
    except Exception as e:  # pragma: no cover - depends on the optional package
        return f"opentimelineio could not read it: {e}"


def export(project, out_dir, base, resolve, fps=None, formats=("edl", "fcpxml", "otio"), stems=None):
    fps = float(fps or project.get("fps") or 24)
    items = clips(project, resolve)
    if not items:
        raise ValueError("no shots to export")
    w, h = AN.frame_size(project, 1080)
    title = str(project.get("title") or base)
    os.makedirs(out_dir, exist_ok=True)
    files = {}
    if "edl" in formats:
        files["edl"] = os.path.join(out_dir, base + ".edl")
        with open(files["edl"], "w", encoding="utf-8", newline="\r\n") as f:
            f.write(edl(items, title, fps))
    if "fcpxml" in formats:
        files["fcpxml"] = os.path.join(out_dir, base + ".fcpxml")
        with open(files["fcpxml"], "w", encoding="utf-8") as f:
            f.write(fcpxml(items, title, fps, w, h, stems=stems))
    check = ""
    if "otio" in formats:
        files["otio"] = os.path.join(out_dir, base + ".otio")
        with open(files["otio"], "w", encoding="utf-8") as f:
            json.dump(otio(items, title, fps, stems=stems), f, indent=2)
        check = otio_check(files["otio"])
    counts = {k: sum(1 for i in items if i["kind"] == k) for k in ("video", "still", "gap")}
    if stems:
        for k in STEM_ORDER:
            if stems.get(k):
                files["stem_" + k] = stems[k]
    return {"files": files, "counts": counts, "stems": sorted(k for k in (stems or {}) if stems.get(k)), "total_s": round(sum(i["dur"] for i in items), 3), "otio_check": check, "fps": fps}
