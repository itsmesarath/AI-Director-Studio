import test from "node:test";
import assert from "node:assert/strict";
import {checkFilm,checkFrame,track,repairDraft} from "../../web/ads/continuity_pass.js";

function project(){
  const lib=sha=>({approved:1,versions:[{n:1,sha256:sha}]});
  const shot=items=>({uses:[{item:"prop",job:"Folded"}],still:{versions:[{n:1,inputs:{items}}]}});
  const row=(id,kind="person")=>({id,kind,file:id+".png",name:id==="prop"?"Umbrella":"Lee"});
  return {
    project:{library:{child:lib("child-v1"),adult:lib("adult-v1"),prop:lib("p1"),place:lib("lane")},
      scenes:[{shots:["B","A","C"]}],shots:{B:shot({}),A:shot({adult:"adult-v1"}),C:shot({})}},
    connections:{B:[{...row("child"),crop:"hands_left"},row("prop","object"),row("place","place")],
      A:[row("adult")],C:[row("child")]},
    states:{stills:{C:{not_needed:true}}}
  };
}

test("tracks exact subjects in film order and omits carried shots and word-only locations",()=>{
  const data=project(),frames=checkFilm(data);
  assert.deepEqual(frames.map(f=>f.id),["B","A"]);
  assert.deepEqual(track(frames,"child").map(r=>r.frame.id),["B"]);
  assert.deepEqual(track(frames,"adult").map(r=>r.frame.id),["A"]);
  assert.equal(track(frames,"prop")[0].state,"Folded");
  assert.deepEqual(frames[0].needs.map(r=>r.id),["child","prop"]);
  assert.equal(frames[1].warnings.length,0);
  assert.deepEqual(repairDraft(frames[0]).refs,["child","prop"]);
  assert.match(repairDraft(frames[0]).text,/left hand/);
  assert.equal(repairDraft(frames[0]).detail,true);
});

test("approval takes precedence over a later draft and displayed versions can be checked separately",()=>{
  const data=project(),still=data.project.shots.A.still;
  still.approved=1;still.versions.push({n:2,inputs:{items:{adult:"old"}}});
  assert.equal(checkFrame(data,"A").count,1);
  assert.equal(checkFrame(data,"A",still.versions[1]).needs[0].status,"changed");
  still.versions[0].inputs.matches={B:"replaced"};
  assert.match(checkFrame(data,"A").warnings[0],/changed source/);
});

test("missing approvals and imported stills stay distinct, repairs only use available sources",()=>{
  const data=project();
  data.project.shots.B.still.versions[0].inputs=null;
  data.project.library.child.approved=null;
  const f=checkFrame(data,"B");
  assert.deepEqual(f.needs.map(r=>r.status),["unapproved","unknown"]);
  assert.deepEqual(repairDraft(f).refs,["prop"]);
  data.project.shots.B.still.versions=[];
  assert.equal(repairDraft(checkFrame(data,"B")),null);
});
