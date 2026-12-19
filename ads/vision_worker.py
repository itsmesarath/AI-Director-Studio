"""The vision step for rain: python -I -B -s vision_worker.py <job.json>, run by the vision venv's own python (CS_VISION_PYTHON).

Three parts, one after the other, each written to its own file in the project's rain cache, and each free to fail or be skipped
without the others:
  - masks: SAM 2.1 small follows each of the owner's first-frame shapes through the take (people matter most), at the work size;
  - depth: Video Depth Anything Small reads the take's relative depth per frame, smoothed over time, on a quarter grid;
  - fine (Phase D): SAM 2.1 small again, on an enlarged square round each of at most four people or things, for a soft outline. A shape
    whose outline fails a check on any frame is left out for the whole take, and the ones that pass are then checked together: what
    keeps one of them dry may be another's outline. It needs the masks, and changes neither masks nor depth.
Both models are imported at run time from C:\\AI\\vision_models\\src (their own repositories, Apache-2.0): nothing of their code is
copied here. Only Video Depth Anything Small may be loaded: its Base and Large models are non-commercial, and the guard refuses any
other file before torch is imported.

This file imports nothing of the Studio's or ComfyUI's. torch, sam2 and video_depth_anything are imported only inside `Real`, so
the tests run it with a stand-in (`StandIn`, allowed only when CS_VISION_STANDIN=1) and no torch.

Talks in JSON lines on stdout like rain_worker.py: {"stage": "masks" | "depth" | "fine", "done": n, "total": n}, {"note": "device",
...}, then one {"ok": true, "masks": {...} | null, "depth": {...} | null, "fine": {...} | null, "skipped": {part: sentence}, "models": {...}} or
{"ok": false, "stopped": bool, "error": sentence}. A line "stop" on stdin stops it, and so does stdin closing. Stdin is polled
between frames, never read by a thread: torch loads its libraries lazily, and on Windows a library loaded while another thread
blocks on this pipe hangs the process (the Phase B lesson). A stopped or failed step removes its partial files.
"""
import ctypes
import gc
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
import warnings

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

VISION_V = 2        # the files' version: ads/rain.py reads only this one (2: the masks file carries the followed roofs' own moves)
WORK_W = 544        # the work width, as the camera and the picture study measure
MAX_SHAPES = 24
SAM_FILE = "sam2.1_hiera_small.pt"
SAM_SHA = "6d1aa6f30de5c92224f8172114de081d104bbd23dd9dc5c58996f0cad5dc4d38"
SAM_CONFIG = "configs/sam2.1/sam2.1_hiera_s.yaml"
SAM_CODE = "2b90b9f5ceec907a1c18123530e92e794ad901a4"
VDA_FILE = "video_depth_anything_vits.pth"
VDA_SHA = "13379300b739e659f076a59d52e9801bd8d38c541a7e71f73bbca4dcfb013609"
VDA_CODE = "4f5ae23172ba60fd7bc11ef671cca678842c7072"
VDA_CONFIG = {"encoder": "vits", "features": 64, "out_channels": [48, 96, 192, 384]}   # Small: there is no encoder argument anywhere
VDA_MAX_PARAMS = 35_000_000   # Small has 29.04 M (measured); Base and Large are far bigger
VDA_INPUT = 308     # short side: 7.0 s a 32-frame window on the processor against 37.7 s at 518 (measured 2026-11-25)
# Measured on the RTX 5080 (2026-11-25, three takes): torch's peak 0.72 GB for the masks and 1.45 GB for the depth, and the whole
# step's process 2.2 GB over the idle card (CUDA's own context included). Each part asks for its peak plus that context.
SAM_VRAM_GB, VDA_VRAM_GB = 2.0, 2.5
CPU_MASKS = False   # following shapes on the processor: 3.3 s a frame for 2 shapes (measured), too slow for a take
STANDIN_SHA = "stand-in"
FINE_V = 2          # the fine outlines' own file version (ads/rain.py holds the same number; a test checks it). 2: a part left out is
                    # excused only where the rain keeps it dry, and the drawn shape is compared whole; nothing judged before is used
# Every part of the step, in the order they are made: its file's version, its model's name in the answer, the SHA-256 its model is pinned
# to, the graphics memory it asks for, what is said when it fails, and what is said when it is not tried on the processor. "masks" and
# "fine" use the same model. Anything that picks by part (here and in ads/rainrun.py) reads this table.
PARTS = {
    "masks": {"v": VISION_V, "model": "sam", "sha": SAM_SHA, "vram_gb": SAM_VRAM_GB, "failed": "the shapes could not be followed",
              "no_cpu": "following the shapes on the processor would take too long"},
    "depth": {"v": VISION_V, "model": "depth", "sha": VDA_SHA, "vram_gb": VDA_VRAM_GB, "failed": "the depth could not be read",
              "no_cpu": "reading the depth on the processor would take too long"},
    "fine": {"v": FINE_V, "model": "fine", "sha": SAM_SHA, "vram_gb": SAM_VRAM_GB, "failed": "the finer outlines could not be made",
             "no_cpu": "making finer outlines on the processor would take too long"},
}
IOU_FIXED, IOU_PEOPLE = .80, .60
# One frame in which a followed outline barely overlaps the one before (both there, both a believable size) is not a shape that moved:
# the take has a cut or a dissolve there, and SAM went on with something else (Temple pond S01 take 4, 2026-11-25: a banyan trunk
# kept with a frame at 0.13 after the cut at frame 70). Nothing after such a frame is believed.
CUT_IOU_FIXED, CUT_IOU_PEOPLE = .30, .15
# Phase C.2, a check that knows how the camera moved (measured on the stored masks of tea, temple and arc, 2026-11-25). The take's
# size change is the median of each followed thing's own size step: arc's camera pushes in 2.7 times (the roof's height 132 -> 329 px,
# a similarity fitted to the roof 2.678, this median 2.742), where Phase B's estimate from the picture said 1.698.
STEP_MIN_PX = 150         # a mask smaller than this gives no size vote (a puddle, a sliver)
STEP_RANGE = (.8, 1.25)   # a thing's own size step outside this is not the camera's (arc's largest real step: 1.039)
STEP_CLAMP = (.92, 1.08)  # the take's size step per frame, at most
MIN_VOTES = 2             # one followed thing alone does not say how the camera moved: the size change stays 1, today's rule
SHIFT_MAX = .6            # of the box's shorter side, + 4 px: arc's posts moved up to 11 px a frame at 22 to 86 px wide; a jump to the next
                          # post is several post widths
HOLD_MIN = .90            # one outline holds the other (a part came or went: arc's right post's fork arms, .99 .93 .91); a jump: about 0
COVER_MIN = .5            # a shrink is a hiding when at least half of what went missing is under other followed things
HIDE_MAX = 8              # frames in a row: a longer hiding is a loss (arc's left post was hidden for 5, behind each front post)
FIT_Q = 4                 # the roof's own move is fitted at a quarter of the work size
# After the review (2026-11-25). A push-in also spreads the followed things apart: over CTR_WIN frames the distances between their
# centres (median over pairs at least CTR_PAIR_PX apart, of CTR_VOTES or more things the frame does not cut) grow as their sizes do. Where
# the two disagree by more than CTR_TOL (log), the masks spill or wear away where they stand, and the size change is held there (a still
# camera with two bushes spilling 1.2 per cent a frame read as a push-in to 1.84). Measured: arc .088 at most, tea .012, temple .016.
CTR_WIN, CTR_VOTES, CTR_PAIR_PX, CTR_TOL = 20, 4, 40, .15
# A mask that grows half as much again as the camera explains, against the least of its last SPILL_WIN good frames that touched no new
# edge and came step by step, has spilled onto something beside it (arc's path onto the grass: 1.68; every other believed shape of arc
# and tea 1.38 or less).
SPILL_MAX, SPILL_WIN = 1.5, 10
SIZE_STEP = 1.25          # a good frame counts toward that measure when its size is within this of the last one that did
FIT_SMOOTH = (9, 5)       # the roof's move per frame: a centred median over 9 frames, then a mean over 5 (arc shook by up to 45 px without)
GB = 1024 ** 3
# Phase D, the fine outlines. Measured 2026-12-01 on the three Temple pond takes: lengths and areas at the work size, 544 wide (scaled for a
# narrower take), unless they say the take's own px.
FINE_SIZE = 1024          # SAM's own picture size: each crop is enlarged to it
MAX_CUT, CUT_MIN_PX = 4, 6000          # where a small figure falls on the work grid decides how much of a missing hand is counted. Tried at
                                       # thousands of places and sizes: Latha's own (11,000 px or more), made smaller, could pass without it
                                       # up to 3,900 px, and a drawn figure without a slimmer hand (1.2 per cent of her) up to 5,300. Never
                                       # scaled for a narrower take: the least that can be taken off an outline is 1 px there too
CROP_LEAST, CROP_MOST = 1 / 3, 2 / 3   # the crop's side, of the take's shorter side: smaller adds no detail, larger has not been measured
CROP_MARGIN, CROP_MARGIN_PX = .12, 16  # round what it must hold: of its longer side, and never less than 16 px at 768 wide
CROP_SMOOTH = 9           # frames its corner is averaged over
PART_MIN = .05            # main_piece keeps a piece this much of the largest
PROMPT_AGREE, BOX_GROW = .90, .15      # Latha .979 .963 .976; the lamps .191 .837 .801, two of them wrong
MISS_PX, MISS_LEAST, MISS_SHARE = 50, 12, .0045   # a piece left out: Latha's largest 25 12 13; a hand, a bun, a face or a foot 110 or more
PERSON_KEPT = (.37, 2.45)                         # how many times the drawn area an outline may be for the rain to keep it dry: just inside
                                                  # ads/rain.py's PERSON_SIZE (a test ties them), which is measured at the take's own size
SEAM_NEAR, SEAM_SHUT, SEAM_IN = 2, 1, 2           # see seam(): no more than ads/rain.py really closes (a test lays one over the other)
FINE_IOU, FINE_RATIO = .80, (.80, 1.25)
SOFT_MAX, SOFT_ALPHA, SOFT_IN = .005, 243, 4      # below .95 of 255, at least 4 of the take's px inside
SOFT_PIECE = 40           # in one piece, the take's px at 768 wide: Latha's largest 25 2 0; her nose and mouth half clear 63, her toes 109
EDGE_ALPHA = 12           # on the crop's edge, unless it is the frame's: the outline may go on outside what SAM was shown
DRAWN_MAX = .05           # the largest piece of the drawn shape left out, of the outline: Latha drawn close .1 and 1.5 per cent, a little loosely
                          # 2.5, too loosely 15.2 (S01; drawn closer 2.4). With her lowest tenth gone from both outlines 7.0 or more, her head 14.2
SWS = "lanczos+accurate_rnd+full_chroma_int"      # how ads/rain.py reads the take's colours: the crops come from the same pixels
# Time kept back to write the file: savez packs about 180 MB of these outlines a second (measured), and a busy laptop is slower.
SAVE_S, SAVE_RATE = 5.0, 25e6

ONLY_SMALL = "Only Video Depth Anything Small may be used (its Base and Large models are non-commercial). Depth was not read."
NOT_SAM = "Only SAM 2.1 small, the file the Studio was built for, may be used. The shapes were not followed."
NOT_SAM_FINE = "Only SAM 2.1 small, the file the Studio was built for, may be used. No finer outlines were made."
NOT_FOLLOWED = "the shapes were not followed"
NOT_STEADY = "its outline was not followed well"
REDRAW = "Draw it closer to its edge (zoom in), then try again"
UNCLEAR = "the Studio could not tell its edge. " + REDRAW
LEFT_OUT = "part of the shape you drew is not in its outline. " + REDRAW
TOO_SMALL = "it is too small for a finer outline"
TOO_BIG = "it fills too much of the shot for a finer outline"
TOO_MANY = f"the Studio cuts out at most {MAX_CUT} things in a take"
NO_TIME = "there was not enough time"
NO_VRAM = "the graphics card ran out of memory"
WRONG_CODE = "The vision code is not the version the Studio was built for."


class Stop(Exception):
    """The server asked this step to stop, or went away."""


class Refused(Exception):
    """A guard said no, in a sentence."""


class Late(Exception):
    """There is no time left to finish a shape's fine outline and save the file."""


class Unsure(Exception):
    """The two prompts of one shape gave different outlines (`agree`, their overlap)."""

    def __init__(self, agree):
        super().__init__(f"{agree:.3f}")
        self.agree = float(agree)


_OUT = None   # stdout's own file, kept for the JSON lines alone (see _protocol_out)


def say(**kw):
    out = _OUT or sys.stdout
    try:
        out.write(json.dumps(kw) + "\n")
        out.flush()
    except (OSError, ValueError):
        pass  # the server is gone: nothing to tell


def _protocol_out():
    """The JSON lines get stdout's file to themselves. Anything else written there, even from C (Video Depth Anything prints
    "xFormers not available" when it is imported: seen in the CPU smoke check), goes to stderr instead."""
    global _OUT
    try:
        sys.stdout.flush()
        fd = os.dup(1)
        os.dup2(2, 1)
        _OUT = os.fdopen(fd, "w", encoding="utf-8")
        sys.stdout = sys.stderr
    except (OSError, ValueError):
        _OUT = None


class Poll:
    """Has the server asked us to stop? Called between frames; reads only what is already waiting on stdin."""

    def __init__(self, fd=0):
        self.fd, self.buf, self.stopped = fd, b"", False

    def __call__(self):
        if self.stopped:
            return True
        try:
            data = self._read()
        except (OSError, ValueError):
            data = None
        if data is None:  # stdin closed: the server is gone
            self.stopped = True
        elif data:
            self.buf += data
            if any(x.strip() == b"stop" for x in self.buf.split(b"\n")):
                self.stopped = True
            self.buf = self.buf[-16:]
        return self.stopped

    def _read(self):
        if os.name == "nt":
            import msvcrt
            h = msvcrt.get_osfhandle(self.fd)
            avail = ctypes.c_ulong(0)
            if not ctypes.windll.kernel32.PeekNamedPipe(ctypes.c_void_p(h), None, 0, None, ctypes.byref(avail), None):
                return None  # a broken pipe, or not a pipe at all: counted as closed
            return os.read(self.fd, avail.value) if avail.value else b""
        import select
        ready, _, _ = select.select([self.fd], [], [], 0)
        if not ready:
            return b""
        got = os.read(self.fd, 4096)
        return got if got else None


# ---------------------------------------------------------------- guards (pure: no torch)
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def git_commit(repo):
    """The commit a checkout is on, read from .git as plain files (no git process), or ""."""
    g = os.path.join(repo, ".git")
    try:
        with open(os.path.join(g, "HEAD"), encoding="utf-8") as f:
            head = f.read().strip()
        if not head.startswith("ref:"):
            return head.lower()
        ref = head[4:].strip()
        p = os.path.join(g, *ref.split("/"))
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return f.read().strip().lower()
        with open(os.path.join(g, "packed-refs"), encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0].lower()
    except OSError:
        pass
    return ""


def check_depth_checkpoint(path):
    """Refuses anything but Video Depth Anything Small, by its name and its SHA-256, before torch is imported."""
    if os.path.basename(str(path)) != VDA_FILE or not os.path.isfile(path) or sha256_file(path) != VDA_SHA:
        raise Refused(ONLY_SMALL)
    return {"file": VDA_FILE, "sha256": VDA_SHA}


def check_sam_checkpoint(path, words=NOT_SAM):
    if os.path.basename(str(path)) != SAM_FILE or not os.path.isfile(path) or sha256_file(path) != SAM_SHA:
        raise Refused(words)
    return {"file": SAM_FILE, "sha256": SAM_SHA}


def check_code(home):
    if git_commit(os.path.join(home, "src", "sam2")) != SAM_CODE or git_commit(os.path.join(home, "src", "Video-Depth-Anything")) != VDA_CODE:
        raise Refused(WRONG_CODE)


# ---------------------------------------------------------------- where each part runs (pure)
def est_cpu_depth(n):
    """Seconds to read the depth on the processor at VDA_INPUT: one 32-frame window took 7.0 s, and windows step by 22 frames."""
    return 3 + 7.5 * math.ceil(max(1, int(n)) / 22)


def card_why(part, gpu, cuda, free_gb, margin_gb=1.5):
    """Why this part cannot run on the graphics card, or "": only with the lane held, a card there and room on it."""
    if not gpu:
        return "the graphics card was busy"
    if not cuda:
        return "there is no graphics card this step can use"
    return "" if free_gb >= PARTS[part]["vram_gb"] + margin_gb else f"only {free_gb:.1f} GB of graphics memory was free (Unreal may be open)"


def choose_device(part, gpu, cuda, free_gb, n, margin_gb=1.5, cpu_budget_s=180):
    """-> ("cuda" | "cpu" | "skip", why). The graphics card when it can; else the depth on the processor when that is quick enough; the
    masks and the fine outlines never on the processor."""
    why = card_why(part, gpu, cuda, free_gb, margin_gb)
    if not why:
        return "cuda", ""
    if (part == "depth" and est_cpu_depth(n) <= cpu_budget_s) or (part == "masks" and CPU_MASKS):  # CPU_MASKS: only a smoke check on a few frames
        return "cpu", why
    return "skip", why + (", and " + PARTS[part]["no_cpu"] if part == "depth" or not gpu else "")


# ---------------------------------------------------------------- masks: pure helpers
def work_size(width, height):
    tw = min(WORK_W, int(width))
    return tw, int(round(int(height) * tw / int(width)))


def raster(points, width, tw, th):
    """A shape's polygon at the work size, as the engine rasterizes it."""
    k = tw / float(width)
    im = Image.new("L", (tw, th))
    ImageDraw.Draw(im).polygon([(float(x) * k, float(y) * k) for x, y in points], fill=255)
    return np.asarray(im) > 0


def grow(m, r):
    """A mask made r pixels wider, by a box."""
    if r <= 0:
        return m
    c = np.zeros((m.shape[0] + 1, m.shape[1] + 1), np.int32)
    c[1:, 1:] = m.cumsum(0).cumsum(1)
    h, w = m.shape
    y0, y1 = np.clip(np.arange(h) - r, 0, h), np.clip(np.arange(h) + r + 1, 0, h)
    x0, x1 = np.clip(np.arange(w) - r, 0, w), np.clip(np.arange(w) + r + 1, 0, w)
    return (c[y1][:, x1] - c[y0][:, x1] - c[y1][:, x0] + c[y0][:, x0]) > 0


def erode(m, r):
    return ~grow(~m, r)


def bbox(m):
    ys, xs = np.nonzero(m)
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())) if len(xs) else None


def refine_points(m):
    """Positive points inside a shape, all deterministic: the centroid when it lies inside, and the centroid of each quarter of the shape
    shrunk by 6 px. At most 5."""
    pts = []
    ys, xs = np.nonzero(m)
    if not len(xs):
        return pts
    cx, cy = float(xs.mean()), float(ys.mean())
    if m[int(round(cy)), int(round(cx))]:
        pts.append([cx, cy])
    e = erode(m, 6)
    ys, xs = np.nonzero(e)
    if len(xs):
        my, mx = ys.mean(), xs.mean()
        for qy in (ys < my, ys >= my):
            for qx in (xs < mx, xs >= mx):
                sel = qy & qx
                if sel.any():
                    px, py = float(xs[sel].mean()), float(ys[sel].mean())
                    if e[int(round(py)), int(round(px))]:
                        pts.append([px, py])
    return pts[:5]


def is_person(s):
    return s["kind"] == "moving" or (s["kind"] == "front" and not s.get("anchor"))


def agrees(got, poly, person):
    """Does SAM's snapped outline still mean the owner's shape? Otherwise the polygon itself is the prompt."""
    a, b = int(got.sum()), int(poly.sum())
    if not a or not b:
        return False
    iou = (got & poly).sum() / float((got | poly).sum())
    return iou >= (.5 if person else .6) and .5 <= a / b <= 1.6


def tolerant_iou(a, b, r=2):
    """IoU of the two masks each grown by r px, so a 1 px jitter on a small puddle is not flicker. Two empty masks agree."""
    A, B = grow(a, r), grow(b, r)
    u = int((A | B).sum())
    return 1.0 if u == 0 else float((A & B).sum()) / u


def _win(a, b, r):
    """The window around both masks' boxes, grown by r + 1, as two slices, or None when both are empty. tolerant_iou on it is exactly
    tolerant_iou on the whole frame (grow() stops at the frame's own edges, and the window does too), about 8 times faster."""
    boxes = [x for x in (bbox(a), bbox(b)) if x is not None]
    if not boxes:
        return None
    h, w = a.shape
    x0, y0 = max(0, min(x[0] for x in boxes) - r - 1), max(0, min(x[1] for x in boxes) - r - 1)
    x1, y1 = min(w, max(x[2] for x in boxes) + r + 2), min(h, max(x[3] for x in boxes) + r + 2)
    return slice(y0, y1), slice(x0, x1)


def tol_iou(a, b, r=2):
    """tolerant_iou, worked out on the window around the two masks."""
    w = _win(a, b, r)
    return 1.0 if w is None else tolerant_iou(a[w], b[w], r)


def holds(a, b, r=2):
    """Of the smaller of the two outlines (each grown by r), the share that lies inside the other: a part that came or went (a post's
    fork arms) holds, a jump to something else does not."""
    w = _win(a, b, r)
    if w is None or not a.any() or not b.any():
        return 0.0
    A, B = grow(a[w], r), grow(b[w], r)
    return float((A & B).sum()) / min(int(A.sum()), int(B.sum()))


def _centre(m):
    ys, xs = np.nonzero(m)
    return np.array([xs.mean(), ys.mean()]) if len(xs) else None


def _reach(m):
    """How far a thing's centre may go between two frames: SHIFT_MAX of its box's shorter side, + 4 px."""
    b = bbox(m)
    return 0.0 if b is None else SHIFT_MAX * min(b[2] - b[0] + 1, b[3] - b[1] + 1) + 4


def moved_iou(cur, prev):
    """tol_iou after moving `prev` with its centre and scaling it by the square root of the area's change (kept within .9 to 1.1): a thin
    post that moved fast overlaps its last outline fully. 0 when the centre moved further than SHIFT_MAX of the box's shorter side
    (+ 4 px), which a thing does not do between two frames: a mask that jumped to the next post."""
    if not cur.any() or not prev.any():
        return 0.0
    ys, xs = np.nonzero(cur)
    py, px = np.nonzero(prev)
    cx, cy, qx, qy = xs.mean(), ys.mean(), px.mean(), py.mean()
    b = bbox(prev)
    if math.hypot(cx - qx, cy - qy) > SHIFT_MAX * min(b[2] - b[0] + 1, b[3] - b[1] + 1) + 4:
        return 0.0
    g = min(max(math.sqrt(len(xs) / len(px)), .9), 1.1)
    out = np.zeros_like(prev)
    X, Y = np.rint((px - qx) * g + cx).astype(int), np.rint((py - qy) * g + cy).astype(int)
    k = (X >= 0) & (X < prev.shape[1]) & (Y >= 0) & (Y < prev.shape[0])
    out[Y[k], X[k]] = True
    if g > 1.0:   # a forward copy leaves pinholes when it grows: close them
        out = erode(grow(out, 1), 1)
    return tol_iou(cur, out)


def _edges(box, tw, th, px=3):
    """Which of the frame's edges (l, t, r, b) a box touches."""
    if box is None:
        return set()
    return {e for e, on in (("l", box[0] <= px), ("t", box[1] <= px), ("r", box[2] >= tw - 1 - px), ("b", box[3] >= th - 1 - px)) if on}


JUMP = 2.0   # a mask that halves or doubles from one good frame to the next was lost, not moved


def take_scale(get, ids, n, tw, th):
    """How much the camera's push in (or pull out) changed sizes, frame by frame -> S (n,), S[0] = 1. `get(id, f)` -> mask. On each
    frame step each followed thing that is not a person votes its own size step: on each axis the frame does not cut, its box's width or
    height ratio (both: their geometric mean). A mask under STEP_MIN_PX, or a step outside STEP_RANGE, gives no vote. The step is the
    median of at least MIN_VOTES votes (else 1), at most STEP_CLAMP. Only the size is shared: each thing's own move is its own.
    A push-in also spreads the things apart: where, over CTR_WIN frames, the distances between their centres disagree with the size change
    by more than CTR_TOL, the sizes changed where the things stand (masks spilling or wearing away), and the size change holds there."""
    box = {(i, f): None for i in ids for f in range(n)}
    big = {}
    for i in ids:
        for f in range(n):
            m = get(i, f)
            box[i, f] = bbox(m)
            big[i, f] = box[i, f] is not None and int(m.sum()) >= STEP_MIN_PX
    step = np.ones(n)
    for f in range(1, n):
        votes = []
        for i in ids:
            b1, b0 = box[i, f], box[i, f - 1]
            if b0 is None or b1 is None or not big[i, f]:
                continue
            e = _edges(b0, tw, th) | _edges(b1, tw, th)
            r = []
            if not e & {"l", "r"}:
                r.append((b1[2] - b1[0] + 1) / (b0[2] - b0[0] + 1))
            if not e & {"t", "b"}:
                r.append((b1[3] - b1[1] + 1) / (b0[3] - b0[1] + 1))
            if r:
                g = float(np.exp(np.mean(np.log(r))))
                if STEP_RANGE[0] <= g <= STEP_RANGE[1]:
                    votes.append(g)
        step[f] = min(max(float(np.median(votes)) if len(votes) >= MIN_VOTES else 1.0, STEP_CLAMP[0]), STEP_CLAMP[1])
    S = np.cumprod(step)
    k = min(CTR_WIN, n - 1)
    held, doubt = np.zeros(n, bool), False
    for f in range(k, n) if k >= 10 else ():
        g0 = f - k
        v = [i for i in ids if big[i, f] and big[i, g0] and not _edges(box[i, f], tw, th) and not _edges(box[i, g0], tw, th)]
        c0 = np.array([[(box[i, g0][0] + box[i, g0][2]) / 2, (box[i, g0][1] + box[i, g0][3]) / 2] for i in v]).reshape(-1, 2)
        c1 = np.array([[(box[i, f][0] + box[i, f][2]) / 2, (box[i, f][1] + box[i, f][3]) / 2] for i in v]).reshape(-1, 2)
        pr = [math.hypot(*(c1[a] - c1[b])) / d for a in range(len(v)) for b in range(a + 1, len(v)) if (d := math.hypot(*(c0[a] - c0[b]))) >= CTR_PAIR_PX]
        if len(v) >= CTR_VOTES and pr:
            doubt = abs(math.log(S[f] / S[g0]) - math.log(max(float(np.median(pr)), 1e-6))) > CTR_TOL
            if doubt:
                held[g0 + 1:f + 1] = True
        elif doubt:   # too few things left to say: the last word stands
            held[f] = True
    if held.any():
        step[held] = 1.0
        S = np.cumprod(step)
    return S


def _why(use, nl, n, cut_at, low, back=0, swap_at=None, spilled=0):
    if use:
        return ""
    if swap_at is not None:
        return f"its outline moved onto something else as it left the picture, at frame {swap_at}"
    if nl is not None:
        if back:
            return f"it left the picture and something else came back in its place in {back} frames"
        if spilled and 2 * spilled >= nl:
            return f"its outline spread onto something beside it in {spilled} of {n} frames"
        return f"it was lost in {nl} of {n} frames"
    if cut_at is not None:
        return f"its outline jumped to something else at frame {cut_at} (a cut or a dissolve in the take?)"
    return f"its outline jumped in {low} of {n - 1} frames"


def _retreats(cur, prev, e):
    """Does the box's side away from edge e come toward it, or stay within 2 px (a thing going out through e shrinks from its far side;
    SAM's outline wobbles by a pixel or two)?"""
    i, sgn = {"l": (2, -1), "r": (0, 1), "t": (3, -1), "b": (1, 1)}[e]
    return sgn * (cur[i] - prev[i]) >= -2


def flicker(get, n, at, person, tw, th, scale=None, cover=None, info=None):
    """How steady a followed mask is. `get(f)` -> bool mask at the work size. -> (area, iou, lost, use, why); `info` (a dict), when given,
    receives cut_at, hidden, back, low (the jumps the verdict counted),
    swap_at and spilled.
    iou[f] is the tolerant IoU with the neighbour toward `at`. A frame is lost when its area is 0, far from the prompt frame's, or half
    or double the last good frame's (SAM dropped the legs, or spilled onto the wall), unless the thing went out of the frame: the last
    good mask touched an edge it did not touch on the frame it was drawn on. Touching an edge is not leaving: a person in a medium shot
    is cut by the bottom of the frame all along, and a ground runs from side to side.
    A person, or no `scale`, keeps exactly these rules. For anything else `scale` (take_scale) says how the camera changed sizes, and
    `cover(f)` (or None) where other followed things stand in front: see _flicker_camera."""
    if person or scale is None:
        return _flicker_today(get, n, at, person, tw, th, info)
    return _flicker_camera(get, n, at, tw, th, scale, cover, info)


def _flicker_today(get, n, at, person, tw, th, info):
    area = np.zeros(n, np.int32)
    iou = np.ones(n, np.float32)
    lost = np.zeros(n, bool)
    info = {} if info is None else info
    info.update(cut_at=None, hidden=0, back=0, low=n)
    first = get(at)
    area[at] = int(first.sum())
    a0 = int(area[at])
    if a0 == 0:
        lost[:] = True
        return area, iou * 0, lost, False, "nothing was found in it on the frame it was drawn on"
    lo, hi = (.25, 4.0) if person else (.4, 2.5)
    drawn_at = _edges(bbox(first), tw, th)
    cut_at, cut_thr = None, CUT_IOU_PEOPLE if person else CUT_IOU_FIXED
    for order in (range(at + 1, n), range(at - 1, -1, -1)):
        prev, last, la, prev_bad = first, bbox(first), a0, False
        for f in order:
            cur = get(f)
            area[f] = int(cur.sum())
            iou[f] = tol_iou(cur, prev)
            bad = area[f] == 0 or not lo * a0 <= area[f] <= hi * a0 or not la / JUMP <= area[f] <= la * JUMP
            if bad and not (_edges(last, tw, th) - drawn_at):
                lost[f] = True
            if not bad and not prev_bad and iou[f] < cut_thr and cut_at is None:
                cut_at = f   # both outlines there and believable, and they hardly overlap: something else, not the shape moved
            if not bad:
                last, la = bbox(cur), int(area[f])
            prev, prev_bad = cur, bad
    low, nl = int((iou < (IOU_PEOPLE if person else IOU_FIXED)).sum()), int(lost.sum())
    low_ok, lost_ok = (low <= .25 * n, nl <= .25 * n) if person else (low <= max(2, .03 * n), nl <= .05 * n)
    use = low_ok and lost_ok and cut_at is None
    info.update(cut_at=cut_at, low=low)
    return area, iou, lost, bool(use), _why(use, None if lost_ok else nl, n, cut_at, low)


def _flicker_camera(get, n, at, tw, th, scale, cover, info):
    """The check for a thing that is not a person, knowing how the camera moved (Phase C.2; arc, a continuous arc and push-in, 2026-11-25):
      - its size is judged against the drawn frame's area times (S[f] / S[at])^2, and the half-or-double test against the last good frame
        by the same change since then;
      - a step is steady when the plain tolerant IoU is IOU_FIXED or more, or the last outline moved with its centre overlaps that much
        (moved_iou), or one outline holds the other (holds); the stored iou stays the plain one;
      - a shrinking outline touching an edge it did not touch on the drawn frame is leaving the picture, not jumping. One shrinking steadily
        through an edge it did touch there (held by the outline before, its far side coming toward that edge) is leaving too, and so is
        the empty frame right after it; a sudden loss at such an edge is a loss;
      - while it is leaving, an outline that is not a steady step from the one before is something else (SAM went over to the next post,
        or to a person's legs): that frame and every later one is lost, and the shape is refused;
      - after it went out through an edge, an outline that comes back without touching that edge is something else, and lost (`back`);
      - an outline grown SPILL_MAX times what the camera explains, against the least of its last SPILL_WIN good frames that touched no new
        edge and whose size came step by step (within SIZE_STEP), has spread onto something beside it: lost there;
      - a shrink the edge does not explain is hidden, not lost, when at least COVER_MIN of what went missing lies under `cover(f)`, for at
        most HIDE_MAX frames in a row. Hidden frames count neither as lost nor as jumps;
      - the cut rule: both outlines believable, hardly overlapping, and not a steady step by any of the three tests.
    The limits (lost at most 5 per cent of the frames, jumps at most 3 per cent or 2) are today's."""
    area = np.zeros(n, np.int32)
    iou = np.ones(n, np.float32)
    lost = np.zeros(n, bool)
    steady, spare, hid, spill = np.ones(n, bool), np.zeros(n, bool), np.zeros(n, bool), np.zeros(n, bool)
    info = {} if info is None else info
    info.update(cut_at=None, hidden=0, back=0, low=n, swap_at=None, spilled=0)
    first = get(at)
    area[at] = int(first.sum())
    a0 = int(area[at])
    if a0 == 0:
        lost[:] = True
        return area, iou * 0, lost, False, "nothing was found in it on the frame it was drawn on"
    lo, hi = .4, 2.5
    k = lambda f: float(scale[f] / scale[at]) ** 2   # noqa: E731
    drawn_at = _edges(bbox(first), tw, th)
    cut_at, back, swap_at = None, 0, None

    def under(f, was, now):
        """Did at least COVER_MIN of what went missing go behind the followed things in front?"""
        if cover is None:
            return False
        gap = was & ~now
        return bool(gap.any()) and int((gap & cover(f)).sum()) >= COVER_MIN * int(gap.sum())

    for order in (range(at + 1, n), range(at - 1, -1, -1)):
        prev, pa, last, la, lf, lastm, prev_bad, gone_by = first, a0, bbox(first), a0, at, first, False, None
        leaving, prev_went, swapped, ref = set(), False, False, [1.0]
        pc, pv = _centre(first), None
        for f in order:
            cur = get(f)
            area[f] = int(cur.sum())
            iou[f] = tol_iou(cur, prev)
            cc = _centre(cur)
            v = None if cc is None or pc is None else cc - pc
            # moved with its centre: believed only when it keeps on moving about as it did (a mask flicking back and forth between two
            # things 15 px apart is no post moving 15 px a frame)
            smooth = v is None or pv is None or math.hypot(*(v - pv)) <= _reach(prev)
            steady[f] = iou[f] >= IOU_FIXED or (smooth and moved_iou(cur, prev) >= IOU_FIXED) or holds(cur, prev) >= HOLD_MIN
            pc, pv = cc, v
            bc, bp = bbox(cur), bbox(prev)
            ec, ep = _edges(bc, tw, th), _edges(bp, tw, th)
            if (ec | ep) - drawn_at and area[f] < pa:
                spare[f] = True   # leaving through an edge: its outline shrinks, which is no jump
            kk, kl = k(f), k(f) / k(lf)
            small = area[f] == 0 or area[f] < lo * a0 * kk or area[f] < la * kl / JUMP
            bad = small or area[f] > hi * a0 * kk or area[f] > la * kl * JUMP
            out_by = _edges(last, tw, th) - drawn_at
            # going out steadily through an edge it was drawn against
            went = set()
            if small and not out_by and 0 < area[f] < pa and steady[f] and holds(cur, prev) >= HOLD_MIN:
                went = {e for e in ec & ep & drawn_at if _retreats(bc, bp, e)}
            elif area[f] == 0 and leaving:
                went = set(leaving)
            if went:
                spare[f] = True
            if gone_by is None and not swapped and area[f] and pa and not steady[f] and ((out_by & ep) or prev_went) and not under(f, lastm, cur):
                swapped = True   # it was going out, and this outline is not its next step: something else
                swap_at = f if swap_at is None else swap_at
            if swapped and area[f]:
                lost[f], bad = True, True
                back += 1
            elif gone_by is not None and area[f] and not (ec & gone_by):
                lost[f], bad = True, True   # it went out through an edge and came back elsewhere: something else
                back += 1
            rel = area[f] / (a0 * kk)
            if not lost[f] and area[f] and rel > SPILL_MAX * min(ref):
                lost[f] = spill[f] = bad = True
            if bad and not lost[f] and not out_by and not went:
                if small and under(f, lastm, cur):
                    hid[f] = True
                if not hid[f]:
                    lost[f] = True
            if area[f] == 0 and gone_by is None and (out_by or went):
                gone_by = out_by or went
            if not bad and not prev_bad and iou[f] < CUT_IOU_FIXED and not steady[f] and cut_at is None:
                cut_at = f
            if not bad:
                last, la, lf, lastm = bc, int(area[f]), f, cur
                if not (ec - drawn_at) and abs(math.log(max(rel, 1e-9) / ref[-1])) <= math.log(SIZE_STEP):
                    ref = (ref + [rel])[-SPILL_WIN:]   # a size it came to step by step: a frame half hidden is no measure
            prev, pa, prev_bad = cur, int(area[f]), bad
            prev_went = bool(went)
            leaving = went
    run = 0
    for f in range(n):
        run = run + 1 if hid[f] else 0
        if run > HIDE_MAX:
            lost[f - run + 1:f + 1] = True
    hid &= ~lost
    steady[at] = True
    low, nl = int((~steady & ~spare & ~hid).sum()), int(lost.sum())
    low_ok, lost_ok = low <= max(2, .03 * n), nl <= .05 * n
    use = low_ok and lost_ok and cut_at is None and swap_at is None
    info.update(cut_at=cut_at, hidden=int(hid.sum()), back=back, low=low, swap_at=swap_at, spilled=int(spill.sum()))
    return area, iou, lost, bool(use), _why(use, None if lost_ok else nl, n, cut_at, low, back, swap_at, int(spill.sum()))


def judge(shapes, get, n, tw, th, alive=None):
    """Every followed shape of one take -> (S, {id: (area, iou, lost, use, why, info)}). `get(id, f)` -> mask. With a cut in the take every
    shape but the one that showed it says so.
    S is the take's size change (take_scale, from the shapes that are not people). A first pass judges each shape; a second pass, only for
    a refused shape that is not a person, counts as hidden what went behind the followed things in front (In front and Roof shapes used in
    the first pass, minus their lost frames). A person keeps today's rules and is never hidden nor cover. A cut in the take, seen in any
    shape (a person's included), stops every shape: nothing after a cut is believed. `alive()` is called between shapes."""
    alive = alive or (lambda: None)
    people = {s["id"] for s in shapes if is_person(s)}
    ats = {s["id"]: (int(s.get("at_f", 0)) if s["kind"] == "moving" else 0) for s in shapes}
    S = take_scale(get, [s["id"] for s in shapes if s["id"] not in people], n, tw, th)

    def one(s, cover=None):
        alive()
        info = {}
        sid = s["id"]
        r = flicker(lambda f: get(sid, f), n, ats[sid], sid in people, tw, th, scale=S, cover=cover, info=info)
        return r + (info,)

    res = {s["id"]: one(s) for s in shapes}
    front = [s["id"] for s in shapes if s["id"] not in people and s["kind"] in ("front", "roof") and res[s["id"]][3]]
    for s in shapes:
        sid = s["id"]
        if sid in people or res[sid][3]:
            continue
        others = [o for o in front if o != sid]
        if others:
            def cover(f, others=others):
                m = np.zeros((th, tw), bool)
                for o in others:
                    if not res[o][2][f]:
                        m |= get(o, f)
                return m
            res[sid] = one(s, cover)
    cuts = [r[5]["cut_at"] for r in res.values() if r[5].get("cut_at") is not None]
    if cuts:
        c = min(cuts)
        for sid, r in list(res.items()):
            if r[3] or r[5].get("cut_at") is None:   # nothing after a cut is believed, and that is what the card should say
                res[sid] = r[:3] + (False, f"the take cuts to another shot at frame {c}") + r[5:]
    return S, res


def take_cut(res):
    """The take's first cut, as the shapes' outlines saw it (judge's results), or None: the rain refuses a take with one (Phase C.3)."""
    cuts = [r[5]["cut_at"] for r in res.values() if r[5].get("cut_at") is not None]
    return int(min(cuts)) if cuts else None


# ---------------------------------------------------------------- the followed roof's own move (pure)
def _down(m, q=FIT_Q):
    h, w = m.shape[0] // q * q, m.shape[1] // q * q
    return m[:h, :w].reshape(h // q, q, w // q, q).mean((1, 3)) >= .5


def _sim(p, c):
    """p = (log scale, degrees, tx, ty) about the point c -> 2 x 3: x' = s R (x - c) + c + t."""
    ls, deg, tx, ty = p
    s, a = math.exp(ls), math.radians(deg)
    A = s * np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    return np.hstack([A, (np.asarray(c, float) - A @ np.asarray(c, float) + [tx, ty])[:, None]])


def _warp(m0, M, shape, fill=0):
    """m0 carried by M (2 x 3), sampled at `shape` (nearest); what comes from outside m0 is `fill`."""
    h, w = shape
    Ai = np.linalg.inv(np.vstack([M, [0, 0, 1]]))
    ys, xs = np.mgrid[0:h, 0:w]
    xi = np.rint(Ai[0, 0] * xs + Ai[0, 1] * ys + Ai[0, 2]).astype(int)
    yi = np.rint(Ai[1, 0] * xs + Ai[1, 1] * ys + Ai[1, 2]).astype(int)
    ok = (xi >= 0) & (xi < m0.shape[1]) & (yi >= 0) & (yi < m0.shape[0])
    out = np.full(shape, fill, m0.dtype)
    out[ok] = m0[yi[ok], xi[ok]]
    return out


def _smooth(P, found, k=FIT_SMOOTH):
    """Each of the move's four numbers over time: a centred median over k[0] frames, then a mean over k[1], over the frames where the roof
    was found (the others take their nearest found neighbour's). Frame 0, the drawn frame, stays the identity."""
    n = len(P)
    idx = np.flatnonzero(found)
    if not len(idx):
        return P
    near = idx[np.abs(np.arange(n)[:, None] - idx[None, :]).argmin(1)]
    Q = P[near]
    for w, fn in ((k[0], np.median), (k[1], np.mean)):
        h = w // 2
        Q = np.stack([fn(Q[f - r:f + r + 1], axis=0) for f in range(n) for r in (min(h, f, n - 1 - f),)])   # centred at the ends too
    Q[0] = 0
    return Q


def fit_path(get, n, alive=None, hide=None):
    """A followed roof's own move -> (paths (n, 2, 3) at the work size, fit_iou (n,)): per frame the similarity (scale, turn, shift about the
    drawn mask's centre) that carries its mask on frame 0 onto its mask in that frame, fitted at a quarter of the size by a coordinate
    search (steps .04, 2 degrees, 8 px down to .005, .25 degrees, 1 px), each frame starting from the one before, then smoothed over time
    (_smooth: arc's roof, cut by both sides of the frame, had its size and its shift trade against each other from frame to frame).
    The overlap is counted only where something is known: inside the frame, on what came from inside frame 0, and away from `hide(f)`
    (people and the In front things standing before the roof, on this frame and on frame 0), so a person in front of it does not pull
    the fit. fit_iou is that overlap for the smoothed move; NaN on a frame where the mask is empty (lost, or out of the picture), which
    keeps its neighbour's move. For carrying Dry and the Drips edge when the camera's own path failed."""
    alive = alive or (lambda: None)
    m0 = np.asarray(get(0), bool)
    paths = np.zeros((n, 2, 3))
    ious = np.full(n, np.nan)
    ys, xs = np.nonzero(m0)
    if not len(xs):
        paths[:] = [[1, 0, 0], [0, 1, 0]]
        return paths, ious
    c = np.array([xs.mean(), ys.mean()])
    lab0 = _down(m0).astype(np.uint8)          # 1 the roof, 0 not, 2 not known
    if hide is not None:
        lab0[_down(np.asarray(hide(0), bool))] = 2
    cq = c / FIT_Q

    def score(q, df, hq):
        w = _warp(lab0, _sim((q[0], q[1], q[2] / FIT_Q, q[3] / FIT_Q), cq), df.shape, 2)
        ok = w != 2
        if hq is not None:
            ok &= ~hq
        a, b = (w == 1) & ok, df & ok
        u = np.count_nonzero(a | b)
        return np.count_nonzero(a & b) / u if u else 0.0

    P = np.zeros((n, 4))
    found = np.zeros(n, bool)
    found[0] = True
    seen = [None] * n
    p = np.zeros(4)
    for f in range(1, n):
        alive()
        df = _down(np.asarray(get(f), bool))
        if not df.any():
            P[f] = p
            continue
        hq = _down(np.asarray(hide(f), bool)) if hide is not None else None
        seen[f] = (df, hq)
        found[f] = True
        best = score(p, df, hq)
        for step in ((.04, 2.0, 8.0, 8.0), (.02, 1.0, 4.0, 4.0), (.01, .5, 2.0, 2.0), (.005, .25, 1.0, 1.0)):
            moved = True
            while moved:
                moved = False
                for j in range(4):
                    for sgn in (1, -1):
                        q = p.copy()
                        q[j] += sgn * step[j]
                        v = score(q, df, hq)
                        if v > best + 1e-9:
                            best, p, moved = v, q, True
        P[f] = p
    P = _smooth(P, found)
    for f in range(n):
        paths[f] = _sim(P[f], c)
        if f == 0:
            ious[f] = 1.0
        elif seen[f] is not None:
            ious[f] = score(P[f], *seen[f])
    return paths, ious


def in_front(shapes, res, get, tw, th):
    """What stands before a roof on frame f, for its fit: every person's mask whatever its verdict, and the In front things believed, on
    the frames they were not lost. -> hide(f)."""
    people = [s["id"] for s in shapes if is_person(s)]
    things = [s["id"] for s in shapes if s["kind"] == "front" and not is_person(s) and res[s["id"]][3]]

    def hide(f):
        m = np.zeros((th, tw), bool)
        for sid in people:
            m |= np.asarray(get(sid, f), bool)
        for sid in things:
            if not res[sid][2][f]:
                m |= np.asarray(get(sid, f), bool)
        return m
    return hide


def roof_fits(shapes, res, get, n, tw, th, alive=None):
    """The own move of every Roof the check believed, with its lost frames left empty -> (fit (S, n, 2, 3), fit_iou (S, n)), NaN for every
    other shape. `res` is judge()'s."""
    fit, fit_iou = np.full((len(shapes), n, 2, 3), np.nan, np.float32), np.full((len(shapes), n), np.nan, np.float32)
    hide = in_front(shapes, res, get, tw, th)
    empty = np.zeros((th, tw), bool)
    for i, s in enumerate(shapes):
        sid, r = s["id"], res[s["id"]]
        if s["kind"] != "roof" or not r[3]:
            continue
        fit[i], fit_iou[i] = fit_path(lambda f, sid=sid, lo=r[2]: empty if lo[f] else get(sid, f), n, alive, hide)
    return fit, fit_iou


# ---------------------------------------------------------------- depth: pure helpers
def depth_post(d):
    """Raw relative disparity (N, th, tw), larger = nearer -> (near float16 (N, Hq, Wq) in 0..1, (lo, hi), jitter (N,)).
    A quarter grid by a 4 x 4 box mean; normalized over the whole take (2nd to 98th per cent, so the sky comes out near 0); then
    smoothed per cell over time: the 1-4-6-4-1 mean where it agrees with the 3-frame median, the median where something crosses."""
    d = np.asarray(d, np.float32)
    n, th, tw = d.shape
    hq, wq = (th + 3) // 4, (tw + 3) // 4
    p = np.pad(d, ((0, 0), (0, hq * 4 - th), (0, wq * 4 - tw)), mode="edge")
    q = p.reshape(n, hq, 4, wq, 4).mean((2, 4))
    lo, hi = float(np.percentile(q, 2)), float(np.percentile(q, 98))
    v = np.clip((q - lo) / max(hi - lo, 1e-6), 0, 1)
    P = np.concatenate([v[:1], v[:1], v, v[-1:], v[-1:]])
    m3 = np.median(np.stack([P[1:n + 1], P[2:n + 2], P[3:n + 3]]), axis=0)
    g5 = (P[0:n] + 4 * P[1:n + 1] + 6 * P[2:n + 2] + 4 * P[3:n + 3] + P[4:n + 4]) / 16
    out = np.where(np.abs(g5 - m3) < .06, g5, m3)
    jitter = np.zeros(n, np.float32)
    if n > 1:
        jitter[1:] = np.median(np.abs(np.diff(out, axis=0)).reshape(n - 1, -1), axis=1)
    return out.astype(np.float16), (lo, hi), jitter


# ---------------------------------------------------------------- the fine outlines: pieces of a mask (pure)
def _pieces(m):
    """The pieces of a mask joined by their sides, from its row runs -> (start, end, piece, size). A run's start and end are flat places in
    a grid one column wider than the mask; `piece` is the number of its piece's first run, and size[that] the piece's pixels. Runs that
    touch in neighbouring rows are joined by hooking each piece to its lowest neighbour, all at once: a 544 x 952 frame of noise takes
    about 15 ms, thin stripes 36 ms, a person 1 ms (measured)."""
    h, w = m.shape
    g = np.zeros((h, w + 1), np.int8)
    g[:, :w] = m
    d = np.diff(g.ravel(), prepend=np.int8(0))
    start, end = np.flatnonzero(d > 0), np.flatnonzero(d < 0)
    lo, hi = np.searchsorted(end, start - (w + 1), "right"), np.searchsorted(start, end - (w + 1), "left")   # the runs it touches above
    k = np.maximum(hi - lo, 0)
    a = np.repeat(np.arange(len(start)), k)
    b = np.arange(len(a)) + np.repeat(lo - (np.cumsum(k) - k), k)
    piece = np.arange(len(start))
    while len(a):
        a, b = piece[a], piece[b]
        apart = a != b
        a, b = a[apart], b[apart]
        np.minimum.at(piece, np.maximum(a, b), np.minimum(a, b))
        while not np.array_equal(up := piece[piece], piece):
            piece = up
    return start, end, piece, np.bincount(piece, end - start, len(start)).astype(int)


def _paint(shape, start, end):
    """The mask these runs make."""
    h, w = shape
    d = np.zeros(h * (w + 1), np.int8)
    d[start], d[end] = 1, -1
    return d.cumsum(dtype=np.int8).reshape(h, w + 1)[:, :w] > 0


def _kept(m, keep):
    """The mask left when only the runs keep(piece, size) says yes to stay."""
    start, end, piece, size = _pieces(m)
    k = keep(piece, size) if len(start) else np.zeros(0, bool)
    return _paint(m.shape, start[k], end[k])


def largest_piece(m):
    """-> (pixels, mask) of the largest connected piece."""
    out = _kept(np.asarray(m, bool), lambda piece, size: piece == size.argmax())
    return int(out.sum()), out


def main_piece(m):
    """The largest piece, and any other at least PART_MIN of it: an arm a pillar cuts off stays, a speck elsewhere goes."""
    return _kept(np.asarray(m, bool), lambda piece, size: size[piece] >= PART_MIN * size.max())


def filled(m):
    """A mask with its enclosed holes filled: everything but what can be reached from outside it."""
    return ~_kept(np.pad(~m, 1, constant_values=True), lambda piece, size: piece == piece[0])[1:-1, 1:-1]


def _span(m, pad):
    """The window round a mask's pixels, `pad` wider, as two slices, or None when it is empty."""
    ys, xs = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
    if not len(ys):
        return None
    return slice(max(0, int(ys[0]) - pad), int(ys[-1]) + pad + 1), slice(max(0, int(xs[0]) - pad), int(xs[-1]) + pad + 1)


# ---------------------------------------------------------------- the fine outlines: which shapes, their crops and prompts (pure)
class Coarse:
    """The followed shapes' outlines, as the masks file keeps them. `shapes` are this job's own: the Camera tick may have changed since the
    file was made, so who is a person is read from them."""

    def __init__(self, shapes, bits, area, lost, use, prompt, W, H, sha=""):
        self.shapes, self.bits, self.area, self.sha = list(shapes), bits, np.asarray(area), sha
        self.lost, self.use, self.prompt = np.asarray(lost, bool), np.asarray(use, bool), [str(p) for p in prompt]
        self.row = {s["id"]: i for i, s in enumerate(self.shapes)}
        self.n, self.W, self.H = bits.shape[1], int(W), int(H)
        self.tw, self.th = work_size(W, H)
        self.q = self.tw / WORK_W

    def get(self, sid, f, w=None):
        """A shape's outline in frame f at the work size, or only the part of it in the window `w`."""
        b = self.bits[self.row[sid], f]
        if w is None:
            return np.unpackbits(b, axis=-1, count=self.tw).astype(bool)
        return np.unpackbits(b[w[0]], axis=-1, count=self.tw)[:, w[1]].astype(bool)


def load_coarse(job, shapes, given):
    """The masks the fine outlines start from -> Coarse. `given` is {path, sha256}. The bytes that are read are the ones that are hashed,
    and the file must be this take's, this map's, of this size, with these shapes in this order."""
    W, H, N = int(job["width"]), int(job["height"]), int(job["frames"])
    tw, th = work_size(W, H)
    S = len(shapes)
    try:
        with open(given["path"], "rb") as f:
            h = hashlib.sha256()
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
            if h.hexdigest() != given["sha256"]:
                raise ValueError("another file")
            f.seek(0)
            with np.load(f, allow_pickle=False) as z:
                d = {k: z[k] for k in ("v", "what", "source_sha", "map_key", "size", "work", "frames", "ids", "kinds", "bits", "area", "lost", "use", "prompt")}
        ok = (int(d["v"]) == VISION_V and str(d["what"]) == "masks" and str(d["source_sha"]) == str(job["source_sha"])
              and str(d["map_key"]) == str(job.get("map_key") or "") and d["size"].tolist() == [W, H] and d["work"].tolist() == [tw, th] and int(d["frames"]) == N
              and d["ids"].tolist() == [s["id"] for s in shapes] and d["kinds"].tolist() == [s["kind"] for s in shapes]
              and d["bits"].shape == (S, N, th, (tw + 7) // 8) and d["area"].shape == d["lost"].shape == (S, N) and d["use"].shape == d["prompt"].shape == (S,))
    except Exception:
        ok = False
    if not ok or not S:
        raise Refused(NOT_FOLLOWED)
    return Coarse(shapes, d["bits"], d["area"], d["lost"], d["use"], d["prompt"], W, H, given["sha256"])


def crop_path(needs, side, W, H):
    """The top-left corner of a side x side crop for every frame, in whole px -> int32 (N, 2). `needs` (N, 4) is what each frame's crop must
    hold: x0, y0, x1, y1, the last two just past the end. Across, and then down: it stands still when one place fits every frame; else it
    follows the middle of the need, averaged over CROP_SMOOTH frames, as far as each frame's need and the frame's edges let it."""
    needs = np.asarray(needs, int)
    n, out = len(needs), np.zeros((len(needs), 2), np.int32)
    for k, size in ((0, W), (1, H)):
        a, b = needs[:, k], needs[:, k + 2]
        lo, hi = np.maximum(0, b - side), np.minimum(size - side, a)
        if (lo > hi).any():
            raise ValueError("the crop is smaller than what it must hold")
        if lo.max() <= hi.min():
            out[:, k] = min(max(int(round((a.min() + b.max() - side) / 2)), lo.max()), hi.min())
            continue
        mid = (a + b - side) / 2
        r = [min(CROP_SMOOTH // 2, f, n - 1 - f) for f in range(n)]   # centred at the ends too
        out[:, k] = np.clip(np.rint([mid[f - r[f]:f + r[f] + 1].mean() for f in range(n)]), lo, hi)
    return out


def fine_crop(s, a, masks, drawn=True):
    """One shape's crop for the whole take -> (side, corners (N, 2)), or None when it would be larger than CROP_MOST. The side covers the
    largest need (the shape's main pieces, and on its own frame the drawn shape too) with the margin round it. Half of that margin is kept
    on every frame; the other half lets the crop move smoothly. `drawn` False leaves the drawn shape out: that only says whether it is
    what makes the crop too large, and nothing is cut out with it."""
    W, H, kx, ky = masks.W, masks.H, masks.W / masks.tw, masks.H / masks.th
    raw = np.zeros((masks.n, 4))
    for f in range(masks.n):
        x0, y0, x1, y1 = bbox(main_piece(masks.get(s["id"], f)))
        raw[f] = x0 * kx, y0 * ky, (x1 + 1) * kx, (y1 + 1) * ky
    if drawn:
        pts = np.asarray(s["points"], float)
        raw[a] = np.r_[np.minimum(raw[a, :2], pts.min(0)), np.maximum(raw[a, 2:], pts.max(0) + 1)]
    raw = np.clip(np.c_[np.floor(raw[:, :2]), np.ceil(raw[:, 2:])], 0, [W, H, W, H])
    margin = max(CROP_MARGIN * float((raw[:, 2:] - raw[:, :2]).max()), CROP_MARGIN_PX * W / 768)
    grown = lambda m: np.clip(raw + [-m, -m, m, m], 0, [W, H, W, H]).astype(int)   # noqa: E731
    full = grown(math.ceil(margin))
    side = max(math.ceil(CROP_LEAST * min(W, H)), int((full[:, 2:] - full[:, :2]).max()))
    return (side, crop_path(grown(int(margin / 2)), side, W, H)) if side <= CROP_MOST * min(W, H) else None


def fine_prompts(s, a, side, corner, masks):
    """What SAM is asked, at FINE_SIZE -> {"a": {"points", "box"}, "b": {...}}, or None when either has no point to give. Neither has a
    negative point: they lost up to 287 px of Latha. A, the one used, is points inside the followed outline's main pieces and its box;
    B, only to check A against, is points inside the drawn shape and its box BOX_GROW wider on every side."""
    x, y = (int(v) for v in corner)
    m = Image.fromarray(main_piece(masks.get(s["id"], a)).astype(np.uint8) * 255).resize((masks.W, masks.H), Image.BILINEAR)
    m = np.where(np.asarray(m)[y:y + side, x:x + side] > 127, 255, 0).astype(np.uint8)
    got = np.asarray(Image.fromarray(m).resize((FINE_SIZE, FINE_SIZE), Image.BILINEAR)) > 127
    drawn = raster([(px - x, py - y) for px, py in s["points"]], side, FINE_SIZE, FINE_SIZE)
    out = {}
    for key, mask, g in (("a", got, 0.0), ("b", drawn, BOX_GROW)):
        pts, b = refine_points(mask), bbox(mask)
        if not pts or b is None:
            return None
        gx, gy = g * (b[2] - b[0]), g * (b[3] - b[1])
        out[key] = {"points": [[round(px, 2), round(py, 2)] for px, py in pts],
                    "box": [round(min(max(v, 0.0), FINE_SIZE - 1.0), 2) for v in (b[0] - gx, b[1] - gy, b[2] + gx, b[3] + gy)]}
    return out


def cut_row(s, why="", final=True, **more):
    """What is kept about one person-like shape: cut out or not, and why not. What was not measured is null. `frames` says where each
    measure was worst, `prompts` what SAM was asked."""
    row = {"label": s.get("label") or s["id"], "kind": s["kind"], "cut": not why, "final": bool(final), "why": why}
    row.update(dict.fromkeys(("look", "side", "agree", "drawn", "miss", "extra", "soft", "soft_piece", "iou", "ratio", "edge", "frames", "prompts")))
    return dict(row, **more)


def cut_candidates(shapes, masks, alive=None):
    """Which shapes get a fine outline, before any model is loaded -> (todo, results). A Moving thing, or something in front without the
    Camera tick: Moving first, then the largest on average, then as the map lists them, the first MAX_CUT that can be. It must be there,
    followed and large enough on every frame, by the rules for a person (a Camera tick taken off since the masks were made must not let
    a solid thing's verdict, which allows hidden frames, pass). `results` says why every other one is not cut out, and "draw it closer"
    only where that can help: a shape that is too small stays too small, while one started from the owner's own polygon (SAM's outline
    did not match it), or with a crop too large only because of what he drew, can be drawn closer."""
    alive = alive or (lambda: None)
    row = {s["id"]: i for i, s in enumerate(shapes)}
    order = sorted((s for s in shapes if is_person(s)), key=lambda s: (s["kind"] != "moving", -float(masks.area[masks.row[s["id"]]].mean()), row[s["id"]]))
    todo, results = [], {}
    for s in order:
        alive()
        sid, i = s["id"], masks.row[s["id"]]
        a = int(s.get("at_f", 0)) if s["kind"] == "moving" else 0

        def get(f, sid=sid):
            alive()
            return masks.get(sid, f)

        _, _, lost, use, _ = _flicker_today(get, masks.n, a, True, masks.tw, masks.th, None)
        gone = int((lost | masks.lost[i] | (masks.area[i] == 0)).sum())
        crop = None
        if gone:
            why = f"it is hidden, lost or out of the picture in {gone} frame{'' if gone == 1 else 's'}"
        elif not use or not masks.use[i]:
            why = NOT_STEADY
        elif masks.area[i].min() < CUT_MIN_PX:
            why = TOO_SMALL
        elif masks.prompt[i] != "refine":
            why = UNCLEAR
        else:
            crop = fine_crop(s, a, masks)
            why = "" if crop else UNCLEAR if fine_crop(s, a, masks, drawn=False) else TOO_BIG
        prompts = fine_prompts(s, a, crop[0], crop[1][a], masks) if crop else None
        if crop and not prompts:
            why = UNCLEAR
        if not why and len(todo) == MAX_CUT:
            why = TOO_MANY
        if why:
            results[sid] = cut_row(s, why, side=crop[0] if crop else None)
        else:
            todo.append({"shape": s, "a": a, "side": crop[0], "box": crop[1], "prompts": prompts})
    return todo, results


# ---------------------------------------------------------------- the fine outlines: following (pure)
def fine_sequence(n, a):
    """The frames SAM is shown for a take of n frames prompted on frame a, in order. Frame a comes twice: the outline on a prompted picture
    has a grid pattern in it, so the first copy is only for the prompt and the second gives frame a's outline."""
    return list(range(a)) + [a] + list(range(a, n))


def frame_of(i, a):
    """The take's frame whose outline picture i of that sequence gives, or None for the prompt's own copy."""
    return i if i < a else None if i == a else i - 1


def fine_follow(propagate, n, a, store):
    """Follows one shape from its prompt on picture a, on to the end and then back to the start, and gives store(f, got) every frame of the
    take once: going on, frames a and later; going back, the frames before a. propagate(start, reverse) yields (picture, got)."""
    seen = set()
    for reverse in (False, True)[:2 if a else 1]:
        for i, got in propagate(a, reverse):
            f = frame_of(int(i), a)
            if f is None or (f < a) != reverse:
                continue
            if f in seen or f >= n:
                raise RuntimeError(f"Frame {f} of the finer outline came twice, or is not in the take.")
            seen.add(f)
            store(f, got)
    if len(seen) != n:
        raise RuntimeError("The finer outline did not come back for every frame.")


def agreement(a, b):
    """The overlap (IoU) of the two prompts' outlines on the same picture; nothing found by either agrees with nothing. Too little of it
    means SAM does not know which thing is meant: Unsure."""
    u = int((a | b).sum())
    got = int((a & b).sum()) / u if u else 0.0
    if got < PROMPT_AGREE:
        raise Unsure(got)
    return got


# ---------------------------------------------------------------- the fine outlines: the judge (pure)
def put_back(al, x, y, W, H, tw, th):
    """One crop's alpha at its place in the frame, as a mask at the work size: the area average, half or more. Only the part of the frame
    the crop covers is worked out."""
    side, kx, ky = al.shape[0], W / tw, H / th
    X0, Y0 = int(x / kx), int(y / ky)
    X1, Y1 = min(tw, math.ceil((x + side) / kx)), min(th, math.ceil((y + side) / ky))
    cx, cy = int(X0 * kx), int(Y0 * ky)
    big = np.zeros((min(H, math.ceil(Y1 * ky)) - cy, min(W, math.ceil(X1 * kx)) - cx), np.uint8)
    big[y - cy:y - cy + side, x - cx:x - cx + side] = al
    area = (X0 * kx - cx, Y0 * ky - cy, min(X1 * kx - cx, big.shape[1]), min(Y1 * ky - cy, big.shape[0]))
    out = np.zeros((th, tw), bool)
    out[Y0:Y1, X0:X1] = np.asarray(Image.fromarray(big).resize((X1 - X0, Y1 - Y0), Image.BOX, box=area)) >= 128
    return out


def see_through(al):
    """What of a crop's outline is under .95 although it lies at least SOFT_IN px inside the outline with its holes filled -> (its share of
    the outline, the px of its largest piece): a half-clear nose and mouth is little of a whole figure."""
    w = _span(al > 127, SOFT_IN + 1)
    if w is None:
        return 0.0, 0
    al = al[w]
    m = al > 127
    bad = erode(filled(m), SOFT_IN) & (al < SOFT_ALPHA)
    return float(bad.sum() / m.sum()), largest_piece(bad)[0]


def at_crop_edge(al, x, y, W, H):
    """The most alpha on the crop's edges that are not the frame's own."""
    side = al.shape[0]
    return max([int(e.max()) for e, inside in ((al[:, 0], x > 0), (al[0], y > 0), (al[:, -1], x + side < W), (al[-1], y + side < H)) if inside] or [0])


def seam(a, b, q):
    """The seam between two cut-out shapes' outlines at the work size (`q`: the take's share of WORK_W): what is near both, inside the
    figure the two make once the gap between them is shut. ads/rain.py makes such a seam solid for somewhat wider gaps and nearer the
    figure's edge; only what it surely closes is counted here, however the two sizes round: past the picture's edge is open, as there,
    and in a take half as wide or narrower nothing is."""
    near, shut, inside = max(1, int(round(SEAM_NEAR * q))), int(round(SEAM_SHUT * q)), max(1, int(round(SEAM_IN * q)))
    both, p = grow(a, near) & grow(b, near), shut + inside
    return both & erode(erode(grow(np.pad(a | b, p), shut), shut), inside)[p:-p, p:-p] if both.any() else both


def dry_sizes(points, W, H, tw, th):
    """The least and the most work px an outline of this drawn shape may have for the rain to keep it dry: PERSON_KEPT of the drawn area,
    which is measured at the take's own size as ads/rain.py does."""
    drawn = int(raster(points, W, W, H).sum()) * tw * th / (W * H)
    return PERSON_KEPT[0] * drawn, PERSON_KEPT[1] * drawn


def fine_judge(t, alpha, masks, alive=None, cut=None, **more):
    """One shape's fine outline against what else is known, on every frame -> its row (cut_row). A failure on any frame refuses the shape
    for the whole take, so its drawing never changes halfway. The followed (coarse) outline is one witness, made by the same model on the
    same take: agreeing with it does not show that the outline is right. `look` is the frame worth looking at even when all of this
    passes: where the largest piece is missing, or else where the two outlines differ most. `cut` is {id: (alpha, t)} of the other shapes
    taken as cut out as well.
    A piece is not missing where the rain will keep it dry all the same:
      - another person-like shape that is not cut out: inside its outline as it is, where the rain believes that one (followed well, not
        lost in this frame, and of a believable size, dry_sizes). Latha beside the lamp: 81 and 70 px without this, 25 and 12 with it;
      - one that is cut out: inside its finer outline and the seam the rain closes between the two. Nothing keeps its first outline dry;
      - within 2 px of a believed solid thing's edge, where two followed outlines never quite meet (Latha beside a pillar, as S03 was
        first drawn: 250 px without this, 98 with it). Only the edge, not all of it: the floor Latha sits on was followed with 1,500 px
        of her legs in it, and a rubbed-out foot would have passed.
    The drawn shape is the only check on a part that both outlines miss, so no other shape takes anything away from it: the Pond behind
    Latha was drawn over three quarters of her, and her whole head could be missing under it."""
    alive, cut = alive or (lambda: None), cut or {}
    s, a, side, M = t["shape"], t["a"], t["side"], masks
    sid, W, H, tw, th, q2 = s["id"], M.W, M.H, M.tw, M.th, M.q ** 2
    px = lambda r: max(1, int(round(r * M.q)))   # noqa: E731
    believed = lambda o, f: bool(M.use[M.row[o]] and not M.lost[M.row[o], f])   # noqa: E731
    others = [o for o in M.shapes if o["id"] != sid and o["id"] not in cut]
    size = {o["id"]: dry_sizes(o["points"], W, H, tw, th) for o in others if is_person(o)}
    solid = [o["id"] for o in others if o["kind"] in ("front", "roof") and o["id"] not in size]
    worst, fails = {}, {}

    def note(what, f, value, by, bad):
        if what not in worst or by > worst[what][0]:
            worst[what] = (by, f, value)
        if bad and (what not in fails or by > fails[what][0]):
            fails[what] = (by, f)

    def left(bad, w, f, fine):
        """The largest piece of `bad`, what the outline `fine` leaves out (both in the window w), that the rain will not keep dry."""
        for al, u in cut.values() if bad.any() else ():
            theirs = put_back(al[f], *(int(v) for v in u["box"][f]), W, H, tw, th)[w]
            if theirs.any():
                bad = bad & ~theirs & ~seam(fine, theirs, M.q)
        v = _span(bad, px(2))
        if v is None:
            return 0
        bad = bad[v]
        at = tuple(slice(o.start + p.start, min(o.start + p.stop, o.stop)) for o, p in zip(w, v))
        for o, (least, most) in size.items():
            if believed(o, f) and least <= M.area[M.row[o], f] <= most:
                bad = bad & ~M.get(o, f, at)
        for o in solid:
            if believed(o, f):
                m = M.get(o, f, at)
                bad = bad & ~(grow(m, px(2)) & ~erode(m, px(2)))
        return largest_piece(bad)[0]

    share = None
    for f in range(M.n):
        alive()
        al, (x, y) = alpha[f], (int(v) for v in t["box"][f])
        fine, co = put_back(al, x, y, W, H, tw, th), M.get(sid, f)
        if f == a:
            share = largest_piece(erode(raster(s["points"], W, tw, th), px(2)) & ~grow(fine, px(2)))[0] / max(1, int(fine.sum()))
        w = _span(fine | co, 12)   # past every distance measured here
        if w is None:
            note("match", f, 0.0, 9e9, True)
            continue
        w = slice(w[0].start, min(w[0].stop, th)), slice(w[1].start, min(w[1].stop, tw))
        fine, co = fine[w], co[w]
        area = int(co.sum())
        limit = min(MISS_PX * q2, max(MISS_LEAST * q2, MISS_SHARE * area))
        miss = left(erode(co, px(1)) & ~grow(fine, px(1)), w, f, fine)
        extra = largest_piece(fine & ~grow(co, px(3)))[0]
        iou, ratio = tol_iou(fine, co, px(2)), int(fine.sum()) / max(1, area)
        (soft, piece), edge = see_through(al), at_crop_edge(al, x, y, W, H)
        note("miss", f, miss, miss, miss > limit)
        note("extra", f, extra, extra, extra > limit)
        off = abs(math.log(max(ratio, 1e-6)))
        note("iou", f, iou, 1 - iou, False)
        note("ratio", f, ratio, off, False)
        note("match", f, iou, (1 - iou) + off, iou < FINE_IOU or not FINE_RATIO[0] <= ratio <= FINE_RATIO[1])
        note("soft", f, soft, soft, soft > SOFT_MAX)
        note("soft_piece", f, piece, piece, piece > SOFT_PIECE * (W / 768) ** 2)
        note("edge", f, edge, edge, edge > EDGE_ALPHA)
    said = {"miss": "left a part out", "extra": "spread onto something beside it", "match": "did not match the first one", "soft": "was see-through",
            "soft_piece": "was see-through", "edge": "reached the edge of its enlarged picture"}
    why = next((f"its finer outline {words} at frame {fails[k][1]}" for k, words in said.items() if k in fails), LEFT_OUT if share > DRAWN_MAX else "")
    val = lambda k, d: round(worst[k][2], d) if k in worst else None   # noqa: E731
    frames = {k: v[1] for k, v in worst.items() if k != "match"}
    frames["drawn"] = a
    look = worst["miss"][1] if val("miss", 0) else worst["iou"][1] if "iou" in worst else a
    return cut_row(s, why, look=look, side=side, drawn=round(share, 4), miss=val("miss", 0), extra=val("extra", 0), soft=val("soft", 5),
                   soft_piece=val("soft_piece", 0), iou=val("iou", 3), ratio=val("ratio", 3), edge=val("edge", 0), frames=frames, **more)


def fine_limits():
    """Every limit a shape was held to, for its record."""
    return {"most_shapes": MAX_CUT, "least_px": CUT_MIN_PX, "crop_least": round(CROP_LEAST, 4), "crop_most": round(CROP_MOST, 4), "agree": PROMPT_AGREE,
            "miss_px": MISS_PX, "miss_least_px": MISS_LEAST, "miss_share": MISS_SHARE, "iou": FINE_IOU, "ratio": list(FINE_RATIO), "soft": SOFT_MAX,
            "soft_alpha": SOFT_ALPHA, "soft_inside_px": SOFT_IN, "soft_piece_px": SOFT_PIECE, "edge_alpha": EDGE_ALPHA, "drawn": DRAWN_MAX,
            "person_kept": list(PERSON_KEPT)}


def free_ram():
    """Free memory in bytes, or None when it cannot be read (then nothing is started on it)."""
    try:
        if os.name == "nt":
            class Status(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "avail", "tp", "ap", "tv", "av", "ax")]
            st = Status()
            st.len = ctypes.sizeof(Status)
            return int(st.avail) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)) else None
        with open("/proc/meminfo", encoding="ascii") as f:
            return next((int(line.split()[1]) * 1024 for line in f if line.startswith("MemAvailable:")), None)
    except Exception:
        return None


def fine_room(job, side, held, free):
    """Is there memory for one more shape -> "" or why not: SAM keeps n + 1 pictures of it, the step its outline and one frame with its
    crop, the outlines made so far (`held` bytes), and the job's reserve stays free. Memory that cannot be read counts as none."""
    n = int(job["frames"])
    if free is None:
        return "the Studio could not read how much memory was free"
    need = (n + 1) * float(job["frame_ram"]) + n * side * side + 3 * (int(job["width"]) * int(job["height"]) + FINE_SIZE ** 2) + held + float(job["min_ram"])
    return "" if free >= need else f"only {free / GB:.1f} GB of memory was free"


# ---------------------------------------------------------------- files
def _tmp_names(final, pid=None):
    base = final[:-4] if final.endswith(".npz") else final
    pid = os.getpid() if pid is None else pid
    return base, f"{base}.{pid}.tmp.npz", f"{base}.{pid}.tmp.json"


def write_part(final, arrays, side):
    """npz then its sidecar json, each under a temporary name, then both put in place (the npz first): a reader that sees the json sees
    a whole npz."""
    base, tn, tj = _tmp_names(final)
    os.makedirs(os.path.dirname(os.path.abspath(final)), exist_ok=True)
    placed = False
    try:
        np.savez_compressed(tn, **arrays)
        side = dict(side, file_sha256=sha256_file(tn))
        with open(tj, "w", encoding="utf-8") as f:
            json.dump(side, f)
        os.replace(tn, final)
        placed = True
        os.replace(tj, base + ".json")
    except BaseException:
        # nothing half-made stays: no part file, and no result without its sidecar (nor the sidecar of the result it replaced)
        for p in (tn, tj) + ((final, base + ".json") if placed else ()):
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass
        raise
    return side


def _clean(job):
    for final in (job.get("out") or {}).values():
        if not final:
            continue
        _, tn, tj = _tmp_names(final)
        for p in (tn, tj):
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass


def _rm_tree(d):
    if d and os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)


def extract(job, poll):
    """The take's frames at the work size as JPEGs named 00000.jpg on (the naming SAM 2 reads), in the step's own temporary folder."""
    tw, th = job["work"]
    tmp = job["tmp"]
    os.makedirs(tmp, exist_ok=True)
    p = subprocess.Popen([job["ffmpeg"], "-v", "error", "-y", "-i", job["source"], "-vf", f"scale={tw}:{th}:flags=area", "-fps_mode", "passthrough", "-q:v", "2",
                          "-start_number", "0", os.path.join(tmp, "%05d.jpg")], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    while p.poll() is None:
        if poll():
            p.kill()
            p.wait()
            raise Stop()
        time.sleep(.05)
    files = sorted(x for x in os.listdir(tmp) if x.endswith(".jpg"))
    if p.returncode != 0 or len(files) != int(job["frames"]) or (files and files[0] != "00000.jpg"):
        raise RuntimeError("The take's frames could not all be read.")
    return [os.path.join(tmp, x) for x in files]


def take_frames(job):
    """The take's frames as RGB arrays at its own size, one at a time, read by the very command ads/rain.py's frames() uses, so the crops are
    cut from the pixels that are laid back later. One frame fewer or more than the job says, or half of one, is refused."""
    W, H, n = int(job["width"]), int(job["height"]), int(job["frames"])
    size, lost = W * H * 3, "the take's frames could not all be read"
    p = subprocess.Popen([job["ffmpeg"], "-v", "error", "-i", job["source"], "-vf", f"scale=flags={SWS},format=rgb24", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        for _ in range(n):
            b = p.stdout.read(size)
            if len(b) != size:
                raise Refused(lost)
            yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
        if p.stdout.read(1) or p.wait() != 0:
            raise Refused(lost)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def fine_frames(job, todo, beat):
    """Every shape's crops, enlarged to FINE_SIZE, in a folder of its own and in the order SAM reads them, from one reading of the take."""
    n = int(job["frames"])
    for k, t in enumerate(todo):
        t["dir"] = os.path.join(job["tmp"], f"fine{k}")
        os.makedirs(t["dir"], exist_ok=True)
    for f, rgb in enumerate(take_frames(job)):
        beat()
        for t in todo:
            (x, y), side = t["box"][f], t["side"]
            at = [os.path.join(t["dir"], f"{i:05d}.jpg") for i in ((f, f + 1) if f == t["a"] else (f + (f > t["a"]),))]   # fine_sequence's order
            Image.fromarray(rgb[y:y + side, x:x + side]).resize((FINE_SIZE, FINE_SIZE), Image.LANCZOS).save(at[0], quality=96)
            for copy in at[1:]:
                shutil.copyfile(at[0], copy)
    for t in todo:
        if len(os.listdir(t["dir"])) != n + 1:
            raise Refused("the enlarged pictures could not all be written")


# ---------------------------------------------------------------- the models
FINE_CASES = ("ok", "one_refused", "all_refused", "unavailable", "slow")


class StandIn:
    """No model and no torch, for the tests and the dev server, and only when CS_VISION_STANDIN=1. Each shape's mask is its polygon moved
    `drift` px a frame; the depth is a gradient, far at the top; a fine outline is the polygon too, at the crop's own size, 1 px wider and
    with a soft edge, so it does not look like the first one. job["standin"] can say: fail ("masks" | "depth" | "fine"), sleep (s a frame),
    cuda, free_gb, total_gb, ram_gb (null: cannot be read), jump_at (every mask turned upside down from that frame: what the outlines do
    at a cut), and fine (FINE_CASES): one_refused loses the lower half of the first outline in one frame, all_refused cannot tell any
    edge, unavailable runs out of graphics memory, slow takes .25 s a frame. The dev server says which with CS_VISION_STANDIN_CASE."""
    name = "standin"

    def __init__(self, job):
        self.o, self.job = job.get("standin") or {}, job
        case = self.o.get("fine") or (os.environ.get("CS_VISION_STANDIN_CASE") if os.environ.get("CS_VISION_STANDIN") == "1" else None)
        self.case, self.fines = case if case in FINE_CASES else "ok", 0
        if self.o.get("noise"):
            print("a library's own line, as Video Depth Anything prints one")  # it must never reach the server's JSON lines

    def gpu(self):
        return bool(self.o.get("cuda", True)), float(self.o.get("free_gb", 12.0)), float(self.o.get("total_gb", 16.0))

    def ram(self):
        gb = self.o.get("ram_gb", 64)
        return None if gb is None else float(gb) * GB

    def warmup(self):
        pass

    def check(self, part, home):
        return {"file": "stand-in", "sha256": STANDIN_SHA, "code": "stand-in"}

    def cap(self, free_gb, total_gb, margin_gb):
        pass

    def peak_gb(self):
        return 0.0

    def is_oom(self, e):
        return isinstance(e, MemoryError)

    def release(self):
        pass

    def _maybe(self, part):
        if self.o.get("fail") == part:
            raise RuntimeError(f"the stand-in {part} failed on purpose")

    def masks(self, shapes, rasters, frames_dir, n, dev, store, tick):
        self._maybe("masks")
        drift, jump = float(self.o.get("drift", 0)), self.o.get("jump_at")
        for f in range(n):
            tick(f + 1, n)
            if self.o.get("sleep"):
                time.sleep(float(self.o["sleep"]))
            for i, s in enumerate(shapes):
                m = np.roll(rasters[i], int(round(drift * (f - int(s.get("at_f", 0))))), axis=1)
                store(i, f, np.flipud(m) if jump is not None and f >= int(jump) else m)   # jump_at: another shot from that frame
        return [s.get("prompt") or "mask" for s in shapes]

    def depth(self, jpgs, dev, tick):
        self._maybe("depth")
        out = []
        for f, p in enumerate(jpgs):
            tick(f + 1, len(jpgs))
            if self.o.get("sleep"):
                time.sleep(float(self.o["sleep"]))
            with Image.open(p) as im:
                w, h = im.size
            out.append(np.repeat((5.7 + 2.1 * np.linspace(0, 1, h, dtype=np.float32))[:, None], w, axis=1))
        return np.stack(out)


    def fine(self, t, n, dev, store, beat):
        self._maybe("fine")
        self.fines += 1
        if self.case == "unavailable":
            raise MemoryError()
        if self.case == "all_refused":
            raise Unsure(.5)
        drift, k = float(self.o.get("drift", 0)), self.job["width"] / self.job["work"][0]
        points, a, seq = np.asarray(t["shape"]["points"], float), t["a"], fine_sequence(n, t["a"])

        def propagate(start, reverse):
            for i in range(start, -1, -1) if reverse else range(start, n + 1):
                beat()
                time.sleep(.25 if self.case == "slow" else float(self.o.get("sleep") or 0))
                f = seq[i]
                im = Image.new("L", (t["side"], t["side"]))
                q = points + [round(drift * (f - a)) * k, 0] - t["box"][f]
                ImageDraw.Draw(im).polygon([tuple(v) for v in q], fill=255)
                if self.case == "one_refused" and self.fines == 1 and f == n // 2:
                    im.paste(0, (0, int(q[:, 1].mean()), t["side"], t["side"]))
                yield i, np.asarray(im.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.5)))

        fine_follow(propagate, n, a, store)
        return 1.0


class Real:
    """SAM 2.1 small and Video Depth Anything Small, from the vision folder's own checkouts. torch is imported here and nowhere else."""
    name = "real"

    def __init__(self, job):
        self.home = job["home"]
        self.torch = None

    def _t(self):
        if self.torch is None:
            import torch
            self.torch = torch
        return self.torch

    def gpu(self):
        torch = self._t()
        if not torch.cuda.is_available():
            return False, 0.0, 0.0
        free, total = torch.cuda.mem_get_info()
        return True, free / GB, total / GB

    def ram(self):
        return free_ram()

    def warmup(self):
        """CUDA, cuBLAS and cuDNN load here, before any work, so no library is loaded while the step is busy."""
        torch = self._t()
        a = torch.ones((64, 64), device="cuda", dtype=torch.bfloat16)
        (a @ a).sum().item()
        x = torch.nn.functional.conv2d(torch.ones(1, 3, 16, 16, device="cuda"), torch.ones(4, 3, 3, 3, device="cuda"))
        x.sum().item()
        torch.cuda.synchronize()

    def check(self, part, home):
        check_code(home)
        if PARTS[part]["sha"] == SAM_SHA:
            words = NOT_SAM_FINE if part == "fine" else NOT_SAM
            return dict(check_sam_checkpoint(os.path.join(home, "weights", SAM_FILE), words), config=SAM_CONFIG, code=SAM_CODE)
        return dict(check_depth_checkpoint(os.path.join(home, "weights", VDA_FILE)), code=VDA_CODE, input_size=VDA_INPUT)

    def cap(self, free_gb, total_gb, margin_gb):
        """Never past what is free: on Windows the driver would spill into shared memory and crawl instead of failing."""
        torch = self._t()
        torch.cuda.set_per_process_memory_fraction(max(.05, min(1.0, (free_gb - margin_gb) / max(total_gb, 1e-6))))
        torch.cuda.reset_peak_memory_stats()

    def peak_gb(self):
        torch = self._t()
        return round(torch.cuda.max_memory_allocated() / GB, 2) if torch.cuda.is_available() else 0.0

    def is_oom(self, e):
        torch = self._t()
        return isinstance(e, getattr(torch.cuda, "OutOfMemoryError", ())) or "out of memory" in str(e).lower()

    def release(self):
        gc.collect()
        if self.torch is not None and self.torch.cuda.is_available():
            self.torch.cuda.empty_cache()

    def masks(self, shapes, rasters, frames_dir, n, dev, store, tick):
        import contextlib
        torch = self._t()
        from sam2.build_sam import build_sam2_video_predictor
        warnings.filterwarnings("ignore", message=".*post-processing step.*")
        pred = build_sam2_video_predictor(SAM_CONFIG, os.path.join(self.home, "weights", SAM_FILE), device=dev)
        prompts = ["mask"] * len(shapes)
        groups = {}
        for i, s in enumerate(shapes):
            groups.setdefault(int(s.get("at_f", 0)) if s["kind"] == "moving" else 0, []).append(i)
        total = sum(n - at + (at + 1 if at else 0) for at in groups)
        done = [0]
        keep = max(int(pred.max_obj_ptrs_in_encoder), int(pred.num_maskmem)) + 1
        auto = torch.autocast("cuda", dtype=torch.bfloat16) if dev == "cuda" else contextlib.nullcontext()
        try:
            with torch.inference_mode(), auto:
                st = pred.init_state(frames_dir, offload_video_to_cpu=True, offload_state_to_cpu=True, async_loading_frames=False)
                for g, at in enumerate(sorted(groups)):
                    if g:
                        pred.reset_state(st)
                    idxs = groups[at]
                    for oid, i in enumerate(idxs, 1):
                        poly = rasters[i]
                        if shapes[i].get("prompt") == "refine":
                            pts, box = refine_points(poly), bbox(poly)
                            if pts and box:
                                _, ids, logits = pred.add_new_points_or_box(st, at, oid, points=np.asarray(pts, np.float32), labels=np.ones(len(pts), np.int32),
                                                                            box=np.asarray(box, np.float32))
                                got = (logits[list(ids).index(oid), 0] > 0).cpu().numpy()
                                if agrees(got, poly, is_person(shapes[i])):
                                    prompts[i] = "refine"
                                    continue
                        pred.add_new_mask(st, at, oid, torch.from_numpy(poly))  # replaces this frame's points (add_new_mask pops them)
                    for reverse in ([False, True] if at else [False]):
                        for f, ids, logits in pred.propagate_in_video(st, start_frame_idx=at, reverse=reverse):
                            m = (logits[:, 0] > 0).cpu().numpy()
                            for k, oid in enumerate(ids):
                                store(idxs[int(oid) - 1], int(f), m[k])
                            self._trim(st, int(f), reverse, keep)
                            done[0] += 1
                            tick(done[0], total)
        finally:
            del pred
            self.release()
        return prompts

    @staticmethod
    def _trim(st, f, reverse, keep):
        """Memory SAM no longer reads: it looks back num_maskmem - 1 frames and max_obj_ptrs_in_encoder - 1 pointer frames, with .get()."""
        for od in (st.get("output_dict_per_obj") or {}).values():
            nc = od.get("non_cond_frame_outputs") if isinstance(od, dict) else None
            if not isinstance(nc, dict):
                return
            for t in [t for t in nc if (t > f + keep if reverse else t < f - keep)]:
                del nc[t]

    def fine(self, t, n, dev, store, beat):
        """One shape's soft outline, every frame given to store(f, uint8 side x side) once -> how well its two prompts agree. Prompt B is
        followed only as far as the prompt frame's second copy, and that picture's outline by prompt A must agree with it (Unsure
        otherwise, before the rest is followed). SAM's state lives only in this call."""
        import contextlib
        torch = self._t()
        from sam2.build_sam import build_sam2_video_predictor
        warnings.filterwarnings("ignore", message=".*post-processing step.*")
        a, side, agree = t["a"], t["side"], None
        pred = build_sam2_video_predictor(SAM_CONFIG, os.path.join(self.home, "weights", SAM_FILE), device=dev)
        st = None
        auto = torch.autocast("cuda", dtype=torch.bfloat16) if dev == "cuda" else contextlib.nullcontext()

        def ask(p):
            pts = np.asarray(p["points"], np.float32)
            pred.add_new_points_or_box(st, a, 1, points=pts, labels=np.ones(len(pts), np.int32), box=np.asarray(p["box"], np.float32))

        def propagate(start, reverse):
            nonlocal agree
            for i, _, logits in pred.propagate_in_video(st, start_frame_idx=start, reverse=reverse):
                beat()
                if i == a + 1 and not reverse:
                    agree = agreement((logits[0, 0] > 0).cpu().numpy(), other)
                yield int(i), logits
                self._trim(st, int(i), reverse, keep)

        def keep_alpha(f, logits):
            p = torch.nn.functional.interpolate(torch.sigmoid(logits[:, 0:1].float() * 2), size=(side, side), mode="area")
            store(f, (p[0, 0] * 255).round().byte().cpu().numpy())

        try:
            keep = max(int(pred.max_obj_ptrs_in_encoder), int(pred.num_maskmem)) + 1
            with torch.inference_mode(), auto:
                st = pred.init_state(t["dir"], offload_video_to_cpu=True, offload_state_to_cpu=True, async_loading_frames=False)
                beat()
                ask(t["prompts"]["b"])
                for i, _, logits in pred.propagate_in_video(st, start_frame_idx=a, max_frame_num_to_track=1):
                    beat()
                    other = (logits[0, 0] > 0).cpu().numpy()   # the last one is picture a + 1, the prompt frame's second copy
                pred.reset_state(st)
                ask(t["prompts"]["a"])
                fine_follow(propagate, n, a, keep_alpha)
        finally:
            pred = st = logits = None   # the caller lets go of the error first, then of the memory
        return agree

    def depth(self, jpgs, dev, tick):
        torch = self._t()
        src = os.path.join(self.home, "src", "Video-Depth-Anything")
        if src not in sys.path:
            sys.path.insert(0, src)  # its own top-level 'utils' package
        from video_depth_anything.video_depth import VideoDepthAnything
        ck = os.path.join(self.home, "weights", VDA_FILE)
        check_depth_checkpoint(ck)
        m = VideoDepthAnything(**VDA_CONFIG)
        m.load_state_dict(torch.load(ck, map_location="cpu", weights_only=True), strict=True)  # a Base or Large state dict fails on shapes
        if sum(p.numel() for p in m.parameters()) >= VDA_MAX_PARAMS:
            raise Refused(ONLY_SMALL)
        m = m.to(dev).eval()
        frames = []
        for i, p in enumerate(jpgs):
            with Image.open(p) as im:
                frames.append(np.asarray(im.convert("RGB")))
            tick(i + 1, len(jpgs) * 2)
        try:
            d, _ = m.infer_video_depth(np.stack(frames), 24, input_size=VDA_INPUT, device=dev, fp32=(dev == "cpu"))  # one call: it cannot stop midway
        finally:
            del m
            self.release()
        tick(len(jpgs) * 2, len(jpgs) * 2)
        return np.asarray(d, np.float32)


# ---------------------------------------------------------------- the step
def _masks(job, ad, shapes, dev, tick, model):
    W, H, N = int(job["width"]), int(job["height"]), int(job["frames"])
    tw, th = job["work"]
    rasters = [raster(s["points"], W, tw, th) for s in shapes]
    S, nb = len(shapes), (tw + 7) // 8
    bits = np.zeros((S, N, th, nb), np.uint8)

    def store(i, f, m):
        bits[i, f] = np.packbits(np.asarray(m, bool), axis=-1)

    t0 = time.time()
    prompts = ad.masks(shapes, rasters, job["tmp"], N, dev, store, tick)
    peak = ad.peak_gb() if dev == "cuda" else 0.0
    area, iou, lost = np.zeros((S, N), np.int32), np.ones((S, N), np.float32), np.zeros((S, N), bool)
    use, check = np.zeros(S, bool), {}
    row = {s["id"]: i for i, s in enumerate(shapes)}
    get = lambda i, f: np.unpackbits(bits[i, f], axis=-1, count=tw).astype(bool)   # noqa: E731
    beat = [0.0]

    def alive():
        """The judging runs on the processor for some seconds a take: a stop is still heard (tick polls stdin)."""
        if time.time() - beat[0] > .25:
            beat[0] = time.time()
            tick(N, N)

    scale, res = judge(shapes, lambda sid, f: get(row[sid], f), N, tw, th, alive)
    for i, s in enumerate(shapes):
        a, io, lo, u, why, info = res[s["id"]]
        area[i], iou[i], lost[i], use[i] = a, io, lo, u
        check[s["id"]] = {"kind": s["kind"], "prompt": prompts[i], "min_iou": round(float(io.min()), 3), "low": int(info["low"]), "lost": int(lo.sum()),
                          "hidden": int(info["hidden"]), "back": int(info["back"]), "use": bool(u), "why": why}
    # a believed roof's own move, for carrying Dry and the Drips edge when the camera's path failed
    fit, fit_iou = roof_fits(shapes, res, lambda sid, f: get(row[sid], f), N, tw, th, alive)
    arrays = {"v": np.int32(VISION_V), "what": np.array("masks"), "source_sha": np.array(str(job["source_sha"])), "map_key": np.array(str(job.get("map_key") or "")),
              "size": np.array([W, H], np.int32), "work": np.array([tw, th], np.int32), "frames": np.int32(N),
              "ids": np.array([s["id"] for s in shapes], dtype="<U24"), "kinds": np.array([s["kind"] for s in shapes], dtype="<U8"),
              "prompt": np.array(prompts, dtype="<U6"), "at": np.array([int(s.get("at_f", 0)) if s["kind"] == "moving" else 0 for s in shapes], np.int32),
              "bits": bits, "area": area, "iou": iou, "lost": lost, "use": use, "fit": fit, "fit_iou": fit_iou, "model": np.array(json.dumps(model)), "device": np.array(dev)}
    side = {"v": VISION_V, "what": "masks", "source_sha": job["source_sha"], "map_key": job.get("map_key") or "", "device": dev, "seconds": round(time.time() - t0, 1),
            "peak_vram_gb": peak, "model": model, "check": {"shapes": check, "take_scale_end": round(float(scale[-1]), 3), "cut_at": take_cut(res)}, "carried": job.get("carried") or []}
    return dict(write_part(job["out"]["masks"], arrays, side), file=job["out"]["masks"])


def _depth(job, ad, jpgs, dev, tick, model):
    W, H, N = int(job["width"]), int(job["height"]), int(job["frames"])
    tw, th = job["work"]
    t0 = time.time()
    raw = ad.depth(jpgs, dev, tick)
    if raw.shape != (N, th, tw):
        raise RuntimeError("The depth came back at another size.")
    near, (lo, hi), jitter = depth_post(raw)
    arrays = {"v": np.int32(VISION_V), "what": np.array("depth"), "source_sha": np.array(str(job["source_sha"])), "size": np.array([W, H], np.int32),
              "work": np.array([tw, th], np.int32), "frames": np.int32(N), "grid": np.array([near.shape[2], near.shape[1]], np.int32), "near": near,
              "range": np.array([lo, hi], np.float32), "jitter": jitter, "input_size": np.int32(VDA_INPUT), "model": np.array(json.dumps(model)), "device": np.array(dev)}
    side = {"v": VISION_V, "what": "depth", "source_sha": job["source_sha"], "device": dev, "seconds": round(time.time() - t0, 1),
            "peak_vram_gb": ad.peak_gb() if dev == "cuda" else 0.0, "model": model, "check": {"jitter_p95": round(float(np.percentile(jitter, 95)), 4)}}
    return dict(write_part(job["out"]["depth"], arrays, side), file=job["out"]["depth"])


def _wrong(part, e):
    return f"{PARTS[part]['failed']} ({type(e).__name__}: {' '.join(str(e).split())[:120]})"


def _fine(job, ad, shapes, given, card, tick, models, until):
    """The fine outlines: one crop, SAM state, alpha and verdict a shape, one shape at a time, each judged as if it alone were cut out. The
    ones that pass are then judged together (settle). What was made before something went wrong is kept; the shape it went wrong on and
    the rest are marked as not made (`final` false), and none is tried again here. The file is written in every case, also when nothing
    is cut out; only a stop leaves none. card() -> (device, why, the card's part of why, free GB, total GB), read again before every
    shape; `until`: the time.monotonic() by which the file must be saved."""
    t0, n = time.time(), int(job["frames"])
    if not given:
        raise Refused(NOT_FOLLOWED)
    tick(0, n)
    masks = load_coarse(job, shapes, given)
    todo, res = cut_candidates(shapes, masks, lambda: tick(0, n))
    model = models[PARTS["fine"]["model"]] = ad.check("fine", job["home"])
    dev, stop, peak, longest, judging, kept = "none", "", 0.0, 0.0, 0.0, {}
    # the crops; then for each shape: loaded, prompt B, followed, judged; then all of them judged together, at least once
    steps = [n] + [2 * n + 4 + bool(t["a"]) for t in todo] + [n * len(todo) * (len(todo) > 1)]
    done, save = [0, 0], [0.0]

    def beat():
        done[0] = min(done[0] + 1, done[1])
        tick(done[0], sum(steps))
        if time.monotonic() + save[0] > until:
            raise Late()

    def step(k, side):
        """Starts step k: where its progress begins and ends, and the time to keep back for judging this shape with the kept ones (settle:
        at most one judging fewer each round) and for writing what there will be to write."""
        done[:] = sum(steps[:k]), sum(steps[:k + 1])
        together = len(kept) + 1 if kept and side else 0
        save[0] = SAVE_S + (sum(x.nbytes for x, _ in kept.values()) + n * side * side) / SAVE_RATE + judging * together * (together + 1) / 2

    def settle():
        """Judges the kept shapes again, each with the others cut out: one that passed because of another's first outline may not now. Those
        that fail are refused together, whatever their order (two who excused each other both go), and drawn the old way. That changes
        what the rest can count on, so they are judged again, until a round refuses none. Nothing is ever added: it ends."""
        going = len(kept) > 1
        while going:
            rows = {sid: fine_judge(t, al, masks, beat, {o: v for o, v in kept.items() if o != sid}, prompts=res[sid]["prompts"], agree=res[sid]["agree"])
                    for sid, (al, t) in kept.items()}
            going = [sid for sid, r in rows.items() if not r["cut"]]
            res.update({sid: rows[sid] for sid in going or rows})   # a pass counts only in the round that refuses none
            for sid in going:
                del kept[sid]

    def failed(e):
        return NO_TIME if isinstance(e, Late) else str(e) if isinstance(e, Refused) else NO_VRAM if dev == "cuda" and ad.is_oom(e) else _wrong("fine", e)

    if todo:
        on, why, short, free, _ = card()
        say(note="device", part="fine", on=on, free_gb=round(free, 2), why=why)
        if on != "cuda":
            stop = short
        else:
            step(0, 0)
            try:
                fine_frames(job, todo, beat)
            except (Stop, KeyboardInterrupt):
                raise
            except Exception as e:
                stop = failed(e)
    for k, t in enumerate(todo):
        s, side, alpha = t["shape"], t["side"], None
        more = {"prompts": t["prompts"]}
        step(k + 1, side)
        stop = stop or fine_room(job, side, sum(x.nbytes for x, _ in kept.values()), ad.ram())
        if not stop and time.monotonic() + longest + save[0] > until:
            stop = NO_TIME
        if not stop:
            began = time.monotonic()
            try:
                on, _, short, free, total = card()   # what is free now: another program may have taken it since the last shape
                if on != "cuda":
                    raise Refused(short)
                dev = on
                ad.cap(free, total, float(job.get("vram_margin_gb", 1.5)))
                alpha = np.zeros((n, side, side), np.uint8)
                more["agree"] = round(ad.fine(t, n, dev, alpha.__setitem__, beat), 4)
                made = time.monotonic()
                res[s["id"]] = row = fine_judge(t, alpha, masks, beat, **more)
                judging = max(judging, time.monotonic() - made)
                if row["cut"]:
                    kept[s["id"]] = alpha, t
            except (Stop, KeyboardInterrupt):
                raise
            except Unsure as e:
                res[s["id"]] = cut_row(s, UNCLEAR, side=side, **dict(more, agree=round(e.agree, 4)))
            except Exception as e:
                stop = failed(e)
            finally:
                alpha = None
                peak = max(peak, ad.peak_gb() if dev == "cuda" else 0.0)
                ad.release()
            longest = max(longest, time.monotonic() - began)
        if stop:
            res[s["id"]] = cut_row(s, stop, False, side=side, prompts=t["prompts"])
        _rm_tree(t.get("dir"))
    try:
        step(len(todo) + 1, 0)
        settle()
    except (Stop, KeyboardInterrupt):
        raise
    except Exception as e:
        for sid in list(kept)[1:]:   # the first one's own answer, as if it alone were cut out, still holds
            res[sid] = cut_row(kept[sid][1]["shape"], failed(e), False, side=kept[sid][1]["side"], prompts=res[sid]["prompts"])
            del kept[sid]
    tick(sum(steps), sum(steps))   # the last place a stop is heard: from here the file is written
    ids = [s["id"] for s in shapes if s["id"] in kept]
    W, H = int(job["width"]), int(job["height"])
    same = {"source_sha": str(job["source_sha"]), "fkey": str(job["fkey"]), "masks_sha256": masks.sha}
    arrays = {"v": np.int32(FINE_V), "what": np.array("fine"), **{k: np.array(v) for k, v in same.items()}, "size": np.array([W, H], np.int32),
              "frames": np.int32(n), "ids": np.array(ids, dtype="<U24"), "kinds": np.array([kept[i][1]["shape"]["kind"] for i in ids], dtype="<U8"),
              "side": np.array([kept[i][1]["side"] for i in ids], np.int32), "box": np.array([kept[i][1]["box"] for i in ids], np.int32).reshape(len(ids), n, 2)}
    arrays.update({f"a{k}": kept[i][0] for k, i in enumerate(ids)})
    side = {"v": FINE_V, "what": "fine", **same, "size": [W, H], "frames": n, "device": dev, "seconds": round(time.time() - t0, 1), "peak_vram_gb": peak, "model": model,
            "bytes": sum(int(x.nbytes) for x, _ in kept.values()), "complete": all(r["final"] for r in res.values()),
            "check": {"limits": fine_limits(), "shapes": {s["id"]: res[s["id"]] for s in shapes if s["id"] in res}}}
    return dict(write_part(job["out"]["fine"], arrays, side), file=job["out"]["fine"])


def check_job(job):
    need = ("source", "source_sha", "ffmpeg", "width", "height", "frames", "work", "want", "out", "tmp", "home")
    if not isinstance(job, dict) or any(k not in job for k in need) or int(job.get("v", 0)) != VISION_V:
        raise RuntimeError("The vision job could not be read.")
    if list(job["work"]) != list(work_size(job["width"], job["height"])):
        raise RuntimeError("The vision job's work size is not the engine's.")
    return [s for s in (job.get("shapes") or []) if s.get("kind") in ("front", "moving", "roof", "water", "ground")][:MAX_SHAPES]


def run(job, ad, poll, t0=None):
    t0 = time.monotonic() if t0 is None else t0
    shapes = check_job(job)
    N = int(job["frames"])
    want = job["want"]
    out, skipped, models = {p: None for p in PARTS}, {}, {}
    parts = [p for p in PARTS if want.get(p) and (p != "masks" or shapes)]
    if "fine" in parts and None in [job["out"].get("fine")] + [job.get(k) for k in ("fkey", "deadline_s", "frame_ram", "min_ram")]:
        parts.remove("fine")   # a job from a server that does not know this part yet
        skipped["fine"] = "the finer outlines were not set up"
    if not parts:
        return dict(out, skipped=skipped, models=models)
    if ad.name == "real":
        try:
            check_code(job["home"])
        except Refused as e:
            return dict(out, skipped=dict(skipped, **{p: str(e) for p in parts}), models=models)
    last = [0.0]

    def ticker(stage):
        def tick(done, total):
            if poll():
                raise Stop()
            now = time.time()
            if now - last[0] > .25 or done >= total:
                last[0] = now
                say(stage=stage, done=int(done), total=int(total))
        return tick

    say(stage=parts[0], done=0, total=0)
    jpgs = extract(job, poll) if "masks" in parts or "depth" in parts else []
    gpu = bool(job.get("gpu"))
    margin, budget = float(job.get("vram_margin_gb", 1.5)), float(job.get("cpu_budget_s", 180))
    warm = [False]

    def card(part):
        """Where a part runs, read just before it -> (device, why, the card's part of why, free GB, total GB). CUDA's libraries are loaded on
        the card only when the part will run there: with no room, they would take memory for nothing. A part that needs no model never
        asks, so it never loads torch."""
        cuda, free, total = ad.gpu() if gpu else (False, 0.0, 0.0)
        if ad.name == "real" and not warm[0] and not card_why(part, gpu, cuda, free, margin):
            ad.warmup()
            warm[0] = True
            cuda, free, total = ad.gpu()
        return choose_device(part, gpu, cuda, free, N, margin, budget) + (card_why(part, gpu, cuda, free, margin), free, total)

    for part in parts:
        if poll():
            raise Stop()
        dev = ""
        try:
            if part == "fine":
                say(stage=part, done=0, total=0)
                given = (job.get("in") or {}).get("masks")
                if want.get("masks"):   # made in this job, or not at all: never the ones from before
                    given = out["masks"] and {"path": out["masks"]["file"], "sha256": out["masks"]["file_sha256"]}
                out[part] = _fine(job, ad, shapes, given, lambda: card("fine"), ticker(part), models, t0 + float(job["deadline_s"]))
                continue
            make = {"masks": lambda on: _masks(job, ad, shapes, on, ticker("masks"), model),
                    "depth": lambda on: _depth(job, ad, jpgs, on, ticker("depth"), model)}[part]
            dev, why, _, free, total = card(part)
            say(note="device", part=part, on=dev, free_gb=round(free, 2), why=why)
            if dev == "skip":
                skipped[part] = why
                continue
            say(stage=part, done=0, total=0)
            model = models[PARTS[part]["model"]] = ad.check(part, job["home"])
            if dev == "cuda":
                ad.cap(free, total, margin)
            out[part] = make(dev)
        except (Stop, KeyboardInterrupt):
            raise
        except Refused as e:
            skipped[part] = str(e)
        except Exception as e:
            if dev == "cuda" and ad.is_oom(e):
                ad.release()
                if part == "depth" and est_cpu_depth(N) <= budget:  # not a retry on the card: the processor, once
                    try:
                        out[part] = make("cpu")
                        continue
                    except (Stop, KeyboardInterrupt):
                        raise
                    except Exception as e2:
                        skipped[part] = f"{PARTS[part]['failed']} ({type(e2).__name__})"
                        continue
                skipped[part] = NO_VRAM
            else:
                skipped[part] = _wrong(part, e)
        finally:
            ad.release()
    return dict(out, skipped=skipped, models=models)


def lower_priority():
    try:
        if os.name == "nt":
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # below normal
        else:
            os.nice(5)
    except Exception:
        pass


def main():
    t0 = time.monotonic()   # deadline_s counts from here
    _protocol_out()
    poll = Poll()
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            job = json.load(f)
    except (OSError, ValueError, IndexError):
        say(ok=False, stopped=False, error="The vision job could not be read.")
        return 1
    lower_priority()
    if job.get("adapter") == "standin":
        if os.environ.get("CS_VISION_STANDIN") != "1":
            say(ok=False, stopped=False, error="The stand-in vision step runs only for the tests and the dev server.")
            return 1
        ad = StandIn(job)
    else:
        ad = Real(job)
    code = 0
    try:
        say(ok=True, **run(job, ad, poll, t0))
    except Stop:
        _clean(job)
        say(ok=False, stopped=True, error="Stopped.")
    except BaseException as e:
        _clean(job)
        say(ok=False, stopped=False, error=" ".join(str(e).split())[:300] or type(e).__name__)
        code = 1
    finally:
        _rm_tree(job.get("tmp"))
    return code


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
