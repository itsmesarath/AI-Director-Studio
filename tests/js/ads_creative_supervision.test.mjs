import test from "node:test";
import assert from "node:assert/strict";
import {creativePanel,correction} from "../../web/ads/scene_review.js";
import {install} from "./ads_dom.mjs";

const creative={name:"Storm light",swatches:["#222222","#777777","#dedede"],rows:[
  {axis:"opening",label:"Story beat",expected:"She waits",observation:"She waits at the door",result:"match"},
  {axis:"lighting",label:"Lighting",expected:"Soft light",observation:"Hard shadows",result:"discrepancy",
    correction:"Adjust the lighting only in image 1."}]};
test("look evidence and a single scoped draft stay separate from the decision",()=>{
  install();
  let selected;
  const panel=creativePanel({creative},r=>{selected=r;});
  assert.match(panel.textContent,/Storm light/);
  assert.match(panel.textContent,/Hard shadows/);
  assert.match(panel.textContent,/Soft light/);
  assert.equal(selected,undefined);
  panel.querySelector("button").click();
  assert.deepEqual(correction(selected,[]),{text:creative.rows[1].correction,refs:[],detail:false});
  assert.equal(creativePanel({}),null);
  for(const decision of ["accepted","intentional"]){
    assert.equal(creativePanel({creative,decision},()=>{}).querySelector("button"),null);
  }
});
