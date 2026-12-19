import asyncio
import pytest
from ads import identity_review as R, project as P, character_identity as C, conversation, sequence as SQ
from test_ads_character_identity import ID,setup,request,render


def version(s,p,key="profile",index=-1,**kw):
    row=next(x for x in s.card(p,ID)["rows"] if x["key"]==key)
    v=row["versions"][index]
    return request(s,p,view=key,version=v["n"],view_sha=v["sha256"],**kw)


def fake(system,user,schema,images):
    if len(images)==1:
        return dict(left_hand="none",right_hand="none",left_wristwear="none",right_wristwear="none")
    return {k:dict(status="match",observation="Observed "+k) for k in schema["required"]}


def load(s,p):
    return P.load(s.root,p["name"])


def test_blind_check_and_approval(tmp_path):
    s,p=setup(tmp_path)
    s.visual=fake
    s.reviewer=lambda:"local"
    p=render(s,p,"front")
    async def verify():
        s.verify(p,request(s,p))
        await s.task
        assert s.job["done"]==1,s.job
    asyncio.run(verify())
    p=load(s,p)
    row=s.card(p,ID)["rows"][0]
    assert row["versions"][0]["status"]=="Mismatch"
    assert not row["approved"]
    b=version(s,p,key="front",op="approve")
    with pytest.raises(ValueError,match="findings"):
        C.decide(s.root,b)
    C.decide(s.root,dict(b,reviewed=b["view_sha"]))
    assert C.active(load(s,p)["library"][ID],"front")


def test_failed_checks_preserve_history(tmp_path):
    s,p=setup(tmp_path)
    p=render(s,p,"profile")
    b=version(s,p)
    with pytest.raises(ValueError,match="Incomplete"):
        R.inspect(s.root,b,lambda *a:{"design":"match"},"local")
    assert load(s,p)==p
    def changed(*a):
        other=load(s,p)
        P.save(s.root,other)
        return fake(*a)
    with pytest.raises(P.Conflict):
        R.inspect(s.root,b,changed,"local")
    assert not s.card(load(s,p),ID)["rows"][1]["versions"][0]["review"]


def run_test(s,p,custom=None):
    called=[]
    def visual(*args):
        row=fake(*args)
        if not called:
            row["wardrobe"]["status"]="mismatch"
        called.append(True)
        return row
    s.visual=visual
    s.reviewer=lambda:"local"
    b=version(s,p,op="experiment",views=["profile"],trait="wardrobe",verify=True,
              instruction=custom or R.suggestion("profile","wardrobe"),confirm="RENDER_CHARACTER_VIEWS")
    async def run():
        s.start(p,b)
        await s.task
        assert not s.job.get("error"),s.job
    asyncio.run(run())
    assert len(called)==2
    return load(s,p)


def test_same_seed_and_learned_shot_guidance(tmp_path):
    s,p=setup(tmp_path)
    p=run_test(s,render(s,p,"profile"))
    row=s.card(p,ID)["rows"][1]
    first,second=row["versions"]
    assert first["seed"]==second["seed"] and second["comparison"]=="mismatch → match"
    assert second["prompt"]==first["prompt"]+" "+second["experiment"]["instruction"]
    assert not row["lessons"]
    b=version(s,p,outcome="better")
    R.feedback(s.root,b)
    with pytest.raises(P.Conflict):
        R.feedback(s.root,b)
    p=load(s,p)
    assert R.lessons(p,ID,"profile")[0]["wins"]==1 and not R.lessons(p,ID,"front")
    assert second["experiment"]["instruction"] in C.prompt(p,ID,"profile")
    ref=dict(item=ID,sha256=first["parent"])
    assert "collar" in R.shot_cues(p,"S01",dict(inputs=[ref]))[0]
    assert not R.shot_cues(p,"S01",dict(inputs=[]))
    assert "learned wardrobe" in str(conversation.suggest(s.root,dict(request(s,p),message="Ideogram lessons for Mili"),[],None,"local")["records"])
    p.setdefault("settings",{})["pause_continuity_learning"]=True
    assert not R.lessons(p,ID,"profile")
    p=load(s,p)
    R.feedback(s.root,version(s,p,outcome="forget"))
    assert not R.lessons(load(s,p),ID,"profile")


def test_negative_feedback_and_custom_scope(tmp_path):
    s,p=setup(tmp_path)
    p=run_test(s,render(s,p,"profile"),"Use a plain studio sweep.")
    R.feedback(s.root,version(s,p,outcome="better"))
    p=load(s,p)
    assert "studio sweep" in C.prompt(p,ID,"profile")
    assert not R.shot_cues(p,"S01",dict(inputs=[dict(item=ID,sha256=SQ.approved(p["library"][ID])["sha256"])]))
    R.feedback(s.root,version(s,p,outcome="worse"))
    p=load(s,p)
    assert "studio sweep" not in C.prompt(p,ID,"profile")
    p["library"][ID]["approved"]=1
    assert not s.card(p,ID)["rows"][1]["versions"]


def test_trial_guards(tmp_path):
    s,p=setup(tmp_path)
    p=render(s,p,"profile")
    b=version(s,p,op="experiment",views=["profile"],trait="anatomy",instruction="Keep two wrists.",confirm="RENDER_CHARACTER_VIEWS")
    for patch in (dict(instruction=""),dict(instruction="x"*321),dict(trait="other"),dict(views=["front"])):
        with pytest.raises(ValueError):
            s.start(p,dict(b,**patch))
    with pytest.raises(P.Conflict):
        s.start(p,dict(b,view_sha="stale"))
    assert s.runner.started==1
