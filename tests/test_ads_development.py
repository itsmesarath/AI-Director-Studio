import asyncio
import copy
import json

import pytest
from PIL import Image
from ads import visual_development as D, art_direction as A, conversation, project as P, production, film_memory
from test_ads_pipeline import fixture


def writer(system,user,schema,**kw):
    if kw.get("planning"):
        shot=dict(title="On the quay",people=["Ana"],opens="Ana waits on the quay.",
                  cuts=[dict(size="WS",seconds=7,action="Ana waits on the quay.")])
        return dict(title="The ferry",look="Watercolour",places=[dict(name="Quay",light="day",description="Wet stone.")],
                    people=[dict(name="Ana",description="A young adult in a blue coat.",size_cm=165)],things=[],
                    scenes=[dict(title="Wait",place="Quay",light="day",shots=[shot])])
    data=json.loads(user)
    if "scenes" in data:
        return dict(data["treatment"],scenes={s["id"]:dict(lighting=A.LIGHTING[0],performance="Wait") for s in data["scenes"]})
    return {k:dict(name="Mist "+k,texture="Paper",composition="Deep frame",wardrobe="Blue",set="Wet stone",
                   palette=dict(zip(A.COLORS,["#11111"+str(i),"#554444","#eeeeee","#406080"])),
                   light={a:A.LIGHTING[i] for a in D.PHASES}) for i,k in enumerate(D.KEYS)}


def stamp(p):
    return dict(name=p["name"],created=p["created"],rev=p["rev"],idea="A ferry on a rainy day.")


def test_draft_does_not_change_film_and_redrafting_preserves_script():
    p=P.new("test")
    before=copy.deepcopy(p)
    d=D.propose(p,stamp(p),writer)
    def refine(*args,**kw):
        assert not kw.get("planning")
        return writer(*args,**kw)
    again=D.propose(p,dict(stamp(p),notes="Misty"),refine,d)
    assert p==before and d["plan"]==again["plan"]
    with pytest.raises(ValueError):D.apply(p,d,"D")
    D.apply(p,d,"B")
    assert len(p["shots"])==1 and A.approved(p)==d["options"][1]["board"]
    assert film_memory.treatment(p,"S01")["treatment_name"]=="Mist B"
    with pytest.raises(P.Conflict):D.apply(p,d,"A")
    plan=copy.deepcopy(p["shots"])
    D.apply(p,D.propose(p,stamp(p),refine),"A")
    assert plan==p["shots"]


def test_preview_preserves_hand_action_without_asking_for_full_length():
    p=P.new("test")
    d=D.propose(p,stamp(p),writer)
    hero=d["hero"]
    assert "wide" in hero["camera"].lower()
    hero.update(instant="Ana holds a note in both hands.",subjects=[
        dict(name="Ana",role="person",design="She wears a coat that reaches her calves.",state=""),
        dict(name="Pier",role="place",design="A shelter. Paving slabs.",state="")])
    wide=D.preview_job(d,d["options"][0])["prompt"]
    assert "calves" in wide and "Paving slabs" in wide
    # Older saved boards have framing but no expanded camera field.
    hero.pop("camera")
    hero.pop("size")
    hero["framing"]="MCU, eye level"
    tight=D.preview_job(d,d["options"][0])["prompt"]
    assert "medium close-up" in tight and "working hands" in tight
    assert "calves" not in tight and "Paving slabs" not in tight
    hero["version"]=1
    assert "Tight upper-body" not in D.preview_job(d,d["options"][0])["prompt"]


def test_preview_recovery_and_stale_project(tmp_path):
    root=str(tmp_path)
    p=P.new("Short")
    P.save(root,p)
    f=tmp_path/"test.png"
    Image.new("RGB",(32,32),"teal").save(f)
    class Runner:
        jobs=[]
        def engines(self):
            return [dict(id=D.ENGINE,usable=True)]
        async def start(self,name,job,images):
            self.jobs.append(job)
            return len(self.jobs)
        def status(self,pid):
            return ("error",[],None) if pid==2 else ("done",[str(f)],None)
    svc=D.Development(root,Runner())
    async def run():
        d=await svc.draft(p,stamp(p),writer)
        assert not d["busy"] and "plan" not in d and d["new_plan"]
        body=dict(stamp(p),key=d["key"])
        with pytest.raises(PermissionError):svc.render(p,body)
        body["confirm"]="RENDER_LOOKS"
        svc.render(p,body)
        await svc.task
        assert "did not finish" in svc.card(p)["message"]
        svc.render(p,body)
        await svc.task
        assert all(o["sample"].startswith("data:image/jpeg") for o in svc.card(p)["options"])
        assert len(svc.runner.jobs)==4 and len(set(j["seed"] for j in svc.runner.jobs))==1
        assert p==P.load(root,p["name"])
        P.save(root,p)
        assert not svc.read(p)
        with pytest.raises(P.Conflict):svc.read(p,d["key"])
    asyncio.run(run())


def test_blank_agent_to_confirmed_production(tmp_path,monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    from ads import web_routes
    service,_=fixture(tmp_path)
    p=P.new("First film")
    P.save(service.root,p)
    b=stamp(p)
    for msg in ("Make a film from scratch about a ferry","Show me three looks","Open visual development"):
        assert conversation.suggest(service.root,dict(b,message=msg),[],None,"local")["tool"]=="visual_development"
    assert conversation.suggest(service.root,dict(b,message="Open Model Center"),[],None,"local")["panel"]=="Model Center"
    calls=[]
    async def start(self,body):
        calls.append(body)
        return dict(status="running")
    monkeypatch.setattr(production.Production,"start",start)
    async def run():
        routes=web.RouteTableDef()
        service.runner.engines=lambda:[]
        web_routes.attach(routes,dict(root=service.root,old_dir=service.root,resolve=lambda x:None,runner=service.runner,
                                     visual_chat=writer,local_infer=writer))
        app=web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as cl:
            path="/ads/api/director/development"
            async def post(op,**kw):
                r=await cl.post(path,json=dict(b,op=op,**kw))
                data=await r.json()
                assert r.status==200,data
                return data
            d=await post("draft")
            b.update(key=d["key"],choice="C")
            plan=await post("review")
            assert "clips" in plan["steps"] and P.load(service.root,p["name"])==p
            assert (await cl.post(path,json=dict(b,op="produce"))).status==403
            b["confirm"]="APPLY_AND_PRODUCE"
            assert (await cl.post(path,json=dict(b,op="produce",film_key="old"))).status==409
            assert not calls and P.load(service.root,p["name"])==p
            result=await post("produce",film_key=plan["key"])
            assert result.get("job",{}).get("status")=="running",result
            assert (await cl.post(path,json=dict(b,op="produce",film_key=plan["key"]))).status==409
    asyncio.run(run())
    saved=P.load(service.root,p["name"])
    assert calls[0]["rev"]==saved["rev"] and calls[0]["confirm"]=="START_FILM" and calls[0]["visual"]
    assert len(calls)==1 and A.approved(saved)


def test_empty_project_to_verified_export(tmp_path,monkeypatch):
    """Use actual approval, scheduling, take selection, ffmpeg and scan with inexpensive test media."""
    import subprocess
    from pathlib import Path
    from ads import agent_work,autofilm as F,links,visual_verify
    from test_ads_take_selection import result
    from test_ads_autofilm import drive
    ff=F.CUT.find_ffmpeg()
    if not ff:
        pytest.skip("No ffmpeg")
    service,_=fixture(tmp_path)
    p=P.new("Screen test")
    P.save(service.root,p)
    d=D.propose(p,stamp(p),writer)
    D.apply(p,d,"B")
    P.save(service.root,p)
    service.visual=writer
    film=agent_work.film_plan(service.root,p,service)
    request=agent_work.start_body(service.root,p,service,dict(stamp(p),film_key=film["key"],confirm="START_AGENT_FILM"))
    source=tmp_path/"local.mp4"
    subprocess.run([ff,"-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=180x320:rate=24:duration=7",
                    "-f","lavfi","-i","sine=frequency=250:duration=7","-c:v","libx264","-c:a","aac",str(source)],check=True)
    still=tmp_path/"test-card.png"
    Image.new("RGB",(180,320),"green").save(still)
    stages=[]
    async def render(name,project,row,job):
        sid=row["id"]
        stages.append(row["kind"])
        if row["kind"]=="library":
            v=P.add_version(service.root,project,sid,str(still),"studio")
        elif row["kind"]=="still":
            v=P.add_still(service.root,project,sid,str(still),links.still_inputs(project,sid))
        else:
            v=P.add_take(service.root,project,sid,str(source),links.clip_inputs(project,sid),seed=1,provenance=dict(prompt_source="built"))
            v.update(frames=168,width=180,height=320,audio=True)
        P.save(service.root,project)
        job["rev"]=project["rev"]
        return v["n"]
    async def opening(*args):
        return [],False
    def inspect(root,p,sid,take,*args):
        return result(p,sid,take,**dict.fromkeys(F.selection.AXES,"strong"))
    monkeypatch.setattr(service,"_render",render)
    monkeypatch.setattr(F,"opening",opening)
    monkeypatch.setattr(visual_verify,"automatic",lambda *a,**kw:([],[]))
    monkeypatch.setattr(F.selection,"inspect",inspect)
    monkeypatch.setattr(F,"clip",lambda *a:[])
    job=drive(service,request)
    assert job["status"] in ("review","done"),job["message"]
    assert job.get("scan",{}).get("verified") and job["scan"]["frames"]==168,job["message"]
    assert "library" in stages and "still" in stages and "clip" in stages
    assert (Path(P.folder(service.root,p["name"]))/job["export"]["file"]).is_file()
    assert A.approved(P.load(service.root,p["name"]))
