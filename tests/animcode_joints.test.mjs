import test from "node:test";
import assert from "node:assert/strict";
import {jointPose,joints} from "../web/ads/animcode_joints.js";
import {compileLayers,readLayers} from "../web/ads/animcode_layers.js";

const pins={left:[46,10],right:[54,10],root:[50,50],neck:[50,19],
  shoulder:[38,20],elbow:[30,33],wrist:[27,46],tip:[25,53],
  shoulderb:[62,20],elbowb:[66,33],wristb:[71,46],tipb:[75,51],
  hip:[45,50],knee:[43,70],ankle:[45,90],toe:[40,92],
  hipb:[55,50],kneeb:[58,70],ankleb:[56,90],toeb:[62,92]};
const actor=tracks=>({pins,tracks,name:"Cast"});
const length=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const close=(a,b)=>assert.ok(length(a,b)<1e-6);
const pose=(tracks,u=.5)=>jointPose(actor(tracks),1000,1000,u,7*u);
const at=(result,key)=>result.bones.filter(b=>b.name===key||b.name===key+" end");
test("all joint limits preserve connected chains and lengths during a reverse seek",()=>{
  const tracks=Object.fromEntries(Object.entries(joints).map(([k,[,a]])=>[k,[[0,-a],[50,a],[100,-a]]]));
  const mid=pose(tracks).bones;
  for(const u of [0,.15,.5,.75,1,.5]){
    const rig=pose(tracks,u);
    for(const name of ["arm","armb","leg","legb"]){
      const [a,b,c]=at(rig,name);
      close(a.B,b.A);close(b.B,c.A);
      for(const bone of [a,b,c])assert.ok(Math.abs(length(bone.a,bone.b)-length(bone.A,bone.B))<1e-6);
      if(name.startsWith("arm"))close(rig.hands[name](c.b),c.B);
    }
    if(u===.5)assert.deepEqual(rig.bones,mid);
  }
});
test("distal keys leave the elbow, wrist, ankle and opposite arm at rest",()=>{
  const base=pose({}),rig=pose({hand:[[0,15]],footb:[[0,-12]]});
  assert.deepEqual(at(rig,"armb"),at(base,"armb"));
  for(const name of ["arm","legb"]){
    const chain=at(rig,name);
    close(chain[0].B,chain[0].b);close(chain[1].B,chain[1].b);
    assert.ok(length(chain[2].b,chain[2].B)>3);
  }
});
test("chest carries the shoulders and head, leaving walking leg targets intact",()=>{
  const walk={walk:[[0,50]],pace:[[0,66]]};
  const base=pose(walk),rig=pose({...walk,chest:[[0,8]]});
  assert.deepEqual(at(rig,"leg"),at(base,"leg"));
  assert.ok(length(rig.body([500,100]),base.body([500,100]))>10);
  close(at(rig,"arm")[0].A,rig.bones.find(b=>b.name==="collar").B);
});
test("compiled contact, gaze and camera use the articulated pose and reopen",()=>{
  const rows=[{kind:"art",actors:[actor({follow:[[0,80]],hand:[[0,7]]})]}];
  const src=compileLayers(rows,false,true);
  assert.match(src,/jointPose\(owner,w,h,u,t\).hands.arm/);
  assert.match(src,/const pose=jointPose\(/);
  assert.match(src,/captureAnchor\("hand "/);
  assert.deepEqual(readLayers(compileLayers(rows)),rows);
});
