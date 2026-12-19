"""Bounded still generation and comparison. Never change approval or the saved direction."""
import re
from . import sequence as SQ, shotruns as SR, visual_refs as VR, predictive


def generation(root, p, sid, runner, verify=False):
    why = SR._no_still(p,sid)
    if why:
        raise ValueError(why)
    card = SR.still_dry_run(root,p["name"],runner,sid,engine="ideogram_46_dev")
    if card["blocked"]:
        raise ValueError(card["blocked"])
    predictive.guard(card,{})
    pl = card["plan"]
    if pl.get("unreferenced"):
        raise ValueError("Check missing references first. " + ", ".join(pl["unreferenced"]))
    if card["in_force"]["source"] != "built":
        raise ValueError("This shot uses custom wording. Use Make the still to preserve your prompt.")
    if not pl.get("image_direction"):
        raise ValueError("Check the Ideogram references in Make the still.")
    refs = []
    for r in pl["inputs"]:
        if verify:
            VR.verified(root,p["name"],r)
        refs.append(dict(id=r["item"],name=p["library"][r["item"]]["name"],n=r["n"],
                         file=r["file"],sha=r["sha256"],detail=r.get("detail")))
    stamp = SQ.digest([refs,pl["image_direction"],card["prediction"]["key"],pl.get("blocking"),
                       pl["width"],pl["height"]])
    return dict(stamp=stamp,refs=refs,camera=pl["image_direction"]["camera"],
                lighting=pl["image_direction"]["lighting"])


def correction(report, refs):
    if report.get("precision_reframe"):
        from . import precision_direction
        return precision_direction.reframe(report)
    if report.get("category")=="creative":
        from . import creative_supervision
        return creative_supervision.correction(report)
    if (report.get("category")!="composition" or report.get("visibility")!="visible"
            or report.get("result")!="discrepancy" or report.get("decision") in ("accepted","intentional")):
        return None
    issues=[r for r in report.get("composition",[]) if r.get("result")=="discrepancy"]
    if len(issues)!=1 or not issues[0].get("correction"):
        return None
    row=issues[0]
    axis=row["axis"]
    if axis in ("camera","blocking","scale"):
        return dict(method="generate",item="frame",name=row["label"],category=axis,
                    change="Rebuild from the approved references and shot direction with a new seed.")
    if axis not in ("prop","background","gaze","lighting"):
        return None
    ref=None
    if axis in ("prop","background"):
        ref=next((x for x in refs if x["id"]==row.get("reference")),None)
        if not ref:
            return None
    change=re.sub(r"\bimage\s+[2-9]\b","image 2" if ref else "the scene",row["correction"],flags=re.I)
    return dict(method="edit",item=ref["id"] if ref else "frame",name=row["label"],category=axis,
                detail=False,change=f"Change only {row['label']}. {change} Keep the remaining composition, costume and identities unchanged.")


def findings(report):
    """Use the same criteria on each version. Uncertainty cannot clear a visible issue."""
    keys={r["axis"]:r["result"] for r in report.get("composition",[])}
    for r in (report.get("creative") or {}).get("rows",[]):
        keys["creative_"+r["axis"]]=r["result"]
    detail=report.get("detail_review") or report
    keys["detail"]=detail.get("result","manual")
    if report.get("reported_issue"):
        keys["reported"]=report["reported_issue"]["result"]
    if report.get("hand_check"):
        keys["hands"]=report["hand_check"]["result"]
    return keys


def recommend(history):
    if not history:
        return None
    first=best=history[0]
    for row in history[1:]:
        a,b=best["checks"],row["checks"]
        # Never trade a passed criterion for an unverified one, or recommend a
        # version with changed inputs, a missing check or a new defect.
        if (row["blocked"] or a.keys()!=b.keys() or "manual" in b.values()
                or any((a[k]=="match" and b[k]!="match") or
                       (a[k]!="discrepancy" and b[k]=="discrepancy") for k in a)):
            continue
        if any(b[k]=="match" and a[k]!="match" for k in a):
            best=row
    if best["blocked"] or "manual" in best["checks"].values():
        return None
    complete=all(x=="match" for x in best["checks"].values())
    message=("All reviewed details match." if complete else
             "No draft has a clear advantage. Keep the source for review." if best is first and len(history)>1 else
             "More checks passed without losing a previous match. Review remaining concerns." if best is not first else
             "Review the unresolved details before approval.")
    return dict(n=best["n"],sha256=best["sha256"],reason=message,complete=complete)
