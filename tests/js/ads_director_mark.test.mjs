import test from "node:test";
import assert from "node:assert/strict";
import {install,button,settle} from "./ads_dom.mjs";
import {h} from "../../web/ads/ui.js";
import {compact,contactDetails,dotButton,markPicker,markButton,qualityDetails,splitReview} from "../../web/ads/director_mark.js";

test("full frame quality shows edge failures even if visual votes passed",()=>{
  install();
  const report=qualityDetails({status:"failed",checks:{framing:"pass"},edge:"top",colour_match_percent:0,
    changed_percent:15,defect:"Faded fabric",changed_bounds:[0,0,200,30]});
  assert.match(report.textContent,/Problem found/);
  assert.match(report.textContent,/Faded fabric/);
  assert.match(report.textContent,/0% colour match/);
  assert.match(report.textContent,/Outside outline/);
});

test("split view can move from original to draft without sending any operations",()=>{
  const {document}=install();
  const stage=h("div",{});
  document.body.append(stage);
  const control=splitReview(stage,"original.png","draft.png");
  const input=control.querySelector("input");
  input.value="75";input.oninput();
  assert.equal(stage.querySelector('[alt="Original"]').style.clipPath,"inset(0 25% 0 0)");
  assert.equal(stage.querySelector('[alt="Draft"]').getAttribute("src"),"draft.png");
});

test("the hand check shows only evaluated relationships and separates uncertainty from a pass",()=>{
  install();
  assert.equal(contactDetails(null),null);
  const block=contactDetails({status:"unclear",checks:{digits:"occluded",grip:"unclear"},
    observations:{grip:"Handle hidden."}});
  assert.match(block.textContent,/Needs review/);
  assert.match(block.textContent,/Fingers · occluded/);
  assert.match(block.textContent,/Handle hidden/);
  assert.doesNotMatch(block.textContent,/Joined hands|Passed/);
});

test("the avatar opens only on request and the picker hides unavailable media",()=>{
  install();
  let asked=0;
  const button=dotButton("",()=>asked++);
  assert.equal(asked,0);
  assert.equal(button.getAttribute("aria-label"),"Ask Director");
  button.click();assert.equal(asked,1);
  const project={shots:{},scenes:[]},ctx={S:{data:{project}}};
  assert.equal(markPicker(ctx),null);
  const v={n:1,file:"source.png",sha256:"sha",status:"rejected"};
  project.library={CH_MILI:{id:"CH_MILI",versions:[v]}};
  assert.equal(markPicker(ctx),null);
  assert.equal(markButton(ctx,"still","S01",v),null);
  v.status="approved";assert.ok(markPicker(ctx));
});

test("a long lasso stays within the API limit with both endpoints preserved",()=>{
  const raw=Array.from({length:2208},(_,i)=>[i/2208,.6]);
  const points=compact(raw);
  assert.equal(points.length,256);
  assert.equal(raw[0],points[0]);assert.equal(raw.at(-1),points.at(-1));
  assert.ok(points.slice(1).every(([x],i)=>x>points[i][0]));
});

test("single edit stays the default and enabling auto repair never renders by itself",async()=>{
  const {document}=install();
  const S={name:"Rain",data:{project:{created:"abc",rev:5}}};
  const sent=[];
  const ctx={S,media:file=>file,post:(...args)=>sent.push(args),get:async()=>({job:null}),
    dialog:(title,body,actions)=>{
      const el=h("section",{},body,actions);document.body.append(el);return el;
    }};
  markButton(ctx,"still","S04",{file:"s.png",sha256:"sha",n:1}).click();
  await settle();
  const mode=document.body.querySelector('[aria-label="Repair mode"]');
  assert.equal(mode.value,"0");
  assert.ok(button(document.body,"Pin detail").disabled);
  const narrow=document.body.querySelector(".dm-narrow");
  assert.ok(narrow.hidden && narrow.querySelector("input").checked);
  assert.ok(button(document.body,"Make draft image").disabled);
  mode.value="3";mode.dispatchEvent(new Event("change"));
  assert.equal(narrow.hidden,false);
  assert.ok(button(document.body,"Start auto repair").disabled);
  assert.deepEqual(sent,[]);
});
