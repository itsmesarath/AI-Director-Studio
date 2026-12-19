import test from "node:test";
import assert from "node:assert/strict";
import {progress,benchmarkMetrics,adaptiveSummary,repairEnabled,selectionOptions,produceFilm} from "../../web/ads/produce.js";
import {install,settle,button,texts} from "./ads_dom.mjs";
import {verdict} from "../../web/ads/take_selection.js";

test("selection budgets two renders only for new clips",()=>{
  const rows=[{kind:"clip",state:"missing",minutes:5},{kind:"clip",state:"draft",pool:[2,4]},
    {kind:"still",state:"missing",minutes:1},{kind:"clip",state:"approved"}];
  assert.equal(progress(rows,true,false).blocked.length,1);
  assert.equal(progress(rows,false,true).blocked.length,1);
  const ranked=progress(rows,true,true);
  assert.equal(ranked.minutes,11);
  assert.equal(ranked.pending.length,3);
  assert.deepEqual(ranked.candidates,[rows[1]]);
  assert.equal(ranked.blocked.length,0);
});

test("adaptive generation separates optional clip retries from the first render budget",()=>{
  const rows=[{kind:"clip",state:"missing",minutes:5},{kind:"clip",state:"draft",pool:[2,4]},
    {kind:"still",state:"missing",minutes:1},{kind:"clip",state:"approved"}];
  const plan=progress(rows,true,true,true);
  assert.equal(plan.minutes,6);
  assert.equal(plan.reserve,1);
  assert.equal(plan.extraMinutes,5);
  assert.equal(plan.blocked.length,0);
  assert.equal(progress(rows,false,true,true).blocked.length,1);
});

test("only explicit adaptive generation with both reviews enables spending decisions",()=>{
  const disabled={select_takes:false,adaptive_generation:false};
  assert.deepEqual(selectionOptions(true,true,"adaptive"),{select_takes:true,adaptive_generation:true});
  assert.deepEqual(selectionOptions(true,true,"pair"),{select_takes:true,adaptive_generation:false});
  for(const mode of ["standard","unknown"])assert.deepEqual(selectionOptions(true,true,mode),disabled);
  for(const mode of ["pair","adaptive"]){
    assert.deepEqual(selectionOptions(true,false,mode),disabled);
    assert.deepEqual(selectionOptions(false,true,mode),disabled);
  }
});

test("Produce film preserves pair mode and sends an adaptive run only after selection",async()=>{
  const {document,Ev}=install();
  const plan={rev:4,created:3,rows:[{kind:"clip",id:"S01",title:"Rain",state:"missing",minutes:5}]};
  const body=document.body;
  const sent=[];
  produceFilm({
    S:{name:"Rain",data:{project:{title:"Rain"}}},
    dialog:(_,panel,actions)=>{body.append(panel,...actions);return body;},
    get:async()=>({visual:true,plan,job:{mode:"film",rev:2,select_takes:true}}),
    post:async(path,payload)=>{sent.push({path,payload});return {job:{status:"paused"}};},
    watchRuns:()=>{}
  });
  await settle();
  assert.match(texts(body),/2 new renders/);
  const select=body.querySelector("select");
  select.value="adaptive";
  select.dispatchEvent(new Ev("change"));
  assert.match(texts(body),/1 new render/);
  assert.match(texts(body),/1 extra clip render/);
  assert.equal(sent.length,0);
  button(body,"Start production").click();
  await settle();
  assert.equal(sent.length,1);
  assert.equal(sent[0].path,"/ads/api/production/start");
  assert.equal(sent[0].payload.adaptive_generation,true);
  assert.equal(sent[0].payload.select_takes,true);
});

test("resource choices show measured memory and require a fresh overnight selection",async()=>{
  const {document,Ev}=install();
  const gib=1024**3;
  const plan={rev:4,created:3,resources:{vram:12*gib,total:16*gib,ram:9*gib,disk:50*gib,battery:true},
    rows:[{kind:"clip",id:"S01",title:"Rain",state:"missing",minutes:310}]};
  const body=document.body,sent=[];
  produceFilm({
    S:{name:"Rain",data:{project:{title:"Rain"}}},
    dialog:(_,panel,actions)=>{body.append(panel,...actions);return body;},
    get:async()=>({visual:false,plan,job:{mode:"film",rev:2,resources:{mode:"night8"}}}),
    post:async(path,payload)=>{sent.push(payload);return {job:{status:"paused"}};},
    watchRuns:()=>{}
  });
  await settle();
  assert.match(texts(body),/12.0 \/ 16.0 GiB/);
  assert.doesNotMatch(texts(body),/Plug in before/);
  const select=body.querySelector("select");
  assert.equal(select.getAttribute("aria-label"),"Resource management");
  select.value="night4";
  select.dispatchEvent(new Ev("change"));
  assert.match(texts(body),/Plug in before/);
  assert.match(texts(body),/exceeds this window/);
  assert.equal(sent.length,0);
  button(body,"Start production").click();
  await settle();
  assert.equal(sent[0].resources,"night4");
});

test("manual comparisons do not claim a take was kept",()=>{
  assert.equal(verdict([],3,true),"Take 3 recommended");
  assert.equal(verdict([],3),"Take 3 selected");
  assert.equal(verdict([{passed:false}],null),"No take cleared review");
});

test("targeted repairs require visual review, adaptive checks, retry and opt-in",()=>{
  assert.equal(repairEnabled(true,true,true,true),true);
  for(let i=0;i<4;i++)assert.equal(repairEnabled(...[0,1,2,3].map(n=>n!==i)),false);
});

test("adaptive counts are hidden until a take has been evaluated",()=>{
  assert.equal(adaptiveSummary(),"");
  assert.equal(adaptiveSummary({tested:0}),"");
  assert.equal(adaptiveSummary({tested:3,passed:1,notices:4,manual:2}),
    "1 / 3 passed after review · 4 advisory notes · 2 held for a decision");
});

test("unknown first-pass rates stay distinct from measured failures",()=>{
  const metrics=benchmarkMetrics({first:{still:{tested:0},clip:{tested:2,passed:0}},
    retries:1,reviews:2,renders:2,median_seconds:33.7,render_seconds:67.4});
  assert.equal(metrics[0][1],"—");
  assert.equal(metrics[1][1],"0 / 2");
  assert.equal(metrics[5][1],"34 s");
});

const rows=[
  {kind:"library",state:"approved"},
  {kind:"still",state:"draft",candidate:3},
  {kind:"clip",state:"draft"},
  {kind:"still",state:"needs_redoing"},
  {kind:"clip",state:"missing",minutes:8},
  {kind:"still",state:"missing"},
  {kind:"check",state:"missing"},
  {kind:"export",state:"missing"},
  {kind:"scan",state:"missing"}
];
test("count renders independently of reviews and treat partial estimates as partial",()=>{
  const stats=progress(rows,true);
  assert.equal(stats.done,1);
  assert.equal(stats.pending.length,2);
  assert.equal(stats.minutes,8);
  assert.equal(stats.partial,true);
});
test("draft opt-in never clears stale shots or ineligible takes",()=>{
  assert.equal(progress(rows,false).blocked.length,3);
  assert.deepEqual(progress(rows,true).blocked,[rows[2],rows[3]]);
  assert.equal(progress(rows,true).candidates[0].candidate,3);
});
