"""One reviewed contact or accessory at a time, bounded by the displayed mask."""
import copy
import secrets

from PIL import ImageChops, ImageOps

from . import accessories, anatomy, director_mark as mark, still_review


def selection(root,p,b,model):
    token = b["guided"]
    if not isinstance(token,dict) or b["source"]!="still" or b.get("focus"):
        raise ValueError("Reopen the anatomical check for this still.")
    context = still_review.context(p,b["id"],model,b["n"])
    report = still_review.read(root,p,context)
    if (not report or not context["anatomy"] or token.get("key")!=context["key"]
            or token.get("checked")!=report["checked"]):
        raise ValueError("The review changed. Open the latest anatomical check.")
    rows = report.get("anatomy",[])
    index = token.get("index")
    if type(index) is not int or not 0<=index<len(rows):
        raise ValueError("Select one reviewed contact.")
    row = rows[index]
    if (row["axis"] not in ("join","grip","accessory") or row["result"]=="match"
            or not row.get("points") or row["points"]!=b["points"]
            or row.get("prompt")!=b["message"] or b["message"]!=b["problem"]):
        raise ValueError("The proposed outline or correction changed. Reopen the check or use a manual edit.")
    return context["anatomy"],rows,index


def run(loop,b,j,tmp,original,mask,box,check):
    p,v,_ = check("Checking the selected wrist and contact references…")
    plan,baseline,index = selection(loop.root,p,b,j["model"])
    target = baseline[index]
    refs = {}
    for spec in plan.get("wrists",[]):
        check("Finding the accessory in the approved design…")
        key = (spec["item"],spec["kind"])
        refs[key] = accessories.reference(loop.root,p,dict(accessory=spec),loop.runner)
    ref = None
    if target.get("accessory") and target["target"]==target["accessory"]["side"]:
        d = target["accessory"]
        ref = refs[d["item"],d["kind"]]

    def vision(system,user,schema,images):
        check("Checking the edited hands, wrists and accessories…")
        return loop.infer(system,user,schema,images=images,expected_model=j["model"],ranking=True)

    def verify():
        current,_,_ = check("Checking the source version…")
        selection(loop.root,current,b,j["model"])

    for number in range(1,b["limit"]+1):
        verify()
        if hasattr(loop.runner,"rain_gate"):
            gate = loop.runner.rain_gate()
            if any(gate.get(k) for k in ("lane","rendering","h3_waiting")):
                raise ValueError("Another render needs the GPU. Retry when it finishes.")
        check(f"Rendering local repair {number} of {b['limit']}…")
        folder = tmp/str(number)
        folder.mkdir()
        seed = secrets.randbelow(2147483648)
        candidate = mark.render_patch(original,box,mask,b["message"],folder,seed,ref)
        if candidate is None:
            return dict(status="review",message="The edit left the selected area unchanged.")
        delta = ImageChops.difference(original,candidate)
        if ImageChops.multiply(delta,ImageOps.invert(mask).convert("RGB")).getbbox():
            raise ValueError("An edit changed pixels outside the repair. No draft was added.")
        dest = folder/"review.png"
        candidate.save(dest)
        check("Locating the corrected contacts…")
        rows = anatomy.review(dest,plan,vision,loop.runner)
        accessories.verify(loop.root,p,dest,rows,loop.runner,vision,refs)
        if len(rows)!=len(baseline) or rows[index]["axis"]!=target["axis"]:
            return dict(status="review",message="The crop could not be verified. No draft was added.")
        # Never accept a newly damaged contact to fix a different wrist.
        failed = next((r for i,r in enumerate(rows) if r["result"]=="discrepancy"
                       and (i==index or baseline[i]["result"]!="discrepancy")),None)
        verified = all(r["result"]=="match" for r in rows)
        attempt = dict(number=number,seed=seed,prompt=b["message"],anatomy=rows,
                       verdict="failed" if failed else "fixed" if verified else "unsure",
                       evidence=(failed or rows[index])["observation"])
        with loop.lock:
            j["attempts"].append(attempt)
        if failed:
            continue
        verify()
        with loop.lock:
            check("Saving the separate repair draft…")
            prov = dict(operation="anatomy_repair",from_version=v["n"],from_sha256=v["sha256"],
                        points=b["points"],prompt=b["message"],model=j["model"],verified=verified,
                        selection=target["axis"],accessory=target.get("accessory"),selected=number,
                        attempts=copy.deepcopy(j["attempts"]),seed=seed)
            draft = mark.save_image(loop.root,b,dest,prov)
            result = dict(status="checked" if verified else "review",draft=draft,selected=number,
                          message="Local checks passed. Review the draft before approval." if verified else
                                  "Draft saved. Check the uncertain details before approval.")
            j.update(result)
            return result
    return dict(status="review",message="A visible discrepancy remains. No repair draft was added.")
