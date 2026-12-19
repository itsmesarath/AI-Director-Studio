"""One offline inference job. Exiting returns all accelerator memory to the renderer."""
import base64
import io
import json
import sys
import time
from pathlib import Path

import torch
from PIL import Image, ImageOps


def read(path):
    with Image.open(path) as src:
        return ImageOps.exif_transpose(src).convert("RGB")


def encode(image, fmt="JPEG"):
    buf = io.BytesIO()
    image.save(buf, fmt, quality=86)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def proposals(output, image, labels, source, floor, tokens=None, limit=2):
    scores = output.logits[0].sigmoid()
    if tokens:
        ids, stop = tokens
        ends = [i for i, t in enumerate(ids) if t == stop]
        if len(ends) != len(labels):
            raise ValueError("Try a shorter object name.")
        starts = [1] + [e+1 for e in ends[:-1]]
        scores = torch.stack([scores[:, i:j].amax(1) for i, j in zip(starts, ends)], 1)
    guided = source == "reference"
    if guided:
        scores = scores.amax(1, keepdim=True)
    b = (output.target_pred_boxes if guided else output.pred_boxes)[0]
    boxes = torch.cat([b[:, :2] - b[:, 2:]/2, b[:, :2] + b[:, 2:]/2], 1)
    if not tokens:  # OWLv2 pads the bottom or right to a square
        boxes *= boxes.new_tensor([max(image.size)/d for d in image.size*2])
    boxes = boxes.clamp(0, 1)
    values, indices = scores.topk(8, dim=0)
    rows = []
    for col, label in enumerate(labels):
        accepted = []
        for val, idx in zip(values[:, col].tolist(), indices[:, col].tolist()):
            x, y, r, btm = boxes[idx].tolist()
            w, h = r-x, btm-y
            if min(w, h) < .01 or val < floor:
                continue
            def duplicate(a, b, c, d):
                inter = max(0, min(c, r)-max(x, a)) * max(0, min(d, btm)-max(y, b))
                return inter > .55 * (w*h+(c-a)*(d-b)-inter)
            if any(duplicate(*prev) for prev in accepted):
                continue
            accepted.append((x, y, r, btm))
            rows.append(dict(source=source, label=label, score=round(val, 4),
                             box=[round(k, 6) for k in (x, y, w, h)]))
            if guided or len(accepted) == limit:
                break
    return rows


def detect(key, path, image, ref, label, device, out):
    from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
    processor = AutoProcessor.from_pretrained(path, local_files_only=True)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(path, local_files_only=True,
                                                               use_safetensors=True).to(device).eval()
    labels = label if isinstance(label,list) else [label]
    args = processor(images=image, text=[labels], return_tensors="pt").to(device)
    tokens = None
    if key == "grounding":
        tokens = (args.input_ids[0].tolist(), processor.tokenizer.convert_tokens_to_ids("."))
    out["detections"].extend(proposals(model(**args), image, labels, key, .18 if tokens else .07, tokens))
    if key == "owl" and ref:
        args = processor(images=image, query_images=ref, return_tensors="pt").to(device)
        out["detections"].extend(proposals(model.image_guided_detection(**args), image,
                                           labels[:1], "reference", 0))


def detail_masks(path, image, device, rows, point=None,landmarks=None,loaded=None):
    """Segment local detections together, or a single point the editor pinned."""
    from transformers import Sam2VideoProcessor, Sam2VideoModel
    if not rows and point is None and not landmarks:
        return []
    if loaded is None:
        proc = Sam2VideoProcessor.from_pretrained(path, local_files_only=True)
        model = Sam2VideoModel.from_pretrained(path, local_files_only=True,
                                              use_safetensors=True).to(device).eval()
    else:
        proc,model=loaded
    session = proc.init_video_session(video=[image], inference_device=device, video_storage_device="cpu")
    w,h=image.size
    if landmarks:
        pts=[[u*w,v*h] for u,v in landmarks]
        proc.add_inputs_to_inference_session(inference_session=session,frame_idx=0,obj_ids=1,
            input_points=[[pts]],input_labels=[[[1]*len(pts)]])
        rows=[dict(label="Matched detail",score=None)]
    elif point is None:
        boxes=[]
        for row in rows:
            x,y,a,b=row["box"]
            boxes.append([x*w,y*h,(x+a)*w,(y+b)*h])
        proc.add_inputs_to_inference_session(inference_session=session,frame_idx=0,
            obj_ids=list(range(1,len(rows)+1)),input_boxes=[boxes])
    else:
        proc.add_inputs_to_inference_session(inference_session=session,frame_idx=0,obj_ids=1,
            input_points=[[[[point[0]*w,point[1]*h]]]],input_labels=[[[1]]])
        rows=[dict(label="Pinned detail",score=None)]
    pred=model(inference_session=session,frame_idx=0).pred_masks.float()
    logits=torch.nn.functional.interpolate(pred.reshape(len(rows),1,*pred.shape[-2:]),
                                           (h,w),mode="bilinear",align_corners=False)
    return [dict(row,mask=encode(Image.fromarray(bits),"PNG"))
            for row,bits in zip(rows,(logits[:,0]>0).byte().cpu().numpy()*255)]


def segment(path, frames, box, device, samples):
    from transformers import Sam2VideoProcessor, Sam2VideoModel
    proc = Sam2VideoProcessor.from_pretrained(path, local_files_only=True)
    model = Sam2VideoModel.from_pretrained(path, local_files_only=True,
                                          use_safetensors=True).to(device).eval()
    session = proc.init_video_session(video=frames, inference_device=device, video_storage_device="cpu")
    w, h = frames[0].size
    proc.add_inputs_to_inference_session(inference_session=session, frame_idx=0, obj_ids=1,
                                         input_boxes=[[box]])
    for i, frame in enumerate(frames):
        result = model(inference_session=session, frame_idx=i)
        logits = torch.nn.functional.interpolate(result.pred_masks.float().reshape(1, 1, *result.pred_masks.shape[-2:]),
                                                  (h, w), mode="bilinear", align_corners=False)
        mask = Image.fromarray((logits[0, 0] > 0).byte().cpu().numpy()*255)
        bounds = mask.getbbox()
        if not bounds:
            continue
        overlay = Image.new("RGBA", (w, h), (64, 226, 200))
        overlay.putalpha(mask.point(lambda a: a//2))
        overlay.thumbnail((900, 900))
        samples[i]["mask"] = encode(overlay, "PNG")
        x, y, r, b = bounds
        samples[i]["bounds"] = [x/w, y/h, (r-x)/w, (b-y)/h]


def embeddings(path, crops, device):
    from transformers import AutoImageProcessor, Dinov2Model
    proc = AutoImageProcessor.from_pretrained(path, local_files_only=True)
    model = Dinov2Model.from_pretrained(path, local_files_only=True,
                                        use_safetensors=True).to(device).eval()
    # Pad the long side into a square so the processor cannot cut off a boot or handle.
    chunks = []
    for i in range(0, len(crops), 16):
        images = [ImageOps.pad(im, (224, 224), color=(127, 127, 127)) for im in crops[i:i+16]]
        batch = proc(images=images, do_resize=False, do_center_crop=False, return_tensors="pt").to(device)
        chunks.append(model(**batch).last_hidden_state[:, 0].float())
    return torch.cat(chunks)


def compare(path, crops, ref, device):
    vectors = embeddings(path, [ref]+crops, device)
    return torch.nn.functional.cosine_similarity(vectors[:1], vectors[1:]).tolist()


def temporal_regions(path, frames, labels, device):
    """Redetect on each sample so a lost mask cannot propagate through the trim."""
    from transformers import AutoProcessor, AutoModelForZeroShotObjectDetection
    proc = AutoProcessor.from_pretrained(path, local_files_only=True)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(
        path, local_files_only=True, use_safetensors=True).to(device).eval()
    rows = []
    for frame in frames:
        args = proc(images=frame, text=[labels], return_tensors="pt").to(device)
        tokens = (args.input_ids[0].tolist(), proc.tokenizer.convert_tokens_to_ids("."))
        found = proposals(model(**args), frame, labels, "grounding", .25, tokens)
        rows.append([r for r in found if min(r["box"][2]*frame.width, r["box"][3]*frame.height) >= 18])
    return rows


def character_masks(path,frames,regions,device):
    from transformers import Sam2VideoProcessor, Sam2VideoModel
    pair=(Sam2VideoProcessor.from_pretrained(path,local_files_only=True),
          Sam2VideoModel.from_pretrained(path,local_files_only=True,use_safetensors=True).to(device).eval())
    output=[]
    for frame,rows in zip(frames,regions):
        image=frame.copy()
        image.thumbnail((1024,1024))
        # A cropped shin can be missed or classified together with the whole
        # boot. Obtain an independent SAM proposal above each high cuff.
        extra=[]
        for r in rows:
            x,y,w,h=r["box"]
            if r["label"]=="white sock" and .015<y<.14 and h>.04:
                extra.append(dict(label="above cuff",box=[x,0,w,y+.15*h],score=r["score"]))
        output.append(detail_masks(path,image,device,rows+extra,loaded=pair))
    return output


def temporal_scores(path, frames, rows, device):
    crops = []
    for frame, found in zip(frames, rows):
        for r in found:
            x,y,w,h = r["box"]
            crops.append(frame.crop([round(a*d) for a,d in zip([x,y,x+w,y+h],frame.size*2)]))
    if not crops:
        return []
    vectors = torch.nn.functional.normalize(embeddings(path, crops, device))
    # Return similarity scores to the analyser. Never persist feature vectors.
    for i, r in enumerate(r for found in rows for r in found):
        r["index"] = i
    return (vectors @ vectors.T).clamp(-1,1).cpu().tolist()


def correspond(paths,frames,device,query,anatomy=""):
    """Local re-detection at a cut, followed by two-way matching inside candidate silhouettes."""
    from transformers import AutoImageProcessor,Dinov2Model
    import numpy as np
    pairs=[]
    for frame in frames:
        found=dict(detections=[])
        detect("grounding",paths["grounding"],frame,None,[query],device,found)
        rows=[r for r in found["detections"] if r["score"]>=.21]
        pairs.append(detail_masks(paths["sam"],frame,device,rows))
    if not all(pairs):
        return dict(counts=list(map(len,pairs)),candidates=[])
    proc=AutoImageProcessor.from_pretrained(paths["dino"],local_files_only=True)
    model=Dinov2Model.from_pretrained(paths["dino"],local_files_only=True,use_safetensors=True).to(device).eval()
    def region(image,row):
        mask=Image.open(io.BytesIO(base64.b64decode(row.pop("mask")))).convert("L")
        if not mask.getbbox():
            return None
        x,y,r,d=mask.getbbox()
        if min(r-x,d-y)<18 or mask.histogram()[255]<image.width*image.height*.00045:
            return None
        pad=max(4,round(.09*max(r-x,d-y)))
        box=(max(0,x-pad),max(0,y-pad),min(image.width,r+pad),min(image.height,d+pad))
        im=image.crop(box)
        # Resize the crop in whole patches without stretching it into a square.
        a,b=[max(4,round(32*n/max(im.size))) for n in im.size]
        grid=mask.crop(box).resize((a,b),Image.Resampling.BOX)
        keep=torch.tensor(np.asarray(grid).flatten()>=160,device=device)
        if keep.sum().item()<12:
            return None
        patch=model.config.patch_size
        im=im.resize((a*patch,b*patch),Image.Resampling.LANCZOS)
        args=proc(images=im,do_resize=False,do_center_crop=False,return_tensors="pt").to(device)
        v=model(**args).last_hidden_state[0,1:].float()[keep]
        loc=keep.nonzero().flatten()
        coords=torch.stack([((loc%a+.5)/a*(box[2]-box[0])+box[0])/image.width,
                            ((loc//a+.5)/b*(box[3]-box[1])+box[1])/image.height],1)
        mask.thumbnail((768,768),Image.Resampling.BOX)
        mask=mask.point(lambda p:255 if p>=160 else 0)
        return (dict(crop=list(box),box=row["box"],score=row["score"],mask=encode(mask,"PNG")),
                torch.nn.functional.normalize(v,dim=1),coords,(keep,a,b))
    regions=[[item for row in rows if (item:=region(im,row))] for im,rows in zip(frames,pairs)]
    results=[]
    for i,(_,a,xy,_) in enumerate(regions[0]):
        for j,(target,b,uv,layout) in enumerate(regions[1]):
            sim=a@b.T
            scores,fwd=sim.max(1)
            back=sim.argmax(0)
            ids=torch.arange(len(a),device=device)
            keep=ids[(back[fwd]==ids)&(scores>.42)]
            keep=keep[scores[keep].argsort(descending=True)]
            # Distribute landmarks spatially. Repeated motifs must not dominate a match.
            links=[]
            for idx in keep[:160].tolist():
                x,y=xy[idx].tolist()
                u,v=uv[fwd[idx]].tolist()
                if all((x-l[0])**2+(y-l[1])**2>.00020 and (u-l[2])**2+(v-l[3])**2>.00020 for l in links):
                    links.append([round(k,5) for k in (x,y,u,v,scores[idx].item())])
                if len(links)>=48:
                    break
            # A segment can include a gap between a sleeve and a torso. Restrict its
            # interior to cells with a source counterpart or a close round trip.
            valid,cols,rows=layout
            strength=sim.max(0).values
            cutoff=max(.47,float(scores[keep].median())*.81 if len(keep) else .47)
            nearby=(uv[fwd[back]]-uv).norm(dim=1)<.065
            cells=torch.zeros_like(valid)
            cells[valid]=(strength>=cutoff)|((strength>.45)&nearby)
            tile=Image.fromarray(cells.view(rows,cols).byte().cpu().numpy()*255)
            x,y,r,d=target["crop"]
            canvas=Image.new("L",frames[1].size)
            canvas.paste(tile.resize((r-x,d-y),Image.Resampling.BILINEAR),(x,y))
            canvas.thumbnail((768,768),Image.Resampling.BOX)
            results.append(dict(i=i,j=j,links=links,mutual=len(keep),coverage=encode(canvas.point(lambda p:255 if p>=75 else 0),"PNG"),
                similarity=round(float(torch.nn.functional.cosine_similarity(a.mean(0),b.mean(0),dim=0)),4),
                support=round(float(scores[keep].median()) if len(keep) else 0,4)))
    anchors=dict(detections=[])
    if anatomy=="torso" and results:
        detect("grounding",paths["grounding"],frames[1],None,
               ["shirt buttons","collar","sleeve","shoulder","person","face","neck","belt buckle"],device,anchors)
    for best in (results if anatomy=="feet" else sorted(results,key=lambda r:-r["similarity"])[:1]):
        if len(best["links"])>=7:
            # A second segmentation from matched points has independent prompts.
            # Only the intersection can be edited.
            pts=[l[2:4] for l in best["links"][:10]]
            refined=detail_masks(paths["sam"],frames[1],device,[],landmarks=pts)[0]
            verified=Image.open(io.BytesIO(base64.b64decode(refined["mask"])))
            verified.thumbnail((768,768),Image.Resampling.BOX)
            best["verified"]=encode(verified.point(lambda p:255 if p>=160 else 0),"PNG")
    return dict(counts=list(map(len,regions)),regions=[[r[0] for r in side] for side in regions],
                candidates=results,anchors=anchors["detections"])


@torch.inference_mode()
def run(job):
    start = time.monotonic()
    torch.set_num_threads(4)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if job["action"] == "animcode_cut":
        import runpy
        split=runpy.run_path(str(Path(__file__).with_name("animcode_matte_worker.py")))["separate"]
        return split(job,device,read)
    if job["action"] == "anatomy_tracks":
        import runpy
        track = runpy.run_path(str(Path(__file__).with_name("anatomy_tracker.py")))["track"]
        return track(job, device, proposals)
    if job["action"] == "performance":
        import runpy
        measure = runpy.run_path(str(Path(__file__).with_name("performance_worker.py")))["measure"]
        return measure(job, device, embeddings)
    frames = [read(f) for f in job["files"]]
    image = frames[0]
    ref = read(job["reference"]) if job.get("reference") else None
    out = dict(device=device, errors={}, detections=[])
    def attempt(key, fn):
        path = job["models"].get(key)
        if not path:
            out["errors"][key] = "Model files unavailable"
            return
        try:
            fn(Path(path))
        except Exception as exc:
            print(key, type(exc).__name__, str(exc)[:600], file=sys.stderr)
            out["errors"][key] = "Insufficient device memory" if isinstance(exc, torch.OutOfMemoryError) else "Could not run locally"
        if device == "cuda":
            torch.cuda.empty_cache()
    if job["action"]=="character_views":
        def segment_views(path):
            from transformers import Sam2VideoProcessor, Sam2VideoModel
            proc=Sam2VideoProcessor.from_pretrained(path,local_files_only=True)
            model=Sam2VideoModel.from_pretrained(path,local_files_only=True,use_safetensors=True).to(device).eval()
            masks={}
            for frame,regions in zip(frames,job["regions"]):
                frame.thumbnail((1152,1152))
                rows=[]
                for label,(x,y,r,b) in regions.items():
                    rows.append(dict(label=label,box=[x/1000,y/1000,(r-x)/1000,(b-y)/1000]))
                for row in detail_masks(path,frame,device,rows,loaded=(proc,model)):
                    masks[row["label"]]=row["mask"]
            out["masks"]=masks
        attempt("sam",segment_views)
    elif job["action"] == "location":
        def location(path):
            sys.path.insert(0,str(Path(__file__).resolve().parent))
            from location_worker import build
            out["location"]=build(job["models"],frames,device,job["labels"],temporal_regions)
        attempt("da3",location)
    elif job["action"] == "correspond":
        attempt("dino",lambda path:out.update(match=correspond(job["models"],frames,device,job["query"],job.get("anatomy"))))
        if "da3" in job["models"] and not out["errors"]:
            def depth_pair(path):
                sys.path.insert(0,str(Path(__file__).resolve().parent))
                from reconstruction_worker import reconstruct
                out["scene"]=reconstruct(path,frames,device)
            attempt("da3",depth_pair)
    elif job["action"] == "detail":
        if job.get("point") is None:
            attempt("grounding", lambda path: detect("grounding",path,image,None,job["query"],device,out))
        if not out["errors"]:
            rows=sorted(out["detections"],key=lambda row:-row["score"])[:6]
            attempt("sam",lambda path: out.update(details=detail_masks(path,image,device,rows,job.get("point"))))
    elif job["action"] == "character":
        attempt("grounding", lambda path: out.update(regions=temporal_regions(path,frames,job["query"],device)))
        if not out["errors"]:
            attempt("sam",lambda path:out.update(regions=character_masks(path,frames,out["regions"],device)))
    elif job["action"] == "temporal":
        attempt("grounding", lambda path: out.update(regions=temporal_regions(path, frames, job["query"], device)))
        if not out["errors"]:
            attempt("dino", lambda path: out.update(scores=temporal_scores(path, frames, out["regions"], device)))
    elif job["action"] == "hands":
        attempt("grounding", lambda path: detect("grounding",path,image,None,job["query"],device,out))
    elif job["action"] == "detect":
        for key in ("owl", "grounding"):
            attempt(key, lambda path: detect(key, path, image, ref, job["query"], device, out))
    else:
        samples = out["samples"] = [dict(frame=f) for f in job["indices"]]
        def pixels(rect):
            x, y, w, h = rect
            return [round(a*d) for a, d in zip([x, y, x+w, y+h], image.size*2)]
        attempt("sam", lambda path: segment(path, frames, pixels(job["rect"]), device, samples))
        crops, seen = [], []
        for i, (frame, sample) in enumerate(zip(frames, samples)):
            thumb = frame.copy()
            thumb.thumbnail((768, 768))
            sample["image"] = encode(thumb)
            region = sample.get("bounds") or (job["rect"] if i == 0 else None)
            if region:
                crop = frame.crop(pixels(region))
                crops.append(crop)
                seen.append(sample)
                preview = crop.copy()
                preview.thumbnail((384, 384))
                sample["crop"] = encode(preview)
        if ref:
            def embed(path):
                for sample, value in zip(seen, compare(path, crops, ref, device)):
                    sample["similarity"] = round(value, 3)
            attempt("dino", embed)
    out["seconds"] = round(time.monotonic()-start, 1)
    return out


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin)), allow_nan=False))
