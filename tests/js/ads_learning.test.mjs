import test from "node:test";
import assert from "node:assert/strict";
import {origin,summary} from "../../web/ads/learning.js";
import {directed} from "../../web/ads/predictive.js";

test("the learning history distinguishes approval, preferences and rejected takes",()=>{
  assert.equal(origin({id:"S01",n:3}),"S01 · v3");
  assert.equal(origin({id:"S04",takes:[3,2]}),"S04 · Take 3, 2");
  assert.equal(summary({action:"avoid"}),"Excluded");
  assert.equal(summary({action:"teach"}),"Guidance saved");
  assert.equal(summary({action:"prefer",active:false}),"Preferred · Outdated");
  assert.equal(summary({correction:true}),"Approved edit");
  assert.equal(summary({takes:[3],reason:"face"}),"Rejected · face");
});
test("learned direction is visible even without other automatic changes",()=>{
  assert.ok(directed({lessons:[{origin:"S01"}]}));
  assert.ok(!directed({lessons:[]}));
});
