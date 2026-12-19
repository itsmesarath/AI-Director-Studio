import test from "node:test";
import assert from "node:assert/strict";
import { costRows, directRows, directWord } from "../../web/ads/auto_logic.js";
import { usedLine } from "../../web/ads/settings_logic.js";

const local = {provider:"local",model:"qwen3.5:9b",fallback:true,cost:0,at_most:0};
test("local cards and receipts are distinct from a paid request",()=>{
  assert.equal(costRows(local)[0][1], local.model);
  assert.deepEqual(directRows(local),costRows(local));
  assert.match(usedLine(local), /Cloud quota reached.*qwen3.5:9b/);
});
test("credit fallback keeps the amount already spent visible",()=>{
  const text=directWord({model:local.model,fallback_at:"S02",status:"done",cost:0.34,total:3,done:3});
  assert.match(text,/qwen3.5:9b at S02/);
  assert.match(text,/0.34/);
});
