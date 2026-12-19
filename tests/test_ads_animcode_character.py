"""Motion planning stays on the named cast member and preserves the shot."""
from copy import deepcopy
import json
import pytest
from ads import animcode_director as D, animcode_character as C, project as P, conversation


def start():
    return dict(title="Visitor", images=[dict(file="media/pair.png")], seconds=7, fps=24, size=1080,
                aspect="16:9", layers=[dict(kind=k, name=n, content=c, keys=[[0,50,50,100,0,100]])
                for k,n,c in [("art","Porch","0"),("butterfly","Amber","")]])


def run(ctx,msg,infer=None):
    original=deepcopy(ctx)
    result=D.propose(P.new("film"),"AnimCode "+msg,infer,"test",ctx)
    assert ctx==original
    assert result["op"]=="compose"
    return result["plan"]


def pair():
    ctx=run(start(),"Rig Daughter eyes 30 55 35 55 mouth 32 61 elbow 26 74 wrist 27 66 tip 27 59")
    return run(ctx,"Rig Father eyes 60 32 65 32 mouth 62 40")


@pytest.mark.parametrize("prop,limits",list(C.LIMITS.items()))
def test_track_edits(prop,limits):
    ctx=pair()
    b=run(ctx,f"Set Daughter {prop} to {limits[1]} at 70%")
    c=run(b,f"Set Daughter {prop} to {limits[0]} at 10%")
    assert c["layers"][0]["actors"][0]["tracks"][prop]==[[10,limits[0]],[70,limits[1]]]
    assert c["layers"][0]["actors"][1]==ctx["layers"][0]["actors"][1]
    assert run(c,f"Clear Daughter {prop} at 10%")==b
    assert run(b,f"Clear Daughter {prop}")==ctx
    with pytest.raises(ValueError):
        run(ctx,f"Set Daughter {prop} to {limits[1]+1}")


def test_attachment_and_legacy_edits():
    ctx=pair()
    linked=run(ctx,"Attach Amber to Daughter fingertip from 42% to 61%")
    assert linked["layers"][1]["link"]==dict(name="Daughter",start=42,end=61)
    assert run(linked,"Detach butterfly")==ctx
    moved=run(linked,"Move Daughter tip pin to 26 58")
    assert moved["layers"][0]["actors"][0]["pins"]["tip"]==[26,58]
    assert run(moved,"hide Amber")["layers"][0]==moved["layers"][0]
    assert "link" not in run(moved,"remove actor Daughter")["layers"][1]
    with pytest.raises(ValueError,match="elbow"):
        run(ctx,"Attach Amber to Father fingertip from 30% to 55%")
    with pytest.raises(ValueError,match="start"):
        run(ctx,"Attach Amber to Daughter fingertip from 60% to 10%")


def test_prompt_retries_without_overwriting_other_actor(tmp_path):
    p=P.new("Pair")
    P.save(tmp_path,p)
    ctx=pair()
    calls=[]
    def infer(system,user,schema,**kw):
        calls.append(json.loads(user))
        return dict(moves=[dict(name="Father",control="nod",keys=[[0,0],[50,60],[100,0]]),
                           dict(name="Daughter",control="blink",keys=[[20,101 if len(calls)==1 else 100]])])
    body=dict(name=p["name"],rev=p["rev"],created=p["created"],animcode=ctx,
              message="AnimCode direct performance Father nods and Daughter blinks")
    r=conversation.suggest(tmp_path,body,[],infer,"test")
    assert r["precise"] and r["tool"]=="animcode" and calls[1]["correction"]
    a,b=r["plan"]["layers"][0]["actors"]
    assert a["tracks"]==dict(blink=[[20,100]])
    assert b["tracks"]["nod"][1]==[50,60]
    assert r["plan"]["frames"]==168
    assert P.load(tmp_path,p["name"])["rev"]==p["rev"]


def test_replan_keeps_calibration_on_same_file_only():
    ctx=pair()
    def infer(*args,**kwargs):
        return dict(layers=start()["layers"],images=["tray0"])
    assert run(ctx,"More rain",infer)["layers"][0]["actors"]==ctx["layers"][0]["actors"]
    ctx["images"].append(dict(file="media/alternative.png"))
    def substitute(*args,**kwargs):
        return dict(layers=start()["layers"],images=["tray1"])
    assert "actors" not in run(ctx,"Try the other image",substitute)["layers"][0]


@pytest.mark.parametrize("bad",["rig No eyes 12 34 12 34","rig Name eyes 2 3 4 101",
                                "set Father left pin to 110 0","set Missing tilt to 5",
                                "set Daughter blink to 100 at 101%"])
def test_bad_inputs(bad):
    with pytest.raises(ValueError):
        run(pair(),bad)


def test_chat_rename_and_remove_pin_release_contact():
    assert D.action("AnimCode open characters") == {"op":"characters"}
    linked=run(pair(),"Attach Amber to Daughter hand from 20% to 80%")
    renamed=run(linked,"rename actor Daughter to Girl")
    assert renamed["layers"][1]["link"]["name"]=="Girl"
    assert "link" not in run(renamed,"clear Girl tip pin")["layers"][1]
    assert "link" not in run(renamed,"delete Porch layer")["layers"][0]


def test_natural_direction_does_not_replace_art():
    ctx=pair()
    def infer(system,user,schema,**kw):
        assert "moves" in schema["properties"]
        return dict(moves=[dict(name="Father",control="nod",keys=[[0,0],[45,38],[80,0]])])
    edited=run(ctx,"Make Father nod softly",infer)
    assert edited["layers"][0]["actors"][1]["tracks"]["nod"][1]==[45,38]
    assert edited["images"]==ctx["images"]
    assert edited["layers"][1]==ctx["layers"][1]

def test_living_preset_and_clear_are_local():
    ctx=run(pair(),"Set Daughter ribbon pin to 40 61")
    enabled=run(ctx,"Enable living characters for Daughter")
    a,b=enabled["layers"][0]["actors"]
    assert a["tracks"]==dict(life=[[0,58]],wind=[[0,42]]) and not b["tracks"]
    assert run(enabled,"Enable living characters for Daughter")==enabled
    assert run(enabled,"Clear living characters")==ctx
    assert D.action("AnimCode open living characters")==dict(op="characters")


def test_living_cues_preserve_contact_and_other_tracks():
    ctx=run(pair(),"Attach Amber to Daughter fingertip from 42% to 61%")
    ctx=run(ctx,"Move Daughter knuckle pin to 27 61")
    ctx=run(ctx,"Set Father tilt to 3")
    result=run(ctx,"Direct living characters. Daughter follow [[0,100],[75,0]], "
                   "Daughter curl [[50,-8],[60,8]], Father partner [[0,95]]")
    a,b=result["layers"][0]["actors"]
    assert a["tracks"]["curl"]==[[50,-8],[60,8]]
    assert b["tracks"]==dict(tilt=[[0,3]],partner=[[0,95]])
    assert result["layers"][1]==ctx["layers"][1]
    result=run(result,"clear Daughter wrist pin")
    assert "curl" not in result["layers"][0]["actors"][0]["tracks"]
    assert "link" not in result["layers"][1]


def test_living_incomplete_or_incompatible_cues():
    for message in ["Direct living characters. Daughter brow [[0,5]], Unknown squint [[0,22]]",
                    "Direct living characters. Father smile [[0,15]], Father smile [[0,2]]",
                    "Set Father curl to -2","Direct living characters. Daughter wind [[0,101]]"]:
        with pytest.raises(ValueError):
            run(pair(),message)
    with pytest.raises(ValueError,match="two actors"):
        run(run(pair(),"Remove actor Father"),"Set Daughter partner to 55")
    with pytest.raises(ValueError,match="butterfly"):
        run(run(pair(),"Hide Amber"),"Set Daughter follow to 82")


def test_living_agent_retries_echo_and_keeps_context():
    ctx=run(pair(),"Enable living characters")
    calls=[]
    def infer(system,user,schema,**kw):
        payload=json.loads(user)
        calls.append(payload)
        assert "tracks" not in payload["cast"][0] and "life" in payload["cast"][0]["existing"]
        assert set(C.LIVING)<=set(schema["properties"]["moves"]["items"]["properties"]["control"]["enum"])
        return dict(moves=[dict(name="Father",control="life",keys=[[0,58]])] if len(calls)==1 else
                    [dict(name="Father",control="brow",keys=[[0,0],[56,25],[91,0]])])
    result=run(ctx,"Direct living characters. Father raises his brows",infer)
    assert calls[1]["correction"]
    assert result["layers"][0]["actors"][1]["tracks"]["brow"][1]==[56,25]
