import test from "node:test";
import assert from "node:assert/strict";
import {install,button,settle,texts} from "./ads_dom.mjs";
import {nextStep,previewFrames,commandCenter} from "../../web/ads/command_center.js";
import {scriptDraft} from "../../web/ads/story.js";
import {produceFilm} from "../../web/ads/produce.js";

function fixture(){
  const stamp={created:"film",rev:5};
  const sh={id:"S01",title:"The door",length_s:7,still:{approved:1,versions:[{n:1,file:"one.jpg"},{n:2,file:"two.jpg"}]}};
  const project={...stamp,name:"film",title:"Rain",fps:24,aspect:"9:16",scenes:[{shots:["S01"]}],shots:{S01:sh},text:{style:"Paint"},cut:{exports:[{file:"film.mp4",recorded_rev:5}]}};
  const data={project,summary:{clips:{done:1,of:1},stills:{done:1,of:1}},script:"Dawn"};
  const scan={file:"film.mp4",frames:4320,verified:true,clear:true,findings:0};
  const response={plan:{...stamp,rows:[],benchmark:{total:1,ready:1,verified:true,scan}},
    job:{...stamp,mode:"film",rev:4,status:"review",message:"Old review"}};
  return {response,data};
}

test("only the current verified master can be played from the next action",()=>{
  const {response,data}=fixture();
  const next=()=>nextStep(data,response);
  assert.equal(next().key,"play");
  response.plan.benchmark.scan.clear=false;
  assert.equal(next().key,"Film QC");
  response.plan.benchmark.scan.file="old.mp4";
  assert.equal(next().key,"produce");
  response.job.rev=5;
  response.job.rows=[{id:"S01",kind:"clip",state:"review"}];
  assert.equal(next().title,"Review S01");
  response.plan.rev=4;
  assert.equal(next().key,"refresh");
  response.plan.rev=5;
  response.plan.created="older film";
  assert.equal(next().key,"refresh");
  response.job.status="running";
  assert.equal(next().label,"View progress");
  response.job.created="older film";
  assert.equal(next().key,"refresh");
});

test("plan, rework, draft and direction decisions lead to the relevant action",()=>{
  const {response,data}=fixture();
  data.plan_waiting={token:"plan"};
  assert.equal(nextStep(data,response).key,"held");
  data.planning=true;
  assert.equal(nextStep(data,response).key,"story");
  data.plan_waiting=data.planning=false;
  response.plan.benchmark=null;
  const row={kind:"clip",id:"S01",state:"draft"};
  response.plan.rows=[row];
  assert.equal(nextStep(data,response).target,row);
  row.pool=[1,2];
  assert.equal(nextStep(data,response).key,"produce");
  row.state="needs_redoing";
  assert.equal(nextStep(data,response).key,"inspect");
  row.state="approved";
  data.words_waiting=["S01"];
  assert.equal(nextStep(data,response).key,"words");
  data.words_waiting=[];
  data.summary.clips.done=data.summary.stills.done=0;
  data.project.text.style="";
  assert.equal(nextStep(data,response).key,"look");
  data.project.shots={};
  assert.equal(nextStep(data,null).key,"brief");
});

test("film strip uses approved frames only and samples in edit order",()=>{
  const shots=[1,2,3,4,5].map(id=>({id,still:{approved:1,versions:[{n:1,file:id+".jpg"},{n:2,file:"draft"}]}}));
  shots[0].still.approved=null;
  assert.deepEqual(previewFrames(shots).map(x=>x.file),["2.jpg","4.jpg","5.jpg"]);
});

function mount({empty=false,read}={}){
  const {document,Ev}=install();
  const {data,response}=fixture();
  if(empty){data.project.scenes=[];data.project.shots={};}
  const root=document.body;
  const S={name:"Rain",data,root,desk:{}};
  const sent=[];
  const ctx={S,media:x=>"local/"+x,render:()=>{},get:read|| (async()=>response),post:async (path,b)=>{
    sent.push({path,b});throw Error("Stop at the preview");
  },toast:()=>{}};
  const view=commandCenter(ctx,()=>{},()=>[]);
  root.append(view);
  return {view,S,Ev,sent,response};
}

test("brief shares Story drafts, skips empty submissions and only requests planning on click",async()=>{
  const {view,S,Ev,sent}=mount({empty:true});
  const box=view.querySelector("textarea");
  box.value="Rain over the city";
  box.dispatchEvent(new Ev("input"));
  assert.equal(scriptDraft(S).text,box.value);
  assert.equal(sent.length,0);
  assert.equal(S.data.script,"Dawn");
  button(view,"Plan with AI").click();
  await settle();
  assert.equal(sent[0].path,"/ads/api/story/ai_card");
  assert.equal(sent[0].b.text,box.value);
  S.data.project.created="other";
  assert.equal(scriptDraft(S).text,"Dawn");
});

test("the verified runtime wins over planned time and linked still opens Studio",async()=>{
  const {view,S}=mount();
  await settle();
  assert.match(texts(view),/3 min 00 s final/);
  assert.equal(view.querySelector("a").getAttribute("href"),"local/film.mp4");
  button(view,"Open S01 in Studio").click();
  assert.equal(S.page,"studio");
  assert.equal(S.desk.id,"S01");
});

test("late status cannot replace active updates or cross a project switch",async()=>{
  for(const switched of [true,false]){
    let resolve;
    const {view,S,response}=mount({read:()=>new Promise(r=>resolve=r)});
    if(switched)S.name="new film";
    else view.updateJob({created:"film",status:"running",mode:"film",rows:[{id:"S01",state:"running",phase:"Checking clip"}]});
    resolve(response);
    await settle();
    assert.equal(view.querySelector("a"),null);
    if(!switched)assert.match(texts(view),/Checking clip/);
  }
});

test("Director preset configures the guarded film pass without starting a job",async()=>{
  const {document}=install();
  const body=document.body,sent=[];
  const plan={rev:4,created:"film",rows:[{kind:"clip",id:"S01",title:"Rain",state:"missing",minutes:5}],
    resources:{ram:8e9,disk:50e9,total:16e9,vram:15e9}};
  produceFilm({
    S:{name:"Rain",data:{project:{title:"Rain"}}},
    dialog:(_,panel,actions)=>{body.append(panel,...actions);return body;},
    get:async()=>({visual:true,plan,job:{mode:"film",rev:2,visual:false,use_drafts:false}}),
    post:async(_,payload)=>{sent.push(payload);return {job:{status:"paused"}};},
    watchRuns:()=>{}
  });
  await settle();
  button(body,"Use Director settings").click();
  assert.equal(sent.length,0);
  button(body,"Start production").click();
  await settle();
  const b=sent[0];
  assert.equal(b.resources,"managed");
  assert.equal(b.use_drafts,false);
  for(const key of ["visual","retry","batch_review","adaptive","select_takes","adaptive_generation","repair_visual"])
    assert.equal(b[key],true,key);
});
