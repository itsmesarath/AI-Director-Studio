import test from "node:test";
import assert from "node:assert/strict";
import {agreement,selection,detailSummary} from "../../web/ads/visual_intelligence.js";

test("verification reports coverage separately from an approval",()=>{
  assert.equal(detailSummary({view:2,design:"Young Father",label:"shirt",matches:3,frames:[5,9,13,17,21]}),
    "View 2 · Young Father · shirt · 3 / 5 located");
  assert.equal(detailSummary({view:1,label:"hand",matches:0,frames:[0]}),"View 1 · hand · 0 / 1 located");
});

test("detail selection can be drawn backwards and never leaves the frame",()=>{
  assert.deepEqual(selection([.75,.5],[-1,-1]),[0,0,.75,.5]);
  assert.deepEqual(selection([.25,.25],[2,2]),[.25,.25,.75,.75]);
});
test("agreement requires independent detectors with substantial area overlap",()=>{
  const a={source:"owl",box:[0,0,.5,.5]};
  const b={source:"grounding",box:[.1,0,.5,.5]};
  assert.ok(agreement(a,b));
  assert.ok(!agreement(a,a));
  assert.ok(!agreement({...a,source:"reference"},b));
  assert.ok(!agreement(a,{...b,box:[.25,.25,.5,.5]}));
});
