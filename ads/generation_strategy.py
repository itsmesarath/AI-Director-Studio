"""Spend at most one extra clip render, using only verified production evidence."""
from collections import deque

from . import benchmark, learning, visual_repair

ISSUES={"sharp":"sharpness","burn":"texture buildup","hold":"frozen frames",
        "drift":"colour drift","cut":"cut timing","opening":"opening alignment",
        "sound":"audio","motion":"motion","scene":"scene continuity"}


def recent(root,p):
    # The archive is local to this film. Age out unsuccessful strategies as new
    # evidence arrives. Never treat a paused or interrupted attempt as a failure.
    memory=deque(maxlen=12)
    if not learning.paused(p):
        for run in benchmark.history(root,p):
            for row in run["steps"]:
                remember(memory,row)
    return memory


def remember(memory,row):
    choice=row.get("strategy")
    if (row.get("kind")=="clip" and row.get("state") in ("approved","review")
            and isinstance(choice,dict) and choice.get("action") in ("repair","retry")
            and choice.get("scope") and type(choice.get("passed")) is bool):
        memory.append(choice)


def choose(p,sid,take,entry,decision,job,model,memory):
    """Choose only among supported interventions. History can limit cost, never waive QC."""
    if entry["passed"]:
        return dict(action="accept",reason="First take passed all checks."),None
    if not job["retry"]:
        return dict(action="hold",reason="Retries are off. Review the first take."),None
    fix=visual_repair.clip_fix(p,sid,take,decision) if job.get("repair_visual") else None
    prov=take.get("provenance") or {}
    if fix:
        # Reference-only and freeform prompts may lack addressable H3 sections.
        # Test on a disposable copy so a bad target cannot stop the film queue.
        try:
            visual_repair.guide(dict(prompt=prov.get("prompt") or "",prompt_source=prov["prompt_source"]),fix)
        except ValueError:
            fix=None
    issues=sorted(decision.technical)
    # A splice cannot fix the source soundtrack or defects elsewhere in the take.
    # A missing cut can be corrected by just the affected insert.
    if issues and not (issues==["cut"] and fix and fix["reason"]=="missing view"):
        fix=None
    if not fix and not issues:
        return dict(action="hold",reason="Review the flagged detail. No automatic correction applies."),None
    action="repair" if fix else "retry"
    scope=dict(model=model,engine=prov.get("engine"),quality=prov.get("quality"),
               views=len(p["shots"][sid].get("cuts") or [{}]),
               fault=fix["reason"] if fix else issues)
    matching=[]
    if not learning.paused(p) and scope["engine"]:
        matching=[r for r in memory if r["scope"]==scope and r["action"]==action][-2:]
    label=fix["reason"] if fix else ", ".join(ISSUES.get(k,k) for k in issues)
    if len(matching)==2 and not any(r["passed"] for r in matching):
        return dict(action="hold",reason=f"The last two similar attempts failed QC ({label}). Review before rendering again."),None
    reason=(f"Correct {label} in view {fix['view']} and preserve the other views." if fix else
            f"Render with a fresh seed after a measured problem with {label}.")
    choice=dict(action=action,reason=reason)
    if not learning.paused(p):
        choice["scope"]=scope
    return choice,fix

