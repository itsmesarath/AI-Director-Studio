"""Source-image landmarks and bounded skeletal direction for AnimCode."""
import math
import re

PINS = ("root","neck","shoulder","shoulderb","elbowb","wristb",
        "hip","knee","ankle","hipb","kneeb","ankleb","tipb","toe","toeb")
CHAINS = {"arm":("shoulder","elbow","wrist"),"armb":("shoulderb","elbowb","wristb"),
          "leg":("hip","knee","ankle"),"legb":("hipb","kneeb","ankleb")}
BODY = ("root","neck")
NEEDS = {p:BODY for p in ("lean","shift","rise")}
LIMITS = dict(lean=(-10,10),shift=(-15,15),rise=(-12,12),walk=(0,100),pace=(25,100))
for name,pins in CHAINS.items():
    for axis in "xy":
        NEEDS[name+axis]=pins
        LIMITS[name+axis]=(-22,22)
JOINTS = {"chest": 12}
NEEDS["chest"] = BODY
for suffix in ("", "b"):
    for chain, angles in (("arm", {"upperarm": 24, "forearm": 32, "hand": 28}),
                          ("leg", {"thigh": 20, "shin": 32, "foot": 20})):
        for control, maximum in angles.items():
            JOINTS[control+suffix] = maximum
            NEEDS[control+suffix] = CHAINS[chain+suffix]
LIMITS.update({key: (-maximum, maximum) for key, maximum in JOINTS.items()})
NEEDS["walk"]=NEEDS["pace"]=BODY+CHAINS["leg"]+CHAINS["legb"]


def check(actor,control):
    if control not in NEEDS:
        return
    pins=actor["pins"]
    required=NEEDS[control]
    missing=[key for key in required if key not in pins]
    if missing:
        raise ValueError(f'{actor["name"]} needs these pins for {control}: '+", ".join(missing))
    for chain in (BODY,*CHAINS.values()):
        if set(chain)<=set(required):
            for a,b in zip(chain,chain[1:]):
                if math.dist(pins[a],pins[b])<.1:
                    raise ValueError(f"Separate the {a} and {b} pins.")


def edit(cmd,people,person):
    m=re.fullmatch(r"(?:auto walk|walk cycle)(?: for)? (.+?)(?: strength (\d{1,3}))?(?: pace (\d{1,3}))?",cmd,re.I)
    if m:
        actor=person(m[1])
        check(actor,"walk")
        strength,pace=int(m[2] or 48),int(m[3] or 52)
        if strength>100 or not 25<=pace<=100:
            raise ValueError("Choose walk strength 0–100 and pace 25–100 cycles per minute.")
        actor["tracks"].update(walk=[[0,strength]],pace=[[0,pace]])
        return f'Walk in place · {actor["name"]} · {pace} cycles/min'
    m=re.fullmatch(r"clear (skeletal motion|articulation|joint motion|walk)(?: for (.+))?",cmd,re.I)
    if m:
        actors=[person(m[2])] if m[2] else list(people.values())
        if not actors:
            raise ValueError("Add a character first.")
        controls={"skeletal motion": LIMITS, "walk": ("walk","pace")}.get(m[1].lower(), JOINTS)
        for actor in actors:
            for prop in controls:
                actor["tracks"].pop(prop,None)
        return "Cleared "+m[1]+" · "+", ".join(a["name"] for a in actors)


DIRECTION="""Skeletal animation uses source-image coordinates. Only propose controls with all required pins.
Lean rotates the upper body clockwise about root, shift moves right and rise moves up in percent of torso length.
These three need root and neck. Use subtle movements, typically 1–4 degrees or 1–5 percent.
armx and army offset the first wrist in percent of total arm length, positive right and down.
armbx and armby control the second wrist. Each needs its shoulder, elbow and wrist (suffix b for second).
legx, legy, legbx and legby offset the ankles in percent of leg length, using hip, knee and ankle pins.
Walk cycles in place. Walk strength 0–100 and pace 25–100 cycles/min require torso and both legs.
Joint angles in degrees clockwise are relative to the parent after solving reach, walk and lean.
chest needs root and neck and rotates the upper body. upperarm, forearm, hand require shoulder, elbow, wrist.
thigh, shin, foot require hip, knee, ankle. For side B append b to the control and the three pins.
Fingertip or toe pins refine the end direction. Do not double an elbow or wrist gesture with bend or wrist.
Start and end at zero for a returning gesture. Use small values for illustrations. Preserve all unrelated tracks."""
