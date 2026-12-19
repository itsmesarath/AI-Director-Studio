import test from "node:test";
import assert from "node:assert/strict";
import {poseAt} from "../../web/ads/acting.js";
import {fields,delayLimit,change} from "../../web/ads/performance.js";

const play={cue:{actor:"a",expression:"warmth",gaze:"script",strength:2,breath:"catch",beat:30,delay:800},
  seconds:2,beat:.6,response:1.4,blink:.4,dx:-1,dy:1};
const data={play,cast:{a:"Ann",b:"Bea",c:"Cara"},visible:{a:"Ann",c:"Cara"},size:"MS"};

test("attention, blink and facial response seek independently",()=>{
  assert.equal(poseAt(play,.4).blink,1);
  assert.equal(poseAt(play,.4).attention,0);
  assert.equal(poseAt(play,.8).dx,-1);
  assert.equal(poseAt(play,.8).weight,0);
  assert.equal(poseAt({...play,held:true},0).dy,1);
  assert.equal(poseAt(play,1.9).weight,.79);
  assert.ok(poseAt(play,1.6).breath>1);
  assert.deepEqual(poseAt(play,.4),poseAt(play,.4));
});
test("target options follow framing and reset on directional gaze",()=>{
  assert.equal(change(data,"gaze","partner").target,"b");
  const cue=change(data,"gaze","mutual");
  assert.equal(cue.target,"c");
  assert.equal(change({...data,play:{...play,cue}},"gaze","up").target,"");
  for(const size of ["CU","MCU","ECU"]){
    const gaze=fields({...data,size}).find(f=>f[0]==="gaze");
    assert.ok(!gaze[2].some(([k])=>k==="mutual"));
  }
});
test("later beats shorten hesitation inside the cut",()=>{
  assert.equal(delayLimit(1,75),130);
  assert.equal(change(data,"beat",75).delay,380);
  assert.equal(data.play.cue.delay,800);
});
