"""Make all: the Library's missing pictures, one after another, on one press.

the filmmaker's word (2026-11-15): one press on Make all is the confirm for the pictures it lists. So:
- the list is fixed at the press: only pictures that can be made at that moment (a new design from its description; a
  version in a folder once its base is approved; a Location and characters picture once the location and the
  characters are approved). Nothing joins the line later. The request names the pictures it was pressed for; one that
  names none starts none. A turned view or a wide view of a place is not on the line: it has its own run, from the place.
- one picture at a time: the next starts when the one before has arrived.
- a picture that fails stops the line. Nothing is tried again.
- Stop ends the line after the picture being made.
- every picture arrives as a draft. Approving stays a person's choice.
The request must carry the engine's confirm word, as every run does. Clips are not part of this: each clip keeps its own press.

Three-view sheets (the filmmaker, 2026-11-20; the film setting settings.sheets, on unless turned off): each person's and thing's
sheet is listed right after its design, drawn from the picture that design has just made (a draft: its version and sha256
are recorded, and the sheet says it needs redoing if another version is approved), or from the approved picture when the
design is not on the line. A sheet whose folder already has one drawn from that picture is not listed. A sheet is a
picture like any other on the list: one at a time, a failure stops the line, nothing is retried, it arrives as a draft.

The six-panel character sheet (refsheet.py, the H3 reference model as a still engine) is never on the line: the filmmaker's
Make all exception covers the Library pictures H3-Image makes, and this is another engine, with its own press and its
own card. A sheet row here is always the three-view sheet (recipe "turnaround"); when one is listed, the list's `note`
(SIX_PANEL_NOTE, from note()) says so in the dialog.
"""
import asyncio

from . import links as LK
from . import project as PR
from . import recipes as RC
from . import runlog as RL
from . import runs as RUNS


def entry_for(p, iid):
    """What Make all would run for this item -> (the request's fields, "") or (None, why it has to wait)."""
    it = p["library"][iid]
    if it.get("base") and isinstance(it.get("camera"), dict) and it["camera"].get("move"):
        return None, "This view is made with Move the camera, one press at a time."
    if it.get("base") and isinstance(it.get("camera"), dict) and it["camera"].get("orbit"):
        # a view cut out of one clip that walks round the place (placeviews.py): a clip, never a Make all picture. As a
        # plain variant it would be the front view with one change, filed under an angle it was never seen from.
        return None, f"Cut from a clip that goes round its place: open {LK._name(p, it['base'])} and press Views of this place."
    if it.get("base") and it.get("turnaround"):
        # a three-view sheet is drawn from its person's or thing's approved picture, with its own run. As a plain variant
        # it would be one view with one change, and a reference clip would call it a sheet of every side.
        return None, (f"Made from its {'person' if it['turnaround'] == 'person' else 'thing'}: open {LK._name(p, it['base'])} and press Make the three-view sheet, "
                      "or Character sheet, six panels, which Make all never makes.")
    if it.get("base") and (it.get("camera") or it.get("wide")):
        # a turned view or a wide view is drawn from the place's set, with its own run. As a plain variant it would be the
        # front view with one change, filed under an angle it was never seen from, and every later turn would build on it.
        how = "Make the wide view" if it.get("wide") else "Turn the camera"
        return None, f"Made from its place: open {LK._name(p, it['base'])} and press {how}."
    if it.get("base"):
        rp = it.get("refs_plan") or {}
        binned = LK.in_the_bin(p, iid)
        if binned:  # someone it is planned with was deleted: it waits for them, by name, until they are restored or replaced
            return None, LK.bin_wait(p, binned)[0].upper() + LK.bin_wait(p, binned)[1:] + "."
        if rp.get("refs"):
            # Whoever and whatever the words name goes in as a picture too, so the same Kesari and the same lantern are in every
            # picture and not ones the engine invents. The pictures the plan or the owner listed are kept as they are: a name in
            # the words never puts one of them out. When they do not all fit, no rule chooses who is left to words alone (that
            # one can be a sacred figure): the row waits, and the owner chooses on the picture's own card.
            waits = [i for i in rp.get("waits") or [] if i not in rp["refs"]]
            if waits:  # the plan named more people than four pictures hold: who goes in is the owner's to choose
                return None, RC.waits_sentence(p, waits)
            frame = rp.get("frame") if isinstance(rp.get("frame"), dict) else {}
            words = " ".join([str(rp.get("change") or "")] + [str(v) for v in (rp.get("actions") or {}).values()])
            refs = list(dict.fromkeys(rp["refs"]))
            extra = RC.people_named(p, " ".join([words, str(frame.get("light") or "")]), skip=refs)
            # a thing the plan left to the words (aiplan.to_plan, `left`) is not waited for: the plan's note said so
            extra += [t for t in RC.things_named(p, words, skip=refs) if t not in (rp.get("left") or [])]
            if len(refs) + len(extra) > RC.REFS_MAX:
                return None, (f"Its words name {RC._names([RC.name_in(p, i) for i in extra])}, and four pictures go into one picture. "
                              "Open it and choose who goes in (Location and characters).")
            if extra:  # the stored order is kept as it is; an added one goes in among its kind: the place, the people, the things
                order = {"place": 0, "person": 1, "object": 2}
                refs = sorted(refs + extra, key=lambda r: order.get((p["library"].get(r) or {}).get("kind"), 3))
            waiting = [RC.name_in(p, r) for r in refs if r not in p["library"] or LK.approved_sha(p, r) is None]
            if waiting:
                return None, "Waits for an approved picture of " + " and of ".join(waiting) + "."
            body = {"recipe": "refs", "refs": refs, "actions": dict(rp.get("actions") or {}), "change": rp.get("change") or ""}
            if frame:
                body["frame"] = dict(frame)
            if extra:
                body["added"] = list(extra)  # said on the run card and on Make all's list, before the press
            return body, ""
        if LK.approved_sha(p, it["base"]) is None:
            return None, f"Waits for an approved picture of {LK._name(p, it['base'])}."
        return {"recipe": "variant" if it["kind"] == "place" else "state"}, ""
    # whether there are words to design it from is the recipe's to say: a place's words can be the film's (Story, Look and places)
    return {"recipe": "design", "new_design": True}, ""


SIX_PANEL_NOTE = ("Make all makes the three-view sheet only. The character sheet with six panels (H3 reference) has its own press: "
                  "open the person or thing and press Character sheet, six panels.")


def note(rows):
    """The words Make all's list carries about the six-panel sheet: SIX_PANEL_NOTE when a three-view sheet is on the list
    (the one a reader could take for it), else none."""
    return SIX_PANEL_NOTE if any(str(r.get("id") or "").startswith(SHEET_ROW) for r in rows) else ""


SHEET_ROW = "sheet:"  # a sheet's row on the list: "sheet:" and its person's or thing's id (the sheet's own item may not be there yet)


def _sheet_row(root, name, runner, p, base, design):
    """The row for a person's or thing's three-view sheet, or None when it is not listed. `design`: the design row of the
    same item on this line, when there is one (the sheet is then drawn from the picture it makes)."""
    b = p["library"][base]
    if RC.sheet_group(p, b):  # a group: a sheet of one figure would make one person of it (its own press still works)
        return None
    sh = RC.sheet_of(p, base)
    if sh and sh["id"] in _out_now(root, name):
        return None
    if design is None:
        sha = LK.approved_sha(p, base)
        if not sha or RC.sheet_made_from(p, base, sha):  # no picture to draw it from yet, or a sheet drawn from it is there
            return None
        if LK.item_state(p, base)["state"] != "approved":  # its picture needs redoing: that comes first, and the sheet after it
            return None
    row = {"id": SHEET_ROW + base, "name": f"{LK._name(p, base)}'s three-view sheet", "kind": b["kind"], "ready": False, "why": "", "recipe": "turnaround",
           "label": RUNS.SHEET_LABEL, "engine": "", "minutes": None, "body": {"recipe": "turnaround", "sheet_of": base, "after": design["id"] if design else None},
           "notes": 0, "note_texts": [], "added": []}
    card = RUNS.sheet_card(root, name, runner, base, use="pending" if design else None, p=p)
    pl = card.get("plan") or {}
    # the notes are what is to be looked at in the words; what a sheet is for (pl["about"]) is not one of them
    row.update(engine=(card.get("engine") or {}).get("label", ""), minutes=card.get("minutes"), notes=len(pl.get("warnings") or []), note_texts=list((pl.get("warnings") or [])[:3]))
    if design is not None and not design["ready"]:
        row["why"] = f"Made from the picture of {LK._name(p, base)} this line makes first, which cannot be made yet."
    elif card.get("blocked"):
        why = str(card["blocked"]).strip()
        row["why"] = why[:1].upper() + why[1:] + ("" if why.endswith(".") else ".")
    else:
        row["ready"] = True
    return row


def _out_now(root, name):
    return {(r.get("target") or {}).get("id") for r in RL.read(root, name) if r.get("status") in ("queued", "running") and (r.get("target") or {}).get("kind") == "library"}


def listing(root, name, runner):
    """Every Library item with no picture at all, in the order to make them, and whether it can be made now; with the
    film setting for three-view sheets on, each person's and thing's sheet right after its design (_sheet_row).
    Reads only: this is the list the press confirms."""
    p = PR.load(root, name)
    out_now = _out_now(root, name)
    sheets = LK.sheets_on(p)
    rows = []
    for iid in LK._library_order(p):
        it = p["library"][iid]
        if sheets and it.get("turnaround") and it.get("base"):
            continue  # a sheet's own item: its row is "sheet:" and its base, right after the base
        if sheets and it["kind"] in RC.SHEET_KINDS and not it.get("base") and (it.get("versions") or iid in out_now):
            row = _sheet_row(root, name, runner, p, iid, None)  # its design is not on this line: drawn from its approved picture
            if row:
                rows.append(row)
        if it["kind"] == "voice" or it.get("versions") or iid in out_now:
            continue
        body, why = entry_for(p, iid)
        row = {"id": iid, "name": LK._name(p, iid), "kind": it["kind"], "ready": False, "why": why, "recipe": "", "label": "", "engine": "", "minutes": None}
        if body:
            try:
                d = RUNS.dry_run(root, name, runner, iid, body["recipe"], change=body.get("change", ""), new_design=bool(body.get("new_design")), refs=body.get("refs"), actions=body.get("actions"),
                                 frame=body.get("frame"), added=body.get("added"))
                # what the press confirms is on the list before it: how many things there are to look at in each picture's
                # words (the first three in full), and whose picture was added because the words name them
                row.update(recipe=body["recipe"], label=d["plan"]["label"].split(":")[0], engine=(d["engine"] or {}).get("label", ""), minutes=d["minutes"],
                           ready=not d["blocked"], why=d["blocked"], body=body, notes=len(d["plan"]["warnings"]), note_texts=list(d["plan"]["warnings"][:3]),
                           added=[{"id": i, "name": RC.name_in(p, i)} for i in body.get("added") or []])
            except (ValueError, KeyError) as e:
                why = str(e).strip()
                row["why"] = why[:1].upper() + why[1:] + ("" if why.endswith(".") else ".")
        rows.append(row)
        if sheets and it["kind"] in RC.SHEET_KINDS and not it.get("base"):
            sr = _sheet_row(root, name, runner, p, iid, row)  # right after its design, drawn from the picture the design makes
            if sr:
                rows.append(sr)
    return rows


class MakeAll:
    """One line per project. The line lives in this server: it goes on when the page is closed, and ends with the server."""

    def __init__(self, every=2.0):
        self.lines, self.every = {}, every

    def status(self, name):
        st = self.lines.get(name)
        return dict({k: st[k] for k in ("status", "i", "error", "stopping")}, items=[dict(i) for i in st["items"]]) if st else None

    def stop(self, name):
        st = self.lines.get(name)
        if st and st["status"] == "running":
            st["stop"] = st["stopping"] = True
        return self.status(name)

    async def start(self, root, name, runner, body):
        if body.get("confirm") != runner.confirm:
            raise PermissionError(f"this was not confirmed: the request must carry {runner.confirm}")
        cur = self.lines.get(name)
        if cur and cur["status"] == "running":
            raise ValueError("Make all is already running for this project.")
        ids = body.get("ids")
        if not isinstance(ids, list) or not ids:
            # the press confirms the pictures the dialog listed, and only those: a request that names none starts none
            raise ValueError("Make all needs the list of pictures it was pressed for. Open Make all again and press it there.")
        rows = [r for r in listing(root, name, runner) if r["ready"] and r["id"] in ids]
        chosen = {r["id"] for r in rows}
        # a sheet drawn from a design on this line goes only with that design: without it there is no picture to draw it from
        rows = [r for r in rows if not (r["body"].get("after") and r["body"]["after"] not in chosen)]
        if "rev" in body:
            if PR.load(root, name)["rev"] != body["rev"] or [r["id"] for r in rows] != ids:
                raise ValueError("The Library changed. Reopen the batch and check the selected pictures.")
        if not rows:
            raise ValueError("No picture can be made right now. Each one that is waiting says what it waits for.")
        st = {"status": "running", "items": [{"id": r["id"], "name": r["name"], "label": r["label"], "state": "waiting"} for r in rows], "i": 0, "error": "",
              "stop": False, "stopping": False, "confirm": runner.confirm}
        self.lines[name] = st
        st["task"] = asyncio.get_running_loop().create_task(self._run(root, name, runner, rows, st))
        return self.status(name)

    async def _run(self, root, name, runner, rows, st):
        loop = asyncio.get_running_loop()
        made = {}  # the version each design on this line made: its sheet is drawn from it
        try:
            for i, row in enumerate(rows):
                item = st["items"][i]
                if st["stop"]:
                    st["status"] = "stopped"
                    return
                st["i"], item["state"] = i, "making"
                body = row["body"]
                if body.get("recipe") == "turnaround" and body.get("sheet_of"):
                    # the sheet's entry is added to the folder, and it is drawn from the design just made (a draft), or the approved picture
                    use = made.get(body["after"]) if body.get("after") else None
                    if body.get("after") and use is None:
                        raise ValueError("the picture this sheet is drawn from did not arrive.")
                    run = await RUNS.sheet(root, name, runner, {"id": body["sheet_of"], "use": use, "confirm": st["confirm"]})
                else:
                    run = await RUNS.start(root, name, runner, dict(body, id=row["id"], confirm=st["confirm"]))  # no seed: each picture gets a new one, as a single press does (runs.seed_for)
                rec = None
                # The wait ends by itself: sync marks a run failed when the engine fails it, when ComfyUI has lost it, or when
                # its picture cannot be brought in. A save that collides with a press is not a failure: the next look brings it in.
                while rec is None:
                    await asyncio.sleep(self.every)
                    out = await loop.run_in_executor(None, RUNS.sync, root, name, runner)
                    rec = next((x for x in out["runs"] if x["id"] == run["id"] and x.get("status") not in ("queued", "running")), None)
                if rec.get("status") != "done" or not rec.get("result"):
                    item["state"] = "failed"
                    st.update(status="failed", error=f"{row['name']}: {rec.get('error') or rec.get('note') or 'the run gave no picture.'} Nothing was tried again, and the pictures after it were not started.")
                    return
                item["state"] = "made"
                made[row["id"]] = rec["result"].get("n")
            st["status"] = "done"
        except Exception as e:  # the line stops where it is and says why; nothing is tried again
            st["items"][st["i"]]["state"] = "failed"
            st.update(status="failed", error=f"{st['items'][st['i']]['name']}: {e} The pictures after it were not started.")
