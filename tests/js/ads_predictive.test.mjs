import test from "node:test";
import assert from "node:assert/strict";
import {pictureNames,stateLine,needsDecision,directed,interactionPlan,scultaPose} from "../../web/ads/predictive.js";
import {install} from "./ads_dom.mjs";
import {stillPictures} from "../../web/ads/still_logic.js";

const p={library:{A:{name:"Father"},B:{name:"Daughter"}}};
test("the pose diagram and Sculta assembly share contact coordinates without project text",()=>{
  install();
  const pose={width:500,height:600,actors:[{item:"Injected = box(1,1,1)",height:400,x:250,feet:550,
    arms:[{kind:"grip",hand:"left",points:[[292,230],[285,310],[260,290],[250,270]]}]}],
    shaft:{top:[250,120],grip:[250,270],base:[250,340]}};
  const card={id:"S01",pose,source:"built",interaction:{guidance:"Grip",hands:[],grips:[]}};
  const view=interactionPlan(p,card);
  assert.match(view.textContent,/Pose guide · Image 1/);
  assert.match(view.textContent,/Export Sculta pose/);
  assert.doesNotMatch(interactionPlan(p,{...card,source:"typed"}).textContent,/Export Sculta/);
  const script=scultaPose(pose);
  assert.match(script,/contact\d+ = sphere.*move\(0.00000,-0.15000,1.65000\)/);
  assert.match(script,/prop\d+ = tube/);
  assert.doesNotMatch(script,/Injected|NaN|undefined/);
});
test("interaction preview keeps the grip and joined hands distinct and labels manual prompts",()=>{
  install();
  const card={source:"accepted",interaction:{contact:"joined",guidance:"Keep the handle clear.",
    grips:[{owner:"A",item:"Umbrella",hand:"left",origin:"First cut"}],
    hands:[{person:"A",hand:"right"},{person:"B",hand:"left"}]}};
  const text=interactionPlan(p,card).textContent;
  assert.ok(directed(card));
  assert.match(text,/Father · left hand/);
  assert.match(text,/Father · right hand ↔ Daughter · left hand/);
  assert.match(text,/Saved wording/);
  assert.equal(interactionPlan(p,{}),null);
});
test("director flags actions, drafts and the extra crop in physical image order",()=>{
  assert.equal(directed({blocked:"missing"}),false);
  assert.equal(directed({director:{actions:[],variants:[{}]}}),true);
  assert.equal(directed({director:{actions:["paired"],variants:[]}}),true);
  const support=[{item:"B",detail:"footwear",detail_of:2}];
  const rows=stillPictures({inputs:[{item:"A"},{item:"B"}],support});
  assert.equal(rows[2].label,"Footwear from picture 2");
  assert.equal(pictureNames(p,rows[2].input),"Daughter · footwear from picture 2");
});
test("preflight consent follows the current run card",()=>{
  const m={card:{prediction:{key:"one",confirm:true}}};
  assert.ok(needsDecision(m));
  m.predictionAck="one";
  assert.ok(!needsDecision(m));
  m.card.prediction.key="two";
  assert.ok(needsDecision(m));
});
test("the full design follows the tight crop and identifies the owner",()=>{
  const support=[{item:"B",owner_of:1}];
  const rows=stillPictures({inputs:[{item:"B",detail:"footwear"}],support});
  assert.equal(rows[1].input,support[0]);
  assert.equal(pictureNames(p,support[0]),"Daughter · owner of picture 1");
  const pictures=stillPictures({collage:true,inputs:[],anchor:{id:"S01"},support:[{design_of:1,item:"prop"}]});
  assert.equal(pictures[2].input.item,"prop");
});
test("planned changes and handoffs display in chronological order",()=>{
  assert.equal(stateLine(p,{entry:"closed",exit:"open"}),"closed → open");
  assert.equal(stateLine(p,{owner:"A",end_owner:"B"}),"Father → Daughter");
});
