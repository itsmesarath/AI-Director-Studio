import test from "node:test";
import assert from "node:assert/strict";
import {cameraAt,cameraKeys,framingWarning} from "../web/ads/animcode_camera.js";
import {compileLayers,readLayers} from "../web/ads/animcode_layers.js";

const start={time:0,x:0,y:100,zoom:100,target:"face Child",blur:0};
const end={time:100,x:80,y:50,zoom:200,target:"hand Child",blur:50};
const anchors=new Map([["face Child",[.25,.25]],["hand Child",[.5,.75]]]);
test("interpolation, endpoints and deterministic seeking",()=>{
  const keys=cameraKeys([end,start]);
  assert.equal(cameraAt([],50).zoom,100);
  assert.equal(cameraAt(keys,100).x,75);
  assert.equal(cameraAt(keys,0).x,50);
  assert.deepEqual(cameraAt(keys,50,anchors).aim,[.375,.5]);
  assert.equal(cameraAt(keys,50).blur,25);
  for(let n=100;n>=0;n--){
    const lens=cameraAt(keys,n);
    for(const p of [lens.x,lens.y])assert.ok(Math.min(p,100-p)>=5000/lens.zoom-1e-10);
  }
  assert.equal(cameraAt(keys,100).zoom,200);
  assert.deepEqual(cameraAt(keys,100).aim,[.75,.5]);
});
test("unsafe framing and invalid camera keys",()=>{
  assert.equal(framingWarning(cameraAt([start],0),anchors),"");
  assert.match(framingWarning(cameraAt([end],100),anchors),/Child · eyes outside/);
  for(const rows of [[start,start],[{...end,x:NaN}],[{...end,y:-1}],[{...end,zoom:255}],[{...end,target:1}]])
    assert.throws(()=>cameraKeys(rows));
});
test("runtime tracking preserves saved source and both butterfly paths",()=>{
  const layers=[{kind:"art",actors:[{}]},{kind:"butterfly"}];
  const saved=compileLayers(layers);
  assert.deepEqual(readLayers(saved),layers);
  assert.doesNotMatch(saved,/captureAnchor/);
  for(const tracked of [true,false]){
    const src=compileLayers(layers,tracked,true);
    assert.match(src,/captureAnchor\("face /);
    assert.match(src,/captureAnchor\("hand /);
    assert.match(src,tracked?/captureWing\(/:/captureAnchor\('butterfly'/);
    assert.doesNotThrow(()=>new Function(src));
  }
  assert.equal(compileLayers(layers),saved);
});
