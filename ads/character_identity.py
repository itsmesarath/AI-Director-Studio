"""Independent Ideogram character plates. Only explicit approvals can augment a still."""
import asyncio
import re
import secrets
import tempfile
import time
from pathlib import Path
from PIL import Image,ImageOps
from . import project as P, sequence as SQ, visual_refs as VR, identity, compile as CP
from . import identity_review as IR, learning

ENGINE="ideogram_46_dev"
VIEWS={
    "front":("Front","Straight-on full length portrait, facing the viewer. Both complete arms hang down naturally, one on each side. Both wrists, both hands and all fingertips clearly visible beside the thighs. Include the whole figure down to both feet."),
    "profile":("Profile","Turn the entire character to a strict side profile facing screen right, head and feet pointing right. Show one ear, one eye, whole body and both shoes."),
    "back":("Back","Turn the entire character away from the viewer. A direct rear view from crown to heels. Show the back of the hair, garment and shoes."),
    "neutral":("Neutral","Close portrait of this character from the shoulders up, straight on. Relaxed mouth and brows. Preserve facial proportions and hairstyle."),
    "smile":("Soft smile","Close portrait from the shoulders up. Same face with a small genuine smile, softened eyes and slightly lifted cheeks."),
    "concern":("Concern","Close portrait from the shoulders up. Same face, inward raised brows, lips gently pressed, subtle concern."),
    "wardrobe":("Wardrobe","Tight clothing study, neck to hips, both shoulders and sleeves visible. Keep exact collar, seams, fasteners, patterns and layers. Fill the image with the worn garment."),
    "hands":("Hands","Zoom in on image 1 from the waist to mid-thigh, straight on. Keep the original resting pose. Show exactly two hands, one hanging down on the far left and one on the far right, each connected to its own wrist. Clothing fills the space between them. Preserve wrist accessories on the same side. Each hand has a thumb and four fingers."),
    "footwear":("Footwear","Tight detail of this person's lower legs only, from knees to the ground. Keep the exact leg proportions, sock height and footwear of image 1. Show both feet completely, including toes and heels."),
}
HINTS=[
    ("footwear",r"\b(?:boots?|shoes?|feet|footwear|socks?|ankles?|sandals?)\b"),
    ("hands",r"\b(?:hands?|fingers?|thumb|palm|wrists?|grip|knuckles)\b"),
    ("wardrobe",r"\b(?:shoulders?|sleeves?|cuffs?|collar|fabric|coat|shirt|dress|jacket)\b"),
    ("back",r"\b(?:from behind|rear view|back (?:to|towards?) (?:the )?(?:camera|viewer)|walks? away|back view)\b"),
    ("profile",r"\b(?:profile|side view|side on|side-on)\b"),
    ("smile",r"\b(?:smil\w*|grin\w*|delighted|joyful|laugh\w*)\b"),
    ("concern",r"\b(?:worried|concern\w*|anxious|fearful|uneasy)\b"),
]
def active(item,key):
    bank=item.get("identity_views",{}).get(key,{})
    base=SQ.approved(item)
    return next((v for v in bank.get("versions",[]) if base and v["n"]==bank.get("approved")
                 and v["parent"]==base["sha256"] and v["parent_n"]==base["n"]),None)


def wanted(p,sid,iid):
    from . import lint,blocking
    sh=p["shots"][sid]
    people=[i for i in blocking.frame_items(p,sid) if p["library"][i]["kind"]=="person"]
    if iid not in people:
        return None
    cut=(sh.get("cuts") or [{}])[0]
    opening=sh.get("opens") or cut.get("action") or ""
    text=" ".join(str(x or "") for x in (cut.get("framing"),cut.get("subject"),opening))
    if len(people)>1:
        # A named detail ("Mili's little left hand") is stronger than the shot subject.
        names=[p["library"][i]["name"] for i in people]
        owner=p["library"][iid]["name"]
        if not owner or names.count(owner)!=1:
            return None
        parts=re.split(r"\b("+"|".join(re.escape(n) for n in sorted(names,key=len,reverse=True))+r")\b",opening,flags=re.I)
        details=[part for name,part in zip(parts[1::2],parts[2::2]) if name.casefold()==owner.casefold()
                 and re.match(r"['’]s\s",part)]
        if details:
            text=" ".join(re.split(r"[,.;]|\b(?:and|while|beside)\b",x,maxsplit=1)[0][:72] for x in details)
        elif (cut.get("subject") or "").strip().casefold()==owner.casefold():
            text=str(cut.get("framing") or "")
        else:
            return None
    size=lint.size_of(cut)
    for key,pattern in HINTS:
        if key in ("wardrobe","footwear","hands") and size not in ("CU","ECU"):
            continue
        if key in ("smile","concern") and size in ("EWS","WS","MWS"):
            continue
        if re.search(pattern,text,re.I):
            return key
    if size in ("CU","MCU") and re.search(r"\b(?:face|eyes|portrait|headshot|expression)\b",text,re.I):
        return "neutral"
    if re.search(r"\b(?:front view|front.on|facing (?:the )?(?:camera|viewer))\b",text,re.I):
        return "front"
    return None


def support(p,sid,plan,capacity):
    if len(SQ.slots(plan))>=min(4,capacity):
        return
    for r in plan.get("inputs",[]):
        iid=r["item"]
        item=p["library"][iid]
        if item.get("kind")!="person" or not item.get("identity_views"):
            continue
        key=wanted(p,sid,iid)
        ref=active(item,key)
        if not ref or r.get("sha256")!=ref["parent"]:
            continue
        if any(s.get("identity_view") for s in plan.get("support",[])):
            return
        plan.setdefault("support",[]).append(dict(item=iid,identity_view=key,n=ref["n"],
            file=ref["file"],sha256=ref["sha256"],parent=ref["parent"]))
        return


def prompt(p,iid,key):
    item=p["library"][iid]
    if key not in VIEWS or (key in ("smile","concern") and CP.sacred(p,item)):
        raise ValueError("Choose an available view for this character.")
    source=identity.portrait(p,iid)
    memory=item.get("visual_memory") or {}
    return " ".join(filter(None,[
        "Edit image 1 to create one isolated character reference. "+VIEWS[key][1],
        "Use the same individual from image 1. Preserve age, build, anatomy, skin tone, wardrobe colours, materials, accessories on the same anatomical side and illustration technique. Plain neutral background. Single view without panels, captions or lettering.",
        str(p.get("text",{}).get("style") or "")[:320],
        memory.get("traits") if memory.get("sha256")==source["sha256"] else "",
        *(r["instruction"] for r in IR.lessons(p,iid,key)),
        CP.respect_line(p,[item],posed=True,face=key not in ("back","hands","wardrobe","footwear"))]))


def stamp(p,b):
    if (p["created"],p["rev"])!=(b.get("created"),b.get("rev")):
        raise P.Conflict("The film changed. Reopen Character Identity.")
    v=identity.portrait(p,b["id"])
    if (v["n"],v["sha256"])!=(b.get("n"),b.get("sha256")):
        raise P.Conflict("The approved portrait changed. Reopen Character Identity.")
    if p["library"][b["id"]].get("locked"):
        raise ValueError("Unlock the character before changing its views.")
    return v


def decide(root,b):
    with P.locked(root,b["name"]):
        p=P.load(root,b["name"])
        parent=stamp(p,b)
        key=b["view"]
        prompt(p,b["id"],key)
        bank=p["library"][b["id"]].get("identity_views",{}).get(key,{})
        v=next((x for x in bank.get("versions",[]) if x["n"]==b.get("version") and
                x["sha256"]==b.get("view_sha") and x["parent"]==parent["sha256"] and x["parent_n"]==parent["n"]),None)
        if not v:
            raise P.Conflict("That view has changed. Reopen Character Identity.")
        if b["op"]=="approve":
            if IR.status(v) in ("Mismatch","Unclear") and b.get("reviewed")!=v["sha256"]:
                raise ValueError("Check the AI findings before approving this view.")
            VR.verified(root,p["name"],parent)
            VR.verified(root,p["name"],v)
            bank["approved"]=v["n"]
        elif b["op"]=="unlink" and bank.get("approved")==v["n"]:
            bank.pop("approved")
        else:
            raise P.Conflict("Select the active view.")
        P.save(root,p)
        return dict(rev=p["rev"])


class Studio:
    def __init__(self,root,runner,visual=None,reviewer=None):
        self.root,self.runner=root,runner
        self.visual,self.reviewer=visual,reviewer
        self.job={}
        self.task=None

    def busy(self,name):
        return bool(self.job.get("running") and self.job["name"]==name)

    def engine(self):
        return next((x for x in self.runner.engines() if x["id"]==ENGINE and x.get("usable")),None) if self.runner else None

    def card(self,p,iid):
        base=identity.portrait(p,iid)
        it=p["library"][iid]
        shots={sid:wanted(p,sid,iid) for sid in P.film_order(p)}
        rows=[]
        for key,(title,_) in VIEWS.items():
            if key in ("smile","concern") and CP.sacred(p,it):
                continue
            history=IR.versions(it,key,base)
            versions=[dict(v,review=IR.current(v),status=IR.status(v),comparison=IR.result(history,v)) for v in history]
            rows.append(dict(key=key,title=title,versions=versions,approved=(active(it,key) or {}).get("n"),
                             shots=[s for s,k in shots.items() if k==key],prompt=prompt(p,iid,key),
                             lessons=IR.lessons(p,iid,key),options=[dict(trait=k,title=IR.RULES[k][0],
                             instruction=IR.next_test(p,history,key,k)) for k in IR.options(key)]))
        job=dict(self.job) if self.job.get("name")==p["name"] and self.job.get("created")==p["created"] and self.job.get("id")==iid else {}
        return dict(id=iid,title=it["name"],name=p["name"],rev=p["rev"],created=p["created"],
                    source=base["file"],n=base["n"],sha256=base["sha256"],locked=bool(it.get("locked")),
                    rows=rows,job=job,available=bool(self.engine()),busy=bool(self.job.get("running")),
                    can_verify=bool(self.visual),paused=learning.paused(p))

    def verify(self,p,b):
        base=stamp(p,b)
        if self.job.get("running") or not self.visual:
            raise ValueError("Wait for the current batch or enable local vision.")
        if b.get("view"):
            IR.choose(p,b)
            work=[(b["view"],b["version"],b["view_sha"])]
        else:
            work=[]
            for key in VIEWS:
                if key in ("smile","concern") and CP.sacred(p,p["library"][b["id"]]):
                    continue
                rows=IR.versions(p["library"][b["id"]],key,base)
                if rows and not IR.current(rows[-1]):
                    work.append((key,rows[-1]["n"],rows[-1]["sha256"]))
        if not work:
            raise ValueError("The latest drafts have been checked. Open an image to check it again.")
        self.job=dict(name=p["name"],created=p["created"],id=b["id"],running=True,done=0,total=len(work),
                      message="Starting identity review",pause=False)
        self.task=asyncio.create_task(self.check_views(dict(b),work))
        return dict(started=True)

    async def check_views(self,b,work):
        job=self.job
        job.update(done=0,total=len(work),phase="verify")
        try:
            for key,n,sha in work:
                if job["pause"]:
                    break
                job["message"]="Checking "+VIEWS[key][0].lower()
                b.update(view=key,version=n,view_sha=sha)
                b["rev"]=await asyncio.to_thread(IR.inspect,self.root,b,self.visual,self.reviewer())
                job["done"]+=1
            job["message"]="Review paused." if job["pause"] else "Identity review complete."
        except Exception as exc:
            job.update(error=True,message="Review stopped. Drafts are safe. "+str(exc)[:190])
        finally:
            job["running"]=False

    def start(self,p,b):
        base=stamp(p,b)
        if b.get("confirm")!="RENDER_CHARACTER_VIEWS":
            raise PermissionError("Confirm the selected Ideogram views first.")
        keys=b.get("views")
        if not isinstance(keys,list) or not 1<=len(keys)<=len(VIEWS) or not all(isinstance(k,str) and k in VIEWS for k in keys) or len(keys)!=len(set(keys)):
            raise ValueError("Choose unique character views.")
        if self.job.get("running"):
            raise ValueError("Wait for the current character batch.")
        if not self.engine():
            raise ValueError("Enable Ideogram 4.6 Dev first.")
        for k in keys:
            prompt(p,b["id"],k)
        test=None
        if b.get("op")=="experiment":
            if keys!=[b.get("view")]:
                raise ValueError("Test one view at a time.")
            test=IR.trial(self.root,p,b)
        self.job=dict(name=p["name"],created=p["created"],id=b["id"],running=True,done=0,total=len(keys),message="Preparing views",pause=False)
        self.task=asyncio.create_task(self.render(dict(b),list(keys),test))
        return dict(started=True)

    def current(self,b):
        p=P.load(self.root,b["name"])
        v=stamp(p,b)
        return p,VR.verified(self.root,p["name"],v)

    def crop(self,b):
        key=b["view"]
        if key not in ("hands","wardrobe","footwear","neutral"):
            raise ValueError("Choose a visible detail from the portrait.")
        region=SQ.rect(b["region"])
        p,src=self.current(b)
        with tempfile.TemporaryDirectory() as work:
            path=VR.render_crop(src,key,None,work,region)
            self.save_view(b,key,dict(region=region,engine="portrait_crop",seed=None,prompt=""),path)
        return dict(rev=b["rev"])

    def save_view(self,b,key,job,file):
        with P.locked(self.root,b["name"]):
            p,_=self.current(b)
            iid=b["id"]
            digest=P.sha256_file(file)
            if digest==b["sha256"]:
                raise ValueError("The engine returned the original. Try a new view.")
            w,h=P._image_size(file)
            if not w or not h:
                raise ValueError("No readable image returned.")
            bank=p["library"][iid].setdefault("identity_views",{}).setdefault(key,dict(versions=[]))
            n=max((v["n"] for v in bank["versions"]),default=0)+1
            rel,n=P._store(self.root,p,file,"library/"+iid+"/identity",key+"_v",n)
            bank["versions"].append(dict(n=n,file=rel,sha256=digest,parent=b["sha256"],parent_n=b["n"],
                width=w,height=h,engine=job["engine"],seed=job["seed"],prompt=job["prompt"],region=job.get("region")))
            if job.get("experiment"):
                bank["versions"][-1]["experiment"]=job["experiment"]
            P.save(self.root,p)
            b["rev"]=p["rev"]
            return key,n,digest

    async def render(self,b,keys,test=None):
        job=self.job
        made=[]
        try:
            for key in keys:
                if job["pause"]:
                    break
                job["message"]="Rendering "+VIEWS[key][0].lower()
                p,src=await asyncio.to_thread(self.current,b)
                with tempfile.TemporaryDirectory() as work:
                    def prepare():
                        path=str(Path(work)/"portrait.png")
                        with Image.open(src) as orig:
                            image=ImageOps.exif_transpose(orig).convert("RGB")
                            image.thumbnail((1344,1344),Image.Resampling.LANCZOS)
                            image.save(path)
                            return path,image.size
                    path,(w,h)=await asyncio.to_thread(prepare)
                    req=dict(target=dict(kind="library",id=b["id"]),engine=ENGINE,recipe="identity_"+key,
                             width=w,height=h,revision=True,inputs=[],finisher="as_made",snapback=False,
                             prompt=prompt(p,b["id"],key),seed=secrets.randbelow(2**31))
                    if test:
                        req.update(test)
                    if hasattr(self.runner,"check"):
                        check=await self.runner.check(p["name"],req,[path])
                        if not check.get("valid"):
                            raise ValueError(check.get("error") or "Check the image service.")
                    await asyncio.to_thread(self.current,b)
                    if job["pause"]:
                        break
                    pid=await self.runner.start(p["name"],req,[path])
                start=time.monotonic()
                while True:
                    state,files,_=await asyncio.to_thread(self.runner.status,pid)
                    if state=="done" and files:
                        break
                    if state not in ("pending","running") or time.monotonic()-start>1800:
                        raise ValueError("Character render stopped. Check Ideogram and try the missing views again.")
                    await asyncio.sleep(2)
                made.append(await asyncio.to_thread(self.save_view,b,key,req,files[0]))
                job["done"]+=1
            job["message"]="Paused after the current view." if job["done"]<len(keys) else "Drafts ready for review."
            if self.visual and b.get("verify") is True and made and not job["pause"]:
                if test:
                    prior=test["experiment"]
                    current=P.load(self.root,b["name"])
                    _,old=IR.choose(current,b)
                    if not IR.current(old) or IR.current(old)["model"]!=self.reviewer():
                        made.insert(0,(b["view"],prior["baseline"],prior["sha"]))
                await self.check_views(b,made)
        except Exception as exc:
            job["message"]=str(exc)[:240] or "Character render failed."
            job["error"]=True
        finally:
            job["running"]=False
