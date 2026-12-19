"""Queue and film checks use local fixtures, never a GPU or a provider."""
import asyncio
import subprocess

import pytest

from ads import clipqueue as CQ, cut as CUT, filmcheck as FC, makeall as MA, project as PR
from test_ads_auto import Auto, _planned
from test_ads_m5 import Runner, _film
from test_ads_guard_routes import _calls


def setup_queue(tmp_path):
    root = str(tmp_path / "pr")
    p = _film(root, tmp_path, joins=("cut", "cut", "cut"))
    cards = [dict(id=s, quality="preview", confirm="QUEUE") for s in ("S01", "S02")]
    body = dict(name="joins", created=p["created"], rev=p["rev"], cards=cards, confirm="START_CLIP_QUEUE")
    return root, Runner(str(tmp_path / "out")), body


def test_default_clip_profile_and_explicit_final(tmp_path):
    from ads import clipgraph as CG, shotruns as SR
    root, r, body = setup_queue(tmp_path)
    profiles = r.clip_profiles()
    assert SR.clip_dry_run(root, "joins", r, "S01")["quality"] == "preview"
    hd = dict(CG.pih3_profile(profiles["preview"], 4),
              hd=dict(model=CG.HD_MODEL, width=1080, height=1920))
    r.clip_profiles = lambda: dict(profiles, pih3_1080=hd)
    card = SR.clip_dry_run(root, "joins", r, "S01")
    assert card["quality"] == "pih3_1080" and not card["blocked"]
    assert SR.clip_dry_run(root, "joins", r, "S01", "final")["profile"] == profiles["final"]
    p = PR.load(root, "joins")
    p["shots"]["S02"]["join"] = next(k for k, v in CUT.CARRY_FRAMES.items() if v)
    PR.save(root, p)
    for sid in ("S01", "S02"):
        assert SR.clip_dry_run(root, "joins", r, sid)["quality"] == "preview"


def test_queue_route_needs_every_confirmation_and_current_revision(tmp_path):
    root, r, body = setup_queue(tmp_path)
    partial = [body["cards"][0], dict(body["cards"][1], confirm="")]
    answers = _calls(root, r, tmp_path, [("clips/start", dict(body, **diff)) for diff in
        ({"confirm":""}, {"cards":partial}, {"rev":0}, {"cards":body["cards"]*2}, {"cards":[]})])
    assert [a[0] for a in answers] == [403,403,409,400,400]
    assert not r.started


@pytest.mark.parametrize("case", ["done", "stopped", "failed", "changed"])
def test_clip_queue_serial_no_retry(tmp_path, monkeypatch, case):
    root, r, body = setup_queue(tmp_path)
    if case == "done":
        from ads import clipgraph as CG
        profiles = r.clip_profiles()
        hd = dict(CG.pih3_profile(profiles["preview"], 4),
                  hd=dict(model=CG.HD_MODEL, width=1080, height=1920))
        r.clip_profiles = lambda: dict(profiles, pih3_1080=hd)
        body["cards"][0]["quality"] = "pih3_1080"
        body["cards"][1]["quality"] = "final"
    q = CQ.ClipQueue(.01)
    seen = []

    def sync(root, name, runner):
        # The real job was built and handed to the stand-in. Only its finish is simulated.
        run = CQ.RUNS.RL.read(root, name)[-1]
        if case == "done":
            assert run["quality"] == ("final" if seen else "pih3_1080")
            if not seen:
                assert (run["width"], run["height"]) == (1080, 1920)
        assert runner.started == len(seen) + 1
        seen.append(run["id"])
        if case == "changed":
            p = PR.load(root, name)
            PR.edit_shot(p, "S02", {"length_s": 6})
            PR.save(root, p)
        return {"runs": [dict(run, status="failed" if case == "failed" else "done", result={"n":1})]}

    monkeypatch.setattr(CQ.RUNS, "sync", sync)

    async def go():
        await q.start(root, "joins", r, body)
        with pytest.raises(ValueError, match="already running"):
            await q.start(root, "joins", r, body)
        if case == "stopped":
            while not r.started and not q.task.done():
                await asyncio.sleep(.001)
            q.stop("joins")
        await asyncio.wait_for(q.task, 10)
    asyncio.run(go())
    status = q.status("joins")
    assert status["status"] == ("failed" if case == "changed" else case), status
    assert r.started == (2 if case == "done" else 1)
    if case in ("stopped","failed"):
        assert status["items"][1]["state"] == "skipped"
    if case == "changed":
        assert "inputs changed" in status["error"]


def test_carried_clip_never_enters_batch(tmp_path):
    root, r, body = setup_queue(tmp_path)
    p = PR.load(root, "joins")
    PR.set_join(p, "S02", "motion")
    PR.save(root, p)
    with pytest.raises(ValueError, match="depends"):
        asyncio.run(CQ.ClipQueue().start(root, "joins", r, dict(body, rev=p["rev"])))
    assert not r.started


def test_picture_selection_is_exact_and_stale_lists_are_refused(tmp_path):
    root, p = _planned(tmp_path)
    r = Auto(str(tmp_path/"out"))
    line = MA.MakeAll(every=.01)
    async def go():
        for ids, rev in [(["CH_KESARI"], p["rev"]-1), (["sheet:CH_KESARI"], p["rev"]), (["CH_KESARI","missing"],p["rev"])]:
            with pytest.raises(ValueError, match="Library changed"):
                await line.start(root,"lamp",r,dict(ids=ids,rev=rev,confirm="GENERATE"))
        assert r.started == 0
        await line.start(root,"lamp",r,dict(ids=["CH_KESARI"],rev=p["rev"],confirm="GENERATE"))
        await line.lines["lamp"]["task"]
    asyncio.run(go())
    assert r.started == 1 and line.status("lamp")["status"] == "done"


@pytest.mark.skipif(not CUT.find_ffmpeg(), reason="needs ffmpeg")
def test_edges_read_the_actual_trim_and_refuse_missing_media(tmp_path):
    root, r, body = setup_queue(tmp_path)
    path = tmp_path / "pr" / "joins" / "media" / "edges.mp4"
    subprocess.run([CUT.find_ffmpeg(), "-v","error","-f","lavfi","-i","color=black:s=96x96:r=24:d=1",
        "-vf", "drawbox=color=white:t=fill:enable='between(n,6,12)'","-c:v","libx264",str(path)],check=True)
    t = {"file":"media/edges.mp4"}
    edge = FC.edges(root,"joins",t,{"in_f":6,"out_f":14})
    assert edge["frames"] == [6,13]
    assert edge["first"][0] > 98 and edge["last"][0] < 2
    assert FC.edges(root,"joins",{"file":"../missing.mp4"},{"in_f":0,"out_f":5}) is None
    with pytest.raises(PR.Conflict):
        FC.inspect(root,"joins","S01",0)
