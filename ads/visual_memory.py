"""Replay visible changes in film order. Persist decisions, never inferred observations."""
import re

from . import project as P, continuity, sequence as SQ, blocking as BL, accessories

OPTIONS = {"moisture": ("dry", "damp", "wet", "soaked"),
           "condition": ("intact", "scuffed", "torn", "cracked", "broken", "repaired")}
_FIELDS = {value: key for key, choices in OPTIONS.items() for value in choices}
_PART = r"(?:(?:left|right) )?(?:shoulder|sleeve|cuff|shirt|coat|jacket|dress|boots?|trousers|hair|strap|handle|canopy|lens|hem|scarf|gloves?|shoes?)"
_VALUE = "(?:" + "|".join(_FIELDS) + ")"


def edit(p, body):
    sid, iid = body.get("id"), body.get("item")
    if sid not in P.film_order(p) or not isinstance(iid, str):
        raise ValueError("Choose a shot and a linked subject.")
    shot = p["shots"][sid]
    if P.get_scene(p, shot["scene"]).get("locked"):
        raise ValueError("Unlock the scene before changing visual memory.")
    if not any(u["item"] == iid and u["role"] in ("person", "object")
               for u in shot.get("uses", [])) or iid not in p["library"]:
        raise ValueError("This subject is no longer linked to the shot.")
    phase, data = body.get("phase"), body.get("values")
    choices_by_key = dict(OPTIONS)
    if isinstance(data, dict) and set(data).intersection(accessories.KINDS):
        for d in accessories.designs(p, [iid]):
            choices_by_key[d["kind"]] = ("worn", "removed")
    if phase not in ("opening", "exit") or not isinstance(data, dict) or set(data) - {*choices_by_key, "detail", "reset"}:
        raise ValueError("Choose an opening or exit and valid visual details.")
    if phase == "opening" and iid not in BL.frame_items(p, sid) and data:
        raise ValueError("This subject enters later. Record the change at exit.")
    if type(data.get("reset", False)) is not bool:
        raise ValueError("Choose whether the earlier state ends here.")
    for key, choices in choices_by_key.items():
        if key in data and data[key] not in choices:
            raise ValueError("Choose a listed " + key + ".")
    detail = data.get("detail", "")
    if not isinstance(detail, str) or "\x00" in detail or len(detail) > 160:
        raise ValueError("Keep the detail within 160 characters.")
    cleaned = {k: v for k, v in data.items() if v and k != "detail"}
    if detail.strip():
        cleaned["detail"] = " ".join(detail.split())
    saved = shot.get("visual_states", {})
    record = saved.get(iid, {})
    if record.get(phase, {}) == cleaned:
        raise ValueError("The visual state is unchanged.")
    if cleaned:
        shot.setdefault("visual_states", {}).setdefault(iid, {})[phase] = cleaned
    else:
        del record[phase]
        if not record:
            del saved[iid]
        if not saved:
            del shot["visual_states"]
    return dict(saved=True)


def _read(text, name, kinds=()):
    """Only direct subject predicates. Rain, nearby wet pavement and other people don't qualify."""
    if not text or not name:
        return {}
    s = " ".join(text.lower().replace("’", "'").split())
    who = r"\b" + re.escape(name.lower().replace("’", "'")) + r"\b"
    part = rf"(?P<part>{_PART})"
    found = {}
    value = rf"(?P<value>{_VALUE})\b(?![-'])"
    garment = r"(?:his|her|their) (?:\w+ ){0,3}(?:shirt|jacket|coat|dress)"
    patterns = (
        (rf"{who}(?:'s {part})? (?:is|stays|looks|becomes|gets|remains|now) {value}", None),
        (rf"{who}'s {value} {part}\b", None),
        (rf"{who}'s {part}[^.;,]{{0,75}}, {garment} {value}", None),
        (rf"{who}'s {part}[^.;,]{{0,75}}, {garment} (?:beginning to darken with rain|darkening in the rain)\b", "damp"),
        (rf"\brain(?:drops)? darken(?:s)? (?:\w+ ){{0,5}}across {who}'s {part}\b", "wet"),
        (rf"\brain soaks {who}'s (?:\w+ ){{0,3}}(?:shirt|coat|jacket) across the {part}\b", "soaked"),
        (rf"\brain (?:falls|falling) on {who}'s {part}\b", "wet"),
    )
    for pattern, inferred in patterns:
        for m in re.finditer(pattern, s):
            if re.search(r"\b(?:never|not|no|if|without)\s+$", s[:m.start()]):
                continue
            word = inferred or m["value"]
            field = _FIELDS[word]
            if field not in found or found[field][0] < m.start():
                found[field] = (m.start(), " ".join(filter(None, [m["part"], word])))
    result = {k: v[1] for k, v in found.items()}
    for kind in kinds:
        pattern = (who + r" (?:is )?(?P<act>without|removes|takes off|wears|wearing|puts on) "
                   r"(?:(?:his|her|their|the|a|an) )?(?:" + accessories.KINDS[kind] + r")")
        for m in re.finditer(pattern, s):
            if not re.search(r"\b(?:never|not|no|if|without)\s+$", s[:m.start()]):
                result[kind] = "removed" if m["act"] in ("without","removes","takes off") else "worn"
    return result


def _apply(before, automatic, manual, sid, phase):
    state = {} if manual.get("reset") else before.copy()
    for field, value in {**automatic, **manual}.items():
        if field != "reset":
            if field in accessories.KINDS:
                value = field + " " + value
            state[field] = dict(value=value, shot=sid, phase=phase, source="saved" if field in manual else "script")
    return state


def _reference(shot, sid, iid, version):
    v = SQ.approved(shot.get("still") or {})
    if v and version and v.get("file") and (v.get("inputs") or {}).get("items", {}).get(iid) == version.get("sha256") and version.get("sha256"):
        return dict(shot=sid, n=v["n"], file=v["file"], sha=v.get("sha256"))


def timeline(p, through=None):
    """Match exact variants. Bridge scene cuts only with a continuing cast member."""
    ledger = continuity.in_force(p)
    result, last, kinds = {}, {}, {}
    previous, scene, actors = "continuous", None, set()
    for sid in P.film_order(p):
        sh = p["shots"][sid]
        tag = SQ.tag(sh)
        uses = [u for u in sh.get("uses", []) if u["role"] in ("object", "person") and u["item"] in p["library"]]
        cast = {u["item"] for u in uses if u["role"] == "person"}
        if (SQ.reset(previous, tag) or "reflection" in (tag, previous)
                or (scene != sh["scene"] and not actors.intersection(cast))):
            last.clear()
        previous, scene, actors = tag, sh["scene"], cast
        here = result[sid] = {}
        opening = set(BL.frame_items(p, sid))
        actions = [c.get("action") for c in sh.get("cuts", [])] + [(sh.get("continuity_intent") or {}).get("exit")]
        for u in uses:
            iid = u["item"]
            item = p["library"][iid]
            base = P.base_of(p, iid)
            name = item["name"]
            visible = iid in opening
            version = SQ.approved(item)
            if iid not in kinds:
                kinds[iid] = [d["kind"] for d in accessories.designs(p, [iid])]
            prior = last.get(base, {})
            if u.get("exit") or prior.get("item") != iid:
                prior = {}
            edits = {phase:{k:v for k,v in values.items() if k not in accessories.KINDS or k in kinds[iid]}
                     for phase,values in sh.get("visual_states", {}).get(iid, {}).items()}
            auto = {}
            if visible:
                state, origin = SQ.state(p, sid, iid, ledger)
                if state and not origin:
                    auto.update(_read(name + " is " + state, name))
                auto.update(_read(sh.get("opens"), name, kinds[iid]))
            entry = _apply(prior.get("exit", {}), auto, edits.get("opening", {}) if visible else {}, sid, "opening")
            changes = {}
            for action in actions:
                changes.update(_read(action, name, kinds[iid]))
            end = _apply(entry, changes, edits.get("exit", {}), sid, "exit")
            reference = prior.get("frame")
            here[iid] = dict(item=iid, name=name, opening=visible, entry=entry if visible else {},
                                   exit=end, saved=edits, previous=prior.get("sid"), reference=reference)
            frame = _reference(sh, sid, iid, version) if visible else None
            last[base] = dict(item=iid, sid=sid, exit=end, frame=frame or reference)
        if sid == through:
            break
    return result


def cues(rows):
    return [dict(item=iid, name=row["name"], states=row["entry"])
            for iid, row in rows.items() if row["entry"]]


def guidance(records):
    return " ".join(f"Match the visible details of {r['name']} (" +
                    ", ".join(x["value"] for x in r["states"].values()).rstrip(".") + ")."
                    for r in records)


def history(p, request, focus):
    """Source lines for a Director question, without copying carried details into every shot."""
    query = request.casefold()
    names = {i["name"].casefold() for i in p["library"].values() if i.get("name") and
             i["name"].casefold() in query}
    facts = []
    for sid, rows in timeline(p).items():
        for r in rows.values():
            if names and r["name"].casefold() not in names:
                continue
            for phase, values in (("opening",r["entry"]),("exit",r["exit"])):
                changes = [a["value"] for a in values.values() if a["shot"]==sid and a["phase"]==phase]
                if r["saved"].get(phase,{}).get("reset"):
                    changes.insert(0,"earlier state cleared")
                if changes:
                    facts.append((sid, f"{sid} {phase} · {r['name']} · " + ", ".join(changes)))
    if not facts:
        return []
    order = {sid:i for i,sid in enumerate(P.film_order(p))}
    rank = lambda pair: (pair[0] not in request.upper(), abs(order[pair[0]]-order[focus]))
    relevant = sorted(facts,key=rank)[:12]
    return [text for sid,text in facts if (sid,text) in relevant]


def describe(p, sid):
    from . import predictive
    rows = timeline(p, sid)[sid]
    props = predictive.flow(p)[sid]
    for iid, row in rows.items():
        item = p["library"][iid]
        design = SQ.approved(item)
        if design:
            row["design"] = {k: design.get(k) for k in ("file", "n", "sha256")}
        if iid in props:
            prop = props[iid]
            for key in ("owner", "end_owner", "prior_owner"):
                if prop.get(key) in p["library"]:
                    row[key] = p["library"][prop[key]]["name"]
            row.update(prop_entry=prop["entry"], prop_exit=prop["exit"])
    records = cues(rows)
    for d in accessories.designs(p, list(rows)):
        row = rows[d["item"]]
        row.setdefault("wear", []).append(d["kind"])
        if accessories.expected(d, records):
            row.setdefault("accessories", []).append(" ".join(filter(None, [d["side"], d["kind"]])))
    return rows
