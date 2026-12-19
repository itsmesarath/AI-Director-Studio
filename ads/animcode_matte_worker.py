"""SAM 2.1 masks for an AnimCode art layer. All inputs are local and server-resolved."""
import base64


def encode(bits):
    import numpy as np
    # Runs in row-major order. Each pair of 24-bit offsets encodes one span.
    changes=np.flatnonzero(np.diff(np.r_[False,bits.ravel(),False]))
    octets=changes.astype(">u4").view("uint8").reshape(-1,4)[:,1:]
    return base64.b64encode(octets.tobytes()).decode("ascii")


def separate(job,device,read):
    import torch
    import numpy as np
    from PIL import Image
    from transformers import Sam2VideoProcessor, Sam2VideoModel
    image=read(job["file"])
    image.thumbnail((1280,1280),Image.Resampling.LANCZOS)
    path=job["path"]
    proc=Sam2VideoProcessor.from_pretrained(path,local_files_only=True)
    model=Sam2VideoModel.from_pretrained(path,local_files_only=True,use_safetensors=True).to(device).eval()
    session=proc.init_video_session(video=[image],inference_device=device,video_storage_device="cpu")
    w,h=image.size
    actors=job["actors"]
    boxes=[]
    for a in actors:
        p=a["pins"]
        xs,ys=zip(*[(x*w/100,y*h/100) for x,y in p.values()])
        d=max(w*.015,(p["right"][0]-p["left"][0])*w/100)
        x=(p["left"][0]+p["right"][0])*w/200
        y=(p["left"][1]+p["right"][1])*h/200
        boxes.append([max(0,min(min(xs)-d,x-2.1*d)),max(0,y-2.65*d),
                      min(w,max(max(xs)+d,x+2.1*d)),min(h,max(max(ys)+2*d,y+10*d))])
    # Use bounding boxes first. Dense positive skin landmarks can exclude clothing.
    hints={}
    count=max(len(a.get("seeds",[])) for a in actors)
    if count:
        pts,labels=[],[]
        for actor in actors:
            seeds=actor.get("seeds",[])
            pts.append([[x*w/100,y*h/100] for x,y,_ in seeds]+[[0,0]]*(count-len(seeds)))
            labels.append([v for _,_,v in seeds]+[-1]*(count-len(seeds)))
        hints=dict(input_points=[pts],input_labels=[labels])
    proc.add_inputs_to_inference_session(inference_session=session,frame_idx=0,
        obj_ids=list(range(1,len(actors)+1)),input_boxes=[boxes],**hints)
    with torch.inference_mode():
        pred=model(inference_session=session,frame_idx=0).pred_masks.float()
        logits=torch.nn.functional.interpolate(pred.reshape(len(actors),1,*pred.shape[-2:]),
              (h,w),mode="bilinear",align_corners=False)[:,0].cpu().numpy()
    winner=np.argmax(logits,axis=0)
    masks=[(score>0)&(winner==i) for i,score in enumerate(logits)]
    while True:
        runs=[encode(bits) for bits in masks]
        if sum(map(len,runs))<=34000 or max(w,h)<420:
            break
        w,h=round(w*.8),round(h*.8)
        masks=[np.asarray(Image.fromarray(bits).resize((w,h),Image.Resampling.NEAREST)) for bits in masks]
    return dict(mattes=[dict(w=w,h=h,runs=run) for run in runs])
