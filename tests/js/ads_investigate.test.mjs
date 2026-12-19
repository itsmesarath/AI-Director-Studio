import test from "node:test";
import assert from "node:assert/strict";
import {signals} from "../../web/ads/investigate.js";

test("a gap targets the missed sample, and motion starts at the active trim",()=>{
  const data={start:15,labels:{lamp:["OB_LAMP"]},report:{
    samples:[15,20,25].map(frame=>({id:"S01",frame})),
    flags:[{reason:"Detection gap",label:"lamp",sample:2,prior:0}],
    marks:[{frame:12,reason:"One-frame reversal"}]}};
  const [gap,motion]=signals(data);
  assert.equal(gap.frame,20);
  assert.deepEqual(gap.items,["OB_LAMP"]);
  assert.equal(motion.frame,27);
  assert.equal(motion.before,26);
});
test("cross-shot reference stays on the previous shot",()=>{
  const [flag]=signals({start:0,labels:{shirt:["A","B"]},report:{
    samples:[{id:"A",frame:98},{id:"B",frame:0}],marks:[],
    flags:[{reason:"Appearance across cut",label:"shirt",sample:1,prior:0}]}});
  assert.equal(flag.source,"A");
  assert.equal(flag.before,98);
  assert.equal(flag.frame,0);
  assert.deepEqual(flag.items,["A","B"]);
});
