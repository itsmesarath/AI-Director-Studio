import test from "node:test";
import assert from "node:assert/strict";
import {edits,shotFrame} from "../../web/ads/cinema.js";

const rows=[
  {id:"S01",index:0,camera:"static",look:"",frame:{file:"a"}},
  {id:"S01",index:1,camera:"slow pan",look:"sunset"},
  {id:"S02",index:0,camera:"static",look:""}
];
test("direction stages only the edited cuts and ignores drafts outside the scene",()=>{
  const drafts=new Map([["S01.1",{camera:" static ",look:"sunset"}],["S01.0",rows[0]],["S03.0",rows[0]]]);
  assert.deepEqual(edits(rows,drafts),[{id:"S01",index:1,camera:"static",look:"sunset"}]);
  assert.equal(rows[1].camera,"slow pan");
});
test("opening frame never leaks across shots",()=>{
  assert.equal(shotFrame(rows,rows[1]).file,"a");
  assert.equal(shotFrame(rows,rows[2]),undefined);
});
