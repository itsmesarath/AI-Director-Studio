import test from "node:test";
import assert from "node:assert/strict";
import {makeSurface,poseSurface,paintSurface,surfaceBones} from "../web/ads/animcode_mesh.js";
import {jointPose} from "../web/ads/animcode_joints.js";
import {blendCut} from "../web/ads/animcode_matte.js";
import {compileLayers,readLayers} from "../web/ads/animcode_layers.js";

const w=389,h=211;
const pixels=new Uint8ClampedArray(w*h*4);
for(let y=21;y<h-5;y++)for(let x=85;x<316;x++)pixels.set([x%255,y,110,255],(y*w+x)*4);
const actor={
  name:"A",pins:{left:[45,28],right:[55,28],root:[50,84],neck:[50,43],cloth:[54,65],
    shoulder:[39,45],elbow:[30,68],wrist:[28,48],tip:[27,38]},
  tracks:{chest:[[0,0],[50,-4],[100,0]],forearm:[[0,0],[50,8],[100,0]]},
  mesh:{detail:2,shape:76,blend:48,fabric:48},cut:{z:0,arm:true}
};
function pose(mesh,a,t){
  const rig=jointPose(a,w,h,t,7*t);
  poseSurface(mesh,rig.bones,a,"whole",t,7*t);
  return mesh.pos.slice();
}
test("a stationary clipped mesh has no missing pixels at shared edges",()=>{
  for(const detail of [1,2,3]){
    const mesh=makeSurface(w,h,pixels,detail);
    pose(mesh,{...actor,tracks:{},mesh:{...actor.mesh,fabric:0}},0);
    const dst=new Uint8ClampedArray(pixels.length);
    paintSurface(mesh,pixels,dst,blendCut);
    assert.ok(dst.every((v,i)=>v===pixels[i]));
    assert.ok(mesh.faces.length>0);
  }
  assert.ok(makeSurface(w,h,pixels,3).faces.length>makeSurface(w,h,pixels,1).faces.length);
  assert.equal(makeSurface(w,h,new Uint8ClampedArray(pixels.length),2).faces.length,0);
});
test("shape constraints reduce stretch and mesh controls survive reverse seeking",()=>{
  const mesh=makeSurface(w,h,pixels,2),a=pose(mesh,actor,.44);
  const alt=extra=>pose(mesh,{...actor,mesh:{...actor.mesh,...extra}},.44);
  const strain=xy=>{
    let total=0;
    for(let i=0;i<mesh.edges.length;i+=3){
      const p=mesh.edges[i],q=mesh.edges[i+1];
      total+=(Math.hypot(xy[p]-xy[q],xy[p+1]-xy[q+1])-mesh.edges[i+2])**2;
    }
    return total;
  };
  assert.ok(strain(alt({shape:90}))<strain(alt({shape:0})));
  assert.ok(a.some((v,i)=>v!==mesh.rest[i]));
  assert.notDeepEqual(alt({fabric:0}),a);
  assert.notDeepEqual(alt({blend:3}),a);
  pose(mesh,actor,1);pose(mesh,actor,.05);
  assert.deepEqual(pose(mesh,actor,.44),a);
});
test("upper arm and split sleeve have a common hinge",()=>{
  const rig=jointPose(actor,w,h,.5,3.5);
  const arm=surfaceBones(rig,"arm"),body=surfaceBones(rig,"torso");
  assert.equal(arm.length,2);
  assert.deepEqual(body.find(b=>b.name==="arm").B,arm[0].A);
});
test("mesh-only scenes can be reopened and compiled with camera anchors",()=>{
  const rows=[{kind:"art",actors:[{...actor,tracks:{}}]}];
  for(const tracked of [false,true]){
    const source=compileLayers(rows,tracked,tracked);
    assert.match(source,/return meshSkin\(plate/);
    assert.match(source,/function paintSurface/);
    assert.doesNotThrow(()=>new Function(source));
    if(!tracked)assert.deepEqual(readLayers(source),rows);
  }
  const base=structuredClone(rows);delete base[0].actors[0].mesh;
  assert.doesNotMatch(compileLayers(base),/paintSurface/);
});
