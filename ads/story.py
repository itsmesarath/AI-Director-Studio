"""Story: a pasted script becomes scenes and shots, by rules. No AI is called, so the same script always gives the
same plan and every choice can be explained.

Script format (a small part of the screenplay convention):
  Title: The Lamp                      optional
  EXT. FOREST PATH - NIGHT             a heading starts a scene: INT. / EXT., the place, then the time of day
  Rain falls through the canopy.       action: plain sentences
  KESARI                               a name alone in capitals: the next lines are spoken by them
  (quietly)                            optional: how the line is said
  Someone is still awake.
  MILI (V.O.)                          a voice heard and not seen ((V.O.) or (O.S.)): the line plays over the picture
A script with no headings is one scene. NARRATOR lines become narration.

Who is a person: everyone with a spoken line, and everyone in the Library. Scripts also write sounds and props in
capitals (A loud CRASH), so a name in capitals in the action that is neither of those is only a guess: it is listed
in the plan (guessed_people) and becomes a person when it is ticked (propose(..., people=[...])).

Shot rules: one action or one spoken line per cut; one speaker per shot; a shot (one generated clip) holds up to
three cuts and twelve seconds; a spoken line is timed at 2.5 words a second. propose() only reads; apply() writes.
"""
import re

from . import project as PR

HEADING = re.compile(r"^\s*(INT\.?/EXT\.?|I/E\.?|INT\.?|EXT\.?|EST\.?)[ .]+(.+?)\s*$", re.I)
CUE = re.compile(r"^[A-Z][A-Z0-9 .'\-]{0,38}(\s*\((V\.O\.|O\.S\.|CONT'D)\))?$")
LIGHTS = [("FIRST LIGHT", "dawn"), ("DAWN", "dawn"), ("SUNRISE", "dawn"), ("MORNING", "morning"), ("NOON", "day"), ("AFTERNOON", "day"),
          ("DAY", "day"), ("SUNSET", "dusk"), ("DUSK", "dusk"), ("EVENING", "dusk"), ("MIDNIGHT", "night"), ("NIGHT", "night")]
LIGHT_SENTENCE = {"dawn": "Soft early dawn, cool and low", "morning": "Bright morning light with soft shadows", "day": "Clear daylight with soft shadows",
                  "dusk": "Dusk: warm low light and long shadows", "night": "Night: deep blue shadows and one small warm light"}
MOVES = ("walk", "run", "push", "climb", "ride", "cross", "follow", "enter", "leave", "leap", "flies", "fly", "rush", "crawl", "swim", "chase", "stride", "approach")
DETAILS = ("hand", "hands", "finger", "fingers", "eye", "eyes", "face", "tear", "tears", "lamp", "flame", "foot", "feet", "lips", "smile", "smiles")
# Whole words only: "window" is not wind, "firefly" is not fire, "rainbow" and "train" are not rain. "waves" is also
# what a hand does, so the sea is heard only when the script says the waves, the sea, the surf or the ocean.
SOUNDS = [(r"thunder\w*", "distant thunder"), (r"storm|storms|stormy", "rain and wind"), (r"rain|rains|raining|rained|rainy|rainfall|raindrops?", "rain"),
          (r"wind|winds|windy", "wind"), (r"fire|fires|campfire|bonfire", "a crackling fire"), (r"lamp|lamps", "the small hiss of a lamp"),
          (r"river|rivers", "the river"), (r"the waves|sea|surf|ocean", "waves"), (r"bird|birds|birdsong", "birds calling"), (r"footstep|footsteps", "footsteps"),
          (r"forest|forests", "leaves moving"), (r"cave|caves", "a quiet cave, water dripping")]
SOUNDS = [(re.compile(r"\b(?:" + words + r")\b", re.I), phrase) for words, phrase in SOUNDS]
MAX_CUTS, MAX_SHOT_S, WORDS_PER_S = 3, 12.0, 2.5
NARRATORS = ("NARRATOR", "NARRATION", "VOICE OVER", "V.O.")
OFF_SCREEN = re.compile(r"\((V\.O\.|O\.S\.)\)\s*$")
CAPITALS = re.compile(r"\b[A-Z][A-Z'\-]*(?:\s+[A-Z][A-Z'\-]*)*\b")
ARTICLES = ("THE", "A", "AN")
NOT_NAMES = ("INT", "EXT", "EST") + NARRATORS


def _key(s):
    return re.sub(r"[^A-Z0-9]+", "_", str(s or "").upper()).strip("_")


def _title(s):
    return " ".join(w.capitalize() for w in re.split(r"[\s_]+", str(s or "").strip()) if w)


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(str(text).split())) if s.strip()]


def _half(x, lo, hi):
    return max(lo, min(hi, round(x * 2) / 2.0))


# ---------------------------------------------------------------- reading the script
def parse(text):
    """-> {title, scenes: [{heading, place, int_ext, time, beats: [{kind: action|line, text, speaker?, delivery?, off_screen?}]}]}.
    Order is kept. A cue marked (V.O.) or (O.S.) gives a line with off_screen: the voice is heard and its speaker is
    not seen speaking. (CONT'D) is ordinary speech."""
    title, scenes, cur = "", [], None
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    i = 0

    def scene(heading="", place="", ie="", time=""):
        nonlocal cur
        cur = {"heading": heading, "place": place, "int_ext": ie, "time": time, "beats": []}
        scenes.append(cur)

    while i < len(lines):
        ln = lines[i].strip()
        i += 1
        if not ln:
            continue
        m = re.match(r"^title\s*:\s*(.+)$", ln, re.I)
        if m and not scenes:
            title = m.group(1).strip()
            continue
        h = HEADING.match(ln)
        if h and not (ln == ln.upper() or re.match(r"^(int|ext|est)\.", ln, re.I)):
            h = None  # "Interior walls..." in a sentence is not a heading
        if h:
            rest = h.group(2)
            place, _, time = rest.rpartition(" - ") if " - " in rest else (rest, "", "")
            scene(ln, place.strip(" .-"), "int" if h.group(1).upper().startswith("INT") and "/" not in h.group(1) else "ext" if h.group(1).upper().startswith(("EXT", "EST")) else "", time.strip())
            continue
        if cur is None:
            scene()
        nxt = lines[i].strip() if i < len(lines) else ""
        if CUE.match(ln) and nxt and not HEADING.match(nxt) and ln.upper() == ln and re.search(r"[A-Z]", ln):
            speaker = re.sub(r"\s*\(.*\)$", "", ln).strip()
            delivery, spoken = "", []
            while i < len(lines) and lines[i].strip():
                t = lines[i].strip()
                i += 1
                if t.startswith("(") and t.endswith(")") and not spoken:
                    delivery = t.strip("() ")
                else:
                    spoken.append(t)
            if spoken:
                cur["beats"].append({"kind": "line", "speaker": speaker, "text": " ".join(spoken), "delivery": delivery})
                if OFF_SCREEN.search(ln):
                    cur["beats"][-1]["off_screen"] = True
            continue
        para = [ln]
        while i < len(lines) and lines[i].strip() and not HEADING.match(lines[i]):
            para.append(lines[i].strip())
            i += 1
        for s in _sentences(" ".join(para)):
            cur["beats"].append({"kind": "action", "text": s})
    return {"title": title, "scenes": [s for s in scenes if s["beats"] or s["heading"]]}


def _light_of(time, prev):
    t = str(time or "").upper()
    if not t or any(w in t for w in ("CONTINUOUS", "SAME", "LATER", "MOMENTS")):
        return prev or "day"
    for w, k in LIGHTS:
        if w in t:
            return k
    return prev or "day"


# ---------------------------------------------------------------- shot rules
def _names_in(text, names):
    """The names found in the text, in the order of `names`. The longest name is looked for first and the words it
    covers are not read again, so "Old Man" is one person and does not also count as "Man"."""
    found, taken = set(), []
    for n in sorted(names, key=len, reverse=True):
        for m in re.finditer(r"\b" + re.escape(n) + r"\b", text, re.I):
            if not any(a < m.end() and m.start() < b for a, b in taken):
                taken.append(m.span())
                found.add(n)
    return [n for n in names if n in found]


def _plain_names(text, people):
    """KESARI in a script's action becomes Kesari: the prompt reads names the way the Library spells them."""
    for n in sorted(people, key=len, reverse=True):
        text = re.sub(r"\b" + re.escape(n.upper()) + r"\b", n, text)
    return text


def _capital_names(text):
    """The runs of words in capitals in a line of action, each read as one name: "OLD MAN" is Old Man, and a leading
    THE, A or AN is dropped. A run needs one word of three letters or more."""
    out = []
    for m in CAPITALS.finditer(text):
        words = [w.strip("'-") for w in m.group(0).split()]
        while words and words[0] in ARTICLES:
            words.pop(0)
        run = " ".join(w for w in words if w)
        if run and run not in NOT_NAMES and any(len(re.sub(r"[^A-Z]", "", w)) >= 3 for w in words) and run not in out:
            out.append(run)
    return out


def _cut_for(beat, first, last, prev_size, people, scene_people):
    """One beat -> one cut. An action that names nobody ("She smiles") is about the people the scene has shown so far."""
    text = beat["text"]
    low = re.findall(r"[a-z']+", text.lower())
    named = _names_in(text, people)
    if beat["kind"] == "line":
        who = [beat["speaker_name"]]
        size, camera = "MCU", "static"
        secs = _half(len(text.split()) / WORDS_PER_S + 0.8, 2.5, 8.0)
        action = f"{beat['speaker_name']} speaks" + (f", {beat['delivery']}" if beat.get("delivery") else "")
    else:
        who = named or list(scene_people)
        moving = any(any(w.startswith(m) for m in MOVES) for w in low)
        detail = any(w in DETAILS for w in low)
        size = "WS" if first else "CU" if detail else "MS" if moving else "MWS"
        if size == prev_size:  # the same size twice running makes the cut jump
            size = {"WS": "MS", "MWS": "MS", "MS": "MCU", "MCU": "MS", "CU": "MS"}[size]
        camera = (f"tracking with {who[0]} at their speed" if moving and who else "push in" if last and not first else "static")
        secs = _half(len(text.split()) / 2.8 + 1.5, 2.5, 6.0)
        action = _plain_names(text.rstrip("."), people)
    return {"size": size, "framing": f"{size}, eye level", "camera": camera, "action": action, "seconds": secs, "people": who,
            "subject": who[0] if len(who) == 1 else "",
            "line": {"speaker": beat["speaker_name"], "text": text, "delivery": beat.get("delivery", "")} if beat["kind"] == "line" else None}


def _sound(text, scene_text=""):
    """What is heard, from the words of the action: the sounds the shot itself names first, then the rest of what its
    scene names (rain does not stop for the one shot that does not mention it), three at most. Whole words only."""
    out = []
    for t in (text, scene_text):
        for word, phrase in SOUNDS:
            if phrase not in out and word.search(str(t or "")):
                out.append(phrase)
    return ", ".join(out[:3]) or "the quiet of the place"


def _heard_in(shot, line):
    """Can this shot also carry this off-screen line? One speaker a shot, and the words must fit in one clip."""
    words = sum(len(l["text"].split()) for l in shot["lines"] + [line]) + sum(len(n.split()) for n in shot["narration"])
    return shot["speaker"] in (None, line["speaker"]) and (not shot["lines"] or words / WORDS_PER_S + 0.5 <= MAX_SHOT_S)


def propose(p, text, people=None):
    """Read a script against a project. -> the plan: scenes with their shots, the Library items it needs, totals and
    notes. Changes nothing.

    `people` are the names ticked as people among the plan's guesses (guessed_people: names in capitals in the action
    that have no spoken line and are not in the Library). Unticked, such a name stays a word of the action."""
    doc = parse(text)
    if not doc["scenes"]:
        raise ValueError("there is nothing to plan yet: paste a script first")
    lib = p["library"]
    known_people = {}
    for it in sorted(lib.values(), key=lambda it: bool(it.get("base"))):  # a name means the base of its folder, not a follower
        if it["kind"] == "person":
            known_people.setdefault(it["name"].strip().lower(), it["id"])
    cues = []
    for sc in doc["scenes"]:
        for b in sc["beats"]:
            if b["kind"] == "line" and b["speaker"].upper() not in NARRATORS and _title(b["speaker"]) not in cues:
                cues.append(_title(b["speaker"]))
    known = list(dict.fromkeys(cues + [it["name"] for it in lib.values() if it["kind"] == "person"]))
    # Scripts introduce a person in capitals in the action, and write sounds and props the same way (A loud CRASH).
    # A rule cannot tell them apart, so a name in capitals that nobody speaks as and the Library does not hold is a
    # guess: it is a person only when it is ticked.
    ticked = list(dict.fromkeys(_title(n) for n in (people if isinstance(people, (list, tuple)) else []) if isinstance(n, str) and n.strip()))
    guessed = []
    for sc in doc["scenes"]:
        for b in sc["beats"]:
            if b["kind"] == "action":
                for run in _capital_names(b["text"]):
                    if not _names_in(run, known) and _title(run) not in [g["name"] for g in guessed]:
                        guessed.append({"name": _title(run), "written": run, "person": _title(run) in ticked})
    people_all = list(dict.fromkeys(known + ticked))
    scenes, items_new, n_shot, prev_light, notes = [], {}, 0, None, []
    unsure = [g["written"] for g in guessed if not g["person"]]
    if unsure:
        notes.append(f"{', '.join(unsure[:8])}{' and others' if len(unsure) > 8 else ''}: written in capitals in the action, with no spoken line and no entry in the Library, "
                     f"so {'it was' if len(unsure) == 1 else 'they were'} not made {'a character' if len(unsure) == 1 else 'characters'}. If one is a person, tick it, or add it to the Library first.")

    def need(item_id, kind, name, **fields):
        if item_id not in lib and item_id not in items_new:
            items_new[item_id] = dict(id=item_id, kind=kind, name=name, **fields)
        return item_id

    for si, sc in enumerate(doc["scenes"], 1):
        light = _light_of(sc["time"], prev_light)
        prev_light = light
        place_key = _key(sc["place"]) or "PLACE"
        place_id = next((it["id"] for it in lib.values() if it["kind"] == "place" and it.get("place") == place_key and it.get("light", "").lower() == light), None) \
            or need(f"PL_{place_key}_{light.upper()}", "place", f"{_title(sc['place']) or 'Place'}, {light}", place=place_key, light=light.upper())
        beats = sc["beats"]
        for b in beats:
            if b["kind"] == "line":
                b["speaker_name"] = _title(b["speaker"])
                b["narration"] = b["speaker"].upper() in NARRATORS
                b["voice"] = bool(b.get("off_screen")) and not b["narration"]
        # narration and a voice from off screen are heard over the picture; neither is a cut of its own
        pictures = [b for b in beats if not b.get("narration") and not b.get("voice")]
        cuts, so_far, prev_size = [], [], None
        for b in beats:
            if b.get("narration"):
                cuts.append({"narration": b["text"]})
                continue
            if b.get("voice"):
                cuts.append({"voice": {"speaker": b["speaker_name"], "text": b["text"], "delivery": b.get("delivery", ""), "off_screen": True}})
                continue
            bi = pictures.index(b)
            c = _cut_for(b, bi == 0, bi == len(pictures) - 1, prev_size, people_all, so_far)
            prev_size = c["size"]
            for n in c["people"]:
                if n not in so_far:
                    so_far.append(n)
            cuts.append(c)
        shots, cur, waiting, held = [], None, [], []
        for c in cuts:
            if "narration" in c and "size" not in c:
                if cur is None:
                    waiting.append(c["narration"])  # narration before the first picture goes onto the first shot
                else:
                    cur["narration"].append(c["narration"])
                continue
            if "voice" in c:  # an off-screen line rides on the shot it falls in; with no picture yet, or another speaker there, on the next one
                if cur is not None and not held and _heard_in(cur, c["voice"]):
                    cur["lines"].append(c["voice"])
                    cur["speaker"] = c["voice"]["speaker"]
                else:
                    held.append(c["voice"])
                continue
            speaker = c["line"]["speaker"] if c["line"] else None
            rides = bool(held) and speaker in (None, held[0]["speaker"])  # this picture can carry the off-screen line that is waiting
            full = cur and (len(cur["cuts"]) >= MAX_CUTS or cur["length_s"] + c["seconds"] > MAX_SHOT_S or (speaker and cur["speaker"] and speaker != cur["speaker"]) or rides)
            if cur is None or full:
                n_shot += 1
                cur = {"id": f"S{n_shot:02d}", "scene": str(si), "cuts": [], "length_s": 0.0, "speaker": None, "lines": [], "narration": waiting, "people": []}
                waiting = []
                shots.append(cur)
                while rides and held and _heard_in(cur, held[0]):
                    cur["lines"].append(held.pop(0))
                    cur["speaker"] = cur["lines"][-1]["speaker"]
            start = cur["length_s"]
            cur["cuts"].append({"start": start, "end": start + c["seconds"], "size": c["size"], "framing": c["framing"], "camera": c["camera"],
                                "action": c["action"], "subject": c["subject"]})
            cur["length_s"] += c["seconds"]
            cur["speaker"] = cur["speaker"] or speaker
            if c["line"]:
                cur["lines"].append(c["line"])
            for n in c["people"]:
                if n not in cur["people"]:
                    cur["people"].append(n)
        for v in held:  # the scene ended with an off-screen line still waiting for a picture
            if shots:
                shots[-1]["lines"].append(v)
                notes.append(f"{shots[-1]['id']} has {v['speaker']}'s off-screen line with no picture of its own to play over. Add a line of action before it in the script, or move the line in the shot.")
            else:
                notes.append(f"Scene {si}: {v['speaker']}'s off-screen line has no picture to play over, so it is left out. Add a line of action to the scene.")
        for sh in shots:  # one camera move a clip (decision 8, plan section 25): in H3 a move carries over the whole clip, so a
            if len(sh["cuts"]) > 1:  # closing push in is kept for a one-cut shot only; a clip of static cuts stays static
                for c in sh["cuts"]:
                    if c["camera"] == "push in":
                        c["camera"] = "static"
        for sh in shots:  # a shot must be long enough to hear its words: the last cut holds for the difference
            words = sum(len(l["text"].split()) for l in sh["lines"]) + sum(len(n.split()) for n in sh["narration"])
            short = _half(words / WORDS_PER_S + 0.5 - sh["length_s"], 0, 60) if words else 0
            if short > 0 and sh["cuts"]:
                room = max(0.0, min(short, MAX_SHOT_S - sh["length_s"]))  # never past what a shot may last: the rest is said, not stretched
                sh["cuts"][-1]["end"] += room
                sh["length_s"] += room
                if room < short:
                    notes.append(f"{sh['id']} has {words} words to hear and only {sh['length_s']:g} s: split the line across two shots, or shorten it")
        scene_text = " ".join(b["text"] for b in beats if b["kind"] == "action")  # what is seen and heard, not what is said
        objects = [it["id"] for it in lib.values() if it["kind"] == "object" and not it.get("base") and re.search(r"\b" + re.escape(it["name"]) + r"\b", scene_text, re.I)]
        out_shots = []
        for sh in shots:
            uses = [{"item": place_id, "role": "place", "job": ""}]
            for n in sh["people"]:
                uses.append({"item": known_people.get(n.lower()) or need(f"CH_{_key(n)}", "person", n), "role": "person", "job": ""})
            text_sh = " ".join(c["action"] for c in sh["cuts"])
            uses += [{"item": o, "role": "object", "job": ""} for o in objects if re.search(r"\b" + re.escape(lib[o]["name"]) + r"\b", text_sh, re.I)]
            first = sh["cuts"][0]["action"]
            out_shots.append({"id": sh["id"], "scene": str(si), "title": (first[:57] + "...") if len(first) > 60 else first, "action": ". ".join(c["action"] for c in sh["cuts"]) + ".",
                              "length_s": sh["length_s"], "mode": "first_frame", "cuts": sh["cuts"], "uses": uses, "lines": sh["lines"], "narration": sh["narration"],
                              "sound": _sound(text_sh, scene_text), "music": "", "join": "cut"})
        if not out_shots and not held:
            notes.append(f"Scene {si} has a heading and no action or lines yet")
        scenes.append({"id": str(si), "title": _title(sc["place"]) or f"Scene {si}", "place": place_key, "light": light.upper(), "heading": sc["heading"],
                       "lines": "\n".join(([sc["heading"]] if sc["heading"] else [])
                                          + [(f"{b['speaker']}{' (V.O.)' if b.get('voice') else ''}: " if b["kind"] == "line" else "") + b["text"] for b in beats]),
                       "shots": out_shots})
    all_shots = [s for sc in scenes for s in sc["shots"]]
    return {"title": doc["title"], "scenes": scenes, "items_new": list(items_new.values()), "guessed_people": guessed,
            "totals": {"scenes": len(scenes), "shots": len(all_shots), "cuts": sum(len(s["cuts"]) for s in all_shots),
                       "seconds": sum(s["length_s"] for s in all_shots), "lines": sum(len(s["lines"]) for s in all_shots)},
            "replaces": {"scenes": len(p["scenes"]), "shots": len(p["shots"]), "notes": PR.why_count(p)}, "blocked": made_work(p), "notes": notes}


def made_work(p):
    """Why the story cannot be re-planned in place: the shots already have pictures or clips that a new plan would orphan.
    The film is changed by hand from here on (project.insert_shot, edit_shot, set_uses, set_first), and tried on a copy."""
    n = sum(1 for s in p["shots"].values() if s["still"]["versions"] or s["takes"] or (s.get("layout") or {}).get("versions"))
    return (f"{n} shot{'s' if n != 1 else ''} already {'have' if n != 1 else 'has'} a still, a layout or a clip, and a new plan would leave {'them' if n != 1 else 'it'} without a shot. "
            "Change the film on the Board instead: Add a shot, Edit the shot, Who is in it. To try a change without touching this film, make a copy of it first (Projects, Make a copy).") if n else ""


def first_frame(p, shot, listed=None, names=None, opens=False):
    """Who and what is in view when a shot starts -> Library ids, in the shot's own order. The one rule for it, used
    when a plan is written (aiplan.to_plan) and when a film planned before shots kept this list is brought up to date
    (upgrade.py): the plan's own list when it gives one (`listed`: names); else whoever the first cut names, in its
    action or as its subject. The place is never on the list. `names`: {id: name} for items that are not in the Library
    yet (a plan's new items). The list can be empty: a first cut that names nobody starts on the place alone.
    `opens`: also read the shot's own sentence for its first moment (As the shot opens), which is what its still is
    made from (compile._opening, blocking.auto). For a saved film; a plan being written is read as it always was.
    The rule reads names only: someone who is there under another word ("the bundle" for the newborn) is not found."""
    lib = p.get("library") or {}
    cut = (shot.get("cuts") or [{}])[0]
    listed = {" ".join(str(x or "").split()).lower() for x in (listed or []) if " ".join(str(x or "").split())}
    opening = ((str(shot.get("opens") or "") + " " if opens else "") + str(cut.get("action") or "") + " " + str(cut.get("subject") or "")).lower()
    out = []
    for u in shot.get("uses") or []:
        if u.get("role") == "place":
            continue
        nm = (names or {}).get(u["item"]) or (lib.get(u["item"]) or {}).get("name", "")
        bare = re.sub(r"^(the|a|an)\s+", "", nm.lower())
        if (nm.lower() in listed or bare in listed) if listed else bool(bare and re.search(r"\b" + re.escape(bare) + r"\b", opening)):
            out.append(u["item"])
    return out


def apply(p, text, people=None):
    """Replace the project's scenes and shots with the plan for this script, and add the Library items it needs.
    Library items are only ever added. Refuses when shots already have stills or clips.
    `people` are the guessed names that were ticked as people: the plan saved is the plan that was shown."""
    return apply_plan(p, propose(p, text, people), text)


def apply_plan(p, plan, text):
    """Save a plan (the rule planner's, or one the chosen AI wrote: aiplan.to_plan). Library items are only ever added;
    an item that is there keeps everything it has. Refuses when shots already have stills or clips."""
    why = made_work(p)
    if why:
        raise ValueError(why)
    new_ids = {}
    for it in [i for i in plan["items_new"] if not i.get("base")] + [i for i in plan["items_new"] if i.get("base")]:
        if it["id"] in p["library"]:
            continue
        if it.get("base"):  # a version in a folder: it follows its base, and remembers what its picture is made from
            f = PR.add_follower(p, it["base"], it.get("label") or "version", it.get("differs") or "")
            if it.get("refs_plan"):
                f["refs_plan"] = it["refs_plan"]
            new_ids[it["id"]] = f["id"]
        else:
            PR.add_item(p, it["id"], it["kind"], it["name"], **{k: v for k, v in it.items() if k in ("place", "light", "description", "descriptions", "sheet", "scale", "size_cm", "measure_what", "measure_cm", "view", "light_here", "chosen", "own_words") and (v or k == "view")})
    p["scenes"], p["shots"] = [], {}
    words = p.setdefault("text", {})
    lights, places = words.setdefault("lights", {}), words.setdefault("places", {})
    if plan.get("look") and not str(words.get("style") or "").strip():
        words["style"] = plan["look"]  # the film's look is set once; a look that is there is yours and stays
    for sc in plan["scenes"]:
        # what the scene is for and its turn, when the plan gives them (Plan with AI, step 7b): the owner's to change in Story
        PR.add_scene(p, sc["id"], title=sc["title"], place=sc["place"], light=sc["light"], lines=sc["lines"], **{k: sc[k] for k in ("intent", "turn") if sc.get(k)})
        if not lights.get(sc["light"]):
            lights[sc["light"]] = (plan.get("light_words") or {}).get(sc["light"]) or LIGHT_SENTENCE.get(sc["light"].lower(), "")
        if not places.get(sc["place"]) and (plan.get("place_words") or {}).get(sc["place"]):
            places[sc["place"]] = plan["place_words"][sc["place"]]
        for sh in sc["shots"]:
            fields = {k: v for k, v in sh.items() if k not in ("id", "scene")}
            fields["uses"] = [dict(u, item=new_ids.get(u["item"], u["item"])) for u in sh.get("uses") or []]
            if isinstance(sh.get("first"), list):
                fields["first"] = [new_ids.get(i, i) for i in sh["first"]]
            if sh.get("from_picture"):  # the composed Library picture this shot opens like (aiplan.to_plan)
                fields["from_picture"] = new_ids.get(sh["from_picture"], sh["from_picture"])
            for k in ("sides", "looks", "facing", "views", "paths"):  # by Library id: an item the plan made may have been found in the Library under another id
                if isinstance(sh.get(k), dict):
                    fields[k] = {new_ids.get(i, i): v for i, v in sh[k].items()}
            PR.add_shot(p, sh["id"], sc["id"], **fields)
    p["script"] = str(text)
    p["planned_with"] = PR.VERSION  # the Studio that saved this plan: a later one can tell what the plan has not had (upgrade.py)
    if plan["title"] and p.get("title") in ("", p["name"]):
        p["title"] = plan["title"]
    return plan
