import asyncio
import pytest
from ads import production as A, project as P, links as L
from test_ads_m5 import _film, _png, Runner


def fixture(tmp_path):
    root = str(tmp_path / "projects")
    p = _film(root, tmp_path, joins=("cut",)*3)
    runner = Runner(str(tmp_path / "out"))
    service = A.Production(root, runner, every=.001)
    body = dict(name="joins", created=p["created"], rev=p["rev"], mode="autonomous", confirm="START_AUTONOMOUS")
    return service, body


def test_border_check_preserves_artwork(tmp_path):
    from PIL import Image
    path = tmp_path / "frame.png"
    im = Image.new("RGB", (192, 320), "gray")
    im.paste("darkgreen", (0, 36, 192, 284))
    im.save(path)
    original = path.read_bytes()
    assert "top and bottom" in A.border_warning(path)[0]
    assert path.read_bytes() == original
    im.paste("red", (0, 0, 96, 320))
    im.save(path)
    assert A.border_warning(path) == []


def test_explicit_mode_and_revision(tmp_path):
    service, body = fixture(tmp_path)
    for fields, error in [({"confirm":""}, PermissionError), ({"mode":"manual"}, PermissionError),
                          ({"rev":0}, P.Conflict), ({"visual":True}, ValueError)]:
        with pytest.raises(error):
            asyncio.run(service.start(dict(body, **fields)))
    assert not service.task


@pytest.mark.parametrize("case", ["assisted", "autonomous", "warn", "pause", "edit", "failure", "motion"])
def test_stages_and_safeguards(tmp_path, monkeypatch, case):
    service, body = fixture(tmp_path)
    rendered = []
    if case == "motion":
        from ads import continuity_review as M
        body["motion_review"] = True
        monkeypatch.setattr(M,"motion",lambda *a: dict(marks=[dict(frame=12,reason="One-frame reversal")]))
    if case == "assisted":
        body.update(mode="assisted", confirm="START_ASSISTED")

    async def render(name, p, row, job):
        sid = row["id"]
        rendered.append(sid)
        if case == "failure":
            raise ValueError("Host unavailable")
        t = P.add_take(service.root, p, sid, _png(tmp_path / (sid+".mp4"), (20, 22, 23)),
                       inputs=L.clip_inputs(p, sid), seed=42)
        t.update(frames=124, width=1080, height=1920, audio=True)
        P.save(service.root, p)
        job["rev"] += 1
        if case == "pause":
            service.stop(name)
        if case == "edit":
            P.save(service.root, p)
        return t["n"]

    monkeypatch.setattr(service, "_render", render)
    monkeypatch.setattr(A, "review", lambda *a: ["Continuity"] if case=="warn" else [])
    monkeypatch.setattr(A.CUT, "export_film", lambda *a, **k: dict(file="media/exports/check.mp4", **k["size"]))

    async def go():
        await service.start(body)
        with pytest.raises(ValueError):
            await service.start(body)
        await service.task
    asyncio.run(go())
    job = service.status("joins")
    p = P.load(service.root, "joins")
    restored = A.Production(service.root, service.runner).status("joins")
    assert restored["status"] == job["status"]
    assert restored["rev"] == job["rev"]
    if case == "autonomous":
        assert job["status"]=="done", job
        assert rendered==["S01","S02","S03"]
        assert p["cut"]["exports"][-1]["height"]==1920
        assert all(sh["kept"]==1 for sh in p["shots"].values())
    else:
        assert rendered==["S01"]
        assert not p["shots"]["S01"].get("kept")
        assert job["status"]==("failed" if case in ("edit","failure") else "review")
        assert not p["cut"].get("exports")
        if case != "failure":
            assert any(r["state"]=="draft" for r in A.steps(p))
            with pytest.raises(ValueError, match="Review existing"):
                asyncio.run(service.start(dict(body, rev=p["rev"])))


def test_incomplete_dashboard_recovers_as_paused(tmp_path):
    service, body = fixture(tmp_path)
    service._checkpoint("joins", dict(status="running", **body))
    restored = A.Production(service.root, service.runner)
    assert restored.status("joins")["status"] == "paused"
    assert not restored.busy("joins")


def test_local_review_rejects_malformed_decision(tmp_path, monkeypatch):
    service, body = fixture(tmp_path)
    sample = tmp_path / "strip.jpg"
    from PIL import Image
    Image.new("RGB", (300, 180)).save(sample)
    monkeypatch.setattr(A.TC, "check", lambda *a, **k: dict(measured=True, lines=[], strip=dict(file="frame.jpg",frames=[0,24,48])))
    monkeypatch.setattr(A.TC, "strip_path", lambda *a: sample)
    with pytest.raises(ValueError, match="decision"):
        A.review(service.root, "joins", "S01", 1, lambda *args: {"issue":"false"})
    assert A.review(service.root, "joins", "S01", 1, lambda *args: ({"issue":True, "note":"Drift"}, {})) == ["Local AI · Drift"]
