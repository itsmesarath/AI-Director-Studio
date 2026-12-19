import test from "node:test";
import assert from "node:assert/strict";
import {armLine} from "../../web/ads/rehearsal.js";
import {controls,changeCue} from "../../web/ads/choreography.js";

const r={actors:[{id:"A",figure:true,person:true},{id:"B",figure:true,person:true},{id:"P",person:false}],
  cue:{lead:"A",partner:"B",prop:"",touch:"join",grip:"none"}};
test("changing performers never picks the same partner",()=>{
  assert.equal(changeCue(r,"lead","B").partner,"A");
  assert.equal(r.cue.lead,"A");
});
test("transfer uses one prop and frees both gripping hands",()=>{
  const cue=changeCue(r,"grip","pass");
  assert.equal(cue.touch,"none");
  assert.equal(cue.prop,"P");
  assert.equal(changeCue({...r,cue},"grip","none").prop,"");
  const fields=controls({...r,cue}).map(c=>c[0]);
  assert.ok(fields.includes("receive")&&!fields.includes("touch"));
});
test("only the choreographed arm follows its solved contact",()=>{
  const actor={arms:{"-1":[[1,2,3,4]]}};
  const base=[[0,0],[0,1],[0,2],[0,3]];
  assert.deepEqual(armLine(actor,1,0,base),[[0,0],[0,1],[1,2],[3,4]]);
  assert.equal(armLine(actor,3,0,base),base);
  assert.equal(armLine(actor,2,0,base),base);
});
