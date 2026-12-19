"""Pure-code generation, scoped editing, review and model-free actions."""
import base64
import io
import json
import pytest
from PIL import Image
from ads import animcode_program as program, animcode_director as D, project as P, conversation

CODE="art.sky(['#334455','#556677']);circle(W*u,H/2,36,'orange');"


def request(msg,ctx=None,infer=None):
    return D.propose(P.new("Empty",aspect="16:9"),"AnimCode "+msg,infer,"test",ctx)


@pytest.mark.parametrize("msg,op",[("Open pure code","cinema"),("Review frames","inspectCode"),
                                   ("check rendered frames","inspectCode"),("Open Lantern Reach","lantern")])
def test_offline(msg,op):
    assert request(msg)["op"]==op


def test_from_empty_project(tmp_path):
    p=P.new("New")
    P.save(tmp_path,p)
    before=P.load(tmp_path,p["name"])
    def infer(system,user,schema,**kw):
        assert "images" not in json.loads(user)
        assert kw["planning"]
        return dict(title="Journey",beats=["A ball rolls."],code=CODE),{}
    body=dict(name=p["name"],created=p["created"],rev=p["rev"],
              message="AnimCode create a film from pure code for 7 seconds, 30 fps 720p landscape",
              animcode=dict(images=[dict(file="media/hidden.png")]))
    result=conversation.suggest(tmp_path,body,[],infer,"model")
    assert result["tool"]=="animcode" and result["op"]=="program"
    assert result["frames"]==210 and result["size"]==720 and result["aspect"]=="16:9"
    assert result["code"]==CODE and "images" not in result
    assert P.load(tmp_path,p["name"])==before


@pytest.mark.parametrize("bad",["const ctx=arguments[0];","fetch('outside')","cover(0);","window.location","Math.random()",""])
def test_corrects_invalid_output(bad):
    calls=[]
    def infer(system,user,schema,**kw):
        calls.append(json.loads(user))
        return dict(code=bad if len(calls)==1 else CODE)
    assert request("pure code, rolling ball",infer=infer)["code"]==CODE
    assert calls[1]["correction"]


def test_revision_uses_small_edits():
    def infer(system,user,schema,**kw):
        assert json.loads(user)["original"]==CODE
        return dict(explanation="Cooler",edits=[dict(find="'orange'",replace="'blue'")])
    r=request("Revise the color at 2 seconds.",dict(program=CODE,seconds=7,goal="Warm",title="Study"),infer)
    assert r["code"]==CODE.replace("orange","blue")
    assert r["revision"] and r["title"]=="Study" and r["frames"]==168


@pytest.mark.parametrize("hunks",[[],[dict(find=";",replace="")],[dict(find="abc",replace="b")],
        [dict(find="36",replace="36")],[dict(find="36",replace="9"),dict(find="36,",replace="")]])
def test_bad_edits(hunks):
    with pytest.raises(ValueError):
        program.patch_source(CODE,hunks)


def test_checks_pixels_only_when_requested():
    raw=io.BytesIO()
    Image.new("RGB",(300,100),"navy").save(raw,"JPEG")
    def vision(system,user,schema,**kw):
        assert json.loads(user)["brief"]=="Blue sky"
        assert Image.open(io.BytesIO(base64.b64decode(kw["images"][0]))).size==(300,100)
        return dict(observation="Blue",instruction="Add stars")
    reply=request("inspect frames",dict(sheet=base64.b64encode(raw.getvalue()).decode(),goal="Blue sky"),vision)
    assert reply["op"]=="critique" and reply["instruction"]=="Add stars"
    with pytest.raises(ValueError):
        request("inspect frames",dict(sheet="not-an-image"),vision)


def test_legacy_layers_unchanged():
    assert request("show layers")["op"]=="layers"
    assert request("Export MP4",dict(program=CODE))["op"]=="export"
    assert request("Set 24 fps",dict(program=CODE))["op"]=="format"
    with pytest.raises(ValueError,match="local Director"):
        request("pure code, rising sun")

def test_indent_variation_in_multiline_patch():
    src="ctx.save();\n    ctx.restore();"
    change=[dict(find="ctx.save();\n  ctx.restore();",replace="ctx.fill();")]
    assert program.patch_source(src,change)=="ctx.fill();"
    with pytest.raises(ValueError):
        program.patch_source(src+"\n"+src,change)
