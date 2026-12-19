import test from "node:test";
import assert from "node:assert/strict";
import {statePanel,correction} from "../../web/ads/scene_review.js";
import {install} from "./ads_dom.mjs";

const row={name:"Ana",subject:"A",region:"left sleeve",field:"moisture",category:"opening state",
  origin:"S01",phase:"exit",source:"script",expected:"left sleeve wet",observation:"Light cotton",
  comparison:"A dry sleeve",result:"discrepancy",correction:"Restore the wet left sleeve."};
test("the state review exposes provenance and only prepares the selected correction",()=>{
  install();
  let selected;
  const panel=statePanel({state_checks:[row]},r=>{selected=r;});
  assert.match(panel.textContent,/S01 exit/);
  assert.match(panel.textContent,/A dry sleeve/);
  assert.equal(selected,undefined);
  panel.querySelector("button").click();
  assert.equal(selected,row);
  const draft=correction(selected,[{id:"A",name:"Ana",file:"ana.png",state:"old dry shirt"}]);
  assert.deepEqual(draft.refs,["A"]);
  assert.match(draft.text,/wet left sleeve/);
  assert.doesNotMatch(draft.text,/old dry shirt/);
});
test("no state edit for hidden, matched or intentionally resolved findings",()=>{
  install();
  assert.equal(statePanel({}),null);
  for(const [result,decision] of [["unclear",""],["match",""],["discrepancy","accepted"],["discrepancy","intentional"]]){
    const panel=statePanel({state_checks:[{...row,result}],decision},()=>{});
    assert.equal(panel.querySelectorAll("button").length,0);
  }
});
