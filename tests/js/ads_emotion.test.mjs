import test from "node:test";
import assert from "node:assert/strict";
import {summary,arcLabel,cutName} from "../../web/ads/emotion.js";
import {poseAt} from "../../web/ads/acting.js";

const play={entry:"tears",cue:{actor:"a",expression:"sadness",strength:1,breath:"quiet"},seconds:3,beat:.6,response:1,dx:0,dy:0};
test("readable transitions and one-based cut labels",()=>{
  assert.equal(cutName("S03/10"),"S03.11");
  assert.equal(arcLabel({play,previous:{emotion:"tears"}}),"Eyes well up → Sadness");
  assert.equal(arcLabel({play,previous:{emotion:"sadness"}}),"Hold · Sadness");
  assert.equal(arcLabel({motion:"Wave"}),"Gesture");
  assert.equal(poseAt(play,0).entry,"tears");
  assert.equal(poseAt(play,2).reaction,1);
});
test("counts only included cuts and distinct linked actors",()=>{
  assert.deepEqual(summary({rows:[{included:true,play},{included:true,play,motion:"Tilt"},{included:false,motion:"Wave"}]}),
    {actors:1,count:2,gestures:1});
});
