"""Local inbetween drawings for the pose editor. Never modify either input."""
from pathlib import Path
import tempfile


def endpoints(root, project, raw):
    from PIL import Image
    from . import api, animcode_character as C
    if not isinstance(raw,list) or len(raw)!=2:
        raise ValueError("Choose two poses.")
    ends = []
    size = None
    for side in raw:
        if not isinstance(side,dict) or not isinstance(side.get("file"),str):
            raise ValueError("Choose a pose image.")
        path = Path(api.media_path(root,project,side["file"]))
        if path.suffix.lower() not in (".png",".jpg",".jpeg",".webp"):
            raise ValueError("Use still images for both poses.")
        with Image.open(path) as im:
            if min(im.size)<32 or im.width*im.height>20000000 or max(im.size)>6*min(im.size):
                raise ValueError("Use stills up to 20 megapixels with matching framing.")
            if size is not None and abs((im.width/im.height)/(size[0]/size[1])-1)>.02:
                raise ValueError("Match the aspect ratio of both poses.")
            if size is None:
                size = tuple(round(n*min(1,2048/max(im.size))) for n in im.size)
        rows = side.get("actors")
        if not isinstance(rows,list) or not 1<=len(rows)<=6:
            raise ValueError("Select one to six characters.")
        actors = [C.actor(a) for a in rows]
        C.cast([dict(actors=actors)])
        if any("cut" not in a for a in actors):
            raise ValueError("Separate the characters on both drawings.")
        ends.append(dict(actors=actors,file=str(path)))
    if ends[0]["file"]==ends[1]["file"]:
        raise ValueError("Choose two different drawings.")
    def layout(side):
        return [(a["name"],set(a["pins"])) for a in side["actors"]]
    if layout(ends[0])!=layout(ends[1]):
        raise ValueError("Match the characters and landmarks in both drawings.")
    return ends,size


def generate(root,b,runner):
    from PIL import Image
    from . import project as P, animcode as A, animcode_character as C, animcode_separation as S, vision26
    if b.get("confirm")!="INBETWEEN":
        raise ValueError("Review and confirm the inbetween drawings.")
    n,curve = b.get("count"),b.get("curve","linear")
    if type(n) is not int or not 1<=n<=4 or curve not in ("linear","smooth"):
        raise ValueError("Use one to four drawings with linear or smooth timing.")
    p = P.load(root,b["name"])
    A.check(p,b)
    ends,size = endpoints(root,p["name"],b.get("ends"))
    times = [k/(n+1) for k in range(1,n+1)]
    if curve=="smooth":
        times = [t*t*(3-2*t) for t in times]
    with tempfile.TemporaryDirectory() as work:
        result = vision26.invoke(dict(action="animcode_between",ends=ends,size=size,
                                      times=times,folder=work),runner)
        masks = result.get("masks") if isinstance(result,dict) else None
        left,right = [e["actors"] for e in ends]
        if (not isinstance(masks,list) or len(masks)!=n
                or any(not isinstance(row,list) or len(row)!=len(left) for row in masks)
                or not isinstance(result.get("device"),str)):
            raise ValueError("Incomplete pose sequence. Check both drawings.")
        # Validate the whole worker response before copying anything into the project.
        for i in range(n):
            try:
                with Image.open(Path(work)/f"{i}.png",formats=["PNG"]) as im:
                    if im.size != size:
                        raise ValueError("Incomplete pose sequence. Unexpected frame size.")
                    im.load()
            except (OSError, SyntaxError) as exc:
                raise ValueError("Incomplete pose sequence. A drawing is missing or damaged.") from exc
        frames = []
        for t,matte in zip(times,masks):
            cast = []
            for a,z,raw in zip(left,right,matte):
                pins = {k:[round(x+(y-x)*t,3) for x,y in zip(point,z["pins"][k])]
                        for k,point in a["pins"].items()}
                cut = S.validate(dict(raw,z=a["cut"]["z"],arm=a["cut"]["arm"]))
                cast.append(C.actor(dict(name=a["name"],pins=pins,cut=cut)))
            frames.append(dict(actors=cast))
        with P.locked(root,p["name"]):
            A.check(P.load(root,p["name"]),b)
            for i,frame in enumerate(frames):
                file, _ = P._store(root,p,str(Path(work)/f"{i}.png"),"animcode/images","between_",1)
                frame["file"] = file
        return dict(drawings=frames,device=result["device"])
