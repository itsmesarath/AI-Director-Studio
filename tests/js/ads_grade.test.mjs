import test from "node:test";
import assert from "node:assert/strict";
import {bake, defaults, readCube, writeCube, encode} from "../../web/ads/grade_logic.js";

test("3D LUT order and trilinear resampling",()=>{
  const text="TITLE \"Identity\"\nLUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n";
  assert.deepEqual(readCube(text),bake(defaults));
  assert.throws(()=>readCube(text+"0 0 0"));
  assert.throws(()=>readCube(text.replace("1 0 0","1 nan 0")));
  assert.throws(()=>readCube("DOMAIN_MAX 2 2 2\n"+text));
});

test("saved LUT imports unchanged and mixing at zero bypasses it",()=>{
  const lut=bake({...defaults,look:"coast",mix:65,ev:1,shadows:5});
  const source=encode(readCube(writeCube(lut)));
  assert.deepEqual(bake({...defaults,look:"custom",source}),lut);
  assert.deepEqual(bake({...defaults,look:"custom",source,mix:0}),bake(defaults));
});

test("silver produces a neutral grayscale",()=>{
  const lut=bake({...defaults,look:"silver"});
  for(let i=0;i<lut.length;i+=3) assert.ok(lut[i]===lut[i+1] && lut[i]===lut[i+2]);
});
