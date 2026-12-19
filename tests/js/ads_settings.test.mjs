// AI Director Studio: Settings. The sums and the wording for what a cloud model costs.
import test from "node:test";
import assert from "node:assert/strict";
import { money, perMillion, passLine, usedLine } from "../../web/ads/settings_logic.js";

test("money is said plainly", () => {
  assert.equal(money(0.0208), "$0.02");
  assert.equal(money(0.004), "under $0.01");
  assert.equal(money(12), "$12.00");
  assert.equal(money(0), "$0.00");
  assert.equal(money(null), "an unknown amount");
  assert.equal(perMillion({ in: 4, out: 20 }), "$4 in and $20 out for a million tokens");
  assert.equal(perMillion(null), "price not known");
});

// The price of a press is the server's count now (plan section 25, step 3): tests/js/ads_phase2_look.test.mjs.
test("the line under the two buttons says who writes, how much goes in, and what a press costs", () => {
  const line = passLine({ name: "Claude Opus 5.5", provider_name: "Claude", price: { in: 4, out: 20 } },
    { style: { tokens_in: 5000, tokens_out: 2000, cost: 0.06, skill: false }, direct: { tokens_in: 21000, tokens_out: 2000, cost: 0.124, skill: true } });
  assert.equal(line, "Writing with Claude Opus 5.5 (Claude), paid from your account, with no limit set on the answer. Refine sends about 5,000 tokens and costs about $0.06. " +
    "Direct sends about 21,000 tokens, your director skill with it, and costs about $0.12. One press is one request.");
  assert.match(passLine({ name: "gpt-9", provider_name: "OpenAI", price: null }), /does not know this model's price \(type it in Settings\)\. One press is one request\.$/);
  assert.equal(passLine(null), "");
});

test("what a finished request used", () => {
  assert.equal(usedLine({ name: "Claude Opus 5.5", model: "claude-opus-5-5", usage: { in: 3100, out: 500 }, seconds: 12.4, cost: 0.0208 }),
    "Claude Opus 5.5 used 3,100 tokens in and 500 out in 12.4 s: about $0.02.");
  assert.equal(usedLine({ model: "gpt-9", usage: { in: 10, out: 5 }, seconds: 1, cost: null }), "gpt-9 used 10 tokens in and 5 out in 1 s: price not known.");
  assert.equal(usedLine(null), "");
});
