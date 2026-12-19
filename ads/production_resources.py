"""Resource scheduling for one explicitly started film pass."""
import asyncio
import math
import os
import time

GIB=1024**3
MODES={"standard":0,"managed":0,"night4":4,"night8":8,"night12":12}
WAIT_SECONDS=600
POLL_SECONDS=3


class Pause(Exception):
    """Stop at a checkpoint, leaving media and approvals intact."""


def configure(job,body,runner):
    mode=body.get("resources","standard")
    if not isinstance(mode,str) or mode not in MODES:
        raise ValueError("Choose a resource mode from Produce film.")
    if mode=="standard":
        return
    if not callable(getattr(runner,"resource_snapshot",None)):
        raise ValueError("Resource monitoring is unavailable. Use Standard or restart the desktop service.")
    hours=MODES[mode]
    job["resources"]=dict(mode=mode,until=job["started"]+hours*3600 if hours else None,
                          waits=0,wait_seconds=0,releases=0,awake=False)
    # Keep every new shot and its immediate QC in script order. Group the extra
    # inspections of already kept clips before assembly to avoid interleaving
    # review-only work with the H3 queue. Never reorder the project's cut.
    rows=job["rows"]
    kept={r["id"] for r in rows if r["kind"]=="clip" and r["state"]=="approved"}
    later=[r for r in rows if r["kind"]=="check" and r["id"] in kept]
    if later:
        rows[:]=[r for r in rows if r not in later]
        pos=next(i for i,r in enumerate(rows) if r["kind"]=="export")
        rows[pos:pos]=later


def snapshot(runner,root):
    read=getattr(runner,"resource_snapshot",None)
    if not callable(read):
        return None
    try:
        data=read(root)
        for key in ("ram","disk","vram","total"):
            v=data.get(key)
            if type(v) not in (int,float) or not math.isfinite(v) or v<0:
                raise ValueError()
        if not data["total"] or data["vram"]>data["total"] or type(data.get("busy")) is not bool:
            raise ValueError()
        return data
    except Exception:
        return {"error":"Hardware readings unavailable"}


def awake(previous=None):
    """Request system wakefulness on the event-loop thread for a timed pass."""
    if os.name!="nt":
        return None
    import ctypes
    fn=ctypes.windll.kernel32.SetThreadExecutionState
    fn.argtypes=[ctypes.c_uint32]
    fn.restype=ctypes.c_uint32
    return fn(0x80000001 if previous is None else previous | 0x80000000)


def pressure(reading,stage):
    if reading["disk"]<4*GIB:
        raise Pause("Less than 4 GiB free on the project drive. Free some space before resuming.")
    gpu=stage in ("render","vision")
    if gpu and reading["busy"]:
        return "Waiting for the shared GPU",False
    if reading["ram"]<3*GIB:
        return "Waiting for 3 GiB of available RAM",not reading["busy"]
    if gpu:
        # Headroom, not a model fit guarantee. Check physical free bytes across
        # both hosts, without adding back ComfyUI's cached allocations.
        floor=min(reading["total"]*.5,(7 if stage=="render" else 6)*GIB)
        if reading["vram"]<floor:
            return f"Waiting for {floor/GIB:.1f} GiB of free GPU memory",True
    return "",False


class Schedule:
    def __init__(self,service,job):
        self.service=service
        self.job=job
        self.state=job.get("resources")
        self.previous=None

    def close(self):
        if self.previous:
            awake(self.previous)
            self.state["awake"]=False
            self.previous=None

    def limit(self):
        if self.job["stopping"]:
            raise Pause("Paused. Completed work is saved.")
        if self.state["until"] and time.time()>=self.state["until"]:
            raise Pause("Overnight time limit reached. Resume to continue the remaining steps.")

    async def before(self,row,stage,checkpoint,current):
        if not self.state:
            return
        state=self.state
        started=None
        released=False
        phase=row.get("phase") or row["title"]
        try:
            if stage=="render" and state["until"] and row["kind"]=="clip" and "minutes" not in row:
                from . import shotruns
                self.limit()
                card=await asyncio.to_thread(shotruns.clip_dry_run,self.service.root,current()["name"],
                                             self.service.runner,row["id"])
                row["minutes"]=card.get("minutes")
            while True:
                self.limit()
                data=await asyncio.to_thread(snapshot,self.service.runner,self.service.root)
                self.limit()
                current()  # Any wait can outlive an edit to the shot or the cut.
                if stage=="render" and state["until"] and (row.get("minutes") or 0)*60>state["until"]-time.time():
                    raise Pause(f"The estimated render time for {row['id']} exceeds the remaining window. Resume to continue.")
                state["reading"]=data
                if not data or data.get("error"):
                    reason,can_free="Waiting for hardware readings",False
                else:
                    if state["until"] and data.get("battery"):
                        raise Pause("Overnight production paused on battery power. Plug in and resume.")
                    reason,can_free=pressure(data,stage)
                if not reason:
                    if state["until"] and self.previous is None and os.name=="nt":
                        self.previous=awake()
                        if not self.previous:
                            raise Pause("Windows could not keep this computer awake. Review power settings.")
                        state["awake"]=True
                    row["phase"]=phase
                    return
                if started is None:
                    started=time.monotonic()
                    state["waits"]+=1
                if time.monotonic()-started>=WAIT_SECONDS:
                    raise Pause(reason+". Still unavailable after 10 minutes. Resume when ready.")
                row["phase"]=reason
                state["waiting"]=reason
                checkpoint()
                if can_free and not released:
                    released=True
                    free=getattr(self.service.runner,"release_idle_models",None)
                    if free:
                        try:
                            if await asyncio.to_thread(free):
                                state["releases"]+=1
                        except Exception:
                            # Cleanup is optional. Only fresh readings can clear the wait.
                            state["cleanup_warning"]="Could not release idle models."
                await asyncio.sleep(POLL_SECONDS)
        finally:
            state.pop("waiting",None)
            if started is not None:
                state["wait_seconds"]+=round(time.monotonic()-started,1)

