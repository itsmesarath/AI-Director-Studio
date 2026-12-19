"""Read-only rehearsal of directed cuts and optional, unsaved film camera choices."""
import math
import re
import base64
import io
from functools import lru_cache

from PIL import Image, ImageOps
from . import visual_refs as VR
from . import choreography
from . import performance
from . import blocking as BL, cinematography as DP, continuity as CT, previz as V, sequence as SQ

# A small projected stick figure for timing and scale. The poses are shared by both players.
def poses():
    result = []
    for frame in range(25):
        phase = frame * math.tau / 24
        pace = 1 if frame < 24 else 0
        bob = .018 * abs(math.sin(phase)) * pace
        lines = [[(0,.15+bob),(0,.5+bob)]]
        for side in (-1,1):
            swing = side * math.sin(phase) * pace
            lift = max(0,side * math.cos(phase)) * pace
            elbow = (.13*side-.06*swing,.36+bob)
            wrist = (.13*side-.058*swing,.51+bob-.04*abs(swing))
            ankle = (.07*side+.038*swing,1-.085*lift)
            knee = (.06*side+.055*swing+.07*lift,.75+bob-.055*lift)
            lines.extend([[(0,.2+bob),(.10*side,.22+bob),elbow,wrist],
                          [(0,.5+bob),knee,ankle]])
        result.append(dict(head=.075+bob, lines=lines))
    return result


def _walk(action, name, subject):
    # Only infer travel from a locomotion verb. An eyeline or a hand reaching left isn't a walk.
    parts = re.split(r"[,.;]|\bwhile\b", action, flags=re.I)
    verb = r"\b(?:walk|run|step|cross|stride|move|approach|enter|exit)(?:s|es|ing)?\b"
    for part in parts:
        match = re.search(verb, part, re.I)
        if not match:
            continue
        if name.casefold() not in part[:match.start()].casefold() and not (
                name.casefold() == subject.casefold() and match.start() < 5):
            continue
        text = part[match.end():].lower()
        if re.search(r"\b(?:to(?:wards?)? (?:the )?|frame |screen )left\b", text):
            return -1
        if re.search(r"\b(?:to(?:wards?)? (?:the )?|frame |screen )right\b", text):
            return 1
        if re.search(r"(?:towards?|closer to) (?:the )?(?:camera|viewer|lens)", text):
            return 2
        if re.search(r"away from (?:the )?(?:camera|viewer|lens)", text):
            return -2
    return 0


def _block(p, sh, row, manual):
    spec = row["spec"]
    opening = not row["index"]
    place = next((u["item"] for u in sh["uses"] if u["role"] == "place"), None)
    if opening:
        ids = BL.frame_items(p, row["id"])
    else:
        text = (row["subject"]+" "+row["action"]).casefold()
        ids = [k for k in spec["paths"] if p["library"][k]["name"].casefold() in text]
    if manual:
        ids = list(spec["paths"])
    ids = [k for k in ids if k not in spec["hidden"]]
    if row["size"] in ("CU","ECU","MCU") and not manual:
        ids = [k for k in ids if p["library"][k]["name"].casefold() == row["subject"].casefold()]
    placed = (sh.get("blocking") or BL.automatic(p,row["id"])) if opening and not manual else None
    if placed:
        guide = placed
    else:
        guide = BL.auto_for(p, row["size"], (sh.get("opens") if opening else "") or row["action"],
                            ids, place, row["subject"], sides=CT.stated_sides(p,row["id"])) if ids else {}
    row["actors"] = []
    for i,k in enumerate(ids):
        item = p["library"][k]
        person = item["kind"] == "person"
        box = guide.get("boxes",{}).get(k,{})
        name = item["name"]
        x = box.get("x",(i+1)/(len(ids)+1))
        height = box.get("h",.45)
        y = box.get("y",.8) - height/2
        detail = row["size"] in ("CU","ECU","MCU") or height > 1.8
        if detail:
            x,y = .5,.5
        if not person and not 0 <= y <= 1 and not manual:
            continue
        end, last, scale, walk = x,y,1,0
        if manual:
            x,y,end,last = [v/100 for v in spec["paths"][k]]
        elif person and not detail:
            walk = _walk(row["action"], name, row["subject"])
            if abs(walk)==1:
                end = max(.1,min(.9,x+walk*min(.32,spec["frames"]/V.FPS*.065)))
            elif abs(walk)==2:
                scale = 1 + .07*walk
                last = y+.02*walk
        if not detail and not box and not manual:
            row["warnings"].append("Estimated position for "+name+".")
        canopy = not person and not detail and bool(re.search(r"\bumbrella\b", name, re.I))
        row["actors"].append(dict(id=k,name=name,person=person,figure=person and not detail,
                                  canopy=canopy and not re.search(r"\b(closed|folded|furled)\b",row["action"],re.I),
                                  start=[x,y],end=[end,last],height=height,scale=scale,
                                  walk=bool(walk),color="#83e9db" if person else "#ffca7e"))
    row["crop"] = guide.get("frame")
    if not manual and row["actors"]:
        # A transfer of shelter changes the prop, not the characters' screen sides.
        for prop in row["actors"]:
            if not prop["canopy"]:
                continue
            for other in row["actors"]:
                if not other["person"]:
                    continue
                toward = (r"\btilt(?:s|ing)?\b[^.,]{0,40}\bumbrella\b[^.,]{0,55}\btowards?\s+"
                          + re.escape(other["name"]) + r"\b")
                if re.search(toward,row["action"],re.I):
                    x,y=prop["start"]
                    prop["end"]=[(x+other["end"][0])/2,y+.035]
                    prop["tilt"]=1 if other["end"][0]>x else -1
                    break
        focus = next((a for a in row["actors"] if a["name"]==row["subject"]),row["actors"][0])
        if not sh.get("camera_fx"):
            spec["x"],spec["y"] = [V.clip(n*100) for n in focus["start"]]


def _transition(previous, row, sh, style):
    if not previous or row["index"]:
        return
    fx = sh.get("camera_fx") or {}
    color, span = fx.get("dip","cut"), fx.get("span",8)
    if color=="cut" and style=="scene" and previous["scene"]!=row["scene"] and sh.get("join","cut")=="cut":
        color = "black"
    n = min(span, previous["spec"]["frames"]//2,row["spec"]["frames"]//2)
    if color in ("black","white") and n>=2:
        previous["fade_out"] = row["fade_in"] = dict(color=color,frames=n)


def _boards(root,p,data,preview):
    """Make low-resolution planning collages in memory using only this shot's approved designs."""
    # Send display-size thumbnails for the film strip and live comparison.
    # MP4 export rebuilds the larger plates from the original designs.
    w,h = [max(1,v*(2 if preview else 3)//5) for v in data["size"]]

    @lru_cache(maxsize=12)
    def asset(key):
        item = p["library"][key]
        art = V.approved(item)
        if not art or item.get("turnaround") or item.get("refs_plan"):
            return None
        with Image.open(VR.verified(root,p["name"],art)) as im:
            im.thumbnail((1024,1024))
            image = ImageOps.exif_transpose(im).convert("RGB")
        return image if item["kind"]=="place" else BL._figure_mask(image)

    for r in data["rows"]:
        if not r["diagram"] or r["board"]:
            continue
        sh = p["shots"][r["id"]]
        try:
            place = next((u["item"] for u in sh["uses"] if u["role"]=="place" and u["item"] in p["library"]),None)
            bg = asset(place) if place else None
            detail = r["size"] in ("MCU","CU","ECU")
            board = Image.new("RGB",(w,h),"#15232f")
            if bg and not detail:
                if r["crop"]:
                    x,y,cw,ch=r["crop"]
                    bg=bg.crop((int(x*bg.width),int(y*bg.height),int((x+cw)*bg.width),int((y+ch)*bg.height)))
                board=ImageOps.fit(bg,(w,h))
            drawn = False
            for a in sorted(r["actors"],key=lambda a:a["height"]):
                if not a["person"]:
                    continue
                art = asset(a["id"])
                if not art:
                    continue
                fig,_,mask = art
                x,y = a["start"]
                height = a["height"]
                if detail:
                    board=Image.new("RGB",(w,h),art[1])
                    if re.search(r"\b(?:boots?|shoes?|feet)\b",r["action"],re.I):
                        height,y=4.5,.9
                    elif r["size"]=="ECU" or not r["subject"]:
                        continue
                    else:
                        height = 2.4 if r["size"]=="MCU" else 3.8
                        y=height+.075
                else:
                    y+=height/2
                at = BL._placed(fig,"person",dict(x=x,y=y,h=height),w,h)
                if at:
                    board.paste(fig.resize(at[0],Image.Resampling.LANCZOS,box=at[1]),at[2],mask.resize(at[0],box=at[1]))
                    drawn=True
            if not drawn and (detail or not bg):
                continue
            stream=io.BytesIO()
            board.save(stream,"JPEG",quality=78 if preview else 86,optimize=preview)
            r["plate"]=base64.b64encode(stream.getvalue()).decode("ascii")
            r["source"]="Library layout" if drawn else "Location guide"
        except (ValueError, KeyError, OSError, Image.DecompressionBombError):
            problem="Unavailable Library image. Using the blocking diagram."
            r["warnings"].append(problem)
            data["warnings"].append(r["key"]+" · "+problem)


def build(p, b, root=None):
    film = b.get("film") or {}
    if not isinstance(film,dict) or b.get("transition","timeline") not in ("timeline","scene"):
        raise ValueError("Check the proposed film plan and transitions.")
    planned = {}
    if film.get("selected"):
        DP._check(p,dict(b,mode=film.get("mode")))
        scenes = DP._plan(DP._timeline(p),film["mode"],film.get("beats",{}))
        selected = film["selected"]
        if not isinstance(selected,list) or not all(isinstance(k,str) for k in selected):
            raise ValueError("Check the selected cuts.")
        planned = {r["key"]:r for s in scenes for r in s["rows"] if not r["protected"] and r["key"] in selected}
        if len(planned)!=len(selected):
            raise ValueError("The film plan changed. Reopen cinematography.")
    data = V.plan(p,b.get("changes"))
    data.update(poses=poses(),rehearsal=True,size=V.dimensions(p))
    data["warnings"] = [w for w in data["warnings"] if " · " in w and
                        ("Voice runs" in w or "Outside the reel" in w or "Allow more time" in w)]
    previous = None
    for r in data["rows"]:
        sid, spec = r["id"],r["spec"]
        sh = p["shots"][sid]
        manual = r["key"] in (b.get("changes") or {}) or (
            not r["stale"] and str(r["index"]) in sh.get("previz",{}))
        r["warnings"] = [w for w in r["warnings"] if not w.startswith(("This cut shares","No approved still"))]
        r["board"] = manual
        r["proposed"] = False
        if not manual and not sh.get("camera_fx"):
            direction = re.search(r"\b(?:tilt|pan|track|crane)(?:s|ing)?\s+(?:slowly\s+)?(up|down|left|right)\b",r["camera"],re.I)
            if direction:
                spec["move"] = direction.group(1).lower()
        proposed = planned.get(sid+"."+str(r["index"]+1))
        if proposed and proposed["next_camera"]!=r["camera"]:
            if manual or sh.get("camera_fx"):
                r["warnings"].append("Saved camera settings take precedence over the proposed move.")
            else:
                r["camera"] = proposed["next_camera"]
                spec["move"] = V.move(r["camera"])
                r["proposed"] = True
        r["diagram"] = False
        if not spec["art"]:
            still = sh["still"]
            art = V.approved(still)
            if not art and b.get("drafts") is True and still["versions"]:
                art = still["versions"][-1]
            if art and not r["index"]:
                r["file"] = art["file"]
                r["source"] = ("Approved" if art==V.approved(still) else "Draft")+" v"+str(art["n"])
            else:
                r.update(file=None,source="Blocking diagram",diagram=True)
        _block(p,sh,r,manual)
        choreography.direct(p,r,data["poses"],data["size"][0]/data["size"][1])
        r["performance"]=performance.saved_play(p,sh,r["index"])
        if not r["performance"] and str(r["index"]) in sh.get("performance",{}):
            r["warnings"].append("The performance cue is out of date. Review the shot before generation.")
        _transition(previous,r,sh,b.get("transition","timeline"))
        if previous and previous["scene"]==r["scene"] and not SQ.reset(previous["tag"],SQ.tag(sh)):
            last = {a["id"]:a for a in previous["actors"]}
            for actor in r["actors"]:
                old = last.get(actor["id"])
                if old and abs(old["end"][0]-actor["start"][0])>.55:
                    r["warnings"].append("Check screen direction for "+actor["name"]+" after "+previous["id"]+".")
        r["tag"] = SQ.tag(sh)
        data["warnings"].extend(r["key"]+" · "+w for w in r["warnings"])
        previous = r
    if root:
        _boards(root,p,data,b.get("op")=="load")
    return data


def _label(draw, label, font, x, y, w, h, color):
    x = max(6,min(w-draw.textlength(label,font=font)-8,x))
    y = max(46,min(h-36,y))
    draw.text((x,y),label,font=font,fill=color,stroke_width=3,stroke_fill="#101921")


def overlay(frame,data,r,f,guides,font):
    """Use board space for automatic blocking, screen space for the editor's saved endpoints."""
    from PIL import ImageDraw
    w,h = frame.size
    spec = r["spec"]
    t = f/max(1,spec["frames"]-1)
    diagram = r["diagram"] and not (r["second"] and f*100>=spec["frames"]*spec["change"])
    draw = ImageDraw.Draw(frame,"RGBA")
    if diagram or guides:
        title = f"{r['id']}.{r['index']+1}   /   {r['size']}   /   {V.MOVES[spec['move']]}   /   {r['source']}"
        draw.rectangle((0,0,w,42),fill=(6,12,20,205))
        draw.text((14,9),title,fill="#ffe1a0",font=font)
        left,top,z = (0,0,1) if r["board"] else V.view(spec,t)
        for actor in (r["actors"] if guides or not r.get("plate") else []):
            a,b = actor["start"]
            c,d = actor["end"]
            x,y = w*(a+(c-a)*t-left)/z,h*(b+(d-b)*t-top)/z
            color = actor["color"]
            if actor.get("gripPath"):
                gx,gy,angle=actor["gripPath"][f]
                x,y=w*(gx-left)/z,h*(gy-top)/z
            if actor["figure"]:
                size = h*actor["height"]*(1+(actor["scale"]-1)*t)/z
                cy = y-size/2
                pose = data["poses"][int(f*24/actor.get("cadence",24))%24 if actor["walk"] else 24]
                radius = max(3,size*.065)
                head = cy+pose["head"]*size
                draw.ellipse((x-radius,head-radius,x+radius,head+radius),fill=color,outline="#13212c",width=2)
                for j,line in enumerate(pose["lines"]):
                    if j in (1,3):
                        if actor.get("profile"):
                            line=[(u*.35,v) for u,v in line]
                        arm=actor.get("arms",{}).get("-1" if j==1 else "1")
                        if arm:
                            line=line[:2]+[arm[f][:2],arm[f][2:]]
                    points = [(x+dx*size,cy+dy*size) for dx,dy in line]
                    thick = max(3,round(size*.034))
                    draw.line(points,fill="#13212c",width=thick+3)
                    draw.line(points,fill=color,width=thick)
                _label(draw,actor["name"],font,x-draw.textlength(actor["name"],font=font)/2,cy-30,w,h,color)
            elif actor.get("gripPath") and actor["canopy"]:
                radius=actor["span"]*h*.5/z
                sx,sy=math.sin(angle),math.cos(angle)
                cx,cy=x+sx*radius*1.35,y-sy*radius*1.35
                pts=[(cx+radius*(u*sy-.4*u*u*sx),cy+radius*(u*sx+.4*u*u*sy)) for u in (i/12 for i in range(-12,13))]
                draw.line(pts,fill=color,width=6)
                draw.line([(x,y),(cx,cy)],fill=color,width=4)
                draw.ellipse((x-7,y-7,x+7,y+7),fill=color)
                _label(draw,actor["name"],font,cx-radius,cy-36,w,h,color)
            elif actor.get("tilt") and not actor.get("gripPath"):
                radius=min(w*.24,h*actor["height"]*.45)
                angle=actor["tilt"]*t*.38
                pts=[(x+radius*u,y+radius*(angle*u-.38*(1-u*u))) for u in (i/12 for i in range(-12,13))]
                draw.line(pts,fill=color,width=5)
                draw.line([(x,y-radius*.38),(x-radius*angle,y+radius*.59)],fill=color,width=4)
                _label(draw,actor["name"],font,x-radius,y-radius*.5-34,w,h,color)
            else:
                draw.ellipse((x-9,y-9,x+9,y+9),fill=color,outline="#13212c",width=2)
                _label(draw,actor["name"],font,x+15,y-14,w,h,color)
        if diagram:
            if not r.get("plate") and not r["actors"]:
                draw.text((w/2,h*.45),r["title"] or r["id"],anchor="mm",font=font,fill="#ffe1a0")
                draw.text((w/2,h*.5),"Detail awaiting artwork",anchor="mm",font=font,fill="#d3d9df")
            lines = [""]
            for word in (r["action"] or r["title"] or r["id"]).split():
                if draw.textlength(lines[-1]+" "+word,font=font)>w-56:
                    lines.append("")
                lines[-1]=(lines[-1]+" "+word).strip()
            if len(lines)>4:
                lines[3]=lines[3].rstrip(".")+"…"
            caption = "\n".join(lines[:4])
            height = draw.multiline_textbbox((0,0),caption,font=font,spacing=6)[3]+36
            draw.rectangle((0,h-height,w,h),fill=(6,12,20,210))
            draw.multiline_text((20,h-height+12),caption,font=font,fill="white",spacing=6)
    for key,at in (("fade_in",f),("fade_out",spec["frames"]-1-f)):
        fade=r.get(key)
        if fade and at<fade["frames"]:
            v=255 if fade["color"]=="white" else 0
            draw.rectangle((0,0,w,h),fill=(v,v,v,round(255*(1-at/(fade["frames"]-1)))))
