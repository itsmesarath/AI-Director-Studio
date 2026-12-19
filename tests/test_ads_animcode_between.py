from pathlib import Path
from PIL import Image
import pytest
from ads import animcode_between as B, animcode_director as D, project as P, vision26


@pytest.fixture
def setup(tmp_path,monkeypatch):
    p=P.new("Porch")
    P.save(tmp_path,p)
    media=Path(P.folder(tmp_path,p["name"]))/"media"
    media.mkdir(exist_ok=True)
    cut=dict(w=5,h=1,runs="AAAAAAAF",z=0,arm=True)
    ends=[]
    for i,name in enumerate(("a.png","b.png")):
        Image.new("RGB",(96,64),"black" if i else "white").save(media/name)
        actor=dict(name="Father",pins=dict(left=[20+10*i,38],right=[42+10*i,38]),cut=cut)
        ends.append(dict(file="media/"+name,actors=[actor]))
    def worker(job,runner):
        assert job["action"]=="animcode_between" and job["size"]==(96,64)
        for i in range(len(job["times"])):
            Image.new("RGB",job["size"],"grey").save(Path(job["folder"])/f"{i}.png")
        return dict(masks=[[cut] for _ in job["times"]],device="cpu")
    monkeypatch.setattr(vision26,"invoke",worker)
    return dict(name=p["name"],created=p["created"],confirm="INBETWEEN",ends=ends,count=3),media


def test_agent_command_is_a_review():
    r=D.propose(P.new("Test"),"AnimCode inbetween Notice to Glance with 3 drawings every 2 frames linear for Daughter",None,"",{})
    assert r["op"]=="poses" and r["between"] and r["pair"]=="Notice to Glance"
    assert (r["actor"],r["count"],r["spacing"],r["curve"])==("Daughter",3,2,"linear")
    assert "confirm" not in r
    assert D.propose(P.new("Test"),"AnimCode open AI Inbetweening",None,"",{})["between"]


def test_drawings_preserve_source_and_order(tmp_path,setup):
    b,media=setup
    before=(media/"a.png").read_bytes()
    result=B.generate(tmp_path,dict(b,curve="smooth"),None)
    drawings=result["drawings"]
    assert len({d["file"] for d in drawings})==3
    assert all((media.parent/d["file"]).is_file() for d in drawings)
    assert [d["actors"][0]["pins"]["left"][0] for d in drawings]==pytest.approx([21.562,25,28.438],abs=.001)
    assert all(d["actors"][0]["cut"]["arm"] for d in drawings)
    assert before==(media/"a.png").read_bytes()


def test_reject_bad_inputs_before_gpu(tmp_path,setup,monkeypatch):
    b,media=setup
    monkeypatch.setattr(vision26,"invoke",lambda *_:pytest.fail("Unexpected GPU work"))
    for override in [dict(confirm=""),dict(count=True),dict(count=5),dict(curve="bad"),dict(ends=[]),
                     dict(ends=[b["ends"][0]]*2)]:
        with pytest.raises(ValueError):
            B.generate(tmp_path,dict(b,**override),None)
    with pytest.raises(P.Conflict):
        B.generate(tmp_path,dict(b,created="expired"),None)
    b["ends"][1]["actors"][0]["name"]="Other"
    with pytest.raises(ValueError,match="Match"):
        B.generate(tmp_path,b,None)
    assert not (media/"animcode").exists()


def test_incomplete_worker_writes_no_media(tmp_path,setup,monkeypatch):
    b,media=setup
    monkeypatch.setattr(vision26,"invoke",lambda *_:dict(masks=[]))
    with pytest.raises(ValueError,match="Incomplete"):
        B.generate(tmp_path,b,None)
    assert not (media/"animcode").exists()


@pytest.mark.parametrize("bad_frame", [None, "bad-size", "broken"])
def test_worker_frames_validated_before_storing_any(tmp_path,setup,monkeypatch,bad_frame):
    b,media=setup
    def worker(job,runner):
        for i in [0,2]:
            Image.new("RGB",job["size"]).save(Path(job["folder"])/f"{i}.png")
        other=Path(job["folder"])/"1.png"
        if bad_frame=="bad-size":
            Image.new("RGB",(2,2)).save(other)
        elif bad_frame=="broken":
            other.write_bytes(b"partial")
        return {"device":"cpu","masks":[[b["ends"][0]["actors"][0]["cut"]]]*3}
    monkeypatch.setattr(vision26,"invoke",worker)
    with pytest.raises(ValueError,match="Incomplete"):
        B.generate(tmp_path,b,None)
    assert not (media/"animcode").exists()
