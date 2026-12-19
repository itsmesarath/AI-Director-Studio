import pytest
from ads import compile as CP, performance as A, project as P, rehearsal as R
from test_ads_choreography import stage
from test_ads_guard_routes import _calls
from test_ads_desktop_refs import Local


def setup_cut(tmp_path,action="Tara looks down at Mili and smiles."):
    root,p,b=stage(tmp_path)
    sh=p["shots"]["S03"]
    sh["sides"]={"CH_MILI":"left","CH_TARA":"right"}
    sh["cuts"][0].update(action=action)
    P.save(root,p)
    b.update(id="S03",index=0,rev=p["rev"])
    return root,p,b


def test_acting_round_trip(tmp_path):
    root,p,b=setup_cut(tmp_path)
    old=CP.clip_prompt(p,"S03")["text"]
    def post(path,body):
        (code,d),=_calls(root,Local(tmp_path),tmp_path,[("cinema/performance"+path,body)])
        assert code==200,d
        return d
    r=post("",b)["play"]
    assert r["cue"]["expression"]=="warmth" and r["target"]=="Mili"
    assert (r["dx"],r["dy"])==(-1,1)
    cue=dict(r["cue"],breath="release",blink="after",delay=400)
    preview=post("",dict(b,cue=cue))["play"]
    assert preview["beat"]<preview["response"]<preview["blink"]<preview["seconds"]
    assert P.load(root,p["name"])["rev"]==b["rev"]
    words=post("/save",dict(b,cue=cue))["direction"]
    assert words==preview["words"] and "exhales slowly" in words and "blinks once" in words
    saved=P.load(root,p["name"])
    assert words in CP.clip_prompt(saved,"S03")["text"]
    assert words in CP.clip_prompt(saved,"S03",refs=[dict(item="CH_TARA",role="person",k=1)],form="plain")["text"]
    assert R.build(saved,{})["rows"][-1]["performance"]==preview
    assert A.saved_play(saved,saved["shots"]["S03"],0,1)["words"]!=words
    with pytest.raises(P.Conflict):
        A.save(saved,dict(b,cue=cue))
    post("/save",dict(b,rev=saved["rev"],clear=True))
    restored=P.load(root,p["name"])
    assert restored["shots"]==p["shots"]
    assert CP.clip_prompt(restored,"S03")["text"]==old


def test_locked_changed_and_bad_values(tmp_path):
    root,p,b=setup_cut(tmp_path)
    sh=p["shots"]["S03"]
    q=A.preview(root,b,None,lambda:"local")["play"]["cue"]
    for change in (dict(actor="other"),dict(target=q["actor"]),dict(blink="never"),
                   dict(strength=True),dict(beat=78),dict(delay=-1),dict(expression="speak")):
        with pytest.raises(ValueError):
            A.save(p,dict(b,cue=dict(q,**change)))
    p["scenes"][0]["locked"]=True
    with pytest.raises(ValueError):
        A.save(p,dict(b,cue=q))
    p["scenes"][0]["locked"]=False
    A.save(p,dict(b,cue=q))
    sh["cuts"][0]["action"]="Tara waits."
    assert not A.words(p,sh,0)
    assert "out of date" in str(R.build(p,{})["rows"][-1]["warnings"])
    sh["cuts"][0]["end"]=.5
    with pytest.raises(ValueError):
        A.save(p,dict(b,cue=dict(q,beat=75,delay=900)))


def test_local_model_preserves_direction_and_checks_context(tmp_path):
    root,p,b=setup_cut(tmp_path)
    def chat(system,context,schema):
        assert "lantern" in context and "delay" in schema["required"]
        return dict(expression="tears",gaze="right",target="",breath="quiet",strength=1,
                    beat=42,blink="before",delay=230,words="Untrusted line."),{}
    ask=dict(b,model="local",ai=True)
    r=A.preview(root,ask,chat,lambda:"local")["play"]
    assert r["target"]=="Mili" and "small smile" in r["words"]
    assert r["blink"]<r["beat"] and "Untrusted" not in r["words"]
    assert r["cue"]["beat"]==42 and r["cue"]["strength"]==1
    assert p["rev"]==P.load(root,p["name"])["rev"]
    models=iter(["local","other"])
    with pytest.raises(ValueError):
        A.preview(root,ask,chat,lambda:next(models))
    def changed(*args):
        P.save(root,p)
        return chat(*args)
    with pytest.raises(P.Conflict):
        A.preview(root,ask,changed,lambda:"local")


def test_solo_and_shared_attention(tmp_path):
    root,p,b=setup_cut(tmp_path)
    other=dict(b,actor="CH_MILI")
    q=A.preview(root,other,None,lambda:"")["play"]["cue"]
    assert q["expression"]=="neutral" and q["gaze"]=="script"
    c=p["shots"]["S03"]["cuts"][0]
    c["action"]="Mili and Tara exchange a smile."
    P.save(root,p)
    r=A.preview(root,dict(other,rev=p["rev"]),None,lambda:"")["play"]
    assert r["cue"]["gaze"]=="mutual" and r["sharedSmile"] and r["target"]=="Tara"
    c["action"]="Tara keeps looking at Mili, eyes filling with tears."
    P.save(root,p)
    r=A.preview(root,dict(b,rev=p["rev"]),None,lambda:"")["play"]
    assert r["held"] and r["cue"]["expression"]=="tears"


@pytest.mark.parametrize("text",["Tara's boots splash in the puddle.","Tara's shoulder is wet.","Seen from behind, Tara walks away."])
def test_hidden_faces(tmp_path,text):
    root,p,b=setup_cut(tmp_path,text)
    sh=p["shots"]["S03"]
    sh["cuts"][0].update(size="CU")
    assert not A._cast(p,sh,0)[0]
