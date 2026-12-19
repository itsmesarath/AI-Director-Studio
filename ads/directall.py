"""Direct every shot with the selected writer, keeping results as drafts.

One request a shot, in film order: the shot's words (what happens, how it looks and the camera of each cut, and the
sound), written by Edit the shot's own Direct the shot pass (shotwords.refine, step "direct"), for the film's look, with
the director skill and the shot digest D2 as the unchanging part. The still is built from the same fields, so it is not
asked for apart. The app still writes the cut times, the spoken lines, the speaker ids and the alignment line itself.
What comes back is kept as a draft of words for the shot (worddrafts): nothing is accepted, saved into the shot or run.
The words wait in the shot's Edit the shot until the owner puts them in the boxes and saves.

It starts on one press of a button that showed the cost. One line per project (a second press while one runs is
refused), one request at a time. Nothing is tried twice. Nothing here starts a run.

The card shows two figures: what the line will cost about (`cost`), and the most it can cost (`at_most`: every request
writing as much as it is allowed to). The line is started with that second figure as its `limit` and stops, with the
reason, when what it has spent reaches it. Every request names the model the card showed (`expect`): when Settings is
moved to another model while the line works, the next request is not sent and the line stops there.

A shot is done, and a second press sends nothing for it, when a draft was written for its build as it is now, or when
words put in from a draft and saved made that build, set aside or not (worddrafts.done). Words put in and saved stay
done through the owner's own later saves of the shot (worddrafts.carry), and words from Direct the shot in Edit the shot,
saved, count as directed (worddrafts.directed). A shot whose words the owner chose another way (a prompt accepted in
force, your wording written by hand, wording typed on its last run for this build) is left alone too. Direct it again (`redo`, or Direct the shot in Edit the shot)
asks again, on its own price. The card names every shot it would send, and those directed before for an earlier
version of the shot (a new plan, or a change made in the Library or the film's look), so a second charge is never
hidden in a number.
The press sends the shots its card named, for the builds the card counted, or nothing: a film changed between the card
and the press (another tab, the look, a shot directed in Edit the shot) is refused with "Open the cost card again"
(CardChanged; the joint review of section 25, R2).

What stops the line and what does not:
- An explicit credit refusal can switch the writer to local for this and all later shots.
- Other provider failures stop the line.
- A request went out and its answer cannot be read at all: the line stops there, and counts it as one request with no
  known price (it is in the spend log with no cost).
- One of the project's files cannot be read (another program has it open): the line stops there, in plain words, and
  nothing is sent for that shot.
- One shot's answer was charged and cannot be used (declined, cut off, not in the form asked for): it is kept as a
  draft marked unusable, with the reason and what it cost (a paid answer is never thrown away), and the line goes on to
  the next. Two charged answers in a row that the provider declined or cut short stop the line, so a film the model
  will not write does not cost a request a shot.
- A shot that cannot be sent at all (no words to direct yet, say) is noted and the line goes on. Nothing was sent for it.
- A shot that was changed after the press (edited, or the film planned again): its words are not the ones the cost card
  counted, so nothing is sent for it; it is noted and the line goes on. One changed while its words were being written
  keeps the answer as a draft written for an earlier version.
"""
import json
import threading

from . import craft as CR
from . import cut as CUT
from . import compile as CP
from . import project as PR
from . import prompter as PM
from . import providers as PV
from . import runs as RUNS
from . import shotruns as SR
from . import shotwords as SW
from . import worddrafts as WD

OUT_TOKENS, BRIEF_TOKENS = 2500, 3000  # for the cost card: what one request brings back (with the model's thinking); BRIEF_TOKENS when a shot's request cannot be built to count it
STOP_AFTER = 2  # charged answers in a row that the provider declined or cut short: the line stops
# a directed answer for a shot that was changed while it was being written (Phase 1 review): kept, never thrown away, and not used
STALE_KEPT = ("The shot was changed while its words were being directed. The answer is kept with the shot as words written for an earlier version, "
              "and nothing is used. Direct the shot again, in Edit the shot, to write words for the shot as it is now.")
SAVE_TRIES = 3  # times a draft is written to the project when another save lands in the same moment (a local write, never a request)
# nothing to send (page review N5): a shot is left alone for any of these reasons, so all are said
# the press on a card whose shots are no longer the ones the line would send (the joint review of section 25, R2)
CARD_CHANGED = ("The shots Direct every shot would send now are not the ones its cost card named{what}. Open the cost card again, look at the price "
                "and press there. Nothing was sent.")
NOTHING_LEFT = "Nothing to direct now: every shot that can be directed already has its words, waiting in Edit the shot, put in, or chosen by you."
CHANGED_SHOT = "this shot was changed after Direct every shot was pressed, so nothing was sent for it. Press Direct every shot again."
READ = WD.READ  # what a draft says the model read besides the shot (label)


class CardChanged(ValueError):
    """A press on Direct every shot whose cost card named other shots, or the same shots for another build: nothing is sent."""


def work_of(work):
    """A work list as a card keeps it: [[shot id, the SHA-256 of its build]], in film order."""
    return [[w["shot"], PM._sha(w["built"])] for w in work]


def _card_changed(card_work, work):
    """Why the shots the line would send now are not the card's -> the words for CARD_CHANGED's {what}."""
    was = {s: h for s, h in card_work}
    now = {s: h for s, h in work_of(work)}
    more = [s for s in now if s not in was]
    gone = [s for s in was if s not in now]
    moved = [s for s in now if s in was and now[s] != was[s]]
    # a shot the line would no longer send has its words now (or is gone): said as what happened (the page review, 3)
    said = ([f"; {', '.join(more)} would be sent too" if more else ""]
            + [f"; {', '.join(gone)} no longer {'needs' if len(gone) == 1 else 'need'} directing" if gone else ""]
            + [f"; {', '.join(moved)} changed since the card" if moved else ""])
    return "".join(said)


def built_now(root, name, runner, p, kind, sid):
    """The prompt the Studio builds for this still or clip as the project stands -> text, or None when it cannot be
    built (a still whose Library pictures are not approved yet, a shot that is gone)."""
    try:
        if kind == "still":
            return SR.still_dry_run(root, name, runner, sid)["plan"]["prompt"]
        return CP.clip_prompt(p, sid, carry=CUT.carry_plan(p, sid))["text"]
    except (ValueError, KeyError):
        return None


def _no_words(p, sid):
    """Whether the shot has no words Direct the shot could write (every cut empty, or placing a spoken line): shotwords
    refuses those before anything is sent, so the card does not count them."""
    try:
        return all(c["keep"] for c in SW.present(p, sid)["cuts"])
    except (KeyError, TypeError):
        return True


def _chosen(root, name, p, sid, built):
    """Words the owner chose another way are in force for the clip: a prompt accepted for this build (your wording
    written by hand, or one kept from before step 6), or wording typed on the clip's last run for this build
    (shotruns.in_force's "typed"; the joint review of section 25: it was directed and charged again)."""
    acc = PM.accepted(p, "clip", sid, built=built)
    if acc and not acc.get("stale"):
        return True
    typed = SR._typed(root, name, p, "clip", sid, built)
    return bool(typed and typed["current"])


def todo(root, name, runner, redo=False):
    """-> (the shots to direct [{shot, built}], the shots with no words to direct yet). One request a shot: the still is
    built from the same fields. A shot is left alone, unless `redo` (Direct it again), when it is done for its build now
    (worddrafts.done: a draft written for it, or a draft's words saved into it, set aside or not) or when words the owner
    chose are in force for its clip."""
    p = PR.load(root, name)
    work, empty = [], []
    for sid in PR.film_order(p):
        built = built_now(root, name, runner, p, "clip", sid)
        if built is None:
            continue
        if not redo and (WD.done(p, sid, PM._sha(built)) or _chosen(root, name, p, sid, built)):
            continue
        if _no_words(p, sid):
            empty.append(sid)
            continue
        work.append({"shot": sid, "built": built})
    return work, empty


def _brief(cloud, p, sid, lib, skill=""):
    """The tokens one shot's request sends besides the skill, counted from the request itself (as Edit the shot's price
    line for Direct the shot counts it), or BRIEF_TOKENS when it cannot be built here. With the skill sent, the request
    leaves out D3, the local AI's digest (shotwords.refine), so the card does not count it (the safety review, N4)."""
    try:
        system, user, schema = SW.request(p, sid, SW.present(p, sid), "", "", step="direct", lib=lib, local=not CR.direct_skill(skill))
        return (cloud.card(system, user, OUT_TOKENS, schema) or {}).get("tokens_in") or BRIEF_TOKENS
    except (KeyError, ValueError, TypeError):
        return BRIEF_TOKENS


def card(root, name, runner, cloud, skill, redo=False, lib=None):
    """The cost card: how many shots (one request each), which model, the tokens (about) and the price, and the look
    every shot is directed for (the film's: prompter.film_look; `lib` names it). The unchanging part of each request is
    the director skill with the shot digest D2 (craft.direct_skill), counted in `book` and so in the spending stop.
    Reads only."""
    act = cloud.active()
    if not act:
        raise PV.ProviderError("No cloud AI is chosen. Choose one in Settings: directing every shot is written by a cloud model.")
    work, empty = todo(root, name, runner, redo)
    p = PR.load(root, name)
    n, book = len(work), PV.tokens_about(CR.direct_skill(skill))
    briefs = sum(_brief(cloud, p, w["shot"], lib, skill) for w in work)
    use = {"in": n * book + briefs, "out": n * OUT_TOKENS, "cache_write": book if n else 0, "cache_read": max(0, n - 1) * book}
    # the most the line can cost: every request writing as much as one request may (the model's thinking counts), and
    # sending half as much again as the card counts. The line is started with this as its limit.
    top = {"in": int(use["in"] * 1.5), "out": n * PV.ANSWER_TOKENS, "cache_write": use["cache_write"], "cache_read": use["cache_read"]}
    # the shots, by name, and those directed before (their drafts were written for an earlier version of the shot)
    names = [w["shot"] for w in work]
    again = [s for s in names if any(d.get("words") for d in WD.of(p, s))]
    return {"shots": n, "prompts": n, "names": names, "again": again, "no_words": empty, "waiting": [], "work": work_of(work),
            "model": act["name"], "ai": act["model"], "provider_name": act["provider_name"], "maker": act["maker"], "price": act["price"], "tokens_in": use["in"], "tokens_out": use["out"],
            "cost": PV.cost(act["provider"], act["price"], use), "at_most": PV.cost(act["provider"], act["price"], top), "tokens_out_at_most": top["out"], "skill": bool(skill),
            "look": PM.film_look(p, lib)}


def _plain(x):
    """An answer as it came, in a form the project file can hold."""
    try:
        return json.loads(json.dumps(x, default=str))
    except (TypeError, ValueError):
        return str(x)


class DirectAll:
    """One line per project, in a thread of this server (a request can take a minute)."""

    def __init__(self):
        self.jobs = {}
        self._lock = threading.Lock()  # held while a line is looked for, counted and started, so two presses cannot both start one

    def status(self, name):
        j = self.jobs.get(name)
        return dict({k: j[k] for k in ("status", "total", "done", "current", "error", "cost", "unknown", "stopping", "model", "limit", "why")}, skipped=list(j["skipped"]), waiting=list(j["waiting"]),
                    warnings=list(j["warnings"]), fallback_at=j.get("fallback_at")) if j else None

    def stop(self, name):
        j = self.jobs.get(name)
        if j and j["status"] == "running":
            j["stop"] = j["stopping"] = True
        return self.status(name)

    def start(self, root, name, runner, cloud, lib_fn, skill, redo=False, wait=False, limit=None, expect=None, card_work=None):
        """`limit`: US dollars; the line stops when what it has spent reaches it (the card's at_most). `expect`: the
        (provider, model) the cost card showed; a request is not sent to any other. `card_work`: the shots the cost card
        named, each with its build ([[shot, sha]], card()'s `work`); when the line would send any other list, nothing is
        sent (CardChanged), so a press never pays for a shot its card did not show."""
        act = cloud.active()
        if not act:
            raise PV.ProviderError("No cloud AI is chosen. Choose one in Settings.")
        if expect and tuple(expect) != PV.Cloud.shown(act):
            raise PV.ProviderError(PV.CHANGED + " Nothing was sent.")
        if limit is not None:
            try:
                limit = float(limit)
            except (TypeError, ValueError):
                raise ValueError("The spending limit has to be a number of US dollars.") from None
            if not limit > 0:
                raise ValueError("The spending limit has to be more than 0.")
        # the look for a running line, the count of the work and the start are one step: a second press that arrives
        # meanwhile waits here, then finds the line running and is refused. No request is sent twice.
        with self._lock:
            cur = self.jobs.get(name)
            if cur and cur["status"] == "running":
                raise ValueError("The shots of this project are already being directed.")
            work, empty = todo(root, name, runner, redo)
            if card_work is not None and work_of(work) != [list(x) for x in card_work]:
                raise CardChanged(CARD_CHANGED.format(what=_card_changed(card_work, work)))
            if not work:
                raise ValueError(NOTHING_LEFT
                                 + (f" {len(empty)} shot{'' if len(empty) == 1 else 's'} {'has' if len(empty) == 1 else 'have'} no words to direct yet." if empty else ""))
            j = {"status": "running", "total": len(work), "done": 0, "current": "", "skipped": [], "error": "", "cost": 0.0, "unknown": 0, "stop": False, "stopping": False,
                 "waiting": empty, "model": act["name"], "warnings": [], "limit": limit, "why": ""}
            self.jobs[name] = j
            t = threading.Thread(target=self._run, args=(root, name, cloud, lib_fn, skill, work, j, expect or PV.Cloud.shown(act), runner), daemon=True)
            t.start()
        if wait:
            t.join()
        return self.status(name)

    @staticmethod
    def _add(j, cost, charged=True):
        """Add one request's cost to the line's total; a request with no known price is counted as unknown."""
        if not charged:
            return
        if cost is None:
            j["unknown"] += 1
        else:
            j["cost"] = round(j["cost"] + cost, 4)

    @staticmethod
    def _draft(j, w, skill, cost, r=None, why="", answer=None):
        """One draft of words (worddrafts), from the answer `r` of shotwords.refine, or, for a paid answer that cannot be
        used, the reason and the answer as it came."""
        d = WD.add({}, w["shot"], {"ai": j.get("model") or "", "cost": cost, "built_sha": PM._sha(w["built"]), "by": "direct every shot",
                                   "read": [x for x, on in zip(READ, (bool(skill), bool(skill) and bool(CR.digest("shot")))) if on]})
        if r is not None:
            d["connections"] = r.get("connections", [])
            d.update(words=r["words"], before=r["before"], warnings=list(r.get("warnings") or []), check=r.get("check") or [], kept=r.get("kept") or [], look=r.get("style") or "")
        else:
            d.update(words=None, state="unusable", why=str(why), answer=_plain(answer) if answer is not None else None)
        return d

    @staticmethod
    def _keep(root, name, shot_id, draft):
        """Keep a draft in the project (never in the shot: a new plan replaces the shots, and the Bin moves them). When
        another save lands in the same moment (project.Conflict), the project is loaded again and the same draft is
        written once more: a local write, never a second request. -> True when it was written for the shot as it is now."""
        def put(p):
            WD.add(p, shot_id, draft)
            return WD.build_sha(p, shot_id) == draft["built_sha"]
        for attempt in range(SAVE_TRIES):
            try:
                return RUNS.change(root, name, put)
            except (PR.Conflict, PermissionError):  # saved elsewhere at that moment, or Windows held the file
                if attempt == SAVE_TRIES - 1:
                    raise

    def _keep_unusable(self, root, name, j, w, skill, cost, why, answer):
        """A paid answer that cannot be used is kept as a draft with its reason. -> what to add to the line's note."""
        try:
            self._keep(root, name, w["shot"], self._draft(j, w, skill, cost, why=why, answer=answer))
            return " The answer is kept with the shot, with the reason."
        except Exception:  # noqa: BLE001 - the note says it; the line goes on as it would have
            return " The answer could not be written into the project."

    def _run(self, root, name, cloud, lib_fn, skill, work, j, expect=None, runner=None):
        declined = 0  # charged answers in a row that the provider declined or cut short
        for n, w in enumerate(work):
            if j["stop"]:
                j["status"] = "stopped"
                return
            if j["limit"] is not None and j["cost"] >= j["limit"]:  # the spending stop: no request is sent past what the card allowed
                left = len(work) - n
                j.update(status="stopped", current="", why=f"The line has spent about ${j['cost']:.2f}, which is the most its cost card allowed (${j['limit']:.2f}), so it stopped with "
                                                           f"{left} shot{'' if left == 1 else 's'} not sent. Press Direct every shot again to go on: a new cost card comes first.")
                return
            sid = w["shot"]
            j["current"] = sid
            row, got = {}, {}  # this request's line in the spend log, once it has one; the answer as it came

            # the spend log names the pass and the shot (plan section 25, steps 3 and 6)
            def chat(system, user, schema, what=f"direct every shot ({sid})", row=row, got=got):
                was = cloud.last
                try:
                    out = cloud.ask(what, system, user, schema, expect=expect)  # one paid request, to the model the card showed; nothing here sends it again
                except PV.ProviderError:
                    raise
                except Exception as e:
                    if cloud.last is was:  # it failed before anything went out
                        raise
                    # it went out and its answer could not be read: Cloud.ask has put it in the spend log with no cost.
                    # Said as that, so the line counts it and stops, as it does for any request that may have been charged.
                    raise PV.ProviderError("The AI's answer could not be read, so it was not kept. The request went out and may have been charged: "
                                           "it is in the spend log with no cost. Nothing more was sent.", sent=True) from e
                row.update(cloud.last or {})
                if row.get("provider") == "local":
                    j["model"] = row["model"]
                    if row.get("fallback"):
                        j.setdefault("fallback_at", sid)
                got["answer"] = out
                return out

            def skip(why):
                j["skipped"].append({"shot": sid, "why": str(why)})

            try:
                p = PR.load(root, name)
                # the press and its cost card were for the shots as they stood: a shot edited since, or a film planned
                # again, is not sent (its answer would be words for a shot the Studio no longer builds)
                if runner is not None and built_now(root, name, runner, p, "clip", sid) != w["built"]:
                    skip(CHANGED_SHOT)
                    continue
                # Edit the shot's Direct the shot, for the film's look, with the director skill and the shot digest
                if getattr(cloud, "fallback", False):
                    skill = ""
                r = SW.refine(chat, p, sid, lib_fn(), "", None, step="direct", skill=skill, rich=bool(skill))
                if row.get("provider") == "local":
                    skill = ""
            except PM.Invalid as e:  # the answer came and does not hold the form: kept with the reason, and the line goes on
                self._add(j, row.get("cost"), charged=bool(row))
                kept = self._keep_unusable(root, name, j, w, "" if row.get("provider") == "local" else skill, row.get("cost"), e, got.get("answer")) if row else ""
                skip(f"{e}. {PV.Cloud.charged_words(row)}{kept}".strip() if row else e)
                declined = 0
                continue
            except PV.ProviderError as e:
                if not e.usage:  # the network, the key, the credit, a provider in trouble, or no answer at all: stop here. Nothing is tried again.
                    if e.sent:  # it went out and may have been charged: counted with the requests whose cost is not known
                        j["unknown"] += 1
                    j.update(status="failed", error=f"{j['current']}: {e}")
                    return
                # the provider answered and charged, and the answer cannot be used (declined, cut off, not in the form): kept with the reason, the line goes on
                self._add(j, e.cost)
                skip(f"{e}{self._keep_unusable(root, name, j, w, skill, e.cost, e, got.get('answer'))}")
                declined += 1
                if declined >= STOP_AFTER:
                    j.update(status="failed", error=f"{j['current']}: {declined} answers in a row were charged and could not be used, so the line stopped before spending more. The last one: {e}")
                    return
                continue
            except (ValueError, KeyError) as e:  # this shot cannot be sent (no words yet, or the shot is gone), or its answer cannot be put together
                self._add(j, row.get("cost"), charged=bool(row))  # nothing, when nothing was sent for it
                why = f"{e.args[0] if e.args else 'Something this shot needs'} is no longer in the project" if isinstance(e, KeyError) else str(e)
                skip(why + (self._keep_unusable(root, name, j, w, skill, row.get("cost"), why, got.get("answer")) if row else ""))
                continue
            except OSError:  # one of the project's files is held at the read (or the disk failed): the line stops, in plain words, with no path
                self._add(j, row.get("cost"), charged=bool(row))
                j.update(status="failed", error=f"{j['current']}: Windows would not let the Studio read one of the project's files (another program may have it open). "
                                                + (f"{PV.Cloud.charged_words(row)} Its answer was not kept." if row else "Nothing was sent for this shot.")
                                                + " Close whatever has the project folder open, then press Direct every shot again.")
                return
            except Exception as e:  # anything not foreseen: stop here. Nothing is tried again. A charged answer is counted and kept.
                self._add(j, row.get("cost"), charged=bool(row))
                kept = self._keep_unusable(root, name, j, w, skill, row.get("cost"), e, got.get("answer")) if row else ""
                j.update(status="failed", error=f"{j['current']}: {e}{kept}")
                return
            declined = 0
            self._add(j, row.get("cost"), charged=bool(row))
            try:
                if not self._keep(root, name, sid, self._draft(j, w, skill, row.get("cost"), r=r)):  # the shot was changed while it was being directed
                    skip(STALE_KEPT)
                    continue
                j["done"] += 1
                if r.get("warnings"):  # what the pass said about the words it wrote, so it is seen before they are put in
                    j["warnings"].append({"shot": sid, "warnings": list(r["warnings"])})
            except PR.Conflict as e:  # the project kept being saved elsewhere: the answer was paid for and could not be kept
                skip(f"The project was being saved elsewhere each time these words were written, so they were not kept. Direct the shot again in Edit the shot. ({e})")
            except PermissionError:  # the line stops: it does not go on paying for answers that cannot be kept. In plain words, with no path.
                j.update(status="failed", error=f"{j['current']}: Windows held the project's file each time these words were written, so they were not kept. The answer was paid for. "
                                                "Close whatever has the project folder open, then direct this shot in Edit the shot.")
                return
            except Exception as e:
                j.update(status="failed", error=f"{j['current']}: {e}")
                return
        j.update(status="done", current="")
