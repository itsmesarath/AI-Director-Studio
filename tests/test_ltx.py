"""Offline LTX checks. No engine, sampler, queue, encoder or real media."""
import asyncio
import pytest

from ads import aiplan, project as P, shotruns as SR, links, ltx_graph as LG, runs, runlog, cut, video_profiles
from test_film_direction import drive, BRIEF


class Runner:
    clip_confirm = "QUEUE"
    missing = []

    def clip_profiles(self):
        return {key: dict(width=w, height=h, steps=steps, missing=self.missing, label=key)
                for key, w, h, steps in [("preview", 544, 960, 4), (LG.DEFAULT, 768, 448, 8), (LG.HD, 1280, 704, 11)]}


@pytest.fixture
def film(tmp_path):
    p = P.new("Road", aspect="16:9")
    aiplan.apply(p, aiplan.to_plan(p, drive(), BRIEF), BRIEF)
    P.save(tmp_path, p)
    return tmp_path, "Road", Runner()


def request(card):
    return dict(id="S01", count=4, seed=5, quality=card["quality"], sequence_key=card["sequence_key"],
                prediction_ack=card["prediction"]["key"])


@pytest.mark.parametrize("quality,passes", [(None, 1), (LG.HD, 2)])
def test_shared_timeline(film, quality, passes):
    card = SR.clip_dry_run(*film, "S01", count=4, quality=quality)
    assert card["quality"] == (quality or "ltx25") and not card["blocked"]
    assert card["clip_from"] == "text"
    assert (card["prompt"]["frames"], card["prompt"]["displayed"]) == (481, 480)
    text = card["prompt"]["text"]
    assert text.count("Cut to a ") == 2 and text.count("Without a cut") == 1
    assert "[Shot" not in text and "for 4 seconds" in text
    job, first, _ = SR._clip_job(*film, request(card), start=True)
    assert first is None
    for image in (first, "mock.png"):
        graph = LG.graph(job, image, "test")
        def nodes(kind):
            return [n["inputs"] for n in graph.values() if n["class_type"] == kind]
        assert len(nodes("SamplerCustomAdvanced")) == passes
        assert len(nodes("LTXVImgToVideoInplace")) == (passes if image else 0)
        assert [n["batch_index"] for n in nodes("ImageFromBatch")] == [0, 144, 288, 384]
        assert [n["length"] for n in nodes("ImageFromBatch")] == [144, 144, 96, 96]
        assert [n["start_index"] for n in nodes("TrimAudioDuration")] == [0, 6, 12, 16]
        assert [n["duration"] for n in nodes("TrimAudioDuration")] == [6, 6, 4, 4]
        assert len(nodes("SaveVideo")) == 4 and len(nodes("UNETLoader")) == 1
        assert all("H3" not in n["class_type"] for n in graph.values())


def test_guards(film):
    assert video_profiles.request("Draft a video prompt for S01", [])[1]["name"] == "LTX-2.5"
    card = SR.clip_dry_run(*film, "S01", count=4)
    body = request(card)
    with pytest.raises(PermissionError):
        asyncio.run(SR.start_clip(*film, body))
    with pytest.raises(ValueError, match="H3"):
        SR._clip_job(*film, dict(body, ltx_prompt="[Shot 1] slides"))
    with pytest.raises(ValueError, match="end of the film"):
        SR.clip_dry_run(*film, "S04", count=2)
    assert SR.clip_dry_run(*film, "S03")["blocked"]
    job, _, _ = SR._clip_job(*film, dict(body, ltx_prompt="A white coupe drifts."))
    assert job["prompt_edited"] and job["prompt"] == "A white coupe drifts."
    root, name, runner = film
    p = P.load(root, name)
    p["shots"]["S04"]["cuts"][0]["action"] = "The car slows down"
    P.save(root, p)
    with pytest.raises(P.Conflict):
        SR._clip_job(*film, body)
    runner.missing = ["encoder"]
    assert "encoder" in SR.clip_dry_run(*film, "S01")["blocked"]


def test_approved_opening(tmp_path):
    from test_ads_m5 import _film
    root = str(tmp_path / "pr")
    _film(root, tmp_path)
    args = root, "joins", Runner()
    card = SR.clip_dry_run(*args, "S01")
    assert card["clip_from"] == "still" and not card["blocked"]
    job, first, _ = SR._clip_job(*args, dict(id="S01", sequence_key=card["sequence_key"]))
    assert (job["width"], job["height"]) == (448, 768)
    assert first and job["still"]["sha256"] == P.sha256_file(first)
    with open(first, "wb") as f:
        f.write(b"changed")
    with pytest.raises(ValueError, match="changed"):
        SR._clip_job(*args, dict(id="S01", sequence_key=card["sequence_key"]))


@pytest.mark.parametrize("opening", ["motion", "prev_refs"])
def test_atomic_import_and_retry(film, monkeypatch, opening):
    root, name, _ = film
    if opening == "prev_refs":
        p = P.load(root, name)
        p["shots"]["S03"].update(join="cut", clip_from="prev_refs")
        P.save(root, p)
    card = SR.clip_dry_run(*film, "S01", count=4)
    job, _, _ = SR._clip_job(*film, request(card))
    run = runlog.start(root, name, kind="clip", prompt_id="mock", **job)
    assert runs.making(root, name)["clip"] == {"S01", "S02", "S03", "S04"}
    files, facts = [], {}
    for i, row in enumerate(job["segments"], 1):
        path = root / f"mock_part{i:02d}_00001_.txt"
        path.write_text(row["id"])
        files.insert(0, str(path))
        facts[str(path)] = dict(width=768, height=448, frames=row["frames"], audio=True)
    def sync(paths):
        runs._bring_in(root, name, run, "clip", paths, None, 1)
    monkeypatch.setattr(SR, "clip_facts", lambda path: {})
    with pytest.raises(ValueError, match="Incomplete"):
        sync(files[1:])
    with pytest.raises(ValueError, match="ffprobe"):
        sync(files)
    monkeypatch.setattr(SR, "clip_facts", facts.get)
    with monkeypatch.context() as m:
        m.setattr(SR, "clip_facts", lambda path: dict(facts[path], audio=False))
        with pytest.raises(ValueError, match="audio"):
            sync(files)
    with monkeypatch.context() as m:
        def fail(*args, **kwargs):
            raise OSError("disk full")
        m.setattr(P, "save", fail)
        with pytest.raises(OSError, match="disk full"):
            sync(files)
    assert all(not sh["takes"] for sh in P.load(root, name)["shots"].values())
    sync(files)
    sync(files)
    p = P.load(root, name)
    for i, sid in enumerate(P.film_order(p), 1):
        take, = p["shots"][sid]["takes"]
        assert take["provenance"]["sequence"]["part"] == i
        assert take["provenance"]["raw"] == files[-i]
        assert take["n"] == 1 and take["status"] == "draft"
        SR.take_action(p, sid, 1, "keep")
        state = links.clip_state(p, sid)
        assert state["state"] == "approved", state
    assert sum(cut.span(p, s)["out_f"] - cut.span(p, s)["in_f"] for s in P.film_order(p)) == 480
    P.save(root, p)
    continuation = SR.clip_dry_run(*film, "S03")
    assert not continuation["blocked"] and continuation["open_prev"]["frame"] == 143
