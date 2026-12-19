"""Camera geometry for the cast- and world-aware planner (v3). Pure functions, no I/O.

Map convention (same as the World map and cs_lint): x metres east, y metres north,
heading 0 = north, clockwise degrees. Lens maths assume a 36 mm wide (full-frame) sensor.
"""
import math

SENSOR_W = 36.0
# metres from camera to subject that read as each shot size (generous bands)
SIZE_DIST = {"EWS": (12.0, 400.0), "WS": (4.5, 30.0), "MWS": (3.0, 12.0), "MS": (2.0, 8.0),
             "MCU": (1.2, 5.0), "CU": (0.6, 3.5), "ECU": (0.25, 2.0), "INSERT": (0.2, 2.0)}
# lens a camera operator would reach for at each size when no standpoint fixes it
SIZE_LENS = {"EWS": 24, "WS": 28, "MWS": 35, "MS": 40, "MCU": 50, "CU": 85, "ECU": 100, "INSERT": 100}
# metres of the scene across the frame at each size (what a lens must show at the subject)
SIZE_WIDTH = {"EWS": 30.0, "WS": 4.0, "MWS": 2.4, "MS": 1.5, "MCU": 0.9, "CU": 0.5, "ECU": 0.22, "INSERT": 0.3}
DEFAULT_PROFILE = {"default_mm": 35, "min_mm": 18, "max_mm": 135}


def lens_from_hfov(hfov_deg):
    h = max(1.0, min(170.0, float(hfov_deg or 54)))
    return round(SENSOR_W / 2.0 / math.tan(math.radians(h) / 2.0))


def hfov_from_lens(mm):
    mm = max(4.0, float(mm or 35))
    return round(math.degrees(2.0 * math.atan(SENSOR_W / 2.0 / mm)), 1)


def lens_profile(loc):
    prof = dict(DEFAULT_PROFILE)
    prof.update({k: v for k, v in ((loc or {}).get("lens_profile") or {}).items() if v not in (None, "")})
    return prof


def clamp_lens(mm, loc=None):
    prof = lens_profile(loc)
    return int(max(float(prof["min_mm"]), min(float(prof["max_mm"]), float(mm))))


def bearing(a, b):
    """Heading in degrees from point a to point b (0 = north, clockwise)."""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360


def ang(a, b):
    return abs((a - b + 180) % 360 - 180)


def side(axis, xy):
    """>0 left of A->B, <0 right, 0 on the line. axis = {'a': [x, y], 'b': [x, y]}."""
    (ax, ay), (bx, by) = axis["a"], axis["b"]
    return (bx - ax) * (xy[1] - ay) - (by - ay) * (xy[0] - ax)


def side_label(axis, xy, tol=0.25):
    if not axis:
        return ""
    (ax, ay), (bx, by) = axis["a"], axis["b"]
    L = math.hypot(bx - ax, by - ay) or 1e-9
    s = side(axis, xy) / L
    if abs(s) <= tol:
        return "on the line"
    return "A" if s > 0 else "B"


def standpoints(loc):
    out = []
    for key, sp in ((loc or {}).get("standpoints") or {}).items():
        if isinstance(sp, dict) and sp.get("xy") is not None and sp.get("heading_deg") is not None:
            out.append((key, sp))
    return out


def sees(sp, target, margin=0.9):
    """True when the target sits inside the standpoint's horizontal field of view (margin < 1 keeps it off the edge)."""
    hf = float(sp.get("hfov_deg") or 54)
    return ang(float(sp["heading_deg"]), bearing(sp["xy"], target)) <= hf / 2.0 * margin


def choose_standpoint(loc, target, size, axis=None, want_side=None, avoid=None):
    """Best existing World camera for a shot.

    target: [x, y] the camera must see; size: shot size key; axis/want_side ('A'|'B'): stay on that side
    of the action line; avoid: standpoint key used by the previous shot (30-degree rule).
    Returns {key, xy, heading_deg, hfov_deg, distance, fits, set_frame} or None when no camera can see the target.
    """
    lo, hi = SIZE_DIST.get(size or "MS", (1.0, 50.0))
    best, best_score = None, None
    for key, sp in standpoints(loc):
        if not sees(sp, target):
            continue
        if axis and want_side in ("A", "B"):
            sl = side_label(axis, sp["xy"])
            if sl not in (want_side, "on the line"):
                continue
        d = math.hypot(target[0] - sp["xy"][0], target[1] - sp["xy"][1])
        fits = lo <= d <= hi
        score = 0.0 if fits else min(abs(d - lo), abs(d - hi)) + 5.0
        if not sp.get("set_frame"):
            score += 1.0
        if avoid and key == avoid:
            score += 2.5
        if best_score is None or score < best_score:
            best_score = score
            best = {"key": key, "xy": list(sp["xy"]), "heading_deg": float(sp["heading_deg"]),
                    "hfov_deg": float(sp.get("hfov_deg") or 54), "distance": round(d, 2), "fits": fits,
                    "set_frame": sp.get("set_frame") or ""}
    return best


def virtual_camera(target, size, axis=None, want_side="A", toward=None, loc=None):
    """A suggested camera for a shot no World camera can take. It needs a set frame before Frames."""
    lo, hi = SIZE_DIST.get(size or "MS", (2.0, 8.0))
    d = lo if hi > 60 else (lo + hi) / 2.0
    d = min(d, 40.0)
    mm = clamp_lens(SIZE_LENS.get(size or "MS", 35), loc)
    if axis:
        (ax, ay), (bx, by) = axis["a"], axis["b"]
        L = math.hypot(bx - ax, by - ay) or 1e-9
        nx, ny = -(by - ay) / L, (bx - ax) / L  # left normal of A->B (side "A")
        if want_side == "B":
            nx, ny = -nx, -ny
        if toward is not None:
            # over-the-shoulder / single: sit behind the other character, still on our side
            ux, uy = (target[0] - toward[0]), (target[1] - toward[1])
            Lu = math.hypot(ux, uy) or 1e-9
            px, py = toward[0] - ux / Lu * 0.8 + nx * 0.6, toward[1] - uy / Lu * 0.8 + ny * 0.6
            d = math.hypot(target[0] - px, target[1] - py)
            xy = [round(px, 2), round(py, 2)]
        else:
            xy = [round(target[0] + nx * d, 2), round(target[1] + ny * d, 2)]
    else:
        xy = [round(target[0], 2), round(target[1] - d, 2)]
    return {"key": None, "xy": xy, "heading_deg": round(bearing(xy, target), 1), "hfov_deg": hfov_from_lens(mm),
            "distance": round(math.hypot(target[0] - xy[0], target[1] - xy[1]), 2), "fits": True, "virtual": True, "lens_mm": mm}


def lens_for(distance, size, base_mm=None, loc=None):
    """Lens that frames `size` at `distance`. With a World camera (base_mm = its set-frame lens) the
    frame can only get tighter (a crop of the set frame), never wider. Returns (mm, note)."""
    need = float(distance) * SENSOR_W / SIZE_WIDTH.get(size or "MS", 1.5)
    note = ""
    if base_mm:
        if need < base_mm * 0.8:
            note = "too close for this size: the set frame is already tighter; pick a wider camera spot or a closer size"
            need = base_mm
        else:
            need = max(need, base_mm)
    mm = clamp_lens(round(need), loc)
    if mm < need - 1 and not note:
        note = f"needs {round(need)} mm but this place allows up to {mm} mm"
    return mm, note
