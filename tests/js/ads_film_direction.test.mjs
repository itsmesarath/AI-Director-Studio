import test from "node:test";
import assert from "node:assert/strict";
import {install} from "./ads_dom.mjs";
import {sequenceRows,sequenceView} from "../../web/ads/film_direction.js";

function drive(){
  return [6,6,4,4].map((length_s,i)=>({
    id:"S0"+(i+1),scene:1,length_s,join:i===2?"motion":"cut",title:["Interior","Drift","Push","Depart"][i],
    direction:{exit:["Turn in","Past apex","Aligned","Empty road"][i],check:"One guardrail"},
    cuts:[{start:0,camera:"pan",action:"Turn",moments:[{at:2,action:"Smoke clears"}]}]
  }));
}

test("drive timing excludes carried overlap and follows current order",()=>{
  const shots=drive(), rows=sequenceRows(shots);
  assert.deepEqual(rows.map(x=>x.frames),[144,144,96,96]);
  assert.deepEqual(rows.map(x=>[x.start,x.end]),[[0,6],[6,12],[12,16],[16,20]]);
  assert.equal(rows[2].previous,"Past apex");
  assert.equal(rows[2].join,"Carry motion");
  shots[2].scene=2;
  assert.equal(sequenceRows(shots)[2].previous,"Past apex");
  shots[2].join="cut";
  assert.equal(sequenceRows(shots)[2].previous,"");
  assert.equal(sequenceRows([shots[2]])[0].join,"Opening");
});

test("shot clock and internal beats are displayed on the film clock",()=>{
  install();
  const view=sequenceView(drive());
  assert.match(view.textContent,/480 frames/);
  const push=view.querySelectorAll(".fd-shot")[2];
  assert.match(push.textContent,/14s/);
  assert.match(push.textContent,/Past apex/);
  assert.match(push.textContent,/Aligned/);
  assert.doesNotMatch(push.textContent,/Empty road/);
});

test("older plans with no direction or cuts retain the action",()=>{
  install();
  assert.equal(sequenceView([]),null);
  const data=[{id:"A",seconds:3,action:"Offer the bird"},{id:"B",seconds:3,clip_from:"prev_refs",action:"He smiles"}];
  const view=sequenceView(data);
  assert.match(view.textContent,/Offer the bird/);
  assert.match(view.textContent,/Previous frame/);
});
