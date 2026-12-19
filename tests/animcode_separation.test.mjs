import test from "node:test";
import assert from "node:assert/strict";
import {decodeMatte,blendCut,compositeCast} from "../web/ads/animcode_matte.js";
import {compileLayers,readLayers} from "../web/ads/animcode_layers.js";

function cut(...values){
  const buf=Buffer.alloc(values.length*3);
  values.forEach((v,i)=>buf.writeUIntBE(v,i*3,3));
  return {w:4,h:2,runs:buf.toString("base64"),z:0,arm:false};
}
test("spans preserve gaps and reject oversized or crossing runs",()=>{
  assert.deepEqual([...decodeMatte(cut(0,1,2,6,7,8))],[1,0,1,1,1,1,0,1]);
  for(const mask of [cut(0,9),cut(1,1),cut(1,4,3,7),{...cut(0,1),h:1e6}])
    assert.throws(()=>decodeMatte(mask));
});
test("transparent edges preserve foreground color",()=>{
  const src=new Uint8ClampedArray(16),dst=src.slice(0,4);
  src.set([90,125,167,255]);
  blendCut(src,dst,0,0,8,.5,.5);
  assert.deepEqual([...dst],[90,125,167,64]);
});
test("recreated layer objects reuse cached plates, without sharing between slots",()=>{
  const layers=[],images={},ctx={canvas:{width:960}};
  let calls=0;
  class MockCanvas{getContext(){return {drawImage(){},clearRect(){}};}}
  const run=new Function("images","ctx","W","layers","cutPlates","OffscreenCanvas","return ("+compositeCast.toString()+")")(
    images,ctx,1920,layers,()=>{calls++;return {clean:{width:960,height:540},pieces:[]};},MockCanvas);
  for(let f=0;f<168;f++){
    for(let i=0;i<2;i++){
      layers[i]={actors:[{cut:cut(1,4)}]};
      run(layers[i],{},1,new Map());
    }
  }
  assert.equal(calls,2);
  assert.equal(images.cutCache.size,2);
});
test("separated scenes preserve masks, tracking hooks and links",()=>{
  const actors=[{name:"Child",pins:{},tracks:{lean:[[0,1]],life:[[0,40]]},cut:cut(1,5)}];
  const rows=[{kind:"art",actors},{kind:"butterfly",link:{name:"Child",start:20,end:40}}];
  for(const legacy of [false,true])assert.deepEqual(readLayers(compileLayers(rows,false,false,legacy)),rows);
  for(const camera of [false,true])for(const mesh of [false,true]){
    const src=compileLayers(rows,mesh,camera);
    assert.match(src,/compositeCast\(layer,im,k,contacts\)/);
    assert.match(src,/blendCut\(src,dst,out,idx,below/);
    assert.match(src,/blendCut\(src,dst,at,n,m/);
    assert.doesNotThrow(()=>new Function(src));
  }
});
