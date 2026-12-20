"""The /ads/api/* routes, written once and attached to either ComfyUI's server or the stand-alone dev server.

attach(routes, cfg) adds them. cfg: {"root": projects folder, "old_dir": the old app's projects folder,
"resolve": token -> file path}, and optionally "runner", "chat", "ai_status", "cloud", "styles_user", "styles_root",
"promptor_root", "skill_dir", "make_all_every" (seconds between Make all's looks at a run).

Three rules are kept here, on the server, whatever a page believes:
  - an engine run starts only with its confirm word (runs.py, shotruns.py, makeall.py refuse without it);
  - a paid request to a cloud AI goes out only for the cost that was shown. Refine names the AI the page showed (`ai`);
    Plan with AI and Direct every shot bring back the one-use token of the cost card they were pressed on (`card`).
    A request without it, or for another model than the card's, is refused with 409 and nothing is sent;
  - an error reaches the page as a plain sentence, never as a path on this disk or a line of Python. What nobody
    foresaw is written to the log with the route and the stack, never with the request's body.
"""
from aiohttp import web
from . import reference3d

import base64
import json
import logging
import os
import threading
import time
import traceback
import uuid

from . import aiplan as AP
from . import multi_director
from . import api as API
from . import blocking as BL
from . import filmset, set_depth, set_surfaces, blender_stage
from . import picsize as PS
from . import pin as PIN
from . import placeviews as PVW
from . import refsheet as RSH
from . import compile as CP
from . import colour as COL
from . import cut as CUT
from . import retakes as RT
from . import visual as VIS
from . import creative as CRE
from . import directall as DA
from . import makeall as MA
from . import production as PROD
from . import soundstudio as SOUND
from . import identity as IDENTITY
from . import craft as CR
from . import shotwords as SW
from . import keptwords as KW
from . import project as PR
from . import prompter as PM
from . import rainrun as RR
from . import promptor as PT
from . import providers as PV
from . import recipes as RC
from . import styles as STY
from . import runs as RUNS
from . import scoresheet as SS
from . import shotruns as SR
from . import visual_refs as VR
from . import local_ai as LA
from . import conversation
from . import sequence as SQ, still_review as REVIEW
from . import sizes as SZ
from . import story as ST
from . import takecheck as TC
from . import filmcheck as FC
from . import clipqueue as CQ
from . import trash as BIN
from . import upgrade as UP
from . import voices as VO
from . import worddrafts as WD

log = logging.getLogger("ai_director_studio")
SECRET_ROUTES = ("settings",)  # a request to these can carry a key: their errors are logged without the error's own words
# Phase 2, step 2: the routes that change what a shot's prompt is built from. Each asks before it would stop words the
# owner chose (a fresh accepted prompt, wording typed on the last run) from being used, in any shot: 409 with `drops`,
# nothing written, until the page sends use: "fields". Save the shot (shot/edit) asks in its own band. project/restore
# is not here: it runs only when project.json cannot be read, so there is nothing to read the words in force from.
GUARDED = ("shot/remove", "project/words", "story/apply", "shot/still_approve", "shot/clip_from", "project/open_prev", "project/sheets",
           "project/ref_rate", "project/ref_form", "shot/join", "library/text", "library/approve", "library/lock", "shot/blocking",
           "project/picture_size", "library/sizes_accept", "library/folder", "library/leave_folder", "library/follower", "shot/which",
           "story/apply_ai", "shot/insert", "shot/storyboard", "shot/uses", "shot/first", "bin/item", "bin/version", "bin/scene", "bin/shot", "bin/take",
           "bin/still", "bin/restore", "bin/put_back", "project/upgrade")
# A check builds every listed shot twice (before and after): those routes, and Save the shot, run off the event loop, so a
# long film does not hold up ComfyUI's own server. The Bin's already do (_calm). Each runs whole in one worker thread, so
# the project's lock (a threading.RLock) is taken and taken again in that one thread.
OFF_LOOP = frozenset(x for x in GUARDED if not x.startswith("bin/")) | {"shot/edit"}
# Plan section 25, step 5b: a shot's words are changed in one place, Edit the shot. The Prompter's Accept takes a shot's
# clip or still only as a prompt written by hand there (source "hand", Write the prompt by hand); a refined, directed or
# edited prompt from the drawer is refused for a shot. Direct every shot keeps its paid answer as a draft of the shot's
# words (step 6: directall._keep, worddrafts), never through this route and never accepted.
HAND_ONLY = ("A shot's words are changed in Edit the shot: its fields, or Write the prompt by hand. "
             "The Prompter keeps prompts for Library pictures only. Nothing was kept.")


class Missing(ValueError):
    """The request did not bring a field it needs."""


class _Counted(Exception):
    """Raised by the stand-in chat that catches a pass's request to count it (prompter/passes): nothing is sent."""


# Use the fields instead (plan section 25, step 5c): what the route refuses that the page never offers
ASIDE_WHICH = "Say which kept prompt to set aside (when it was accepted). Read Kept words again, then press again. Nothing was changed."
ASIDE_NOT_USED = ("H3 does not read this kept prompt now (it is out of date, written by hand, or other words are in force), "
                  "so there is nothing to set aside. Nothing was changed.")


class Stale(Exception):
    """The page pressed on something that is no longer so (another AI is chosen, the cost card was used). Status 409.
    `more` goes into the answer beside the sentence, so the page can show what is so now."""

    def __init__(self, text, **more):
        super().__init__(text)
        self.more = more


class Body(dict):
    """A request's JSON. A field that is not there is said by name, not as a Python error."""

    def __missing__(self, key):
        raise Missing(f"{key} is missing from the request.")


def _ok(data=None):
    d = {"ok": True}
    if data is not None:
        d.update(data if isinstance(data, dict) else {"data": data})
    return web.json_response(d)


def _plain(e):
    """An error as the page is told it -> (the sentence, the status, whether it is written to the log).
    The Studio's own errors keep their words. A missing shot or item is said as a sentence. A file error from the
    system never sends its path. Anything nobody foresaw is a 500 with its type only."""
    kind = type(e).__name__
    if isinstance(e, Missing):
        return str(e), 400, False
    if isinstance(e, (PR.Conflict, Stale)):
        return str(e), 409, False
    if isinstance(e, KeyError):
        a = e.args[0] if e.args else ""
        if isinstance(a, str) and len(a.split()) > 1:  # the Studio wrote a sentence ("no version 9")
            a = a.strip()
            return a[0].upper() + a[1:] + ("" if a.endswith(".") else "."), 404, False
        return (f"There is nothing called {a} in this film." if str(a).strip() else "Something this needs is not in the film."), 404, False
    if isinstance(e, OSError):
        own = e.errno is None and not getattr(e, "winerror", None)  # raised by the Studio with its own words, not by the system
        if own:
            return str(e), (403 if isinstance(e, PermissionError) else 404 if isinstance(e, FileNotFoundError) else 409 if isinstance(e, FileExistsError) else 400), False
        if isinstance(e, PermissionError):
            return "Windows would not let the Studio read or write one of its files just now (another program may have it open). Nothing was changed. Try again.", 500, True
        if isinstance(e, FileNotFoundError):
            return "A file this needs is not there any more. The details are in ComfyUI's console.", 404, True
        return f"A file could not be read or written ({kind}). The details are in ComfyUI's console.", 500, True
    if isinstance(e, (ValueError, RuntimeError)) and not isinstance(e, (UnicodeError, json.JSONDecodeError, RecursionError, NotImplementedError)):
        return str(e), 400, False
    return f"Something went wrong inside the Studio ({kind}). The details are in ComfyUI's console.", 500, True


def _status(e):
    return _plain(e)[1]


def _err(e, status=None, route=""):
    """The answer for an error. Logged when nobody foresaw it: the route, the error's type and the stack. The request's
    body is never logged, and for a route that can carry a key not even the error's own words are."""
    text, st, noisy = _plain(e)
    if noisy:
        secret = any(route == r or route.startswith(r + "/") for r in SECRET_ROUTES)
        said = "" if secret else ": " + PV._KEYISH.sub("[a key]", " ".join(str(e).split()))[:300]
        log.error("AI Director Studio: %s: %s%s\n%s", route or "a route", type(e).__name__, said, "".join(traceback.format_tb(e.__traceback__)))
    return web.json_response(dict({"ok": False, "error": text}, **(e.more if isinstance(e, Stale) else {})), status=status or st)


class Cards:
    """The cost cards this server has shown for paid work that is started from a card (Plan with AI, Direct every shot).
    Each card has a token; the press brings it back, and it is good for one request: for that project, for the model
    whose price the card showed, and (a plan) for the script it counted. The newest card of a kind for a project is the
    only one that stands. Kept in memory: after a restart the card is asked for again, which costs nothing."""
    KEEP_S = 3600
    WORK = {"creative": "Creative Director", "plan": "Plan with AI", "direct": "Direct every shot"}

    def __init__(self, clock=time.time):
        self._cards, self._lock, self.clock = {}, threading.Lock(), clock

    def show(self, kind, name, act, what="", **more):
        token = uuid.uuid4().hex[:16]
        with self._lock:
            now = self.clock()
            for t in [t for t, c in self._cards.items() if now - c["at"] > self.KEEP_S or (c["kind"], c["name"]) == (kind, name)]:
                del self._cards[t]
            self._cards[token] = dict(more, kind=kind, name=name, model=PV.Cloud.shown(act), what=what, at=now)
        return token

    def look(self, token, kind, name, act, what="", use=False):
        """The card a press came from, or Stale (409) with the reason. Nothing is sent when it is refused."""
        with self._lock:
            c = self._cards.get(str(token or ""))
            if not c or (c["kind"], c["name"]) != (kind, name) or self.clock() - c["at"] > self.KEEP_S:
                if kind == "creative":
                    raise Stale("Review the Creative Director request again. This confirmation is missing, expired or already used.")
                raise Stale(f"{self.WORK[kind]} is a paid request and starts from its cost card. Open the cost card again, look at the price and press there. Nothing was sent.")
            if c["model"] != PV.Cloud.shown(act):
                raise Stale(PV.CHANGED + " Nothing was sent.")
            if c["what"] != what:
                raise Stale("What was asked for has changed since the price was shown. Open the cost card again, look at the price and press there. Nothing was sent.")
            if use:
                del self._cards[str(token)]
            return c

    def use(self, token, kind, name, act, what=""):
        """The same look, and the card is used up: one card, one request."""
        return self.look(token, kind, name, act, what, use=True)


class NoRunner:
    """Stands in when no engine is connected: the pages work, and making a picture says why it cannot."""
    confirm = "GENERATE"

    def engines(self):
        return []

    async def start(self, name, job, images):
        raise RuntimeError("no picture engine is connected")

    def clip_status(self, prompt_id):
        return "pending", [], None, None

    def status(self, prompt_id):
        return "pending", [], None


def attach(routes, cfg):
    root, old_dir, resolve = cfg["root"], cfg["old_dir"], cfg["resolve"]
    runner = cfg.get("runner") or NoRunner()
    def reviewer():
        return LA.preferences(cfg["cloud"])["model"] if cfg.get("local_infer") and cfg.get("cloud") else PM.MODEL
    from .automatic_review import Automatic
    still_vision = cfg.get("visual_chat")
    if still_vision and cfg.get("local_infer"):
        def still_vision(system, user, schema, images):
            return cfg["local_infer"](system,user,schema,creative=True,images=images,ranking=True)
    automatic = Automatic(root,runner,still_vision,reviewer)
    from . import cinematic_render
    cinematic=cinematic_render.Service(root,runner,still_vision)
    runner.still_reviews = automatic
    from .quality_loop import QualityLoop
    quality_loop = QualityLoop(root,runner,automatic)
    production = PROD.Production(root, runner, cfg.get("visual_chat"), every=float(cfg.get("make_all_every") or 2), reviewer=reviewer)
    if cfg.get("local_infer") and cfg.get("visual_chat"):
        production.ranking_visual=lambda s,u,schema,images:cfg["local_infer"](
            s,u,schema,creative=True,images=images,ranking=True)

    async def _background(fn, *args):
        import asyncio
        return await asyncio.get_running_loop().run_in_executor(None, fn, *args)

    async def _started(coro):
        return {"run": await coro}

    def post(path, fn):
        """A POST route whose body is JSON; fn(body) may be a coroutine."""
        async def handler(request):
            try:
                if path.startswith("settings/setup/"):
                    from urllib.parse import urlsplit
                    origin=request.headers.get("Origin")
                    if (request.remote not in ("127.0.0.1","::1") or request.content_type!="application/json" or
                            urlsplit("//"+request.host).hostname not in ("127.0.0.1","localhost","::1") or
                            (origin and origin!=request.scheme+"://"+request.host)):
                        raise PermissionError("Use Model Center on this computer.")
                try:
                    b = await request.json()
                except Exception:
                    raise ValueError("The request could not be read: it has to be JSON.") from None
                if not isinstance(b, dict):
                    raise ValueError("The request has to be a JSON object.")
                if path!="director/cinematic" and (path.endswith("_run") or path in ("cut/export","library/run","library/make_all","production/start","clips/start")) and cinematic.busy():
                    raise ValueError("Wait for the cinematic render to finish or stop it after the current step.")
                if path!="director/blender_run" and (path.endswith("_run") or path in ("cut/export", "library/run", "library/make_all","production/start")) and blender_stage.busy(b.get("name")):
                    raise ValueError("Wait for the Blender shot to finish.")
                if (path.endswith("_run") or path in ("cut/export", "library/run", "library/make_all")) and (quality_loop.busy(b.get("name")) or marked_loop.busy(b.get("name"))):
                    raise ValueError("Wait for the visual quality loop or stop it before rendering.")
                if (path.endswith("_run") or path in ("cut/export", "library/run", "library/make_all")) and characters.busy(b.get("name")):
                    raise ValueError("Wait for the character views to finish.")
                if (path.endswith("_run") or path in ("cut/export", "library/run", "library/make_all")) and development.busy(b.get("name")):
                    raise ValueError("Wait for visual development to finish.")
                if (path.endswith("_run") or path in ("cut/export", "library/run", "library/make_all")) and production.busy(b.get("name")):
                    raise ValueError("Pause production before starting another render.")
                out = await _background(fn, Body(b)) if path in OFF_LOOP else fn(Body(b))
                if hasattr(out, "__await__"):
                    out = await out
                if path == "previz" and b.get("rehearsal") and not request.keep_alive:
                    # A single large write on a closing Windows socket can lose the tail
                    # of the storyboard. Give the transport a chance to drain as we go.
                    payload = _ok(out).body
                    response = web.StreamResponse(headers={"Content-Type": "application/json; charset=utf-8"})
                    response.content_length = len(payload)
                    await response.prepare(request)
                    import asyncio
                    for start in range(0, len(payload), 32768):
                        await response.write(payload[start:start+32768])
                        await asyncio.sleep(0)
                    await response.write_eof()
                    return response
                return _ok(out)
            except Exception as e:
                return _err(e, route=path)
        handler.__name__ = "ads_" + path.strip("/").replace("/", "_")
        routes.post("/ads/api/" + path)(handler)

    def get(path, fn):
        """A GET route that only reads; fn(query) may be a coroutine."""
        async def handler(request):
            try:
                out = fn(request.query)
                if hasattr(out, "__await__"):
                    out = await out
                return _ok(out)
            except Exception as e:
                return _err(e, route=path)
        handler.__name__ = "ads_get_" + path.strip("/").replace("/", "_")
        routes.get("/ads/api/" + path)(handler)

    def _asking(go):
        """A guarded change: SR.NeedsChoice becomes 409 with `drops` (each naming its shot) for the page's band."""
        try:
            return go()
        except SR.NeedsChoice as e:
            raise Stale(str(e), drops=e.drops) from None

    def _guarded(b, fn, then=None):
        """Load, change, save (as RUNS.change), asking first: nothing is written while the change would stop words the
        owner chose from being used, until the page sends use: "fields" (SR.guard)."""
        return _asking(lambda: SR.guard(root, b["name"], runner, fn, use=b.get("use") or None, then=then, seen=b.get("seen")))

    def _replan(b, fn):
        """Save a new plan: not while a still or a clip is being made (it would arrive for a shot that is gone, or land on
        another shot that was given its number). The look and the save are one step under the project's lock."""
        with PR.locked(root, b["name"]):
            RUNS.not_while_making(root, b["name"])
            return _guarded(b, fn)

    def _edit_shot(b):
        """Save the shot. When the change would stop words the owner chose from being used (a fresh accepted prompt, the
        last run's typed wording), nothing is saved: 409, with `drops` for the dialog's band, until the page sends
        use: "fields" (the owner pressed Save, and use the words from the fields)."""
        try:
            return {"shot": SR.save_shot(root, b["name"], runner, b["id"], b.get("fields") or {}, use=b.get("use") or None, seen=b.get("seen"), draft=b.get("draft") or None,
                                   directed=b.get("directed") if isinstance(b.get("directed"), dict) else None)}
        except SR.NeedsChoice as e:
            raise Stale(str(e), drops=e.drops) from None
        except SR.Labelled as e:  # an H3 label in a field: 409 with the fields, so the page can point to Tidy the fields
            raise Stale(str(e), labels=[w for w, _ in e.labels]) from None

    post("shot/edit", _edit_shot)
    # what H3 would read if the shot were saved as typed: a copy is changed and read, nothing is saved (Edit the shot, as you type)
    post("shot/clip_preview", lambda b: SR.clip_preview(root, b["name"], runner, b["id"], b.get("fields") or {}))
    # Not for this shot (plan section 25, step 4): a craft note the owner has judged stays quiet for this shot. It changes
    # no prompt, so it is not one of the GUARDED routes; `quiet` false says the notes again.
    def _quiet(b):
        quiet = b.get("quiet", True)
        if not isinstance(quiet, bool):  # "false" as words would quiet: only true or false is taken
            raise ValueError("quiet is true (Not for this shot) or false (say it again)")
        return {"quiet": RUNS.change(root, b["name"], lambda p: PR.set_quiet(p, b["id"], b.get("rules"), quiet=quiet))}

    post("shot/quiet", _quiet)
    # What a scene is for, its turn and its colour note (plan section 25, step 7b): the owner's reasons, kept at once. They
    # are never compiled into a prompt, so this is not one of the GUARDED routes. A shot's purpose is saved with the shot.
    post("scene/why", lambda b: {"scene": RUNS.change(root, b["name"], lambda p: PR.set_scene_why(p, b["scene"], b.get("fields")))})
    # Review with the craft's eyes (plan section 25, step 8): the Look for list and the score sheet, from digest D4, page
    # text that goes to no model. A score sheet is kept as a dated note (scoresheet.add): it changes no prompt and no state
    # (a take, a still or a clip is kept or rejected only by its own press), so it is not one of the GUARDED routes.
    get("review/craft", lambda q: SS.page())
    post("scene/score", lambda b: {"sheet": RUNS.change(root, b["name"], lambda p: SS.add(p, b["scene"], b.get("scores"), b.get("fixes"), b.get("note")))})
    post("shot/remove", lambda b: {"removed": RUNS.remove_shot(root, b["name"], b["id"], change=lambda _r, _n, fn: _guarded(b, fn))})  # refused while a still or a clip for the shot is being made
    post("project/words", lambda b: _guarded(b, lambda p: _words(p, b)))
    post("project/restore", lambda b: {"restored": PR.restore(root, b["name"])})  # an unreadable project.json goes back to its newest backup; nothing is deleted
    # `people`: the names ticked as people among the plan's guesses (plan.guessed_people). The plan saved is the plan shown.
    post("story/propose", lambda b: {"plan": ST.propose(PR.load(root, b["name"]), b.get("text", ""), b.get("people"))})  # reads only: the plan is shown before anything is saved
    def _require_resolved_plan(name):
        if AP.is_planning(root, name):
            raise PR.Conflict("The AI is still planning. Wait for the plan, then review it in Story before continuing.")
        if AP.waiting(root, name):
            raise PR.Conflict("Your AI plan is waiting in Story. Review it and choose Use this plan to load its shots and Library, or dismiss it to keep the current shots.")

    def _apply_quick(b):
        _require_resolved_plan(b["name"])
        return {"totals": _replan(b, lambda p: ST.apply(p, b.get("text", ""), b.get("people")))["totals"]}

    post("story/apply", _apply_quick)
    post("shot/still_run", lambda b: _started(SR.start_still(root, b["name"], runner, b)))  # `layout` (n) in the body: painted from that layout
    post("shot/revision_run", lambda b: _started(SR.revise_still(root, b["name"], runner, b)))

    @routes.get("/ads/api/shot/detail_preview")
    async def detail_preview(request):
        try:
            q = request.query
            def preview():
                p = PR.load(root, q["name"])
                if q.get("item"):
                    row = next((r for r in VR.connections(p)[q["id"]] if r["id"] == q["item"]), None)
                    if not row or not row["crop"] or not row["n"]:
                        raise ValueError("Choose an approved detail from this shot.")
                    version = IDENTITY.reference(p, row["id"])
                    if version["sha256"] != q.get("sha"):
                        raise PR.Conflict("The reference changed. Reopen this edit.")
                    return VR.reference_image(root, q["name"], dict(version, detail=row["crop"],region=row.get("region")),
                                              RUNS._work(root, q["name"]))
                pl = SR._studio_plan(p, q["id"], None, None, 4, engine="ideogram_46_dev")
                index = int(q["index"])
                if pl.get("insert") and index>=len(pl["inputs"]):
                    predictive.support(p,q["id"],pl,4)
                    extra=pl.get("support",[])
                    k=index-len(pl["inputs"])
                    if k<len(extra) and extra[k].get("detail_of"):
                        return VR.reference_image(root,q["name"],extra[k],RUNS._work(root,q["name"]))
                if not pl.get("insert") or not 0 <= index < len(pl["inputs"]):
                    raise ValueError("Choose a visible detail reference.")
                return VR.image_path(root, q["name"], pl, index, RUNS._work(root, q["name"]))
            return web.FileResponse(await _background(preview), headers={"Cache-Control": "no-store"})
        except Exception as e:
            return _err(e, route="shot/detail_preview")
    post("shot/layout_run", lambda b: _started(SR.start_layout(root, b["name"], runner, b)))  # one press, one layout; the page sends the confirm word
    post("shot/still_upload", lambda b: {"version": SR.upload_still(root, b["name"], b["id"], b.get("filename"), b.get("data"))})
    post("shot/still_approve", lambda b: {"version": _guarded(b, lambda p: PR.approve_still(p, b["id"], b["n"]))})
    clips = CQ.ClipQueue(every=float(cfg.get("make_all_every") or 2.0))

    def _single_clip(b):
        if clips.busy(b["name"]):
            raise ValueError("Wait for the clip queue to end first.")
        return _started(SR.start_clip(root, b["name"], runner, b))

    async def _queue_clips(b):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        return {"queue": await clips.start(root, b["name"], runner, b)}

    post("shot/clip_run", _single_clip)
    post("clips/start", _queue_clips)

    async def production_status(q):
        name = q["name"]
        job = production.status(name)
        p = PR.load(root, name)
        if job and job.get("created") != p["created"]:
            job = None
        plan = None if q.get("poll") else await _background(PROD.plan, root, name, runner, q.get("film")=="1")
        if plan and q.get("film")=="1" and cfg.get("ai_status"):
            status=await _background(cfg["ai_status"])
            plan["local"]=dict(model=status.get("model"),ready=bool(status.get("installed")),why=status.get("why"))
        return dict(job=job, plan=plan, memory=await _background(PROD.BG.reading, runner), visual=bool(cfg.get("visual_chat")))

    async def production_start(b):
        if b.get("mode")=="film":
            _require_resolved_plan(b["name"])
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        return {"job": await production.start(b)}

    get("production/status", production_status)
    post("production/start", production_start)
    from . import agent_work
    async def agent_start(b):
        p=PR.load(root,b["name"])
        payload=await _background(agent_work.start_body,root,p,production,b)
        if cfg.get("ai_status") and not (await _background(cfg["ai_status"])).get("installed"):
            raise ValueError("Check the selected model in Ollama before starting.")
        return await production_start(payload)
    from .animcode import Studio as AnimCode
    animation = AnimCode(root)

    def animation_request(b):
        if b.get("op") in ("generate_pose","inbetween"):
            if b["op"]=="inbetween":
                from .animcode_between import generate
            else:
                from .animcode_pose_generation import generate
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
            return generate(root,b,runner)
        if b.get("op") == "separate":
            from .animcode_separation import separate
            return separate(root,b,runner)
        if b.get("op") == "append":
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
            _require_resolved_plan(b["name"])
        return animation.request(b)

    post("animcode", lambda b: _background(animation_request, b))

    def agent_project(b):
        p=PR.load(root,b["name"])
        if p["created"]!=b.get("created"):
            raise PR.Conflict("Reopen the current film.")
        return p
    async def agent_clip(b):
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        _require_resolved_plan(b["name"])
        return {"run":await agent_work.correct_clip(root,runner,b)}
    post("director/start",agent_start)
    post("director/pause",lambda b:{"work":agent_work.pause(production,agent_project(b),b)})
    get("director/work",lambda q:{"work":agent_work.current(production,agent_project(q))})
    post("director/correct_run",agent_clip)
    from . import agent_recovery
    get("director/memory",lambda q:{"checks":agent_recovery.choices(root)})
    post("director/memory",lambda b:agent_recovery.update(root,agent_project(b),b))
    from .director_learning import DirectorLearning
    lessons=DirectorLearning(root)
    post("director/learning",lambda b:{"learning":lessons.report(agent_project(b)) if b.get("operation")=="view"
                                      else lessons.update(agent_project(b),b)})
    from . import film_memory
    def film_card(q):
        p=agent_project(q)
        return film_memory.panel(p,q["id"])
    get("director/film_memory",lambda q:_background(film_card,q))
    def save_memory(b):
        _require_resolved_plan(b["name"])
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        with PR.locked(root,b["name"]):
            RUNS.not_while_making(root,b["name"])
            return RUNS.change(root,b["name"],lambda p:film_memory.edit(p,b))
    post("director/film_memory",save_memory)
    from . import art_direction
    get("director/art",lambda q:_background(lambda:art_direction.panel(agent_project(q))))
    def art_board(b):
        _require_resolved_plan(b["name"])
        if b.get("op")=="suggest":
            p=agent_project(b)
            board=art_direction.suggest(p,b,cfg.get("local_infer"))
            art_direction._guard(agent_project(b),b)
            return dict(board=board)
        busy=_busy_or_rain(b["name"])
        if busy or production.busy(b["name"]):
            raise ValueError(busy or "Pause production before changing the treatment.")
        with PR.locked(root,b["name"]):
            RUNS.not_while_making(root,b["name"])
            return RUNS.change(root,b["name"],lambda p:art_direction.edit(p,b))
    post("director/art",lambda b:_background(art_board,b))
    from . import visual_development as VD
    development=VD.Development(root,runner)
    from . import character_identity as CI
    characters=CI.Studio(root,runner,still_vision,reviewer)
    async def character_views(b):
        p=agent_project(b)
        name,op=p["name"],b["op"]
        if op=="card":
            return await _background(characters.card,p,b["id"])
        if op=="pause" and characters.busy(name) and characters.job["id"]==b["id"] and characters.job["created"]==p["created"]:
            characters.job["pause"]=True
            return dict(pausing=True)
        _require_resolved_plan(name)
        busy=_busy_or_rain(name)
        if busy:
            raise ValueError(busy)
        RUNS.not_while_making(root,name)
        if op=="verify":
            return characters.verify(p,b)
        if op=="rate":
            return await _background(CI.IR.feedback,root,b)
        if op in ("render","experiment"):
            return characters.start(p,b)
        if op=="crop":
            return await _background(characters.crop,dict(b))
        if op in ("approve","unlink"):
            return await _background(CI.decide,root,b)
        raise ValueError("Choose a Character Identity action.")
    post("director/identity",character_views)
    get("director/development",lambda q:_background(lambda:development.card(agent_project(q))))

    def choose_look(b):
        name=b["name"]
        with PR.locked(root,name):
            RUNS.not_while_making(root,name)
            p=agent_project(b)
            VD._stamp(p,b)
            if not b.get("key") or development.busy(name):
                raise ValueError("Review the finished looks first.")
            d=development.read(p,b["key"])
            VD.apply(p,d,b["choice"])
            if b["op"]!="apply":
                plan=agent_work.film_plan(root,p,production)
                if b["op"]=="review":
                    return plan
                if plan.get("blocked") or plan["key"]!=b.get("film_key"):
                    raise PR.Conflict(plan.get("blocked") or "Production changed. Review the plan again.")
            PR.save(root,p)
            return p

    async def develop(b):
        p=agent_project(b)
        name,op=p["name"],b["op"]
        VD._stamp(p,b)
        if op=="pause" and development.active==name:
            development.stop=True
            return dict(pausing=True)
        _require_resolved_plan(name)
        busy=_busy_or_rain(name)
        if busy:
            raise ValueError(busy)
        RUNS.not_while_making(root,name)
        if op=="draft":
            return await development.draft(p,b,cfg.get("local_infer"))
        if op=="samples":
            return development.render(p,b)
        if op=="review":
            return await _background(choose_look,b)
        if op not in ("apply","produce") or b.get("confirm")!=("APPLY_LOOK" if op=="apply" else "APPLY_AND_PRODUCE"):
            raise PermissionError("Confirm the selected look and production choice.")
        if op=="produce" and cfg.get("ai_status") and not (await _background(cfg["ai_status"])).get("installed"):
            raise ValueError("Check the selected model in Ollama before starting.")
        p=await _background(choose_look,b)
        if op=="apply":
            return dict(applied=True)
        try:
            plan=await _background(agent_work.film_plan,root,p,production)
            if plan.get("blocked"):
                return dict(applied=True,blocked=plan["blocked"])
            result=await agent_start(dict(name=name,created=p["created"],rev=p["rev"],
                                          film_key=plan["key"],confirm="START_AGENT_FILM"))
            return dict(result,applied=True)
        except Exception as exc:
            return dict(applied=True,blocked=_plain(exc)[0])
    post("director/development",develop)
    def rank_takes(b):
        from . import take_selection
        busy=_busy_or_rain(b["name"])
        if busy or production.busy(b["name"]):
            raise ValueError(busy or "Wait for production to finish before comparing takes.")
        return take_selection.compare(production,b)
    post("production/compare",lambda b:_background(rank_takes,b))
    post("production/stop", lambda b: {"job": production.stop(b["name"])})
    post("clips/stop", lambda b: {"queue": clips.stop(b["name"])})
    get("clips/status", lambda q: {"queue": clips.status(q.get("name", ""))})
    post("shot/take", lambda b: {"take": RUNS.change(root, b["name"], lambda p: SR.take_action(p, b["id"], b["n"], b.get("action"), b.get("reason")))})  # `reason` (optional): why a take was rejected
    # joins and the cut: settings and trims only. Nothing here runs an engine; the export is ffmpeg putting kept clips in order.
    # a clip from its still or from reference pictures (Ref2VA), and the film's frame-rate words for those: settings only
    post("shot/clip_from", lambda b: {"shot": _guarded(b, lambda p: PR.set_clip_from(p, b["id"], b.get("clip_from")))["id"]})
    post("project/open_prev", lambda b: {"open_prev": _guarded(b, lambda p: PR.set_open_prev(p, bool(b.get("on"))))})
    post("project/sheets", lambda b: {"sheets": _guarded(b, lambda p: PR.set_sheets(p, b.get("on") not in (False, 0, "0", "false")))})
    post("project/ref_rate", lambda b: {"ref_rate": _guarded(b, lambda p: PR.set_ref_rate(p, b.get("words")))})
    post("project/ref_form", lambda b: {"ref_form": _guarded(b, lambda p: PR.set_ref_form(p, b.get("form")))})
    post("shot/join", lambda b: {"shot": _guarded(b, lambda p: PR.set_join(p, b["id"], b.get("join")))["id"]})
    from . import timeline as TL

    def timeline_edit(b):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        return _replan(b, lambda p: TL.edit(p, b))

    from . import vfx as VFX
    from . import delivery
    post("cut/verify", lambda b: _background(delivery.recheck, root, b["name"], b["file"]))
    post("cut/effects_suggest", lambda b: _background(VFX.suggest, root, b, cfg.get("chat")))
    post("cut/timeline", timeline_edit)
    def agent_level(b):
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        def change(p):
            VD._stamp(p,b)
            if not CUT.kept(p,b["id"]):
                raise ValueError("Keep the clip before adjusting its volume.")
            return dict(level_db=CUT.set_level(p,b["id"],b["db"])["level_db"])
        return _replan(b,change)
    post("director/level",agent_level)
    get("cut/waves", lambda q: _background(TL.waves, root, q["name"]))
    post("cut/trim", lambda b: timeline_edit(b) if "rev" in b and "created" in b else {"span": RUNS.change(root, b["name"], lambda p: CUT.set_trim(p, b["id"], b.get("in"), b.get("out")))})
    post("cut/level", lambda b: {"level_db": RUNS.change(root, b["name"], lambda p: CUT.set_level(p, b["id"], b.get("db")))["level_db"]})
    post("cut/lane_add", lambda b: {"lane": RUNS.change(root, b["name"], lambda p: CUT.add_lane(root, p, b.get("filename"), base64.b64decode(str(b.get("data", "")).split(",")[-1]), b.get("label")))})
    post("cut/lane", lambda b: {"lane": RUNS.change(root, b["name"], lambda p: CUT.set_lane(p, b["n"], b.get("start_s"), b.get("level_db"), b.get("on"), b.get("mute_clips")))})
    post("cut/lane_remove", lambda b: {"lane": RUNS.change(root, b["name"], lambda p: CUT.remove_lane(p, b["n"]))})
    post("cut/colour", lambda b: {"scene": RUNS.change(root, b["name"], lambda p: COL.set_scene(p, b["scene"], b.get("on"), b.get("ref"), b.get("strength")))})
    post("voices/ensure", lambda b: {"added": RUNS.change(root, b["name"], lambda p: VO.ensure(p))})  # words only: a card per speaker; there is no voice upload
    exporter = CUT.Exporter()
    get("sound/panel", lambda q: _background(SOUND.panel, root, q["name"]))

    def _sound(b, action):
        if action in ("add", "dialogue", "suggest"):
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
        if action == "suggest":
            return {"plan": SOUND.suggest(root, b, cfg.get("chat"))}
        if action == "dialogue":
            def edit(p):
                if p["rev"] != b.get("rev") or p["created"] != b.get("created"):
                    raise PR.Conflict("The shot changed. Refresh first.")
                PR.edit_shot(p, b["id"], {"lines":b["lines"]})
                return {"saved":True}
            RUNS.not_while_making(root, b["name"])
            return _guarded(b, edit)
        return {action: {"render":SOUND.render,"add":SOUND.add,"mix":SOUND.mix}[action](root, b)}

    for action in ("render", "mix", "add", "suggest", "dialogue"):
        post("sound/" + action, lambda b, key=action: _background(_sound, b, key))
    # `size`: a film size the film's shape is offered ([1080, 1920] for 9:16), else as made. `stills`: an animatic, a still held where no clip is kept.
    def _cut_export(b):
        if POST.busy(b["name"]):
            raise ValueError("Post-production is running")
        return {"export": exporter.start(root, b["name"], lambda res: RUNS.change(root, b["name"], lambda p: CUT.record_export(p, res)), size=b.get("size"), stills=bool(b.get("stills")), expected_rev=b.get("rev"), **{k:b[k] for k in ("profile","captions") if k in b})}
    post("cut/export", _cut_export)

    get("cut", lambda q: _background(API.cut_view, root, q.get("name", ""), exporter))  # the first look measures each clip's colour: off the event loop
    # The run cards. `seed` is the seed the run would be asked for (the box on the card); with none, the card says a new one is picked.
    # Each reads the project and the run logs from disk: off the event loop, which is ComfyUI's own (a paging disk would
    # stall every request, ComfyUI's included). A check builds its job off the loop and asks the engine's host on it.
    # Omitted uses automatic blocking. Explicit 0 or 1 keeps the card's manual choice.
    # `layout` (n): the still is painted from the shot's layout n (a tick on the card; refused when that layout no longer fits)
    get("shot/still_plan", lambda q: _background(lambda: SR.still_dry_run(root, q.get("name", ""), runner, q.get("id", ""), engine=q.get("engine") or None, seed=q.get("seed") or None,
                                                                          collage=q.get("collage"), layout=q.get("layout") or None)))
    get("shot/still_check", lambda q: SR.check_still(root, q.get("name", ""), runner, {"id": q.get("id", ""), "engine": q.get("engine") or None, "seed": q.get("seed") or 1,
                                                                                         "collage": q.get("collage"), "layout": q.get("layout") or None}, prepare=_background))
    # Draw the layout (Qwen Image 2.1 + Fun ControlNet): its card (a dry run), a check that only validates, and the run (GENERATE)
    get("shot/layout_plan", lambda q: _background(lambda: SR.layout_dry_run(root, q.get("name", ""), runner, q.get("id", ""), seed=q.get("seed") or None)))
    get("shot/layout_check", lambda q: SR.check_layout(root, q.get("name", ""), runner, {"id": q.get("id", ""), "seed": q.get("seed") or 1}, prepare=_background))
    get("shot/clip_plan", lambda q: _background(lambda: SR.clip_dry_run(root, q.get("name", ""), runner, q.get("id", ""), quality=q.get("quality"), seed=q.get("seed") or None, count=q.get("count","1"), reference_mode=q.get("reference_mode"))))
    post("shot/reference_3d_run", lambda b: _background(reference3d.build, root, runner, b))
    get("shot/clip_check", lambda q: SR.check_clip(root, q.get("name", ""), runner, {"id": q.get("id", ""), "quality": q.get("quality"), "seed": q.get("seed") or 1, "end_version":q.get("end_version"),"blender_take":q.get("blender_take"),"count":q.get("count","1"),"sequence_key":q.get("sequence_key"),
                  "reference_mode":q.get("reference_mode"),"reference_sha":q.get("reference_sha")}, prepare=_background))
    # A take's measured notes (ads/takecheck.py), asked for when a take is looked at. ffmpeg reads the clip once, off the
    # event loop; the numbers are kept in the project's cache. No engine, nothing queued, nothing written to the project.
    get("cut/inspect", lambda q: _background(FC.inspect, root, q.get("name", ""), q.get("id", ""), q.get("rev")))
    get("shot/take_check", lambda q: _background(lambda: {"check": TC.check(root, q.get("name", ""), q.get("id", ""), q.get("n", ""))}))

    # Pin a frame of a kept take as a draft Library version (ads/pin.py). The plan only reads; the pin grabs one frame
    # with ffmpeg and adds a draft version. No engine, nothing queued, nothing overwritten.
    get("shot/pin_plan", lambda q: (lambda p: {"targets": PIN.targets(p, q.get("id", "")),
                                               "pin": PIN.plan(p, q.get("id", ""), q.get("n", ""), q.get("at") or 0, q.get("item")) if q.get("item") else None})(PR.load(root, q.get("name", ""))))
    post("shot/pin_frame", lambda b: _background(lambda: {"version": PIN.pin(root, b["name"], b["id"], b["n"], b["at"], b["item"])}))

    @routes.get("/ads/api/shot/take_strip")
    async def ads_take_strip(request):
        try:
            q = request.query
            return web.FileResponse(TC.strip_path(root, q.get("name", ""), q.get("file", "")), headers={"Cache-Control": "private, max-age=3600"})
        except Exception as e:
            return _err(e, route="shot/take_strip")

    post("library/add", lambda b: {"item": RUNS.change(root, b["name"], lambda p: RUNS.new_item(p, b.get("kind"), b.get("item_name")))})
    post("library/text", lambda b: {"item": _guarded(b, lambda p: RUNS.set_text(p, b["id"], b.get("fields") or {}))})
    post("library/approve", lambda b: {"version": _guarded(b, lambda p: PR.approve(p, b["id"], b["n"]))})
    post("library/lock", lambda b: {"item": _guarded(b, lambda p: PR.lock(p, b["id"], bool(b.get("locked"))))})
    # blocking: where each character and thing is in a shot's first frame, and how big. Words and numbers only; nothing here makes a picture.
    # `notes`: with auto, what the proposal guessed from the words (the frame moved toward a part of the place), for the dialog to show
    def save_blocking(p, b):
        if "set_frame" in b:
            f = b["set_frame"]
            if not isinstance(f, dict) or f.get("shot") != b["id"]:
                raise ValueError("Reopen the shot to frame this location.")
            return filmset.frame(p, f)
        return {"blocking": BL.set_blocking(p, b["id"], b.get("blocking"), auto_it=bool(b.get("auto"))),
                "notes": BL.auto(p, b["id"]).get("notes", []) if b.get("auto") else []}

    post("shot/blocking", lambda b: _guarded(b, lambda p: save_blocking(p, b)))
    # the film's picture size: full (what the engine is made for) or draft (ads/picsize.py)
    post("project/picture_size", lambda b: {"picture_size": _guarded(b, lambda p: PS.set_mode(p, b.get("size")))})

    @routes.get("/ads/api/shot/blocking_preview")
    async def ads_blocking_preview(request):
        try:
            q = request.query
            p = PR.load(root, q.get("name", ""))
            if q.get("automatic") == "1":
                def draw_auto():
                    sid = q.get("id", "")
                    plan = CP.still_plan(p, sid, automatic=True)
                    return BL.preview_png(root, q.get("name", ""), p, sid, plan)
                return web.Response(body=await _background(draw_auto), content_type="image/png", headers={"Cache-Control": "no-store"})
            if q.get("b"):
                # The numbers in the dialog, not kept yet: they go through the same check as saving, on this loaded copy only.
                # Nothing is saved, no engine runs, and the picture is drawn in memory: the saved blocking's file stays as it is.
                def draw_tried():
                    BL.set_blocking(p, q.get("id", ""), BL.tried(q.get("b")))
                    return BL.preview_png(root, q.get("name", ""), p, q.get("id", ""), CP.still_plan(p, q.get("id", "")))
                return web.Response(body=await _background(draw_tried), content_type="image/png", headers={"Cache-Control": "no-store"})
            path = os.path.join(RUNS._work(root, q.get("name", "")), f"blocking_{q.get('id', '')}.png")
            BL.preview(root, q.get("name", ""), p, q.get("id", ""), CP.still_plan(p, q.get("id", "")), path)
            return web.FileResponse(path, headers={"Cache-Control": "no-store"})
        except Exception as e:
            return _err(e, route="shot/blocking_preview")

    post("library/sizes_accept", lambda b: {"set": _guarded(b, lambda p: SZ.accept_guesses(p))})  # the Studio's guesses become the sizes; words only
    post("library/folder", lambda b: {"item": _guarded(b, lambda p: PR.set_base(p, b["id"], b["base"]))})  # drop one card onto another
    post("library/leave_folder", lambda b: {"item": _guarded(b, lambda p: PR.clear_base(p, b["id"]))})
    post("library/follower", lambda b: {"item": _guarded(b, lambda p: PR.add_follower(p, b["base"], b.get("label"), b.get("differs")))})
    post("shot/which", lambda b: {"shots": _guarded(b, lambda p: PR.swap_use(p, b["id"], b["old"], b["new"], bool(b.get("scene")), bool(b.get("onward"))))})
    # ---- the Prompter
    styles_user = cfg.get("styles_user") or os.path.join(os.path.dirname(os.path.abspath(root)), "prompter_styles.json")
    chat, ai_status = cfg.get("chat"), cfg.get("ai_status") or (lambda: {"reachable": False, "installed": False, "model": PM.MODEL, "why": "No local AI is connected to this server."})

    def _lib():
        return STY.load(styles_user, cfg.get("styles_root"))

    def _conversation(b):
        from . import model_router
        pref=LA.preferences(cloud) if cloud else {"model":PM.MODEL}
        local=cfg.get("local_infer")
        routes_used=[]
        override=b.get("agent_model")
        director=multi_director.Director(b.get("director_mode","studio"),runner,routes_used)
        if override is not None and director.mode!="studio":
            raise ValueError("Choose only one Director mode.")
        if override in LA.AD.PROFILES:
            if not local or override not in ai_status().get("available",[]):
                raise ValueError("This local director is unavailable. Check Local intelligence.")
        elif override is not None and (override!=model_router.LARGE or not local or "inspect" in b or "issue" in b):
            raise ValueError("Choose Qwen 4 for a local text message only.")
        def routed(*args,**kw):
            task=model_router.task(b)
            if kw.get("images"):
                task="vision"
            elif "change" in args[2].get("properties",{}) and "view" in args[2]["properties"]:
                task="correction"
            if director.mode!="studio":
                if pref.get("adaptive"):
                    kw["adaptive_task"]=task
                result=director.infer(local,task,*args,**kw)
            elif override in LA.AD.PROFILES:
                result=local(*args,**kw,adaptive_task=task,agent_model=override)
            elif override and task in ("quick","reasoning") and kw.get("ranking"):
                result=local(*args,**kw,adaptive_task=task,agent_model=override)
            elif pref.get("adaptive"):
                result=local(*args,**kw,adaptive_task=task)
            else:
                result=local(*args,**kw)
            if isinstance(result,tuple) and len(result)>1 and isinstance(result[1],dict) and result[1].get("route"):
                routes_used.append(result[1]["route"])
            return result
        engine=routed if (override or pref.get("adaptive") or director.mode!="studio") and local else local
        p=agent_project(b)
        choice=lessons.prepare(p,b)
        used=False
        def guided(system,*args,**kw):
            nonlocal used
            used=True
            if choice["extra"]:
                system+="\nExtra review focus when relevant. Keep all original constraints. "+choice["extra"]
            return engine(system,*args,**kw)
        infer=guided if choice and engine else engine
        proposal=conversation.suggest(root,b,_lib()["styles"],infer,pref["model"],runner,production,
                                      choose=director.choose if director.mode=="team" else None)
        if proposal.get("tool")=="visual_critic" and proposal.get("critic"):
            lessons.critic_receipt(p,proposal)
        elif used:
            proposal["learning"]=lessons.receipt(p,choice)
        if routes_used and not proposal.get("panel"):
            proposal["routes"]=routes_used
            if director.mode!="studio":
                proposal["model"]=routes_used[-1]["model"]
        return {"proposal":proposal}

    post("director/conversation", lambda b: _background(_conversation, b))

    def _tidelands(b):
        from . import tide_render
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        _require_resolved_plan(b["name"])
        if b.get("op") == "select":
            from . import motion_guide
            return motion_guide.select(root,b)
        return tide_render.render(root,b)

    post("director/tidelands_run", lambda b: _background(_tidelands, b))

    def _blender_stage(b):
        p=agent_project(b)
        if b.get("op") not in ("status","stop"):
            busy=_busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
            _require_resolved_plan(b["name"])
        if b.get("op") in ("design","reconstruct"):
            from . import tide_render
            tide_render.check(p,b)
            infer=cfg.get("local_infer")
            if not infer and b["op"]=="design":
                raise ValueError("Choose a local Director model in Settings first.")
            model=LA.preferences(cloud)["model"] if cloud else PM.MODEL
            base=blender_stage.validate(b["scene"],root,p)
            def measure(system,user,schema,images):
                return infer(system,user,schema,images=images,ranking=True)
            result=blender_stage.plan(root,p,b["id"],b.get("message",""),infer,model,base,
                visual=measure if infer else cfg.get("visual_chat"),selection=b if b["op"]=="reconstruct" else None,runner=runner)
            tide_render.check(agent_project(b),b)
            return {"proposal":result}
        return blender_stage.task(root,p,b,_guarded)

    post("director/blender_run",lambda b:_background(_blender_stage,b))

    def _cinematic(b):
        from . import tide_render
        p=agent_project(b)
        if b.get("op")=="status":
            return {"job":cinematic.status(b)}
        if b.get("op")=="stop":
            return {"job":cinematic.stop(b)}
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        _require_resolved_plan(b["name"])
        raise ValueError("This renderer is retired. Save a motion guide, approve artwork and open the H3 clip panel.")

    post("director/cinematic",_cinematic)

    def _words(p, b):
        """Save the look, the places and the light. With `look_style` (Choose a style: a slug, or "" to forget the choice)
        the style's look words and the choice are set first; the words sent are written after, so your edits win; the note
        about earlier pictures is said only when the saved look words differ from the ones before."""
        if b.get("direct_style") and (b.get("rev") != p.get("rev") or b.get("created") != p.get("created")):
            raise PR.Conflict("The film changed. Refresh before choosing a style.")
        return STY.save_words(p, _lib(), b)

    def _built(p, b):
        """The built prompt the page sent: the one the wording was accepted against. For a clip, prompter.accept uses the
        refine's `built_sha` first, then this when it is in the accepted prompt's form, then its own build."""
        return b.get("built") if isinstance(b.get("built"), str) and b.get("built").strip() else None

    cloud = cfg.get("cloud")  # providers.Cloud, or None on a server without settings

    def _writer():
        return LA.Writer(cloud, cfg["local_infer"]) if cloud and cfg.get("local_infer") else cloud

    def _public():
        return PV.Cloud.public(cloud.active()) if cloud else None

    def _form(p, b):
        """The form Refine in the style writes for a clip: the film's (a reference clip follows the film's reference form,
        project.ref_form; any other clip has one form). The handbook's tick no longer chooses it (plan section 25, step 5b).
        Direct the shot keeps the form of the prompt it is given."""
        if (b.get("step") or "style") != "style" or b.get("kind") != "clip" or b.get("id") not in p["shots"]:
            return None
        return PM.form_default(p, b["id"])

    PASS_WORD = {"style": "refine in the style", "direct": "direct the shot"}

    def _what(b):
        """The spend log's name for a drawer pass (plan section 25, step 3): a shot's clip or still is "shot words" with
        the step and the shot ("shot words (direct the shot, S01 clip)"); a Library picture stays "prompter", as every line from before the passes were named does."""
        word = PASS_WORD.get(b.get("step") or "style", PASS_WORD["style"])
        return "prompter" if b.get("kind") == "picture" else f"shot words ({word}, {str(b.get('id'))[:40]} {str(b.get('kind'))[:10]})"

    def _direct_skill():
        """What a cloud model reads first to direct a shot (Direct the shot, Direct every shot): the director skill and the
        shot digest, D2 (craft.direct_skill; plan section 25.7). Plan with AI reads the skill and the plan digest, D1
        (craft.plan_skill, in aiplan.request); a Library picture reads the skill alone."""
        return CR.direct_skill(AP.skill_text(cfg.get("skill_dir")))

    def _pass(chat, b, paid):
        """One pass of the drawer, as a press sends it: "style" (Refine in the style) or "direct" (Direct the shot).
        `paid`: a cloud model writes, and on Direct it reads the whole director skill first (with the shot digest for a
        shot's clip or still)."""
        step = b.get("step") or "style"
        skill = "" if not (paid and step == "direct") else _direct_skill() if b.get("kind") in ("clip", "still") else AP.skill_text(cfg.get("skill_dir"))
        p = PR.load(root, b["name"])
        return PM.refine(chat, p, b.get("kind"), b["id"], b.get("prompt"), _lib(), b.get("style") or "", b.get("variant") or "", b.get("mode") or "",
                         b.get("want") or "", pack=PT.load(cfg.get("promptor_root")) if b.get("handbook", True) else None,  # the Promptor's director handbook, unless it is ticked off
                         step=step, skill=skill, rich=paid and step == "direct",
                         form=_form(p, b), slots=b.get("slots") if isinstance(b.get("slots"), dict) else None)

    def _refine(b):
        """One refine. `ai` is the AI the page showed under its buttons: a cloud model's id (its price was there), or
        "local". When another AI is chosen now, nothing is sent: the press was made on another price."""
        act = cloud.active() if cloud else None
        shown = str(b.get("ai") or "").strip()
        if act:  # a cloud model chosen in Settings writes in place of the local AI, and is paid
            if shown not in (act["model"], f"{act['provider']}:{act['model']}"):
                raise Stale(f"The AI chosen in Settings is now {act['name']}, which is paid. Look at the cost under the buttons, then press again. Nothing was sent.", cloud=PV.Cloud.public(act))
            writer = _writer()
            out = _pass(writer.chat_fn(_what(b), max_tokens="most", expect=PV.Cloud.shown(act)), b, True)
            return dict(out, ai=writer.last)
        if shown and shown != "local":
            raise Stale("The AI chosen in Settings is now the local AI, not the model this page showed. Press again to write with the local AI, which is free.", cloud=None)
        if not chat:
            raise RuntimeError("No local AI is connected to this server, so there is nothing to refine with.")
        return _pass(chat, b, False)

    def _words_pass(chat, b, paid):
        """One press of Direct the words (Edit the shot), as the page sends it: `step` "style" (Refine in the film's look;
        `handbook` its tick) or "direct" (Direct the shot; a cloud model reads the director skill and the shot digest)."""
        step = b.get("step") or "style"
        if step not in SW.STEPS:
            raise ValueError("choose Refine in the film's look, or Direct the shot")
        fields = b.get("fields") if isinstance(b.get("fields"), dict) else None
        return SW.refine(chat, PR.load(root, b["name"]), b["id"], _lib(), b.get("want") or "", fields, step=step,
                         handbook=PT.load(cfg.get("promptor_root")) if step == "style" and b.get("handbook", True) else None,
                         skill=AP.skill_text(cfg.get("skill_dir")) if paid and step == "direct" else "", rich=paid and step == "direct")

    def _shot_words(b):
        """Direct the words (Edit the shot): the same choice of AI as a refine, and the same check that the price the page
        showed is the one in force. It returns words for the dialog's boxes; it saves nothing. Spend: "shot words" with the
        step and the shot."""
        act = cloud.active() if cloud else None
        shown = str(b.get("ai") or "").strip()
        step = b.get("step") or "style"
        if act:
            if shown not in (act["model"], f"{act['provider']}:{act['model']}"):
                raise Stale(f"The AI chosen in Settings is now {act['name']}, which is paid. Look at the cost under the buttons, then press again. Nothing was sent.", cloud=PV.Cloud.public(act))
            if not b.get("step"):  # a page from before the two presses: it showed no price for either (review of 5a)
                raise Stale("This page was opened before Edit the shot had its two presses. Reload the page, look at the cost under each press, then press again. Nothing was sent.", cloud=PV.Cloud.public(act))
            what = f"shot words ({SW.STEP_WORD.get(step, step)}, {str(b['id'])[:40]})"
            writer = _writer()
            out = _words_pass(writer.chat_fn(what, max_tokens="most", expect=PV.Cloud.shown(act)), b, True)
            return dict(out, ai=writer.last)
        if shown and shown != "local":
            raise Stale("The AI chosen in Settings is now the local AI, not the model this page showed. Press again to write with the local AI, which is free.", cloud=None)
        if not chat:
            raise RuntimeError("No local AI is connected to this server, so there is nothing to write with.")
        return _words_pass(chat, b, False)

    post("shot/refine_words", lambda b: _background(_shot_words, b))  # words for Edit the shot's boxes: nothing is saved, nothing queues

    def _passes(b):
        """What a press of each pass would send to the cloud model chosen in Settings, and about what it costs, counted
        here from the request the pass builds (a cloud Direct sends the whole director skill first, about 18,750 tokens),
        and the look the passes write for (the film's: prompter.film_look). `kind` "words" is Edit the shot's Direct the
        words, its two presses (with the dialog's unsaved `fields` and the handbook's tick); "clip", "still" or "picture"
        the drawer's two passes, on the wording in its box. Reads only: the request is caught before it goes anywhere, and nothing is sent or spent. With the local AI
        chosen nothing is counted: it is free."""
        p = PR.load(root, b["name"])
        lib, kind, sid = _lib(), b.get("kind") or "", b.get("id") or ""
        out = {"look": PM.film_look(p, lib, sid) if kind in ("words", "clip", "still") and sid in p["shots"] else None}
        act = cloud.active() if cloud else None
        out["ai"] = act["model"] if act else None
        why = {}

        def count(step, fn, skill):
            box = []

            def caught(system, user, schema):
                box.append((system, user, schema))
                raise _Counted()
            try:
                fn(caught)
            except _Counted:
                pass
            except (ValueError, KeyError, PM.Invalid) as e:  # this pass cannot be pressed now (no style chosen, no words yet): said, not counted
                why[step] = str(e.args[0] if e.args else e)
                return None
            system, user, schema = box[0]
            return dict(cloud.card(system, user, PM.PASS_OUT, schema), skill=bool(skill))

        for step in ("style", "direct"):
            if not act:
                out[step] = None
            elif kind == "words":
                out[step] = count(step, lambda c, step=step: _words_pass(c, dict(b, step=step), True), step == "direct" and AP.skill_text(cfg.get("skill_dir")))
            else:
                out[step] = count(step, lambda c, step=step: _pass(c, dict(b, step=step), True), step == "direct" and AP.skill_text(cfg.get("skill_dir")))
        return dict(out, why=why)

    post("prompter/passes", lambda b: _background(_passes, b))  # reads only: counts what a press would send, and sends nothing
    get("prompter/styles", lambda q: (lambda lib: {"styles": lib["styles"], "problems": lib["problems"] + ([lib["shared"]["why"]] if lib["shared"]["why"] else []), "folder": lib["folder"],
                                                 "ai": ai_status(), "cloud": _public(),
                                                 "promptor": PT.status(PT.load(cfg.get("promptor_root")))})(_lib()))
    # ---- Settings: the AI the Studio writes with. Asking for a model list is free; nothing here writes a word or spends money.
    def _cloud():
        if not cloud:
            raise RuntimeError("This server has no settings for a cloud AI.")
        return cloud

    def _settings():
        from . import model_router
        st=dict(ai_status(),memory=LA.memory_snapshot())
        if st.get("adaptive") and st["model"]==LA.AD.AUTO:
            st["planning_route"]=dict(model=LA.AD.TEAM,reason="Four reviewers share one GPU")
            st["vision_route"]=dict(model=LA.AD.MUSE if LA.AD.MUSE in st["available"] else LA.AD.TEAM)
        elif st.get("adaptive"):
            chosen,why=model_router.route(st,"planning",st["memory"])
            st["planning_route"]=dict(model=chosen,reason=why)
        return {"settings": _cloud().view(st)}

    get("settings", lambda q: _background(_settings))  # the model lists come from the providers: off the event loop
    center=cfg.get("center")
    if center:
        def inventory():
            return dict(packs=center.catalog(),job=center.status(),engines=API.engines_overview(runner),local=ai_status())
        post("settings/setup/list",lambda b:_background(inventory))
        post("settings/setup/review",lambda b:_background(lambda:dict(card=center.review(b))))
        post("settings/setup/install",lambda b:dict(job=center.start(b)))
        post("settings/setup/status",lambda b:dict(job=center.status()))
        post("settings/setup/cancel",lambda b:dict(job=center.cancel(b)))
    post("settings/connect", lambda b: _background(lambda: dict(_cloud().connect(b.get("provider"), b.get("key")), **_settings())))  # the key is checked, kept in the environment, and never sent back
    post("settings/disconnect", lambda b: _background(lambda: dict(_cloud().disconnect(b.get("provider")), **_settings())))
    post("settings/models", lambda b: _background(lambda: (_cloud().models(b.get("provider"), fresh=True), _settings())[1]))
    post("settings/ai", lambda b: _background(lambda: (_cloud().choose(b.get("use"), b.get("provider") or "", b.get("model") or ""), _settings())[1]))
    post("settings/local", lambda b: _background(lambda: (LA.configure(_cloud(), b, ai_status), _settings())[1]))
    # `read` (optional): the price of a million tokens read from the cache, when it is not a tenth of the input price
    post("settings/price", lambda b: _background(lambda: (_cloud().set_price(b.get("provider"), b.get("model"), b.get("in"), b.get("out"), b.get("read")), _settings())[1]))

    # ---- the chosen AI plans the film and directs every shot; Make all makes the Library's pictures one by one.
    # Each starts on one press of a button that showed what it would do (and, for the AI, what it costs). Nothing here retries.
    cards = Cards()
    director, line = DA.DirectAll(), MA.MakeAll(every=float(cfg.get("make_all_every") or 2.0))

    def _skill():
        return AP.skill_text(cfg.get("skill_dir"))

    def _active(writer):
        act = writer.active() if writer else None
        if not act:
            raise RuntimeError("No cloud AI is chosen. Open Settings (in the menu), connect Claude, OpenAI or Gemini, and choose a model.")
        return act

    get("retakes/status", lambda q: _background(RT.status, root, q["name"]))
    post("retakes/change", lambda b: _background(RT.change, root, b))
    creative = CRE.Reviews()

    def _identity_save(b):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        RUNS.not_while_making(root, b["name"])
        return {"memory": _guarded(b, lambda p: IDENTITY.save(p, b))}

    def _identity_suggest(b):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        return IDENTITY.suggest(root, b, cfg.get("visual_chat"))

    post("cast/memory", lambda b: _background(_identity_save, b))
    post("cast/suggest", lambda b: _background(_identity_suggest, b))
    from . import continuity_review as CONT

    def _continuity(b, save=False):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        if save:
            return _replan(b, lambda p: CONT.direct(p,b))
        return CONT.inspect(root,b,cfg.get("visual_chat"),reviewer())

    get("continuity", lambda q: _background(CONT.panel,root,q["name"],reviewer()))
    get("continuity/stills",lambda q:_background(REVIEW.panel,root,q["name"],reviewer(),q.get("id"),int(q["n"]) if q.get("n") else None))
    get("continuity/automatic",lambda q:_background(automatic.get,q))
    post("continuity/automatic",lambda b:_background(automatic.configure,b))
    post("continuity/retry",lambda b:_background(automatic.retry,b))
    async def quality_start(b):
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        _require_resolved_plan(b["name"])
        return await quality_loop.start(b)
    def spatial_plan(b):
        from . import spatial_direction
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        return spatial_direction.plan(root,b,runner,still_vision,reviewer)
    post("quality/spatial",lambda b:_background(spatial_plan,b))
    def cross_plan(b):
        from . import cross_shot
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        return cross_shot.plan(root,b,runner)
    post("quality/cross",lambda b:_background(cross_plan,b))
    def location_plan(b):
        from . import scene_memory
        if b.get("op") in ("build","rebuild","sequence","character","fit"):
            busy=_busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
        return scene_memory.request(root,b,runner)
    post("quality/location",lambda b:_background(location_plan,b))
    post("quality/plan",lambda b:_background(quality_loop.plan,b))
    post("quality/start",quality_start)
    post("quality/stop",quality_loop.stop)
    get("quality/status",lambda q:{"job":quality_loop.status(q["name"],q["created"])})

    def inspect_still(b, detail=False):
        if detail and b.get("action")!="open":
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
        if not detail and production.busy(b["name"]):
            raise ValueError("Pause production before changing scene review decisions.")
        model=reviewer()
        def compare(*args):
            if not cfg.get("visual_chat"):
                raise ValueError("Local vision unavailable.")
            if reviewer()!=model:
                raise PR.Conflict("The local reviewer changed.")
            result=(cfg["visual_chat"] if detail else still_vision)(*args)
            if reviewer()!=model:
                raise PR.Conflict("The local reviewer changed. Run this check again.")
            return result
        if detail:
            from . import vision26
            if b.get("action") in ("preview_repair","save_repair"):
                from . import visual_repair
                RUNS.not_while_making(root,b["name"])
                if production.busy(b["name"]):
                    raise ValueError("Pause production before repairing a shot.")
                return visual_repair.preview(root,b,runner,compare,model,b["action"]=="save_repair")
            return vision26.inspect(root,b,runner,compare if cfg.get("visual_chat") else None,model)
        return REVIEW.inspect(root,b,compare,model,runner)

    def change_sequence(b):
        if production.busy(b["name"]):
            raise ValueError("Pause production before editing continuity.")
        RUNS.not_while_making(root,b["name"])
        return _guarded(b,lambda p:SQ.edit(p,b))
    post("continuity/still_check",lambda b:_background(inspect_still,b))
    post("continuity/vision",lambda b:_background(inspect_still,b,True))
    from . import spatial
    post("continuity/spatial",lambda b:_background(spatial.inspect,root,b,reviewer()))
    from . import predictive
    post("continuity/predict",lambda b:_background(predictive.film,root,b,runner))
    def apply_director(b):
        from . import autonomous
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        _require_resolved_plan(b["name"])
        return _replan({k:b[k] for k in ("name","created","rev")},lambda p:autonomous.apply(root,p,b))
    post("continuity/autonomous",lambda b:_background(apply_director,b))
    from . import learning
    def update_learning(b):
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        _require_resolved_plan(b["name"])
        return _replan({k:b[k] for k in ("name","created","rev")},lambda p:learning.save(root,p,b))
    post("continuity/learning",lambda b:_background(learning.overview,root,b))
    post("continuity/feedback",lambda b:_background(update_learning,b))
    from . import cinema
    def apply_cinema(b, change=cinema.apply):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        _require_resolved_plan(b["name"])
        return _replan(b, lambda p: change(p, b))
    post("cinema/scene", lambda b: _background(cinema.scene, root, b, reviewer()))
    post("cinema/suggest", lambda b: _background(cinema.suggest, root, b, cfg.get("creative_chat"), reviewer, cfg.get("visual_chat")))
    post("cinema/apply", lambda b: _background(apply_cinema, b))
    from . import cinematography as DP
    post("cinema/film", lambda b: _background(DP.preview, root, b, cfg.get("creative_chat"), reviewer))
    post("cinema/commit", lambda b: _background(apply_cinema, b, DP.commit))
    from . import choreography
    post("cinema/choreography", lambda b: _background(choreography.preview, root, b))
    post("cinema/choreography/save", lambda b: _background(apply_cinema, b, choreography.save))
    from . import performance
    post("cinema/performance", lambda b: _background(performance.preview, root, b, cfg.get("creative_chat"), reviewer))
    post("cinema/performance/save", lambda b: _background(apply_cinema, b, performance.save))
    from . import emotion
    post("cinema/emotion", lambda b: _background(emotion.preview, root, b, cfg.get("creative_chat"), reviewer))
    post("cinema/emotion/apply", lambda b: _background(apply_cinema, b, emotion.commit))
    from . import unified
    post("cinema/direct", lambda b: _background(unified.preview,root,b,runner,cfg.get("creative_chat"),reviewer))
    post("cinema/direct/apply", lambda b: _background(apply_cinema,b,lambda p,body: unified.commit(root,p,body,runner)))
    def temporal_scan(b):
        from . import temporal
        if b.get("action")=="scan":
            busy=_busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
        return temporal.inspect(root,b,runner)
    post("continuity/temporal",lambda b:_background(temporal_scan,b))
    def investigate(b):
        from . import temporal_repair
        busy=_busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        model=reviewer()
        def compare(*args):
            if not cfg.get("visual_chat"):
                raise ValueError("Local vision unavailable.")
            if reviewer()!=model:
                raise PR.Conflict("The local reviewer changed.")
            result=cfg["visual_chat"](*args)
            if reviewer()!=model:
                raise PR.Conflict("The local reviewer changed. Retry this check.")
            return result
        return temporal_repair.run(root,b,compare,model)
    post("continuity/investigate",lambda b:_background(investigate,b))
    post("continuity/sequence",lambda b:_background(change_sequence,b))
    post("continuity/scan", lambda b: _background(_continuity,b))
    post("continuity/direct", lambda b: _background(_continuity,b,True))
    from . import frame_match as MATCH

    def _frame_match(b, save=False):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        if save:
            return _replan(b, lambda p: MATCH.save(p,b))
        return MATCH.compare(root,b,cfg.get("visual_chat"))

    post("match/save", lambda b: _background(_frame_match,b,True))
    post("match/compare", lambda b: _background(_frame_match,b))
    from . import repair as REPAIR
    from . import director_mark
    from .mark_loop import MarkLoop
    marked_loop=MarkLoop(root,cfg.get("local_infer"),reviewer,runner)

    def marked(b):
        if b.get("op") != "frame":
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
            RUNS.not_while_making(root,b["name"])
        if b.get("op")=="auto":
            _require_resolved_plan(b["name"])
            return {"job":marked_loop.start(b)}
        return director_mark.run(root,b,runner,cfg.get("local_infer"),reviewer())

    post("director/mark",lambda b:_background(marked,b))
    get("director/mark/status",lambda q:{"job":marked_loop.status(q)})
    post("director/mark/stop",lambda b:{"job":marked_loop.stop(b)})

    def _repair(b, apply=False):
        busy = _busy_or_rain(b["name"])
        if busy:
            raise ValueError(busy)
        RUNS.not_while_making(root, b["name"])
        return REPAIR.run(root,b,apply,reviewer())

    post("repair/preview", lambda b: _background(_repair,b))
    post("repair/draft", lambda b: _background(_repair,b,True))
    from . import film_qc as QC

    def _film_qc(b):
        if b.get("op") in ("scan","vision"):
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
        return QC.run(root,b,cfg.get("visual_chat"))

    post("quality", lambda b: _background(_film_qc,b))
    from . import postproduction as POST

    def _postproduction(b):
        if b.get("op")=="start":
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
            RUNS.not_while_making(root,b["name"])
        return POST.action(root,b,cfg.get("visual_chat"))

    post("postproduction", lambda b: _background(_postproduction,b))
    from . import previz as PVZ

    def _previz(b):
        if b.get("op")!="load":
            busy = _busy_or_rain(b["name"])
            if busy:
                raise ValueError(busy)
        if b.get("op")=="save":
            return _replan(b,lambda p:PVZ.save(p,b))
        if b.get("op")=="pin":
            return _replan(b,lambda p:PVZ.pin(root,p,b))
        return PVZ.action(root,b,cfg.get("creative_chat",chat))

    post("previz", lambda b: _background(_previz,b))

    def _creative(b, send):
        name = b["name"]
        p = PR.load(root, name)
        visual = b.get("visual") is True
        images = []
        system = VIS.SYSTEM if visual else CRE.SYSTEM
        schema = CRE.VISUAL_SCHEMA if visual else CRE.SCHEMA
        if visual:
            data, user, images = VIS.request(root,p,b)
        else:
            data, user = CRE.request(p,b)
        act = cloud.active() if cloud else None
        if visual and not act and not cfg.get("visual_chat"):
            raise RuntimeError("Choose a vision-capable AI in Settings.")
        if not act and not chat:
            raise RuntimeError("Connect a local AI or select a cloud model in Settings.")
        writer = _writer()
        shown = act or {"provider":"local", "model":LA.preferences(cloud)["model"] if cfg.get("local_infer") and cloud else PM.MODEL}
        limit = 2400 if visual else 1000 + 850 * len(data["target_ids"])
        what = CRE.digest([p.get("created"), p["rev"], user, system, images, schema, shown.get("price"), limit])
        if visual and not act and PV.tokens_about(user + system) + len(images)*400 > 5400:
            raise ValueError("This review may exceed the local model’s context. Remove optional images or shorten the direction.")
        if not visual and not act and PV.tokens_about(user + system) > 4450:
            raise ValueError("This text may exceed the local model’s context. Try a single shot without the full screenplay or select a larger model in Settings.")
        if not send:
            card = cloud.card(system, user, limit, schema=schema) if act else None
            if act and (not card or (card["provider"],card["model"]) != PV.Cloud.shown(act)):
                raise Stale("The selected AI changed. Review the request again.")
            return {"token":cards.show("creative", name, shown, what), "card":card,
                    "model":shown["model"], "text":user, "instructions":system, "images":images, "labels":data.get("images", [])}

        def ask():
            cards.use(b.get("card"), "creative", name, shown, what)
            if visual:
                if act:
                    return writer.ask("visual direction", system, user, schema, limit,
                                     expect=PV.Cloud.shown(act), images=images)
                return cfg["visual_chat"](system, user, schema, images)
            if act:
                return writer.ask("creative direction", CRE.SYSTEM, user, CRE.SCHEMA, limit, expect=PV.Cloud.shown(act))
            return cfg.get("creative_chat", chat)(CRE.SYSTEM, user, CRE.SCHEMA)

        def actual_model():
            return (getattr(writer, "last", None) or {}).get("model", shown["model"]) if act else shown["model"]
        return creative.run(root, name, p, data, actual_model, ask)

    get("creative/status", lambda q: _background(creative.status, root, q["name"]))
    post("creative/card", lambda b: _background(_creative, b, False))
    post("creative/review", lambda b: _background(_creative, b, True))

    def _plan_card(b):
        """The cost card of Plan with AI: builds the request to count it and sends nothing. With `token`, the press can
        start the one request this card is for. No token when a plan could not be asked for now (`blocked` says why):
        a paid plan is already waiting, one is being written, or shots already have stills or clips."""
        writer = _writer()
        act = _active(writer)
        name, text = b["name"], b.get("text", "")
        p = PR.load(root, name)
        system, user, schema = AP.request(p, text, "" if act["provider"] == "local" else _skill())
        held = AP.waiting(root, name, text)
        blocked = ("This film is already being planned. Wait for that plan: a second request would be paid for as well." if AP.is_planning(root, name)
                   else f"{held['words']} Use it, or throw it away, before paying for another." if held else ST.made_work(p))
        out = {"card": dict(writer.card(system, user, AP.card_tokens(text), schema=schema), ai=act["model"]),
               "held": held, "blocked": blocked or ""}
        if not blocked:
            out["token"] = cards.show("plan", name, act, what=AP.script_sha(text))
        return out

    def _plan_ai(b):
        """Plan with AI: one paid request, for the cost card the press was made on (`card`). The answer is written into
        the project's folder the moment it arrives (aiplan.plan_and_hold), so a closed page or a restart does not lose
        it. Saves nothing to the project."""
        writer = _writer()
        act = _active(writer)
        name, text = b["name"], b.get("text", "")
        what = AP.script_sha(text)
        cards.look(b.get("card"), "plan", name, act, what)  # refused here, before any work, when the press did not come from a card that stands
        row = {}

        def ask(system, user, schema):
            cards.use(b.get("card"), "plan", name, act, what)  # used up as the request goes out: one card, one request
            out = writer.ask("plan the film", system, user, schema, AP.PLAN_TOKENS, expect=PV.Cloud.shown(act))
            row.update(writer.last or {})
            return out

        out = AP.plan_and_hold(ask, root, name, text, by=act["name"],
                              skill="" if act["provider"] == "local" else _skill(), spent=lambda: row)
        return dict(out, ai=row or writer.last)

    def _held_plan(name, text=None):
        """The paid plan that waits for this project, built against the project as it is now, or None. Reads only."""
        return {"held": AP.held(root, name, text), "planning": AP.is_planning(root, name)}

    def _apply_ai(b):
        """Use this plan: the held answer is saved as the film's plan and the held file is put by. No request is sent."""
        name = b["name"]
        with PR.locked(root, name):
            RUNS.not_while_making(root, name)
            out = AP.apply_held(root, name, b.get("token"), lambda fn: _guarded(b, fn))
        return {"totals": out["totals"]}

    def _direct_card(b):
        """The cost card of Direct every shot: counts and sends nothing. `card.at_most` is the most the line can cost;
        the line stops when it has spent that. With `token`, the press can start the line this card is for."""
        writer = _writer()
        act = _active(writer)
        if (director.status(b["name"]) or {}).get("status") != "running":
            _require_resolved_plan(b["name"])
        lib = _lib()
        card = DA.card(root, b["name"], runner, writer, "" if act["provider"] == "local" else _direct_skill(), bool(b.get("redo")), lib=lib)
        if act["provider"] == "local":
            card["provider"] = "local"
        card["styles"] = [{"slug": s["slug"], "name": s["name"], "words": STY.film_look(s)} for s in lib["styles"]]
        work = card.pop("work")  # the shots the card names, each with its build: kept with the card, not sent to the page
        job = director.status(b["name"])
        out = {"card": card, "job": job}
        if card["prompts"] and not (job and job["status"] == "running"):
            out["token"] = cards.show("direct", b["name"], act, what="redo" if b.get("redo") else "", limit=card["at_most"], work=work)
        return out

    def _direct_start(b):
        """Direct every shot, for the cost card the press was made on (`card`). Refused while a line is running for this
        project. `limit` (optional, US dollars) can only lower the card's own limit. The line sends the shots the card
        named, for the builds it counted, or nothing (Stale: a film changed between the card and the press would
        otherwise be charged for shots the card never showed; the joint review of section 25, R2)."""
        writer = _writer()
        act = _active(writer)
        _require_resolved_plan(b["name"])
        what = "redo" if b.get("redo") else ""
        c = cards.look(b.get("card"), "direct", b["name"], act, what)
        limit = c.get("limit") or None  # a card whose most is $0 (a price of 0 typed in Settings) has no limit to enforce
        if b.get("limit") not in (None, ""):
            try:
                asked = float(b["limit"])
            except (TypeError, ValueError):
                raise ValueError("The spending limit has to be a number of US dollars.") from None
            limit = asked if limit is None else min(asked, limit)
        try:
            job = director.start(root, b["name"], runner, writer, _lib, "" if act["provider"] == "local" else _direct_skill(), bool(b.get("redo")), limit=limit, expect=PV.Cloud.shown(act),
                                 card_work=c.get("work") or [])
        except DA.CardChanged as e:
            raise Stale(str(e)) from None
        try:
            cards.use(b.get("card"), "direct", b["name"], act, what)  # the line is running: its card is used up
        except Stale:
            pass
        return {"job": job}

    async def _line_start(b):
        if clips.busy(b["name"]):
            raise ValueError("Wait for the clip queue to end first.")
        return {"line": await line.start(root, b["name"], runner, b)}

    post("story/ai_card", _plan_card)  # builds the request to count it; sends nothing
    post("story/propose_ai", lambda b: _background(_plan_ai, b))  # one paid request; saves nothing to the project
    get("story/held_plan", lambda q: _background(_held_plan, q.get("name", "")))
    post("story/held_plan", lambda b: _background(_held_plan, b["name"], b.get("text")))  # with the script in the box: was the plan written for it?
    post("story/apply_ai", _apply_ai)
    post("story/drop_plan", lambda b: {"dropped": AP.drop(root, b["name"], b.get("token") or None)})  # Throw it away: the file is moved into the project's ai_plans folder, not deleted
    post("direct/card", lambda b: _background(_direct_card, b))
    post("direct/start", lambda b: _background(_direct_start, b))
    post("direct/stop", lambda b: {"job": director.stop(b["name"])})
    get("direct/status", lambda q: {"job": director.status(q.get("name", ""))})

    def _make_all_list(q):
        name = q.get("name", "")
        rev = PR.load(root, name)["rev"]
        rows = MA.listing(root, name, runner)
        # note: with a three-view sheet listed, the words saying the six-panel sheet is not on the line (it has its own press)
        return {"rev": rev, "list": [dict({k: v for k, v in r.items() if k != "body"},
                                         requires=(r.get("body") or {}).get("after")) for r in rows], "note": MA.note(rows),
                "line": line.status(q.get("name", "")), "confirm": runner.confirm}
    get("library/make_all", lambda q: _background(_make_all_list, q))
    # where the line stands, and nothing else: the page asks this while the line works (the list above is a dry run for every item)
    get("library/make_all_status", lambda q: {"line": line.status(q.get("name", ""))})
    post("library/make_all", _line_start)  # refuses without the confirm word; one picture at a time; a failure stops the line
    post("library/make_all_stop", lambda b: {"line": line.stop(b["name"])})
    def _prompter_open(b):
        """What the drawer shows when it opens. Reads only. For a shot's clip or still, also the words in force (the one
        answer the run cards and Edit the shot give: shotruns.in_force), against the build the page read."""
        p = PR.load(root, b.get("name", ""))
        out = PM.info(p, b.get("kind", ""), b.get("id", ""), recipe=b.get("recipe") or None, built=b.get("built") or None, lib=_lib())
        if b.get("kind") in ("clip", "still") and _built(p, b):
            out["in_force"] = SR.in_force(root, b["name"], p, b["kind"], b["id"], _built(p, b))
        return out

    def _accept(p, b):
        """Accept a prompt in the Prompter. Who wrote it (`by`, the AI's name for a directed prompt) and the style's name and
        look are kept with it, so the source line names them and the run card's check holds it against that look.
        A shot's clip or still is taken only as a prompt written by hand in Edit the shot (step 5b: HAND_ONLY)."""
        if b.get("kind") in ("clip", "still") and b.get("source") != "hand":
            raise ValueError(HAND_ONLY)
        meta = dict({k: b.get(k) for k in ("style", "variant", "want", "mode", "source", "form", "slots", "built_sha", "by")},
                    warnings=b.get("warnings") if isinstance(b.get("warnings"), list) else [])
        st = next((x for x in _lib()["styles"] if x["slug"] == b.get("style")), None) if b.get("style") else None
        if st:
            meta.update(style_name=st.get("name") or "", look=st.get("medium_line") or "")
        try:
            now = SR.still_builds(root, p, b["id"], runner) if b.get("kind") == "still" and b.get("id") in p["shots"] else None
            return PM.accept(p, b.get("kind"), b["id"], b.get("text"), recipe=b.get("recipe") or None, built=_built(p, b), meta=meta, now=now)
        except PM.OldBuild as e:  # 409 with `old_build`: the drawer reads the shot again and puts the refusal beside the press
            raise Stale(str(e), old_build=True) from None

    post("prompter/open", _prompter_open)  # reads only
    post("prompter/refine", lambda b: _background(_refine, b))  # the local AI can take a minute: off the event loop. It returns text; it never queues.
    # `warnings` (optional): what the refine said about this wording (its answer's `warnings`); they stay with the accepted prompt
    post("prompter/accept", lambda b: RUNS.change(root, b["name"], lambda p: _accept(p, b)))
    post("prompter/undo", lambda b: RUNS.change(root, b["name"], lambda p: PM.undo(p, b.get("kind"), b["id"], recipe=b.get("recipe") or None)))

    # Kept words (plan section 25, step 5c). Use the fields instead: the shot's kept prompt goes into its history, marked
    # set aside, and H3 reads the words built from the fields; Undo (prompter/undo) brings it back. The page sends when the
    # prompt it showed was accepted (`at`): another one is never set aside. The press is the owner's choice of what H3
    # reads for this one shot, and changes nothing a prompt is built from, so it is not one of the GUARDED routes.
    # Only what the page offers is taken: a kept prompt H3 reads now (not a stale one, not your wording written by hand:
    # nothing else is moved), named by `at`.
    def _set_aside(p, b):
        kind, sid = b.get("kind"), b.get("id")
        if kind not in ("clip", "still") or sid not in p["shots"]:
            raise ValueError(PM.ASIDE_SHOTS_ONLY)
        if not isinstance(b.get("at"), str):
            raise ValueError(ASIDE_WHICH)
        raw = PM.slot(p, kind, sid).get("accepted")
        if not raw:
            raise ValueError(PM.NOTHING_ASIDE)
        if str(raw.get("at") or "") != b["at"]:  # 409: the page reads Kept words again
            raise Stale(PM.ASIDE_MOVED)
        f = SR.forces(root, b["name"], runner, p, sid).get(kind)
        if SR.by_hand(raw) or not f or f["source"] != "prompter":
            raise ValueError(ASIDE_NOT_USED)
        return PM.set_aside(p, kind, sid, at=b["at"])

    post("prompter/set_aside", lambda b: RUNS.change(root, b["name"], lambda p: _set_aside(p, b)))
    # Set them aside (plan section 25, step 6): a draft of words Direct every shot left in Edit the shot is marked set
    # aside, never deleted. It changes no field and no prompt, so it is not one of the GUARDED routes.
    post("shot/words_aside", lambda b: {"draft": RUNS.change(root, b["name"], lambda p: WD.set_aside(p, b.get("id"), b.get("draft")))})

    def _kept_words(b):
        """Put its words in the boxes: the words of the shot's kept clip prompt, with every sentence the app writes taken
        out (keptwords.into_boxes). Reads only: the page puts them in the boxes, unsaved."""
        p = PR.load(root, b["name"])
        sid = b.get("id")
        if sid not in p["shots"]:
            raise ValueError("There is no such shot.")
        acc = PM.accepted(p, "clip", sid)
        if not acc:
            raise ValueError(KW.NONE)
        if acc["stale"]:
            raise ValueError(KW.STALE)
        return KW.into_boxes(p, sid)

    post("shot/kept_words", lambda b: _background(_kept_words, b))  # reads only
    post("prompter/style", lambda b: {"style": RUNS.change(root, b["name"], lambda p: (STY.find(_lib(), b["style"]) if b.get("style") else None) and None
                                                             or PM.set_style(p, b.get("style"), b.get("variant") or "", b.get("kind") or None, b.get("id") or None))})
    post("prompter/style_save", lambda b: {"style": STY.save(styles_user, b.get("fields") or {}, slug=b.get("slug") or None, based_on=b.get("based_on") or None, root=cfg.get("styles_root"))})
    post("prompter/style_reset", lambda b: {"style": STY.reset(styles_user, b["slug"], root=cfg.get("styles_root"))})
    post("library/upload", lambda b: {"version": RUNS.upload(root, b["name"], b["id"], b.get("filename"), b.get("data"))})
    post("library/set_look", lambda b: _background(filmset.save, root, b))
    post("library/set_depth", lambda b: _background(set_depth.resolve, root, b))
    post("library/set_surfaces", lambda b: _background(set_surfaces.resolve, root, b))
    get("shot/set_frame", lambda q: filmset.frame_info(PR.load(root, q["name"]), q))
    post("library/run", lambda b: _started(RUNS.start(root, b["name"], runner, b)))
    # a place's set: a new angle by turning the camera (one press, one picture; the page sends the confirm word)
    post("library/turn", lambda b: _started(RUNS.turn(root, b["name"], runner, b)))

    post("library/wide", lambda b: _started(RUNS.wide(root, b["name"], runner, b)))
    # a three-view sheet of a person or a thing (one press, one picture, a draft; the page sends the confirm word) and its card: a dry run
    post("library/sheet", lambda b: _started(RUNS.sheet(root, b["name"], runner, b)))
    get("library/sheet_plan", lambda q: _background(lambda: RUNS.sheet_card(root, q.get("name", ""), runner, q.get("id", ""))))
    # the six-panel character sheet: one still from the H3 reference model (refsheet.py), a version of the same sheet item.
    # One press, one run, a draft; the page sends the Library picture's confirm word. Its card is a dry run, and a GET.
    post("library/charsheet", lambda b: _started(RSH.start(root, b["name"], runner, b)))
    get("library/charsheet_plan", lambda q: _background(lambda: RSH.card(root, q.get("name", ""), runner, q.get("id", ""),
                                                                         layout=q.get("layout") or None, quality=q.get("quality") or "fast")))
    # Move the camera: a place from another spot round it (one press, one picture; the page sends the confirm word)
    post("library/move", lambda b: _started(RUNS.move(root, b["name"], runner, b)))
    # its card: a dry run; nothing is saved and nothing queues. A word not on the lists comes back as `blocked`, in plain words.
    get("library/move_plan", lambda q: _background(lambda: RUNS.move_card(root, q.get("name", ""), runner, q.get("id", ""),
                                                                          {k: q.get(k) for k in ("direction", "height", "distance") if q.get(k)})))
    # Views of this place: one H3 reference clip half way round the place, cut into four draft views (one press, one clip;
    # the page sends the clip's confirm word). Its card is a dry run, and a GET, so the interface check can open it.
    post("library/views", lambda b: _started(PVW.start(root, b["name"], runner, b)))
    get("library/views_plan", lambda q: _background(lambda: PVW.card(root, q.get("name", ""), runner, q.get("id", ""),
                                                                     side=q.get("side") or "right", quality=q.get("quality") or "preview")))

    @routes.get("/ads/api/library/wide_plan")
    async def ads_library_wide_plan(request):
        """What making a place's wide view would do: a dry run; nothing is saved and nothing queues."""
        try:
            q = request.query
            return _ok(RUNS.wide_card(root, q.get("name", ""), runner, q.get("id", ""), q.get("differs") if "differs" in q else None))
        except Exception as e:
            return _err(e, route="library/wide_plan")

    @routes.get("/ads/api/library/turn_plan")
    async def ads_library_turn_plan(request):
        """What turning the camera would do: a dry run; nothing is saved and nothing queues."""
        try:
            q = request.query
            try:
                yaw = float(q.get("yaw") or 0)
            except ValueError:
                raise ValueError("The angle to turn to has to be a number of degrees.") from None
            return _ok(RUNS.turn_card(root, q.get("name", ""), runner, q.get("id", ""), yaw, q.get("differs") if "differs" in q else None))
        except Exception as e:
            return _err(e, route="library/turn_plan")
    def _sync(name):
        out = RUNS.sync(root, name, runner)
        st = rain.status(name)  # a rain run has no prompt in ComfyUI: its per cent is the worker's
        if st and st.get("status") == "running" and st.get("run") and st.get("total"):
            out["live"][st["run"]] = round(100 * st.get("done", 0) / st["total"])
        return out

    post("runs/sync", lambda b: _background(_sync, b["name"]))  # finishing a picture takes seconds: off the event loop

    def _actions(q):
        """What each character is doing in a Location-and-characters picture: {item id: words}, sent as JSON in the query."""
        try:
            d = json.loads(q.get("actions") or "{}")
            return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else None
        except ValueError:
            return None

    def _framing(q):
        """A Location and characters picture's frame (JSON), Blocking's tick (placed=1) and who Make all added by name
        (a comma list), as the run card's page sends them, for RUNS.dry_run and RUNS.check."""
        try:
            frame = json.loads(q.get("frame") or "null")
        except ValueError:
            frame = None
        return {"frame": frame if isinstance(frame, dict) else None, "placed": q.get("placed") == "1",
                "added": [x for x in q.get("added", "").split(",") if x] or None}

    @routes.get("/ads/api/library/plan")
    async def ads_library_plan(request):
        """The run card for a recipe: prompt, pictures going in, engine, minutes, the seed's note. A dry run; never queues."""
        try:
            q = request.query
            angle = {k: q[k] for k in ("direction", "height", "distance") if q.get(k)}
            d = RUNS.dry_run(root, q.get("name", ""), runner, q.get("id", ""), q.get("recipe", ""), parent=q.get("parent") or None,
                             change=q.get("change", ""), angle=angle or None, new_design=q.get("new_design") == "1", engine=q.get("engine") or None,
                             keep_detail=q.get("keep_detail") != "0", refs=[x for x in q.get("refs", "").split(",") if x], actions=_actions(q), seed=q.get("seed") or None,
                             **_framing(q))
            return _ok(d)
        except Exception as e:
            return _err(e, route="library/plan")

    @routes.get("/ads/api/library/check")
    async def ads_library_check(request):
        """Does the engine's host accept this run? Builds and validates the graph only; never queues."""
        try:
            q = request.query
            body = {"id": q.get("id", ""), "recipe": q.get("recipe", ""), "parent": q.get("parent") or None, "change": q.get("change", ""),
                    "new_design": q.get("new_design") == "1", "engine": q.get("engine") or None, "seed": q.get("seed") or 1, "keep_detail": q.get("keep_detail") != "0",
                    "angle": {k: q[k] for k in ("direction", "height", "distance") if q.get(k)} or None, "refs": [x for x in q.get("refs", "").split(",") if x], "actions": _actions(q), **_framing(q)}
            return _ok(await RUNS.check(root, q.get("name", ""), runner, body))
        except Exception as e:
            return _err(e, route="library/check")

    @routes.get("/ads/api/library/recipes")
    async def ads_library_recipes(request):
        try:
            p = PR.load(root, request.query.get("name", ""))
            it = p["library"][request.query.get("id", "")]
            skip = {"region"}  # a region fix has its own painted box; Move the camera has its own dialog (recipes.OWN_PANEL)
            return _ok({"recipes": [{"id": r, "label": RC.RECIPES[r][4], "needs_parent": RC.RECIPES[r][1]} for r in RC.recipes_for(it["kind"]) if r not in skip],
                        "relatives": RC.relatives(p, it["id"])})
        except Exception as e:
            return _err(e, route="library/recipes")

    get("engines", lambda q: _background(API.engines_overview, runner))  # what can make pictures and clips now (ideogram and pi-H3 included); reads only

    @routes.get("/ads/api/projects")
    async def ads_projects(request):
        try:
            # studio_bin: how many whole films are in the Studio's bin (the Projects page shows its Bin button when there are any)
            return _ok({"projects": API.projects(root), "studio_bin": len(BIN.list_studio_bin(root)["entries"])})
        except Exception as e:
            return _err(e, route="projects")

    @routes.get("/ads/api/project")
    async def ads_project(request):
        try:
            name = request.query.get("name", "")
            # plan_waiting: a paid plan that waits in the project's folder (a light look; story/held_plan builds it). planning: one is being written now.
            view = await _background(API.view, root, name)  # loads the project, lints it and reads the run logs: off the event loop
            pref=LA.preferences(cloud) if cloud and cfg.get("local_infer") else {}
            return _ok(dict(view, cloud=_public(), local_model="Adaptive Qwen" if pref.get("adaptive") and pref.get("model")!=LA.AD.AUTO else pref.get("model"),
                            director_models=multi_director.inventory(),director_profiles=LA.AD.installed() if cfg.get("local_infer") else [],
                            making=line.status(name), directing=director.status(name), clip_queue=clips.status(name),
                            production={"status": "running"} if production.busy(name) else None,
                            plan_waiting=AP.waiting(root, name), planning=AP.is_planning(root, name)))
        except Exception as e:
            return _err(e, route="project")

    post("project/new", lambda b: {"name": API.create(root, b.get("name", ""), title=b.get("title", ""), aspect=b.get("aspect") or "9:16")["name"]})

    # ---- changing a film after something is made for it (project.insert_shot, set_uses, set_first), a copy of a film
    # (api.copy_project) and bringing an older plan up to date (upgrade.py). Words and files only: none of these makes
    # a picture, starts a run or sends a paid request.
    def _who(b, fn):
        """Change who is in a shot, but not while that shot's still or clip is being made: it would arrive made for the shot as it was."""
        with PR.locked(root, b["name"]):
            RUNS.not_while_making(root, b["name"], b["id"], then="Wait until it has arrived, then change who is in the shot.")
            return _guarded(b, fn)

    def _uses(p, b):
        if "first" in b:  # the dialog sends both: one change and one save, so the film is never between the two
            return PR.set_uses(p, b["id"], b["items"], force=bool(b.get("force")), first=b["first"])
        return PR.set_uses(p, b["id"], b["items"], force=bool(b.get("force")))

    def _copy(b):
        name = b["name"]
        busy = ("Make all is working on this film" if (line.status(name) or {}).get("status") == "running" else "Direct every shot is working on this film" if (director.status(name) or {}).get("status") == "running"
                else "This film is being planned" if AP.is_planning(root, name) else "This film is being exported" if exporter.status(name).get("state") == "running" else "")
        if busy:
            raise ValueError(f"{busy}. Wait until that has ended, then make the copy.")
        return {"copy": API.copy_project(root, name, b.get("new_name", ""), b.get("title"))}

    def _upgrade(b):
        choices = b["choices"]
        with PR.locked(root, b["name"]):
            if isinstance(choices, dict) and choices.get("first"):  # a still that arrived afterwards would have been made for the shot as it was
                RUNS.not_while_making(root, b["name"], then="Wait until it has arrived, then bring the film up to date.")
            # choices of another shape are refused in UP.apply, in a sentence. One press can rewrite every shot's list: a
            # dated copy of the film as it was is always left, whatever the ten-minute rule of a save says, and the answer
            # names it (the file on disk is still the film before the press). It is made once the change has been asked
            # about (Phase 2, step 2), so a press that is asked about first leaves no copy behind.
            def keep(done):
                done["backup"] = PR.backup(root, b["name"])
            return {"done": _guarded(b, lambda p: UP.apply(p, choices), then=keep)}

    def _storyboard(b):
        name = b["name"]
        if _busy_or_rain(name):
            raise ValueError("Wait for the current job to finish before changing the storyboard.")

        def change(p):
            if b.get("rev") != p["rev"]:
                raise Stale("The storyboard changed. Review the refreshed shots before editing again.")
            return PR.storyboard_edit(p, b["id"], b.get("step"), b.get("length_s"))

        return _replan(b, change)

    post("shot/storyboard", _storyboard)
    post("shot/insert", lambda b: _guarded(b, lambda p: PR.insert_shot(p, b["after"], b.get("fields"))))
    post("shot/uses", lambda b: _who(b, lambda p: _uses(p, b)))
    post("shot/first", lambda b: {"first": _who(b, lambda p: PR.set_first(p, b["id"], b["items"])).get("first")})  # items: a list, or null for everyone
    post("project/copy", lambda b: _background(_copy, b))  # copies the folder: off the event loop. The original is only read.

    # ---- the bin (trash.py). Every delete is the owner's press on a dialog that said what goes; it goes to a bin it can
    # be restored from. Only Empty the bin, with the typed word EMPTY, removes files for good. Refused while the film is
    # busy (Make all, Direct every shot, a plan, an export, a copy): they read or write what a delete would move.
    def _busy(name):
        if cinematic.busy(name):
            return "A cinematic render is running"
        if blender_stage.busy(name):
            return "Blender is rendering this film"
        if characters.busy(name):
            return "Character Identity is rendering"
        if development.busy(name):
            return "Visual development is running"
        if marked_loop.busy(name):
            return "The Director is correcting a marked image"
        if quality_loop.busy(name):
            return "Visual quality review is running"
        if POST.busy(name):
            return "Post-production is running"
        if production.busy(name):
            return "Production is running"
        if clips.busy(name):
            return "The clip queue is running"
        return ("Make all is working on this film" if (line.status(name) or {}).get("status") == "running"
                else "Direct every shot is working on this film" if (director.status(name) or {}).get("status") == "running"
                else "This film is being planned" if AP.is_planning(root, name)
                else "This film is being exported" if exporter.status(name).get("state") == "running"
                else "This film is being copied" if API.copying_from(name) else "")

    def _busy_or_rain(name):
        return RR.busy_words(rain.status(name)) or _busy(name)   # rain's words for rain, the light's while Weather and light draws

    def _calm(name, fn):
        def go():
            busy = _busy_or_rain(name)
            if busy:
                raise ValueError(f"{busy}. Wait until that has ended, then try again. Nothing was moved.")
            return fn()
        return _background(go)

    def _binned(b, shapes, fn):
        """A Bin route that asks first (Phase 2, step 2). The Bin takes no fn(p): `shapes()` works out the film as it is
        and as the press would leave it (the shots it takes out, the `uses` it empties or fills again) before anything
        moves, and the drops come from those. When the press would be refused anyway (`shapes` raises or gives None),
        nothing is asked: `fn` refuses it in its own sentence."""
        def go():
            with PR.locked(root, b["name"]):  # the look and the move are one step: nothing changes the film in between
                use = b.get("use") or None
                if use != "fields" or b.get("seen") is not None:  # Change it: asked again only when the band grew (SR.ask)
                    try:
                        got = shapes()
                    except (KeyError, ValueError, TypeError, OSError):
                        got = None
                    if got:
                        SR.ask(root, b["name"], runner, got[0], got[1], use, seen=b.get("seen"))
                return fn()
        return _calm(b["name"], lambda: _asking(go))

    def _deleting(b, kind, fn, **a):
        def shapes():
            BIN.check_confirm(b.get("confirm"), BIN.WORD)  # no confirm word: nothing is asked, and fn refuses it in its own sentence
            return BIN.shapes(root, b["name"], kind, **a)
        return _binned(b, shapes, fn)

    def _same(b):
        """put_back writes no project.json (the save it returns files for never happened, or happened already): the film
        after it is the film before it, so it cannot stop words being used. It is asked about like the others all the same."""
        p = PR.load(root, b["name"])
        return p, p

    _n = lambda b: b["n"]
    post("bin/item", lambda b: _deleting(b, "item", lambda: BIN.delete_item(root, b["name"], b["id"], b.get("confirm")), id=b["id"]))
    post("bin/version", lambda b: _deleting(b, "version", lambda: BIN.delete_version(root, b["name"], b["id"], _n(b), b.get("confirm"), bool(b.get("accept_none"))),
                                            id=b["id"], n=_n(b), accept_none=bool(b.get("accept_none"))))
    post("bin/scene", lambda b: _deleting(b, "scene", lambda: BIN.delete_scene(root, b["name"], b["scene"], b.get("confirm")), scene=b["scene"]))
    post("bin/shot", lambda b: _deleting(b, "shot", lambda: BIN.delete_shot(root, b["name"], b["id"], b.get("confirm")), id=b["id"]))
    post("bin/take", lambda b: _deleting(b, "take", lambda: BIN.delete_take(root, b["name"], b["id"], _n(b), b.get("confirm"), unkeep=bool(b.get("unkeep"))),
                                         id=b["id"], n=_n(b), unkeep=bool(b.get("unkeep"))))
    post("bin/still", lambda b: _deleting(b, "still", lambda: BIN.delete_still(root, b["name"], b["id"], _n(b), b.get("confirm"), unapprove=bool(b.get("unapprove"))),
                                          id=b["id"], n=_n(b), unapprove=bool(b.get("unapprove"))))
    post("bin/restore", lambda b: _binned(b, lambda: BIN.restore_shapes(root, b["name"], b["entry"]), lambda: BIN.restore(root, b["name"], b["entry"])))
    post("bin/put_back", lambda b: _binned(b, lambda: _same(b), lambda: BIN.put_back(root, b["name"], b["entry"])))
    post("bin/empty", lambda b: _calm(b["name"], lambda: BIN.empty(root, b["name"], b.get("entries"), b.get("confirm"))))
    post("project/delete", lambda b: _calm(b["name"], lambda: BIN.delete_project(root, b["name"], b.get("confirm"))))
    post("studio_bin/restore", lambda b: _background(BIN.restore_project, root, b["entry"]))
    post("studio_bin/empty", lambda b: _background(BIN.empty_studio, root, b.get("entries"), b.get("confirm")))
    get("bin", lambda q: _background(BIN.list_bin, root, q.get("name", "")))
    get("bin/preview", lambda q: _background(lambda: BIN.preview(root, q.get("name", ""), q.get("kind", ""), **{k: q[k] for k in ("id", "n", "scene") if k in q})))
    get("studio_bin", lambda q: _background(BIN.list_studio_bin, root))
    get("project/delete_preview", lambda q: _background(BIN.project_preview, root, q.get("name", "")))
    get("project/upgrade", lambda q: {"proposal": UP.proposal(PR.load(root, q.get("name", "")))})  # reads only
    post("project/upgrade", _upgrade)

    # ---- Add rain (ads/rainrun.py). CPU only, in its own process; never while ComfyUI renders. The card and the map's frame only
    # read; a preview writes one cache picture; a run starts only with the confirm word RAIN and lands as a new draft take.
    rain = cfg.get("rain_jobs") or RR.Jobs()
    RR.sweep(root, rain)  # a run a crash or a restart left out must not go on blocking its film
    _rain_busy = lambda: RR.host_busy(runner)

    def _rain_card(q):
        RR.reap(root, q.get("name", ""), rain)
        return {"card": RR.card(root, q.get("name", ""), q.get("id", ""), q.get("n", ""), runner, rain, _busy)}

    def _rain_status(q):
        RR.reap(root, q.get("name", ""), rain)
        return {"job": rain.status(q.get("name", ""))}

    get("shot/rain_card", lambda q: _background(_rain_card, q))
    get("shot/rain_status", lambda q: _background(_rain_status, q))
    get("shot/rain_gate", lambda q: _background(lambda: RR.gate_view(root, q.get("name", ""), q.get("id", ""), q.get("n", ""), runner, rain, _busy)))  # and the take's cut
    get("shot/rain_suggest", lambda q: _background(lambda: RR.suggest(root, q.get("name", ""), q.get("id", ""), q.get("n", ""), q.get("key") or None, lambda: RR.gate(root, q.get("name", ""), runner, rain, _busy))))
    get("shot/rain_camera", lambda q: _background(lambda: {"camera": RR.camera_view(root, q.get("name", ""), q.get("id", ""), q.get("n", ""), q.get("key") or None)}))
    post("shot/rain_map", lambda b: _background(lambda: {"map": RR.set_map(root, b["name"], b["id"], b["n"], b.get("map"))}))
    post("shot/rain_preview", lambda b: _background(lambda: {"job": rain.preview(root, b["name"], b["id"], b["n"], b, runner, _busy)}))
    post("shot/rain_preview5", lambda b: _background(lambda: {"job": rain.preview5(root, b["name"], b["id"], b["n"], b, runner, _busy)}))   # Weather and light: five frames
    post("shot/rain_run", lambda b: _background(lambda: {"job": rain.start(root, b["name"], b["id"], b["n"], b, runner, _busy)}))
    post("shot/rain_stop", lambda b: _background(lambda: {"job": rain.stop(b["name"])}))

    @routes.get("/ads/api/shot/rain_frame")
    async def ads_rain_frame(request):
        try:
            q = request.query
            path = await _background(RR.frame_file, root, q.get("name", ""), q.get("id", ""), q.get("n", ""), q.get("at") or 0, _rain_busy, q.get("full", ""))
            return web.FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})
        except Exception as e:
            return _err(e, route="shot/rain_frame")

    @routes.get("/ads/api/shot/rain_preview_file")
    async def ads_rain_preview_file(request):
        try:
            q = request.query
            return web.FileResponse(RR.preview_path(root, q.get("name", ""), q.get("file", "")), headers={"Cache-Control": "no-store"})
        except Exception as e:
            return _err(e, route="shot/rain_preview_file")

    @routes.get("/ads/api/old_projects")
    async def ads_old_projects(request):
        try:
            return _ok({"old": API.old_projects(old_dir)})
        except Exception as e:
            return _err(e, route="old_projects")

    post("import", lambda b: {"report": API.import_old(root, old_dir, b.get("file", ""), b.get("name", ""), resolve)})  # a copy: the old file is only read

    @routes.get("/ads/api/media")
    async def ads_media(request):
        try:
            q = request.query
            if q.get("w"):  # a small preview: found by name when it exists, made off the event loop when it does not (decode, resize, save)
                path = await _background(API.thumb_path, root, q.get("project", ""), q.get("path", ""), q["w"])
            else:
                path = API.media_path(root, q.get("project", ""), q.get("path", ""))
            return web.FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})
        except Exception as e:
            return _err(e, route="media")

    @routes.get("/ads/api/runs")
    async def ads_runs(request):
        try:
            return _ok(API.runs(root, request.query.get("name", "")))
        except Exception as e:
            return _err(e, route="runs")

    return routes
