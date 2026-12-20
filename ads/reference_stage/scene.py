"""Evaluate the frozen camera, subject, and independently steered wheel tracks."""

from math import sin, atan, pi, radians
import numpy as np
from .geometry import (
    V,
    Z,
    T,
    R,
    I,
    Geo,
    ease,
    axes,
    road,
    rad,
    turn,
    end,
    motor_scene,
)


def traj(t, slide):
    speed = 13.45
    s = (t - 5.8) * speed - 0.38 * min(t - 5.8, 0) ** 2 + 1.85 * max(0, t - 14.5) ** 2
    a = min(turn, max(0, s / rad))
    pos, f, l = road(s)
    slip = (
        slide
        * (0.505 + 0.058 * sin(2.6 * t))
        * ease(7.05, 8.35, t)
        * (1 - ease(12.9, 14.58, t))
    )
    steer = -0.062 * ease(5.45, 6.1, t) * (1 - ease(14.55, 15.1, t)) + 0.92 * slip
    h = -a - slip
    pos += l * (1.28 * sin(pi * a / turn) ** 2 - 0.92 * sin(2 * pi * a / turn))
    pitch = atan(min(0.20, 0.008 * max(0, s - end - 31)))
    return s, pos, f, l, h, slip, steer, pitch


def base(t, slide):
    s, pos, f, l, h, slip, steer, pitch = traj(t, slide)
    return T(*pos) @ R(h) @ R(pitch, 1)


def wheel(t, i, slide):
    speed = 13.45
    s, p, f, l, h, slip, d, pt = traj(t, slide)
    front = i < 2
    sign = 1 if i % 2 == 0 else -1
    spin = (
        s
        + (0.72 if slide and not front else 0) * max(0, min(6.6, t - 7.4)) * speed
        - sign * 0.76 * min(turn, max(0, s / rad))
    ) / 0.322
    return (
        base(t, slide)
        @ T(1.34 if front else -1.32, 0.81 * sign, 0.322)
        @ R(d if front else 0)
        @ R(spin, 1)
    )


def poses(t, slide):
    s, p, f, l, h, b, d, pt = traj(t, slide)
    car = base(t, slide)
    roll = -0.025 * ease(5.9, 7, t) * (1 - ease(14, 15, t)) - 0.034 * b
    nose = 0.019 * ease(5.1, 5.7, t) * (1 - ease(6.25, 7.3, t)) - 0.014 * ease(
        14, 15, t
    )
    body = car @ T(0, 0, 0.51) @ R(roll, 0) @ R(nose, 1) @ T(0, 0, -0.51)
    return {
        "Pass": I,
        "Pearl": body,
        "Cabin": body,
        "Steering": body @ T(0.14, -0.348, 0.892) @ R(-d * 7.9 + 0.08 * sin(t * 3), 0),
        **{"Wheel" + str(i): wheel(t, i, slide) for i in range(4)},
    }


def stage_scene(plan):
    ground = Geo()
    ground.box((0, 0, -0.12), (140, 140, 0.24), "706776")
    for x in range(-60, 61, 3):
        ground.box((x, 0, 0.002), (0.04, 26, 0.004), "b6a48c")
        for side in (-1, 1):
            if plan["stage"] == "grove":
                y = side * (8 + sin(x) * 1.5)
                ground.tube((x, y, 0), (x, y, 4), 0.18, "493236")
                ground.tube((x, y, 1.3), (x, y, 6 + sin(x)), 1.6, "29584e", 9, 0.04)
            else:
                ground.box((x, side * 9, 2.4), (2.93, 0.16, 4.8), "617085")
                ground.box((x, side * 8.9, 3.8), (2.5, 0.06, 0.36), "ffe4ac")
    body = Geo()
    meshes = {"Pass": ground, "Pearl": body}
    if plan["subject"] == "prop":
        body.tube((0, 0, 0), (0, 0, 0.34), 0.75, "273348", 28)
        body.box((0, 0, 0.84), (0.78, 0.78, 1), "df8445")
        body.box((0.395, 0, 0.97), (0.03, 0.52, 0.24), "f6e1ab")
    else:
        body.tube((0, 0, 0.82), (0, 0, 1.45), 0.153, "b14e38", 10, 0.222)
        body.tube((0, 0, 1.46), (0, 0, 1.77), 0.136, "f8c69b", 12)
        body.tube((-0.025, 0, 1.68), (-0.025, 0, 1.82), 0.162, "382e38", 10, 0.108)
        for side in (-1, 1):
            leg = Geo()
            leg.tube((0, 0, 0), (0, 0, -0.80), 0.093, "293548", 9, 0.062)
            leg.box((0.055, 0, -0.8), (0.24, 0.136, 0.10), "172338")
            arm = Geo()
            arm.tube((0, 0, 0), (0.03, 0, -0.57), 0.075, "bc6548", 9, 0.055)
            meshes["leg" + str(side)] = leg
            meshes["arm" + str(side)] = arm
    return meshes


class Scene:
    def __init__(self, plan):
        self.plan = plan
        self.car = plan["subject"] == "coupe"
        self.views = plan["views"]
        self.meshes = motor_scene() if self.car else stage_scene(plan)
        # One physical trajectory shared across all camera cuts. Locate the
        # apex by the start of the first slide and the departure by the exit.
        n = plan["displayed"]
        drift = next((v for v in self.views if v["motion"] == "slide"), None)
        self.slide = bool(drift)
        exit_at = next((v["start"] for v in self.views if v["motion"] == "exit"), n)
        if drift and drift["start"] < exit_at:
            start = drift["start"]
            anchors = [(start, 6), (exit_at, 16 if exit_at < n else 14.8)]
            if start:
                anchors.insert(0, (0, max(0, 6 - start / 24)))
            if exit_at < n:
                anchors.append((n, 20))
        elif self.views[0]["motion"] == "exit":
            anchors = [(0, 16), (n, 20)]
        else:
            anchors = [(0, 0), (n, min(n / 24, 15))]
        self.track = np.interp(np.arange(n + 1), *zip(*anchors))
        self.distance = np.zeros(n + 1)
        for v in self.views:
            start, stop = v["start"], v["end"]
            if v["motion"] == "still":
                self.track[start + 1 :] -= self.track[stop] - self.track[start]
                self.track[start : stop + 1] = self.track[start]
            speed = {"walk": 1.32, "run": 3.3}.get(v["motion"], 0)
            self.distance[start + 1 : stop + 1] = speed / 24
        self.distance = np.cumsum(self.distance)
        self.distance -= self.distance[-1] / 2
        # A change from a stationary setup to a tracking setup must not
        # teleport the eye to the subject's new location on a motion join.
        self.corrections = {}
        for before, after in zip(self.views, self.views[1:]):
            if after["continue_view"]:
                n = after["start"]
                eye, focus, _ = self.camera(n, before)
                new_eye, new_focus, _ = self._pose(n, after)
                self.corrections[n] = eye - new_eye, focus - new_focus

    def matrices(self, n):
        if self.car:
            return poses(self.track[n], self.slide)
        m = T(self.distance[n], 0, 0)
        state = {"Pass": I, "Pearl": m}
        for side in (-1, 1):
            phase = side * 0.51 * sin(self.distance[n] * 4)
            state["leg" + str(side)] = m @ T(0, 0.098 * side, 0.85) @ R(phase, 1)
            state["arm" + str(side)] = m @ T(0, 0.231 * side, 1.38) @ R(-phase, 1)
        return state

    def camera(self, n, view):
        eye, focus, fov = self._pose(n, view)
        correction = self.corrections.get(view["start"])
        if correction:
            blend = 1 - ease(view["start"], view["end"], n)
            eye += correction[0] * blend
            focus += correction[1] * blend
        return eye, focus, fov

    def _pose(self, n, view):
        start = view["start"]
        u = ease(start, view["end"], n)
        distance = view["scale"] + (view["end_scale"] - view["scale"]) * u
        yaw = radians(view["yaw"] + (view["end_yaw"] - view["yaw"]) * u)
        angle = view["view"]
        fixed = view["move"] == "hold"
        anchor = start if fixed else n
        if self.car:
            t = self.track[anchor]
            _, p, f, l, h, *_ = traj(t, self.slide)
            if angle == "cockpit":
                eye = (
                    base(t, self.slide)
                    @ V(-0.56, 0.035, 1.119 + 0.002 * sin(38 * t), 1)
                )[:3]
                return eye, eye + axes(h - 0.036 * ease(4.5, 6, t))[0] - Z * 0.041, 86
            aim = p + 0.59 * Z
            if angle == "rear":
                aim = p + 0.48 * Z + 0.52 * l
            offsets = {
                "rear": (-6.9, 0.52, -0.02),
                "high": (-6.2, -9.6, 9.3),
                "side": (0, -10, 1.5),
                "low": (-8, -5, -0.22),
                "follow": (-8, -5, 2.5),
            }
            x, y, z = offsets[angle]
            if angle == "high":
                a = ease(6, 10.8, t)
                x, y, z = -3.25 - 5.65 * a, -11 + 3.8 * a, 10.21 - 2.2 * a
                # Tilt down and close on the quarter panel late in a push.
                z *= min(1, 1.24 * distance)
            f, l = axes(np.arctan2(f[1], f[0]) + yaw)
            eye = aim + (x * f + y * l + z * Z) * distance
            return eye, aim, 51 if angle == "high" else 48
        pos = V(self.distance[anchor], 0, 0)
        center = 1.02 if self.plan["subject"] == "figure" else 0.79
        aim = pos + Z * center
        offset = {
            "high": (-1, -4, 4),
            "side": (0, -4, 0.3),
            "front": (4, -1, 0.4),
            "rear": (-4, 1, 0.2),
            "low": (3, -3, -0.56),
        }[angle]
        if view["motion"] in ("walk", "run") and angle == "front" and fixed:
            offset = (1, -5, 0.5)
            aim[0] = (self.distance[start] + self.distance[view["end"]]) / 2
            distance = max(
                distance, (self.distance[view["end"]] - self.distance[start] + 1.5) / 4
            )
        scale = max(1, self.plan["width"] / self.plan["height"] / 1.65)
        return aim + R(yaw)[:3, :3] @ V(*offset) * distance * scale, aim, 54
