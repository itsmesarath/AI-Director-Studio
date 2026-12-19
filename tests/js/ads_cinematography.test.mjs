import test from "node:test";
import assert from "node:assert/strict";
import {eligible,summary} from "../../web/ads/cinematography.js";

const scenes=[{rows:[{key:"S01.1",protected:"Approved opening"},{key:"S01.2",camera:"static",next_camera:"push in"}]},
  {rows:[{key:"S02.1",camera:"static",next_camera:"static"}]}];
test("film selection excludes protected cuts and remembers exclusions across profiles",()=>{
  assert.deepEqual([...eligible(scenes)],["S01.2","S02.1"]);
  assert.deepEqual([...eligible(scenes,new Set(["S01.1","S02.1"]))],["S02.1"]);
  assert.equal(eligible(scenes,new Set()).size,0);
});
test("camera changes count only selected moves",()=>{
  assert.deepEqual(summary(scenes,eligible(scenes)),{count:2,moves:1,scenes:2});
  assert.deepEqual(summary(scenes,new Set(["S01.1","S02.1"])),{count:1,moves:0,scenes:1});
});
