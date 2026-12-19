"""Cinematic pass. Only bounded settings cross from the Director to the renderer."""
import json
import math
import re
from . import animcode_camera as camera

CHOICES = {
    "look": ("anime realistic", "neutral", "moonlight", "amber"),
    "subject": ("tracked", "orbit", "none"),
    "surface": ("glass", "lake", "off"),
    "material": ("gold", "copper", "sapphire", "pearl"),
}
DEFAULT = dict(look="anime realistic", subject="tracked", surface="glass", material="gold",
               roughness=38, metallic=52, scale=50, shafts=42, haze=18, bloom=22,
               focus=25, exposure=50, lightX=14, lightY=10, ripples=36, wind=30)
RANGES = [k for k in DEFAULT if k not in CHOICES]


def settings(value):
    if not isinstance(value, dict) or set(value) - DEFAULT.keys() - {"camera"}:
        raise ValueError("Check Cinematic Engine settings.")
    clean = {**DEFAULT, **value}
    for key, choices in CHOICES.items():
        if clean[key] not in choices:
            raise ValueError("Choose a supported " + key + ".")
    for key in RANGES:
        n = clean[key]
        if type(n) not in (int, float) or not math.isfinite(n) or not 0 <= n <= 100:
            raise ValueError(f"Set {key} between 0 and 100.")
        clean[key] = round(n)
    if "camera" in clean:
        clean["camera"]=camera.validate(clean["camera"])
    return clean


PROMPT = """Set the AnimCode Cinematic Engine for this existing shot. Return settings only.
Use the shot description, current look and requested intent. Keep unspecified controls unchanged.
All numbers are 0 to 100. Exposure 50 is neutral. Higher focus softly blurs the edges. Keep faces sharp.
lightX and lightY are percentages from top left. Shafts scatter from bright areas. Haze softens distance.
Bloom spreads highlights. Roughness, metallic and material shade the procedural 3D geometry.
Scale 50 preserves authored size. Tracked replaces existing butterfly layers with articulated 3D butterflies
following their original paths and fingertip contact. Orbit adds a new moving metal sculpture. None omits
extra 3D geometry. Glass adds rain refraction at the edges. Lake reflects the lower part in rippling water.
Off bypasses water. Ripples controls the drop impulses, wind controls surface movement. Keep effects subtle."""


def direct(message, current, infer):
    cmd = re.sub(r"(?i)^(?:please )?anim\s*code[,: ]*", "", message).strip(" .!")
    if re.search(r"\bcamera\b",cmd,re.I):
        result=camera.direction(cmd,current,infer,settings(current.get("cinematic") or {}))
        if result:
            return result
    if re.fullmatch(r"(?:disable|remove|turn off) (?:the )?cinematic(?: engine| effects)?", cmd, re.I):
        return dict(op="cinematicOff", reply="Remove the cinematic pass from this draft.")
    if re.fullmatch(r"(?:auto[- ]?(?:tune|balance)|refine|balance) (?:the )?cinematic(?: engine| effects)?", cmd, re.I):
        return dict(op="cinematicTune", reply="Measure the rendered frames and suggest a lighting adjustment.")
    m = re.match(r"(?i)^(?:(?:open|show|set|apply|enable|use) (?:the )?)?(cinematic(?: engine)?|direct cinematography)\b", cmd)
    if not m:
        return
    base = settings(current.get("cinematic") or {})
    instruction = cmd[m.end():].strip(" ,:.")
    if m[1].lower() == "direct cinematography":
        if not infer:
            raise ValueError("Start a local model or use the Cinematic Engine sliders.")
        description = dict(direction=instruction, current=base, title=str(current.get("title",""))[:100],
                           layers=[row.get("name") for row in (current.get("layers") or [])[:16] if isinstance(row,dict)])
        props = {k:dict(type="string",enum=list(v)) for k,v in CHOICES.items()}
        props.update({k:dict(type="integer",minimum=0,maximum=100) for k in RANGES})
        schema = dict(type="object",properties=props,required=list(props),additionalProperties=False)
        answer = infer(PROMPT,json.dumps(description),schema,creative=True,ranking=True)
        result = answer[0] if isinstance(answer,tuple) else answer
        if not isinstance(result,dict) or not result:
            raise ValueError("The Director did not suggest settings.")
        base = settings({**base, **result})
    elif instruction:
        text = instruction.lower().replace("anime-realistic","anime realistic")
        if text in ("reset","defaults"):
            base = settings({})
        else:
            matched = False
            for key, choices in CHOICES.items():
                for v in choices:
                    if re.search(r"\b"+v+r"\b",text):
                        base[key]=v
                        matched=True
            for key in RANGES:
                name = key.lower().replace("light","light ?")
                found = re.search(r"\b"+name+r"\b\s*(?:to|=|:)?\s*(-?\d+(?:\.\d+)?)",text)
                if found:
                    base[key]=float(found[1])
                    matched=True
            if not matched:
                raise ValueError("Use Cinematic with named settings or start with Direct cinematography for a creative brief.")
            base=settings(base)
    return dict(op="cinematic",cinematic=base,reply="Preview the cinematic pass · "+base["look"]+" · "+base["surface"])
