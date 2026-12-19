import test from "node:test";
import assert from "node:assert/strict";
import { castEvidence } from "../../web/ads/cast.js";
import { joinNote } from "../../web/ads/filmcheck.js";

test("the cast check uses recorded inputs, never the appearance of a face", () => {
  const person = {approved:2,versions:[{n:1,sha256:"old"},{n:2,sha256:"current"}]};
  const still = {n:1,sha256:"image",inputs:{items:{P:"old"}}};
  const shot = {still:{approved:1,versions:[still]},takes:[]};
  assert.equal(castEvidence(shot,"P",person).changed,true);
  shot.takes.push({n:1,inputs:{refs:{P:"current"}}});
  shot.kept=1;
  assert.equal(castEvidence(shot,"P",person).changed,false);
  shot.takes[0].inputs={still:"image"};
  assert.equal(castEvidence(shot,"P",person).changed,true);
  shot.takes[0].inputs={items:{P:"old"}};
  assert.equal(castEvidence(shot,"P",person).text,"No direct reference recorded");
});

test("joins compare the previous exit to this entrance and ignore missing measurements", () => {
  const limits = {light:10,colour:8};
  const a = {shot:"S01",edges:{last:[50,0,0]}};
  const b = {shot:"S02",edges:{first:[55,2,2]}};
  assert.equal(joinNote(a,b,limits).warn,false);
  b.edges.first=[40,0,0];
  assert.equal(joinNote(a,b,limits).warn,true);
  b.edges.first=[50,6,6];
  assert.equal(joinNote(a,b,limits).warn,true);
  assert.equal(joinNote(null,b,limits),null);
  assert.equal(joinNote(a,{edges:null},limits),null);
});

test("a reference sheet is traced through the exact version the take used", () => {
  const person = {approved:2,versions:[{n:1,sha256:"first"},{n:2,sha256:"second"}]};
  const library = {sheet:{base:"P",turnaround:"person",approved:2,versions:[
    {n:1,sha256:"old",inputs:{items:{P:"first"}}},
    {n:2,sha256:"new",inputs:{items:{P:"second"}}}]}};
  const sh = {still:{versions:[]},kept:1,takes:[{n:1,inputs:{refs:{sheet:"old"}}}]};
  const old = castEvidence(sh,"P",person,library);
  assert.equal(old.changed,true);
  assert.equal(old.sheet.n,1);
  sh.takes[0].inputs.refs.sheet="new";
  const current = castEvidence(sh,"P",person,library);
  assert.equal(current.changed,false);
  assert.match(current.text,/Sheet v2 .*approved reference v2/);
});

import { comparePixels } from "../../web/ads/detail.js";
import { castChanges, suggestions } from "../../web/ads/filmcheck.js";

test("detail comparison separates brightness from spatial change", () => {
  const pair = (a,b) => [a,a,a,255,b,b,b,255];
  const base = pair(20,80);
  const brighter = comparePixels(base,pair(50,110));
  assert.ok(Math.abs(brighter.colour-30)<1e-6);
  assert.ok(brighter.pattern<1e-5);
  assert.ok(Math.abs(brighter.light-30)<1e-6);
  const flipped = comparePixels(base,pair(80,20));
  assert.equal(flipped.colour,0);
  assert.equal(flipped.pattern,60);
  assert.equal(comparePixels(base,[...base.slice(0,7),0]),null);
  assert.equal(comparePixels(base,[]),null);
});

test("cast changes require a shared person and adjacent kept shots within a scene", () => {
  const library = {P:{kind:"person",versions:[]}};
  const shot = (ref,side) => ({scene:1,kept:1,takes:[{n:1,inputs:{refs:{P:ref}}}],
    uses:[{item:"P"}],still:{versions:[]},sides:{P:side}});
  const a = shot("portrait","left"), b = shot("redrawn","right");
  assert.equal(castChanges(a,b,library).length,2);
  assert.deepEqual(castChanges(a,shot(null,"left"),library),[]);
  for (const patch of [{scene:2},{kept:null},{uses:[]}])
    assert.deepEqual(castChanges(a,{...b,...patch},library),[]);
});

test("advice is specific to warnings, deduplicated and independent of copy", () => {
  const sound = {level:"warn",category:"sound"};
  const report = {measured:true,edges:{},lines:[sound,sound,{level:"info",category:"cut"}]};
  const tips = suggestions(report,{warn:true});
  assert.equal(tips.length,2);
  assert.match(tips.join(" "),/audio/);
  assert.match(tips.join(" "),/exposure/);
  assert.match(suggestions({lines:[]})[0],/FFmpeg/);
});
