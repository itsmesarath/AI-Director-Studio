import test from "node:test";
import assert from "node:assert/strict";
import {poseAt,posePins,registerBones,shiftPoseImages,packPoses,unpackPoses,closePoseHoles} from "../web/ads/animcode_poses.js";
import {compileLayers,readLayers} from "../web/ads/animcode_layers.js";

const cut={w:1280,h:720,runs:Buffer.from([0,0,0,0,0,12,0,1,7,0,2,1,1,0,0,1,1,0]).toString("base64"),z:0,arm:false};
const a={name:"Parent",pins:{left:[30,31],right:[42,31]},tracks:{},cut,
  poses:[{name:"Turn",image:2,pins:{left:[29,31]},cut}],
  poseKeys:[[15,"Turn",10],[70,"Original",0]]};
test("hold, ease, cut back and seek outside order",()=>{
  assert.deepEqual(poseAt(a,0),[[null,1]]);
  assert.deepEqual(poseAt(a,20),[[null,.5],[a.poses[0],.5]]);
  assert.deepEqual(poseAt(a,70),[[null,1]]);
  assert.deepEqual(poseAt(a,69.99),[[a.poses[0],1]]);
  assert.deepEqual(poseAt(a,15),[[null,1]]);
  assert.deepEqual(poseAt(a,25),[[a.poses[0],1]]);
  assert.deepEqual(posePins(a,a.poses[0]),{left:[29,31],right:[42,31]});
  assert.deepEqual(a.pins.left,[30,31]);
});
test("packed spans remain exact and the tray protects active artwork",()=>{
  const rows=[{kind:"art",actors:[structuredClone(a)]}];
  assert.deepEqual(unpackPoses(packPoses(rows)),rows);
  assert.equal(shiftPoseImages(rows,2,null),false);
  assert.equal(shiftPoseImages(rows,2,1),true);
  assert.equal(rows[0].actors[0].poses[0].image,1);
  assert.equal(shiftPoseImages(rows,0,null),true);
  assert.equal(rows[0].actors[0].poses[0].image,0);
  const bad=packPoses(rows);bad[0].actors[0].poses[0].cut.delta="gA==";
  assert.throws(()=>unpackPoses(bad));
});
test("matching bone endpoints converge without changing source coordinates",()=>{
  const pose={bones:[{name:"head",a:[0,1],A:[0,1],B:[2,2]}]};
  registerBones(pose,{bones:[{name:"head",A:[6,5],B:[4,6]}]},.5);
  assert.deepEqual(pose.bones[0],{name:"head",a:[0,1],A:[3,3],B:[3,4]});
});
test("only enclosed single-actor gaps close",()=>{
  const p=new Uint8Array(100).fill(1);
  p[0]=p[11]=p[77]=p[88]=0;p[78]=2;
  closePoseHoles(p,10,10);
  assert.equal(p[0],0);assert.equal(p[11],1);assert.equal(p[77],0);assert.equal(p[88],0);
});
test("portable scene retains actor poses with or without a tracked camera",()=>{
  const rows=[{kind:"art",actors:[a]}];
  for(const cam of [false,true]){
    const code=compileLayers(rows,cam,cam);
    assert.match(code,/drawPoses\(layer,im,/);
    assert.match(code,/if\(layer.peer\)registerBones/);
    assert.doesNotThrow(()=>new Function(code));
    if(!cam)assert.deepEqual(readLayers(code),rows);
  }
  assert.doesNotMatch(compileLayers([{kind:"art",actors:[{...a,poses:[],poseKeys:[]}]}]),/drawPoses/);
});
