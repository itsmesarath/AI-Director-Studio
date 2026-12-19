"""Bounded performance cues in the actor's local space. No Blender dependency."""

import math


def ease(a, b, x):
    v = max(0, min(1, (x - a) / (b - a)))
    return v * v * (3 - 2 * v)


def performance(actors, index, u, options):
    a = actors[index]

    def at(actor):
        t = ease(0, 1, u)
        return [(1 - t) * x + t * y for x, y in zip(actor["start"], actor["end"])]

    x, y, z = at(a)
    pair = len(actors) == 2
    delay = 0
    yaw = pitch = 0
    if pair:
        other = actors[1 - index]
        delay = (
            0.095
            if (other["motion"] == "wave" and a["motion"] != "wave")
            or (index and other["motion"] == a["motion"])
            else 0
        )
        ox, oy, oz = at(other)
        dx, dy = ox - x, oy - y
        heading = math.radians(a["heading"])
        turn = math.atan2(dx, -dy) - heading
        turn = math.atan2(math.sin(turn), math.cos(turn))
        if options.get("gaze") and math.hypot(dx, dy) > 0.08 and abs(turn) < 2.1:
            yaw = max(-0.54, min(0.54, turn * 0.35))
            pitch = max(
                -0.24,
                min(
                    0.21,
                    math.atan2(z - oz + 0.88 * (a["height"] - other["height"]), math.hypot(dx, dy)) * 0.45,
                ),
            )

    def beat(v):
        return ease(0.19 + delay, 0.42 + delay, v) * (1 - ease(0.73 + delay, 0.96 + delay, v))

    look = beat(u)
    eyes = beat(u + 0.046)
    weight = 0
    if options.get("balance") and a["motion"] not in ("capture", "run", "walk"):
        weight = (1 if index % 2 == 0 else -1) * 0.056 * beat(u + 0.085)
    return dict(
        yaw=yaw * look,
        pitch=pitch * look,
        dx=yaw * 0.025 * eyes,
        dz=-pitch * 0.031 * eyes,
        weight=weight,
        respond=ease(0.34 + delay, 0.79 + delay, u) if options.get("reaction") else None,
    )


def calibrated(actor):
    h = actor["character"][0]
    # Reduce the oversized facial silhouette while retaining the source fit and declared stature.
    return dict(
        h, headScale=h["headScale"] * 0.87, faceWidth=h["faceWidth"] * 0.93, shoulders=h["shoulders"] * 0.97
    )
