"""Automatic coverage (v3): standard set-ups for scenes with two or more characters, and the
coverage-gap checks. Slots use the same fields as cs_grammar templates plus:
  who:  "A" (first character), "B" (second), "all", "none"
  over: for over-the-shoulder slots, whose shoulder we look past ("A" or "B")
Standard film grammar written for this pack (master, shot / reverse shot, singles, inserts).
"""
try:
    from . import cs_grammar as G
except ImportError:
    import cs_grammar as G


def _slot(**kw):
    d = dict(priority=5, weight=1.0, cut="cut", beat="", emotion="", eye_trace="", gaze="", final_image="")
    d.update(kw)
    return d


PATTERNS = {
    "two_hander": {
        "label": "Two people talk", "pattern": "Coverage: master, over-the-shoulder and reverse, two singles, a detail, master again",
        "hint": "Two characters face each other. One wide shot shows where they stand; the camera then stays on one side of the line between them.",
        "slots": [
            _slot(key="master", who="all", function="establish", job="action", size="WS", angle="eye", move="static", weight=1.3, priority=9,
                  title="{Hero} and {other}", action="Wide: {hero} and {other} face each other in {place}, both seen whole.",
                  camera_move="locked camera, no camera movement", move_reason="no move: shows where everyone stands",
                  beat="We learn where they both are.", eye_trace="the space between them"),
            _slot(key="ots_a", who="B", over="A", function="power", job="action", size="MS", angle="ots", move="static", weight=1.0, priority=9,
                  title="Over {hero}'s shoulder", action="Over {hero}'s shoulder onto {other}, who speaks.",
                  camera_move="locked camera, no camera movement", move_reason="no move: we listen with {hero}",
                  beat="{Other} speaks.", gaze="frame_left", eye_trace="{other}'s face"),
            _slot(key="ots_b", who="A", over="B", function="reaction", job="emotion", size="MS", angle="ots", move="static", weight=1.0, priority=9,
                  title="Over {other}'s shoulder", action="Reverse: over {other}'s shoulder onto {hero}, who answers.",
                  camera_move="locked camera, no camera movement", move_reason="no move: the reverse of the last shot",
                  beat="{Hero} answers.", gaze="frame_right", eye_trace="{hero}'s face"),
            _slot(key="single_b", who="B", function="pressure", job="pressure", size="MCU", angle="eye", move="push_in", weight=0.9, priority=6,
                  title="{Other} presses", action="Closer on {other}; the words land harder.",
                  camera_move="slow push-in toward the subject", move_reason="the pressure rises, so the camera leans in",
                  beat="The pressure rises.", gaze="frame_left", eye_trace="{other}'s eyes"),
            _slot(key="single_a", who="A", function="shift", job="emotion", size="CU", angle="eye", move="static", weight=0.9, priority=8,
                  title="{Hero} decides", action="Close on {hero}; something changes behind the eyes.",
                  camera_move="locked camera, no camera movement", move_reason="no move: the face does the work",
                  beat="{Hero} changes inside.", gaze="frame_right", eye_trace="{hero}'s eyes"),
            _slot(key="insert", who="none", function="detail", job="action", size="INSERT", angle="eye", move="static", weight=0.5, priority=3,
                  title="The detail", action="Insert: {object}, the thing between them.",
                  camera_move="locked camera, no camera movement", move_reason="no move: one detail makes it real",
                  beat="The detail that matters.", eye_trace="{object}"),
            _slot(key="master_out", who="all", function="exit", job="emotion", size="WS", angle="eye", move="pull_back", weight=1.2, priority=7, cut="hold",
                  title="They part", action="Wide again: {hero} and {other} in {place} as the moment settles.",
                  camera_move="camera pulls back slowly", move_reason="the scene lets go of them",
                  beat="What is left between them.", final_image="{hero} and {other}, apart", eye_trace="the gap between them"),
        ],
    },
    "walk_and_talk": {
        "label": "Walk and talk", "pattern": "Coverage: wide walk, side-by-side follow, two singles while walking, they stop",
        "hint": "Two characters walk together. The camera moves with them on one side so they keep the same screen direction.",
        "slots": [
            _slot(key="wide_walk", who="all", function="establish", job="action", size="WS", angle="eye", move="track_lateral", weight=1.3, priority=9,
                  title="{Hero} and {other} walk", action="Wide: {hero} and {other} walk side by side through {place}.",
                  camera_move="lateral tracking shot alongside the subject", move_reason="follows the walk: puts us beside them"),
            _slot(key="two_shot", who="all", function="power", job="action", size="MWS", angle="eye", move="track_follow", weight=1.0, priority=8,
                  title="Side by side", action="{Hero} and {other} talk as they walk, the camera leading them.",
                  camera_move="tracking shot leading the subject", move_reason="keeps both faces as they talk"),
            _slot(key="single_b", who="B", function="pressure", job="pressure", size="MCU", angle="eye", move="track_follow", weight=0.9, priority=6,
                  title="{Other} on the move", action="Closer on {other} walking and talking.", camera_move="tracking shot following the subject",
                  move_reason="stays with {other} as the pressure rises", gaze="frame_left"),
            _slot(key="single_a", who="A", function="reaction", job="emotion", size="MCU", angle="eye", move="track_follow", weight=0.9, priority=7,
                  title="{Hero} listens", action="Closer on {hero} walking, listening.", camera_move="tracking shot following the subject",
                  move_reason="stays with {hero} to see what it costs", gaze="frame_right"),
            _slot(key="stop", who="all", function="exit", job="emotion", size="WS", angle="eye", move="static", weight=1.1, priority=9, cut="hold",
                  title="They stop", action="{Hero} and {other} stop walking.", camera_move="locked camera, no camera movement",
                  move_reason="no move: the walk ends, so the camera rests", final_image="{hero} and {other}, standing still"),
        ],
    },
    "group_three": {
        "label": "Three or more people", "pattern": "Coverage: master, three singles, a two-shot, master",
        "hint": "Three or more characters. One wide shot, then singles from the same side of the line.",
        "slots": [
            _slot(key="master", who="all", function="establish", job="action", size="WS", angle="high", move="static", weight=1.3, priority=9,
                  title="Everyone in {place}", action="Wide, slightly high: everyone in {place}.", camera_move="locked camera, no camera movement",
                  move_reason="no move: shows where everyone stands"),
            _slot(key="single_a", who="A", function="power", job="action", size="MCU", angle="eye", move="static", weight=0.9, priority=9,
                  title="{Hero}", action="Close on {hero}.", camera_move="locked camera, no camera movement", move_reason="no move: listen to {hero}", gaze="frame_right"),
            _slot(key="single_b", who="B", function="reaction", job="emotion", size="MCU", angle="eye", move="static", weight=0.9, priority=8,
                  title="{Other}", action="Close on {other}.", camera_move="locked camera, no camera movement", move_reason="no move: see {other} react", gaze="frame_left"),
            _slot(key="two_shot", who="all", function="pressure", job="pressure", size="MS", angle="eye", move="push_in", weight=1.0, priority=6,
                  title="The group tightens", action="The group draws closer together.", camera_move="slow push-in toward the subject",
                  move_reason="the pressure rises, so the camera leans in"),
            _slot(key="master_out", who="all", function="exit", job="emotion", size="WS", angle="eye", move="static", weight=1.1, priority=9, cut="hold",
                  title="After", action="Wide again: everyone in {place}.", camera_move="locked camera, no camera movement",
                  move_reason="no move: let the moment sit", final_image="everyone in {place}"),
        ],
    },
}


def patterns():
    return [{"value": k, "label": v["label"], "pattern": v["pattern"], "hint": v["hint"], "slots": len(v["slots"]), "coverage": True}
            for k, v in PATTERNS.items()]


def _cid(c):
    return c.get("id") if isinstance(c, dict) else c


def gaps(project, outline=None):
    """Coverage gaps per scene. Advice only (lint items)."""
    try:
        from . import cs_outline as O
    except ImportError:
        import cs_outline as O
    items = []
    shots = [s for s in project.get("shots", []) or [] if isinstance(s, dict)]
    by_scene = {}
    for s in shots:
        by_scene.setdefault(str(s.get("scene")), []).append(s)
    for sc in project.get("scenes", []) or []:
        ss = sorted(by_scene.get(str(sc.get("id")), []), key=lambda s: float(s.get("order", 0) or 0))
        if not ss:
            continue
        needs = [r for r in ((sc.get("needs") or {}).get("cast") or []) if r]
        people = []
        for r in needs:
            k = O.resolve_cast(project, r) or r
            if k not in people:
                people.append(k)
        if len(people) < 2:
            continue  # only scenes the Outline marks as two or more characters
        for s in ss:
            for c in s.get("cast", []) or []:
                k = O.resolve_cast(project, _cid(c)) or _cid(c)
                if k and k not in people:
                    people.append(k)
        sid = sc.get("id")
        ids = [s.get("id") for s in ss]
        wide = [s for s in ss if s.get("size") in ("EWS", "WS", "MWS") or s.get("function") == "establish"]
        if not wide:
            items.append({"severity": "warn", "rule": "coverage", "message": f"Scene {sid} has no wide shot that shows where everyone stands.",
                          "shots": ids[:1], "fix": "Add a wide master shot first (Plan scene → Two people talk does this)."})

        def who(s):
            return [O.resolve_cast(project, _cid(c)) or _cid(c) for c in s.get("cast", []) or []]
        for person in people:
            close = [s for s in ss if who(s) == [person] and s.get("size") in ("MS", "MCU", "CU", "ECU")]
            if not close:
                items.append({"severity": "info", "rule": "coverage", "message": f"Scene {sid}: no close shot of {O.display_name(project, person)}; the audience cannot read their face.",
                              "shots": ids[:1], "fix": f"Add a medium close-up of {O.display_name(project, person)}."})
        for s in ss:
            if s.get("angle") != "ots":
                continue
            onto = who(s)
            rev = [t for t in ss if t is not s and t.get("angle") == "ots" and who(t) and who(t) != onto]
            if not rev:
                items.append({"severity": "warn", "rule": "coverage", "message": f"{s.get('id')} looks over one shoulder but the scene has no reverse shot.",
                              "shots": [s.get("id")], "fix": "Add the reverse: over the other character's shoulder, same side of the line."})
        for s in ss:
            for d in s.get("dialogue", []) or []:
                spk = O.resolve_cast(project, d.get("speaker")) or d.get("speaker")
                if spk and spk in people and not any(spk in who(t) for t in ss):
                    items.append({"severity": "warn", "rule": "coverage", "message": f"{O.display_name(project, spk)} speaks in scene {sid} but no shot shows them.",
                                  "shots": [s.get("id")], "fix": "Add a single on the speaker."})
    return items
