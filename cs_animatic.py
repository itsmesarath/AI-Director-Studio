"""Animatic (v3): every shot's best still held for its planned length, an optional temp-audio file
the owner supplies, and subtitles from the dialogue. Preview data is free; the MP4 is made with ffmpeg
only when the owner clicks. Nothing here generates images or video with a model.
"""
import os
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont


def _ordered(project):
    return sorted([s for s in project.get("shots", []) or [] if isinstance(s, dict)],
                  key=lambda s: (float(s.get("scene", 0) or 0) if str(s.get("scene", "")).replace(".", "", 1).isdigit() else 0,
                                 float(s.get("order", 0) or 0)))


def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def still_for(project, shot):
    """(path, source) of the best still for a shot: its start frame, else its World camera's set frame,
    else the place's master plate; (None, 'card') when there is nothing yet."""
    if shot.get("start_frame"):
        return shot["start_frame"], "start frame"
    for w in project.get("world", []) or []:
        if w.get("id") == shot.get("location"):
            sp = (w.get("standpoints") or {}).get(shot.get("standpoint") or "") or {}
            if sp.get("set_frame"):
                return sp["set_frame"], "set frame"
            if w.get("master_plate"):
                return w["master_plate"], "master plate"
    return None, "card"


def subtitle_for(shot):
    lines = []
    for d in shot.get("dialogue", []) or []:
        if isinstance(d, dict) and (d.get("line") or "").strip():
            spk = (d.get("speaker") or "").strip()
            lines.append((spk + ": " if spk else "") + d["line"].strip())
    if not lines and (shot.get("subtitle") or "").strip():
        lines.append(shot["subtitle"].strip())
    return " / ".join(lines)


def plan(project):
    items, t = [], 0.0
    for s in _ordered(project):
        L = max(0.2, min(60.0, _num(s.get("length_s"), 0) or 1.0))
        path, src = still_for(project, s)
        items.append({"shot": s.get("id"), "title": s.get("title") or "", "start": round(t, 3), "duration": round(L, 3),
                      "image": path, "source": src, "subtitle": subtitle_for(s), "scene": s.get("scene")})
        t += L
    return {"items": items, "total_s": round(t, 3), "srt": srt(items)}


def tc_srt(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt(items):
    out, n = [], 0
    for it in items:
        if not it.get("subtitle"):
            continue
        n += 1
        out += [str(n), f"{tc_srt(it['start'])} --> {tc_srt(it['start'] + it['duration'])}", it["subtitle"], ""]
    return "\n".join(out)


def _even(x):
    x = int(round(x))
    return x - (x % 2)


def frame_size(project, height=720):
    a = str(project.get("aspect") or "9:16")
    try:
        w, h = [float(x) for x in a.replace("x", ":").split(":")]
    except Exception:
        w, h = 9.0, 16.0
    if w >= h:
        return _even(height * w / h), _even(height)
    return _even(height), _even(height * h / w)


def card_image(text, size, sub=""):
    im = Image.new("RGB", size, (20, 24, 32))
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=max(16, size[0] // 22))
        small = ImageFont.load_default(size=max(12, size[0] // 34))
    except TypeError:  # old Pillow
        font = small = ImageFont.load_default()
    words, lines, cur = str(text or "").split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > 22:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    y = size[1] * 0.4
    for ln in lines[:6]:
        d.text((size[0] * 0.08, y), ln, fill=(233, 237, 243), font=font)
        y += size[0] / 16
    if sub:
        d.text((size[0] * 0.08, size[1] * 0.3), sub, fill=(140, 150, 170), font=small)
    return im


def fit_image(path, size):
    im = Image.open(path).convert("RGB")
    im.thumbnail(size, Image.LANCZOS)
    bg = Image.new("RGB", size, (0, 0, 0))
    bg.paste(im, ((size[0] - im.width) // 2, (size[1] - im.height) // 2))
    return bg


def render(project, out_path, resolve, ffmpeg, audio=None, height=720, fps=24, burn_card_text=True):
    """Write the animatic MP4 (H.264 + optional AAC temp audio + soft subtitles) and an .srt next to it.
    resolve(path) -> absolute path. Returns {path, srt, total_s, stills, cards}."""
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found: set settings.ffmpeg_path in Edit settings")
    pl = plan(project)
    if not pl["items"]:
        raise ValueError("no shots to put in the animatic")
    if len(pl["items"]) > 400:
        raise ValueError("more than 400 shots: export the animatic per scene")
    size = frame_size(project, height)
    stills = cards = 0
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cs_animatic_") as tmp:
        lst = []
        for i, it in enumerate(pl["items"]):
            fn = os.path.join(tmp, f"f{i:04d}.png")
            img = None
            if it["image"]:
                try:
                    img = fit_image(resolve(it["image"]), size)
                    stills += 1
                except Exception:
                    img = None
            if img is None:
                img = card_image(it["title"] or it["shot"], size, f"{it['shot']} · {it['duration']:g} s · no frame yet")
                cards += 1
            img.save(fn)
            lst.append(f"file '{fn}'\nduration {it['duration']:.3f}")
        lst.append(f"file '{os.path.join(tmp, f'f{len(pl['items']) - 1:04d}.png')}'")  # concat needs the last file twice
        lf = os.path.join(tmp, "list.txt")
        with open(lf, "w", encoding="utf-8") as f:
            f.write("\n".join(lst) + "\n")
        srt_path = os.path.splitext(out_path)[0] + ".srt"
        has_subs = bool(pl["srt"].strip())
        if has_subs:
            with open(srt_path, "w", encoding="utf-8") as f:
                f.write(pl["srt"])
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lf]
        maps = ["-map", "0:v"]
        idx = 1
        if audio:
            cmd += ["-i", audio]
            maps += ["-map", f"{idx}:a"]
            idx += 1
        if has_subs:
            cmd += ["-i", srt_path]
            maps += ["-map", f"{idx}:s"]
        cmd += maps + ["-vf", f"fps={fps},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                       "-t", f"{pl['total_s']:.3f}"]
        if audio:
            cmd += ["-c:a", "aac", "-b:a", "160k"]
        if has_subs:
            cmd += ["-c:s", "mov_text", "-metadata:s:s:0", "language=eng"]
        cmd += ["-movflags", "+faststart", out_path]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + (r.stderr or "")[-1500:])
    return {"path": out_path, "srt": srt_path if has_subs else "", "total_s": pl["total_s"], "stills": stills, "cards": cards,
            "size": list(size), "audio": bool(audio)}
