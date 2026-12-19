import test from "node:test";
import assert from "node:assert/strict";
import {fingerPose} from "../web/ads/animcode_living.js";
import {compileLayers,readLayers} from "../web/ads/animcode_layers.js";
import {land} from "../web/ads/animcode_character.js";

const rotate=([x,y],[a,b],angle)=>[a+(x-a)*Math.cos(angle)-(y-b)*Math.sin(angle),b+(y-b)*Math.cos(angle)+(x-a)*Math.sin(angle)];
const pose={wrist:[45,75],tip:[53,46],knuckle:[48,53]};
const actor={name:"Child",pins:{...pose,left:[25,35],right:[35,35],elbow:[30,80]},tracks:{life:[[0,45]],curl:[[0,-8],[100,8]],follow:[[0,100]]}};
const rows=[{kind:"art",actors:[actor]}, {kind:"butterfly",link:{name:"Child",start:42,end:61}}];

test("curl preserves bone length and the inverse maps the fingertip back",()=>{
  for(let degrees=-18;degrees<=18;degrees++){
    const {end,joint,len,angle}=fingerPose(pose,degrees,rotate);
    assert.ok(Math.abs(len-Math.hypot(end[0]-joint[0],end[1]-joint[1]))<1e-10);
    const original=rotate(end,joint,-angle);
    assert.ok(Math.hypot(original[0]-53,original[1]-46)<1e-10);
  }
  assert.equal(fingerPose({},12,rotate).angle,0);
  assert.deepEqual(fingerPose({...pose,knuckle:undefined},0,rotate).end,pose.tip);
});

test("perching follows the joint chain through every contact frame at both resolutions",()=>{
  const move=new Function("W","H","u","mix","key","return ("+land.toString()+")");
  const mix=(a,b,t)=>a+(b-a)*t;
  for(const height of [540,1080]){
    let count=0;
    for(let i=0;i<168;i++){
      const u=i/167;
      if(u*100<42||u*100>61)continue;
      const {end}=fingerPose(pose,18*Math.sin(u*10),rotate);
      const hand=rotate(rotate(end,pose.wrist,u*.4),actor.pins.elbow,u*-.2);
      const key=(t,a,b,from=0,to=1)=>mix(from,to,Math.min(1,Math.max(0,(t-a)/(b-a))));
      const contact=move(height*16/9,height,u,mix,key);
      const [x,y,air]=contact(rows[1],new Map([["Child",hand]]),0,0,65,0);
      assert.equal(air,0);
      assert.ok(Math.abs(x-hand[0])<1e-10 && Math.abs(y+height*.0065-hand[1])<1e-10);
      count++;
    }
    assert.equal(count,31);
  }
});

test("saved living tracks round-trip and combine with either butterfly and camera mode",()=>{
  const code=compileLayers(rows);
  assert.deepEqual(readLayers(code),rows);
  assert.match(code,/function livingPose/);
  assert.doesNotMatch(compileLayers([{kind:"art",actors:[{...actor,tracks:{}}]}]),/livingPose/);
  for(const camera of [false,true])for(const mesh of [false,true]){
    const src=compileLayers(rows,mesh,camera);
    assert.match(src,/rotate\(finger.end,wrist,turn\)/);
    if(camera)assert.match(src,/captureAnchor\("hand /);
    assert.doesNotThrow(()=>new Function(src));
  }
});
