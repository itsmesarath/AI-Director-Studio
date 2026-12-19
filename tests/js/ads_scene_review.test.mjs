import test from "node:test";
import assert from "node:assert/strict";
import {reviewQueue,correction,anatomyPanel} from "../../web/ads/scene_review.js";
import {install} from "./ads_dom.mjs";
test("review opens the targeted repair only on request, preserving the original row after sorting",()=>{
  install();
  const row={axis:"accessory",label:"Father · wristwatch",result:"discrepancy",observation:"Two watches",
    points:[[0,0],[1,0],[1,1]],prompt:"Remove the duplicate",box:[.2,.3,.4,.5]};
  let selected;
  const report={anatomy:[{axis:"grip",label:"Grip",result:"match"},row]};
  const view=anatomyPanel(report,{file:"v.png"},f=>f,null,r=>{selected=r;});
  assert.equal(selected,undefined);
  assert.match(view.textContent,/Repair this area/);
  view.querySelector("button").click();
  assert.equal(selected,row);
  assert.equal(report.anatomy.indexOf(row),1);
});
test("anatomical review prioritizes uncertain contact, shows the real crop and preserves hidden digits",()=>{
  install();
  assert.equal(anatomyPanel({}),null);
  const rows=[{axis:"grip",label:"Grip",observation:"Curled fingers",result:"match",checks:{digits:"occluded"},box:[.1,.2,.3,.4]},
    {axis:"join",label:"Joined hands",result:"unclear",observation:"No hand detected here",box:[.3,.5,.5,.7]}];
  const view=anatomyPanel({anatomy:rows},{file:"still.png",width:800,height:1200},f=>"/media/"+f,()=>{});
  assert.match(view.textContent,/Anatomy · 1 to review/);
  assert.match(view.textContent,/Joined hands.*Curled fingers.*partly hidden/);
  assert.equal(view.querySelector("img").getAttribute("src"),"/media/still.png");
  assert.equal(view.querySelector("button"),null);
});
test("composition fixes do not lock the camera or light they change",()=>{
  const edit=correction({category:"composition",axis:"lighting",subject:"frame",region:"Light & shadows",correction:"Diffuse the light."},[]);
  assert.deepEqual(edit.refs,[]);
  assert.match(edit.text,/Diffuse the light/);
  assert.doesNotMatch(edit.text,/Preserve.*lighting/);
});
test("composition repairs remap the location reference to the edit slot",()=>{
  const edit=correction({category:"composition",axis:"background",subject:"porch",region:"Location geometry",correction:"Restore the door from image 5."},[{id:"porch",name:"Porch",file:"p.png"}]);
  assert.deepEqual(edit.refs,["porch"]);
  assert.match(edit.text,/from image 2/);
  assert.doesNotMatch(edit.text,/image 5/);
});
test("reviewed batch excludes existing takes, unapproved and unresolved frames",()=>{
  const ready=decision=>({ready:true,report:{decision}});
  assert.deepEqual(reviewQueue(["D","A","B","C","E"],{A:ready("repair"),B:ready("accepted"),C:{...ready("accepted"),ready:false},D:ready("intentional")}),["D","B"]);
});
test("repair uses only the requested approved crop and current prop state",()=>{
  const edit=correction({subject:"hat",region:"Left",correction:"Restore stripes"},[{id:"coat",file:"a"},{id:"hat",file:"b",crop:"canopy",state:"Closed"}]);
  assert.deepEqual(edit.refs,["hat"]);
  assert.ok(edit.detail && edit.text.includes("Closed"));
});
