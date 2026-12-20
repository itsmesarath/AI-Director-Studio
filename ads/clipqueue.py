"""An explicitly started list of individually confirmed clips. Lives only for this server session."""
import asyncio

from . import project as PR
from . import links as LK
from . import runs as RUNS
from . import shotruns as SR


class ClipQueue:
    def __init__(self, every=2.0):
        self.every = every
        self.jobs = {}
        self.task = None

    def status(self, name):
        state = self.jobs.get(name)
        return {**state, "items": [dict(i) for i in state["items"]]} if state else None

    def busy(self, name):
        return (self.jobs.get(name) or {}).get("status") == "running"

    def stop(self, name):
        if self.busy(name):
            self.jobs[name]["stopping"] = True
        return self.status(name)

    async def start(self, root, name, runner, body):
        if body.get("confirm") != "START_CLIP_QUEUE":
            raise PermissionError("Confirm the clip queue before starting.")
        if self.task and not self.task.done():
            raise ValueError("A clip queue is already running on this server.")
        cards = body.get("cards")
        if not isinstance(cards, list) or not cards:
            raise ValueError("Add at least one clip from its run card.")
        p = PR.load(root, name)
        if body.get("rev") != p["rev"] or body.get("created") != p["created"]:
            raise PR.Conflict("The film changed. Refresh and add the clips again.")
        if any(RUNS.making(root, name).values()):
            raise ValueError("Wait for the current render to finish first.")
        items, requests, seen = [], [], set()
        for c in cards:
            if not isinstance(c, dict) or c.get("confirm") != getattr(runner, "clip_confirm", "QUEUE"):
                raise PermissionError("Every clip needs its own confirmation.")
            sid = c.get("id")
            if not isinstance(sid, str) or sid not in p["shots"] or sid in seen:
                raise ValueError("Choose each shot once.")
            if LK.carries(p, sid) or LK.opens_on_prev(p, sid):
                raise ValueError(f"{sid} depends on the previous clip. Render it separately.")
            if c.get("quality") not in ("preview", "final", "pih3_1080", "ltx25", "ltx25_hd") or str(c.get("count",1)) != "1":
                raise ValueError("Queue single clips only. Start native sequences on the clip card.")
            seen.add(sid)
            req = {key: c[key] for key in ("id", "confirm", "quality", "prompt", "built_sha","review_ack","prediction_ack","sequence_key","ltx_prompt","reference_mode","reference_sha") if key in c}
            req["seed"] = RUNS.seed_for(c)
            items.append({"id": sid, "quality": req["quality"], "seed": req["seed"], "state": "waiting"})
            requests.append(req)
        state = self.jobs[name] = {"status": "running", "items": items, "stopping": False, "error": ""}
        self.task = asyncio.create_task(self._run(root, name, runner, requests, state, p["rev"]))
        return self.status(name)

    async def _run(self, root, name, runner, requests, state, rev):
        loop = asyncio.get_running_loop()
        item = state["items"][0]
        try:
            # Freeze every job before the first start. Results of earlier clips can change the
            # revision, but may never silently change a later clip's approved inputs.
            frozen = []
            for item, req in zip(state["items"], requests):
                if state["stopping"]:
                    state["status"] = "stopped"
                    return
                item["state"] = "checking"
                job = await loop.run_in_executor(None, SR._clip_job, root, name, runner, dict(req,_queue_check=True))
                frozen.append(job)
                item["state"] = "waiting"
            if PR.load(root, name)["rev"] != rev:
                raise ValueError("The film changed during preparation. Review the shots again.")
            for item, req, expected in zip(state["items"], requests, frozen):
                if state["stopping"]:
                    state["status"] = "stopped"
                    return
                item["state"] = "rendering"
                run = await SR.start_clip(root, name, runner, req, expected=expected)
                item["run"] = run["id"]
                while True:
                    await asyncio.sleep(self.every)
                    data = await loop.run_in_executor(None, RUNS.sync, root, name, runner)
                    rec = next((r for r in data["runs"] if r["id"] == run["id"]), None)
                    if not rec:
                        raise ValueError("The run can no longer be found.")
                    if rec["status"] in ("queued", "running"):
                        continue
                    if rec["status"] != "done" or not rec.get("result"):
                        raise ValueError("The clip did not finish. See the run list for details.")
                    item.update(state="made", take=rec["result"].get("n"))
                    break
            state["status"] = "done"
        except Exception as e:
            item["state"] = "failed"
            reason = str(e) if isinstance(e, (ValueError, PR.Conflict)) else "Check the run list and server log."
            state.update(status="failed", error=f"{item['id']} stopped the queue. {reason}")
        finally:
            for row in state["items"]:
                if row["state"] == "waiting":
                    row["state"] = "skipped"

