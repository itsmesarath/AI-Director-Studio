import test from "node:test";
import assert from "node:assert/strict";
import {comparison} from "../../web/ads/temporal.js";

test("pairs are chosen by correspondence even if detector order changes",()=>{
  const sam=[{regions:[{track:0},{track:1}]},{regions:[{track:1,previous:1},{track:0,previous:0}]}];
  assert.equal(comparison(sam,1,0).match,sam[0].regions[1]);
  assert.equal(comparison(sam,0,0).before,undefined);
});
test("baseline and gaps never substitute the first region",()=>{
  const sam=[{regions:[{track:4},{track:5}]},{regions:[]},{regions:[{track:5},{track:6}]}];
  assert.equal(comparison(sam,2,0,0).match,sam[0].regions[1]);
  assert.equal(comparison(sam,2,1,0).match,undefined);
  assert.equal(comparison(sam,1,0).selected,undefined);
});
