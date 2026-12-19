import test from "node:test";
import assert from "node:assert/strict";
import {reviewReady,reviewLabel} from "../../web/ads/auto_review.js";
import {correction,repairReferences} from "../../web/ads/scene_review.js";

test("review warning is bound to the check and can be acknowledged once for this card",()=>{
  let messages=0,painted=0;
  const ctx={toast:()=>messages++,S:{root:{querySelector:()=>null}}};
  const m={reviewWarning:"first",paintGo:()=>painted++};
  assert.ok(!reviewReady(ctx,m));
  assert.equal(painted,1);
  assert.equal(messages,1);
  m.reviewAck="first";
  assert.ok(reviewReady(ctx,m));
  m.reviewWarning="another";
  assert.ok(!reviewReady(ctx,m));
  assert.ok(reviewReady(ctx,{}));
});
test("manual decisions take priority over automated results",()=>{
  assert.equal(reviewLabel({state:"locating"}),"Finding the detail");
  assert.equal(reviewLabel({report:{result:"discrepancy",decision:"intentional"}}),"Intentional");
  assert.equal(reviewLabel({report:{result:"match",decision:"repair"}}),"Needs repair");
});
test("pinned props can guide a repair only while the pin matches the approval",()=>{
  const p={shots:{A:{continuity_pins:{lamp:{sha256:"a",state:"Off"}}}},
    library:{lamp:{name:"Brass lamp",approved:2,versions:[{n:2,file:"lamp.png",sha256:"a"}]}}};
  const links=repairReferences(p,"A",[]);
  const edit=correction({subject:"lamp",region:"Left",correction:"Restore the rim."},links);
  assert.deepEqual(edit.refs,["lamp"]);
  assert.match(edit.text,/Off/);
  p.shots.A.continuity_pins.lamp.sha256="old";
  assert.deepEqual(repairReferences(p,"A",[]),[]);
});
