"""Grounded object proposals followed by a single SAM 2 image pass. Offline CPU worker."""
import base64
import io
import json
from pathlib import Path
import sys

LABELS = ["roof", "window", "street lamp", "street", "tree", "plant", "umbrella",
          "puddle", "sky", "awning", "sidewalk"]
CLASSES = {"street lamp": "lamp", "street": "ground", "sidewalk": "ground",
           "tree": "leaves", "plant": "leaves"}
FLOORS = {"lamp": .44, "ground": .30, "leaves": .30, "umbrella": .40, "puddle": .34,
          "roof": .29, "sky": .37, "window": .34, "awning": .38}


def candidates(rows):
    chosen = []
    for row in sorted(rows, key=lambda x: -x["score"]):
        kind = CLASSES.get(row["label"], row["label"])
        x,y,w,h = row["box"]
        if row["score"] < FLOORS[kind] or w*h < .00045:
            continue
        if kind == "sky" and (y > .20 or h > .86):
            continue
        if kind in ("puddle","ground") and y+h < .51:
            continue
        if kind == "roof" and y > .67:
            continue
        if kind == "lamp" and w > .34:
            continue
        if kind == "puddle" and (w*h > .28 or row["score"] < .42):
            continue
        # A canopy box can sit fully inside a second box covering the shaft too.
        if kind in ("umbrella","roof","awning") and any(k=="umbrella" and
                min(w,c) >= .7*max(w,c) and
                max(0,min(x+w,a+c)-max(x,a))*max(0,min(y+h,b+d)-max(y,b)) > .85*min(w*h,c*d)
                for k,_,(a,b,c,d) in chosen):
            continue
        # The same tree, paving or canopy often gets two synonyms.
        if any(min(x+w,a+c)-max(x,a) > .82*max(w,c) and
               min(y+h,b+d)-max(y,b) > .82*max(h,d)
               for _,_,(a,b,c,d) in chosen):
            continue
        chosen.append((kind,row["score"],row["box"]))
    return chosen[:16]


def detect(image, path):
    from vision26_worker import proposals
    from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
    proc = AutoProcessor.from_pretrained(path, local_files_only=True)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(
        path, local_files_only=True, use_safetensors=True).eval()
    args = proc(images=image, text=[LABELS], return_tensors="pt",
                size={"shortest_edge":672,"longest_edge":1100})
    tokens = args.input_ids[0].tolist(), proc.tokenizer.convert_tokens_to_ids(".")
    return candidates(proposals(model(**args), image, LABELS, "grounding", .29, tokens))


def masks(image, path, rows):
    import torch
    from transformers import Sam2VideoProcessor, Sam2VideoModel
    proc = Sam2VideoProcessor.from_pretrained(path, local_files_only=True)
    model = Sam2VideoModel.from_pretrained(path, local_files_only=True, use_safetensors=True).eval()
    session = proc.init_video_session(video=[image], inference_device="cpu", video_storage_device="cpu")
    w,h = image.size
    boxes = [[x*w,y*h,(x+dx)*w,(y+dy)*h] for _,_,(x,y,dx,dy) in rows]
    proc.add_inputs_to_inference_session(inference_session=session, frame_idx=0,
                                         obj_ids=list(range(1,len(rows)+1)), input_boxes=[boxes])
    result = model(inference_session=session, frame_idx=0)
    logits = result.pred_masks.float()
    return torch.nn.functional.interpolate(logits.reshape(len(rows),1,*logits.shape[-2:]),
        (h,w),mode="bilinear",align_corners=False)[:,0].gt(0).numpy()


def combine(size, rows, regions):
    import numpy as np
    # Preserve small, specific surfaces over larger ones, e.g. a puddle inside the road.
    w,h = size
    atlas = np.zeros((h,w), dtype=np.uint8)
    items = []
    priority = {"sky":0, "ground":0, "roof":1, "leaves":2, "awning":3, "umbrella":4}
    order = sorted(range(len(rows)), key=lambda i:(priority.get(rows[i][0],5), rows[i][1]))
    for i in order:
        kind,score,(x,y,dx,dy) = rows[i]
        mask = regions[i]
        pixels = int(mask.sum())
        if pixels < max(45, w*h*dx*dy*.035):
            continue
        inside = mask[int(h*y):round(h*(y+dy)),int(w*x):round(w*(x+dx))]
        if inside.sum() < .72*pixels:
            continue
        atlas[mask] = len(items)+1
        items.append(dict(kind=kind, score=score))
    visible = []
    final = np.zeros_like(atlas)
    for i,item in enumerate(items,1):
        yy,xx = np.where(atlas==i)
        if len(xx)<45:
            continue
        final[yy,xx] = len(visible)+1
        # For a lamp, aim at the lantern, not halfway down the post.
        if item["kind"]=="lamp":
            head = yy <= yy.min()+.17*(yy.max()-yy.min())
            xx,yy = xx[head],yy[head]
        k = ((xx-xx.mean())**2+(yy-yy.mean())**2).argmin()
        visible.append(dict(item, x=round(float(xx[k])/w,5), y=round(float(yy[k])/h,5)))
    return final,visible


def run(src, grounding, sam, target):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import torch
    from PIL import Image, ImageOps
    torch.set_num_threads(min(6,torch.get_num_threads()))
    with Image.open(src) as im:
        if im.width*im.height > 24000000:
            raise ValueError("The location exceeds the set editor's size limit.")
        image = ImageOps.exif_transpose(im).convert("RGB")
    with torch.inference_mode():
        rows = detect(image,grounding)
        image.thumbnail((960,960),Image.Resampling.LANCZOS)
        regions = masks(image,sam,rows) if rows else []
        atlas,items = combine(image.size,rows,regions)
    buf = io.BytesIO()
    Image.fromarray(atlas).save(buf,format="PNG")
    Path(target).write_text(json.dumps(dict(items=items,png=base64.b64encode(buf.getvalue()).decode()),
                                       separators=(",",":"),allow_nan=False),encoding="ascii")


if __name__=="__main__":
    run(*sys.argv[1:])
