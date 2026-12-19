import contextlib
import json
from pathlib import Path
import pytest
from PIL import Image

from ads import visual_panel as V, project as P, conversation as C
from test_ads_visual import film


@pytest.fixture
def pair(film,monkeypatch):
    root,p,_=film
    still=p["shots"]["S02"]["still"]
    one=still["versions"][0]
    file=Path(root,p["name"],one["file"]).with_name("other.png")
    Image.new("RGB",(96,64),"orange").save(file)
    still["versions"].append(dict(one,n=2,file=str(file.relative_to(Path(root,p["name"]))).replace(chr(92),"/"),
                                  status="draft",sha256=P.sha256_file(file)))
    P.save(root,p)
    req=dict(shot="S02",source="still",version=1,alternate=2,compare="item:CH_KESARI")
    body=dict(name=p["name"],rev=p["rev"],created=p["created"],message="Check framing",director_mode="team",inspect=req)
    monkeypatch.setattr(V.MD,"decisions",lambda *a:dict(results=[dict(choice="framing",scores={"framing":.97})]))
    return root,body


def answer(pick):
    return dict(a="first view",b="second view",difference="a little darker",limit="outside the crop",pick=pick)


def test_independent_reviews_reverse_order_and_preserve_approvals(pair,monkeypatch):
    root,body=pair
    before=P.load(root,body["name"])
    seen=[]
    def first(system,prompt,schema,**kw):
        assert "versions" not in json.loads(prompt) and "media/" not in prompt
        seen.extend(kw["images"])
        return answer("B"),{"model":"local"}
    @contextlib.contextmanager
    def server(*args):
        def second(system,prompt,schema,images,**kw):
            assert images==[seen[1],seen[0],seen[2]]
            assert "first view" not in prompt
            return answer("A")
        yield second
    monkeypatch.setattr(V.MD,"sabi_server",server)
    r=C.suggest(root,body,[],first,"local")
    assert r["images"]==seen and len(seen)==3 and r["repair"]==""
    assert r["panel"]["focus"]=="framing" and r["panel"]["preferred"]==2
    assert [v["order"] for v in r["panel"]["reviews"]]==[[1,2],[2,1]]
    assert P.load(root,body["name"])==before


@pytest.mark.parametrize("extra",[{"alternate":1},{"alternate":True},{"version":True},{"frame":1},
    {"source":"clip"},{"alternate":99},{"compare":"item:../../outside"},{"compare":"shot:S01"}])
def test_bad_version_or_reference_fails_before_model(pair,extra,monkeypatch):
    root,body=pair
    body["inspect"].update(extra)
    monkeypatch.setattr(V.MD,"decisions",lambda *a:pytest.fail())
    with pytest.raises(ValueError):
        C.suggest(root,body,[],lambda *a,**kw:pytest.fail(),"local")


def test_failure_cannot_create_agreement(pair,monkeypatch):
    root,body=pair
    def fail(*args):
        raise RuntimeError("offline")
    monkeypatch.setattr(V.MD,"sabi_server",fail)
    monkeypatch.setattr(V.MD,"decisions",fail)
    result=C.suggest(root,body,[],lambda *a,**kw:answer("A"),"local")
    assert result["panel"]["preferred"] is None and result["panel"]["focus"] is None
    assert result["panel"]["reviews"][1]["error"]
    body["director_mode"]="studio"
    with pytest.raises(ValueError,match="Multi-model"):
        C.suggest(root,body,[],fail,"local")


@pytest.mark.parametrize("a,b,delta",[(1,2,43),(1,"unsure",12),("tie","tie",3),(2,2,0)])
def test_no_false_consensus(a,b,delta):
    assert V.reconcile([dict(pick=a),dict(pick=b)],delta)[0] is None


def test_unsupported_preference_is_not_a_vote():
    raw=dict(answer("B"),difference="No clear difference between boots.")
    row=V.normalize(raw,[3,5],"local")
    assert row["pick"]=="tie" and row["raw_pick"]==5
    assert V.reconcile([row,dict(pick=5)],1.75)[0] is None
    assert V.normalize(dict(answer("A"),b="first view"),[3,5],"local")["pick"]=="unsure"
    assert V.normalize(answer("B"),[3,5],"local")["pick"]==5


def test_threshold_and_mismatched_sizes(tmp_path):
    a,b=[tmp_path/(s+".png") for s in ("a","b")]
    Image.new("RGB",(2,1)).save(a)
    im=Image.new("RGB",(2,1),(12,0,0))
    im.putpixel((0,0),(0,0,13))
    im.save(b)
    assert V.change([a,b])==50
    Image.new("RGB",(1,1)).save(b)
    assert V.change([a,b]) is None
