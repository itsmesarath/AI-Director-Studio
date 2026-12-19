import test from "node:test";
import assert from "node:assert/strict";
import {arcLabel,shotAlerts} from "../../web/ads/emotion.js";

test("distinguish camera, focus and review-only cuts",()=>{
  assert.equal(arcLabel({camera:{camera:"slow push in"}}),"Camera move");
  assert.equal(arcLabel({camera:{look:"Diffuse"}}),"Focus");
  assert.equal(arcLabel({readonly:true}),"Review");
});
test("use one alert per shot even when several references need review",()=>{
  const visuals={S01:{risks:[]},S02:{risks:[{stop:true},{stop:false}]},S03:{risks:[{stop:false}]}};
  assert.deepEqual(shotAlerts(visuals),["S02","S03"]);
});
