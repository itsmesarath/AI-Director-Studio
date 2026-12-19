"""ElevenLabs (paid cloud). Runs ONLY when the app sends a job that the owner approved with SPEND and the exact
credit estimate. The key comes from the ELEVENLABS_API_KEY environment variable and is never printed or logged.
Voices: only the owner's own designed voices (voice_id); no cloning."""
import json
import os
import urllib.request
from common import main

API = "https://api.elevenlabs.io/v1"


def _post(url, body, key):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read(), r.headers.get("x-character-count") or r.headers.get("character-cost")


def run(job):
    if job.get("approved") is not True:
        raise RuntimeError("not approved in the app")
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set")
    if job["task"] == "sfx":
        data, cost = _post(f"{API}/sound-generation?output_format=mp3_44100_128",
                           {"text": job["prompt"], "duration_seconds": float(job.get("seconds", 3))}, key)
    else:
        data, cost = _post(f"{API}/text-to-speech/{job['voice_id']}?output_format=mp3_44100_128",
                           {"text": job["text"], "model_id": job.get("model") or "eleven_multilingual_v2"}, key)
    mp3 = os.path.splitext(job["out"])[0] + ".mp3"
    with open(mp3, "wb") as f:
        f.write(data)
    job["out"] = mp3
    return {"engine": "elevenlabs", "out": mp3, "reported_cost": cost}


if __name__ == "__main__":
    main(run)
