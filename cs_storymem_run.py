"""Server side of the StoryMem TEST engine (see cs_storymem.py). Called only from /cs/api/queue_shot after the owner's
QUEUE confirm. One confirmed run = stage 1 + stage 2 of the same clip on the separate test ComfyUI; nothing retries.
The take is marked nc_test (CC BY-NC weights): Assemble skips it."""
import asyncio
import datetime as _dt
import json
import os
import shutil
import time
import uuid

import aiohttp
from PIL import Image

from . import cs_storymem as smem

POLL_S, MAX_WAIT_S = 15, 2400
NEG = ("daylight jump, sudden brightening, new characters, different face, different costume, text, subtitles, slow motion, "
       "blurry, distorted hands, extra limbs, static frame")


def _fit(im, W, H):
    im = im.convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def prepare_inputs(model, sources, start_path, resolve, run_id):
    """Write the memory keyframes and the start picture into the test ComfyUI's input folder. Returns relative names."""
    import av
    cfg = model.get("comfy") or {}
    W, H = int(cfg.get("width", 480)), int(cfg.get("height", 832))
    in_dir, _ = smem.remote_dirs(model)
    sub = f"cs_storymem/{run_id}"
    d = os.path.join(in_dir, *sub.split("/"))
    os.makedirs(d, exist_ok=True)
    frames = []
    for sid, take in sources:
        p = resolve(take["path"])
        if not os.path.exists(p):
            continue
        c = av.open(p)
        try:
            imgs = [f.to_image() for f in c.decode(video=0)]
        finally:
            c.close()
        for i in smem.keyframe_indices(len(imgs)):
            frames.append((sid, i, imgs[i]))
    frames = smem.pick_memory(frames)
    if not frames:
        raise ValueError("no earlier clip could be read for the StoryMem memory")
    names = []
    for k, (sid, i, im) in enumerate(frames):
        fn = f"mem_{k:02d}_{sid}_f{i}.png"
        _fit(im, W, H).save(os.path.join(d, fn))
        names.append(f"{sub}/{fn}")
    _fit(Image.open(start_path), W, H).save(os.path.join(d, "start.png"))
    return f"{sub}/start.png", names, [f"{sid} f{i}" for sid, i, _ in frames]


async def remote_up(url):
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as s:
            async with s.get(url + "/system_stats") as r:
                return r.status == 200
    except Exception:
        return False


async def post(url, graph, client_id):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as s:
        async with s.post(url + "/prompt", json={"prompt": graph, "client_id": client_id}) as r:
            j = await r.json()
            if r.status != 200:
                raise RuntimeError("the StoryMem test ComfyUI refused the graph: " + json.dumps(j)[:1500])
            return j["prompt_id"]


async def wait(url, pid):
    t0 = time.time()
    while time.time() - t0 < MAX_WAIT_S:
        await asyncio.sleep(POLL_S)
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
                async with s.get(f"{url}/history/{pid}") as r:
                    h = (await r.json()).get(pid)
        except Exception:
            continue  # read-only poll; the run itself is not retried
        if h and (h.get("status") or {}).get("completed") is not None:
            st = h["status"]
            if st.get("status_str") != "success":
                msg = next((m[1].get("exception_message", "") for m in st.get("messages", []) if m[0] == "execution_error"), "")
                raise RuntimeError(f"{st.get('status_str')}: {msg[:300]}")
            return h.get("outputs") or {}
    raise RuntimeError(f"not finished after {MAX_WAIT_S // 60} min")


async def run_two_stages(model, job, on_done):
    """job: dict(prompt, start, memory, frames, seed, prefix, run_id, pid1). on_done(status, local_video_or_None)."""
    url, cfg = model["remote_url"], model.get("comfy") or {}
    in_dir, out_dir = smem.remote_dirs(model)
    try:
        outs = await wait(url, job["pid1"])
        f = outs["save"]["latents"][0]
        src = os.path.join(out_dir, *(f.get("subfolder") or "").split("/"), f["filename"])
        lat = f"cs_storymem_{job['run_id']}.latent"
        shutil.copy(src, os.path.join(in_dir, lat))
        g2 = smem.graph("low", cfg, job["prompt"], NEG, job["start"], job["memory"], job["frames"], job["seed"], job["prefix"], latent_file=lat)
        pid2 = await post(url, g2, "continuity-studio-storymem")
        outs = await wait(url, pid2)
        v = (outs.get("out") or {})
        items = v.get("images") or v.get("videos") or []
        if not items:
            raise RuntimeError("stage 2 finished without a video")
        it = items[0]
        return await on_done("made", os.path.join(out_dir, *(it.get("subfolder") or "").split("/"), it["filename"]), pid2)
    except Exception as e:
        return await on_done(f"failed ({str(e)[:200]}) - no retry", None, None)


def new_run_id():
    return _dt.datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
