"""Voice cards. H3 makes each voice together with the clip, so what keeps a voice the same from clip to clip is the
same speaker id and the same description of the voice in every clip it speaks in. A voice card holds that description.

A card is a Library item of kind "voice" named after the speaker ("Narrator", "Kesari"). There is no voice upload and
no recording of a person anywhere here: a card is words only. Pure: reads and changes the project dict.
"""
import re

from . import compile as CP
from . import project as PR

NARRATOR_DEFAULT = "a calm, warm voice"


def card_for(p, speaker):
    return next((it for it in p["library"].values() if it["kind"] == "voice" and it["name"].strip().lower() == str(speaker).strip().lower()), None)


def cards(p):
    """Everyone who speaks in the film, in order of first speaking: [{speaker, id, item, description, shots, narrator}].
    `description` is what goes into the clips now: the card's, else the person's, else the narrator's default."""
    out = []
    for speaker, sid in CP.speakers(p).items():
        narrator = speaker == CP.NARRATOR
        shots = [s for s in PR.film_order(p) if (p["shots"][s].get("narration") if narrator else any((l.get("speaker") or "Voice") == speaker for l in p["shots"][s].get("lines") or []))]
        it = card_for(p, speaker)
        said = CP._voice(p, speaker)
        out.append({"speaker": speaker, "id": sid, "item": it["id"] if it else None, "narrator": narrator, "shots": shots,
                    "description": said[len(" with "):] if said else (NARRATOR_DEFAULT if narrator else "")})
    return out


def ensure(p):
    """Add a voice card for every speaker who has none. A new card starts with the description already in use
    (the person's voice words, or the narrator's default), so nothing about the clips changes until you edit it."""
    added = []
    for c in cards(p):
        if c["item"]:
            continue
        iid = "VO_" + (re.sub(r"[^A-Za-z0-9]+", "_", c["speaker"]).strip("_").upper() or "VOICE")
        n = 2
        while iid in p["library"]:
            iid = f"{iid.rstrip('0123456789_')}_{n}"
            n += 1
        it = PR.add_item(p, iid, "voice", c["speaker"])
        it["description"] = c["description"]
        added.append(iid)
    return added
