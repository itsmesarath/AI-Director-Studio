"""Validated, local-only character masks. No changes to the original project art."""
import base64
import re
from pathlib import Path


def validate(raw):
    if not isinstance(raw,dict):
        raise ValueError("Check the character mask.")
    w,h,runs=raw.get("w"),raw.get("h"),raw.get("runs")
    z,arm=raw.get("z",0),raw.get("arm",False)
    if (any(type(n) is not int or not 1<=n<=1280 for n in (w,h)) or
            not isinstance(runs,str) or not 8<=len(runs)<=34000 or len(runs)%8 or
            not re.fullmatch(r"[a-zA-Z0-9+/]+",runs) or type(z) is not int or not 0<=z<=5 or type(arm) is not bool):
        raise ValueError("Invalid character mask or layer order. Run separation again.")
    data=base64.b64decode(runs,validate=True)
    end=0
    for i in range(0,len(data),6):
        start,stop=int.from_bytes(data[i:i+3],"big"),int.from_bytes(data[i+3:i+6],"big")
        if not end<=start<stop<=w*h:
            raise ValueError("Invalid mask boundaries.")
        end=stop
    return dict(w=w,h=h,runs=runs,z=z,arm=arm)


def separate(root,b,runner):
    from . import animcode as A, animcode_character as C, api, project as P, vision26
    from PIL import Image
    p=P.load(root,b["name"])
    A.check(p,b)
    path=api.media_path(root,p["name"],b.get("file",""))
    if Path(path).suffix.lower() not in (".png",".jpg",".jpeg",".webp"):
        raise ValueError("Select a still image.")
    with Image.open(path) as im:
        if im.width*im.height>20000000:
            raise ValueError("Use artwork smaller than 20 megapixels.")
    rows=b.get("actors")
    if not isinstance(rows,list) or not 1<=len(rows)<=6:
        raise ValueError("Mark one to six characters on the art layer.")
    actors=[]
    for row in rows:
        a=C.actor(row)
        seeds=row.get("seeds",[])
        if (not isinstance(seeds,list) or len(seeds)>24 or any(not isinstance(s,list) or len(s)!=3
                or type(s[2]) is not int or s[2] not in (0,1) for s in seeds)):
            raise ValueError("Use up to 24 positive or negative points per actor.")
        actors.append(dict(name=a["name"],pins=a["pins"],seeds=[[C.num(x),C.num(y),v] for x,y,v in seeds]))
    C.cast([dict(actors=actors)])
    path_sam=vision26.inventory()[0].get("sam")
    if not path_sam:
        raise ValueError("Install SAM 2.1 Hiera Small in Model Center to separate characters.")
    result=vision26.invoke(dict(action="animcode_cut",file=str(path),path=path_sam,actors=actors),runner)
    masks=result.get("mattes",[])
    if len(masks)!=len(actors) or not all(m.get("runs") for m in masks):
        raise ValueError("One or more masks are empty. Adjust the guide points and try again.")
    return dict(mattes=[validate(dict(m,z=len(masks)-i-1)) for i,m in enumerate(masks)])


def command(message):
    cmd=re.sub(r"(?i)^(?:please )?anim\s*code[,: ]*","",message.strip()).strip(" .!")
    if re.fullmatch(r"(?:open|show|edit) (?:character )?separation",cmd,re.I):
        return dict(op="separation",mode="open",reply="Inspect character layers and background.")
    if re.fullmatch(r"(?:separate|isolate|cut out) (?:the )?(?:cast|characters|actors)",cmd,re.I):
        return dict(op="separation",mode="split",reply="Run SAM 2.1 locally and review the cutouts.")
    if re.fullmatch(r"(?:clear|disable) (?:character )?separation",cmd,re.I):
        return dict(op="separation",mode="clear",reply="Review the original combined artwork.")
    m=re.fullmatch(r"(?:bring (.+?) to (?:the )?front|send (.+?) to (?:the )?back|(split|join) (.+?)(?:'s)? arm)",cmd,re.I)
    if m:
        name=m[1] or m[2] or m[4]
        mode="front" if m[1] else "back" if m[2] else m[3].lower()+"Arm"
        return dict(op="separation",mode=mode,actor=name,reply="Preview the layer change for "+name)
    m=re.fullmatch(r"mask (.+?) (include|exclude) (\d+(?:\.\d+)?)%?[, ]+(\d+(?:\.\d+)?)%?",cmd,re.I)
    if m:
        from .animcode_character import num
        return dict(op="separation",mode="point",actor=m[1],point=[num(float(m[3])),num(float(m[4])),int(m[2].lower()=="include")],
                    reply="Update the mask for "+m[1]+" and review the result.")
