import test from "node:test";
import assert from "node:assert/strict";
import {defaults,renderFX,envelope} from "../../web/ads/fx_render.mjs";
const pixels=()=>Uint8ClampedArray.from({length:160*90*4},(_,i)=>i%4===3?255:i%238);
test("Neutral and zero strength preserve the frame",()=>{
  for (const fx of [defaults,{...defaults,weather:"rain",density:90,light:90,start:0}]) {
    const data=pixels();renderFX(data,160,90,fx,0,25);assert.deepEqual(data,pixels());
  }
});
test("Three strength keys land exactly on their times",()=>{
  const keys={start:5,middle:80,end:45};
  assert.deepEqual([0,.5,1].map(t=>envelope(keys,t)),[.05,.8,.45]);
});
test("Seeking to a frame reproduces the weather and preserves alpha",()=>{
  for(const weather of ["rain","snow","dust","fog"]){
    const fx={...defaults,weather,density:80};
    const make=f=>{const p=pixels();renderFX(p,160,90,fx,f,48);return p;};
    const first=make(3);
    assert.notDeepEqual(first,make(17));assert.deepEqual(first,make(3));
    assert.ok(first.every((v,i)=>i%4!==3||v===255));
  }
});
test("Lens controls change the image",()=>{
  for(const key of ["glow","focus","blur","light","grain","leak","flare"]){
    const data=pixels();renderFX(data,160,90,{...defaults,[key]:95},8,24);
    assert.notDeepEqual(data,pixels(),key);
  }
});
