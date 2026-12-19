import test from "node:test";
import assert from "node:assert/strict";
import {fadeAt,position} from "../../web/ads/rehearsal.js";

test("fade windows preserve the frame count and end in the selected color",()=>{
  const r={spec:{frames:24},fade_in:{color:"white",frames:4},fade_out:{color:"black",frames:6}};
  assert.deepEqual(fadeAt(r,0),{color:"white",alpha:1});
  assert.equal(fadeAt(r,3).alpha,0);
  assert.equal(fadeAt(r,10),null);
  assert.deepEqual(fadeAt(r,23),{color:"black",alpha:1});
});
test("camera and travel project both position and height",()=>{
  const a={start:[.25,.25],end:[.75,.75],height:.5,scale:1.2};
  assert.deepEqual(position(a,0,{x:0,y:0,scale:1}),{x:.25,y:.25,height:.5});
  assert.deepEqual(position(a,.5,{x:.25,y:.25,scale:.5}),{x:.5,y:.5,height:1.1});
});
