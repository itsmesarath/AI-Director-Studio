"""Projected, front-facing arm constraints for automatic Ideogram collages.

Points are pixels at the planned output size. No model or external binary is needed.
"""
import math
import re


def _point(x, y):
    return [round(x, 2), round(y, 2)]


def _arm(person, side, target, kind):
    """Two-link solve in image space. Choose the low elbow, allow foreshortening."""
    h = person["height"]
    sign = 1 if side == "left" else -1
    shoulder = _point(person["x"] + sign*.104*h, person["feet"] - (.739 if person["small"] else .802)*h)
    dx, dy = target[0]-shoulder[0], target[1]-shoulder[1]
    d = math.hypot(dx, dy)
    if not .085*h < d < .392*h or dy < -.08*h:
        return None
    # Shorten the projected segments for a reach toward the lens.
    a = min(.182*h, .5*d + (.012 if kind=="join" else .068)*h)
    b = min(.21*h, .5*d + (.023 if kind=="join" else .088)*h)
    along = (a*a - b*b + d*d)/(2*d)
    bend = math.sqrt(max(0, a*a-along*along))
    turn = (1 if dx > 0 else -1) if abs(dx) > .075*h else -sign
    elbow = _point(shoulder[0]+(along*dx-turn*bend*dy)/d, shoulder[1]+(along*dy+turn*bend*dx)/d)
    wrist = _point(*(v+(u-v)*.045*h/b for u,v in zip(elbow,target)))
    return dict(hand=side, kind=kind, points=[shoulder, elbow, wrist, target])


def hand_landmarks(arm,height):
    """Wrist plus four projected points per digit, in thumb-to-little order.

    Scale the palm to its owner. The contact is shared, but each wrist has its own
    local axes. A closed grasp turns the tips back behind the held surface.
    """
    wrist,target = arm["points"][-2:]
    x,y = target
    dx,dy = wrist[0]-x,wrist[1]-y
    length = math.hypot(dx,dy)
    if length < 1:
        return None
    if arm["kind"] == "grip":
        # Four staggered knuckles cross the vertical shaft. Thumb opposes the index.
        side = 1 if dx>0 else -1
        def at(u,v):
            return _point(x+side*u*height,y+v*height)
    else:
        ux,uy = dx/length,dy/length
        side = 1 if arm["hand"]=="right" else -1
        def at(u,v):
            return _point(x+height*(ux*u-side*uy*v),y+height*(uy*u+side*ux*v))
    points = [wrist,at(.027,.002),at(.018,-.015),at(.004,-.024),at(-.009,-.017)]
    for i,reach in enumerate((.018,.021,.019,.014)):
        v = (i-1.5)*.0115
        points.extend((at(.016,v), at(-.003,v), at(-reach,v+.002), at(-reach*.65,v+.005)))
    return points


def _inside(point,w,h):
    return 0 < point[0] < w and 0 < point[1] < h



def solve(plan, interaction, opening):
    """Return no guide if the whole interaction cannot be represented safely."""
    if (not interaction or interaction["problems"] or not plan.get("automatic") or not plan.get("collage")
            or plan.get("layout") or plan.get("insert") or interaction["contact"] not in ("joined", "")
            or not re.search(r"\b(?:towards?|facing|faces?) (?:the )?(?:camera|viewer|lens)\b|front[- ]facing", opening or "", re.I)):
        return None
    w, h = plan["width"], plan["height"]
    people = {}
    boxes = {}
    small = {s["person"] for s in interaction["scale"] if s["ratio"] < .8}
    for ref in plan["inputs"]:
        box = ref.get("box")
        if not box:
            continue
        item = ref["item"]
        x, y, height = box["x"]*w, box["y"]*h, box["h"]*h
        if not (0 <= y-height < y <= h and 0 < x < w and height >= 64):
            return None
        boxes[item] = (x,y,height)
        if ref.get("kind") == "person":
            people[item] = dict(item=item, x=round(x,2), feet=round(y,2), height=round(height,2),
                                small=item in small, arms=[])
    if not people:
        return None
    shaft = None
    if interaction["contact"] == "joined":
        pair = interaction["hands"]
        if len(pair) != 2 or any(c["person"] not in people for c in pair):
            return None
        pair = sorted(pair, key=lambda c: people[c["person"]]["x"])
        if [c["hand"] for c in pair] != ["left","right"]:
            return None
        left, right = (people[c["person"]] for c in pair)
        tall = max(left["height"], right["height"])
        if abs(left["feet"]-right["feet"]) > tall*.09 or right["x"]-left["x"] < .23*tall:
            return None
        # The taller actor reaches down while the shorter reaches up to the shared palm.
        joint = _point((left["x"]+right["x"])*.5, max(left["feet"],right["feet"])-.438*tall)
        for c in pair:
            actor = people[c["person"]]
            actor["arms"].append(_arm(actor,c["hand"],joint,"join"))
    for grip in interaction["grips"]:
        item, owner = grip["item"], grip["owner"]
        if (shaft or owner not in people or item not in boxes or grip["hand"] not in ("left","right")
                or (plan.get("overhead") or {}).get(item) != owner or grip["state"] != "open"):
            return None
        x, y, size = boxes[item]
        target = _point(x,y-.245*size)
        shaft = dict(item=item, top=_point(x,y-size), grip=target, base=_point(x,y))
        actor = people[owner]
        actor["arms"].append(_arm(actor,grip["hand"],target,"grip"))
    actors = [a for a in people.values() if a["arms"]]
    if not actors:
        return None
    for actor in actors:
        arms = actor["arms"]
        if (not all(arms) or len({a["hand"] for a in arms}) != len(arms)
                or any(not (0 < x < w and 0 < y < h) for a in arms for x,y in a["points"])):
            return None
        for arm in arms:
            points = hand_landmarks(arm,actor["height"])
            if not points or not all(_inside(pt,w,h) for pt in points):
                return None
            arm["landmarks"] = points
    return dict(version=2, actors=actors, shaft=shaft, width=w, height=h)


def trim(mask, actor):
    """Remove only the resting arm on each solved side of a front-view sheet."""
    from PIL import ImageDraw
    w, h = mask.size
    draw = ImageDraw.Draw(mask)
    for arm in actor["arms"]:
        s = 1 if arm["hand"] == "left" else -1
        edge = w if s == 1 else 0
        # Preserve the head, torso, hem, legs and the other arm.
        border = ([(.11,.255),(.09,.36),(.11,.46),(.15,.55),(.158,.64)] if actor["small"] else
                  [(.11,.19),(.087,.277),(.09,.41),(.10,.52),(.11,.61)])
        draw.polygon([(edge,int(h*border[0][1]))]+[(w/2+s*x*h,y*h) for x,y in border]+[(edge,int(h*border[-1][1]))],fill=0)


def paint(sheet, pose, palette, kind):
    """Draw jointed sleeve and hand proxies over the prop. Keep the original identity sheets."""
    from PIL import ImageDraw
    draw = ImageDraw.Draw(sheet)

    def tone(rgb, f):
        return tuple(min(255,round(c*f)) for c in rgb)

    def capsule(a,b,r,c):
        r = max(1,round(r))
        draw.line([tuple(a),tuple(b)],c,width=2*r)
        for x,y in (a,b):
            draw.ellipse((x-r,y-r,x+r,y+r),fill=c)

    def limb(a,b,r,c):
        capsule(a,b,r,c if r<2 else tone(c,.62))
        capsule(a,b,r*.88,c)
        capsule(a,b,r*.5,tone(c,1.08))

    for actor in sorted(pose["actors"], key=lambda a:a["height"]):
        if not any(a["kind"] == kind for a in actor["arms"]):
            continue
        h = actor["height"]
        sleeve, skin, cuff = palette[actor["item"]]
        for arm in actor["arms"]:
            if arm["kind"] != kind:
                continue
            s,e,w,t = arm["points"]
            limb(s,e,.031*h,sleeve)
            limb(e,w,.025*h,cuff)
            palm = _point((w[0]+t[0])*.5,(w[1]+t[1])*.5)
            limb(w,palm,.019*h,skin)
            pts = arm["landmarks"]
            if kind=="join" and actor["small"]:
                # The smaller palm slips under the other hand. Its fingertips are
                # behind that palm, so outlining them would suggest fused digits.
                limb(palm,t,.021*h,skin)
                continue
            if kind=="join":
                # Show the outside of the clasp. The far finger segments wrap
                # behind the partner's palm and should not be outlined on top.
                limb(palm,t,.022*h,skin)
                limb(pts[2],pts[3],.008*h,skin)
                continue
            # Paint the palm first, then the four curled fingers and opposing thumb.
            limb(pts[5],pts[17],.011*h,skin)
            for start in (17,13,9,5,1):
                chain = pts[start:start+4]
                radius = (.008 if start==1 else .006)*h
                for shade,r in ((.61,radius),(1,radius*.79)):
                    for a,b in zip(chain,chain[1:]):
                        capsule(a,b,r,tone(skin,shade))


def colours(fig, mask, actor):
    """Sample the outfit on the original shoulder, forearm and face, ignoring background."""
    from statistics import median
    w,h = fig.size
    def patch(x,y,default):
        pixels = []
        for i in range(-3,4):
            for j in range(-3,4):
                u,v = int(w/2+(x+i*.004)*h),int((y+j*.005)*h)
                if 0<=u<w and 0<=v<h and mask.getpixel((u,v))>128:
                    pixels.append(fig.getpixel((u,v)))
        return tuple(int(median(c)) for c in zip(*pixels)) if pixels else default
    small = actor["small"]
    skin = patch(.018,.17 if small else .104,(167,128,100))
    sleeve = patch(.126 if small else .097,.337 if small else .24,(152,157,164))
    cuff = patch(.158 if small else .136,.46 if small else .428,skin if small else sleeve)
    return sleeve,skin,cuff
