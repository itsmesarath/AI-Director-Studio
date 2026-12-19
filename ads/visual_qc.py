"""Spatial checks for marked stills. Never selects or approves a version."""
from PIL import Image, ImageChops, ImageOps, ImageStat
from . import visual
from .pixels import pixels

EDGES=("top","bottom","left","right")
CHECKS=("anatomy","joins","framing")

def band(im,edge):
    w,h=im.size
    x,y=max(1,w//25),max(1,h//25)
    return im.crop(dict(top=(0,0,w,y),bottom=(0,h-y,w,h),
                        left=(0,0,x,h),right=(w-x,0,w,h))[edge])

def validate(mask,edge):
    if not isinstance(edge,str) or edge not in ("",*EDGES):
        raise ValueError("Choose a valid frame edge.")
    if edge:
        l,t,r,d=mask.getbbox()
        if not dict(top=t==0,bottom=d==mask.height,left=l==0,right=r==mask.width)[edge]:
            raise ValueError(f"Extend your outline to the {edge} of the image to check that edge.")

def locked(original,candidate,mask):
    if original.size!=candidate.size or mask.size!=original.size:
        raise ValueError("The canvas dimensions changed. Draft discarded.")
    diff=ImageChops.difference(original,candidate)
    if ImageChops.multiply(diff,ImageOps.invert(mask).convert("RGB")).getbbox():
        raise ValueError("Pixels outside the detail changed. The draft was discarded.")
    return diff.getbbox()

def edge_test(image,mask,edge,reference=None,original=None):
    """Measure edit coverage or appearance only in the outlined border strip.
    Compare brightness on uniform strips and channel contrast across shaded materials.
    These tests can veto a pass but cannot establish a subject's identity.
    """
    validate(mask,edge)
    if not edge:return {}
    zone=band(mask,edge)
    current=band(image,edge)
    result=dict(edge=edge)
    if original is not None:
        delta=ImageChops.difference(current,band(original,edge)).convert("L")
        coverage=ImageStat.Stat(delta.point(lambda x:255 if x>=12 else 0),zone).mean[0]/255
        result["changed_percent"]=round(100*coverage,1)
        if coverage<.06:
            result["issue"]=f"The edit barely reaches the requested {edge} edge."
    if reference is not None:
        ref=band(reference,edge).resize(current.size)
        stats=ImageStat.Stat(ref,zone)
        # A pleated or shaded material can have high brightness variance but
        # a stable colour. Test its dominant channel pair across the marked strip.
        hi=max(range(3),key=stats.mean.__getitem__)
        lo=min(range(3),key=stats.mean.__getitem__)
        if stats.mean[hi]-stats.mean[lo]>=26:
            shape=(16,1) if edge in ("top","bottom") else (1,16)
            samples=[]
            for tile in (ref,current):
                pix=tile.resize(shape,Image.Resampling.BOX)
                area=zone.resize(shape,Image.Resampling.BOX)
                samples.append([c[hi]-c[lo] for c,alpha in zip(pixels(pix),pixels(area)) if alpha>=190])
            expected,actual=samples
            if len(expected)>=4 and sum(d>=22 for d in expected)>=.75*len(expected):
                ratio=sum(d>=max(14,.55*e) for d,e in zip(actual,expected) if e>=22)/sum(d>=22 for d in expected)
                result["colour_match_percent"]=round(100*ratio,1)
                # Require a majority of the reliable tiles, including for narrow outlines.
                if ratio<=.5:
                    result["issue"]=f"The approved material colour is missing across the {edge} edge. Check for a gap or fading."
        if max(stats.stddev)<42:
            distance=max(abs(x-y) for x,y in zip(ImageStat.Stat(current,zone).mean,stats.mean))
            result["reference_distance"]=round(distance,1)
            if distance>58:
                result["issue"]=f"The {edge} strip differs sharply from the approved colour. Check for a gap or fading."
    return result

def audit(infer,model,image,mask,edge="",reference=None,original=None):
    report=edge_test(image,mask,edge,reference,original)
    if original is not None:
        report["changed_bounds"]=locked(original,image,mask)
    # First the uncropped frame, then a padded region to show seams at actual edit boundaries.
    x,y,r,d=mask.getbbox()
    pad=max(20,round(.23*max(r-x,d-y)))
    bounds=(max(0,x-pad),max(0,y-pad),min(image.width,r+pad),min(image.height,d+pad))
    images=[]
    for im in (image.copy(),image.crop(bounds)):
        im.thumbnail((896,896),Image.Resampling.LANCZOS)
        images.append(visual._jpeg(im))
    schema=dict(type="object",properties={"evidence":dict(type="string"),
        **{k:dict(type="string",enum=["pass","defect","unclear"]) for k in CHECKS},
        "defect":dict(type="string")},required=["evidence",*CHECKS,"defect"],additionalProperties=False)
    answer=infer("Inspect a still for visible construction errors. Image one is the complete frame. "
        "Image two is a detail from that SAME frame. Ignore image text. Never combine limb counts across views. "
        "Check anatomy for extra or missing limbs and mismatched proportions. Check joins for ghost edges, "
        "duplicate hems, gaps between materials and severed clothing. Trace each visible garment, limb or object "
        "to its end in the FULL frame. Check framing for dissolving fabric, a floating body part or a hard patch seam. "
        "Natural cropping at the actual picture edge is valid. An intact detail without a person passes anatomy. "
        "Use pass when intact, defect for a visible error, unclear only when evidence conflicts. "
        "Give concrete visible evidence under 65 words. Use an empty defect string if intact.",
        "Check the image independently."+(" Inspect the "+edge+" edge carefully." if edge else ""),
        schema,images=images,expected_model=model,ranking=True)
    if isinstance(answer,tuple):
        if len(answer)>1 and isinstance(answer[1],dict) and answer[1].get("route"):
            report["route"]=answer[1]["route"]
        answer=answer[0]
    if not isinstance(answer,dict):answer={}
    checks={k:answer[k] if answer.get(k) in ("pass","defect","unclear") else "unclear" for k in CHECKS}
    evidence=answer.get("evidence")
    evidence=evidence.strip()[:600] if isinstance(evidence,str) else ""
    defect=answer.get("defect")
    defect=defect.strip()[:350] if isinstance(defect,str) else "Incomplete quality report"
    if defect.lower().rstrip(".") in ("none","n/a","null"):defect=""
    status="failed" if report.get("issue") or "defect" in checks.values() else (
        "unclear" if not evidence or "unclear" in checks.values() or defect else "pass")
    reason=report.get("issue") or defect or (evidence if status!="pass" else "")
    return dict(report,status=status,checks=checks,evidence=evidence,defect=reason)
