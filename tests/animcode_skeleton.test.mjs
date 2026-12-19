import test from "node:test";
import assert from "node:assert/strict";
import {solveChain,bodyPose} from "../web/ads/animcode_skeleton.js";
import {readLayers,compileLayers} from "../web/ads/animcode_layers.js";

const near=(x,y)=>assert.ok(Math.abs(x-y)<1e-5,x+" vs "+y);
const distance=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const pins={left:[48,10],right:[52,10],neck:[50,20],root:[50,49],
  shoulder:[43,22],elbow:[40,30],wrist:[45,45],tip:[46,48],
  hip:[45,50],knee:[45,70],ankle:[45,90],hipb:[55,50],kneeb:[55,70],ankleb:[55,90]};
const actor={name:"Test",pins,tracks:{walk:[[0,56]],pace:[[0,60]]}};
test("two-bone reach clamps without changing bone lengths or flipping the elbow",()=>{
  for(const direction of [1,-1])for(const x of [0,.5,2,6,9,10,90]){
    const s=solveChain([0,0],[3,4*direction],[6,0],[3,1],[x+3,1]);
    near(distance(s.joint,[3,1]),5);
    near(distance(s.joint,s.end),5);
    near(distance([3,1],s.end),Math.min(x,10));
    assert.equal(s.limited,x>10);
    assert.ok((s.joint[1]-1)*direction>=0);
  }
  assert.equal(solveChain([1,1],[1,1],[1,4],[1,1],[0,9]),null);
  const folded=solveChain([0,0],[2,0],[6,0],[0,0],[0,0]);
  near(distance(folded.end,[0,0]),2);
  assert.ok(folded.limited);
});

test("walk support alternates with bounded ankles and is seek independent",()=>{
  const pose=t=>bodyPose(actor,1000,1000,t/3,t);
  const ankle=(p,n)=>p.bones.find(b=>b.name===n+" end").A;
  const a=pose(.25),b=pose(.75);
  assert.ok(ankle(a,"leg")[1]<890);
  near(ankle(a,"legb")[1],900);
  near(ankle(b,"leg")[1],900);
  assert.ok(ankle(b,"legb")[1]<890);
  assert.deepEqual(pose(.25).bones,a.bones);
  near(distance(ankle(pose(1.25),"leg"),ankle(a,"leg")),0);
  const varying={...actor,tracks:{...actor.tracks,pace:[[0,40],[100,80]]}};
  near(distance(ankle(bodyPose(varying,1000,1000,1,3),"leg"),ankle(pose(0),"leg")),0);
});

test("hand and head inherit the skeleton and saved scripts reopen",()=>{
  const rig={...actor,tracks:{armx:[[0,-5]],army:[[0,-8]],lean:[[0,2]],life:[[0,65]],curl:[[0,8]]}};
  const pose=bodyPose(rig,1000,1000,.4,3);
  assert.ok(pose.body([500,100])[0]>500);
  const end=pose.bones.find(b=>b.name==="arm end");
  near(distance(end.B,pose.hands.arm(end.b)),0);
  assert.ok(end.B[1]<end.b[1]);
  const rows=[{kind:"art",actors:[rig]},{kind:"butterfly",link:{name:"Test",start:20,end:60}}];
  assert.deepEqual(readLayers(compileLayers(rows)),rows);
  for(const camera of [false,true])for(const wing of [false,true]){
    const code=compileLayers(rows,wing,camera);
    assert.match(code,/return skinBody/);
    assert.equal(code.includes("const markers=new Map()"),camera);
    assert.doesNotThrow(()=>new Function(code));
  }
});
