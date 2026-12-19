"""Read back the rendered film independently of the timeline."""
import json
import re
import subprocess
from pathlib import Path


def check(path, ff, expected, width, height, captions=False):
    from .cut import _run, FPS
    issues = []
    result = {"issues":issues,"expected":expected,"ok":False}
    try:
        probe = str(Path(ff).with_name("ffprobe"+Path(ff).suffix))
        r = _run([probe,"-v","error","-show_entries",
                  "stream=codec_type,width,height,duration,codec_name","-of","json",path], timeout=60)
        streams = json.loads(r.stdout)["streams"]
        video = next((x for x in streams if x["codec_type"] == "video"),{})
        audio = next((x for x in streams if x["codec_type"] == "audio"),{})
        sub = any(x["codec_type"] == "subtitle" for x in streams)
        result.update(width=video.get("width"),height=video.get("height"),audio=audio.get("codec_name"),captions=sub)
        if not video or not audio:
            issues.append("Missing picture or audio track.")
            return result
        if width and height and (width,height) != (result["width"],result["height"]):
            issues.append("The frame size differs from the export setting.")
        if captions and not sub:
            issues.append("The requested subtitle track is missing.")
        if expected and abs(float(audio.get("duration") or 0) - expected/FPS) > .09:
            issues.append("Audio length differs from the cut.")
        run = _run([ff,"-v","error","-xerror","-nostats","-progress","pipe:1","-i",path,
                    "-map","0:v:0","-map","0:a:0","-fps_mode","passthrough","-f","null","-"],timeout=3600)
        counts = re.findall(rb"(?m)^frame=(\d+)",run.stdout)
        result["frames"] = int(counts[-1]) if counts else 0
        if run.returncode or not counts:
            issues.append("The complete picture and sound could not be decoded.")
        elif expected and result["frames"] != expected:
            issues.append(f"Expected {expected} frames. Decoded {result['frames']}.")
        result["ok"] = not issues
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
        issues.append("Unable to verify this file. Check FFmpeg and ffprobe.")
    return result


def recheck(root, name, file):
    from . import api, cut, project
    p = project.load(root,name)
    export = next((x for x in p.get("cut",{}).get("exports",[]) if x.get("file")==file),None)
    if not export:
        raise ValueError("Choose a film from this project's exports.")
    ff = cut.find_ffmpeg()
    if not ff:
        raise ValueError("Install FFmpeg to verify this export.")
    expected = (export.get("verification") or {}).get("expected") or export.get("frames")
    return {"verification":check(api.media_path(root,name,file),ff,expected,export.get("width"),export.get("height"),export.get("captions"))}
