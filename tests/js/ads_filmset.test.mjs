import test from "node:test";
import assert from "node:assert/strict";
import { freshLook, preset, shotIds, camera, crop, paint } from "../../web/ads/filmset_render.js";
import { lightReach, haze, rainReach } from "../../web/ads/set_depth.js";
import { suggest,toggleSurface,rainShadow } from "../../web/ads/set_surfaces.js";

test("weak detections stay optional and a distant roof needs explicit shelter",()=>{
  const s=suggest([{kind:"roof",score:.8},{kind:"leaves",score:.35},{kind:"umbrella",score:.75}],"map");
  assert.deepEqual(s,{digest:"map",enabled:[1,3],shelter:[3]});
  toggleSurface(s,3);
  assert.deepEqual(s.shelter,[]);
  toggleSurface(s,2);
  assert.deepEqual(s.enabled,[1,2]);
});

test("shelter follows the selected canopy, respects wind and ignores umbrella handles",()=>{
  const W=30,H=40,ids=new Uint8Array(W*H);
  for(let x=8;x<20;x++) ids[5*W+x]=1;
  for(let y=6;y<19;y++) ids[y*W+14]=1;
  const shade=wind=>rainShadow(ids,W,H,[1],wind,[{kind:"umbrella"}]);
  assert.equal(shade(0)[7*W+14],1);
  assert.equal(shade(0)[20*W+14],0);
  assert.equal(shade(0)[5*W+9],0);
  assert.equal(shade(90)[11*W+22],1);
  assert.equal(shade(-90)[11*W+22],0);
  assert.equal(rainShadow(ids,W,H,[],0).some(Boolean),false);
});

test("light is brightest on the lamp plane and a nearer wall occludes it",()=>{
  assert.equal(lightReach(.3,.3,.5,1),1);
  assert.ok(lightReach(.9,.3,.5,1)<.01);
  assert.ok(lightReach(.6,.3,.5,1)<lightReach(0,.3,.5,1));
  assert.equal(lightReach(.9,.3,.5,0),1);
});
test("distant mist, occluded rain and unoccluded foreground drops",()=>{
  assert.equal(haze(0,1),1);
  assert.equal(haze(1,1),0);
  assert.equal(rainReach(.7,.47,1),0);
  assert.equal(rainReach(.7,.98,1),1);
  assert.equal(rainReach(.7,.47,0),1);
});
test("lighting and weather presets keep the map and shelter",()=>{
  const source={...freshLook(),depth:{amount:89,dry:[[[0,0],[.5,.9],[.3,.7]]]}};
  assert.deepEqual(preset("Monsoon",source).depth,source.depth);
});

test("framing is bounded and reversible on a portrait, wide view and tall upload", () => {
  for (const ratio of [.56,1,3]) for (const zoom of [1,1.5,2,10]) for (const pan of [0,34,100]) {
    const frame=crop(ratio,zoom,pan,100-pan);
    const [x,y,w,h]=frame;
    assert.ok(x>=0 && x+w<=1.0001 && y>=0 && y+h<=1.0001 && Math.abs(h-w*ratio)<.0003);
    const c=camera(ratio,frame);
    const back=crop(ratio,c.zoom,c.pan,c.tilt);
    assert.ok(back.every((v,i)=>Math.abs(v-frame[i])<.00031));
  }
});
test("location links use exact item IDs in cut order", () => {
  const at=item=>({uses:[{role:"place",item}]});
  const p={scenes:[{shots:["B","X","A"]}],shots:{A:at("lane"),B:at("lane"),X:at("lane_night")}};
  assert.deepEqual(shotIds(p,"lane"),["B","A"]);
});
test("weather is deterministic at a fixed time, and original has no layers", () => {
  const rain = preset("Monsoon",freshLook());
  const run = (s,t) => {
    const lines=[];
    const c=new Proxy({moveTo:(x,y)=>lines.push([x,y]),createRadialGradient:()=>({addColorStop(){}}),
      createLinearGradient:()=>({addColorStop(){}})}, {get:(obj,key)=>obj[key] || (()=>{})});
    paint({width:200,height:350,getContext:()=>c},{},s,t);
    return lines;
  };
  assert.deepEqual(run(freshLook(),0),[]);
  assert.deepEqual(run(rain,0),run(rain,0));
  assert.notDeepEqual(run(rain,0),run(rain,1));
  assert.deepEqual(preset("Original",rain),freshLook());
});
