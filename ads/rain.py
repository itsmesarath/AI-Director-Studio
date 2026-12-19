"""Rain drawn onto a take, from a map of the surfaces it meets. No model and no GPU: numpy, Pillow and ffmpeg only.

H3 does not reliably draw falling rain (Cedar Halt, 2026-11-22), so the rain is laid on a copy of the take. The owner draws a
map on the take's first frame (plain polygons, each with a kind), the camera's path is measured, and the map follows the
camera, so rain stops at a roof, passes behind a post or a person, and lands only where it can land.

What the Cedar Halt passes taught, and this keeps:
  - one camera path is not enough on a push-in (parallax): each fixed shape gets its own, or the film's when it has too little texture;
  - a roof gets soft, sparse hits, never rings (the hail-like roof);
  - landing points stay a margin away from solid shapes (rings on a post and a leg; false drops along a mask's edge);
  - a moving thing is found per frame by its colours, and when it is not found nothing lands there that frame;
  - every frame's events come from (seed, frame), so a preview of one frame is that frame of the full run.

What Film 2 taught (Tea Estate Hut S01, judged by the owner 2026-11-23 and 24):
  - leaf shake, glitter on leaves, a milky mist, rings on bushes and marks on a dry floor read as fake: none of them is drawn;
  - a streak is as long as the drop travels while the shutter is open (half a frame), takes the colour of the light around it, and
    many crossing streaks never add up to a white spark; the nearer rain may pass in front of everything but a person (his choice);
  - a splash is the end of one falling drop, and it depends on what it meets: standing water throws a clear crown and spreads a
    ring, stone a small crown, damp earth one dull fleck, a leaf a quick flick. Soaked surfaces are a little darker and richer;
  - a drip never comes out of thin air: a roof's drips hang from the roof's edge found in the picture (the owner's shape is only
    where to look), and a leaf's drips from real leaf tips followed through the take, let go only while the tip is there.
What the picture says (study) is read once per map over the whole take and kept, so a preview and the run draw from the same facts.

Phase C (2026-11-26): when the vision step (vision_worker.py: SAM 2.1 small and Video Depth Anything Small, in their own process)
has followed the owner's shapes through the take and read its depth, `Rain(..., vision=Vision)` uses them: a followed mask replaces
the carried polygon, the far rain is hidden behind nearer things, splash size and landing density follow distance instead of the
height in the frame, and wet ground takes a sheen of the sky's colour, with reflections in standing water. A shape the step could
not follow well, or a frame where it lost it, is drawn as before. With no vision result every line drawn is Phase B's to the byte.

Phase C.3 (2026-11-25): a take that cuts or dissolves to another shot (find_cuts) is not given rain past it: the map was drawn on the
first shot. The people check counts only the frames it can vouch for (before a cut, and where the camera's path or a believed mask
holds), and says which frames it could not.

Phase D (2026-12-01): a person on the map whose fine outline (vision_worker.py, the "fine" part) was accepted for the whole take is cut
out: rain is drawn as if they were not there, with what lies behind them filled in (the solids' and surfaces' masks, the depth), and
then the take's own pixels are laid back over it, so they are never rained on and nothing stops short around them. Temple pond, v5: the
pale layer the owner saw around Latha was the keep-out kept for people, with a painted reflection stopping at it. One that is not cut
out is drawn as in Phase C for the whole take. A pond (the owner's word, or its drawn size) keeps the reflections the clip already
shows, with splashes smaller and fainter towards its far bank; a puddle keeps the painted ones. With Cut people out off, or no fine
outline, a map whose Water says Puddle is drawn as Phase C to the byte (tests/fixtures/rain_phase_c.py).

This file imports nothing of the Studio's: rain_worker.py loads it by its path, in a process of its own.
"""
import hashlib
import json
import math
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

RAIN_ENGINE = "2026-12-01"   # which drawing made a rain take: recorded on every one, and the picture study is read again when it changes
KINDS = ("dry", "front", "roof", "ground", "water", "drips", "moving")
KIND_WORDS = {"dry": "Dry", "front": "In front", "roof": "Roof", "ground": "Ground", "water": "Water", "drips": "Drips edge", "moving": "Moving"}
RAIN_KINDS = KINDS   # what rain falls on, stops at or keeps off: the only shapes rain ever sees (rain_view)
# Weather and light (plan 26.8): the same map carries the look's shapes. Rain never sees them, so a rain-only take keeps its bytes and keys
LOOK_KINDS = ("sky", "light")
LOOK_KIND_WORDS = {"sky": "Sky", "light": "Light"}
LIGHT_SOURCES = ("lamp", "fire", "bulb", "window")   # what a Light shape is lit by; left open, look.py takes it as a lamp
SKY_SAYS = ("is", "not")                             # a Sky shape is sky, or marks something far and pale that is not
MATERIALS = ("plants", "earth", "stone")   # what a Ground shape is; left open, it is read from the picture (mostly green: plants)
BODIES = ("pond", "puddle")                 # what a Water shape is; left open, it is read from its drawn size (water_bodies)
MAX_SHAPES, MAX_POINTS = 64, 64
SETTING_RANGE = (0.0, 2.0)
DEFAULTS = {"amount": 1.0, "wind": 1.0, "splashes": 1.0}
# on or off: the nearer rain passes in front of everything but a person (the owner's choice); people are cut out when that can be done
SWITCHES = {"in_front": True, "cutout": True}
SWITCH_WORDS = {"in_front": "Rain passes in front", "cutout": "Cut people out"}
SEED_MAX = 2 ** 32 - 1
LIFE = 26          # frames an event can still be on screen: a preview simulates this many frames back
WORK_W = 544       # the camera is measured at this width
SWS = "lanczos+accurate_rnd+full_chroma_int"  # plain conversion moved the picture's brightness by a whole level (measured)
RAIN_LUMA = 214.0  # how bright lit rain gets before the colour of the light around it is applied
MARGIN = 9         # px at 544 wide: how far a landing stays from anything solid
# count, speed, blur, alpha, lean: far to near. Bigger, nearer drops lean less. Stage 2's tuning (the strength the owner judged in stage 3d):
# sharper and brighter than the first engine's, which read too faint once a streak was only half the drop's travel
LAYERS = ((1500, 26, .8, .19, 1.0), (700, 43, .6, .31, .92), (120, 74, 1.25, .3, .82))
SHUTTER = .5       # a streak is the drop's travel while the shutter is open: half a frame
K = 1.6            # the strength the Cedar Halt passes settled on: Amount 1
CAMERA_V = 2       # a camera path measured by an older version of this file is measured again
KEY_EVERY = 8      # frames a set of points is followed from one key frame, so errors do not add up frame by frame
MIN_POINTS, MIN_SPREAD = 40, .07   # what a way of measuring the camera needs: enough points, not on one thin line
MATCH_LOST, MATCH_END = .3, .35    # below these a frame, or the whole path, does not lie on the picture
DROP_MAX = .45     # a hanging drop: never the near-white dot of the first passes
RIPPLE_FLAT = .32  # how flat a ripple on water looks from a standing camera
SPLASH_MAX = .55   # the brightest a splash's droplet may get
DRIP_REACH = 170   # px at 544 wide: how far a roof's drip falls when the map shows nothing under it
GRAVITY = 1.07     # px per frame per frame at 544 wide: how a drip and a leaf's drop speed up
DRIP_SWELL, SWELL = 7, 18   # frames a drop swells on a roof's edge, and on a leaf tip, before it lets go
IMPACTS = 15       # near drops landing on plants per frame at Amount 1, Splashes 1
LAND_EVERY = {"earth": 5200, "stone": 2600, "water": 270}   # px of that surface per landing drop per frame at Amount 1
WET = {"plants": .115, "earth": .15, "stone": .12}            # how much darker a soaked surface gets
BACK = 18          # frames a landing is still drawn (a ring on water lasts longest)
EAVE_MIN = 8.0     # levels of red over blue: a rise in warmth fainter than this in the search band is not trusted, and the drawn edge is kept
EAVE_ABOVE, EAVE_BELOW = 42, 9   # px at 544 wide: how far above and below a Drips shape's lower edge the roof's edge is looked for
TIP_MAX, TIP_GAP, TIP_FROM = 46, 18, .7      # leaf tips: how many, how far apart (px at 544), and only in the nearest 30 per cent of the frame
TIP_FOUND, TIP_KEEP = .62, .85               # a tip is found in a frame above this match, and used when it is found in this share of the take
STEADY_FRAMES = 35  # frames whose median is the steady picture the study reads
APART = .01        # of the height: two ways of measuring further apart than this at the end are said
PATCH_OFF = 14     # grey levels: a point whose patch differs by more than this in its new place was not followed
PREFER_MARKED = .02  # what the owner marked is used unless it lines up clearly worse
# ---- Phase C: masks and depth from the vision step (used only when a vision result is given)
VISION_V = 2       # the vision files' version: vision_worker.py writes it, and a file of another version is not read
FIT_MIN = .6       # a followed roof's own move carries Dry and the Drips edge only while it fits its mask this well (arc's roof: .73 at worst)
LAYER_Z = (.30, .55, .80)   # how near each rain layer falls, on the depth's 0 (far) to 1 (nearest): anything nearer hides it
Z_SOFT = .08
DENSITY_EPS, DENSITY_CAP = .25, 6.0   # far ground takes more landings per pixel (a pixel there covers more ground), at most 6 times
SHEEN = {"stone": .9, "earth": .6, "plants": .25}   # how much of the sky a soaked surface shows, by what it is
SHEEN_MAX = .35
R0_WATER = .02     # Schlick's reflectance looking straight down on water
COS_NEAR, COS_FAR = .70, .10   # the nearest ground is seen about 45 degrees down, the far ground at a grazing angle
REFL_DARK, REFL_RIPPLE = .6, 2.0
SKY_NEAR = .04     # depth below this, high in the first frame and outside every shape, is sky
PERSON_SIZE = (.35, 2.6)   # a person's followed mask is believed only from .35 to 2.6 times the area the owner drew
PEOPLE_TOL = 2     # grey levels: a person's pixel that changed by more than this in the finished frame counts as rain on them
# ---- Phase D: people cut out, ponds and puddles (used only with a vision result)
FINE_V = 2         # the fine outlines' file version: vision_worker.py writes it, and a file of another version is not read (1 was judged
                   # by rules that could let a missing head or hand through)
FINE_WORDS = "the finer outlines did not match this take, so nothing was cut out"
POND_SHARE = .05   # of the frame, as drawn: Water shapes left open that touch and add up to this are a pond (Temple pond 9.9 to 11.9 per
                   # cent, or 7.6 and 1.9 in two parts; the known puddles .17 and .29)
POND_GAP = .02     # of the frame's width: Water shapes whose boxes are no further apart than this touch
POND_FADE = .25    # of the frame's height: how far below its drawn top a pond's splashes reach their full size and strength
OPAQUE = 250       # a fine outline's value (0 to 255) from which a pixel is all theirs
SOLID = .98        # how much of a pixel is theirs for the people check to measure it
FAINT = .02        # above this share of a pixel, someone stands there: what lies behind it is filled in
COVER = 3          # px at 544 wide: the first outline and the fine one do not meet exactly: the fill reaches this far past them, and a cut
                   # hand is looked for no further than this from its first one
HAND_REACH = 30    # px at 544 wide: how far from its hand a drop is still meant: a droplet flies 25 px, and 5 for its softness and the outlines
SEAM = 3.5         # px at 544 wide: two cut shapes are joined only where every pixel of the gap between them is this near both outlines
SEAM_EDGE = 1.5    # px at 544 wide: the joined figure's own outer edge, which stays soft
KEPT = 3           # frames whose filled masks and depth are kept

# Cuts and dissolves (2026-11-25), measured on the six Temple pond S01 takes (every one has two shots), Tea Estate S01 t1, the Ferry
# Bench film and 49 one-shot takes, read 64 px wide: every cut and dissolve found at its frame, nothing found in a one-shot take.
CUTS_V = 2         # a take's cuts found by an older version of this finder are looked for again (2: the layout, flashes, the take's ends)
CUT_W = 64         # px: the take is read this wide (about 0.15 s a take, and 0.5 s to look at 192 frames)
CUT_HIST = .20     # a cut: the colours of two neighbouring frames differ this much (8 x 8 x 8 bins; one-shot takes .143 at most, real cuts .345 at least) ...
CUT_JUMP = 6.0     # ... or their grey change is this many times the steps around it (a cut between two shots of one colour; 1.7 against 18.5) ...
CUT_DETAIL = .50   # ... and their fine detail correlates less than this (.069 at most across a real cut; a lightning flash keeps its detail, .99) ...
CUT_LAYOUT = .80   # ... and their coarse layout (9 px boxes) correlates less than this: .621 at most across the seven real cuts, .920 at least
                   # between neighbouring frames of the 52 one-shot takes (2026-11-25). In a place with almost no detail the fine detail is
                   # the noise, and a light that brightens there moved every colour across a bin: the layout does not change
FLASH_MAX = 4      # a cut and a cut back at most this many frames later, to the same picture (layout over CUT_LAYOUT), is a flash, not
FLASH_BLANK = .25  # two cuts, when every frame between is blank (its layout varies less than this of the frame before), or ...
FLASH_JUMP = .30   # ... blown out or blacked out (its mean grey this far from the frame before; lightning three times as bright: .44),
                   # or the same picture still. Two frames of another picture between are two cuts
FADE_STEPS = (4, 6, 8, 12, 16, 24)   # half-widths of the windows a dissolve is looked for in
FADE_BLEND = .45   # a dissolve: the middle frame is a blend of the window's two ends this much better than either end (one-shot .296, t2 .548) ...
FADE_APART = .10   # ... the two ends differ this much (0 to 1; real dissolves .141 at least) ...
FADE_DETAIL = .50  # ... their detail correlates less than this (a light that brightens is a blend of the same picture) ...
FADE_MID = (.25, .75)   # ... and the middle frame is between a quarter and three quarters of the way
FADE_EDGE = .05    # a dissolve begins where the second shot first reaches this much of the blend


def _is_person(s):
    """In front without the Camera tick (a person, a bench), or anything Moving: never rained on."""
    return (s["kind"] == "front" and not s.get("anchor")) or s["kind"] == "moving"


class Stopped(Exception):
    """The run was asked to stop."""


# ---------------------------------------------------------------- the map and the settings
def clean_map(m, width, height):
    """A map as it may be kept, or ValueError in a sentence. Points are in frame-0 pixels of the source take."""
    if not isinstance(m, dict) or not isinstance(m.get("shapes", []), list):
        raise ValueError("The rain map could not be read.")
    shapes, seen = [], set()
    if len(m.get("shapes") or []) > MAX_SHAPES:
        raise ValueError(f"A rain map holds at most {MAX_SHAPES} shapes.")
    for i, s in enumerate(m.get("shapes") or []):
        if not isinstance(s, dict) or s.get("kind") not in KINDS + LOOK_KINDS:
            raise ValueError(f"Shape {i + 1} of the rain map has no kind the Studio knows.")
        pts = s.get("points")
        if not isinstance(pts, list) or not 3 <= len(pts) <= MAX_POINTS:
            raise ValueError(f"Shape {i + 1} of the rain map needs 3 to {MAX_POINTS} points.")
        out = []
        for q in pts:
            if not (isinstance(q, (list, tuple)) and len(q) == 2) or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in q):
                raise ValueError(f"Shape {i + 1} of the rain map has a point that is not a number.")
            if not (-1 <= q[0] <= width + 1 and -1 <= q[1] <= height + 1):
                raise ValueError(f"Shape {i + 1} of the rain map has a point outside the frame.")
            out.append([round(float(min(width, max(0, q[0]))), 1), round(float(min(height, max(0, q[1]))), 1)])
        sid = str(s.get("id") or f"s{i + 1}")[:24]
        if sid in seen:
            sid = f"{sid}_{i + 1}"
        seen.add(sid)
        row = {"id": sid, "kind": s["kind"], "label": " ".join(str(s.get("label") or KIND_WORDS.get(s["kind"]) or LOOK_KIND_WORDS[s["kind"]]).split())[:40], "points": out}
        if s["kind"] in LOOK_KINDS:
            row.update(_look_fields(s, i))
        elif s.get("anchor") is True and s["kind"] != "moving":  # "the camera is measured on this": something solid that does not move
            row["anchor"] = True
        if s["kind"] == "ground" and s.get("material") not in (None, ""):  # older maps have none: it is read from the picture
            if s["material"] not in MATERIALS:
                raise ValueError(f"Shape {i + 1} of the rain map: a ground is plants, earth or stone.")
            row["material"] = s["material"]
        if s["kind"] == "water" and s.get("body") not in (None, ""):  # older maps have none: it is read from its drawn size
            if not isinstance(s["body"], str) or s["body"] not in BODIES:
                raise ValueError(f"Shape {i + 1} of the rain map: water is a pond or a puddle.")
            row["body"] = s["body"]
        if s["kind"] == "moving":
            at = s.get("at_f", 0)
            if isinstance(at, bool) or not isinstance(at, int) or at < 0:
                raise ValueError(f"Shape {i + 1} of the rain map: the frame it is drawn on has to be a whole number.")
            row["at_f"] = at
        shapes.append(row)
    out = {"v": 1, "width": int(width), "height": int(height), "shapes": shapes}
    if m.get("sun") is not None:   # kept only when there: an old map cleans to the same JSON, and so to the same map_sha
        out["sun"] = _sun(m["sun"], width, height)
    return out


def _look_fields(s, i):
    """What a Light or a Sky shape keeps beyond its points, each only when it is set. The camera is never measured on either: a lamp's
    flame flickers, and the sky has nothing in it to follow."""
    if s.get("anchor") is True:
        raise ValueError(f"Shape {i + 1} of the map: the camera is not measured on a Light or a Sky shape.")
    row = {}
    if s["kind"] == "light" and s.get("light") is not None:
        lt = s["light"]
        src = lt.get("source") if isinstance(lt, dict) else lt
        if isinstance(lt, dict) and src in (None, ""):
            return row
        if not isinstance(lt, dict) or not isinstance(src, str) or src not in LIGHT_SOURCES:
            raise ValueError(f"Shape {i + 1} of the map: a light is a lamp, a fire, a bulb or a window.")
        row["light"] = {"source": src}
    if s["kind"] == "sky" and s.get("sky") not in (None, ""):
        if not isinstance(s["sky"], str) or s["sky"] not in SKY_SAYS:
            raise ValueError(f"Shape {i + 1} of the map: a Sky shape is sky or not sky.")
        row["sky"] = s["sky"]
    return row


def _sun(v, width, height):
    """Where the light comes from (the sun or the moon), in frame-0 pixels: it may sit up to one frame outside the picture."""
    if not (isinstance(v, (list, tuple)) and len(v) == 2) or any(isinstance(q, bool) or not isinstance(q, (int, float)) or not math.isfinite(q) for q in v):
        raise ValueError("The light's handle on the map is not a pair of numbers.")
    return [round(float(min(2 * width, max(-width, v[0]))), 1), round(float(min(2 * height, max(-height, v[1]))), 1)]


def rain_view(m):
    """The map as rain sees it: its own kinds only, and no sun. Rain, the camera, the study, the vision step, every cache key and
    provenance.rain.map read this, so the look's shapes never change a rain-only take. A map without them comes back equal to itself."""
    out = {k: v for k, v in m.items() if k != "sun"}
    if isinstance(m.get("shapes"), list):
        out["shapes"] = [s for s in m["shapes"] if not (isinstance(s, dict) and s.get("kind") in LOOK_KINDS)]
    return out


def map_sha(m):
    return hashlib.sha256(json.dumps(m, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def clean_settings(s):
    s = s if isinstance(s, dict) else {}
    out = {}
    for k, d in DEFAULTS.items():
        v = s.get(k, d)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not SETTING_RANGE[0] <= v <= SETTING_RANGE[1]:
            raise ValueError(f"{k.capitalize()} is a number from {SETTING_RANGE[0]:g} to {SETTING_RANGE[1]:g}.")
        out[k] = round(float(v), 2)
    for k, d in SWITCHES.items():  # settings kept before a switch existed take its default
        v = s.get(k, d)
        if not isinstance(v, bool):
            raise ValueError(f"{SWITCH_WORDS[k]} is on or off.")
        out[k] = v
    return out


def _touching(shapes, gap):
    """Shapes put together when their boxes touch or are no more than `gap` px apart, across and down, through another shape too."""
    boxes = [(min(p[0] for p in s["points"]), min(p[1] for p in s["points"]), max(p[0] for p in s["points"]), max(p[1] for p in s["points"])) for s in shapes]
    groups = []
    for i, b in enumerate(boxes):
        beside = [g for g in groups if any(max(b[0] - boxes[j][2], boxes[j][0] - b[2], b[1] - boxes[j][3], boxes[j][1] - b[3]) <= gap for j in g)]
        groups = [g for g in groups if g not in beside] + [sum(beside, []) + [i]]
    return [[shapes[i] for i in g] for g in groups]


def water_bodies(m):
    """Whether each Water shape of a map is a pond or a puddle -> {id: {"is", "by": "owner" | "size", "share"}}. The owner's word wins;
    Water left open is a pond when it and the open Water it touches add up to POND_SHARE of the frame. Only what is drawn counts: a
    followed mask can shrink (S03's pond: 10.95 per cent as drawn, 7.28 as followed). web/ads/rain_logic.js waterBodies is the same rule."""
    frame = float(m["width"] * m["height"])

    def area(s):
        q = s["points"]
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1]))) / 2
    water = [s for s in m["shapes"] if s["kind"] == "water"]
    out = {s["id"]: {"is": s["body"], "by": "owner", "share": area(s) / frame} for s in water if s.get("body")}
    for group in _touching([s for s in water if not s.get("body")], POND_GAP * m["width"]):
        share = sum(area(s) for s in group) / frame
        out.update({s["id"]: {"is": "pond" if share >= POND_SHARE else "puddle", "by": "size", "share": share} for s in group})
    return out


def _poly_mask(w, h, pts):
    im = Image.new("L", (w, h))
    ImageDraw.Draw(im).polygon([tuple(q) for q in pts], fill=255)
    return np.asarray(im) > 0


def carry(M, pts):
    p = np.asarray(pts, np.float64)
    return np.c_[p[:, 0] * M[0, 0] + p[:, 1] * M[0, 1] + M[0, 2], p[:, 0] * M[1, 0] + p[:, 1] * M[1, 1] + M[1, 2]]


# ---------------------------------------------------------------- the camera's path (numpy only)
_R, _LV = 8, 3
_OFF = np.mgrid[-_R:_R + 1, -_R:_R + 1].reshape(2, -1).astype(np.float32)[::-1]


def _down(a):
    return (a[:-1:2, :-1:2] + a[1::2, :-1:2] + a[:-1:2, 1::2] + a[1::2, 1::2]) / 4


def _pyr(a):
    out = [a.astype(np.float32)]
    for _ in range(_LV - 1):
        out.append(_down(out[-1]))
    return out


def _grads(a):
    gx, gy = np.zeros_like(a), np.zeros_like(a)
    gx[:, 1:-1] = (a[:, 2:] - a[:, :-2]) / 2
    gy[1:-1] = (a[2:] - a[:-2]) / 2
    return gx, gy


def _box(a, r):
    c = np.zeros((a.shape[0] + 1, a.shape[1] + 1), np.float64)
    c[1:, 1:] = a.cumsum(0).cumsum(1)
    n = 2 * r + 1
    o = np.zeros_like(a)
    o[r:-r, r:-r] = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return o


def _response(a):
    gx, gy = _grads(a)
    xx, yy, xy = _box(gx * gx, 2), _box(gy * gy, 2), _box(gx * gy, 2)
    e = (xx + yy) / 2 - np.sqrt(((xx - yy) / 2) ** 2 + xy ** 2)
    e[:_R + 2] = e[-_R - 2:] = 0
    e[:, :_R + 2] = e[:, -_R - 2:] = 0
    flat = e.ravel()
    idx = np.flatnonzero(flat > max(float(flat.max()) * .0008, 1e-6))
    return (idx[np.argsort(flat[idx])[::-1]], flat), e.shape


def _corners(found, shape, mask, most, cell=9):
    order, flat = found
    keep = order[mask.ravel()[order]] if len(order) else order
    if not len(keep):
        return np.zeros((0, 2), np.float32)
    keep = keep[flat[keep] > flat[keep[0]] * .01]  # strong for this region: a bright edge elsewhere does not raise the bar here
    ys, xs = np.unravel_index(keep, shape)
    _, first = np.unique((ys // cell) * (shape[1] // cell + 1) + xs // cell, return_index=True)
    first = np.sort(first)[:most]
    return np.c_[xs[first], ys[first]].astype(np.float32)


def _samp(a, x, y):
    x = np.clip(x, 0, a.shape[1] - 1.001)
    y = np.clip(y, 0, a.shape[0] - 1.001)
    i, j = x.astype(np.int32), y.astype(np.int32)
    u, v = x - i, y - j
    return a[j, i] * (1 - u) * (1 - v) + a[j, i + 1] * u * (1 - v) + a[j + 1, i] * (1 - u) * v + a[j + 1, i + 1] * u * v


def _template(Pa, pts):
    """What the key frame's points look like at each level: worked out once, then used for every frame followed from it."""
    out = []
    for lv in range(_LV):
        A = Pa[lv]
        gx, gy = _grads(A)
        p = pts / 2 ** lv
        X, Y = p[:, 0, None] + _OFF[0], p[:, 1, None] + _OFF[1]
        T, Ix, Iy = _samp(A, X, Y), _samp(gx, X, Y), _samp(gy, X, Y)
        a, b, c = (Ix * Ix).sum(1), (Ix * Iy).sum(1), (Iy * Iy).sum(1)
        det = a * c - b * b
        out.append({"X": X, "Y": Y, "T": T, "Ix": Ix, "Iy": Iy, "a": a, "b": b, "c": c, "good": det > 1e-2, "det": np.where(np.abs(det) < 1e-6, 1e-6, det)})
    return out


def _lk(tm, Pb, pts, start=None, iters=7):
    """Where the key frame's points are in frame Pb -> (points, usable). `start`: the shift they had in the frame before."""
    n = len(pts)
    d = (np.zeros((n, 2), np.float32) if start is None else start.astype(np.float32) / 2 ** (_LV - 1))
    good = np.ones(n, bool)
    r = None
    for lv in range(_LV - 1, -1, -1):
        t, B = tm[lv], Pb[lv]
        good &= t["good"]
        for _ in range(iters):
            r = t["T"] - _samp(B, t["X"] + d[:, 0, None], t["Y"] + d[:, 1, None])
            r = r - r.mean(1, keepdims=True)
            e, f = (t["Ix"] * r).sum(1), (t["Iy"] * r).sum(1)
            step = np.c_[(t["c"] * e - t["b"] * f) / t["det"], (t["a"] * f - t["b"] * e) / t["det"]]
            d += np.clip(step, -4, 4)
            if np.abs(step).max() < .02:
                break
        if lv:
            d *= 2
    r = tm[0]["T"] - _samp(Pb[0], tm[0]["X"] + d[:, 0, None], tm[0]["Y"] + d[:, 1, None])
    r = r - r.mean(1, keepdims=True)
    return pts + d, good & (np.abs(r).mean(1) < PATCH_OFF)


def _fit(a, b):
    ma, mb = a.mean(0), b.mean(0)
    u, v = a - ma, b - mb
    k = (u * u).sum() + 1e-9
    p = (u * v).sum() / k
    q = (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() / k
    return np.array([[p, -q, mb[0] - p * ma[0] + q * ma[1]], [q, p, mb[1] - q * ma[0] - p * ma[1]], [0, 0, 1.0]])


def _ransac(a, b, rng, thr=1.0, tries=160, least=12):
    n = len(a)
    if n < least:
        return None
    best, count = None, -1
    for i, j in rng.integers(0, n, (tries, 2)):
        if i == j or np.abs(a[i] - a[j]).sum() < 25:
            continue
        M = _fit(a[[i, j]], b[[i, j]])
        e = np.hypot(M[0, 0] * a[:, 0] + M[0, 1] * a[:, 1] + M[0, 2] - b[:, 0], M[1, 0] * a[:, 0] + M[1, 1] * a[:, 1] + M[1, 2] - b[:, 1])
        c = int((e < thr).sum())
        if c > count:
            count, best = c, e < thr
    if best is None or count < least:
        return None
    M = _fit(a[best], b[best])
    e = np.hypot(M[0, 0] * a[:, 0] + M[0, 1] * a[:, 1] + M[0, 2] - b[:, 0], M[1, 0] * a[:, 0] + M[1, 1] * a[:, 1] + M[1, 2] - b[:, 1])
    return _fit(a[e < thr], b[e < thr])


def _smooth(ms):
    ms = ms.copy()
    k = np.ones(7) / 7
    for a in range(2):
        for b in range(3):
            ms[:, a, b] = np.convolve(np.pad(ms[:, a, b], 3, "edge"), k, "valid")
    return ms


def summary(path):
    """The camera's move by the last frame, in plain numbers."""
    m = np.asarray(path)[-1]
    return {"scale": round(float(np.hypot(m[0, 0], m[1, 0])), 3), "dx": round(float(m[0, 2]), 1), "dy": round(float(m[1, 2]), 1),
            "deg": round(float(np.degrees(np.arctan2(m[1, 0], m[0, 0]))), 2)}


def _grow(m, r):
    """A mask made r pixels wider, by a box."""
    c = np.zeros((m.shape[0] + 1, m.shape[1] + 1), np.int32)
    c[1:, 1:] = m.cumsum(0).cumsum(1)
    h, w = m.shape
    y0, y1 = np.clip(np.arange(h) - r, 0, h), np.clip(np.arange(h) + r + 1, 0, h)
    x0, x1 = np.clip(np.arange(w) - r, 0, w), np.clip(np.arange(w) + r + 1, 0, w)
    return (c[y1][:, x1] - c[y0][:, x1] - c[y1][:, x0] + c[y0][:, x0]) > 0


def _spread_ok(p, w, h):
    """Enough points, spread in both directions: a similarity fitted on a thin line can tilt and scale freely across it."""
    if len(p) < MIN_POINTS:
        return False
    return float(np.sqrt(max(np.linalg.eigvalsh(np.cov((p / [w, h]).T))[0], 0))) >= MIN_SPREAD


def _match(a, b, M, mask=None):
    """How well frame `a`, carried by M, lies on frame `b`: a correlation from -1 to 1 over what both show."""
    h, w = a.shape
    yy, xx = np.mgrid[2:h - 2:2, 2:w - 2:2].astype(np.float32)
    u = M[0, 0] * xx + M[0, 1] * yy + M[0, 2]
    v = M[1, 0] * xx + M[1, 1] * yy + M[1, 2]
    ok = (u >= 1) & (v >= 1) & (u < w - 2) & (v < h - 2)
    if mask is not None:
        ok &= mask[yy.astype(np.int32), xx.astype(np.int32)]
    if ok.sum() < 64:
        return -1.0
    x, y = a[yy[ok].astype(np.int32), xx[ok].astype(np.int32)].astype(np.float32), _samp(b.astype(np.float32), u[ok], v[ok])
    x, y = x - x.mean(), y - y.mean()
    return float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-6))


def camera_refusal(cam):
    """Why a run should not go ahead on this camera path without the owner saying so, in a sentence, or ""."""
    c = (cam or {}).get("check")
    if not isinstance(c, dict):
        return "The camera's path has not been checked."
    if c.get("lost_frames"):
        return c["warnings"][0]
    if c.get("end_match", 1) < MATCH_END:
        return "The first frame does not line up with the last along this camera path, so the map would slide off its surfaces."
    return ""


def path_wrong(cam):
    """Is the camera's path itself wrong (its first and last frames do not line up), rather than missing a few frames? Only then are Dry
    and the Drips edge carried with a followed roof instead (a person crossing near the lens loses frames on a path that is right)."""
    c = (cam or {}).get("check")
    return isinstance(c, dict) and c.get("end_match", 1) < MATCH_END


def _half(M):
    """A path step for the picture at half the size."""
    out = M.copy()
    out[:2, 2] = M[:2, 2] / 2
    return out


def _chain(rel, keys, frame_path, f):
    """A shape's own frame 0 -> frame f so far, from its steps; the frame's own step where the shape had none."""
    out = np.eye(3)
    seq = []
    g = f
    while g > 0:
        seq.append(g)
        g = keys[g]
    for g in reversed(seq):
        B = rel[g] if rel[g] is not None else frame_path[g] @ np.linalg.inv(frame_path[keys[g]])
        out = B @ out
    return out


def track(gray, shapes=(), scale=1.0, should_stop=None, progress=None, seed=1):
    """The camera's path through `gray` (frames, H x W, at the measuring size), and each fixed shape's own.
    `shapes` are map shapes in full-frame pixels; `scale` is measuring width / full width.

    Points are followed from a key frame for up to KEY_EVERY frames, so small errors do not add up frame by frame. The camera is
    measured three ways (on what the owner ticked, on the roof and eave, on the whole frame). A way with too few or too bunched
    points does not count, and the ways are judged by how well frame 0 lies on the middle and the last frame.
    What it cannot follow is reported, never hidden:
    {"path": N x 2 x 3 (frame 0 -> frame f), "surfaces": {id: path}, "fallbacks": [{id, label, why}], "summary": ...,
     "check": {"lost_frames", "lost": [frames], "end_match", "used", "disagree_px", "warnings": [sentences]}}"""
    G = np.asarray(gray)
    N, h, w = G.shape
    rng = np.random.default_rng(seed)
    moving = [np.asarray(s["points"], float) * scale for s in shapes if s["kind"] == "moving" and not s.get("at_f")]
    fronts = [np.asarray(s["points"], float) * scale for s in shapes if s["kind"] == "front" and not s.get("anchor")]
    fixed = [s for s in shapes if s["kind"] != "moving"]
    ways = {}
    ticked = [np.asarray(s["points"], float) * scale for s in fixed if s.get("anchor")]
    edges = [np.asarray(s["points"], float) * scale for s in fixed if s["kind"] in ("roof", "drips")]
    if ticked:
        ways["ticked"] = ticked
    if edges:
        ways["roof"] = edges
    ways["frame"] = None
    if not ticked:  # only to notice that near and far move differently: these two are never used as the camera
        ways["_top"] = [np.array([[0, 0], [w, 0], [w, h * .45], [0, h * .45]], float)]
        ways["_low"] = [np.array([[0, h * .55], [w, h * .55], [w, h], [0, h]], float)]
    own, fallbacks = [], []
    for s in fixed:
        q = np.asarray(s["points"], float) * scale
        area = int(_poly_mask(w, h, q).sum())
        grow = 12 if area < 1600 and s["kind"] in ("roof", "drips") else 0  # a thin eave has few corners of its own: what is right around it moves with it
        if area >= 400 or grow:
            own.append((s, q, grow))
        else:
            fallbacks.append({"id": s["id"], "label": s.get("label") or s["id"], "why": "too small to measure on its own"})

    def way_mask(polys, M):
        if polys is None:
            m = np.ones((h, w), bool)
        else:
            m = np.zeros((h, w), bool)
            for q in polys:
                m |= _poly_mask(w, h, carry(M, q))
        for q in moving + fronts:
            m &= ~_poly_mask(w, h, carry(M, q))
        return m

    paths = {k: [np.eye(3)] for k in ways}       # each way's frame 0 -> frame f
    usable = {k: True for k in ways}
    rel = {s["id"]: [None] for s, _, _ in own}   # each shape: key frame -> frame f, or None when it was not measured
    keys = [0]                                    # the key frame of each frame
    lost = []
    k = 0
    Pk = _pyr(G[0])

    def detect(at):
        order, shape = _response(Pk[0])
        wm = {nm: way_mask(polys, paths[nm][at]) for nm, polys in ways.items()}
        rows = {nm: _corners(order, shape, m, 260) for nm, m in wm.items()}
        if at == 0:
            for nm in ways:
                if nm != "frame" and not _spread_ok(rows[nm], w, h):
                    usable[nm] = False
        masks = []
        for s, q, grow in own:
            m = _poly_mask(w, h, carry(_chain(rel[s["id"]], keys, paths["frame"], at), q))
            masks.append((s["id"], _grow(m, grow) if grow else m))
        every = list(rows.values()) + [_corners(order, shape, m, 50) for _, m in masks]
        p = np.unique(np.vstack(every), axis=0) if any(len(x) for x in every) else np.zeros((0, 2), np.float32)
        ix, iy = np.clip(p[:, 0].astype(np.int32), 0, w - 1), np.clip(p[:, 1].astype(np.int32), 0, h - 1)
        return p, {nm: m[iy, ix] for nm, m in wm.items()}, [(sid, m[iy, ix]) for sid, m in masks], (_template(Pk, p) if len(p) else None)

    p0, inway, masks, tm = detect(0)
    shift = None
    for i in range(1, N):
        if should_stop and should_stop():
            raise Stopped()
        Pb = _pyr(G[i])
        p1, ok = None, None
        if len(p0):
            p1, ok = _lk(tm, Pb, p0, shift)
            shift = p1 - p0
        fits = {nm: _ransac(p0[m & ok], p1[m & ok], rng) if p1 is not None else None for nm, m in inway.items()}
        A = fits.get("frame")
        # a step that fits nothing, or fits but does not lie on the picture, is a frame the camera was not followed through
        good = A is not None and _match(Pk[1], Pb[1], _half(A)) >= MATCH_LOST
        if not good:
            lost.append(i)
        for nm in ways:
            B = fits.get(nm)
            if B is None or not good:
                B = paths[nm][-1] @ np.linalg.inv(paths[nm][k])  # held where it was: the frame is counted as lost
            paths[nm].append(B @ paths[nm][k])
        keys.append(k)
        for sid, m in masks:
            rel[sid].append(_ransac(p0[m & ok], p1[m & ok], rng) if good and p1 is not None else None)
        if not good or i - k >= KEY_EVERY:
            k, Pk = i, Pb
            p0, inway, masks, tm = detect(k)
            shift = None
        if progress and (i % 5 == 0 or i == N - 1):
            progress(i, N - 1)

    # ---- which way of measuring the camera lies best on the picture
    free = ~np.logical_or.reduce([_poly_mask(w, h, q) for q in moving + fronts]) if moving or fronts else None

    def score(pth):
        return min(_match(G[0], G[f], pth[f], free) for f in {N // 2, N - 1}) if N > 1 else 1.0

    scored = {nm: score(paths[nm]) for nm in ways if usable[nm]}
    choose = {nm: v for nm, v in scored.items() if not nm.startswith("_")}
    used = max(choose, key=choose.get)
    if "roof" in choose and choose["roof"] >= choose[used] - PREFER_MARKED:
        used = "roof"
    if "ticked" in choose and choose["ticked"] >= MATCH_END:  # the owner's choice stands whenever it lines up at all
        used = "ticked"
    Mp = np.array(paths[used])
    corners = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1.0]]).T
    apart = max(float(np.hypot(*((np.array(paths[nm])[-1][:2] @ corners) - (Mp[-1][:2] @ corners))).max()) for nm in scored) / scale
    Ms = _smooth(Mp)
    surfaces = {}
    for s, q, grow in own:
        sid = s["id"]
        pth, miss = [np.eye(3)], 0
        for f in range(1, N):
            B = rel[sid][f]
            if B is None:
                miss += 1
                B = Mp[f] @ np.linalg.inv(Mp[keys[f]])
            pth.append(B @ pth[keys[f]])
        pth = _smooth(np.array(pth))
        c = np.r_[q.mean(0), 1.0]
        off = float(np.hypot(*((pth[:, :2] @ c) - (Ms[:, :2] @ c)).T).max())
        if miss > .3 * max(1, N - 1):
            fallbacks.append({"id": sid, "label": s.get("label") or sid, "why": "too little texture to measure on its own"})
        elif off > .08 * h:
            fallbacks.append({"id": sid, "label": s.get("label") or sid, "why": "its measured path ran away from the camera's"})
        else:
            surfaces[sid] = pth
    up = lambda a: np.concatenate([a[:, :2, :2], a[:, :2, 2:] / scale], axis=2)
    full = up(Ms)
    end = round(float(_match(G[0], G[-1], Ms[-1], free)), 3) if N > 1 else 1.0
    warn = []
    if lost:
        warn.append(f"The camera could not be followed through {len(lost)} of {N - 1} frames (first at frame {lost[0]}): a hard cut or a very fast move. The map will not stay on its surfaces there.")
    if N > 1 and end < MATCH_END:
        warn.append("The first frame does not line up with the last along this camera path, so the map may slide off its surfaces.")
    if ticked and "ticked" not in scored:
        warn.append("The shapes ticked Camera give too few points, or lie too nearly on one line, to measure it. Tick something wider too.")
    elif ticked and used != "ticked":
        warn.append("The shapes ticked Camera did not line up as well as the rest of the picture, so they were not used for the camera.")
    if apart > APART * h / scale:
        warn.append(f"Different parts of the picture moved differently, by up to {apart:.0f} pixels at the end. " + ("Check that each shape stays on its surface at the last frame." if ticked else "Tick Camera on something solid that does not move, such as beams or posts, and check the last frame."))
    check = {"lost_frames": len(lost), "lost": lost[:20], "end_match": end, "used": used, "disagree_px": round(apart, 1), "warnings": warn,
             "ways": {nm: dict(summary(up(np.array(paths[nm]))), match=round(scored[nm], 3)) for nm in choose}}
    return {"v": CAMERA_V, "frames": N, "path": full.round(5).tolist(), "surfaces": {nm: up(v).round(5).tolist() for nm, v in surfaces.items()},
            "fallbacks": fallbacks, "summary": summary(full), "check": check}


# ---------------------------------------------------------------- a moving thing, found by its colours
def colour_model(rgb, shape):
    """What a moving shape looks like on the frame it was drawn on (at_f). None when the shape holds too few pixels."""
    h, w = rgb.shape[:2]
    m = _poly_mask(w, h, shape["points"])
    if m.sum() < 40:
        return None
    px = rgb[m].astype(np.float32)
    mean = np.median(px, axis=0)
    spread = np.percentile(np.abs(px - mean), 80, axis=0) + 10
    ys, xs = np.nonzero(m)
    return {"mean": mean, "spread": spread, "area": int(m.sum()), "cx": float(xs.mean()), "cy": float(ys.mean()),
            "w": int(np.ptp(xs)) + 1, "h": int(np.ptp(ys)) + 1}


def _largest(mask):
    """The largest 4-connected blob -> (its size, its boolean mask). Runs per row, joined across rows."""
    parent, size = [], []

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    labels = np.zeros(mask.shape, np.int32)
    prev = []
    for y in range(mask.shape[0]):
        row = np.concatenate(([0], mask[y].astype(np.int8), [0]))
        d = np.flatnonzero(np.diff(row))
        now = []
        for a, b in zip(d[::2], d[1::2]):
            k = len(parent)
            parent.append(k)
            size.append(int(b - a))
            for pa, pb, pk in prev:
                if pa < b and pb > a:
                    r1, r2 = find(pk), find(k)
                    if r1 != r2:
                        parent[r2] = r1
                        size[r1] += size[r2]
            labels[y, a:b] = k + 1
            now.append((a, b, k))
        prev = now
    if not parent:
        return 0, None
    best = max({find(k) for k in range(len(parent))}, key=lambda r: size[r])
    keep = np.array([False] + [find(k) == best for k in range(len(parent))])
    return size[best], keep[labels]


def find_moving(rgb, model, M):
    """Where the moving thing is in this frame -> {left, top, right, bottom, cx, cy, area}, or None when it is not found.
    It is looked for around where the camera alone would have carried it. Not found is the safe answer."""
    if model is None:
        return None
    h, w = rgb.shape[:2]
    c = carry(M, [(model["cx"], model["cy"])])[0]
    rx, ry = max(40, model["w"]) * 1.4, max(40, model["h"]) * 1.4
    x0, x1, y0, y1 = max(0, int(c[0] - rx)), min(w, int(c[0] + rx)), max(0, int(c[1] - ry)), min(h, int(c[1] + ry))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    roi = rgb[y0:y1:2, x0:x1:2].astype(np.float32)
    hit = (np.abs(roi - model["mean"]) <= model["spread"]).all(axis=2)
    if not hit.any():
        return None
    n, blob = _largest(hit)
    area = n * 4
    if not .35 * model["area"] <= area <= 2.6 * model["area"]:
        return None
    ys, xs = np.nonzero(blob)
    return {"left": int(xs.min()) * 2 + x0, "right": int(xs.max()) * 2 + x0, "top": int(ys.min()) * 2 + y0, "bottom": int(ys.max()) * 2 + y0,
            "cx": float(xs.mean()) * 2 + x0, "cy": float(ys.mean()) * 2 + y0, "area": area}


# ---------------------------------------------------------------- what the picture says about the map (read once per map)
def _gray(rgb):
    a = np.asarray(rgb, np.float32)
    return a[..., 0] * .299 + a[..., 1] * .587 + a[..., 2] * .114


def _shift(a, dy, dx):
    """b[y, x] = a[y + dy, x + dx], with zeros where that falls outside."""
    h, w = a.shape[:2]
    b = np.zeros_like(a)
    ys, yd = slice(max(0, dy), h + min(0, dy)), slice(max(0, -dy), h - max(0, dy))
    xs, xd = slice(max(0, dx), w + min(0, dx)), slice(max(0, -dx), w - max(0, dx))
    b[yd, xd] = a[ys, xs]
    return b


def materials(shapes, picture=None):
    """What each landing shape is made of -> {id: "plants" | "earth" | "stone" | "water"}. The owner's word when given; else a Ground
    shape that is mostly green in `picture` (in the shapes' own pixels) is Plants, and any other is Earth."""
    green = None
    if picture is not None:
        p = np.asarray(picture).astype(np.int16)
        green = (p[..., 1] > p[..., 0] + 5) & (p[..., 1] > p[..., 2] + 8)
    out = {}
    for s in shapes:
        if s["kind"] == "water":
            out[s["id"]] = "water"
        elif s["kind"] == "ground":
            if s.get("material") in MATERIALS:
                out[s["id"]] = s["material"]
            elif green is not None:
                m = _poly_mask(green.shape[1], green.shape[0], s["points"])
                out[s["id"]] = "plants" if m.any() and green[m].mean() > .45 else "earth"
            else:
                out[s["id"]] = "earth"
    return out


def _steady(picks, path):
    """The picture with what moves taken out: the median of frames spread through the take, each carried back to frame 0."""
    first = picks[0][1]
    h, w = first.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    chans = []
    for c in range(first.shape[2]):
        stack = []
        for i, rgb in picks:
            a = rgb[..., c].astype(np.float32)
            M = path[min(i, len(path) - 1)]
            if np.abs(M - np.array([[1, 0, 0], [0, 1, 0]])).max() > 1e-4:
                a = _samp(a, (M[0, 0] * xx + M[0, 1] * yy + M[0, 2]).astype(np.float32), (M[1, 0] * xx + M[1, 1] * yy + M[1, 2]).astype(np.float32))
            stack.append(a)
        chans.append(np.median(np.stack(stack), axis=0))
    return np.stack(chans, -1)


def _eaves(steady, shapes, sm, roof=None):
    """Per Drips shape, the roof's real edge: in each column, where grey roofing meets the warm timber under it, the strongest rise in
    warmth (red over blue) going down in the search band, then smoothed along the roof so one shingle cannot bend it. Only that rise
    counts: a brighter or darker edge higher up (the sky behind the ridge, a lit shingle) is not the eave. This is the detector the
    owner judged (stage 3d). The band is the owner's shape widened to EAVE_ABOVE px above its lower edge and EAVE_BELOW below
    (at 544 wide): an eave is a thin line, hard to hit by hand (Tea Estate's shape was 5 px tall and about 12 px under the real edge).
    Where the band shows no clear rise, the drawn edge is kept. -> {id: {"x": [...], "y": [...], "moved": px}} in the picture's pixels.
    Phase C: `roof` is the union of the Roof shapes SAM snapped to their real outline on frame 0 (at this size). Where it covers at least
    half the band's columns, each column's band is narrowed to just around the roof's lower edge, so two cues must agree: SAM's outline
    and the timber's warmth."""
    h, w = steady.shape[:2]
    warmth = steady[..., 0].astype(np.float64) - steady[..., 2].astype(np.float64)
    out = {}
    for s in shapes:
        if s["kind"] != "drips":
            continue
        m = _poly_mask(w, h, s["points"])
        cols = np.flatnonzero(m.any(0))
        if not len(cols):
            continue
        bottom = None
        if roof is not None and roof.shape == (h, w) and roof[:, cols].any(0).mean() >= .5:
            has = roof.any(0)
            bottom = np.where(has, h - 1 - np.argmax(roof[::-1], axis=0), -1)
        ys, drawn = [], []
        for c in cols:
            rows = np.flatnonzero(m[:, c])
            drawn.append(float(rows.max()))
            lo = max(3, min(int(rows.min()), int(rows.max() - EAVE_ABOVE * sm)))
            hi = min(h - 4, int(rows.max() + EAVE_BELOW * sm))
            if bottom is not None and bottom[c] >= 0:
                nlo, nhi = max(lo, int(bottom[c] - 2 * EAVE_BELOW * sm)), min(hi, int(bottom[c] + EAVE_BELOW * sm))
                if nhi - nlo >= 3:
                    lo, hi = nlo, nhi
            if hi - lo < 3:
                ys.append(drawn[-1])
                continue
            P = warmth[:, max(0, c - 1):c + 2].mean(1)
            cs = np.cumsum(np.r_[0.0, P])
            yv = np.arange(lo, hi)
            step = ((cs[yv + 4] - cs[yv + 1]) - (cs[yv] - cs[yv - 3])) / 3   # the three rows under each row, against the three above
            k = int(np.argmax(step))
            ys.append(float(yv[k]) if step[k] >= EAVE_MIN else drawn[-1])
        ys = np.array(ys)
        r, b = max(1, round(15 * sm)), max(1, round(7 * sm))
        med = np.array([np.median(ys[max(0, i - r):i + r + 1]) for i in range(len(ys))])
        line = np.convolve(np.pad(med, b, mode="edge"), np.ones(2 * b + 1) / (2 * b + 1), mode="valid")
        out[s["id"]] = {"x": cols.astype(float).tolist(), "y": line.round(2).tolist(), "moved": round(float(np.median(np.abs(line - np.array(drawn)))), 1)}
    return out


def _ncc(area, tmpl):
    """Where `tmpl` sits best in `area` -> (dx, dy, score), the score a correlation from -1 to 1."""
    win = np.lib.stride_tricks.sliding_window_view(area, tmpl.shape)
    wm = win - win.mean((2, 3), keepdims=True)
    tm = tmpl - tmpl.mean()
    score = (wm * tm).sum((2, 3)) / (np.sqrt((wm * wm).sum((2, 3)) * (tm * tm).sum()) + 1e-6)
    j, i = np.unravel_index(int(np.argmax(score)), score.shape)
    return i, j, float(score[j, i])


def _tips(steady, grays, shapes, mats, path, sm, vision=None):
    """Leaf tips near the camera where water can gather: lit above, in shadow below and to both sides, on a Plants shape. Each is followed
    through the take by its own small patch; a tip that is lost too often is not used. -> [{x, y, found, track}] in the picture's pixels.
    Phase C: with followed masks (at this size), a tip must lie on its plants' mask, and in each frame it counts as found only while it is
    still on them and not under a person (grown by 2 px)."""
    h, w = steady.shape[:2]
    leaf = np.zeros((h, w), bool)
    for s in shapes:
        if mats.get(s["id"]) == "plants":
            leaf |= _poly_mask(w, h, s["points"])
    for s in shapes:
        if s["kind"] in ("dry", "front", "roof"):
            leaf &= ~_poly_mask(w, h, s["points"])
    vis = vision if vision is not None and vision.has_masks and (vision.th, vision.tw) == (h, w) else None
    plants = [s for s in shapes if mats.get(s["id"]) == "plants"]
    people = [s["id"] for s in shapes if _is_person(s)]
    if vis is not None:  # each Plants shape by its own mask where it was followed, by its drawn polygon where it was not (as in Phase B)
        p0 = np.zeros((h, w), bool)
        for s in plants:
            got = vis.mask_work(s["id"], 0)
            p0 |= got if got is not None else _poly_mask(w, h, s["points"])
        leaf &= p0
    if not leaf.any():
        return []
    st = steady.astype(np.float32)
    gm = _gray(st)
    lit = (st[..., 1] > st[..., 0] + 6) & (st[..., 1] > 62)
    dark = gm < _blur(gm, 5 * sm) + 2
    o4, o3 = max(2, round(4 * sm)), max(1, round(3 * sm))
    tip = (lit & leaf & (gm - _shift(gm, o4, 0) > 30) & (gm - _shift(gm, o3, -o4) > 18) & (gm - _shift(gm, o3, o4) > 18)
           & _shift(lit, -o3, 0) & _shift(dark, o4, 0))
    tip[:int(h * TIP_FROM)] = False
    edge = max(12, round(12 * sm))
    tip[:edge], tip[h - edge:], tip[:, :edge], tip[:, w - edge:] = False, False, False, False
    ys, xs = np.nonzero(tip)
    gap = TIP_GAP * sm
    cand = []
    for i in np.random.default_rng(16).permutation(len(xs)):  # a fixed order: the tips belong to the map, not to the seed
        if len(cand) >= TIP_MAX * 3:
            break
        x, y = int(xs[i]), int(ys[i])
        if all((x - a) ** 2 + (y - b) ** 2 >= gap * gap for a, b in cand):
            cand.append((x, y))
    if not cand:
        return []
    # the patch: the leaf above the tip and the shadow just under it (11 x 13 px at 544 wide, never smaller than 7 x 8)
    ty, tx, r = (max(4, round(8 * sm)), max(3, round(3 * sm))), (max(4, round(6 * sm)), max(4, round(7 * sm))), max(2, round(4 * sm))
    tmpls = [gm[y - ty[0]:y + ty[1], x - tx[0]:x + tx[1]] for x, y in cand]
    found = np.zeros((len(cand), len(grays)), bool)
    track = np.zeros((len(cand), len(grays), 2), np.float32)
    owners = []   # per tip, the Plants shapes it lies on in frame 0 (by mask where followed, else by polygon)
    if vis is not None:
        for x, y in cand:
            own = []
            for s in plants:
                got = vis.mask_work(s["id"], 0)
                if (got if got is not None else _poly_mask(w, h, s["points"]))[y, x]:
                    own.append(s["id"])
            owners.append(own)
    for f, g in enumerate(grays):
        g = np.asarray(g, np.float32)
        M = path[min(f, len(path) - 1)]
        on, under = {}, None
        if vis is not None:
            on = {s["id"]: vis.mask_work(s["id"], f) for s in plants}
            got = [vis.mask_work(sid, f) for sid in people]
            got = [m for m in got if m is not None]
            under = _grow(np.logical_or.reduce(got), 2) if got else None
        for k, (x, y) in enumerate(cand):
            px, py = carry(M, [(x, y)])[0]
            cx, cy = int(round(px)), int(round(py))
            y0, x0 = cy - ty[0] - r, cx - tx[0] - r
            if y0 < 0 or x0 < 0 or cy + ty[1] + r > h or cx + tx[1] + r > w:
                continue
            dx, dy, score = _ncc(g[y0:cy + ty[1] + r, x0:cx + tx[1] + r], tmpls[k])
            found[k, f] = score > TIP_FOUND
            track[k, f] = (cx - x + dx - r, cy - y + dy - r)
            if vis is not None and found[k, f]:
                qx, qy = int(min(w - 1, max(0, x + track[k, f, 0]))), int(min(h - 1, max(0, y + track[k, f, 1])))
                ms = [on[sid] for sid in owners[k]]
                # on its plants: asked only while every shape it lies on has a mask this frame; a lost one leaves Phase B's answer
                still_on = not ms or any(m is None for m in ms) or any(m[qy, qx] for m in ms)
                found[k, f] = still_on and (under is None or not under[qy, qx])
    out = []
    for k, (x, y) in enumerate(cand):
        if len(out) >= TIP_MAX or found[k].mean() < TIP_KEEP:
            continue
        out.append({"x": float(x), "y": float(y), "found": found[k].astype(int).tolist(), "track": track[k].round(2).tolist()})
    return out


def study(frames_rgb, rain_map, camera, scale, n, should_stop=None, progress=None, vision=None):
    """What the take's own picture says about the map, read once per map at the measuring size (`scale` = measuring / full width):
    each Ground shape's material when the owner left it open, the roof's real edge inside each Drips shape, and the leaf tips that
    are followed through the take. Everything comes back in full-size pixels, and nothing depends on the seed.
    `frames_rgb` yields the take's RGB frames at the measuring size; `n` is how many there are. `vision`: the followed masks (Phase C),
    which are at the measuring size; the roof's edge and the leaf tips are then found inside them."""
    full = np.asarray(camera["path"], np.float64)
    path = full.copy()
    path[:, :, 2] *= scale
    shapes = [dict(s, points=(np.asarray(s["points"], float) * scale).tolist()) for s in rain_map["shapes"]]
    want = set(np.linspace(0, n - 1, min(n, STEADY_FRAMES)).round().astype(int).tolist())
    grays, picks = [], []
    for i, rgb in enumerate(frames_rgb):
        if should_stop and should_stop():
            raise Stopped()
        if i == 0:
            mats = materials(shapes, rgb)
        if i in want:
            picks.append((i, np.array(rgb)))
        grays.append(_gray(rgb).astype(np.uint8))
        if progress and (i % 10 == 0 or i == n - 1):
            progress(i, n - 1)
    if not grays:
        raise RuntimeError("The take's frames could not be read.")
    steady = _steady(picks, path)
    sm = steady.shape[1] / 544
    roof = None
    if vision is not None and vision.has_masks:
        got = [vision.mask_work(s["id"], 0) for s in shapes if s["kind"] == "roof" and vision.prompt.get(s["id"]) == "refine"]
        got = [m for m in got if m is not None]
        roof = np.logical_or.reduce(got) if got else None
    eaves = _eaves(steady, shapes, sm, roof)
    tips = _tips(steady, grays, shapes, mats, path, sm, vision)
    up = 1 / scale
    return {"v": RAIN_ENGINE, "frames": len(grays), "materials": mats,
            "eaves": {k: {"x": [x * up for x in v["x"]], "y": [y * up for y in v["y"]], "moved": round(v["moved"] * up, 1)} for k, v in eaves.items()},
            "tips": [{"x": t["x"] * up, "y": t["y"] * up, "found": t["found"], "track": (np.asarray(t["track"]) * up).round(2).tolist()} for t in tips]}


# ---------------------------------------------------------------- drawing
def _splat(w, h, xs, ys, ws):
    x, y, v = np.ravel(xs), np.ravel(ys), np.ravel(ws)
    ok = (x >= 0) & (y >= 0) & (x < w - 1) & (y < h - 1) & (v > 0)
    x, y, v = x[ok], y[ok], v[ok]
    if not len(x):
        return np.zeros((h, w), np.float32)
    i, j = x.astype(np.int32), y.astype(np.int32)
    u, t = x - i, y - j
    idx = np.r_[j * w + i, j * w + i + 1, (j + 1) * w + i, (j + 1) * w + i + 1]
    wt = np.r_[v * (1 - u) * (1 - t), v * u * (1 - t), v * (1 - u) * t, v * u * t]
    return np.bincount(idx, wt, w * h).reshape(h, w).astype(np.float32)


def _blur(a, s):
    if s <= 0:
        return a
    r = max(1, int(s * 2.5))
    if r <= 2:
        k = np.exp(-.5 * (np.arange(-r, r + 1) / s) ** 2)
        k /= k.sum()
        o = sum(c * np.roll(a, d, 1) for d, c in zip(range(-r, r + 1), k))
        return sum(c * np.roll(o, d, 0) for d, c in zip(range(-r, r + 1), k)).astype(np.float32)
    m = max(float(a.max()), 1e-6)
    out = Image.fromarray((np.clip(a / m, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(s))
    return np.asarray(out, np.float32) / 255 * m


def _carry_map(a, M, fill):
    """A frame-0 map of numbers moved to where the camera has it in frame f; `fill` where the frame shows what frame 0 did not."""
    A = np.linalg.inv(np.vstack([np.asarray(M, np.float64)[:2], [0, 0, 1]]))
    im = Image.fromarray(np.asarray(a, np.float32), "F")
    return np.asarray(im.transform(im.size, Image.AFFINE, tuple(A[:2].ravel()), Image.BILINEAR, fillcolor=fill), np.float32)


def _window(m, pad):
    """The rows and columns a mask needs, and `pad` px around them, or None when it is empty."""
    ys, xs = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
    if not len(ys):
        return None
    return slice(max(0, int(ys[0]) - pad), int(ys[-1]) + 1 + pad), slice(max(0, int(xs[0]) - pad), int(xs[-1]) + 1 + pad)


def _grow_part(m, r):
    """_grow, worked out only around what the mask holds."""
    out, at = np.zeros_like(m), _window(m, r)
    if at is not None:
        out[at] = _grow(m[at], r)
    return out


def _squares(m, k):
    """How many pixels of a mask each k x k square holds, by the square's first corner."""
    c = np.pad(m.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]


def _room(free, k):
    """The pixels of `free` that some k x k square lying wholly in it covers: none of a gap less than k px wide. Past the edge counts as
    free, so a strip of floor along the frame's own edge is not a gap between two people."""
    return _squares(_squares(np.pad(free, k, constant_values=True), k) == k * k, k)[1:-1, 1:-1] > 0


def _half_sum(a):
    h, w = a.shape
    p = np.zeros((h + h % 2, w + w % 2), np.float32)
    p[:h, :w] = a
    return p[::2, ::2] + p[1::2, ::2] + p[::2, 1::2] + p[1::2, 1::2]


def _twice(a, h, w):
    """Twice the size, h x w of it, with no steps in it."""
    for n in (h, w):
        p = np.pad(a, ((1, 1), (0, 0)), mode="edge")
        o = np.empty((2 * a.shape[0], a.shape[1]), np.float32)
        o[::2], o[1::2] = .75 * a + .25 * p[:-2], .75 * a + .25 * p[2:]
        a = o[:n].T
    return a


def _fill(values, bad):
    """`values` with the `bad` ones filled in from around them, smoothly (push-pull): each coarser picture is the average of what is
    known in the one before, and each finer one takes from it what it does not know. Float all the way (_blur works in 256 steps and
    loses small weights far inside a large person). What is not bad stays exact; with everything bad nothing is known, and nothing changes."""
    v = np.asarray(values, np.float32)
    if bad.all() or not bad.any():
        return v
    c, w, levels = np.where(bad, np.float32(0), v), (~bad).astype(np.float32), []
    while not w.all():
        levels.append((c, w))
        s, n = _half_sum(c * w), _half_sum(w)
        c, w = s / np.maximum(n, np.float32(1e-6)), np.minimum(n, 1)
    for a, k in reversed(levels):
        c = a * k + _twice(c, *a.shape) * (1 - k)
    return np.where(bad, c, v)


# ---------------------------------------------------------------- what the vision step found (Phase C)
def work_size(width, height):
    """The size the camera, the picture study and the vision step all measure at."""
    tw = min(WORK_W, int(width))
    return tw, int(round(int(height) * tw / int(width)))


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _fresnel(nu, r0=R0_WATER):
    """Schlick's approximation: how much a wet surface reflects, by how near it is (1 nearest, seen from above; 0 far, at a grazing angle)."""
    g = 1 - np.clip(nu, 0, 1)
    cos = COS_NEAR * (1 - g) + COS_FAR * g
    return r0 + (1 - r0) * (1 - cos) ** 5


def _read_npz(path, want):
    """A file's arrays and its SHA-256. What is hashed is what is read, and another file than the one named (`want`) is refused."""
    with open(path, "rb") as fh:
        hs = hashlib.sha256()
        for b in iter(lambda: fh.read(1 << 20), b""):
            hs.update(b)
        if want and hs.hexdigest() != want:
            raise ValueError("another file")
        fh.seek(0)
        with np.load(fh, allow_pickle=False) as z:
            return {k: z[k] for k in z.files}, hs.hexdigest()


def _fine_of(d, W, H, N, people, followed, source_sha, fkey, masks_sha):
    """The fine file's outlines -> {id: (box N x 2, alpha N x side x side)}, or ValueError. `people` is {id: kind} of who may be cut out,
    `followed` the believed outlines of the masks file it has to be made from (`masks_sha`)."""
    whole = lambda a: a.dtype.kind in "iu"   # noqa: E731
    ids, kinds, side, box = d["ids"], d["kinds"], d["side"], d["box"]
    K = len(ids)
    if not all(whole(d[k]) for k in ("v", "size", "frames", "side", "box")) or ids.dtype.kind != "U" or kinds.dtype.kind != "U":
        raise ValueError("another kind of file")
    if (int(d["v"]) != FINE_V or str(d["what"]) != "fine" or str(d["source_sha"]) != str(source_sha) or str(d["fkey"]) != str(fkey)
            or str(d["masks_sha256"]) != str(masks_sha) or d["size"].tolist() != [int(W), int(H)] or int(d["frames"]) != int(N)):
        raise ValueError("another take, map or masks file")
    if ids.shape != (K,) or kinds.shape != (K,) or side.shape != (K,) or box.shape != (K, N, 2) or len(set(ids.tolist())) != K:
        raise ValueError("it does not hold together")
    out = {}
    for k, (sid, kind, z) in enumerate(zip(ids.tolist(), kinds.tolist(), side.tolist())):
        a, at = d[f"a{k}"], box[k]
        if people.get(sid) != kind or sid not in followed or z < 1 or a.dtype != np.uint8 or a.shape != (N, z, z):
            raise ValueError("it does not hold together")
        if at.min() < 0 or at[:, 0].max() + z > W or at[:, 1].max() + z > H:
            raise ValueError("a box outside the frame")
        out[sid] = (at, a)
    return out


class Vision:
    """What the vision step (vision_worker.py) found in one take: each followed shape's mask per frame at the work size, packed into bits,
    and the take's relative depth per frame on a quarter grid, 0 far to 1 nearest. numpy and Pillow only. A shape the step could not
    follow well (`use` false), or a frame where it lost it, reads as None, and the engine draws that shape as before.
    `fine` (Phase D): {id: (box N x 2, alpha N x side x side)}, the accepted fine outlines of people in the take's own pixels. They are
    the engine's only (Rain._alpha): mask, near and the picture study never use them. fine_words says why there are none, or is empty."""

    def __init__(self, W, H, N, ids=(), kinds=(), bits=None, use=None, lost=None, prompt=None, near=None, sha=None, fit=None, fit_iou=None, fine=None):
        self.w, self.h, self.n = int(W), int(H), int(N)
        self.tw, self.th = work_size(W, H)
        self.ids = [str(x) for x in ids]
        self.idx = {k: i for i, k in enumerate(self.ids)}
        self.kinds = dict(zip(self.ids, [str(k) for k in kinds]))
        self.bits = bits if self.ids else None
        S = len(self.ids)
        self.use = np.ones(S, bool) if use is None else np.asarray(use, bool).reshape(S)
        self.lost = np.zeros((S, self.n), bool) if lost is None else np.asarray(lost, bool).reshape(S, self.n)
        # a followed roof's own move per frame at the work size (vision_worker.fit_path), NaN for every other shape
        self.fit = None if fit is None else np.asarray(fit, np.float64).reshape(S, self.n, 2, 3)
        self.fit_iou = None if fit_iou is None else np.asarray(fit_iou, np.float64).reshape(S, self.n)
        self.prompt = dict(zip(self.ids, [str(p) for p in prompt] if prompt is not None else ["mask"] * S))
        self.near_q = None if near is None else np.asarray(near, np.float32)
        self.sha = dict(sha or {})
        self.fine, self.fine_words = dict(fine or {}), ""
        self._masks, self._near = {}, {}
        self._room = max(8, 3 * S + 2)

    has_masks = property(lambda self: self.bits is not None)
    has_depth = property(lambda self: self.near_q is not None)
    has_fine = property(lambda self: bool(self.fine))
    followed = property(lambda self: [k for k in self.ids if self.use[self.idx[k]]])

    @classmethod
    def from_arrays(cls, W, H, N, masks=None, use=None, lost=None, near=None, kinds=None, prompt=None, sha=None, fit=None, fit_iou=None, fine=None):
        """For tests and the worker: masks = {id: bool (N, th, tw)}, use = {id: bool}, lost = {id: frames}, near = (N, Hq, Wq),
        fit = {id: (N, 2, 3) at the work size}, fit_iou = {id: (N,)}, fine = {id: (box (N, 2), alpha (N, side, side))}."""
        ids = list(masks or {})
        tw, th = work_size(W, H)
        bits = np.stack([np.packbits(np.asarray(masks[k], bool).reshape(N, th, tw), axis=-1) for k in ids]) if ids else None
        u = [bool((use or {}).get(k, True)) for k in ids]
        lo = np.zeros((len(ids), N), bool)
        for i, k in enumerate(ids):
            for f in (lost or {}).get(k, ()):
                lo[i, f] = True
        F = FI = None
        if fit and ids:
            F, FI = np.full((len(ids), N, 2, 3), np.nan), np.full((len(ids), N), np.nan)
            for i, k in enumerate(ids):
                if k in fit:
                    F[i] = np.asarray(fit[k], float).reshape(N, 2, 3)
                    FI[i] = np.asarray((fit_iou or {}).get(k, np.ones(N)), float).reshape(N)
        return cls(W, H, N, ids, [(kinds or {}).get(k, "front") for k in ids], bits, u, lo, [(prompt or {}).get(k, "mask") for k in ids], near, sha, F, FI, fine)

    @classmethod
    def load(cls, masks_path, depth_path, W, H, N, shapes, source_sha, sha=None, fine_path=None, fkey=None):
        """The vision files for this take and map -> (Vision or None, words). A file for another take, size, length or map, or one that
        is not the file the step wrote, is refused in words, and the rain is drawn without it. `sha` is what each file has to be, and
        Vision.sha what it is. The fine outlines are read after the masks they were made from, and apart: refused, they turn off only
        the cut-out, and Vision.fine_words says so."""
        tw, th = work_size(W, H)
        kinds = {s["id"]: s["kind"] for s in shapes}
        sha, bad, is_ = sha or {}, [], {}

        def read(path, what):
            if not path:
                return None
            try:
                d, is_[what] = _read_npz(path, sha.get(what))
                if (int(d["v"]) != VISION_V or str(d["what"]) != what or str(d["source_sha"]) != str(source_sha) or [int(x) for x in d["size"]] != [int(W), int(H)]
                        or [int(x) for x in d["work"]] != [tw, th] or int(d["frames"]) != int(N)):
                    raise ValueError("another take")
                return d
            except Exception:
                bad.append(what)
                return None

        m, d = read(masks_path, "masks"), read(depth_path, "depth")
        args = {}
        if m is not None:
            ids, ks = [str(x) for x in m["ids"]], [str(x) for x in m["kinds"]]
            if (ids and all(kinds.get(i) == k for i, k in zip(ids, ks)) and m["bits"].shape == (len(ids), N, th, (tw + 7) // 8)
                    and "fit" in m and "fit_iou" in m and m["fit"].shape == (len(ids), N, 2, 3) and m["fit_iou"].shape == (len(ids), N)):
                args.update(ids=ids, kinds=ks, bits=m["bits"], use=m["use"], lost=m["lost"], prompt=[str(x) for x in m["prompt"]], fit=m["fit"], fit_iou=m["fit_iou"])
            else:
                bad.append("masks")
        if d is not None:
            if d["near"].shape == (N, (th + 3) // 4, (tw + 3) // 4):
                args["near"] = d["near"].astype(np.float32)
            else:
                bad.append("depth")
        words = "the vision result did not match this take, so it was not used" if bad else ""
        if not args:
            return None, words
        out = cls(W, H, N, sha=is_, **args)
        if fine_path:
            try:
                if not out.has_masks:
                    raise ValueError("the masks it was made from were not read")
                d, got = _read_npz(fine_path, sha.get("fine"))
                out.fine = _fine_of(d, W, H, N, {s["id"]: s["kind"] for s in shapes if _is_person(s)}, set(out.followed), source_sha, fkey, is_["masks"])
                out.sha["fine"] = got
            except Exception:
                out.fine_words = FINE_WORDS
        return out, words

    def _keep(self, store, key, val):
        store[key] = val
        while len(store) > self._room:
            del store[next(iter(store))]
        return val

    def mask_work(self, sid, f):
        """A followed shape's mask in frame f at the work size, or None: not followed, not followed well, or lost in that frame."""
        i = self.idx.get(sid)
        if i is None or self.bits is None or not self.use[i] or not 0 <= int(f) < self.n or self.lost[i, int(f)]:
            return None
        return np.unpackbits(self.bits[i, int(f)], axis=-1, count=self.tw).astype(bool)

    def fit_path(self, sid):
        """A followed roof's own move per frame at the take's size, (N, 2, 3), or None: not followed well, no fit kept, or a frame where
        the roof was found and the fit holds it less than FIT_MIN (a frame where the roof was lost or out of the picture keeps its
        neighbour's move)."""
        i = self.idx.get(sid)
        if i is None or self.fit is None or self.fit_iou is None or self.bits is None or not self.use[i]:
            return None
        P, q = self.fit[i], self.fit_iou[i]
        found = ~self.lost[i] & self.bits[i].reshape(self.n, -1).any(1)   # lost, or carried out of the picture: keeps its neighbour's move
        if not np.isfinite(P).all() or not found.any() or not np.isfinite(q[found]).all() or float(q[found].min()) < FIT_MIN:
            return None
        out = np.array(P, np.float64)
        out[:, :, 2] *= self.w / self.tw
        return out

    def mask(self, sid, f):
        """The same at the take's own size."""
        key = (sid, int(f))
        if key in self._masks:
            return self._masks[key]
        m = self.mask_work(sid, f)
        if m is not None and (self.tw, self.th) != (self.w, self.h):
            m = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((self.w, self.h), Image.BILINEAR)) >= 128
        return self._keep(self._masks, key, m)

    def _depth(self, f, size):
        key = (int(min(max(f, 0), self.n - 1)), size)
        if key in self._near:
            return self._near[key]
        im = Image.fromarray(np.ascontiguousarray(self.near_q[key[0]], dtype=np.float32), "F").resize(size, Image.BILINEAR)
        return self._keep(self._near, key, np.clip(np.asarray(im, np.float32), 0, 1))

    def near(self, f):
        """Relative depth in frame f at the take's size: 0 far (the sky), 1 nearest."""
        return self._depth(f, (self.w, self.h))

    def near_work(self, f):
        return self._depth(f, (self.tw, self.th))

    def near_at(self, f, x, y):
        return float(_samp(self.near(f), np.float32(x), np.float32(y)))


class Rain:
    """Draws rain, frame by frame. observe(f, rgb) writes down what lands in frame f; draw(f, rgb) returns the picture.
    Nothing depends on anything but (seed, frame), the first frame, what the picture study found, and the frames of the last LIFE
    frames, so one frame can be previewed: give a preview the same first frame and study as the run.
    `vision` (Phase C): a Vision, or None. Every new branch runs only with one, and none of them draws from a new random stream."""

    def __init__(self, width, height, frames, rain_map, settings, seed, camera, models=None, first=None, scene=None, vision=None, cut_at=None):
        self.vis = vision
        self.cal = None   # the depth's range over the landing surfaces on frame 0, when it says anything
        self.pool_w = None
        # how much rain was drawn on a person: measured, never changes a pixel. Only the frames the check can vouch for count (_vouched)
        self.check = {"people_max": 0, "people_frames": 0, "people_checked": 0, "people_unvouched": 0, "people_unvouched_from": None}
        self.cut_at = None if cut_at is None else int(cut_at)   # another shot from this frame: nothing there is vouched for
        c = camera.get("check") if isinstance(camera.get("check"), dict) else {}
        lost = [int(x) for x in c.get("lost") or []]
        # the camera's path holds up to its first lost frame, and nowhere when its ends do not line up
        self.trusted_to = 0 if path_wrong(camera) else min(lost) if lost else 0 if c.get("lost_frames") else None
        self._gm = None
        self._drawn, self._cdfs = {}, {}
        self.w, self.h, self.n = int(width), int(height), int(frames)
        self.map, self.s, self.seed = rain_map, clean_settings(settings), int(seed)
        self.sw = self.w / 544
        self.area = self.w * self.h / (544 * 960)
        self.path = np.asarray(camera["path"], np.float64)
        self.own = {k: np.asarray(v, np.float64) for k, v in (camera.get("surfaces") or {}).items()}
        self.still = bool(np.abs(self.path - np.array([[1, 0, 0], [0, 1, 0]])).max() < .02) if len(self.path) else True
        # Phase C.3 (arc, 2026-11-25): on a path that failed its check nothing on the ground is carried by it. The sheen and the wet look
        # are made again in each frame from that frame's followed Ground masks, and a Ground or Water shape nobody followed takes no rain
        self._rebuild = bool(self.vis is not None and path_wrong(camera) and not self.still)
        self.shapes = rain_map["shapes"]
        if self.vis is not None and path_wrong(camera):
            self._carry_with_roof()
        self._cache = {}
        # Phase D: who is cut out, decided here once for the whole take: nobody switches between the two ways of drawing in the middle of it
        self.cut = [s["id"] for s in self.shapes if _is_person(s) and s["id"] in self.vis.fine] if self.vis is not None and self.vis.has_masks and self.s["cutout"] else []
        self.bodies = water_bodies(rain_map) if self.vis is not None else {}
        self.pond_top = {}   # each pond's far bank, as drawn: one for ponds that touch, so a splash does not change size across their join
        for group in _touching([s for s in self.shapes if self.bodies.get(s["id"], {}).get("is") == "pond"], POND_GAP * self.w):
            self.pond_top.update(dict.fromkeys([s["id"] for s in group], float(min(p[1] for s in group for p in s["points"]))))
        if self.cut:
            self.check["dry_beside"] = self._dry_beside()
        self.models = models or {}
        self.first = None if first is None else np.asarray(first)
        self.scene = scene or {}
        self.events, self.moved, self.landings = {}, {}, {}
        self.layers = []
        for idx, (count, v, blur, alpha, lean) in enumerate(LAYERS):
            rng = np.random.default_rng([self.seed, 10, idx])  # each system has its own stream: changing Amount never moves the drips
            n = int(count * K * self.s["amount"] * self.area)
            speed = v * self.sw * rng.uniform(.86, 1.14, n)
            self.layers.append({"x": rng.uniform(0, self.w * 1.35, n), "y": rng.uniform(0, self.h * 1.25, n), "v": speed,
                                "l": speed * SHUTTER, "a": alpha * rng.uniform(.4, 1.1, n), "blur": blur * self.sw, "lean": lean,
                                "m": int(v * self.sw * SHUTTER * 1.14) + 3})
        self.blown = np.r_[0.0, np.cumsum([self._gust(i) for i in range(max(self.n, 1))])]
        self.noise = _tiling_noise(np.random.default_rng([self.seed, 11]), self.w, self.h, 34 * self.sw)
        self.noise2 = _tiling_noise(np.random.default_rng([self.seed, 13]), self.w, self.h, 34 * self.sw)
        self.mat = dict(materials(self.shapes, self.first), **(self.scene.get("materials") or {}))
        self.water0 = self._union(("water",))
        self.pools = self._pools()
        if self.vis is not None and self.vis.has_depth:
            self.cal = self._calibrate()
            if self.cal is None:
                self.check["calibration"] = "flat"
        self.drips = self._drip_points(np.random.default_rng([self.seed, 12]))
        self.tips = self._tip_drops()
        self.wet0 = None if self._rebuild else self._wet()   # rebuilt in each frame instead (_ground_maps): nothing would carry it
        # the wet look (sheen of the sky on soaked ground, reflections in standing water) needs distance: only with a depth result
        self.wetlook = bool(self.vis is not None and self.vis.has_depth)
        self.sky = self.sheen0 = None
        if self.wetlook:
            self.pool_w = self._pool_weights()
            self.sky = self._sky()
            self.sheen0 = None if self._rebuild else self._sheen()

    def _carry_with_roof(self):
        """Phase C.2. The camera's path is wrong (path_wrong: arc, 2026-11-25, an arc and push-in to 2.7 times, which Phase B measured as
        1.7, end match .10), so Dry and the Drips edge, which are zones and not followed, would slide out from under the roof. Each is carried instead
        with the followed roof above it: one whose own move fits it (Vision.fit_path), whose frame-0 mask spans at least half of the
        zone's columns and whose top is above the zone's bottom; of several, the one spanning most. The roof's own path becomes that move
        too, so its lost frames go with it."""
        roofs = []
        for s in self.shapes:
            if s["kind"] != "roof":
                continue
            P = self.vis.fit_path(s["id"])
            m = self.vis.mask(s["id"], 0) if P is not None else None
            if m is not None and m.any():
                roofs.append((s["id"], P, m.any(0), int(np.flatnonzero(m.any(1)).min())))
        carried = []
        for s in self.shapes:
            if s["kind"] not in ("dry", "drips") or not roofs:
                continue
            z = _poly_mask(self.w, self.h, s["points"])
            if not z.any():
                continue
            xs, ys = np.flatnonzero(z.any(0)), np.flatnonzero(z.any(1))
            span, bottom = slice(int(xs.min()), int(xs.max()) + 1), int(ys.max())
            best = None
            for rid, P, cols, top in roofs:
                share = float(cols[span].mean())
                if share >= .5 and top < bottom and (best is None or share > best[0]):
                    best = (share, rid, P)
            if best is not None:
                self.own[s["id"]] = self.own[best[1]] = best[2]
                carried.append(s["id"])
        if carried:
            self.check["roof_carried"] = carried

    # ---- people cut out (Phase D): where they are, and what lies behind them. Vision's own masks and depth are never changed
    def _kept(self, f, what, make):
        """Something worked out for frame f, kept while it is one of the last KEPT frames asked about."""
        row = self._cache.setdefault(int(f), {})
        if what not in row:
            row[what] = make()
            while len(self._cache) > KEPT:
                del self._cache[next(iter(self._cache))]
        return row[what]

    def _patch(self, sid, f):
        """A cut shape's fine outline in frame f, 0 to 1 -> (rows, columns, alpha): its crop, one value to a pixel of the take."""
        box, alpha = self.vis.fine[sid]
        (x, y), a = box[int(f)].tolist(), alpha[int(f)]
        v = a.astype(np.float32) / 255
        v[a >= OPAQUE] = 1
        return slice(y, y + len(a)), slice(x, x + len(a)), v

    def _alpha(self, sid, f):
        """One cut shape's fine outline over the whole frame: nothing outside its crop."""
        out = np.zeros((self.h, self.w), np.float32)
        ys, xs, a = self._patch(sid, f)
        out[ys, xs] = a
        return out

    def _A(self, f):
        """How much of each pixel is the cut shapes' (the largest of theirs). Where two of them meet, their soft edges would let rain
        through between them: the seam is made theirs."""
        def make():
            A = np.zeros((self.h, self.w), np.float32)
            for sid in self.cut:
                ys, xs, a = self._patch(sid, f)
                A[ys, xs] = np.maximum(A[ys, xs], a)
            for i, a in enumerate(self.cut):
                for b in self.cut[i + 1:]:
                    self._join(A, a, b, f)
            return A
        return self._kept(f, "A", make)

    def _join(self, A, a, b, f):
        """Makes the seam between two cut shapes solid in A: where the gap between them is so narrow that every pixel of it is near both
        outlines. A wider gap stays open right across: with only its two edges filled, it had a pale line down its middle, which came
        and went as they moved. The outer edge of the figure the two make stays soft."""
        r, edge = max(1, int(round(SEAM * self.sw))), max(1, int(round(SEAM_EDGE * self.sw)))
        pa, pb = self._patch(a, f), self._patch(b, f)
        ys, xs = (slice(max(0, p.start - 3 * r, q.start - 3 * r), min(n, p.stop + 3 * r, q.stop + 3 * r)) for p, q, n in ((pa[0], pb[0], self.h), (pa[1], pb[1], self.w)))
        if ys.start >= ys.stop or xs.start >= xs.stop:
            return
        ma, mb = self._alpha(a, f)[ys, xs] > .5, self._alpha(b, f)[ys, xs] > .5
        near = _grow(ma, r) & _grow(mb, r)
        if near.any():
            A[ys, xs][near & ~_grow(_room(~(ma | mb), r + 1), edge)] = 1

    def _cover(self, f):
        """Where what lies behind the cut shapes is filled in: where any of them shows, or their first outline does, and COVER px around.
        -> (mask, the part of the frame to work in, or None when nobody is there)."""
        def make():
            m = self._A(f) > FAINT
            for sid in self.cut:
                got = self.vis.mask(sid, f)
                if got is not None:
                    m |= got
            m = _grow_part(m, int(round(COVER * self.sw)))
            return m, self._around_hole(m)
        return self._kept(f, "cover", make)

    @staticmethod
    def _around_hole(m):
        """The part of the frame a fill works in: the hole and a quarter of its size around it."""
        at = _window(m, 0)
        return None if at is None else _window(m, 8 + max(at[0].stop - at[0].start, at[1].stop - at[1].start) // 4)

    def _filled_mask(self, sid, f):
        """A followed shape's mask in frame f with the hole a cut shape leaves in it filled in, each shape on its own: without it, rain
        hidden by a post shows along the edge of someone in front of it. None as Vision.mask says it, for a shape drawn as a polygon."""
        m = self.vis.mask(sid, f)
        if m is None or not self.cut:
            return m

        def make():
            cover, at = self._cover(f)
            if at is None or not m[at].any():
                return m
            out = m.copy()
            out[at] |= cover[at] & (_fill(m[at], cover[at]) >= .5)
            return out
        return self._kept(f, ("mask", sid), make)

    def _near(self, f):
        """The depth the rain is drawn from: Vision's, with what the cut shapes stand in front of filled in, and a margin around them."""
        if not self.cut:
            return self.vis.near(f)
        f = min(max(int(f), 0), self.vis.n - 1)

        def make():
            hole, d = _grow_part(self._cover(f)[0], int(round(MARGIN * self.sw))), self.vis.near(f)
            at = self._around_hole(hole)
            if at is None:
                return d
            out = d.copy()
            out[at] = _fill(d[at], hole[at])
            return out
        return self._kept(f, "near", make)

    def _dry_beside(self):
        """Each Dry zone that reaches someone cut out on frame 0: nothing ever opens Dry, so its straight edge may show beside them."""
        out, r = [], int(round(MARGIN * self.sw))
        for s in self.shapes:
            if s["kind"] == "dry":
                z = _grow_part(_poly_mask(self.w, self.h, s["points"]), r)
                out += [{"dry": s.get("label") or s["id"], "cut": c.get("label") or c["id"]} for c in self.shapes if c["id"] in self.cut and (z & (self._alpha(c["id"], 0) > .5)).any()]
        return out

    def _cut_px(self, sid, f):
        """The pixels (ys, xs) of a cut Moving shape in frame f, from its own outline near its first one; none when it is not there. The
        check of a fine outline lets a few stray px through, and one was enough to move every drop onto someone else."""
        y, x, a = self._patch(sid, f)
        first = self.vis.mask(sid, f)
        if first is None:
            return np.zeros(0, int), np.zeros(0, int)
        ys, xs = np.nonzero((a > .5) & _grow(first[y, x], int(round(COVER * self.sw))))
        return ys + y.start, xs + x.start

    def _cut_found(self, sid, f):
        """Where a cut Moving shape is in frame f, or None when it is not there (no drops are put on it then)."""
        ys, xs = self._cut_px(sid, f)
        if not len(xs):
            return None
        return {"left": int(xs.min()), "right": int(xs.max()), "top": int(ys.min()), "bottom": int(ys.max()), "cx": float(xs.mean()), "cy": float(ys.mean()), "area": int(len(xs))}

    def _hand(self, sid, f, hit):
        """Where a moving hand is in frame f: its first outline, or its drawn shape where its colours were found. Never its fine outline."""
        s = next(s for s in self.shapes if s["id"] == sid)
        m = self.vis.mask(sid, f) if sid in self.cut else self._person(s, f)[0]
        if m is None:
            model = self.models[sid]
            m = _poly_mask(self.w, self.h, np.asarray(s["points"], float) + [hit["cx"] - model["cx"], hit["cy"] - model["cy"]])
        return m

    def _by_hand(self, sid, f, hit):
        """Where a moving hand's own drops are meant in frame f: as far as a droplet flies from it. Read from the first outline, so this
        sees drops that a stray patch in the fine one moved."""
        return _grow_part(self._hand(sid, f, hit), int(round(HAND_REACH * self.sw)))

    def _hand_tops(self, sid, f, hit):
        """The top of a moving hand itself, column by column -> (columns, their top rows). With someone cut out, its drops start there. The
        top of its box is beside a slanting arm, and a drop that starts there lands on whoever stands behind it."""
        ys, xs = self._cut_px(sid, f) if sid in self.cut else np.nonzero(self._hand(sid, f, hit))
        tops = np.full(self.w, self.h)
        np.minimum.at(tops, xs, ys)
        cols = np.flatnonzero(tops < self.h)
        return cols, tops[cols]

    def cut_picture(self, f, rgb):
        """Who is cut out of frame f, on plain green: only for looking at, never put in a take."""
        A = self._A(f)[..., None]
        return (np.asarray(rgb, np.float32) * A + np.float32([0, 255, 0]) * (1 - A) + .5).astype(np.uint8)

    def _on_pond(self, e, sid, y0):
        """A drop landing on a pond is smaller and fainter the nearer it falls to the far bank (v5's curve, with the depth's own scale).
        It is worked out from where it lands on frame 0 (`y0`), so it stays the same while the splash lives. Anywhere else: as it is."""
        top = self.pond_top.get(sid)
        if top is None:
            return e
        k = min(1.0, max(0.0, (y0 - top) / (POND_FADE * self.h)))
        return dict(e, b=e["b"] * (.4 + .6 * k), size=e["size"] * (.45 + .55 * k))

    # ---- what can be landed on, worked out once on frame 0
    def _union(self, kinds):
        m = np.zeros((self.h, self.w), bool)
        for s in self.shapes:
            if s["kind"] in kinds and s["id"] not in self.cut:
                m |= _poly_mask(self.w, self.h, s["points"])
        return m

    def _shape0(self, s):
        """A shape on frame 0: its followed mask there when the vision step has one (a person's: with what the owner drew, see _person),
        else its polygon (a moving thing's carried from the frame it was drawn on)."""
        if self.vis is not None and _is_person(s):
            m, area = self._person(s, 0)
            if m is not None:
                return area
        m = self._filled_mask(s["id"], 0) if self.vis is not None and s["kind"] not in ("dry", "drips") and not _is_person(s) else None
        if m is not None:
            return m
        if s["kind"] == "moving":
            return _poly_mask(self.w, self.h, carry(self._from_at(0, s.get("at_f", 0)), s["points"]))
        return _poly_mask(self.w, self.h, s["points"])

    def _solid0(self):
        if self.vis is not None:
            m = np.zeros((self.h, self.w), bool)
            for s in self.shapes:
                if s["kind"] in ("dry", "front", "moving") and s["id"] not in self.cut:
                    m |= self._shape0(s)
            return m
        m = self._union(("dry", "front"))
        for s in self.shapes:
            if s["kind"] == "moving":  # drawn on its own frame: where that is on frame 0
                m |= _poly_mask(self.w, self.h, carry(self._from_at(0, s.get("at_f", 0)), s["points"]))
        return m

    def _people0(self, but=()):
        """Who is in the frame on frame 0: what is marked In front without the Camera tick (a person, a bench), and anything Moving. The
        roof's drips keep off all of them, cut out or not, so they are the same either way; the sheen leaves out those not cut out."""
        m = np.zeros((self.h, self.w), bool)
        if self.vis is not None:
            for s in self.shapes:
                if _is_person(s) and s["id"] not in but:
                    m |= self._shape0(s)
            return m
        for s in self.shapes:
            if s["kind"] == "front" and not s.get("anchor"):
                m |= _poly_mask(self.w, self.h, s["points"])
            elif s["kind"] == "moving":
                m |= _poly_mask(self.w, self.h, carry(self._from_at(0, s.get("at_f", 0)), s["points"]))
        return m

    def _pools(self):
        """Per landing shape, the frame-0 points a drop may land on: inside it, and a margin away from anything solid. Ground under
        standing water is the water's."""
        solid = self._solid0()
        size = int(MARGIN * self.sw) * 2 + 1
        near = np.asarray(Image.fromarray(solid.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(min(size, 15) | 1))) > 0
        out = {}
        for s in self.shapes:
            if s["kind"] not in ("ground", "water", "roof"):
                continue
            m = self._shape0(s) if self.vis is not None and s["kind"] != "ground" else _poly_mask(self.w, self.h, s["points"])
            if s["kind"] == "roof":
                keep = m & ~_near_edge(m, size)
            else:
                keep = m & ~near & ~self.water0 if s["kind"] == "ground" else m & ~near
            ys, xs = np.nonzero(keep)
            if len(xs):
                out[s["id"]] = (xs.astype(np.float32), ys.astype(np.float32), s["kind"])
        return out

    def _edge(self, s, m, x):
        """Where water leaves the roof in column x: the edge the study found in the picture, else the lowest point of the shape."""
        e = (self.scene.get("eaves") or {}).get(s["id"])
        if e and e["x"] and e["x"][0] - .5 <= x <= e["x"][-1] + .5:
            return float(np.interp(x, e["x"], e["y"]))
        return float(np.flatnonzero(m[:, x]).max())

    def _drip_points(self, rng):
        """A few fixed places along the roof's edge where water gathers, each letting go at its own uneven rhythm. The water falls to the
        first ground or water below and meets it as that surface would. No drip is placed where it would cross a person or a bright warm
        light such as a fire."""
        land_of = np.zeros((self.h, self.w), np.int16)
        ids = []
        for s in self.shapes:
            if s["kind"] in ("ground", "water"):
                ids.append(s["id"])
                land_of[_poly_mask(self.w, self.h, s["points"])] = len(ids)
        people = self._people0()
        warm = np.zeros((self.h, self.w), bool)
        if self.first is not None:
            f0 = self.first.astype(np.int16)
            warm = (f0[..., 0] > 175) & (f0[..., 0] > f0[..., 2] + 70)
            warm = np.asarray(Image.fromarray(warm.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(9))) > 0
        out = []
        for s in self.shapes:
            if s["kind"] != "drips":
                continue
            p = np.asarray(s["points"], float)
            lo, hi = p[:, 0].min(), p[:, 0].max()
            m = _poly_mask(self.w, self.h, s["points"])
            want = int(np.clip((hi - lo) / (26 * self.sw), 14, 20))
            used = []
            for x in rng.permutation(np.arange(int(lo) + 3, int(hi) - 2)):
                x = int(x)
                if len(used) >= want:
                    break
                if x >= self.w or any(abs(x - u) < 13 * self.sw for u in used) or not m[:, x].any():
                    continue
                y = self._edge(s, m, x)
                below = int(y) + 1
                g = np.flatnonzero(land_of[below:, x])
                lid = ids[land_of[below + g[0], x] - 1] if len(g) else None
                land, mat = (float(below + g[0]), self.mat.get(lid)) if len(g) else (min(self.h - 1.0, y + DRIP_REACH * self.sw), None)
                if land - y < 60 * self.sw or people[int(y):int(land) + 1, x].any() or warm[int(y):int(land) + 1, x].any():
                    continue
                used.append(x)
                rel = np.cumsum(rng.lognormal(math.log(rng.uniform(13, 27)), .55, 80)) - 70
                out.append({"id": s["id"], "x": float(x), "y": y, "land": land, "land_id": lid, "mat": mat, "rel": rel[rel < self.n].astype(np.float32),
                            "size": float(rng.uniform(.8, 1.2)), "splash": [self._parts(rng) for _ in range(4)]})
        return out

    def _tip_drops(self):
        """The study's leaf tips, each with its own rhythm from the seed. A drop is let go only while its tip is really there, from its
        first swelling to the moment it falls."""
        out = []
        for i, t in enumerate(self.scene.get("tips") or []):
            rng = np.random.default_rng([self.seed, 16, i])
            found = np.asarray(t["found"], bool)
            near = self._depth_at(0, t["x"], t["y"]) if self.cal is not None else float(np.clip((t["y"] / self.h - .72) / .26, 0, 1))
            rel = np.cumsum(rng.lognormal(math.log(rng.uniform(22, 42)), .4, 40)) - 60
            good = []
            for r0 in rel[rel < self.n]:
                a, b = max(0, int(r0)), min(len(found) - 1, int(r0) + SWELL)
                if b >= a and found[a:b + 1].all():
                    good.append(float(r0))
            out.append({"x": float(t["x"]), "y": float(t["y"]) + self.sw, "near": near, "fall": float(rng.uniform(30, 74)) * (.8 + .5 * near),
                        "r": float(rng.uniform(2.1, 3.1)) * (.9 + .5 * near), "rel": np.array(good, np.float32), "track": np.asarray(t["track"], np.float32)})
        return out

    def _wet(self):
        """How much darker and richer each soaked surface is, on frame 0, by what it is made of. It is one still picture carried with
        the camera, so it can never flicker. Nothing dry, in front or under standing water is touched; no rain, no wet. A moving thing
        is not left out here (the ground it stood on in frame 0 is as wet as the rest): draw() keeps the wet off it where it is each frame."""
        strength = min(1.0, self.s["amount"])
        if strength <= 0:
            return None
        gain = np.ones((self.h, self.w), np.float32)
        blocked = self._union(("dry", "front")) | self.water0
        size = int(5 * self.sw) * 2 + 1
        for s in self.shapes:
            if s["kind"] != "ground":
                continue
            m = _poly_mask(self.w, self.h, s["points"]) & ~blocked
            inner = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(min(size, 11) | 1))) > 0
            soft = _blur(inner.astype(np.float32), 4 * self.sw) * m
            gain = np.minimum(gain, 1 - soft * WET[self.mat.get(s["id"], "earth")] * strength)
        return gain if (gain < 1).any() else None

    # ---- Phase C: distance, the wet look and the followed masks (none of it runs without a vision result)
    def _calibrate(self):
        """The depth's range over where drops land, on frame 0 (5th to 95th per cent). None when it is flat there: the height in the frame
        then stays the measure of distance, as before."""
        near0 = self._near(0)
        vals = [near0[ys.astype(np.int32), xs.astype(np.int32)] for xs, ys, _ in self.pools.values()]
        if not vals:
            return None
        v = np.concatenate(vals)
        lo, hi = float(np.percentile(v, 5)), float(np.percentile(v, 95))
        return (lo, hi) if hi - lo >= .05 else None

    def _nu(self, near):
        """Depth -> nearness over the landing surfaces, 0 far to 1 near."""
        if self.cal is None:
            return np.clip(near, 0, 1)
        lo, hi = self.cal
        return np.clip((near - lo) / (hi - lo), 0, 1)

    def _depth_at(self, f, x, y):
        """How near a point is, 0 far to 1 near: from the depth when there is one, else from its height in the frame (Phase B's measure)."""
        if self.cal is None:
            return float(np.clip((y - .7 * self.h) / (.3 * self.h), 0, 1))
        return float(self._nu(_samp(self._near(f), np.float32(x), np.float32(y))))

    def _pool_weights(self):
        """Per landing shape, how likely each of its points is to take a drop: a far pixel covers more ground, so it takes more. The count of
        landings is unchanged; only where they fall changes."""
        if self.cal is None:
            return None
        near0, out = self._near(0), {}
        for sid, (xs, ys, _) in self.pools.items():
            nu = self._nu(near0[ys.astype(np.int32), xs.astype(np.int32)])
            w = 1 / (DENSITY_EPS + nu) ** 2
            w = np.minimum(w, DENSITY_CAP * float(w.min()))
            out[sid] = (w / w.mean()).astype(np.float64)
        return out

    def _sky(self):
        """The sky's colour, once per take from the first frame (so it cannot flicker): the brightest of what is far, high and in no shape;
        with no sky in view, the brightest of the upper half, made half grey (overcast light). It reads the depth as it is, never filled
        in, and leaves out everyone, cut out or not: someone in white against the sky is not the sky."""
        if self.first is None:
            return np.array([150.0, 155.0, 165.0], np.float32)
        f0 = self.first.astype(np.float32)
        h, w = self.h, self.w
        shapes = np.zeros((h, w), bool)
        for s in self.shapes:
            shapes |= self._shape0(s)
        if self.cut:
            shapes |= self._A(0) > FAINT
        top = np.zeros((h, w), bool)
        top[:int(h * .4)] = True
        cand = top & ~shapes & (self.vis.near(0) < SKY_NEAR)
        if cand.sum() >= .005 * h * w:
            px = f0[cand]
            lum = px.mean(1)
            return px[lum >= np.percentile(lum, 70)].mean(0).astype(np.float32)
        px = f0[:h // 2].reshape(-1, 3)
        lum = px.mean(1)
        c = px[lum >= np.percentile(lum, 90)].mean(0)
        return (c + (c.mean() - c) * .5).astype(np.float32)

    def _sheen(self):
        """How much of the sky's colour each soaked surface shows on frame 0 (Schlick's Fresnel: little near, much at grazing angles far
        away), by what it is made of. One still map carried with the camera, as the wet look is. Never on Dry, In front, water or a person."""
        strength = min(1.0, self.s["amount"])
        if strength <= 0:
            return None
        blocked = self._union(("dry", "front")) | self.water0 | self._people0(self.cut)
        size = int(5 * self.sw) * 2 + 1
        S = np.zeros((self.h, self.w), np.float32)
        for s in self.shapes:
            if s["kind"] != "ground":
                continue
            m = _poly_mask(self.w, self.h, s["points"]) & ~blocked
            inner = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(min(size, 11) | 1))) > 0
            soft = _blur(inner.astype(np.float32), 4 * self.sw) * m
            S = np.maximum(S, soft * SHEEN.get(self.mat.get(s["id"], "earth"), .6))
        S = np.clip(S * _fresnel(self._nu(self._near(0))) * strength * (.65 + .35 * self.noise), 0, SHEEN_MAX).astype(np.float32)
        return S if (S > 0).any() else None

    def _stand(self, hide, people):
        """What stands in front this frame (anything hidden, and the people grown a little), and a soft 0..1 'clear of it' that is 0 on it."""
        grown = np.asarray(Image.fromarray(people.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(max(3, int(round(9 * self.sw)) | 1)))) > 0
        stand = hide | grown
        return stand, (1 - _blur(stand.astype(np.float32), 1.6 * self.sw)) * ~stand

    def _sheen_map(self, f):
        """The sheen in frame f before anything standing in front is taken out, or None."""
        if self._rebuild:
            return self._ground_maps(f)[0] if self.wetlook else None
        if self.sheen0 is None:
            return None
        return self.sheen0 if self.still else _carry_map(self.sheen0, self.path[min(f, len(self.path) - 1)], 0.0)

    def sheen_at(self, f, hide=None, people=None):
        """The sheen in frame f (0 to SHEEN_MAX), or None: carried with the camera, and nothing wherever something stands in front."""
        S = self._sheen_map(f)
        if S is None:
            return None
        if hide is None:
            hide, _, _, people = self._hide(f)
        return S * self._stand(hide, people)[1]

    def _ground_maps(self, f, hide=None, people=None):
        """Phase C.3: the sheen and the wet look's gain in frame f, made from that frame's followed Ground masks (less that frame's
        water, and what stands in front and the people in it: `hide` and `people` as draw has them) the way _sheen and _wet make them on
        frame 0: the same erosion, blur and weights by material, with Fresnel from that frame's depth. Used only when the camera's path
        failed its check: a frame-0 map carried by it lay a refused Path's sky colour on the near tea bush in the arc (frames 80 to 115,
        up to 27 levels brighter, in a band with straight sides). A Ground shape with no followed mask in frame f gets neither.
        -> (sheen or None, gain or None), kept for the frame being drawn."""
        if self._gm is not None and self._gm[0] == f:
            return self._gm[1]
        if hide is None:
            hide, _, _, people = self._hide(f)
        strength = min(1.0, self.s["amount"])
        S, gain = np.zeros((self.h, self.w), np.float32), np.ones((self.h, self.w), np.float32)
        water = self._water_masks(f)
        off = (np.logical_or.reduce(water) if water else np.zeros((self.h, self.w), bool)) | hide | people
        size = int(5 * self.sw) * 2 + 1
        for s in self.shapes:
            m = self._filled_mask(s["id"], f) if s["kind"] == "ground" and strength > 0 else None
            if m is None:
                continue
            m = m & ~off
            inner = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(min(size, 11) | 1))) > 0
            soft = _blur(inner.astype(np.float32), 4 * self.sw) * m
            mat = self.mat.get(s["id"], "earth")
            S = np.maximum(S, soft * SHEEN.get(mat, .6))
            gain = np.minimum(gain, 1 - soft * WET[mat] * strength)
        if self.wetlook:
            S = np.clip(S * _fresnel(self._nu(self._near(f))) * strength * (.65 + .35 * self.noise), 0, SHEEN_MAX).astype(np.float32)
        out = (S if self.wetlook and (S > 0).any() else None, gain if (gain < 1).any() else None)
        self._gm = (f, out)
        return out

    def _on(self, sid, f, x, y):
        """Is a carried point still on its shape in frame f? Yes where the shape has no followed mask, unless the camera's path failed
        its check and the shape is Ground or Water: then nobody knows where it is (arc: the refused Puddle's splashes, moved by the
        failed path, landed on the near bush)."""
        if self.vis is None:
            return True
        m = self._filled_mask(sid, f)
        if m is None:
            return not (self._rebuild and self._kind(sid) in ("ground", "water"))
        return bool(m[min(self.h - 1, max(0, int(y))), min(self.w - 1, max(0, int(x)))])

    def _kind(self, sid):
        return next((s["kind"] for s in self.shapes if s["id"] == sid), None)

    def _around(self, sid, f, drawn=None):
        """A person's followed mask in the frames either side: a mask missing for one frame never lets rain onto them. A mask too large
        for them (against `drawn`, the drawn area: it spilled onto the ground) does not count; a small one does (they are half out of the
        frame, or half hidden), as a small mask never takes protection away."""
        m = np.zeros((self.h, self.w), bool)
        for g in (f - 1, f + 1):
            got = self.vis.mask(sid, g)
            if got is not None and (drawn is None or int(got.sum()) <= PERSON_SIZE[1] * drawn):
                m |= got
        return m

    def _small(self, s, f):
        """A person's followed mask in frame f when it is too small to be believed alone (under PERSON_SIZE[0] of the drawn area: they are
        walking out of the frame, or SAM kept only their head), else None. It is kept dry with whatever else keeps them dry."""
        m = self.vis.mask(s["id"], f)
        return m if m is not None and int(m.sum()) < PERSON_SIZE[0] * self._drawn_area(s) else None

    def _drawn_area(self, s):
        sid = s["id"]
        if sid not in self._drawn:
            self._drawn[sid] = int(_poly_mask(self.w, self.h, s["points"]).sum())
        return self._drawn[sid]

    def _person(self, s, f):
        """A person (In front without the Camera tick, or Moving) in frame f with followed masks -> (mask or None, area kept dry).
        SAM's outline alone is never trusted with a person: it can leave out an arm, an umbrella or the legs, or come back empty while
        they stand there. So a mask of an unbelievable size against the drawn shape counts as lost (None, and the area is the drawn
        shape carried with the camera, as in Phase B). Otherwise the area is the mask, with the drawn shape moved as far as the mask
        moved, and with the drawn shape where it was drawn too while the mask has not left it. A mask too small to be believed alone is
        still kept dry, with the carried shape: on a camera move whose path failed the carried shape is in the wrong place."""
        sid = s["id"]
        rel = self._from_at(f, s.get("at_f", 0)) if s["kind"] == "moving" else self._M(sid, f)
        carried = _poly_mask(self.w, self.h, carry(rel, s["points"]))
        m = self.vis.mask(sid, f)
        drawn = self._drawn_area(s)
        if m is not None:
            a = int(m.sum())
            if not PERSON_SIZE[0] * drawn <= a <= PERSON_SIZE[1] * drawn:
                m = None
        if m is None:
            small = self._small(s, f)
            return None, carried if small is None else carried | small
        ys, xs = np.nonzero(m)
        cy, cx = np.nonzero(carried)
        area = m.copy()
        if len(cx):
            d = (float(xs.mean() - cx.mean()), float(ys.mean() - cy.mean()))
            area |= _poly_mask(self.w, self.h, carry(rel, s["points"]) + np.asarray(d))
            if int((m & carried).sum()) >= .5 * len(xs):
                area |= carried
        return m, area

    def _water_masks(self, f, only=None, filled=True):
        """Where each Water shape is in frame f: its followed mask (filled in behind the cut shapes unless `filled` is off), else its
        polygon carried with the camera (not on a failed path). `only`: just the ponds, or just the puddles."""
        out = []
        for s in self.shapes:
            if s["kind"] == "water" and (only is None or self.bodies[s["id"]]["is"] == only):
                m = None if self.vis is None else self._filled_mask(s["id"], f) if filled else self.vis.mask(s["id"], f)
                if m is None and self._rebuild:
                    continue
                out.append(m if m is not None else _poly_mask(self.w, self.h, carry(self._M(s["id"], f), s["points"])))
        return out

    def _hide_vision(self, f, rgb):
        """_hide with followed masks: In front and Roof are their masks where followed, Moving its mask when its size is believable (else
        its colours, as before), Dry always its carried polygon. A person is their mask this frame and in the frames either side.
        Someone cut out is in none of it (rain falls unbroken behind them): for a Moving one, only where it is. A hole they leave in
        what is followed is filled in. Dry stays in both what hides the rain and what blocks a landing, beside them too: nothing ever
        opens it."""
        block = np.zeros((self.h, self.w), bool)
        out = np.zeros((self.h, self.w), bool)
        people = np.zeros((self.h, self.w), bool)
        found = {}
        for s in self.shapes:
            k, sid = s["kind"], s["id"]
            if sid in self.cut:
                hit = self._cut_found(sid, f) if k == "moving" else None
                if hit:
                    found[sid] = hit
            elif k == "front" and not s.get("anchor"):
                m = self._person(s, f)[1] | self._around(sid, f, self._drawn_area(s))
                people |= m
                out |= m
                block |= m
            elif k in ("dry", "front", "roof"):
                m = self._filled_mask(sid, f) if k != "dry" else None
                if m is None:
                    m = _poly_mask(self.w, self.h, carry(self._M(sid, f), s["points"]))
                out |= m
                if k != "roof":
                    block |= m
            elif k == "moving":
                got, area = self._person(s, f)
                if got is not None:
                    ys, xs = np.nonzero(got)
                    found[sid] = {"left": int(xs.min()), "right": int(xs.max()), "top": int(ys.min()), "bottom": int(ys.max()),
                                  "cx": float(xs.mean()), "cy": float(ys.mean()), "area": int(len(xs))}
                    m = area
                else:
                    model = self.models.get(sid)
                    rel = self._from_at(f, s.get("at_f", 0))
                    hit = find_moving(rgb, model, rel) if rgb is not None and model is not None else None
                    if hit:
                        found[sid] = hit
                        m = _poly_mask(self.w, self.h, np.asarray(s["points"], float) + [hit["cx"] - model["cx"], hit["cy"] - model["cy"]])
                    else:
                        q = np.asarray(s["points"], float)
                        c = q.mean(0)
                        m = _poly_mask(self.w, self.h, carry(rel, c + (q - c) * 1.7))
                    small = self._small(s, f)
                    if small is not None:
                        m = m | small
                m = m | self._around(sid, f, self._drawn_area(s))
                out |= m
                block |= m
                people |= m
        return out, block, found, people

    def _reflect(self, f, rgb, base, water, stand, clear, RX, RY):
        """Standing water mirrors what is above its waterline (a planar mirror), darkened, bent by the ripples and blurred more away from
        the line, and more at grazing angles (Fresnel). Nothing is drawn over a person or anything in front. Puddles only (`water` is
        theirs): a pond already shows its own. The line is the top of the water. Someone cut out leaves a hole in the water as it was
        followed. In the columns they cover the line is where their feet meet the water: one row for each of them, near the lowest of the rows
        their hole in the water reaches below the bank, as the water is flat. Taken column by column it flipped between their feet and
        the far bank wherever water showed above part of them (a toe past the leg, the gap between two legs), and the water under them
        changed by 30 levels from frame to frame. Everywhere else the line is the bank's, as followed, carried straight across where
        their hole was filled in and smoothed on its own, up to their edge: smoothed together with their feet, the drop to their feet
        reached past their sides, and the water there had no reflection."""
        sw = self.sw
        masks = self._water_masks(f, "puddle", filled=False)
        full = self._water_masks(f, "puddle") if self.cut else masks
        inside = np.logical_or.reduce(full) if full else np.zeros((self.h, self.w), bool)
        m = water * clear * inside   # the water itself, never its softened rim on the bank above the line
        r, b = max(1, int(round(15 * sw))), max(1, int(round(7 * sw)))

        def tops(water_masks):
            top = np.full(self.w, np.inf)
            for wm in water_masks:
                cols = np.flatnonzero(wm.any(0))
                if len(cols):
                    top[cols] = np.minimum(top[cols], wm[:, cols].argmax(0))
            return top

        def smooth(top):
            cols = np.flatnonzero(np.isfinite(top))
            out = np.interp(np.arange(len(top)), cols, top[cols])  # a column with no water takes its neighbours' line
            out = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(out, r, mode="edge"), 2 * r + 1), axis=1)
            return np.convolve(np.pad(out, b, mode="edge"), np.ones(2 * b + 1) / (2 * b + 1), mode="valid")

        bank = tops(full)
        if not np.isfinite(bank).any():
            return base
        if not self.cut:
            line = smooth(bank)
        else:
            feet, covers = tops(masks), ((self._A(f) > .5) & inside).any(0)
            beside = np.where(covers | (bank != feet), np.inf, bank)   # where the fill moved the top of the water it is a guess, and it
            line = smooth(beside if np.isfinite(beside).any() else bank)   # may bulge above the bank, beside them as well as behind them
            cols, least = np.flatnonzero(covers), max(1, int(round(COVER * sw)))
            for run in np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1):
                below = feet[run][np.isfinite(feet[run]) & (feet[run] > bank[run] + .5)]
                if len(below) >= least:   # else they do not stand in it, and nothing says where their feet are
                    line[run] = float(np.sort(below)[int(.9 * (len(below) - 1))])   # near their lowest point, a row it really reaches: the middle of a slanting shin wandered
        ys, xs = np.nonzero(m > .003)
        keep = ys >= line[xs] - .5   # below the line: the picture above it is what the water shows
        ys, xs = ys[keep], xs[keep]
        if not len(xs):
            return base
        yl = line[xs]
        wv = water[ys, xs]
        dx, dy = REFL_RIPPLE * RX[ys, xs] * wv, REFL_RIPPLE * RY[ys, xs] * wv
        ym = 2 * yl - 1 - ys   # a mirror on the line between the bank's last row (yl - 1) and the water's first (yl)
        src = rgb.astype(np.float32)
        acc = np.zeros((len(xs), 3), np.float32)
        for k in (-1, 0, 1):
            sy = np.minimum(ym - dy + k * (1 + .04 * np.abs(ys - yl)) * sw, yl - 1).astype(np.float32)   # only what is above the line
            sx = (xs + dx).astype(np.float32)
            for c in range(3):
                acc[:, c] += _samp(src[..., c], sx, sy)
        refl = acc / 3
        refl[ym < 0] = self.sky
        nu = self._nu(_samp(self._near(f), xs.astype(np.float32), ys.astype(np.float32)))
        a = (m[ys, xs] * np.clip(.12 + .8 * _fresnel(nu), .12, .7))[:, None]
        base[ys, xs] = base[ys, xs] * (1 - a) + refl * REFL_DARK * a
        return base

    def _vouched(self, f):
        """Can the people check speak for frame f? It measures where the map says the people are, so only where that is known: before a
        cut, and where every person on the map is followed by a believed mask or the camera's path holds (it failed its check nowhere,
        and the frame comes before its first lost one). None when nobody is on the map. Temple pond S01 t4, 2026-11-25: after its cut at
        frame 70 Latha's protection was her drawn shape carried by a path that had lost the take, and the check, measuring there, said 0.
        Someone cut out is where their own outline says in every frame, so only the others are asked about."""
        persons = [s for s in self.shapes if _is_person(s)]
        if not persons:
            return None
        if self.cut_at is not None and f >= self.cut_at:
            return False
        persons = [s for s in persons if s["id"] not in self.cut]
        if not persons or self.trusted_to is None or f < self.trusted_to:
            return True
        return self.vis is not None and all(self._person(s, f)[0] is not None for s in persons)

    def _people_check(self, people, out, rgb, meant=None, f=0):
        """How much the finished frame differs from the take on a person, deep inside them (3 px at 544 wide from their edge), in grey
        levels: rain, splashes, ripples, the wet look, a reflection, anything. 0 is right; the drops on a moving hand (`meant`) are drawn
        there on purpose and are left out. With someone cut out, they are meant only near their own hand (_by_hand): further away, on
        anyone, they are rain on a person. A frame counts when it is more than PEOPLE_TOL. A frame the check cannot vouch for is counted
        apart (people_unvouched, from people_unvouched_from), and with no frame measured after one it could not vouch for, people_max is
        None, never 0. people_checked counts the frames it measured: a person too small to keep a core, or out of the frame, is not.
        What it measures is the area kept dry for the people (their believed mask, or their drawn shape on a path that held): 0 says
        that area was not touched, and a person the owner marked In front who walks out of their shape is not in it (mark them Moving).
        Of someone cut out it measures the pixels that are all theirs (SOLID), never their first outline, which holds background too,
        where the rain belongs. 0 there says their pixels came back as they were, not that their outline is right.
        Only measured: it never changes a pixel."""
        c, ok = self.check, self._vouched(f)
        if ok is False:
            c["people_unvouched"] += 1
            c["people_unvouched_from"] = f if c["people_unvouched_from"] is None else min(c["people_unvouched_from"], f)
            if not c["people_checked"]:
                c["people_max"] = None
            return
        r = max(1, int(round(3 * self.sw)))
        core = np.asarray(Image.fromarray(people.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(2 * r + 1))) > 0
        if self.cut:
            core |= self._A(f) >= SOLID
        if meant is not None:
            core &= ~meant
        if not core.any():
            return
        c["people_checked"] += int(bool(ok))
        v = int(np.abs(out[core].astype(np.int16) - np.asarray(rgb)[core].astype(np.int16)).max())
        c["people_max"] = max(c["people_max"] or 0, v)
        c["people_frames"] += int(v > PEOPLE_TOL)

    def _M(self, sid, f):
        p = self.own.get(sid, self.path)
        return p[min(f, len(p) - 1)]

    def _from_at(self, f, at):
        """The camera's move from the frame a moving shape was drawn on to frame f."""
        last = len(self.path) - 1
        return np.vstack([self.path[min(f, last)], [0, 0, 1]]) @ np.linalg.inv(np.vstack([self.path[min(at, last)], [0, 0, 1]]))

    def _hide(self, f, rgb=None):
        """What stands in front of the rain in frame f, where nothing may land, what was found of each moving thing, and where the
        people are (never rained on). A moving thing not found this frame is kept out of all of it, over a wider zone."""
        if self.vis is not None:
            return self._hide_vision(f, rgb)
        block = np.zeros((self.h, self.w), bool)
        out = np.zeros((self.h, self.w), bool)
        people = np.zeros((self.h, self.w), bool)
        found = {}
        for s in self.shapes:
            if s["kind"] in ("dry", "front", "roof"):
                m = _poly_mask(self.w, self.h, carry(self._M(s["id"], f), s["points"]))
                out |= m
                if s["kind"] != "roof":
                    block |= m
                if s["kind"] == "front" and not s.get("anchor"):
                    people |= m
            elif s["kind"] == "moving":
                model = self.models.get(s["id"])
                rel = self._from_at(f, s.get("at_f", 0))
                hit = find_moving(rgb, model, rel) if rgb is not None and model is not None else None
                if hit:
                    found[s["id"]] = hit
                    m = _poly_mask(self.w, self.h, np.asarray(s["points"], float) + [hit["cx"] - model["cx"], hit["cy"] - model["cy"]])
                else:
                    q = np.asarray(s["points"], float)
                    c = q.mean(0)
                    m = _poly_mask(self.w, self.h, carry(rel, c + (q - c) * 1.7))
                out |= m
                block |= m
                people |= m
        return out, block, found, people

    # ---- what happens in a frame
    def observe(self, f, rgb):
        """Write down what lands in frame f that needs the frame's own pixels: soft touches on a roof, drops on a moving hand."""
        rng = np.random.default_rng([self.seed, 2, int(f)])
        hide, block, found, _ = self._hide(f, rgb)
        self.moved[f] = found
        k = K * self.s["splashes"] * self.s["amount"]
        no = _blur(block.astype(np.float32), MARGIN * self.sw * .5) > .04  # a landing stays off anything solid in this frame
        hits = []
        for sid, (xs, ys, kind) in self.pools.items():
            if kind != "roof":
                continue
            for i in rng.integers(0, len(xs), rng.poisson(len(xs) / (self.sw ** 2) / 14000 * k * .6)):
                x, y = float(xs[i]), float(ys[i])
                cx, cy = carry(self._M(sid, f), [(x, y)])[0]
                if 0 <= int(cy) < self.h and 0 <= int(cx) < self.w and not no[int(cy), int(cx)] and self._on(sid, f, cx, cy):
                    hits.append({"id": sid, "x": x, "y": y, "b": rng.uniform(.6, 1)})
        hand = []
        for sid, h in found.items():
            drops = []
            for _ in range(rng.poisson(.012 * math.sqrt(h["area"]) * k)):
                drops.append({"id": sid, "dx": rng.uniform(h["left"] + 2, max(h["left"] + 3, h["right"] - 2)) - h["cx"], "dy": h["top"] + rng.uniform(1, 6) - h["cy"],
                              "b": rng.uniform(.7, 1), "parts": rng.uniform([-3.5, -5.6], [3.5, -1.9], (int(rng.integers(4, 8)), 2)).tolist()})
            if self.cut and drops:   # with nobody cut out, as in Phase C
                cols, tops = self._hand_tops(sid, f, h)
                for e in drops if len(cols) else ():
                    i = int(np.abs(cols - (h["cx"] + e["dx"])).argmin())   # its own column, or the nearest one the hand is in
                    x = h["cx"] + e["dx"]
                    e["dx"], e["dy"] = (x if abs(cols[i] - x) <= .5 else float(cols[i])) - h["cx"], e["dy"] + float(tops[i]) - h["top"]
            hand += drops
        self.events[f] = {"hits": hits, "hand": hand}
        for old in [g for g in self.events if g < f - LIFE]:
            del self.events[old]
            self.moved.pop(old, None)

    @staticmethod
    def _parts(rng):
        """How one splash breaks: its brightness, size and the six droplets of its crown."""
        return {"b": float(rng.uniform(.7, 1)), "size": float(rng.uniform(.75, 1.3)), "sx": rng.uniform(-1.8, 1.8, 3).tolist(), "sy": rng.uniform(1.0, 2.7, 3).tolist(),
                "ang": (rng.uniform(0, 2 * np.pi) + np.arange(6) * np.pi / 3 + rng.uniform(-.3, .3, 6)).tolist(),
                "up": rng.uniform(1.5, 3.6, 6).tolist(), "out": rng.uniform(.8, 1.7, 6).tolist()}

    def _land(self, F):
        """Where near drops land in frame F, by what each surface is made of. It depends only on (seed, F), so a preview of one frame is
        that frame of the full run."""
        got = self.landings.get(F)
        if got is not None:
            return got
        rng = np.random.default_rng([self.seed, 14, int(F) + 1000])
        k = self.s["amount"] * self.s["splashes"]
        groups = {}
        for sid, (xs, ys, kind) in self.pools.items():
            if kind != "roof":
                groups.setdefault(self.mat.get(sid, "earth"), []).append((sid, xs, ys))
        out = []
        for mat in ("plants", "earth", "stone", "water"):  # a fixed order: the same seed gives the same landings
            rows = groups.get(mat)
            if not rows:
                continue
            total = sum(len(xs) for _, xs, _ in rows)
            rate = IMPACTS * k * self.area if mat == "plants" else total / (self.sw ** 2) / LAND_EVERY[mat] * k
            cdf = None
            if self.pool_w is not None:  # with depth: the same count, more of it far away
                cdf = self._cdfs.get(mat)
                if cdf is None:
                    cdf = self._cdfs[mat] = np.cumsum(np.concatenate([self.pool_w[sid] for sid, _, _ in rows]))
            for _ in range(rng.poisson(rate)):
                pick = int(rng.integers(0, total)) if cdf is None else min(total - 1, int(np.searchsorted(cdf, rng.random() * cdf[-1], side="right")))
                for sid, xs, ys in rows:
                    if pick < len(xs):
                        out.append(dict(self._parts(rng), id=sid, x=float(xs[pick]), y=float(ys[pick]), mat=mat))
                        break
                    pick -= len(xs)
        self.landings[F] = out
        for old in [g for g in self.landings if g < F - BACK - 6]:
            del self.landings[old]
        return out

    def landed(self, f, hide, block):
        """The landings drawn in frame f: (landing, x, y, age) for each drop that has reached a surface not covered this frame."""
        out = []
        for back in range(BACK):
            F = f - back
            for e in self._land(F):
                lx, ly = carry(self._M(e["id"], f), [(e["x"], e["y"])])[0]
                if 0 <= int(ly) < self.h and 0 <= int(lx) < self.w and not hide[int(ly), int(lx)] and not block[int(ly), int(lx)] and self._on(e["id"], f, lx, ly):
                    out.append((e, lx, ly, back))
        return out

    def _gust(self, f):
        return (.27 + .07 * math.sin(f / 24 * 1.6) + .035 * math.sin(f / 24 * 4.1 + 1)) * self.s["wind"]

    def wet_at(self, f):
        """The soaked surfaces' gain in frame f, or None when nothing is wet."""
        if self._rebuild:
            return self._ground_maps(f)[1]
        if self.wet0 is None:
            return None
        return self.wet0 if self.still else _carry_map(self.wet0, self.path[min(f, len(self.path) - 1)], 1.0)

    def _rim(self, masks):
        m = np.logical_or.reduce(masks) if masks else np.zeros((self.h, self.w), bool)
        return _blur(m.astype(np.float32), 1.6 * self.sw) if m.any() else None

    def water_at(self, f):
        """Where standing water is in frame f, softened at its rim: ripples live only there."""
        if self.vis is not None:
            return self._rim(self._water_masks(f))
        m = np.zeros((self.h, self.w), bool)
        for s in self.shapes:
            if s["kind"] == "water":
                m |= _poly_mask(self.w, self.h, carry(self._M(s["id"], f), s["points"]))
        return _blur(m.astype(np.float32), 1.6 * self.sw) if m.any() else None

    def draw(self, f, rgb, look=None):
        """Frame f with the rain on it. observe(f, rgb) comes first."""
        # `look` (Weather and light, plan 26.6 step 7): left out, every line below runs as it did at 2c7a400 and the frame is uint8.
        # Given, the frame comes back as float32, before its rounding, so a graded night is not cut to 8 bits on the way through
        if look is not None:
            _look_now(look)
        w, h, sw = self.w, self.h, self.sw
        hide, block, found, people = self._hide(f, rgb)
        behind = 1 - _blur(hide.astype(np.float32), 1.0 * sw)
        grown = np.asarray(Image.fromarray(people.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(max(3, int(round(9 * sw)) | 1)))) > 0
        clear = (1 - _blur(grown.astype(np.float32), 1.6 * sw)) * ~people  # never over a person, whatever passes in front: the soft edge lies outside them
        gust = self._gust(f)
        phase = .5 + .5 * math.sin(f / 24 * .55)  # two soft fields fade into each other: rain thickens and thins without a sheet sliding by
        one = np.roll(np.roll(self.noise, int(f * .9 * sw), 1), int(f * .5 * sw), 0)
        two = np.roll(np.roll(self.noise2, int(f * .6 * sw), 1), int(f * .8 * sw), 0)
        sheet = .78 + .34 * (one * phase + two * (1 - phase))
        near_f = self._near(f) if self.wetlook else None  # Phase C: a layer falls behind whatever is nearer than it
        total = np.zeros((h, w), np.float32)
        for idx, d in enumerate(self.layers):
            if not len(d["x"]):
                continue
            y = (d["y"] + d["v"] * f) % (h * 1.25) - h * .12
            g = gust * d["lean"]
            x = (d["x"] + d["lean"] * d["v"] * self.blown[min(f, len(self.blown) - 1)]) % (w * 1.35) - w * .18
            t = np.linspace(0, 1, d["m"]).astype(np.float32)
            shape = np.clip(t / .16, 0, 1) * np.clip((1 - t) / .16, 0, 1) * (.8 + .2 * t)  # a real exposure: even along its length, soft at both ends
            px = x[:, None] + (g * d["l"])[:, None] * t
            py = y[:, None] + d["l"][:, None] * t
            im = _splat(w, h, px, py, d["a"][:, None] * shape * np.clip(d["m"] / d["l"][:, None] * .55, .5, 1.5))
            im = _blur(im, d["blur"]).clip(0, 1) * sheet
            if near_f is not None and (idx == 0 or not self.s["in_front"]):  # the owner's Rain passes in front keeps the nearer rain in front
                im = im * (1 - _smoothstep(LAYER_Z[idx] - Z_SOFT, LAYER_Z[idx] + Z_SOFT, near_f)).astype(np.float32)
            # the far rain falls behind everything solid; the nearer rain, when it passes in front, crosses all but the people
            total += im * (clear if self.s["in_front"] and idx >= 1 else behind)
        total = (1 - np.exp(-total * 1.12)).clip(0, .46).astype(np.float32)  # many streaks crossing never add up to a white spark
        xs, ys, vs = [], [], []
        add = lambda a, b, c: (xs.append(np.ravel(a)), ys.append(np.ravel(b)), vs.append(np.ravel(c)))
        wet = ([], [], [])  # hanging drops: their ring shares one weight among its points, so it cannot pile up to a white dot
        drop = lambda a, b, c: (wet[0].append(np.ravel(a)), wet[1].append(np.ravel(b)), wet[2].append(np.ravel(c)))
        soft = ([], [], [])  # hits on a roof, drawn apart and held faint however many land together: the fix for the hail
        mine = ([], [], [])  # drops on a moving hand: the only water drawn on a person
        on_hand = lambda a, b, c: (mine[0].append(np.ravel(a)), mine[1].append(np.ravel(b)), mine[2].append(np.ravel(c)))
        whose = []   # the hand each part of `mine` belongs to
        th = np.linspace(0, 2 * np.pi, 22, endpoint=False)
        RX, RY, HL = np.zeros((h, w), np.float32), np.zeros((h, w), np.float32), np.zeros((h, w), np.float32)  # ripples: water only
        LY = np.zeros((h, w), np.float32)  # a leaf dipping and springing back
        def clear_of_people(x_, y_):
            return 0 <= int(y_) < h and 0 <= int(x_) < w and not people[int(y_), int(x_)]

        def free(x_, y_):  # a near drop in the air: never over a person, and behind solid things unless the rain passes in front
            return clear_of_people(x_, y_) and (self.s["in_front"] or not hide[int(y_), int(x_)])

        def stroke(put, x, y, dx, dy, v):  # a thrown droplet is a short unbroken stroke along its flight, never a one-pixel white dot
            n = max(3, int(math.hypot(dx, dy) * .6 / .7) + 2)
            tail = np.linspace(0, 1, n)
            put(x - dx * tail * .6, y - dy * tail * .6, v * (1 - tail * .7))

        def streak(put, x, y, ln, lean, v):  # a falling drop: one solid line, one sample to the pixel, so it cannot break into dots
            tt = np.linspace(0, 1, max(4, int(ln / .7) + 1))
            put(x - lean * ln * tt, y - ln * tt, v * (1 - tt * .75))

        def grid(cx, cy, rx, ry):
            x0, x1 = max(0, int(cx - rx)), min(w, int(cx + rx) + 2)
            y0, y1 = max(0, int(cy - ry)), min(h, int(cy + ry) + 2)
            if x0 >= x1 or y0 >= y1:
                return None
            yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
            return (slice(y0, y1), slice(x0, x1)), xx - cx, yy - cy

        def dip(cx, cy, sig, amt):  # a leaf pushed down by a drop: the picture itself moves, then springs back
            if abs(amt) < .03:
                return
            q = grid(cx, cy, sig * 2.6 + 1, sig * 2.6 + 1)
            if q:
                LY[q[0]] += amt * np.exp(-(q[1] ** 2 + q[2] ** 2) / (2 * sig * sig))

        def ripple(cx, cy, r, amt):  # one thin ring on water: it bends what is under it, with a faint lit crest
            q = grid(cx, cy, r + 5, RIPPLE_FLAT * r + 3)
            if not q:
                return
            ex, ey = q[1], q[2] / RIPPLE_FLAT
            rr = np.sqrt(ex * ex + ey * ey) + 1e-3
            u = (rr - r) / 1.25
            wave = amt * u * np.exp(-u * u)
            RX[q[0]] += wave * ex / rr
            RY[q[0]] += wave * ey / rr * RIPPLE_FLAT
            HL[q[0]] += np.maximum(wave, 0) * .15

        def splash(e, lx, ly, age, depth, scale=1.0):
            """A drop meeting a surface, by what the surface is: standing water throws a clear crown and spreads a ring; stone throws a
            small crown; damp earth soaks it up with one dull fleck; a leaf takes it with a quick flick."""
            b, mat = e["b"], e["mat"]
            if mat in ("water", "stone"):
                k = ((1.1 + 1.0 * depth) if mat == "water" else (.8 + 1.2 * depth)) * e["size"] * sw * scale
                if mat == "water" and age < 14:
                    ripple(lx, ly, (1.5 + age * 1.3) * k, 1.05 * b * (1 - age / 14) ** 1.3 * sw * scale)
                if age == 0:
                    stroke(add, lx, ly - 2.6 * k, 0, 5.2 * k, (.54 if mat == "water" else .44) * b)
                elif age <= 3:
                    for ang, up, ou in zip(e["ang"], e["up"], e["out"]):
                        bx, by = lx + math.cos(ang) * 1.6 * k, ly + .3 * math.sin(ang) * 1.6 * k
                        vx, vy = math.cos(ang) * ou * k, -up * k
                        stroke(add, bx + vx * age, by + vy * age + .62 * k * age * age, vx, vy + 1.24 * k * age, (.46, .34, .17)[age - 1] * b * (1 if mat == "water" else .8))
            elif mat == "earth":
                k = (.6 + .9 * depth) * e["size"] * sw * scale
                if age == 0:
                    stroke(add, lx, ly - 1.2 * k, 0, 2.4 * k, .2 * b)
                elif age == 1:
                    for vx, vy in list(zip(e["sx"], e["sy"]))[:2]:
                        stroke(add, lx + vx * .9 * k, ly - vy * .8 * k, vx * .6 * k, -vy * .6 * k, .09 * b)
            elif mat == "plants":
                k = (.55 + .75 * depth) * sw * .72 * scale
                if age == 0:
                    stroke(add, lx, ly - 1.8 * k, 0, 3.6 * k, .36 * b)
                elif age == 1:  # light only: a landing never moves the leaf (leaf shake read as fake); a tip's own drop does
                    for vx, vy in list(zip(e["sx"], e["sy"]))[:2]:
                        stroke(add, lx + vx * 1.4 * k, ly - vy * 1.5 * k, vx * .9 * k, -vy * .9 * k, .15 * b)

        for g, ev in self.events.items():
            age = f - g
            if age < 0:
                continue
            for e in ev["hits"]:
                if age >= 3:
                    continue
                cx, cy = carry(self._M(e["id"], f), [(e["x"], e["y"])])[0]
                soft[0].append(cx + np.cos(th[::4]) * (1 + age) * sw)  # a soft, small touch: never a ring and never a bright burst
                soft[1].append(cy + .4 * np.sin(th[::4]) * (1 + age) * sw)
                soft[2].append(np.full(len(th[::4]), .05 * e["b"] * (1 - age / 9)))
            for e in ev["hand"]:
                h_now = found.get(e["id"])
                if not h_now or age >= 8:  # not found this frame: nothing is drawn on it
                    continue
                x, y = h_now["cx"] + e["dx"], h_now["cy"] + e["dy"]
                if age < 2:
                    on_hand(x + np.cos(th) * (1 + age) * sw, y + .45 * np.sin(th) * (1 + age) * sw, np.full(len(th), .16 * e["b"]))
                for vx, vy in e["parts"]:
                    stroke(on_hand, x + vx * age * sw, y + (vy * age + .44 * age * age) * sw, vx * sw, (vy + .88 * age) * sw, .42 * e["b"] * (1 - age / 8))
                whose += [e["id"]] * (len(mine[0]) - len(whose))
        for e in self.drips:  # water gathers on the roof's edge, swells, lets go and falls to what is below
            x, y = carry(self._M(e["id"], f), [(e["x"], e["y"])])[0]
            reach = e["land"] - e["y"]
            hit = math.sqrt(2 * reach / (GRAVITY * sw))  # frames from letting go to landing
            lo_, hi_ = np.searchsorted(e["rel"], [f - (DRIP_SWELL + hit + 15), f + .001])
            for j, r0 in enumerate(e["rel"][lo_:hi_]):
                t = f - float(r0)
                if t < DRIP_SWELL:  # the drop swells at the edge
                    r = (.45 + t * .13) * e["size"] * sw
                    drop(x + np.cos(th) * r, y + t * .12 + np.sin(th) * r * 1.3, np.full(len(th), .3 / len(th)))
                    drop(x, y + t * .12 + r * .3, np.array([.24]))
                    continue
                s = t - DRIP_SWELL
                dist = .5 * GRAVITY * s * s * sw
                if dist < reach:
                    if clear_of_people(x, y + dist):  # a roof's edge is in front of the space under it: only a person stops the water
                        streak(drop, x + gust * .012 * s * s, y + dist, max(2.0, .5 * GRAVITY * s * sw) * e["size"], gust * .05, .43)
                    continue
                age = int(s - hit)
                lx, ly = x + gust * .012 * hit * hit, y + reach
                if e["mat"] and age < 14 and 0 <= int(ly) < h and 0 <= int(lx) < w and not hide[int(ly), int(lx)] and not block[int(ly), int(lx)]:
                    one_ = dict(e["splash"][(int(lo_) + j) % len(e["splash"])], mat=e["mat"])
                    splash(self._on_pond(one_, e["land_id"], e["land"]), lx, ly, age, self._depth_at(f, lx, ly), .8)
        for e in self.tips:  # water gathers at a leaf tip, swells into a clear drop with one small light on it, and lets go
            lo_, hi_ = np.searchsorted(e["rel"], [f - 46, f + .001])
            for r0 in e["rel"][lo_:hi_]:
                t = f - float(r0)
                at = max(0, min(f, int(r0) + SWELL, len(e["track"]) - 1))  # it hangs from the tip while it swells, and falls from where the tip was when it let go
                x, y = e["x"] + float(e["track"][at][0]), e["y"] + float(e["track"][at][1])
                if at != f and not self.still:  # once let go it falls in the place, not on the screen: carried with the camera from that frame
                    x, y = carry(self._from_at(f, at), [(x, y)])[0]
                if t < SWELL:
                    r = e["r"] * (.35 + .65 * t / SWELL) * sw
                    yy = y + t * .06 * sw
                    drop(x + np.cos(th) * r, yy + np.sin(th) * r * 1.4, np.full(len(th), .36 / len(th)))
                    drop(x, yy + r * .45, np.array([.2]))
                    drop(x - r * .35, yy - r * .4, np.array([.34 * min(1.0, t / 8)]))
                    continue
                s = t - SWELL
                if s < 6:  # let go of its weight, the tip lifts a little and settles
                    dip(x, y - 2 * sw, (2 + .9 * e["near"]) * sw, -(.45 + .7 * e["near"]) * math.exp(-s / 1.8) * math.cos(s * 1.15) * sw)
                dist = .5 * GRAVITY * s * s * sw * (.85 + .55 * e["near"])
                if dist < e["fall"] * sw:
                    yy = y + sw + dist
                    if 0 <= int(yy) < h and 0 <= int(x) < w and not hide[int(yy), int(x)]:
                        streak(drop, x + gust * .01 * s * s, yy, max(2.6, .55 * GRAVITY * s * sw) * (.9 + .4 * e["near"]), gust * .05, .44)
                    continue
                since = s - math.sqrt(2 * e["fall"] / (GRAVITY * (.85 + .55 * e["near"])))
                ly = y + e["fall"] * sw
                if since < 5 and 0 <= int(ly) < h and 0 <= int(x) < w and not hide[int(ly), int(x)]:  # the leaf below takes it
                    dip(x, ly, (1.8 + .8 * e["near"]) * sw, (.5 + .7 * e["near"]) * math.exp(-since / 1.6) * math.cos(since * 1.15) * sw)
                    if since < 2:
                        stroke(add, x + (since + 1) * .9 * sw, ly - (since + 1) * 1.1 * sw, .9 * sw, -1.1 * sw, .2 * (1 - since / 2))
                        stroke(add, x - (since + 1) * .9 * sw, ly - (since + 1) * 1.1 * sw, -.9 * sw, -1.1 * sw, .2 * (1 - since / 2))
        for ahead in (1, 2):  # each splash is the end of one falling drop: the drop is seen arriving, then it breaks
            for e in self._land(f + ahead):
                lx, ly = carry(self._M(e["id"], f), [(e["x"], e["y"])])[0]
                v = 74 * sw
                yy, xx = ly - v * ahead, lx - gust * .82 * v * ahead
                if free(xx, yy):
                    if self.cal is None:
                        streak(add, xx, yy, v * .5, gust * .82, .17)
                    else:  # with depth a far drop is shorter and fainter, a near one longer and stronger
                        k_ = .55 + .65 * self._depth_at(f, lx, ly)
                        streak(add, xx, yy, v * .5 * k_, gust * .82, .17 * k_)
        for e, lx, ly, age in self.landed(f, hide, block):
            splash(self._on_pond(e, e["id"], e["y"]), lx, ly, age, self._depth_at(f, lx, ly))
        fx = _splat(w, h, np.concatenate(xs), np.concatenate(ys), np.concatenate(vs)) if xs else np.zeros((h, w), np.float32)
        fx = _blur(fx, .5 * sw).clip(0, SPLASH_MAX)  # strokes that cross add up: held here, or they turn back into white dots
        if soft[0]:
            fx = np.maximum(fx, _blur(_splat(w, h, np.concatenate(soft[0]), np.concatenate(soft[1]), np.concatenate(soft[2])), .6 * sw).clip(0, .09))
        if wet[0]:
            fx = np.maximum(fx, _blur(_splat(w, h, np.concatenate(wet[0]), np.concatenate(wet[1]), np.concatenate(wet[2])), .5 * sw).clip(0, DROP_MAX))
        water = self.water_at(f)
        if water is not None:  # a ring's lit crest lies on the water: anything standing in it is in front of it
            fx = np.maximum(fx, _blur(HL * water, .5 * sw).clip(0, .16) * behind)
        fx *= clear  # a streak, a droplet or a ring that reaches a person stops at them
        meant = None
        if mine[0]:
            hand_fx = _blur(_splat(w, h, np.concatenate(mine[0]), np.concatenate(mine[1]), np.concatenate(mine[2])), .5 * sw).clip(0, SPLASH_MAX)
            if not self.cut:   # as in Phase C, in the picture and in the people check
                fx, meant = np.maximum(fx, hand_fx), hand_fx > 0
            else:   # added last, once, over the take's own pixels; the people check looks at any that are not near their own hand
                meant = np.zeros((h, w), bool)
                for sid in dict.fromkeys(whose):
                    own = (np.concatenate([v for v, k in zip(part, whose) if k == sid]) for part in mine)
                    meant |= (_blur(_splat(w, h, *own), .5 * sw) > 0) & self._by_hand(sid, f, found[sid])
        if water is not None:
            DX, DY = RX * water, LY + RY * water
        else:
            DX, DY = RX * 0, LY
        a = np.maximum(total, fx)[..., None]
        base = rgb.astype(np.float32)
        ys_, xs_ = np.nonzero(((np.abs(DX) + np.abs(DY)) > .03) & ~hide & ~block)
        if len(xs_):
            src, sx, sy = base.copy(), xs_ - DX[ys_, xs_], ys_ - DY[ys_, xs_]
            for c in range(3):
                base[ys_, xs_, c] = _samp(src[..., c], sx, sy)
        if self.wetlook:
            stand, clear_of = self._stand(hide, people)
            mirror = self._rim(self._water_masks(f, "puddle")) if self.pond_top else water   # a pond shows the clip's own reflections
            if mirror is not None:
                base = self._reflect(f, rgb, base, mirror, stand, clear_of, RX, RY)
        if self._rebuild:
            self._ground_maps(f, hide, people)   # this frame's maps, made around what stands in front as drawn here
        gain = self.wet_at(f)
        if gain is not None:  # soaked surfaces are darker and a little richer; whatever stands in front of them this frame is not
            k_ = np.where(hide, 1.0, gain)[..., None]
            luma = base.mean(-1, keepdims=True)
            base = (luma + (base - luma) * (1 + (1 - k_) * 2.2)) * k_
        S = self._sheen_map(f) if self.wetlook else None
        if S is not None:  # the sky in soaked ground, most where it is far
            S = S * clear_of
            base = base + (self.sky - base) * S[..., None]
        cells = (max(2, round(w / 32)), max(2, round(h / 32)))
        small = np.asarray(Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).resize(cells, Image.BOX).resize((w, h), Image.BILINEAR), np.float32)
        hue = np.sqrt((small + 6) / (small.mean(-1, keepdims=True) + 6))
        lit = np.clip(RAIN_LUMA * hue, 0, 255)
        out = base + (lit - base) * a  # the rain takes the colour of the light around it
        if self.cut:  # the take's own pixels over the rain, then the drops on a hand: the only water ever drawn on anyone
            A = self._A(f)
            at = _window(A > 0, 0)
            if at is not None:
                out[at] = rgb[at] * A[at][..., None] + out[at] * (1 - A[at][..., None])
            if meant is not None:
                out = out + (lit - out) * hand_fx[..., None]
        if look is not None:
            unrounded = np.clip(out, 0, 255).astype(np.float32)
        out = np.clip(out + .5, 0, 255).astype(np.uint8)
        self._people_check(people, out, rgb, meant, f)  # the finished frame against the take: only measured
        return out if look is None else unrounded


def _look_now(look):
    """What draw(..., look=) can take today: a dict. What it holds is Phase 2's (the graded frame, the light around the rain, the haze's
    gain for each layer, the graded sky): until that is built, asking for any of it is refused rather than drawn wrong."""
    if not isinstance(look, dict):
        raise TypeError("look is a dict of what the light has made of this frame.")
    if look:
        raise NotImplementedError(f"Phase 2: rain drawn inside the look ({', '.join(sorted(map(str, look)))}) is not built yet.")


def _tiling_noise(rng, w, h, sigma):
    """Soft noise from 0 to 1 that joins up at its edges, so rolling it across the frame shows no seam."""
    white = rng.random((h, w), dtype=np.float32)
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :]
    a = np.fft.irfft2(np.fft.rfft2(white) * np.exp(-2 * (np.pi * sigma) ** 2 * (fx ** 2 + fy ** 2)), s=(h, w)).astype(np.float32)
    return (a - a.min()) / (float(np.ptp(a)) + 1e-9)


def _near_edge(m, size):
    """The rim of a shape, so a soft hit on a roof never sits on the shape's own edge."""
    inner = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(min(size, 9) | 1))) > 0
    return m & ~inner


# ---------------------------------------------------------------- cuts and dissolves (processor only, numpy)
def cut_size(width, height):
    """The size a take is read at to look for cuts: CUT_W wide."""
    return CUT_W, max(8, int(height * CUT_W / width))


def _cut_box(a, r):
    c = np.cumsum(np.cumsum(np.pad(a, ((0, 0), (r + 1, r), (r + 1, r)), mode="edge"), 1), 2)
    n = 2 * r + 1
    return (c[:, n:, n:] - c[:, :-n, n:] - c[:, n:, :-n] + c[:, :-n, :-n]) / (n * n)


def _cut_ncc(x, y):
    x = x - x.mean((1, 2), keepdims=True)
    y = y - y.mean((1, 2), keepdims=True)
    return (x * y).sum((1, 2)) / (np.sqrt((x * x).sum((1, 2)) * (y * y).sum((1, 2))) + 1e-9)


def _cut_jump(dg, half=6):
    """Each step's grey change against the median of the steps around it (not itself nor its two neighbours): a fast move is fast for
    many frames, a cut for one."""
    n, out = len(dg), np.zeros(len(dg))
    for i in range(n):
        nb = np.r_[dg[max(0, i - half):max(0, i - 1)], dg[min(n, i + 2):min(n, i + half + 1)]]
        out[i] = dg[i] / max(float(np.median(nb)) if len(nb) else dg[i], 1e-3)
    return out


def _cut_span(v, c, k):
    """The frames a dissolve found in the window (c - k, c + k) touches: the blend measured against ends further out."""
    n = len(v)
    a0, b0 = max(0, c - 2 * k), min(n - 1, c + 2 * k)
    A, d = v[a0], v[b0] - v[a0]
    al = ((v[a0:b0 + 1] - A) * d).sum((1, 2)) / ((d * d).sum() + 1e-9)
    on, full = np.nonzero(al >= FADE_EDGE)[0], np.nonzero(al >= 1 - FADE_EDGE)[0]
    first = a0 + int(on[0]) if len(on) else c - k
    last = a0 + int(full[0]) if len(full) else c + k
    return min(first, c - 1), max(last, c + 1)


def find_cuts(rgb):
    """Where a take changes to another shot. rgb: N x h x w x 3, read CUT_W wide (cut_size) -> [{"kind": "cut", "frame": f} (the step from
    f - 1 to f), {"kind": "dissolve", "frame": first frame touched, "end": last, "blend": score}], by frame. A cut needs the fine detail of
    two neighbouring frames to break, and their colours to change a lot or their grey change to stand out from the steps around it. A
    dissolve is a middle frame that is a colour blend of two ends that share neither their detail nor their layout; the take's first and
    last frames are held for FADE_STEPS[0] frames, so a short dissolve at either end is looked for too. A flash or a few black frames
    inside one shot are not cuts (_flashes). Blind spots: a dissolve less than half done by the last frame (at most its last 3 frames),
    a cut to a shot built almost the same (the vision step's own cut covers that when it ran), a picture with almost no detail at all
    (2 grey levels; a flash there reads as two cuts, which refuses the take), and up to FLASH_MAX frames of a much brighter or darker
    picture between two frames of one shot, read as a flash."""
    rgb = np.asarray(rgb)
    n = len(rgb)
    if n < 2:
        return []
    g = rgb.astype(np.float32).mean(-1) / 255
    bp = _cut_box(g, 1) - _cut_box(g, 4)                     # the fine detail: a band of the picture's frequencies
    lay = _cut_box(g, 4)                                     # the coarse layout
    q = rgb.astype(np.int32) >> 5
    idx = (q[..., 0] * 8 + q[..., 1]) * 8 + q[..., 2]
    hist = np.stack([np.bincount(x.ravel(), minlength=512) for x in idx]).astype(np.float64) / (idx.shape[1] * idx.shape[2])
    colour = .5 * np.abs(hist[1:] - hist[:-1]).sum(-1)
    detail = _cut_ncc(bp[:-1], bp[1:])
    jump = _cut_jump(np.abs(np.diff(g, axis=0)).mean((1, 2)))
    hit = ((colour >= CUT_HIST) | (jump >= CUT_JUMP)) & (detail < CUT_DETAIL) & (_cut_ncc(lay[:-1], lay[1:]) < CUT_LAYOUT)
    out = [{"kind": "cut", "frame": f} for f in _flashes([int(i + 1) for i in np.nonzero(hit)[0]], g, lay)]
    p = FADE_STEPS[0]                                        # the take's ends held, so a short dissolve there has a window too
    pad = ((p, p), (0, 0), (0, 0))
    v = np.pad(rgb.astype(np.float32).reshape(n, rgb.shape[1], -1) / 255, pad, mode="edge")   # fitted on colour: two shots of one brightness still differ
    bp, lay = np.pad(bp, pad, mode="edge"), np.pad(lay, pad, mode="edge")
    cands = []
    for k in FADE_STEPS:
        if len(v) <= 2 * k:
            continue
        A, Bv, M = v[:-2 * k], v[2 * k:], v[k:-k]
        d = Bv - A
        al = ((M - A) * d).sum((1, 2)) / ((d * d).sum((1, 2)) + 1e-9)
        r = np.abs(M - (A + al[:, None, None] * d)).mean((1, 2))
        e = np.minimum(np.abs(M - A).mean((1, 2)), np.abs(M - Bv).mean((1, 2)))
        sc = 1 - r / np.maximum(e, 1e-9)
        ok = ((sc >= FADE_BLEND) & (np.abs(d).mean((1, 2)) >= FADE_APART) & (_cut_ncc(bp[:-2 * k], bp[2 * k:]) < FADE_DETAIL)
              & (_cut_ncc(lay[:-2 * k], lay[2 * k:]) < CUT_LAYOUT) & (al > FADE_MID[0]) & (al < FADE_MID[1]))
        cands += [(float(sc[i]), int(i + k), k) for i in np.nonzero(ok)[0]]
    taken = [(c["frame"] - 1 + p, c["frame"] + p) for c in out]   # in the held take's frames
    for sc, c, k in sorted(cands, reverse=True):
        if any(c - k <= b and c + k >= a for a, b in taken):
            continue   # a cut or a dissolve already found there
        a, b = _cut_span(v, c, k)
        taken.append((a, b))
        out.append({"kind": "dissolve", "frame": int(min(max(a - p, 1), n - 1)), "end": int(min(max(b - p, 1), n - 1)), "blend": round(sc, 3)})
    return sorted(out, key=lambda x: x["frame"])


def _flashes(cuts, g, lay):
    """The cuts that are not a flash: a cut at a and one at b, at most FLASH_MAX frames later, with frame b the same picture as frame
    a - 1 (layout) and every frame between blank, blown out, blacked out or the same picture, are lightning or a blackout inside one
    shot, and both go. Two frames of another picture between, or black into another shot, stay two cuts."""
    if len(cuts) < 2:
        return cuts
    spread = lay.reshape(len(lay), -1).std(1)
    grey = g.reshape(len(g), -1).mean(1)
    like = lambda x, y: _cut_ncc(lay[x:x + 1], lay[y:y + 1])[0] >= CUT_LAYOUT   # noqa: E731
    drop = set()
    for a in cuts:
        for b in cuts:
            if a < b <= a + FLASH_MAX and a not in drop and like(a - 1, b) and all(
                    spread[m] < FLASH_BLANK * spread[a - 1] or abs(grey[m] - grey[a - 1]) >= FLASH_JUMP or like(a - 1, m) for m in range(a, b)):
                drop |= {a, b}
    return [c for c in cuts if c not in drop]


def first_cut(found):
    """The earliest cut or dissolve, or None."""
    return min(found, key=lambda x: x["frame"]) if found else None


def cut_reason(c):
    """Why a shape or the vision step is not used, as the end of a sentence."""
    if not c:
        return ""
    return f"the take cuts to another shot at frame {c['frame']}" if c["kind"] == "cut" else f"the take dissolves into another shot from frame {c['frame']}"


def cut_words(c):
    """What the card says of a take with a cut or a dissolve, or ""."""
    if not c:
        return ""
    lead = (f"This take cuts to another shot at frame {c['frame']}." if c["kind"] == "cut"
            else f"This take dissolves into another shot from frame {c['frame']} to frame {c.get('end', c['frame'])}.")
    return lead + " The rain map was drawn on the first shot, so rain cannot be laid past it. Make the take again as one shot."


def cut_refusal(c):
    """Why a run is refused."""
    return cut_words(c) + " Nothing was started." if c else ""


def cut_preview_words(c, f):
    """Why a preview of frame f is refused: it lies at or past the cut (the cut's own frame is the first of the other shot)."""
    what, at = ("cut" if c["kind"] == "cut" else "dissolve"), int(c["frame"])
    then = f"Preview a frame before {at}." if at > 1 else "Only frame 0 lies before it." if at == 1 else "No frame of this take lies before it."
    return f"Frame {f} is at or after the {what} at frame {at}: it is another shot, and the map was drawn on the first. {then}"


# ---------------------------------------------------------------- ffmpeg
def _flags(stdin=subprocess.DEVNULL):
    """ffmpeg never inherits the worker's stdin: on Windows a child that touches a pipe another thread is reading hangs for good."""
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0), "stdin": stdin}


def probe(path, ffmpeg):
    fp = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + os.path.splitext(ffmpeg)[1])
    if not os.path.isfile(fp):
        raise RuntimeError("ffprobe was not found beside ffmpeg")
    r = subprocess.run([fp, "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=width,height,r_frame_rate,nb_read_packets", "-of", "json", path],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, **_flags())
    s = json.loads(r.stdout.decode("utf-8", "replace"))["streams"][0]
    return {"width": int(s["width"]), "height": int(s["height"]), "frames": int(s["nb_read_packets"]), "fps": s["r_frame_rate"]}


def read_gray(path, width, height, ffmpeg):
    """Every frame in grey at the measuring size, as one array."""
    r = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-vf", f"scale={width}:{height}:flags=area,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_flags())
    if r.returncode != 0:
        raise RuntimeError("ffmpeg could not read the take")
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, height, width)


def frames(path, width, height, ffmpeg, resize=False):
    """The frames as RGB arrays, one at a time, in the take's own size (or made `width` x `height` when `resize`, for the study)."""
    vf = f"scale={width}:{height}:flags=area" if resize else f"scale=flags={SWS}"
    p = subprocess.Popen([ffmpeg, "-v", "error", "-i", path, "-vf", f"{vf},format=rgb24", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_flags())
    size = width * height * 3
    try:
        while True:
            b = p.stdout.read(size)
            if len(b) < size:
                break
            yield np.frombuffer(b, np.uint8).reshape(height, width, 3)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


_MATRIX = {"bt709": "bt709", "smpte170m": "smpte170m", "bt470bg": "bt470bg", "smpte240m": "smpte240m", "fcc": "fcc", "bt2020nc": "bt2020"}  # ffprobe's name: scale's name


def colour_tags(path, ffmpeg):
    """The take's own colour tags. A value the file does not state is left out."""
    fp = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + os.path.splitext(ffmpeg)[1])
    r = subprocess.run([fp, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space,color_primaries,color_transfer,color_range", "-of", "json", path],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, **_flags())
    if r.returncode != 0:
        raise RuntimeError("ffprobe could not read the take's colour")
    s = json.loads(r.stdout.decode("utf-8", "replace"))["streams"][0]
    return {k: v for k, v in s.items() if v and v not in ("unknown", "unspecified", "reserved")}


def _colour_args(tags):
    """The scale options and output tags that put the picture back in the source's own colour. Without them the RGB frames were written
    in another matrix and untagged, and the export moved that clip's brightness by three levels (measured on Cedar Halt S02)."""
    opts, out, mark = [f"flags={SWS}"], [], []  # setparams marks the frames: ffmpeg takes primaries and transfer from them, over an output option
    if tags.get("color_space") in _MATRIX:
        opts.append(f"out_color_matrix={_MATRIX[tags['color_space']]}")
        out += ["-colorspace", tags["color_space"]]
        mark.append(f"colorspace={tags['color_space']}")
    if tags.get("color_range") in ("tv", "pc"):
        opts.append(f"out_range={tags['color_range']}")
        out += ["-color_range", tags["color_range"]]
        mark.append(f"range={tags['color_range']}")
    if tags.get("color_primaries"):
        out += ["-color_primaries", tags["color_primaries"]]
        mark.append(f"color_primaries={tags['color_primaries']}")
    if tags.get("color_transfer"):
        out += ["-color_trc", tags["color_transfer"]]
        mark.append(f"color_trc={tags['color_transfer']}")
    return "scale=" + ":".join(opts) + ",format=yuv420p" + (",setparams=" + ":".join(mark) if mark else ""), out


def writer(src, out, width, height, fps, ffmpeg):
    """ffmpeg, taking RGB frames on its stdin, writing them in the source's colour and copying its sound unchanged."""
    vf, tags = _colour_args(colour_tags(src, ffmpeg))
    return subprocess.Popen([ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-", "-i", src,
                             "-map", "0:v", "-map", "1:a?", "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-threads", "4", *tags,
                             "-c:a", "copy", "-movflags", "+faststart", out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_flags(subprocess.PIPE))


def audio_md5(path, ffmpeg):
    """The MD5 of the file's sound packets as stored, or None when it has no sound."""
    r = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-map", "0:a:0?", "-c", "copy", "-f", "md5", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, **_flags())
    t = r.stdout.decode("ascii", "replace").strip()
    return t if r.returncode == 0 and t.startswith("MD5=") and _has_audio(path, ffmpeg) else None


def _has_audio(path, ffmpeg):
    fp = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + os.path.splitext(ffmpeg)[1])
    r = subprocess.run([fp, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, **_flags())
    return bool(r.stdout.strip())


def models_for(path, width, height, shapes, ffmpeg):
    """The colour model of each moving shape, from the frame it was drawn on."""
    want = {s["id"]: s for s in shapes if s["kind"] == "moving"}
    if not want:
        return {}
    last, out = max(s.get("at_f", 0) for s in want.values()), {}
    for i, rgb in enumerate(frames(path, width, height, ffmpeg)):
        for sid, s in want.items():
            if s.get("at_f", 0) == i:
                out[sid] = colour_model(rgb, s)
        if i >= last:
            break
    return out


def moved_regions(frames_rgb, path, most=4):
    """Where something moved after the camera is taken out: up to `most` plain boxes in frame-0 pixels, for a suggested map."""
    a = [np.asarray(Image.fromarray(x).convert("L"), np.float32) for x in frames_rgb]
    if len(a) < 2:
        return []
    h, w = a[0].shape
    yy, xx = np.mgrid[0:h:4, 0:w:4]
    stack = []
    for g, M in zip(a, path):
        px = M[0, 0] * xx + M[0, 1] * yy + M[0, 2]
        py = M[1, 0] * xx + M[1, 1] * yy + M[1, 2]
        stack.append(_samp(g, px.astype(np.float32), py.astype(np.float32)))
    diff = np.ptp(np.array(stack), axis=0)
    hot = diff > max(28.0, float(np.percentile(diff, 94)))
    out = []
    for _ in range(most):
        n, blob = _largest(hot)
        if n < 30:
            break
        ys, xs = np.nonzero(blob)
        x0, x1, y0, y1 = int(xs.min()) * 4, int(xs.max()) * 4 + 4, int(ys.min()) * 4, int(ys.max()) * 4 + 4
        out.append([[x0, y0], [min(x1, w), y0], [min(x1, w), min(y1, h)], [x0, min(y1, h)]])
        hot &= ~blob
    return out
