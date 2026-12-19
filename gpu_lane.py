"""Shared GPU lane (v4): one lock file, gpu_lane.json, in the Continuity Studio data folder, so audio, image
and H3 jobs never run on the GPU at the same time. H3 always wins:

* "h3" acquire marks itself as waiting; from then on no new audio/image job may start, and H3 takes the lane
  as soon as the current holder releases it (or its lease expires).
* "audio" / "image" acquire refuses while H3 is waiting, while ComfyUI is rendering (h3_busy() is True),
  or while another job holds the lane.
A lease (ttl_s) makes a crashed holder's lock expire on its own. Read-modify-write is guarded by an
exclusive gpu_lane.json.lock file. Standard library only.

    tok = acquire(dir, "audio", job="VoxCPM line S03", timeout_s=0, h3_busy=lambda: not idle)
    try: ...
    finally: release(dir, tok)
"""
import contextlib
import json
import os
import time
import uuid

FILE = "gpu_lane.json"
OWNERS = ("h3", "image", "audio", "director", "storymem", "vision")  # v7: the AI director (local LLM) yields to H3 like image/audio;
# storymem: the StoryMem test engine on the separate test ComfyUI holds the lane for its whole two-stage run;
# vision: the Studio's rain vision step (SAM 2.1 small, Video Depth Anything Small), a few minutes on a short lease it renews
H3_WAIT_TTL = 120.0


class LaneBusy(RuntimeError):
    pass


def _paths(d):
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, FILE), os.path.join(d, FILE + ".lock")


@contextlib.contextmanager
def _mutex(lockf, wait_s=5.0):
    t0 = time.time()
    while True:
        try:
            fd = os.open(lockf, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lockf) > 30:  # stale mutex from a crash
                    os.remove(lockf)
                    continue
            except OSError:
                pass
            if time.time() - t0 > wait_s:
                raise LaneBusy("gpu lane file is locked by another process")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        try:
            os.remove(lockf)
        except OSError:
            pass


def _read(f):
    try:
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _write(f, st):
    tmp = f + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)
    os.replace(tmp, f)


def state(d):
    """Current lane: {holder, job, token, since, expires, h3_waiting} with expired parts cleared."""
    f, _ = _paths(d)
    st = _read(f)
    now = time.time()
    if st.get("holder") and float(st.get("expires", 0)) < now:
        st = {k: v for k, v in st.items() if k not in ("holder", "job", "token", "since", "expires", "pid")}
    if st.get("h3_waiting") and now - float(st["h3_waiting"]) > H3_WAIT_TTL:
        st.pop("h3_waiting", None)
    return st


def acquire(d, owner, job="", timeout_s=0.0, ttl_s=1800.0, h3_busy=None, poll_s=1.0):
    if owner not in OWNERS:
        raise ValueError("owner must be one of " + ", ".join(OWNERS))
    f, lk = _paths(d)
    t0 = time.time()
    while True:
        with _mutex(lk):
            st = state(d)
            now = time.time()
            why = ""
            if owner != "h3":
                if st.get("h3_waiting"):
                    why = "an H3 render is waiting for the GPU"
                elif h3_busy and h3_busy():
                    why = "ComfyUI is rendering (H3 or another queued job)"
            if not why and st.get("holder"):
                why = f"the GPU is in use by {st['holder']}: {st.get('job', '')}".rstrip(": ")
            if not why:
                tok = uuid.uuid4().hex
                st.update(holder=owner, job=str(job)[:200], token=tok, since=now, expires=now + float(ttl_s), pid=os.getpid())
                if owner == "h3":
                    st.pop("h3_waiting", None)
                _write(f, st)
                return tok
            if owner == "h3":
                st["h3_waiting"] = now  # H3 wins: block new audio/image jobs while it waits
                _write(f, st)
        if time.time() - t0 >= float(timeout_s):
            raise LaneBusy("GPU busy: " + why)
        time.sleep(poll_s)


def release(d, token):
    if not token:
        return False
    f, lk = _paths(d)
    with _mutex(lk):
        st = _read(f)
        if st.get("token") != token:
            return False
        for k in ("holder", "job", "token", "since", "expires", "pid"):
            st.pop(k, None)
        _write(f, st)
        return True


def renew(d, token, ttl_s):
    """Extends this holder's lease by ttl_s from now. False when the lane is no longer this token's (it expired and was taken)."""
    if not token:
        return False
    f, lk = _paths(d)
    with _mutex(lk):
        st = state(d)
        if st.get("token") != token:
            return False
        st["expires"] = time.time() + float(ttl_s)
        _write(f, st)
        return True


@contextlib.contextmanager
def lane(d, owner, job="", timeout_s=0.0, ttl_s=1800.0, h3_busy=None):
    tok = acquire(d, owner, job, timeout_s, ttl_s, h3_busy)
    try:
        yield tok
    finally:
        release(d, tok)
