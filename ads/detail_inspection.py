"""Independent local region proposals for the frame being inspected."""
import re
import tempfile
from pathlib import Path

from . import vision26 as vision, cut
from .automatic_review import overlap

QUERIES = {"hand":"hands?|fingers?|thumbs?|grip|wrist", "face":"faces?|eyes?|expression",
           "boot":"boots?|footwear|shoes?", "shirt":"shirts?|sleeves?|shoulders?|costume|clothing",
           "umbrella":"umbrellas?|canopy|parasol", "person":"proportions?|heights?|scale"}


def selected(mode, message, p, sid, item):
    if mode == "auto":
        for label, pattern in QUERIES.items():
            if re.search(r"\b(?:"+pattern+r")\b", message, re.I):
                return label
        if not item:
            return ""
        mode = "reference"
    if mode == "reference":
        choice = next((r for r in vision.reference_choices(p, sid) if r["id"] == item), None)
        return choice["query"] if choice else ""
    if isinstance(mode, str) and mode in QUERIES:
        return mode
    if mode in (None, "off"):
        return ""
    raise ValueError("Choose a supported detail to inspect.")


def region(rows):
    boxes = []
    for a in rows:
        if a["source"] != "grounding" or a["score"] < .4:
            continue
        if any(b["source"] == "owl" and b["score"] >= .12 and overlap(a["box"], b["box"]) >= .5 for b in rows):
            boxes.append(a["box"])
    if not boxes:
        return None
    # Keep both hands/feet together. Never guess which of two people owns a detail.
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, bottom = max(b[0]+b[2] for b in boxes), max(b[1]+b[3] for b in boxes)
    dx, dy = .18*(right-left), .18*(bottom-top)
    x, y = max(0, left-dx), max(0, top-dy)
    rect = [x, y, min(1, right+dx)-x, min(1, bottom+dy)-y]
    return rect if .0005 <= rect[2]*rect[3] < .85 else None


def inspect(runner, path, p, sid, source, frame, query):
    unavailable = "Full view only. The local detail detectors are unavailable."
    if not runner or not hasattr(runner, "lane_dir"):
        return None, unavailable
    try:
        models, _ = vision.inventory()
        if not {"owl", "grounding"}.issubset(models):
            return None, unavailable
        label = "Still"
        with tempfile.TemporaryDirectory(prefix="studio_precision_") as folder:
            if source == "clip":
                span = cut.span(p, sid)
                index = frame if frame is not None else (span["in_f"]+span["out_f"]-1)//2
                path = vision.extract(path, [index], Path(folder))[0]
                label = f"Frame {index}"
            result = vision.invoke(dict(action="detect", models=models, files=[str(path)], indices=[None],
                                        query=[query]), runner)
            if result.get("errors"):
                return None, unavailable
            rect = region(result.get("detections", []))
            if not rect:
                return None, f"Full view only. No reliable {query} crop from both detectors."
            return (f"{label} · {query} detail", vision.preview(path, 768, rect)), "Detail located by Grounding DINO and OWLv2."
    except (ValueError, OSError, RuntimeError):
        return None, unavailable
