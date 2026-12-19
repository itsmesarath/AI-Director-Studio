import test from "node:test";
import assert from "node:assert/strict";
import {transitions,betweenPlan,makeBetween} from "../web/ads/animcode_between.js";
import {poseAt} from "../web/ads/animcode_poses.js";

const images=[{file:"a.png"},{file:"b.png"},{file:"c.png"}];
const cut={w:5,h:1,runs:"AAAAAAAF"};
const actor=(name,time)=>({name,pins:{left:[30,20],right:[40,20]},cut,
  poses:[{name:"Turn",image:1,pins:{},cut},{name:"Smile",image:2,pins:{},cut}],
  poseKeys:[[time,"Turn",0],[time+4,"Smile",0]]});
const options={count:3,spacing:1,curve:"smooth"};
const result=async(op,body)=>{
  assert.equal(op,"inbetween");assert.equal(body.confirm,"INBETWEEN");
  return {drawings:Array.from({length:body.count},(_,i)=>({file:"new"+i,actors:body.ends[0].actors}))};
};

test("a shared pair gets a single fit and independent timing per actor",async()=>{
  const cast=[actor("Father",28),actor("Daughter",66.5)];
  const jobs=betweenPlan(cast,images,0,168,options);
  assert.equal(jobs.length,2);
  assert.equal(jobs[0].targets.length,2);
  const {next,tray}=await makeBetween(cast,images,jobs,result,()=>{});
  assert.equal(tray.length,9);assert.equal(images.length,3);
  assert.equal(cast[0].poses.length,2);
  for(const [i,a] of next.entries()){
    const at=f=>poseAt(a,100*f/167)[0][0]?.name;
    const frame=Math.ceil(cast[i].poseKeys[0][0]*167/100);
    assert.deepEqual([-4,-3,-2,-1,0].map(n=>at(frame+n)),[undefined,"Tween 1","Tween 2","Tween 3","Turn"]);
  }
});
test("target just one actor and protect previous holds and blends",()=>{
  const cast=[actor("Father",25),actor("Child",45)];
  cast[1].poseKeys[0][2]=1;
  assert.equal(transitions(cast,"Child").length,1);
  const [job]=betweenPlan(cast,images,0,168,{...options,only:"Child",pair:"Turn to Smile"});
  assert.equal(job.targets[0].name,"Child");
  assert.throws(()=>betweenPlan(cast,images,0,168,{...options,spacing:4}),/room/);
  assert.throws(()=>betweenPlan(cast,[...images,...images,...images],0,168,options),/tray/);
  assert.throws(()=>betweenPlan(cast,images,0,168,{...options,only:"Missing"}),/zero blend/);
});
test("error on second pair leaves existing timing, artwork and pins untouched",async()=>{
  const cast=[actor("A",35)],before=structuredClone(cast);
  const jobs=betweenPlan(cast,images,0,168,options);
  let calls=0;
  await assert.rejects(makeBetween(cast,images,jobs,(...args)=>{
    if(calls++)throw Error("failed");return result(...args);
  },()=>{}),/failed/);
  assert.deepEqual(before,cast);assert.equal(images.length,3);
});
test("a repeated cut reuses drawings and respects reserved names",()=>{
  const a=actor("Actor",20);
  a.poses.push({...a.poses[0],name:"Tween 1"});
  a.poseKeys.push([42,"Original",0],[60,"Turn",0]);
  const [job]=betweenPlan([a],images,0,168,{...options,pair:"Original to Turn"});
  assert.equal(job.labels[0],"Tween 2");
  assert.equal(job.targets[0].starts.length,2);
});
