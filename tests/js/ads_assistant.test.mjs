import test from "node:test";
import assert from "node:assert/strict";
import { assistantPlan } from "../../web/ads/assistant.js";

function project() {
  const shot = uses => ({ uses:uses.map(item => ({ item })), still:{ versions:[] }, takes:[] });
  return { project:{ rev:7, scenes:[{shots:["A","B"]}], shots:{
    A:{...shot(["L","P","L"]),id:"A"}, B:{...shot(["P"]),id:"B"} },
    library:{ L:{kind:"place"}, P:{kind:"person",versions:[]} } },
    next:[], warnings:[] };
}
const job = (id,kind="library",action="make") => ({id,kind,action,label:id,ready:true});

test("shared pictures count distinct shots and respect explicit ordering", () => {
  const d = project();
  d.next = [job("L"),job("P"),job("A","still")];
  const a = assistantPlan(d);
  assert.equal(a.next.title,"P");
  assert.deepEqual(a.ready.map(t => t.impact),[2,1,0]);
  const b = assistantPlan(d,[],null,undefined,undefined,["still:A"]);
  assert.equal(b.next.title,"A");
  assert.equal(b.next.time,null);
});

test("draft decisions precede rendering and optional items never block completion", () => {
  const d = project();
  d.next = [job("P"),job("B","clip","review"),{...job("L","library","choose"),optional:true}];
  const plan = assistantPlan(d);
  assert.equal(plan.next.entry.id,"B");
  assert.equal(plan.optional,1);
  d.next = d.next.slice(2);
  assert.equal(assistantPlan(d).next.workspace,"cut");
  d.project.scenes = [];
  assert.equal(assistantPlan(d).next.workspace,"story");
});

test("blocked jobs keep their cause and running work cannot become the suggested render", () => {
  const d = project();
  d.next = [job("P"), {...job("A","still"),ready:false,blocked_by:["Approve portrait"]}];
  const a = assistantPlan(d,[{target:{kind:"library",id:"P"},status:"running"}]);
  assert.equal(a.active.length,1);
  assert.equal(a.ready.length,0);
  assert.equal(a.next.tab,"Render plan");
  d.next.shift();
  assert.deepEqual(assistantPlan(d).next.why,["Approve portrait"]);
  d.clip_queue = {status:"running",items:[{id:"B",state:"waiting"}]};
  d.next.push(job("B","clip"));
  assert.equal(assistantPlan(d).active.length,1);
});

test("film checks use only this revision and reviewed warnings can be reopened", () => {
  const d = project(), shot = d.project.shots.A;
  shot.kept = 2;
  const film = {rev:6,results:[{flags:true,shot,check:{lines:[]},tips:["Check light"]}]};
  assert.equal(assistantPlan(d,[],film).remaining,1);
  film.rev++;
  const current = assistantPlan(d,[],film);
  assert.equal(current.remaining,0);
  assert.equal(current.next.focus,"A");
  const done = assistantPlan(d,[],film,undefined,new Set([current.next.key]));
  assert.equal(done.reviewed.length,1);
  assert.equal(done.next.workspace,"cut");
  assert.equal(assistantPlan(d,[],film).checks.length,1);
});

test("Cast marks, pending words, planning warnings and information stay distinct", () => {
  const d = project();
  d.words_waiting = ["A"];
  d.warnings = [{level:"info",text:"Timing"},{level:"warn",shot:"A",text:"Dialogue"}];
  const a = assistantPlan(d,[],null,k => JSON.parse(k)[4] === "B");
  assert.equal(a.next.entry.id,"A");
  assert.equal(a.checks.length,2);
  assert.equal(a.checks[0].appearance,"B");
  assert.equal(a.notes.length,1);
});

test("planning notes offer adjacent frames only within one scene", () => {
  const d = project();
  d.warnings = [{level:"warn",shot:"B",rule:"jump_cut",text:"Check framing"}];
  d.project.shots.A.scene = d.project.shots.B.scene = 1;
  assert.deepEqual(assistantPlan(d).next.join.map(s=>s.id),["A","B"]);
  d.project.shots.B.scene = 2;
  assert.equal(assistantPlan(d).next.join,null);
});
