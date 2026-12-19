"""Reusable calibrated pose artwork and per-actor transition cues."""
import re

LABEL = r"[\w][\w -]{0,29}"


def restore(result, raw):
    from .animcode_character import num, pair, PINS
    from .animcode_separation import validate
    poses = raw.get("poses", [])
    keys = raw.get("poseKeys", [])
    if not isinstance(poses, list) or len(poses) > 11 or not isinstance(keys, list) or len(keys) > 24:
        raise ValueError("Use up to 11 alternate poses and 24 cues per actor.")
    if not poses and not keys:
        return
    if not result.get("cut"):
        raise ValueError("Separate the cast before using alternate poses.")
    labels = {"original": "Original"}
    result["poses"] = []
    for pose in poses:
        if not isinstance(pose, dict):
            raise ValueError("Check the pose data.")
        label, image = pose.get("name"), pose.get("image")
        if not isinstance(label, str) or not re.fullmatch(LABEL, label) or label.strip()!=label or label.casefold() in labels:
            raise ValueError("Choose a unique pose name of 1–30 letters, numbers, spaces or hyphens.")
        if type(image) is not int or not 0 <= image < 12:
            raise ValueError("Choose an image in the AnimCode tray.")
        pins = pose.get("pins", {})
        if not isinstance(pins, dict) or set(pins)-set(PINS):
            raise ValueError("Check pose landmarks.")
        pins = {k:pair(v) for k,v in pins.items()}
        eyes = {**result["pins"], **pins}
        if sum((a-b)**2 for a,b in zip(eyes["left"],eyes["right"])) < .01:
            raise ValueError("Separate the eyes on the pose artwork.")
        labels[label.casefold()] = label
        result["poses"].append(dict(name=label,image=image,pins=pins,cut=validate(pose.get("cut"))))
    clean = []
    for key in keys:
        if not isinstance(key,list) or len(key)!=3 or not isinstance(key[1],str) or key[1].casefold() not in labels:
            raise ValueError("Choose Original or a saved pose for each cue.")
        clean.append([num(key[0]),labels[key[1].casefold()],num(key[2])])
    clean.sort()
    for i,(at,_,fade) in enumerate(clean):
        end = clean[i+1][0] if i+1<len(clean) else 100
        if at+fade>end+1e-6 or (i and clean[i-1][0]==at):
            raise ValueError("Keep pose transitions within the clip and finish each blend before the next cue.")
    if clean:
        result["poseKeys"] = clean


def command(message):
    cmd = re.sub(r"(?i)^(?:please )?anim\s*code[,: ]*", "", message.strip()).strip(" .!")
    if re.fullmatch(r"(?:open|show|edit) (?:multi[ -]?)?poses?(?: characters)?",cmd,re.I):
        return dict(op="poses",reply="Inspect character poses and timing.")
    if re.fullmatch(r"(?:open |show )?(?:ai )?in[ -]?between(?:ing|s)?",cmd,re.I):
        return dict(op="poses",between=True,reply="Review the pose transitions and choose how many drawings to add.")
    tween=re.fullmatch(r"(?:ai )?in[ -]?between(?:ing)? (all poses|.+? to .+?)"
                       r"(?: with ([1-4]) (?:drawings?|frames?))?(?: every ([1-4]) frames?)?"
                       r"(?: (smooth|linear))?(?: for (.+))?",cmd,re.I)
    if tween:
        pair,count,spacing,curve,actor=tween.groups()
        return dict(op="poses",between=True,pair=pair,count=int(count or 2),spacing=int(spacing or 1),
                    curve=(curve or "smooth").lower(),actor=None if (actor or "").lower() in ("cast","the cast") else actor,
                    reply="Review the timing and generate editable inbetweens on this computer.")
    # Keep the direction as data, never interpret its text as another action.
    m=re.fullmatch(r"(?:generate|create|make) (?:a )?(?:ideogram )?pose (.+?)\s*(?::|—)\s*(.+)",cmd,re.I|re.S)
    if m:
        from .animcode_character import num
        parts=re.fullmatch(fr"({LABEL}?)(?: at (\d+(?:\.\d+)?)%(?: over (\d+(?:\.\d+)?)%)?)?"
                           r"(?: (heads only|full pose))?(?: seed (\d+))?(?: style (.{1,100}))?",m[1],re.I)
        if not parts or parts[1].strip().lower()=="original" or len(m[2])>600:
            raise ValueError("Try Generate pose Smile at 30% heads only — Both smile softly.")
        name,at,fade,mode,seed,style=parts.groups()
        start,blend=num(float(at or 0)),num(float(fade or 0))
        if start+blend>100 or (seed and int(seed)>4294967295):
            raise ValueError("Keep the transition within the clip and use a 32-bit seed.")
        return dict(op="poses",pose=name.strip(),generate=True,start=start,blend=blend,
                    mode="heads" if (mode or "").lower()=="heads only" else "full",
                    direction=m[2].strip(),seed=int(seed) if seed else None,style=style,
                    reply="Review the direction and generate one Ideogram 4.6 image for the cast.")
    m=re.fullmatch(fr"(?:capture|add) pose ({LABEL}) from image (\d{{1,2}})(?: for (.+))?",cmd,re.I)
    if m:
        return dict(op="poses",pose=m[1].strip(),image=int(m[2]),actor=m[3],reply="Separate the alternate artwork and review its landmarks.")


def edit(cmd, person):
    from .animcode_character import num
    def find(a, name):
        return next((p for p in a.get("poses",[]) if p["name"].casefold()==name.casefold()),None)
    pin=re.fullmatch(fr"set (.+?) pose ({LABEL}) (\w+) pin (?:to )?([\d.]+)[, ]+([\d.]+)",cmd,re.I)
    if pin:
        a=person(pin[1])
        pose=find(a,pin[2])
        if not pose or pin[3].lower() not in a["pins"]:
            raise ValueError("Choose a saved pose and an existing landmark.")
        pose["pins"][pin[3].lower()]=[num(float(pin[4])),num(float(pin[5]))]
        return "Updated "+a["name"]+" · "+pose["name"]+" · "+pin[3]
    clear=re.fullmatch(r"clear (.+?) pose(?:s| cues)?(?: at ([\d.]+)%)?",cmd,re.I)
    if clear:
        a=person(clear[1])
        time=num(float(clear[2])) if clear[2] else None
        a["poseKeys"]=[k for k in a.get("poseKeys",[]) if time is not None and time!=k[0]]
        return "Cleared pose timing · "+a["name"]
    delete=re.fullmatch(fr"delete (.+?) pose ({LABEL})",cmd,re.I)
    if delete:
        a=person(delete[1])
        pose=find(a,delete[2])
        if not pose:
            raise ValueError("Choose a saved pose to remove.")
        a["poses"].remove(pose)
        a["poseKeys"]=[k for k in a.get("poseKeys",[]) if k[1]!=pose["name"]]
        return "Removed "+pose["name"]+" for "+a["name"]
    if not re.match(r"(?:pose sequence |(?:set|cue) .+? pose )",cmd,re.I):
        return
    items=re.sub(r"^(?:pose sequence|set|cue) ","",cmd,flags=re.I).split(",")
    summary=[]
    for item in items:
        m=re.fullmatch(fr"(.+?) pose ({LABEL}) at ([\d.]+)%(?: over ([\d.]+)%)?",item.strip(),re.I)
        if not m:
            raise ValueError("Use Actor pose Name at 40% over 5%.")
        a=person(m[1])
        pose=find(a,m[2])
        if not pose and m[2].lower()!="original":
            raise ValueError("Capture the "+m[2]+" pose for "+a["name"]+" first.")
        label=pose["name"] if pose else "Original"
        at,duration=num(float(m[3])),num(float(m[4] or 0))
        keys=[key for key in a.get("poseKeys",[]) if key[0]!=at]
        a["poseKeys"]=sorted(keys+[[at,label,duration]])
        summary.append(f'{a["name"]} · {label} at {at:g}% over {duration:g}%')
    return " / ".join(summary)
